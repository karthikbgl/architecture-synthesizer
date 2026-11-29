"""Intra-procedural Control Flow Graph (CFG) builder for Python AST and polyglot code."""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from pydantic import BaseModel, Field

IO_CALL_TOKENS = (
    "fetch",
    "axios",
    "httpx",
    "requests.",
    ".execute(",
    ".query(",
    ".commit(",
    "session.get",
    "session.post",
    "client.get",
    "client.post",
    "db.",
    "redis.",
)
POLYGLOT_BRANCH_RE = re.compile(
    r"^\s*(if|else\s+if|elif|else|for|while|try|catch|except|finally|return|throw|raise)\b(.*)$"
)


class ControlFlowNode(BaseModel):
    """Single basic block or decision node in a Control Flow Graph."""

    id: str
    label: str
    kind: str = "statement"  # entry | branch | loop | try | except | return | raise | statement | exit
    line_start: int = 1
    line_end: int = 1
    calls: List[str] = Field(default_factory=list)


class ControlFlowEdge(BaseModel):
    """Directed control-flow transition between two CFG nodes."""

    source: str
    target: str
    label: str = ""


class ControlFlowGraph(BaseModel):
    """Deterministic intra-procedural CFG with complexity metrics and Mermaid flowchart."""

    entity_id: str = ""
    entity_name: str = ""
    source_path: str = ""
    language: str = "python"
    nodes: List[ControlFlowNode] = Field(default_factory=list)
    edges: List[ControlFlowEdge] = Field(default_factory=list)
    mermaid: str = ""
    cyclomatic_complexity: int = 1
    branch_count: int = 0
    loop_count: int = 0
    exception_handlers: int = 0
    io_in_loop_warnings: List[str] = Field(default_factory=list)


def _safe_label(text: str, max_len: int = 44) -> str:
    cleaned = re.sub(r'["`\[\]\{\}()<>|]', " ", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_len:
        return cleaned[: max_len - 1] + "…"
    return cleaned or "step"


def _render_cfg_mermaid(nodes: Sequence[ControlFlowNode], edges: Sequence[ControlFlowEdge]) -> str:
    lines: List[str] = ["flowchart TD"]
    for node in nodes:
        lbl = _safe_label(node.label)
        if node.kind in {"entry", "exit"}:
            lines.append(f'  {node.id}(["{lbl}"])')
        elif node.kind in {"branch", "loop"}:
            lines.append(f'  {node.id}{{"{lbl}"}}')
        elif node.kind in {"raise", "except"}:
            lines.append(f'  {node.id}[/"{lbl}"/]')
        else:
            lines.append(f'  {node.id}["{lbl}"]')
    for edge in edges:
        if edge.label:
            lines.append(f"  {edge.source} -->|{_safe_label(edge.label, 20)}| {edge.target}")
        else:
            lines.append(f"  {edge.source} --> {edge.target}")
    return "\n".join(lines)


def _extract_calls_from_ast(node: ast.AST) -> List[str]:
    calls: List[str] = []
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            if isinstance(sub.func, ast.Name):
                calls.append(sub.func.id)
            elif isinstance(sub.func, ast.Attribute):
                calls.append(sub.func.attr)
    return calls[:8]


class _PythonCfgWalker:
    """Builds a compact basic-block CFG from a Python AST function body."""

    def __init__(self) -> None:
        self.nodes: List[ControlFlowNode] = []
        self.edges: List[ControlFlowEdge] = []
        self.branch_count = 0
        self.loop_count = 0
        self.exception_handlers = 0
        self.io_in_loop_warnings: List[str] = []
        self._counter = 0

    def _new_node(
        self,
        label: str,
        kind: str,
        line_start: int = 1,
        line_end: int = 1,
        calls: Optional[List[str]] = None,
    ) -> str:
        self._counter += 1
        nid = f"n{self._counter}"
        self.nodes.append(
            ControlFlowNode(
                id=nid,
                label=label,
                kind=kind,
                line_start=line_start,
                line_end=line_end,
                calls=calls or [],
            )
        )
        return nid

    def _connect(self, src: str, dst: str, label: str = "") -> None:
        self.edges.append(ControlFlowEdge(source=src, target=dst, label=label))

    def _connect_all(self, exits: Sequence[Tuple[str, str]], dst: str) -> None:
        for src, lbl in exits:
            self._connect(src, dst, lbl)

    def walk_block(
        self,
        stmts: Sequence[ast.stmt],
        incoming: List[Tuple[str, str]],
        exit_id: str,
        in_loop: bool = False,
    ) -> List[Tuple[str, str]]:
        current = list(incoming)
        for stmt in stmts:
            if not current:
                break
            lineno = getattr(stmt, "lineno", 1)
            end_lineno = getattr(stmt, "end_lineno", lineno) or lineno
            if isinstance(stmt, ast.If):
                self.branch_count += 1
                cond = ast.unparse(stmt.test) if hasattr(ast, "unparse") else "condition"
                cond_id = self._new_node(f"if {cond}", "branch", lineno, lineno)
                self._connect_all(current, cond_id)
                then_exits = self.walk_block(stmt.body, [(cond_id, "true")], exit_id, in_loop)
                if stmt.orelse:
                    else_exits = self.walk_block(stmt.orelse, [(cond_id, "false")], exit_id, in_loop)
                else:
                    else_exits = [(cond_id, "false")]
                current = then_exits + else_exits
            elif isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
                self.loop_count += 1
                loop_lbl = "while loop" if isinstance(stmt, ast.While) else "for loop"
                loop_id = self._new_node(loop_lbl, "loop", lineno, lineno)
                self._connect_all(current, loop_id)
                body_exits = self.walk_block(stmt.body, [(loop_id, "iter")], exit_id, in_loop=True)
                self._connect_all(body_exits, loop_id)
                current = [(loop_id, "done")]
            elif isinstance(stmt, ast.Try):
                try_id = self._new_node("try block", "try", lineno, lineno)
                self._connect_all(current, try_id)
                try_exits = self.walk_block(stmt.body, [(try_id, "")], exit_id, in_loop)
                handler_exits: List[Tuple[str, str]] = []
                for handler in stmt.handlers:
                    self.exception_handlers += 1
                    exc_name = (
                        ast.unparse(handler.type)
                        if handler.type is not None and hasattr(ast, "unparse")
                        else "Exception"
                    )
                    h_id = self._new_node(
                        f"except {exc_name}", "except", getattr(handler, "lineno", lineno), end_lineno
                    )
                    self._connect(try_id, h_id, "error")
                    handler_exits.extend(self.walk_block(handler.body, [(h_id, "")], exit_id, in_loop))
                merged = try_exits + handler_exits
                if stmt.finalbody:
                    merged = self.walk_block(stmt.finalbody, merged, exit_id, in_loop)
                current = merged
            elif isinstance(stmt, ast.Return):
                ret_id = self._new_node(f"return (L{lineno})", "return", lineno, end_lineno)
                self._connect_all(current, ret_id)
                self._connect(ret_id, exit_id)
                current = []
            elif isinstance(stmt, ast.Raise):
                raise_id = self._new_node(f"raise (L{lineno})", "raise", lineno, end_lineno)
                self._connect_all(current, raise_id)
                self._connect(raise_id, exit_id, "throw")
                current = []
            else:
                calls = _extract_calls_from_ast(stmt)
                stmt_src = ast.unparse(stmt) if hasattr(ast, "unparse") else type(stmt).__name__
                if in_loop and any(tok in stmt_src.lower() for tok in IO_CALL_TOKENS):
                    self.io_in_loop_warnings.append(
                        f"Line {lineno}: potential I/O or DB call inside loop ({_safe_label(stmt_src, 36)})"
                    )
                step_lbl = f"call {', '.join(calls[:2])}" if calls else stmt_src
                nid = self._new_node(step_lbl, "statement", lineno, end_lineno, calls=calls)
                self._connect_all(current, nid)
                current = [(nid, "")]
        return current


def build_python_function_cfg(
    source: str,
    target_name: Optional[str] = None,
    *,
    entity_id: str = "",
    source_path: str = "",
) -> ControlFlowGraph:
    """Build a deterministic basic-block CFG for a Python function or module."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return build_polyglot_cfg(source, target_name, entity_id=entity_id, source_path=source_path)

    funcs: List[ast.AST] = [
        node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    chosen: Optional[ast.AST] = None
    if target_name:
        low_target = target_name.strip().lower()
        for fn in funcs:
            fn_name = getattr(fn, "name", "").lower()
            if fn_name == low_target or fn_name in low_target:
                chosen = fn
                break
    if chosen is None and funcs:
        chosen = max(funcs, key=lambda f: len(getattr(f, "body", [])))

    stmts = list(getattr(chosen, "body", tree.body)) if chosen is not None else list(tree.body)
    fn_label = getattr(chosen, "name", Path(source_path or "module").name)
    start_line = getattr(chosen, "lineno", 1) if chosen is not None else 1

    walker = _PythonCfgWalker()
    entry_id = walker._new_node(f"Entry: {fn_label}", "entry", start_line, start_line)
    exit_id = walker._new_node("Exit", "exit", start_line, start_line)
    dangling = walker.walk_block(stmts[:40], [(entry_id, "")], exit_id)
    walker._connect_all(dangling, exit_id)

    complexity = max(1, walker.branch_count + walker.loop_count + walker.exception_handlers + 1)
    return ControlFlowGraph(
        entity_id=entity_id,
        entity_name=fn_label,
        source_path=source_path,
        language="python",
        nodes=walker.nodes,
        edges=walker.edges,
        mermaid=_render_cfg_mermaid(walker.nodes, walker.edges),
        cyclomatic_complexity=complexity,
        branch_count=walker.branch_count,
        loop_count=walker.loop_count,
        exception_handlers=walker.exception_handlers,
        io_in_loop_warnings=walker.io_in_loop_warnings,
    )


def build_polyglot_cfg(
    source: str,
    target_name: Optional[str] = None,
    *,
    entity_id: str = "",
    source_path: str = "",
) -> ControlFlowGraph:
    """Fallback line-level CFG extractor for TS/JS/Go/Java source files."""
    ext = Path(source_path or "file.ts").suffix.lower()
    lang = {".ts": "typescript", ".tsx": "typescript", ".js": "javascript", ".go": "go", ".java": "java"}.get(
        ext, "text"
    )
    nodes: List[ControlFlowNode] = [
        ControlFlowNode(
            id="n1", label=f"Entry: {target_name or Path(source_path or 'module').name}", kind="entry"
        )
    ]
    edges: List[ControlFlowEdge] = []
    prev_id = "n1"
    branch_count = 0
    loop_count = 0
    exc_count = 0
    io_warnings: List[str] = []
    in_loop = False

    for lineno, raw_line in enumerate(source.splitlines()[:120], start=1):
        m = POLYGLOT_BRANCH_RE.match(raw_line)
        if m:
            kw = m.group(1).lower()
            rest = m.group(2).strip()[:32]
            nid = f"n{len(nodes) + 1}"
            kind = "statement"
            edge_lbl = ""
            if kw in {"if", "else if", "elif"}:
                branch_count += 1
                kind = "branch"
                edge_lbl = "branch"
            elif kw in {"for", "while"}:
                loop_count += 1
                kind = "loop"
                in_loop = True
            elif kw in {"catch", "except"}:
                exc_count += 1
                kind = "except"
                edge_lbl = "error"
            elif kw == "return":
                kind = "return"
            elif kw in {"throw", "raise"}:
                kind = "raise"
            nodes.append(
                ControlFlowNode(
                    id=nid, label=f"{kw} {rest}".strip(), kind=kind, line_start=lineno, line_end=lineno
                )
            )
            edges.append(ControlFlowEdge(source=prev_id, target=nid, label=edge_lbl))
            prev_id = nid
            if len(nodes) >= 24:
                break
        elif in_loop and any(tok in raw_line.lower() for tok in IO_CALL_TOKENS):
            io_warnings.append(f"Line {lineno}: potential I/O call inside loop")

    exit_id = f"n{len(nodes) + 1}"
    nodes.append(ControlFlowNode(id=exit_id, label="Exit", kind="exit"))
    edges.append(ControlFlowEdge(source=prev_id, target=exit_id))
    complexity = max(1, branch_count + loop_count + exc_count + 1)

    return ControlFlowGraph(
        entity_id=entity_id,
        entity_name=target_name or Path(source_path or "module").name,
        source_path=source_path,
        language=lang,
        nodes=nodes,
        edges=edges,
        mermaid=_render_cfg_mermaid(nodes, edges),
        cyclomatic_complexity=complexity,
        branch_count=branch_count,
        loop_count=loop_count,
        exception_handlers=exc_count,
        io_in_loop_warnings=io_warnings,
    )


def build_entity_cfg(
    *,
    entity_id: str,
    entity_name: str,
    source_path: str,
    source_content: str,
    target_symbol: Optional[str] = None,
) -> ControlFlowGraph:
    """Dispatch CFG construction by file language."""
    if source_path.lower().endswith(".py"):
        return build_python_function_cfg(
            source_content,
            target_symbol or entity_name,
            entity_id=entity_id,
            source_path=source_path,
        )
    return build_polyglot_cfg(
        source_content,
        target_symbol or entity_name,
        entity_id=entity_id,
        source_path=source_path,
    )

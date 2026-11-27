"""Zero-dependency Python AST interface stub extractor + optional Tree-sitter multi-language support."""

from __future__ import annotations

import ast
import importlib
import os
import re
from pathlib import Path
from typing import Any, List, Optional, Set, Tuple

IGNORE_DIRS: Set[str] = {
    ".git",
    "__pycache__",
    "venv",
    ".venv",
    "env",
    "node_modules",
    "tests",
    "test",
    "__tests__",
    "migrations",
    "alembic",
    "scripts",
    "utils",
    "helpers",
    "common",
    "dist",
    "build",
}

MULTI_LANG_EXTENSIONS: Tuple[str, ...] = (".ts", ".tsx", ".js", ".jsx", ".go", ".java")

TREE_SITTER_LANG_BY_EXT = {
    ".ts": "typescript",
    ".tsx": "tsx",
    ".js": "javascript",
    ".jsx": "javascript",
    ".go": "go",
    ".java": "java",
}

BLOCK_NODE_TYPES: Set[str] = {"statement_block", "block", "function_body", "constructor_body"}


def _is_docstring_stmt(stmt: ast.stmt) -> bool:
    return (
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Constant)
        and isinstance(stmt.value.value, str)
    )


def _is_schema_assign(stmt: ast.stmt) -> bool:
    """Keep ORM metadata assignments like `__tablename__ = 'orders'` inside model classes."""
    if not isinstance(stmt, ast.Assign):
        return False
    for target in stmt.targets:
        if isinstance(target, ast.Name) and target.id in {"__tablename__", "model_config"}:
            return True
    return False


class InterfaceExtractor(ast.NodeTransformer):
    """Strips Python function/method bodies while preserving imports, classes, signatures, and docstrings."""

    def _strip_body(self, body: List[ast.stmt]) -> List[ast.stmt]:
        """Keep only the leading docstring if present, replacing implementation statements with `...`."""
        new_body: List[ast.stmt] = []
        if body and _is_docstring_stmt(body[0]):
            new_body.append(body[0])
        new_body.append(ast.Expr(value=ast.Constant(value=...)))
        return new_body

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.FunctionDef:
        node.body = self._strip_body(node.body)
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AsyncFunctionDef:
        node.body = self._strip_body(node.body)
        return node

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.ClassDef:
        filtered_body: List[ast.stmt] = []
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                visited = self.visit(item)
                if isinstance(visited, ast.stmt):
                    filtered_body.append(visited)
            elif isinstance(item, ast.AnnAssign) or _is_docstring_stmt(item) or _is_schema_assign(item):
                filtered_body.append(item)

        if not filtered_body:
            filtered_body.append(ast.Expr(value=ast.Constant(value=...)))

        node.body = filtered_body
        return node


def extract_python_interface_source(source: str, filename: str = "<memory>") -> str:
    """Parse Python source code into AST, strip implementation bodies, and unparse clean stubs."""
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError:
        return ""

    kept_nodes: List[ast.stmt] = []
    extractor = InterfaceExtractor()

    if tree.body and _is_docstring_stmt(tree.body[0]):
        kept_nodes.append(tree.body[0])

    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            kept_nodes.append(node)
        elif isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            visited = extractor.visit(node)
            if isinstance(visited, ast.stmt):
                kept_nodes.append(visited)

    if not kept_nodes:
        return ""

    stub_tree = ast.Module(body=kept_nodes, type_ignores=[])
    ast.fix_missing_locations(stub_tree)
    return ast.unparse(stub_tree)


def _try_treesitter_strip(source: str, ext: str) -> Optional[str]:
    """Use `tree_sitter_language_pack` when installed to replace function blocks with `{ ... }`."""
    lang_name = TREE_SITTER_LANG_BY_EXT.get(ext.lower())
    if not lang_name:
        return None
    try:
        ts_pack = importlib.import_module("tree_sitter_language_pack")
        parser: Any = ts_pack.get_parser(lang_name)
    except Exception:
        return None

    source_bytes = source.encode("utf-8")
    tree = parser.parse(source_bytes)
    replacements: List[Tuple[int, int]] = []

    def _walk(node: Any) -> None:
        if node.type in BLOCK_NODE_TYPES:
            parent_type = getattr(node.parent, "type", "")
            if any(
                key in parent_type for key in ("function", "method", "arrow", "constructor", "func_literal")
            ):
                replacements.append((int(node.start_byte), int(node.end_byte)))
                return
        for child in node.children:
            _walk(child)

    _walk(tree.root_node)
    if not replacements:
        return source.strip()

    out = bytearray(source_bytes)
    for start, end in sorted(replacements, reverse=True):
        out[start:end] = b"{ ... }"
    return out.decode("utf-8", errors="ignore").strip()


_DECL_START_RE = re.compile(
    r"^\s*(?:"
    r"import\b|package\b|from\b|"
    r"@\w+|"
    r"(?:export\s+)?(?:default\s+)?(?:public\s+|private\s+|protected\s+)?(?:abstract\s+|static\s+|async\s+)?"
    r"(?:class|interface|type|enum|struct|record|function|func)\b|"
    r"(?:public|protected)\s+[A-Za-z0-9_<>\[\], ?]+\s+[A-Za-z0-9_]+\s*\(|"
    r"(?:app|router)\.(?:get|post|put|patch|delete)\("
    r")"
)


def _strip_braced_function_bodies(source: str) -> str:
    """Zero-dependency structural stub stripper for TS/JS/Go/Java when Tree-sitter is absent."""
    kept_lines: List[str] = []
    lines = source.splitlines()
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        stripped = line.strip()
        if not stripped or stripped.startswith(("//", "/*", "*")):
            idx += 1
            continue
        if _DECL_START_RE.match(line):
            is_non_body = stripped.startswith(("import ", "package ", "from ")) or any(
                kw in stripped for kw in ("class ", "interface ", "struct ", "enum ", "record ")
            )
            if "{" in stripped and not is_non_body:
                prefix = line.split("{", 1)[0].rstrip()
                kept_lines.append(f"{prefix} {{ ... }}")
                depth = line.count("{") - line.count("}")
                idx += 1
                while idx < len(lines) and depth > 0:
                    depth += lines[idx].count("{") - lines[idx].count("}")
                    idx += 1
                continue
            kept_lines.append(line.rstrip())
        idx += 1
    return "\n".join(kept_lines).strip()


def extract_multilang_interface_source(source: str, ext: str) -> str:
    """Extract clean interface stubs for TS/JS/Go/Java via Tree-sitter or brace-balanced fallback."""
    ts_result = _try_treesitter_strip(source, ext)
    if ts_result is not None:
        return ts_result
    return _strip_braced_function_bodies(source)


def extract_file_interface(file_path: Path) -> str:
    """Parse a single Python or multi-language source file and return its stripped interface stub."""
    try:
        source = file_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    ext = file_path.suffix.lower()
    if ext == ".py":
        return extract_python_interface_source(source, filename=str(file_path))
    if ext in MULTI_LANG_EXTENSIONS:
        return extract_multilang_interface_source(source, ext)
    return ""


def extract_repo_interfaces(repo_path: str, include_multilang: bool = True) -> str:
    """Walk a repository, prune boilerplate dirs, and aggregate clean interface stubs per file."""
    root = Path(repo_path)
    output_chunks: List[str] = []
    allowed_exts = (".py", *MULTI_LANG_EXTENSIONS) if include_multilang else (".py",)

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORE_DIRS)
        for filename in sorted(filenames):
            if not filename.endswith(allowed_exts):
                continue
            full_path = Path(dirpath) / filename
            rel_path = full_path.relative_to(root)
            interface_code = extract_file_interface(full_path)
            if interface_code.strip():
                output_chunks.append(f"# === FILE: {rel_path} ===\n{interface_code}\n")

    return "\n".join(output_chunks)


if __name__ == "__main__":  # pragma: no cover
    import sys

    target_dir = sys.argv[1] if len(sys.argv) > 1 else "."
    print(extract_repo_interfaces(target_dir))

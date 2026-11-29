"""Deterministic Database Schema Discovery (SQL DDL, SQLAlchemy AST, Prisma, Drizzle/TypeORM)."""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from pydantic import BaseModel, Field

from archsynth.domain.models import IngestedArtifact
from archsynth.domain.ontology import (
    ArchitectureOntology,
    OntologyEntity,
    OntologyEntityKind,
    OntologyRelation,
    RelationPredicate,
    slugify_id,
)

CREATE_TABLE_RE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"']?(?:[A-Za-z0-9_]+\.)?([A-Za-z0-9_]+)[`\"']?\s*\((.*?)\)\s*;",
    flags=re.IGNORECASE | re.DOTALL,
)
SQL_FK_RE = re.compile(
    r"REFERENCES\s+[`\"']?(?:[A-Za-z0-9_]+\.)?([A-Za-z0-9_]+)[`\"']?\s*\(\s*[`\"']?([A-Za-z0-9_]+)[`\"']?\s*\)",
    flags=re.IGNORECASE,
)
TABLE_FK_RE = re.compile(
    r"FOREIGN\s+KEY\s*\(\s*[`\"']?([A-Za-z0-9_]+)[`\"']?\s*\)\s*REFERENCES\s+"
    r"[`\"']?(?:[A-Za-z0-9_]+\.)?([A-Za-z0-9_]+)[`\"']?\s*\(\s*[`\"']?([A-Za-z0-9_]+)[`\"']?\s*\)",
    flags=re.IGNORECASE,
)
PRISMA_MODEL_RE = re.compile(r"\bmodel\s+([A-Za-z0-9_]+)\s*\{([^}]+)\}", flags=re.DOTALL)
PRISMA_FIELD_RE = re.compile(r"^\s*([a-zA-Z_][A-Za-z0-9_]*)\s+([A-Za-z0-9_\[\]?]+)(.*)$", flags=re.MULTILINE)
DRIZZLE_TABLE_RE = re.compile(
    r"(?:pgTable|mysqlTable|sqliteTable)\(\s*['\"]([A-Za-z0-9_]+)['\"]\s*,\s*\{([^}]+)\}",
    flags=re.DOTALL,
)
DRIZZLE_COL_RE = re.compile(r"([A-Za-z0-9_]+)\s*:\s*([A-Za-z0-9_]+)\s*\(")
SQLALCHEMY_FK_RE = re.compile(r"ForeignKey\(\s*['\"]([A-Za-z0-9_]+)\.([A-Za-z0-9_]+)['\"]")


class SchemaColumn(BaseModel):
    """Single discovered database table column."""

    name: str
    data_type: str = "TEXT"
    primary_key: bool = False
    nullable: bool = True
    unique: bool = False
    foreign_key: Optional[str] = None  # e.g. "users.id"


class TableSchema(BaseModel):
    """Discovered database table/collection schema with columns and foreign keys."""

    table_name: str
    dialect: str = "SQL"
    source_file: str = ""
    columns: List[SchemaColumn] = Field(default_factory=list)
    foreign_keys: List[Dict[str, str]] = Field(default_factory=list)


def _split_sql_clauses(body: str) -> List[str]:
    clauses: List[str] = []
    depth = 0
    buf: List[str] = []
    for ch in body:
        if ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == "," and depth == 0:
            clauses.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    if buf:
        clauses.append("".join(buf).strip())
    return [c for c in clauses if c]


def extract_sql_schemas(source_file: str, content: str) -> List[TableSchema]:
    """Parse SQL CREATE TABLE statements into TableSchema objects."""
    tables: List[TableSchema] = []
    for tbl_name, body in CREATE_TABLE_RE.findall(content):
        columns: List[SchemaColumn] = []
        fks: List[Dict[str, str]] = []
        col_by_name: Dict[str, SchemaColumn] = {}

        for raw_clause in _split_sql_clauses(body):
            clause = re.sub(r"--[^\n]*", "", raw_clause).strip()
            if not clause:
                continue
            upper = clause.upper()
            fk_match = TABLE_FK_RE.search(clause)
            if fk_match:
                col_n, ref_t, ref_c = fk_match.group(1), fk_match.group(2), fk_match.group(3)
                fks.append({"column": col_n, "references": f"{ref_t}.{ref_c}", "target_table": ref_t})
                if col_n in col_by_name:
                    col_by_name[col_n].foreign_key = f"{ref_t}.{ref_c}"
                continue
            if upper.startswith(("PRIMARY KEY", "CONSTRAINT", "UNIQUE", "INDEX", "KEY ", "CHECK")):
                continue
            tokens = clause.split()
            if len(tokens) < 2:
                continue
            col_name = tokens[0].strip('`"[]')
            data_type = tokens[1].upper()
            inline_fk = SQL_FK_RE.search(clause)
            fk_ref: Optional[str] = None
            if inline_fk:
                fk_ref = f"{inline_fk.group(1)}.{inline_fk.group(2)}"
                fks.append({"column": col_name, "references": fk_ref, "target_table": inline_fk.group(1)})
            col = SchemaColumn(
                name=col_name,
                data_type=data_type,
                primary_key="PRIMARY KEY" in upper,
                nullable="NOT NULL" not in upper and "PRIMARY KEY" not in upper,
                unique="UNIQUE" in upper,
                foreign_key=fk_ref,
            )
            columns.append(col)
            col_by_name[col_name] = col

        tables.append(
            TableSchema(
                table_name=tbl_name,
                dialect="SQL DDL",
                source_file=source_file,
                columns=columns,
                foreign_keys=fks,
            )
        )
    return tables


def _sqlalchemy_col_from_call(
    col_name: str, call: ast.Call, annotation: Optional[ast.AST]
) -> Tuple[SchemaColumn, Optional[Dict[str, str]]]:
    call_src = ast.unparse(call) if hasattr(ast, "unparse") else ""
    data_type = "TEXT"
    if call.args:
        first_arg = ast.unparse(call.args[0]) if hasattr(ast, "unparse") else ""
        if first_arg and not first_arg.startswith("ForeignKey"):
            data_type = first_arg.split("(")[0]
    elif annotation is not None and hasattr(ast, "unparse"):
        ann_str = ast.unparse(annotation)
        m = re.search(r"Mapped\[([^\]]+)\]", ann_str)
        data_type = m.group(1) if m else ann_str

    pk = "primary_key=True" in call_src
    nullable = "nullable=False" not in call_src and not pk
    unique = "unique=True" in call_src
    fk_match = SQLALCHEMY_FK_RE.search(call_src)
    fk_ref = f"{fk_match.group(1)}.{fk_match.group(2)}" if fk_match else None
    fk_dict = (
        {"column": col_name, "references": fk_ref, "target_table": fk_match.group(1)}
        if fk_match and fk_ref
        else None
    )
    return (
        SchemaColumn(
            name=col_name,
            data_type=data_type[:32],
            primary_key=pk,
            nullable=nullable,
            unique=unique,
            foreign_key=fk_ref,
        ),
        fk_dict,
    )


def _parse_sqlalchemy_class(source_file: str, node: ast.ClassDef) -> Optional[TableSchema]:
    table_name: Optional[str] = None
    columns: List[SchemaColumn] = []
    fks: List[Dict[str, str]] = []
    for stmt in node.body:
        attr_name: Optional[str] = None
        value: Optional[ast.AST] = None
        annotation: Optional[ast.AST] = None
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            attr_name = stmt.targets[0].id
            value = stmt.value
            if (
                attr_name == "__tablename__"
                and isinstance(value, ast.Constant)
                and isinstance(value.value, str)
            ):
                table_name = value.value
                continue
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            attr_name = stmt.target.id
            value = stmt.value
            annotation = stmt.annotation
        if attr_name and isinstance(value, ast.Call):
            fn_name = getattr(value.func, "id", getattr(value.func, "attr", ""))
            if fn_name in {"Column", "mapped_column"}:
                col, fk = _sqlalchemy_col_from_call(attr_name, value, annotation)
                columns.append(col)
                if fk:
                    fks.append(fk)
    if not table_name:
        return None
    return TableSchema(
        table_name=table_name,
        dialect="SQLAlchemy ORM",
        source_file=source_file,
        columns=columns,
        foreign_keys=fks,
    )


def extract_sqlalchemy_schemas(source_file: str, content: str) -> List[TableSchema]:
    """Parse Python SQLAlchemy ORM classes (__tablename__ + mapped_column/Column) via AST."""
    if "__tablename__" not in content:
        return []
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return []
    tables: List[TableSchema] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            tbl = _parse_sqlalchemy_class(source_file, node)
            if tbl is not None:
                tables.append(tbl)
    return tables


def extract_prisma_schemas(source_file: str, content: str) -> List[TableSchema]:
    """Parse Prisma schema models into TableSchema objects."""
    tables: List[TableSchema] = []
    for model_name, body in PRISMA_MODEL_RE.findall(content):
        columns: List[SchemaColumn] = []
        fks: List[Dict[str, str]] = []
        for fname, ftype, rest in PRISMA_FIELD_RE.findall(body):
            if fname.startswith("@") or fname in {"@@index", "@@unique", "@@map"}:
                continue
            nullable = ftype.endswith("?")
            clean_type = ftype.rstrip("?")
            rel_match = re.search(
                r"@relation\([^)]*fields:\s*\[([^\]]+)\][^)]*references:\s*\[([^\]]+)\]", rest
            )
            if rel_match:
                fks.append(
                    {
                        "column": rel_match.group(1).strip(),
                        "references": f"{clean_type}.{rel_match.group(2).strip()}",
                        "target_table": clean_type,
                    }
                )
                continue
            columns.append(
                SchemaColumn(
                    name=fname,
                    data_type=clean_type,
                    primary_key="@id" in rest,
                    nullable=nullable,
                    unique="@unique" in rest,
                )
            )
        tables.append(
            TableSchema(
                table_name=model_name,
                dialect="Prisma Schema",
                source_file=source_file,
                columns=columns,
                foreign_keys=fks,
            )
        )
    return tables


def extract_drizzle_schemas(source_file: str, content: str) -> List[TableSchema]:
    """Parse Drizzle ORM pgTable/mysqlTable/sqliteTable definitions."""
    tables: List[TableSchema] = []
    for tbl_name, body in DRIZZLE_TABLE_RE.findall(content):
        cols = [
            SchemaColumn(name=col_name, data_type=col_type.upper())
            for col_name, col_type in DRIZZLE_COL_RE.findall(body)[:40]
        ]
        tables.append(
            TableSchema(
                table_name=tbl_name,
                dialect="Drizzle ORM",
                source_file=source_file,
                columns=cols,
            )
        )
    return tables


def render_er_diagram_mermaid(tables: Sequence[TableSchema]) -> str:
    """Render discovered TableSchema list as a Mermaid erDiagram."""
    if not tables:
        return ""
    lines: List[str] = ["erDiagram"]
    known_names = {t.table_name.lower(): t.table_name for t in tables}
    for tbl in tables[:25]:
        safe_tbl = re.sub(r"[^A-Za-z0-9_]", "_", tbl.table_name)
        lines.append(f"  {safe_tbl} {{")
        for col in tbl.columns[:16]:
            safe_type = re.sub(r"[^A-Za-z0-9_]", "_", col.data_type) or "TEXT"
            safe_col = re.sub(r"[^A-Za-z0-9_]", "_", col.name)
            tag = " PK" if col.primary_key else (" FK" if col.foreign_key else "")
            lines.append(f"    {safe_type} {safe_col}{tag}")
        lines.append("  }")
    for tbl in tables[:25]:
        src = re.sub(r"[^A-Za-z0-9_]", "_", tbl.table_name)
        for fk in tbl.foreign_keys:
            tgt_raw = fk.get("target_table", "")
            tgt = re.sub(r"[^A-Za-z0-9_]", "_", known_names.get(tgt_raw.lower(), tgt_raw))
            if tgt and tgt != src:
                lines.append(f'  {tgt} ||--o{{ {src} : "{fk.get("column", "fk")}"')
    return "\n".join(lines)


def _find_primary_db_entity(ontology: ArchitectureOntology) -> Optional[OntologyEntity]:
    db_keywords = ("postgres", "mysql", "sqlite", "sql", "mongo", "database", "db")
    for ent in ontology.entities:
        if ent.kind == OntologyEntityKind.DATA_ASSET and any(
            kw in f"{ent.name} {ent.technology}".lower() for kw in db_keywords
        ):
            return ent
    return None


def _collect_all_tables(artifacts: Sequence[IngestedArtifact]) -> List[TableSchema]:
    by_table: Dict[str, TableSchema] = {}
    for art in artifacts:
        title = art.title.replace("\\", "/").lstrip("./")
        ext = Path(title).suffix.lower()
        found: List[TableSchema] = []
        if ext == ".sql" or "CREATE TABLE" in art.content.upper():
            found.extend(extract_sql_schemas(title, art.content))
        if ext == ".py":
            found.extend(extract_sqlalchemy_schemas(title, art.content))
        elif ext == ".prisma":
            found.extend(extract_prisma_schemas(title, art.content))
        elif ext in {".ts", ".tsx", ".js", ".jsx"}:
            found.extend(extract_drizzle_schemas(title, art.content))
        for tbl in found:
            key = tbl.table_name.lower()
            if key not in by_table or len(tbl.columns) > len(by_table[key].columns):
                by_table[key] = tbl
    return list(by_table.values())


def discover_database_schemas(
    artifacts: Sequence[IngestedArtifact],
    ontology: ArchitectureOntology,
    root_system_id: str,
) -> Dict[str, Any]:
    """Discover DB tables, columns, and foreign keys from SQL/ORM files and attach to ontology."""
    tables = _collect_all_tables(artifacts)
    if not tables:
        return {"table_count": 0, "tables": [], "er_mermaid": ""}

    primary_db = _find_primary_db_entity(ontology)
    if primary_db is None:
        primary_db = ontology.upsert_entity(
            OntologyEntity(
                id=slugify_id("data", "database-schema"),
                name="Database",
                kind=OntologyEntityKind.DATA_ASSET,
                technology=tables[0].dialect,
                description=f"Discovered database hosting {len(tables)} schema table(s).",
                parent_id=root_system_id,
                provenance=[t.source_file for t in tables[:5] if t.source_file],
                code_evidence=[t.source_file for t in tables[:5] if t.source_file],
                confidence=0.94,
            )
        )

    er_mermaid = render_er_diagram_mermaid(tables)
    schema_payload = {
        "table_count": len(tables),
        "tables": [t.model_dump() for t in tables],
        "er_mermaid": er_mermaid,
    }
    primary_db.attributes["database_schemas"] = schema_payload

    # Create a child DATA_ASSET node per discovered table under the Database node
    table_id_by_name: Dict[str, str] = {}
    for tbl in tables:
        tid = slugify_id("tbl", tbl.table_name)
        table_id_by_name[tbl.table_name.lower()] = tid
        col_preview = ", ".join(c.name for c in tbl.columns[:6])
        ontology.upsert_entity(
            OntologyEntity(
                id=tid,
                name=f"Table: {tbl.table_name}",
                kind=OntologyEntityKind.DATA_ASSET,
                technology=tbl.dialect,
                description=f"{len(tbl.columns)} columns ({col_preview})"
                if col_preview
                else f"Table {tbl.table_name}",
                parent_id=primary_db.id,
                provenance=[tbl.source_file] if tbl.source_file else [],
                code_evidence=[tbl.source_file] if tbl.source_file else [],
                confidence=0.95,
                attributes={"hierarchy_level": "table", "db_schema": tbl.model_dump()},
            )
        )
        ontology.upsert_relation(
            OntologyRelation(
                id=f"rel-{tid}-partof-{primary_db.id}",
                source_id=tid,
                target_id=primary_db.id,
                predicate=RelationPredicate.PART_OF,
                provenance=[tbl.source_file] if tbl.source_file else [],
                code_evidence=[tbl.source_file] if tbl.source_file else [],
            )
        )

    # Emit foreign-key relations between discovered tables
    for tbl in tables:
        src_id = table_id_by_name.get(tbl.table_name.lower())
        if not src_id:
            continue
        for fk in tbl.foreign_keys:
            tgt_id = table_id_by_name.get(fk.get("target_table", "").lower())
            if tgt_id and tgt_id != src_id:
                ontology.upsert_relation(
                    OntologyRelation(
                        id=f"rel-fk-{src_id}-{tgt_id}",
                        source_id=src_id,
                        target_id=tgt_id,
                        predicate=RelationPredicate.DEPENDS_ON,
                        protocol="FK",
                        description=f"Foreign key {fk.get('column', '')} -> {fk.get('references', '')}",
                        provenance=[tbl.source_file] if tbl.source_file else [],
                        code_evidence=[tbl.source_file] if tbl.source_file else [],
                    )
                )

    ontology.metadata["database_schemas"] = schema_payload
    return schema_payload

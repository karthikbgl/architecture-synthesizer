"""Dual-Lens Architecture Analyzer: Pass 1 (Tech Lens), Pass 2 (Business Domain Lens), Pass 3 (Alignment)."""

from __future__ import annotations

import ast
import json
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from pydantic import BaseModel, Field

from archsynth.domain.models import IngestedArtifact
from archsynth.plugins.base import LLMProviderPlugin

TECH_SUFFIXES = re.compile(
    r"(Service|Controller|Manager|Handler|Repository|Repo|DAO|DTO|Schema|Model|"
    r"View|Router|Factory|Builder|Strategy|Provider|Adapter|Helper|Utils|Base|"
    r"Mixin|UseCase|Impl|Client|Worker|Consumer|Producer|Endpoint)$"
)

LAYERED_FOLDERS: Set[str] = {
    "controllers",
    "services",
    "models",
    "repositories",
    "repos",
    "views",
    "routers",
    "routes",
    "schemas",
    "handlers",
    "dao",
}
HEXAGONAL_FOLDERS: Set[str] = {"domain", "application", "infrastructure", "adapters", "ports"}
ROOT_WRAPPERS: Set[str] = {"src", "app", "lib", "pkg", "backend", "server", "api"}
IGNORED_PARTS: Set[str] = {
    ".git",
    "venv",
    ".venv",
    "__pycache__",
    "tests",
    "test",
    "__tests__",
    "migrations",
    "alembic",
    "node_modules",
    "dist",
    "build",
}
HTTP_INFRA_IMPORTS: Set[str] = {"fastapi", "flask", "starlette", "django.http", "aiohttp", "werkzeug"}
SQL_INFRA_IMPORTS: Set[str] = {"psycopg", "psycopg2", "sqlite3", "pymysql", "pymongo", "sqlalchemy"}
REPO_METHOD_HINTS: Set[str] = {"get_by_id", "save", "find_all", "delete_by_id", "find_by_id", "upsert"}
EVENT_DECORATOR_HINTS: Tuple[str, ...] = ("event_handler", "celery.task", "shared_task", "on_event")
DOMAIN_LAYER_HINTS: Set[str] = {"domain", "models", "entities", "core", "services"}
GOD_OBJECT_METHOD_THRESHOLD = 10

DUAL_LENS_SYSTEM_PROMPT = (
    "You are a principal enterprise architect. Analyze the extracted codebase metadata and produce "
    "strict JSON with two views and a reconciliation: "
    "'business_domains' (list of {domain_name, business_problem, primary_actor, core_nouns[], "
    "physical_folders[]}), 'tech_architecture_summary' (string), and 'alignment_notes' (string[]). "
    "Ignore physical folder boundaries when grouping business_domains."
)


class ExtractedClassLens(BaseModel):
    """AST-extracted class metadata carrying both technical patterns and stripped domain nouns."""

    file: str
    folder_group: str
    raw_name: str
    inferred_domain_noun: str
    docstring: str = ""
    bases: List[str] = Field(default_factory=list)
    decorators: List[str] = Field(default_factory=list)
    detected_tech_patterns: List[str] = Field(default_factory=list)
    attributes: List[str] = Field(default_factory=list)
    method_verbs: List[str] = Field(default_factory=list)
    leaky_imports: List[str] = Field(default_factory=list)


class TechLensReport(BaseModel):
    """Pass 1 output: physical repo topology, abstraction patterns, and structural smells."""

    topology_style: (
        str  # layered_technical | hexagonal_clean | vertical_slice_domain | microservices | hybrid
    )
    top_level_folders: List[str] = Field(default_factory=list)
    dominant_patterns: Dict[str, int] = Field(default_factory=dict)
    anemic_models: List[str] = Field(default_factory=list)
    god_objects: List[str] = Field(default_factory=list)
    leaky_abstractions: List[Dict[str, Any]] = Field(default_factory=list)
    extracted_classes: int = 0


class BusinessDomainCluster(BaseModel):
    """Pass 2 output: folder-agnostic business domain inferred from nouns, verbs, and docstrings."""

    domain_name: str
    business_problem: str = ""
    primary_actor: str = "User / Operator"
    core_nouns: List[str] = Field(default_factory=list)
    method_verbs: List[str] = Field(default_factory=list)
    physical_folders: List[str] = Field(default_factory=list)
    files: List[str] = Field(default_factory=list)
    classes: List[str] = Field(default_factory=list)


class BusinessDomainLensReport(BaseModel):
    """Pass 2 aggregate output: cohesive business domains discovered independent of folder structure."""

    domains: List[BusinessDomainCluster] = Field(default_factory=list)
    ubiquitous_nouns: List[str] = Field(default_factory=list)


class AlignmentDiagnosis(BaseModel):
    """Pass 3 reconciliation row mapping one Business Domain or physical module to structural friction."""

    subject: str
    diagnosis: str  # aligned_bounded_context | scattered_domain | overloaded_service | leaky_abstraction
    severity: str = "info"  # info | warning | high
    physical_folders: List[str] = Field(default_factory=list)
    business_domains: List[str] = Field(default_factory=list)
    evidence: List[str] = Field(default_factory=list)
    recommendation: str = ""


class AlignmentMatrixReport(BaseModel):
    """Pass 3 output: Business-vs-Tech alignment matrix and architectural friction diagnostics."""

    alignment_score: float = 1.0
    aligned_count: int = 0
    scattered_domains: int = 0
    overloaded_services: int = 0
    leaky_abstraction_count: int = 0
    diagnostics: List[AlignmentDiagnosis] = Field(default_factory=list)
    summary_notes: List[str] = Field(default_factory=list)


class DualLensAnalysis(BaseModel):
    """Combined 3-pass Dual-Lens output (Tech Lens + Business Domain Lens + Reconciliation)."""

    tech_lens: TechLensReport
    business_domain_lens: BusinessDomainLensReport
    alignment_matrix: AlignmentMatrixReport


def clean_domain_term(name: str) -> str:
    """Strip technical pattern suffixes to reveal the core business noun."""
    cleaned = name
    for _ in range(2):
        updated = TECH_SUFFIXES.sub("", cleaned)
        if updated == cleaned or not updated:
            break
        cleaned = updated
    words = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z]|$)", cleaned)
    return " ".join(words) if words else name


def _extract_folder_group(rel_path: str) -> Tuple[str, str]:
    """Return (folder_group, top_dir) skipping generic root wrappers like `src/` or `app/`."""
    parts = [p for p in rel_path.replace("\\", "/").split("/") if p]
    if len(parts) <= 1:
        return "root", "root"
    idx = 0
    while idx < len(parts) - 2 and parts[idx].lower() in ROOT_WRAPPERS:
        idx += 1
    return parts[idx], parts[idx]


def classify_directory_topology(folders: Sequence[str], deployment_boundaries: int = 1) -> str:
    """Pass 1: Classify physical repository layout from top-level folder names."""
    lowered = {f.lower() for f in folders if f and f != "root"}
    if deployment_boundaries >= 2:
        return "microservices"
    if len(lowered & HEXAGONAL_FOLDERS) >= 2:
        return "hexagonal_clean"
    if len(lowered & LAYERED_FOLDERS) >= 2:
        return "layered_technical"
    if len(lowered) >= 2:
        return "vertical_slice_domain"
    return "hybrid_monolith"


def _detect_class_patterns(
    node: ast.ClassDef,
    bases: List[str],
    methods: List[str],
    decorators: List[str],
    attributes: List[str],
    file_imports: Set[str],
) -> List[str]:
    patterns: List[str] = []
    name = node.name
    if any(s in name for s in ("Repository", "Repo", "DAO", "Model", "Schema")) or (
        set(methods) & REPO_METHOD_HINTS
    ):
        patterns.append("Persistence / Data Modeling")
    if any(s in name for s in ("Service", "Manager", "UseCase")):
        patterns.append("Application / Business Logic")
    if any(s in name for s in ("Controller", "Router", "View", "Handler", "Endpoint")):
        patterns.append("Interface / Transport")
    if any(s in name for s in ("Factory", "Builder", "Strategy", "Adapter", "Provider")) or any(
        b in ("ABC", "Protocol") for b in bases
    ):
        patterns.append("Design Pattern (GoF)")
    if any(h in d.lower() for d in decorators for h in EVENT_DECORATOR_HINTS) or (
        file_imports & {"kafka", "pika", "celery"}
    ):
        patterns.append("Event-Driven / Pub-Sub")
    if not methods and attributes:
        patterns.append("Anemic Data Structure / DTO")
    if len(methods) >= GOD_OBJECT_METHOD_THRESHOLD:
        patterns.append("God Object")
    return patterns


def _find_leaky_imports(folder_group: str, rel_path: str, imports: Sequence[str]) -> List[str]:
    """Flag domain/model/service files directly importing HTTP or low-level SQL primitives."""
    path_tokens = {p.lower() for p in rel_path.replace("\\", "/").split("/")}
    if not (path_tokens & DOMAIN_LAYER_HINTS) and folder_group.lower() not in DOMAIN_LAYER_HINTS:
        return []
    leaks: List[str] = []
    for imp in imports:
        root = imp.split(".")[0].lower()
        lower_imp = imp.lower()
        if root in HTTP_INFRA_IMPORTS or lower_imp in HTTP_INFRA_IMPORTS:
            leaks.append(f"http:{imp}")
        elif root in SQL_INFRA_IMPORTS:
            leaks.append(f"sql:{imp}")
    return sorted(set(leaks))


def _visit_python_module(rel_path: str, source: str) -> Tuple[List[ExtractedClassLens], str]:
    """Parse one Python source file into ExtractedClassLens items and its folder group."""
    folder_group, _ = _extract_folder_group(rel_path)
    try:
        tree = ast.parse(source, filename=rel_path)
    except SyntaxError:
        return [], folder_group

    imports: List[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module)

    import_roots = {imp.split(".")[0].lower() for imp in imports}
    leaky = _find_leaky_imports(folder_group, rel_path, imports)
    extracted: List[ExtractedClassLens] = []

    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        bases = [ast.unparse(b) for b in node.bases]
        decorators = [ast.unparse(d) for d in node.decorator_list]
        docstring = (ast.get_docstring(node) or "").strip()
        methods: List[str] = []
        method_decorators: List[str] = list(decorators)
        attributes: List[str] = []
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not item.name.startswith("__"):
                    methods.append(item.name)
                    method_decorators.extend(ast.unparse(d) for d in item.decorator_list)
            elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                attributes.append(f"{item.target.id}: {ast.unparse(item.annotation)}")

        patterns = _detect_class_patterns(node, bases, methods, method_decorators, attributes, import_roots)
        extracted.append(
            ExtractedClassLens(
                file=rel_path,
                folder_group=folder_group,
                raw_name=node.name,
                inferred_domain_noun=clean_domain_term(node.name),
                docstring=docstring[:240],
                bases=bases,
                decorators=decorators,
                detected_tech_patterns=patterns,
                attributes=attributes[:12],
                method_verbs=methods[:15],
                leaky_imports=leaky,
            )
        )
    return extracted, folder_group


def _cluster_business_domains_deterministic(
    classes: Sequence[ExtractedClassLens],
) -> BusinessDomainLensReport:
    """Pass 2 (Deterministic): Group classes by stripped domain noun root, ignoring folder layout."""
    buckets: Dict[str, List[ExtractedClassLens]] = defaultdict(list)
    nouns: Set[str] = set()
    for cls in classes:
        noun = cls.inferred_domain_noun.strip()
        if not noun or len(noun) < 2:
            continue
        nouns.add(noun)
        root_key = noun.split()[0].lower()
        buckets[root_key].append(cls)

    domains: List[BusinessDomainCluster] = []
    for root_key, items in sorted(buckets.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        core_nouns = sorted({c.inferred_domain_noun for c in items})
        verbs = sorted({v for c in items for v in c.method_verbs})[:12]
        folders = sorted({c.folder_group for c in items})
        files = sorted({c.file for c in items})
        cls_names = sorted({c.raw_name for c in items})
        doc = next((c.docstring for c in items if c.docstring), "")
        problem = doc or (
            f"Manages {', '.join(core_nouns[:3])} lifecycle operations"
            + (f" ({', '.join(verbs[:4])})." if verbs else ".")
        )
        domains.append(
            BusinessDomainCluster(
                domain_name=f"{root_key.title()} Domain",
                business_problem=problem[:240],
                core_nouns=core_nouns,
                method_verbs=verbs,
                physical_folders=folders,
                files=files,
                classes=cls_names,
            )
        )
    return BusinessDomainLensReport(
        domains=domains[:12],
        ubiquitous_nouns=sorted(nouns)[:40],
    )


def _refine_domains_with_llm(
    tech_lens: TechLensReport,
    business_lens: BusinessDomainLensReport,
    llm_provider: LLMProviderPlugin,
    llm_config: Optional[Dict[str, Any]],
) -> Tuple[BusinessDomainLensReport, List[str]]:
    """Optionally ask the LLM to synthesize 3-7 cohesive business domains and alignment notes."""
    payload = {
        "tech_topology": tech_lens.model_dump(),
        "candidate_domains": [d.model_dump() for d in business_lens.domains[:12]],
        "ubiquitous_nouns": business_lens.ubiquitous_nouns[:30],
    }
    raw = llm_provider.complete(
        prompt=f"Produce Dual-Lens Business Domain & Tech Alignment JSON:\n\n{json.dumps(payload, indent=2)}",
        system_prompt=DUAL_LENS_SYSTEM_PROMPT,
        config=llm_config,
    )
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        return business_lens, []
    if not isinstance(parsed, dict):
        return business_lens, []

    notes = [str(n).strip() for n in (parsed.get("alignment_notes") or []) if str(n).strip()][:8]
    raw_domains = parsed.get("business_domains")
    if not isinstance(raw_domains, list) or not raw_domains:
        return business_lens, notes

    refined: List[BusinessDomainCluster] = []
    for item in raw_domains[:10]:
        if not isinstance(item, dict) or not item.get("domain_name"):
            continue
        refined.append(
            BusinessDomainCluster(
                domain_name=str(item["domain_name"]).strip(),
                business_problem=str(item.get("business_problem") or "").strip(),
                primary_actor=str(item.get("primary_actor") or "User / Operator").strip(),
                core_nouns=[str(x) for x in (item.get("core_nouns") or []) if str(x).strip()],
                physical_folders=[str(x) for x in (item.get("physical_folders") or []) if str(x).strip()],
            )
        )
    if refined:
        return (
            BusinessDomainLensReport(domains=refined, ubiquitous_nouns=business_lens.ubiquitous_nouns),
            notes,
        )
    return business_lens, notes


def reconcile_lenses(
    tech_lens: TechLensReport,
    business_lens: BusinessDomainLensReport,
    llm_notes: Optional[Sequence[str]] = None,
) -> AlignmentMatrixReport:
    """Pass 3: Cross-reference Business Domains against Physical Folders to diagnose structural friction."""
    diagnostics: List[AlignmentDiagnosis] = []
    folder_to_domains: Dict[str, Set[str]] = defaultdict(set)
    aligned = 0
    scattered = 0

    for dom in business_lens.domains:
        folders = sorted({f for f in dom.physical_folders if f})
        for f in folders:
            folder_to_domains[f].add(dom.domain_name)

        if len(folders) >= 3:
            scattered += 1
            diagnostics.append(
                AlignmentDiagnosis(
                    subject=dom.domain_name,
                    diagnosis="scattered_domain",
                    severity="warning",
                    physical_folders=folders,
                    business_domains=[dom.domain_name],
                    evidence=dom.files[:6],
                    recommendation=(
                        f"Consolidate '{dom.domain_name}' from {len(folders)} folders "
                        f"({', '.join(folders[:4])}) into a dedicated bounded-context module."
                    ),
                )
            )
        else:
            aligned += 1
            diagnostics.append(
                AlignmentDiagnosis(
                    subject=dom.domain_name,
                    diagnosis="aligned_bounded_context",
                    severity="info",
                    physical_folders=folders or ["root"],
                    business_domains=[dom.domain_name],
                    evidence=dom.files[:4],
                    recommendation="Cohesive mapping between business domain and physical boundary.",
                )
            )

    overloaded = 0
    for folder, dom_set in sorted(folder_to_domains.items()):
        if len(dom_set) >= 3:
            overloaded += 1
            diagnostics.append(
                AlignmentDiagnosis(
                    subject=f"Folder: {folder}/",
                    diagnosis="overloaded_service",
                    severity="warning",
                    physical_folders=[folder],
                    business_domains=sorted(dom_set),
                    recommendation=(
                        f"'{folder}/' hosts {len(dom_set)} distinct business domains "
                        f"({', '.join(sorted(dom_set)[:4])}); consider vertical slicing."
                    ),
                )
            )

    leaky_count = len(tech_lens.leaky_abstractions)
    for leak in tech_lens.leaky_abstractions[:6]:
        diagnostics.append(
            AlignmentDiagnosis(
                subject=str(leak.get("class_name") or leak.get("file")),
                diagnosis="leaky_abstraction",
                severity="high",
                physical_folders=[str(leak.get("folder", ""))],
                evidence=[str(leak.get("file", ""))],
                recommendation=(
                    f"Remove direct infrastructure imports ({', '.join(leak.get('imports', []))}) "
                    "from domain logic behind a port/adapter interface."
                ),
            )
        )

    total_checks = max(1, aligned + scattered + overloaded + leaky_count)
    score = round(max(0.0, min(1.0, aligned / total_checks)), 2)
    return AlignmentMatrixReport(
        alignment_score=score,
        aligned_count=aligned,
        scattered_domains=scattered,
        overloaded_services=overloaded,
        leaky_abstraction_count=leaky_count,
        diagnostics=diagnostics,
        summary_notes=list(llm_notes or []),
    )


def _build_tech_lens(
    all_classes: Sequence[ExtractedClassLens],
    folders: Set[str],
    deployment_boundaries: int,
) -> TechLensReport:
    """Aggregate Pass 1 Tech Lens metrics (topology, patterns, anemic DTOs, God Objects, leaks)."""
    pattern_counts: Dict[str, int] = defaultdict(int)
    anemic: List[str] = []
    gods: List[str] = []
    leaks: List[Dict[str, Any]] = []
    for cls in all_classes:
        for pat in cls.detected_tech_patterns:
            pattern_counts[pat] += 1
        if "Anemic Data Structure / DTO" in cls.detected_tech_patterns:
            anemic.append(cls.raw_name)
        if "God Object" in cls.detected_tech_patterns:
            gods.append(cls.raw_name)
        if cls.leaky_imports:
            leaks.append(
                {
                    "class_name": cls.raw_name,
                    "file": cls.file,
                    "folder": cls.folder_group,
                    "imports": cls.leaky_imports,
                }
            )
    return TechLensReport(
        topology_style=classify_directory_topology(sorted(folders), deployment_boundaries),
        top_level_folders=sorted(folders),
        dominant_patterns=dict(sorted(pattern_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
        anemic_models=sorted(set(anemic))[:20],
        god_objects=sorted(set(gods))[:10],
        leaky_abstractions=leaks[:15],
        extracted_classes=len(all_classes),
    )


def run_dual_lens_analysis(
    artifacts: Sequence[IngestedArtifact],
    deployment_boundaries: int = 1,
    llm_provider: Optional[LLMProviderPlugin] = None,
    llm_config: Optional[Dict[str, Any]] = None,
) -> DualLensAnalysis:
    """Execute the 3-pass Dual-Lens Pipeline (Tech Lens -> Business Domain Lens -> Reconciliation)."""
    all_classes: List[ExtractedClassLens] = []
    folders: Set[str] = set()

    for art in artifacts:
        if art.artifact_type != "code":
            continue
        rel = art.title.strip().lstrip("./")
        parts = [p for p in rel.replace("\\", "/").split("/") if p]
        if any(p in IGNORED_PARTS for p in parts):
            continue
        if rel.lower().endswith(".py"):
            extracted, folder_group = _visit_python_module(rel, art.content)
            all_classes.extend(extracted)
            if folder_group != "root":
                folders.add(folder_group)
        elif len(parts) > 1:
            folder_group, _ = _extract_folder_group(rel)
            if folder_group != "root":
                folders.add(folder_group)

    tech_lens = _build_tech_lens(all_classes, folders, deployment_boundaries)
    business_lens = _cluster_business_domains_deterministic(all_classes)
    llm_notes: List[str] = []
    if llm_provider is not None and all_classes:
        business_lens, llm_notes = _refine_domains_with_llm(
            tech_lens, business_lens, llm_provider, llm_config
        )

    alignment = reconcile_lenses(tech_lens, business_lens, llm_notes=llm_notes)
    return DualLensAnalysis(
        tech_lens=tech_lens,
        business_domain_lens=business_lens,
        alignment_matrix=alignment,
    )

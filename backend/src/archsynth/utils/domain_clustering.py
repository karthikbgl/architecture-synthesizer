"""Programmatic microservice / bounded-context clustering by deployment, imports, and data ownership."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Set

from archsynth.domain.models import IngestedArtifact
from archsynth.utils.boundary_extractor import (
    StructuralFileDigest,
    extract_structural_digest,
)

ROOT_MONOLITH_BUCKETS: Set[str] = {"src", "lib", "app", "pkg", "internal", "packages", "services", "apps"}


@dataclass
class ServiceBoundaryPacket:
    """Compressed, noise-free boundary packet for one logical microservice or domain."""

    service_id: str
    service_name: str
    boundary_path: str
    boundary_signals: List[str] = field(default_factory=list)
    technology: str = ""
    digests: List[StructuralFileDigest] = field(default_factory=list)
    exposed_apis: List[str] = field(default_factory=list)
    consumed_apis: List[str] = field(default_factory=list)
    published_events: List[str] = field(default_factory=list)
    subscribed_events: List[str] = field(default_factory=list)
    owned_data_entities: List[str] = field(default_factory=list)
    depends_on_services: List[str] = field(default_factory=list)
    anchor_docs: List[str] = field(default_factory=list)
    internal_coupling_ratio: float = 1.0

    def render_stage1_context(self, max_chars: int = 4500) -> str:
        """Render ONLY stripped interfaces, README/ADR anchors, and contracts for Stage-1 Map LLM."""
        header = [
            f"Service: {self.service_name} (path: {self.boundary_path or '/'})",
            f"Boundary Signals: {', '.join(self.boundary_signals) or 'domain-cluster'}",
            f"Technology: {self.technology or 'Mixed'}",
            f"Owned Data Entities: {', '.join(self.owned_data_entities[:12]) or 'None'}",
            f"Detected Service Dependencies: {', '.join(self.depends_on_services[:10]) or 'None'}",
            "",
        ]
        # Prioritize non-code business anchors & API contracts before code interface skeletons
        role_order = {
            "anchor_doc": 0,
            "api_contract": 1,
            "infra_manifest": 2,
            "public_interface": 3,
            "domain_code": 4,
        }
        ordered = sorted(self.digests, key=lambda d: (role_order.get(d.role, 9), d.path))
        chunks = list(header)
        used = sum(len(line) for line in chunks)
        for digest in ordered:
            snippet = digest.to_compressed_prompt()
            if used + len(snippet) > max_chars:
                break
            chunks.append(snippet)
            used += len(snippet) + 2
        return "\n".join(chunks)


@dataclass
class RepositoryBoundaryMap:
    """Complete deterministic clustering result before Stage-1/Stage-2 LLM invocation."""

    services: List[ServiceBoundaryPacket]
    root_anchors: List[StructuralFileDigest]
    total_files_scanned: int
    noise_files_filtered: int
    raw_chars: int
    compressed_chars: int
    data_ownership_map: Dict[str, str] = field(default_factory=dict)

    @property
    def compression_ratio(self) -> float:
        if self.raw_chars <= 0:
            return 0.0
        return round(max(0.0, 1.0 - (self.compressed_chars / self.raw_chars)), 2)


def _dir_of(path: str) -> str:
    return path.rsplit("/", 1)[0] if "/" in path else ""


def _human_service_name(boundary_path: str, project_name: str) -> str:
    if not boundary_path:
        return project_name
    leaf = boundary_path.rsplit("/", 1)[-1]
    return leaf.replace("-", " ").replace("_", " ").title()


def _detect_deployment_boundaries(digests: Sequence[StructuralFileDigest]) -> Dict[str, List[str]]:
    """Treat each directory containing Dockerfile/package.json/pom.xml/go.mod/pyproject.toml as a service."""
    boundaries: Dict[str, List[str]] = {}
    for d in digests:
        if d.boundary_marker:
            folder = _dir_of(d.path)
            boundaries.setdefault(folder, []).append(d.boundary_marker)
    # If there are sub-directory service boundaries, drop the repo root wrapper if only compose lives there
    sub_dirs = {b for b in boundaries if b != ""}
    if sub_dirs and "" in boundaries:
        root_markers = set(boundaries[""])
        if root_markers <= {"docker-compose.yml", "docker-compose.yaml"}:
            boundaries.pop("", None)
    return boundaries


def _infer_monolith_domain_bucket(path: str) -> str:
    """Cluster a single-boundary repository into logical domains by folder/module prefix."""
    parts = [p for p in path.split("/") if p]
    if len(parts) <= 1:
        return ""
    if parts[0].lower() in ROOT_MONOLITH_BUCKETS and len(parts) >= 3:
        return f"{parts[0]}/{parts[1]}"
    return parts[0]


def _match_service_boundary(path: str, sorted_boundaries: List[str]) -> str:
    for boundary in sorted_boundaries:
        if boundary == "":
            return ""
        if path == boundary or path.startswith(f"{boundary}/"):
            return boundary
    return ""


def _compute_coupling_and_dependencies(
    packets: Dict[str, ServiceBoundaryPacket],
) -> None:
    """Build static import/infra dependency graph across clustered services."""
    # Map module tokens & service slugs to service_id for cross-service import detection
    token_to_service: Dict[str, str] = {}
    for svc_id, pkt in packets.items():
        leaf = pkt.boundary_path.rsplit("/", 1)[-1].lower() if pkt.boundary_path else pkt.service_name.lower()
        for tok in {leaf, leaf.replace("-", "_"), pkt.service_name.lower().replace(" ", "_")}:
            if len(tok) >= 3:
                token_to_service[tok] = svc_id

    for svc_id, pkt in packets.items():
        internal_edges = 0
        external_edges = 0
        deps: Set[str] = set()
        for d in pkt.digests:
            for imp in d.imports:
                root_tok = imp.split(".")[0].split("/")[-1].lower().replace("-", "_")
                target_svc = token_to_service.get(root_tok)
                if target_svc == svc_id:
                    internal_edges += 1
                elif target_svc is not None:
                    external_edges += 1
                    deps.add(packets[target_svc].service_name)
            for src_name, dst_name in d.infra_dependencies:
                dst_slug = dst_name.lower().replace("-", "_")
                target_svc = token_to_service.get(dst_slug)
                if target_svc and target_svc != svc_id:
                    deps.add(packets[target_svc].service_name)
                elif dst_name.lower() != src_name.lower():
                    deps.add(dst_name)
        total = internal_edges + external_edges
        pkt.internal_coupling_ratio = round(internal_edges / total, 2) if total > 0 else 1.0
        pkt.depends_on_services = sorted(deps)


def cluster_repository_boundaries(
    project_name: str,
    artifacts: Sequence[IngestedArtifact],
) -> RepositoryBoundaryMap:
    """Filter noise, extract AST/contract digests, and group into logical microservices/domains."""
    digests = [extract_structural_digest(art) for art in artifacts]
    raw_chars = sum(d.original_chars for d in digests)
    noise_count = sum(1 for d in digests if d.role == "noise")
    active = [d for d in digests if d.role != "noise"]

    deployment_boundaries = _detect_deployment_boundaries(active)
    root_anchors = [d for d in active if d.role == "anchor_doc" and "/" not in d.path]

    # Decide grouping keys: explicit deployment boundaries first, else modular domain folders
    sub_boundaries = [b for b in deployment_boundaries if b != ""]
    use_deployment_boundaries = len(sub_boundaries) >= 1
    sorted_boundaries = sorted(deployment_boundaries.keys(), key=len, reverse=True)

    packets_by_path: Dict[str, ServiceBoundaryPacket] = {}
    for d in active:
        if use_deployment_boundaries:
            b_path = _match_service_boundary(d.path, sorted_boundaries)
            signals = deployment_boundaries.get(b_path, ["root-context"])
        else:
            b_path = _infer_monolith_domain_bucket(d.path) if d.artifact_type == "code" else ""
            signals = deployment_boundaries.get("", ["domain-cluster"])

        if b_path not in packets_by_path:
            svc_name = _human_service_name(b_path, project_name)
            svc_id = f"svc-{b_path.replace('/', '-')}" if b_path else "svc-root"
            packets_by_path[b_path] = ServiceBoundaryPacket(
                service_id=svc_id,
                service_name=svc_name,
                boundary_path=b_path,
                boundary_signals=sorted(set(signals)),
            )
        packets_by_path[b_path].digests.append(d)

    # Aggregate interfaces, events, anchor docs, and data ownership per service packet
    data_ownership: Dict[str, str] = {}
    for pkt in packets_by_path.values():
        techs: List[str] = []
        apis: Set[str] = set()
        consumed: Set[str] = set()
        pub: Set[str] = set()
        sub: Set[str] = set()
        tables: Set[str] = set()
        anchors: List[str] = []
        for d in pkt.digests:
            if d.technology and d.technology != "Documentation":
                techs.append(d.technology)
            apis.update(d.exposed_apis)
            consumed.update(d.consumed_apis)
            pub.update(d.published_events)
            sub.update(d.subscribed_events)
            for tbl in d.owned_tables:
                tables.add(tbl)
                data_ownership.setdefault(tbl, pkt.service_name)
            if d.role in {"anchor_doc", "api_contract"}:
                anchors.append(d.path)
        pkt.technology = techs[0] if techs else "Application Service"
        pkt.exposed_apis = sorted(apis)
        pkt.consumed_apis = sorted(consumed)
        pkt.published_events = sorted(pub)
        pkt.subscribed_events = sorted(sub)
        pkt.owned_data_entities = sorted(tables)
        pkt.anchor_docs = sorted(set(anchors))

    # Merge empty root packet if sub-services exist and root only holds repo-level README/compose
    packets_by_id = {p.service_id: p for p in packets_by_path.values()}
    _compute_coupling_and_dependencies(packets_by_id)

    ordered_services = sorted(packets_by_path.values(), key=lambda p: (p.boundary_path == "", p.service_name))
    compressed_chars = sum(len(s.render_stage1_context()) for s in ordered_services)

    return RepositoryBoundaryMap(
        services=ordered_services,
        root_anchors=root_anchors,
        total_files_scanned=len(artifacts),
        noise_files_filtered=noise_count,
        raw_chars=raw_chars,
        compressed_chars=compressed_chars,
        data_ownership_map=data_ownership,
    )

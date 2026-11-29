"""Built-in 5-stage semantic ontology engine (Discover -> Ground -> Validate -> Expose -> Learn)."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple, Type

from pydantic import BaseModel, Field

from archsynth.domain.models import IngestedArtifact
from archsynth.domain.ontology import (
    ArchitectureOntology,
    BusinessTerm,
    OntologyEntity,
    OntologyEntityKind,
    OntologyQueryResult,
    OntologyRelation,
    OntologyValidationReport,
    RelationPredicate,
    slugify_id,
)
from archsynth.plugins.analyzers.db_schema_parser import discover_database_schemas
from archsynth.plugins.analyzers.doc_contract_parser import parse_documentation_tracks
from archsynth.plugins.analyzers.drift_reconciler import reconcile_architecture_drift
from archsynth.plugins.analyzers.fact_manifest import build_fact_manifest
from archsynth.plugins.analyzers.hierarchy_builder import build_recursive_code_hierarchy
from archsynth.plugins.analyzers.static_code import analyze_code_artifact
from archsynth.plugins.analyzers.static_doc import analyze_text_artifact
from archsynth.plugins.analyzers.treesitter_networkx_analyzer import (
    analyze_codebase_with_treesitter_networkx,
)
from archsynth.plugins.base import LLMProviderPlugin, OntologyPlugin, SkillPlugin
from archsynth.skills.loader import load_builtin_skills
from archsynth.utils.architecture_lenses import classify_architecture_lenses
from archsynth.utils.map_reduce_pipeline import run_two_stage_map_reduce
from archsynth.utils.read_profile import build_read_profile, infer_read_method, normalize_read_channel

LLM_EXTRACT_SYSTEM_PROMPT = (
    "You are an enterprise architecture ontology extractor. Return ONLY strict JSON with keys "
    "'entities' (list of {name, kind, description, technology}), "
    "'relations' (list of {source, target, predicate, description, protocol}), "
    "and 'business_terms' (list of {term, definition})."
)


class NativeOntologyConfig(BaseModel):
    """Configuration for the built-in semantic architecture ontology engine."""

    enable_llm_enrichment: bool = Field(
        default=True,
        description="Enrich deterministic static analysis using the configured LLM provider.",
    )
    auto_link_terms: bool = Field(
        default=True,
        description="Automatically link discovered business terms to matching architecture entities.",
    )
    use_boundary_map_reduce: bool = Field(
        default=True,
        description=(
            "Filter utility/test noise, cluster microservices/domains programmatically, and run "
            "two-stage Map-Reduce LLM summarization before system synthesis."
        ),
    )
    disabled_skills: List[str] = Field(
        default_factory=list,
        description="Skill IDs to disable during Map-Reduce architectural detection.",
    )
    code_analyzer: Literal["static_ast", "treesitter_networkx", "hybrid"] = Field(
        default="static_ast",
        description=(
            "Source code analyzer: 'static_ast' (default multi-language AST), "
            "'treesitter_networkx' (polyglot Tree-sitter + NetworkX code graph, centrality & communities), "
            "or 'hybrid' (both combined)."
        ),
    )


class NativeGraphOntologyPlugin(OntologyPlugin):
    """Built-in hybrid ontology builder combining static code/doc analyzers and pluggable LLMs."""

    name = "native_graph"
    display_name = "Native Semantic Ontology Engine"
    description = (
        "Zero-dependency 5-stage architecture ontology engine (Discover, Ground, Validate, Query, Learn)."
    )
    config_model: Type[BaseModel] = NativeOntologyConfig

    def __init__(self, skills: Optional[Sequence[SkillPlugin]] = None) -> None:
        self._skills: List[SkillPlugin] = list(skills) if skills is not None else load_builtin_skills()

    @staticmethod
    def _run_optional_code_analyzers(
        parsed: NativeOntologyConfig,
        artifacts: Sequence[IngestedArtifact],
        ontology: ArchitectureOntology,
        root_system_id: str,
    ) -> None:
        if parsed.code_analyzer in {"treesitter_networkx", "hybrid"}:
            ontology.metadata["networkx_code_graph"] = analyze_codebase_with_treesitter_networkx(
                artifacts=artifacts,
                ontology=ontology,
                root_system_id=root_system_id,
            )

    def discover(
        self,
        project_id: str,
        project_name: str,
        artifacts: Sequence[IngestedArtifact],
        existing: Optional[ArchitectureOntology] = None,
        llm_provider: Optional[LLMProviderPlugin] = None,
        llm_config: Optional[Dict[str, Any]] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> ArchitectureOntology:
        parsed = NativeOntologyConfig.model_validate(config or {})
        ontology = (
            existing.model_copy(deep=True)
            if existing is not None
            else ArchitectureOntology(
                project_id=project_id,
                project_name=project_name,
                engine=self.name,
            )
        )
        ontology.version = (existing.version + 1) if existing is not None else 1
        ontology.engine = self.name

        root_system_id = slugify_id("sys", project_name)
        ontology.upsert_entity(
            OntologyEntity(
                id=root_system_id,
                name=project_name,
                kind=OntologyEntityKind.SYSTEM,
                description=ontology.description or f"Primary software system for {project_name}",
                provenance=["project"],
                confidence=1.0,
            )
        )

        images_for_llm: List[Tuple[str, str]] = []
        prompt_snippets: List[str] = []
        processed_artifacts: List[Dict[str, Any]] = []
        code_files: List[str] = []
        docs_processed: List[str] = []
        diagrams_processed: List[str] = []
        conversations_processed: List[str] = []

        has_code_artifacts = any(a.artifact_type == "code" for a in artifacts)
        use_map_reduce = parsed.use_boundary_map_reduce and has_code_artifacts

        for artifact in artifacts:
            if artifact.artifact_type == "code":
                if not use_map_reduce:
                    analyze_code_artifact(artifact, ontology, root_system_id)
                code_files.append(artifact.title)
            else:
                analyze_text_artifact(artifact, ontology, root_system_id)
                if artifact.artifact_type in {"document", "wiki"}:
                    docs_processed.append(artifact.title)
                elif artifact.artifact_type == "diagram":
                    diagrams_processed.append(artifact.title)
                elif artifact.artifact_type == "conversation":
                    conversations_processed.append(artifact.title)

            processed_artifacts.append(
                {
                    "title": artifact.title,
                    "artifact_type": artifact.artifact_type,
                    "read_channel": str(
                        artifact.metadata.get("read_channel")
                        or normalize_read_channel(artifact.artifact_type)
                    ),
                    "read_method": infer_read_method(artifact),
                    "plugin_name": artifact.plugin_name,
                    "location": artifact.location,
                    "char_count": len(artifact.content),
                    "source_id": artifact.source_id,
                }
            )

            if artifact.metadata.get("image_base64"):
                images_for_llm.append((artifact.mime_type, str(artifact.metadata["image_base64"])))
            if not use_map_reduce:
                prompt_snippets.append(
                    f"### {artifact.title} ({artifact.artifact_type})\n{artifact.content[:1200]}"
                )

        doc_ctx = parse_documentation_tracks(artifacts, ontology, root_system_id)
        fact_manifest = build_fact_manifest(artifacts, ontology, root_system_id)
        discover_database_schemas(artifacts, ontology, root_system_id)

        if has_code_artifacts:
            ontology.metadata["hierarchy_summary"] = build_recursive_code_hierarchy(
                artifacts=artifacts,
                ontology=ontology,
                root_system_id=root_system_id,
            )
            self._run_optional_code_analyzers(parsed, artifacts, ontology, root_system_id)

        if use_map_reduce:
            domain_map = run_two_stage_map_reduce(
                project_name=project_name,
                artifacts=artifacts,
                ontology=ontology,
                root_system_id=root_system_id,
                llm_provider=llm_provider if parsed.enable_llm_enrichment else None,
                llm_config=llm_config,
                images_base64=images_for_llm or None,
                skills=self._skills,
                disabled_skills=parsed.disabled_skills,
                doc_prior_context=doc_ctx.prior_prompt_context,
                fact_manifest_summary={
                    "commercial_sdks": fact_manifest.commercial_sdks,
                    "infra_services": fact_manifest.infra_services,
                    "pattern_tags": [t.model_dump() for t in fact_manifest.pattern_tags[:20]],
                },
            )
            ontology.metadata["domain_map"] = domain_map
        elif (
            parsed.enable_llm_enrichment and llm_provider is not None and (prompt_snippets or images_for_llm)
        ):
            self._enrich_with_llm(
                ontology=ontology,
                root_system_id=root_system_id,
                snippets=prompt_snippets,
                images_base64=images_for_llm or None,
                llm_provider=llm_provider,
                llm_config=llm_config,
            )

        reconcile_architecture_drift(ontology, fact_manifest, doc_ctx)
        ontology.metadata["lens_classifications"] = classify_architecture_lenses(
            ontology,
            llm_provider=llm_provider if parsed.enable_llm_enrichment else None,
            llm_config=llm_config,
        )

        ontology.metadata["artifact_count"] = len(artifacts)
        ontology.metadata["processed_artifacts"] = processed_artifacts
        ontology.metadata["read_profile"] = build_read_profile(artifacts)
        ontology.metadata["code_files_read"] = code_files
        ontology.metadata["docs_processed"] = docs_processed
        ontology.metadata["diagrams_processed"] = diagrams_processed
        ontology.metadata["conversations_processed"] = conversations_processed
        return self.ground(ontology, config=config)

    def ground(
        self,
        ontology: ArchitectureOntology,
        config: Optional[Dict[str, Any]] = None,
    ) -> ArchitectureOntology:
        """Link glossary business terms to matching entities and infer missing descriptions."""
        parsed = NativeOntologyConfig.model_validate(config or {})
        if parsed.auto_link_terms:
            for term in ontology.business_terms:
                term_tokens = {tok for tok in re.findall(r"[a-z0-9]+", term.term.lower()) if len(tok) > 2}
                for entity in ontology.entities:
                    haystack = f"{entity.name} {entity.description}".lower()
                    if (
                        any(tok in haystack for tok in term_tokens)
                        and entity.id not in term.linked_entity_ids
                    ):
                        term.linked_entity_ids.append(entity.id)
        for entity in ontology.entities:
            if not entity.description:
                entity.description = f"{entity.kind.value.replace('_', ' ').title()} `{entity.name}`"
        return ontology

    def validate(
        self,
        ontology: ArchitectureOntology,
        config: Optional[Dict[str, Any]] = None,
    ) -> OntologyValidationReport:
        return ontology.validate_graph()

    def query(
        self,
        ontology: ArchitectureOntology,
        question: str,
        top_k: int = 5,
        config: Optional[Dict[str, Any]] = None,
    ) -> OntologyQueryResult:
        return ontology.query(question, top_k=top_k)

    def _enrich_with_llm(
        self,
        ontology: ArchitectureOntology,
        root_system_id: str,
        snippets: List[str],
        images_base64: Optional[List[Tuple[str, str]]],
        llm_provider: LLMProviderPlugin,
        llm_config: Optional[Dict[str, Any]],
    ) -> None:
        prompt = "Analyze these architecture artifacts:\n\n" + "\n\n".join(snippets[:10])
        raw = llm_provider.complete(
            prompt=prompt,
            system_prompt=LLM_EXTRACT_SYSTEM_PROMPT,
            config=llm_config,
            images_base64=images_base64,
        )
        extracted = self._safe_parse_json(raw)
        if not isinstance(extracted, dict):
            return

        name_to_id = {e.name.lower(): e.id for e in ontology.entities}
        for item in extracted.get("entities", []) or []:
            if not isinstance(item, dict) or not item.get("name"):
                continue
            raw_kind = str(item.get("kind", "container")).lower()
            try:
                kind = OntologyEntityKind(raw_kind)
            except ValueError:
                kind = OntologyEntityKind.CONTAINER
            ent_id = slugify_id(kind.value[:4], str(item["name"]))
            ent = ontology.upsert_entity(
                OntologyEntity(
                    id=ent_id,
                    name=str(item["name"]),
                    kind=kind,
                    description=str(item.get("description", "")),
                    technology=str(item.get("technology", "")),
                    parent_id=None if kind == OntologyEntityKind.ACTOR else root_system_id,
                    provenance=[f"llm:{llm_provider.name}"],
                    confidence=0.85,
                )
            )
            name_to_id[ent.name.lower()] = ent.id

        for rel in extracted.get("relations", []) or []:
            if not isinstance(rel, dict):
                continue
            src_id = name_to_id.get(str(rel.get("source", "")).lower())
            dst_id = name_to_id.get(str(rel.get("target", "")).lower())
            if not src_id or not dst_id or src_id == dst_id:
                continue
            raw_pred = str(rel.get("predicate", "uses")).lower()
            try:
                predicate = RelationPredicate(raw_pred)
            except ValueError:
                predicate = RelationPredicate.USES
            ontology.upsert_relation(
                OntologyRelation(
                    id=f"rel-{src_id}-{predicate.value}-{dst_id}",
                    source_id=src_id,
                    target_id=dst_id,
                    predicate=predicate,
                    description=str(rel.get("description", "")),
                    protocol=str(rel.get("protocol", "")),
                    provenance=[f"llm:{llm_provider.name}"],
                )
            )

        for term in extracted.get("business_terms", []) or []:
            if not isinstance(term, dict) or not term.get("term"):
                continue
            ontology.upsert_term(
                BusinessTerm(
                    id=slugify_id("term", str(term["term"])),
                    term=str(term["term"]),
                    definition=str(term.get("definition", "")),
                    source=f"llm:{llm_provider.name}",
                )
            )

    @staticmethod
    def _safe_parse_json(raw: str) -> Any:
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL)
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            return None

"""Pluggable NVIDIA Auto Ontology (NVIDIA/auto-ontology) integration module."""

from __future__ import annotations

import importlib.util
import os
from typing import Any, Dict, List, Optional, Sequence, Type

from pydantic import BaseModel, Field

from archsynth.domain.models import IngestedArtifact
from archsynth.domain.ontology import (
    ArchitectureOntology,
    BusinessTerm,
    OntologyQueryResult,
    OntologyValidationReport,
    slugify_id,
)
from archsynth.plugins.base import LLMProviderPlugin, SkillPlugin
from archsynth.plugins.ontology.native_graph import NativeGraphOntologyPlugin
from archsynth.utils.http import SafeHttpClient


class NvidiaAutoOntologyConfig(BaseModel):
    """Configuration for NVIDIA Auto Ontology server/SDK integration."""

    base_url: Optional[str] = Field(
        default_factory=lambda: os.getenv("AUTO_ONTOLOGY_BASE_URL") or None,
        description="NVIDIA Auto Ontology API base URL (e.g. http://auto-ontology:8080)",
    )
    api_token: Optional[str] = Field(
        default_factory=lambda: os.getenv("AUTO_ONTOLOGY_API_TOKEN") or None,
        description="Bearer token or x-api-key for NVIDIA Auto Ontology (encrypted at rest)",
    )
    enable_llm_enrichment: bool = Field(default=True)
    auto_link_terms: bool = Field(default=True)
    sync_catalog_on_discover: bool = Field(
        default=True,
        description="Push discovered data assets and semantic definitions to Auto Ontology catalog.",
    )
    fallback_to_native: bool = Field(
        default=True,
        description="Fall back gracefully to native semantic graph if remote server is unreachable.",
    )
    disabled_skills: List[str] = Field(
        default_factory=list,
        description="Skill IDs to disable during Map-Reduce architectural detection.",
    )


def detect_nvidia_auto_ontology_sdk() -> bool:
    """Return True if NVIDIA's `auto_ontology` Python package is installed in the environment."""
    return importlib.util.find_spec("auto_ontology") is not None


class NvidiaAutoOntologyPlugin(NativeGraphOntologyPlugin):
    """Integrates NVIDIA Auto Ontology (API/MCP workflow + optional SDK) with ArchSynth."""

    name = "nvidia_auto_ontology"
    display_name = "External Auto-Ontology Engine"
    description = (
        "Connects to an external Auto-Ontology service (readiness, ingest/compile, term search, "
        "answerability check, Q&A) to ground architecture ontologies against certified definitions."
    )
    config_model: Type[BaseModel] = NvidiaAutoOntologyConfig

    def __init__(
        self,
        http_client: Optional[SafeHttpClient] = None,
        skills: Optional[Sequence[SkillPlugin]] = None,
    ) -> None:
        super().__init__(skills=skills)
        self._http = http_client or SafeHttpClient(
            timeout=30.0,
            allowed_private_hosts=["localhost", "127.0.0.1", "auto-ontology"],
        )

    def _headers(self, cfg: NvidiaAutoOntologyConfig) -> Dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if cfg.api_token:
            headers["Authorization"] = f"Bearer {cfg.api_token}"
            headers["x-api-key"] = cfg.api_token
        return headers

    def check_readiness(self, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Check NVIDIA Auto Ontology SDK availability and remote service readiness."""
        cfg = NvidiaAutoOntologyConfig.model_validate(config or {})
        status: Dict[str, Any] = {
            "sdk_installed": detect_nvidia_auto_ontology_sdk(),
            "remote_configured": bool(cfg.base_url),
            "remote_ready": False,
        }
        if not cfg.base_url:
            return status
        try:
            url = f"{cfg.base_url.rstrip('/')}/api/v1/readiness"
            resp = self._http.get_json(url, headers=self._headers(cfg))
            status["remote_ready"] = True
            status["remote_details"] = resp
        except Exception as exc:
            status["remote_error"] = str(exc)
        return status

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
        cfg = NvidiaAutoOntologyConfig.model_validate(config or {})
        ontology = super().discover(
            project_id=project_id,
            project_name=project_name,
            artifacts=artifacts,
            existing=existing,
            llm_provider=llm_provider,
            llm_config=llm_config,
            config={
                "enable_llm_enrichment": cfg.enable_llm_enrichment,
                "auto_link_terms": cfg.auto_link_terms,
                "disabled_skills": cfg.disabled_skills,
            },
        )
        ontology.engine = self.name
        ontology.metadata["nvidia_sdk_installed"] = detect_nvidia_auto_ontology_sdk()
        ontology.metadata["nvidia_remote_configured"] = bool(cfg.base_url)

        if cfg.base_url and cfg.sync_catalog_on_discover:
            self._sync_and_compile_remote(ontology, cfg)

        return self.ground(ontology, config=config)

    def ground(
        self,
        ontology: ArchitectureOntology,
        config: Optional[Dict[str, Any]] = None,
    ) -> ArchitectureOntology:
        cfg = NvidiaAutoOntologyConfig.model_validate(config or {})
        ontology = super().ground(
            ontology,
            config={
                "enable_llm_enrichment": cfg.enable_llm_enrichment,
                "auto_link_terms": cfg.auto_link_terms,
                "disabled_skills": cfg.disabled_skills,
            },
        )
        if not cfg.base_url:
            ontology.metadata["nvidia_grounding_mode"] = "local_compatible"
            return ontology

        try:
            base = cfg.base_url.rstrip("/")
            headers = self._headers(cfg)
            data = self._http.post_json(
                f"{base}/api/v1/terms/search",
                headers=headers,
                json_body={"query": ontology.project_name, "limit": 25},
            )
            remote_terms = data.get("terms", []) if isinstance(data, dict) else []
            for item in remote_terms:
                if not isinstance(item, dict) or not item.get("name"):
                    continue
                ontology.upsert_term(
                    BusinessTerm(
                        id=slugify_id("term", str(item["name"])),
                        term=str(item["name"]),
                        definition=str(item.get("definition", "")),
                        synonyms=list(item.get("synonyms", [])),
                        certified=bool(item.get("certified", True)),
                        source="nvidia_auto_ontology",
                    )
                )
            ontology.metadata["nvidia_grounding_mode"] = "remote_synced"
            ontology.metadata["nvidia_synced_terms"] = len(remote_terms)
            # Re-link newly fetched certified enterprise terms
            ontology = super().ground(ontology, config={"auto_link_terms": True})
        except Exception as exc:
            if not cfg.fallback_to_native:
                raise
            ontology.metadata["nvidia_grounding_mode"] = "fallback_native"
            ontology.metadata["nvidia_sync_warning"] = str(exc)
        return ontology

    def query(
        self,
        ontology: ArchitectureOntology,
        question: str,
        top_k: int = 5,
        config: Optional[Dict[str, Any]] = None,
    ) -> OntologyQueryResult:
        cfg = NvidiaAutoOntologyConfig.model_validate(config or {})
        local_result = super().query(ontology, question, top_k=top_k, config=config)
        if not cfg.base_url:
            return local_result

        try:
            base = cfg.base_url.rstrip("/")
            headers = self._headers(cfg)
            answerability = self._http.post_json(
                f"{base}/api/v1/questions/check-answerable",
                headers=headers,
                json_body={"question": question},
            )
            if isinstance(answerability, dict) and answerability.get("answerable"):
                answer = self._http.post_json(
                    f"{base}/api/v1/questions/ask",
                    headers=headers,
                    json_body={"question": question},
                )
                remote_summary = str(answer.get("answer", "")) if isinstance(answer, dict) else ""
                if remote_summary:
                    local_result.answerable = True
                    local_result.summary = f"[NVIDIA Auto Ontology] {remote_summary} | {local_result.summary}"
        except Exception as exc:
            if not cfg.fallback_to_native:
                raise
            local_result.summary = f"{local_result.summary} (NVIDIA remote unavailable: {exc})"
        return local_result

    def validate(
        self,
        ontology: ArchitectureOntology,
        config: Optional[Dict[str, Any]] = None,
    ) -> OntologyValidationReport:
        return super().validate(ontology, config=config)

    def _sync_and_compile_remote(self, ontology: ArchitectureOntology, cfg: NvidiaAutoOntologyConfig) -> None:
        try:
            base = cfg.base_url.rstrip("/") if cfg.base_url else ""
            headers = self._headers(cfg)
            payload = {
                "project_id": ontology.project_id,
                "project_name": ontology.project_name,
                "entities": [e.model_dump() for e in ontology.entities],
                "relations": [r.model_dump() for r in ontology.relations],
            }
            self._http.post_json(f"{base}/api/v1/ingestion/compile", headers=headers, json_body=payload)
            ontology.metadata["nvidia_compile_synced"] = True
        except Exception as exc:
            if not cfg.fallback_to_native:
                raise
            ontology.metadata["nvidia_compile_synced"] = False
            ontology.metadata["nvidia_compile_warning"] = str(exc)

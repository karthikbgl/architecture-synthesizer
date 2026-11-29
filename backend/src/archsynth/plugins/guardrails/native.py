"""Zero-dependency built-in 4-Gate Guardrails adapter."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple, Type

from pydantic import BaseModel, Field

from archsynth.domain.models import IngestedArtifact
from archsynth.plugins.base import GuardrailProviderPlugin
from archsynth.utils.guardrails import (
    GateDecision,
    LLMGuardrailsConfig,
    RetrievedChunk,
    apply_context_guardrails,
    apply_ingestion_guardrails,
    apply_input_guardrails,
    apply_output_guardrails,
)


class NativeGuardrailsConfig(BaseModel):
    """Configuration for the zero-dependency built-in 4-gate guardrails engine."""

    strict_mode: bool = Field(
        default=False,
        description="Treat ungrounded outputs without ontology matches as Gate 4 fallback triggers.",
    )


class NativeGuardrailsAdapter(GuardrailProviderPlugin):
    """Built-in deterministic 4-gate guardrails adapter (zero external dependencies)."""

    name = "native_guardrails"
    display_name = "Native 4-Gate Guardrails (Built-in)"
    description = (
        "Zero-dependency 4-gate pipeline: ingestion PII/payload scrubbing & RBAC tagging, "
        "input injection/topic blocking, context sanitization & delimiter isolation, and output grounding."
    )
    config_model: Type[BaseModel] = NativeGuardrailsConfig

    def gate1_ingestion(
        self,
        artifacts: Sequence[IngestedArtifact],
        actor_role: str,
        cfg: LLMGuardrailsConfig,
        provider_config: Optional[Dict[str, Any]] = None,
    ) -> Tuple[List[IngestedArtifact], GateDecision]:
        return apply_ingestion_guardrails(artifacts, actor_role, cfg, provider_name=self.name)

    def gate2_input(
        self,
        user_query: str,
        actor_role: str,
        cfg: LLMGuardrailsConfig,
        provider_config: Optional[Dict[str, Any]] = None,
    ) -> Tuple[str, GateDecision]:
        sanitized, report = apply_input_guardrails(user_query, cfg)
        action = (
            "block" if report.status == "blocked" else ("redact" if report.status == "redacted" else "pass")
        )
        decision = GateDecision(
            gate="gate2_input",
            provider=self.name,
            action=action,
            violations=list(report.violations),
            redactions=list(report.redactions),
            metadata={"actor_role": actor_role, "rbac_filter_role": actor_role},
        )
        return sanitized, decision

    def gate3_context(
        self,
        chunks: Sequence[RetrievedChunk],
        actor_role: str,
        cfg: LLMGuardrailsConfig,
        provider_config: Optional[Dict[str, Any]] = None,
    ) -> Tuple[str, List[RetrievedChunk], GateDecision]:
        return apply_context_guardrails(chunks, actor_role, cfg, provider_name=self.name)

    def gate4_output(
        self,
        reply_text: str,
        cfg: LLMGuardrailsConfig,
        grounded_entities: Sequence[str],
        provider_config: Optional[Dict[str, Any]] = None,
    ) -> Tuple[str, GateDecision]:
        parsed = NativeGuardrailsConfig.model_validate(provider_config or {})
        cleaned, report = apply_output_guardrails(
            reply_text,
            cfg,
            grounded_entities=grounded_entities,
        )
        action = "pass"
        if report.status == "blocked":
            action = "fallback" if cfg.fallback_on_output_fail else "block"
        elif parsed.strict_mode and cfg.require_grounding_citations and not grounded_entities:
            action = "fallback"
            report.violations.append("ungrounded_strict_mode")
        elif report.status == "redacted":
            action = "redact"
        decision = GateDecision(
            gate="gate4_output",
            provider=self.name,
            action=action,
            violations=list(report.violations),
            redactions=list(report.redactions),
            metadata={"grounded_entity_count": len(grounded_entities), "truncated": report.truncated},
        )
        return cleaned, decision

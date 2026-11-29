"""Conversational architecture studio service (ontology-grounded chat Q&A)."""

from __future__ import annotations

import time
import uuid
from typing import List, Optional

from archsynth.domain.errors import ValidationError
from archsynth.domain.models import ChatMessageRecord, Role, UserRecord
from archsynth.domain.ontology import ArchitectureOntology
from archsynth.domain.templates import SpanRecord, TraceScore
from archsynth.plugins.registry import PluginRegistry
from archsynth.services.auth_service import AuthService
from archsynth.services.project_service import ProjectService
from archsynth.services.telemetry_service import TelemetryService, estimate_tokens
from archsynth.storage.base import Repository
from archsynth.utils.guardrails import (
    GateDecision,
    GuardrailReport,
    RetrievedChunk,
    blocked_reply_message,
    build_guarded_system_prompt,
    safe_fallback_response,
    to_guardrail_metadata,
)


def _build_retrieved_chunks(ontology: Optional[ArchitectureOntology], query: str) -> List[RetrievedChunk]:
    """Retrieve Top-K ontology entities and terms as normalized chunks for Gate 3 Context Guardrails."""
    if ontology is None:
        return []
    q_res = ontology.query(query, top_k=5)
    chunks: List[RetrievedChunk] = []
    for entity in q_res.matched_entities:
        rbac_meta = entity.attributes.get("rbac") if isinstance(entity.attributes, dict) else None
        allowed_roles = (
            list(rbac_meta.get("allowed_roles", []))
            if isinstance(rbac_meta, dict) and rbac_meta.get("allowed_roles")
            else ["admin", "architect", "viewer"]
        )
        chunks.append(
            RetrievedChunk(
                chunk_id=entity.id,
                source=entity.name,
                content=f"Entity: {entity.name} ({entity.kind.value}) - {entity.description}".strip(),
                score=float(entity.confidence),
                allowed_roles=allowed_roles,
                provenance=list(entity.provenance),
            )
        )
    for term in q_res.matched_terms:
        chunks.append(
            RetrievedChunk(
                chunk_id=term.id,
                source=f"term:{term.term}",
                content=f"Term: {term.term} Definition: {term.definition}",
                score=0.95 if term.certified else 0.75,
            )
        )
    return chunks


def _summarize_gates(
    enabled: bool,
    provider: str,
    gates: List[GateDecision],
    grounded_entities: List[str],
) -> GuardrailReport:
    """Aggregate Gate 2, Gate 3, and Gate 4 decisions into a single GuardrailReport."""
    violations: List[str] = []
    redactions: List[str] = []
    truncated = False
    status = "passed"
    for gate in gates:
        violations.extend(gate.violations)
        redactions.extend(gate.redactions)
        if gate.metadata.get("truncated"):
            truncated = True
        if gate.action == "block":
            status = "blocked"
        elif gate.action == "fallback" and status != "blocked":
            status = "fallback"
        elif gate.action == "redact" and status == "passed":
            status = "redacted"
    return GuardrailReport(
        enabled=enabled,
        provider=provider,
        status=status,
        violations=violations,
        redactions=redactions,
        grounded_entities=grounded_entities[:8],
        truncated=truncated,
        gates=gates,
    )


class ConversationService:
    """Manages interactive conversational architecture turns grounded in the project ontology."""

    def __init__(
        self,
        repo: Repository,
        registry: PluginRegistry,
        projects: ProjectService,
        telemetry: Optional[TelemetryService] = None,
    ) -> None:
        self._repo = repo
        self._registry = registry
        self._projects = projects
        self._telemetry = telemetry

    def send_message(
        self,
        actor: UserRecord,
        project_id: str,
        content: str,
    ) -> List[ChatMessageRecord]:
        """Record a user architecture turn and return an ontology-grounded assistant reply."""
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        project = self._projects.get_project(actor, project_id, include_secrets=True)
        if not content.strip():
            raise ValidationError("Message content cannot be empty")

        guardrails_cfg = project.config.guardrails
        guardrail = self._registry.get_guardrail(project.config.guardrail_provider)
        provider_cfg = project.config.guardrail_config

        # Gate 2 (Input Guardrails): Prompt injection / jailbreak, topic & scope check, user RBAC filter
        sanitized_input, gate2 = guardrail.gate2_input(
            content.strip(),
            actor_role=actor.role.value,
            cfg=guardrails_cfg,
            provider_config=provider_cfg,
        )
        input_report = _summarize_gates(guardrails_cfg.enabled, guardrail.name, [gate2], [])

        user_msg = self._repo.add_chat_message(
            ChatMessageRecord(
                id=f"msg-{uuid.uuid4().hex[:12]}",
                project_id=project_id,
                sender="user",
                content=sanitized_input,
                metadata={"user_id": actor.id, "guardrails": to_guardrail_metadata(input_report)},
            )
        )

        t0 = time.perf_counter()
        prompt = f"Project: {project.name}\n\nArchitect input: {sanitized_input}"
        if gate2.action == "block":
            reply_text = blocked_reply_message(input_report)
            final_report = input_report
        else:
            # Retrieval + Gate 3 (Context Guardrails): RBAC, injection sanitizer, delimiter isolation
            ontology = self._repo.get_latest_ontology(project_id)
            raw_chunks = _build_retrieved_chunks(ontology, sanitized_input)
            context_block, kept_chunks, gate3 = guardrail.gate3_context(
                raw_chunks,
                actor_role=actor.role.value,
                cfg=guardrails_cfg,
                provider_config=provider_cfg,
            )
            matched_entity_names = [c.source for c in kept_chunks if not c.source.startswith("term:")]
            prompt = (
                f"Project: {project.name}\n{context_block}\n\n"
                f"Architect input: {sanitized_input}\n"
                "Acknowledge captured architecture elements and suggest any missing context "
                "(actors, data stores, protocols, or security controls)."
            )
            llm = self._registry.get_llm(project.config.llm_provider)
            system_prompt = build_guarded_system_prompt(
                "You are ArchSynth, a concise enterprise architecture assistant.",
                guardrails_cfg,
            )
            raw_reply = llm.complete(
                prompt=prompt,
                system_prompt=system_prompt,
                config=project.config.llm_config,
            )
            # Gate 4 (Output Guardrails): grounding check, provenance citation, output PII/policy
            reply_text, gate4 = guardrail.gate4_output(
                raw_reply,
                cfg=guardrails_cfg,
                grounded_entities=matched_entity_names,
                provider_config=provider_cfg,
            )
            if gate4.action == "fallback" and guardrails_cfg.fallback_on_output_fail:
                reply_text = safe_fallback_response(matched_entity_names, gate4.violations)
            final_report = _summarize_gates(
                guardrails_cfg.enabled,
                guardrail.name,
                [gate2, gate3, gate4],
                matched_entity_names,
            )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        if self._telemetry is not None:
            model_name = str(project.config.llm_config.get("model") or project.config.llm_provider)
            guardrail_score = 0.0 if final_report.status == "blocked" else 1.0
            self._telemetry.record_trace(
                name="chat.turn",
                project_id=project_id,
                user_id=actor.id,
                template_id=project.config.template_id,
                llm_provider=project.config.llm_provider,
                llm_model=model_name,
                latency_ms=elapsed_ms,
                status="error" if final_report.status == "blocked" else "ok",
                spans=[
                    SpanRecord(
                        id=f"gen-{uuid.uuid4().hex[:10]}",
                        name="chat.llm_complete",
                        span_type="generation",
                        provider=project.config.llm_provider,
                        model=model_name,
                        input_preview=sanitized_input[:200],
                        output_preview=reply_text[:200],
                        prompt_tokens=estimate_tokens(prompt),
                        completion_tokens=estimate_tokens(reply_text),
                        latency_ms=elapsed_ms,
                        status="error" if final_report.status == "blocked" else "ok",
                    )
                ],
                scores=[
                    TraceScore(
                        name="guardrail_passed",
                        value=guardrail_score,
                        comment=f"status={final_report.status}",
                    )
                ],
                tags=["chat", project.config.llm_provider, f"guardrail:{final_report.status}"],
                metadata={"guardrails": to_guardrail_metadata(final_report)},
                provider_override=project.config.telemetry_provider,
                telemetry_config=project.config.telemetry_config,
            )

        assistant_msg = self._repo.add_chat_message(
            ChatMessageRecord(
                id=f"msg-{uuid.uuid4().hex[:12]}",
                project_id=project_id,
                sender="assistant",
                content=reply_text,
                metadata={
                    "llm_provider": project.config.llm_provider,
                    "guardrails": to_guardrail_metadata(final_report),
                },
            )
        )
        return [user_msg, assistant_msg]

    def list_messages(self, actor: UserRecord, project_id: str) -> List[ChatMessageRecord]:
        self._projects.get_project(actor, project_id)
        return self._repo.list_chat_messages(project_id)

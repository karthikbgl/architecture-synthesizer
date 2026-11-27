"""Conversational architecture studio service (ontology-grounded chat Q&A)."""

from __future__ import annotations

import time
import uuid
from typing import List, Optional

from archsynth.domain.errors import ValidationError
from archsynth.domain.models import ChatMessageRecord, Role, UserRecord
from archsynth.domain.templates import SpanRecord, TraceScore
from archsynth.plugins.registry import PluginRegistry
from archsynth.services.auth_service import AuthService
from archsynth.services.project_service import ProjectService
from archsynth.services.telemetry_service import TelemetryService, estimate_tokens
from archsynth.storage.base import Repository
from archsynth.utils.guardrails import (
    apply_input_guardrails,
    apply_output_guardrails,
    blocked_reply_message,
    build_guarded_system_prompt,
    to_guardrail_metadata,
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
        sanitized_input, input_report = apply_input_guardrails(content.strip(), guardrails_cfg)

        user_msg = self._repo.add_chat_message(
            ChatMessageRecord(
                id=f"msg-{uuid.uuid4().hex[:12]}",
                project_id=project_id,
                sender="user",
                content=sanitized_input,
                metadata={"user_id": actor.id, "guardrails": to_guardrail_metadata(input_report)},
            )
        )

        ontology = self._repo.get_latest_ontology(project_id)
        context_block = ""
        matched_entity_names: List[str] = []
        if ontology is not None:
            q_res = ontology.query(sanitized_input, top_k=5)
            matched_entity_names = [e.name for e in q_res.matched_entities]
            context_block = "\n".join(
                [f"Entity: {e.name} ({e.kind.value})" for e in q_res.matched_entities]
                + [f"Term: {t.term} Definition: {t.definition}" for t in q_res.matched_terms]
            )

        t0 = time.perf_counter()
        prompt = (
            f"Project: {project.name}\n{context_block}\n\n"
            f"Architect input: {sanitized_input}\n"
            "Acknowledge captured architecture elements and suggest any missing context "
            "(actors, data stores, protocols, or security controls)."
        )
        if input_report.status == "blocked":
            reply_text = blocked_reply_message(input_report)
            final_report = input_report
        else:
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
            reply_text, final_report = apply_output_guardrails(
                raw_reply,
                guardrails_cfg,
                input_report=input_report,
                grounded_entities=matched_entity_names,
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

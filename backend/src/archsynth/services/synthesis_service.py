"""End-to-end architecture synthesis orchestrated via LangGraph/LangChain templates + Langfuse tracing."""

from __future__ import annotations

import time
import uuid
from typing import Any, Dict, List, Optional

from archsynth.config import Settings
from archsynth.domain.errors import NotFoundError, ValidationError
from archsynth.domain.models import ChatMessageRecord, Role, SynthesisRunRecord, UserRecord
from archsynth.domain.ontology import ArchitectureOntology
from archsynth.domain.templates import SpanRecord, TraceScore
from archsynth.plugins.registry import PluginRegistry
from archsynth.services.auth_service import AuthService
from archsynth.services.ontology_service import OntologyService
from archsynth.services.project_service import ProjectService
from archsynth.services.telemetry_service import TelemetryService, estimate_tokens
from archsynth.services.template_service import TemplateService
from archsynth.storage.base import Repository
from archsynth.utils.architecture_lenses import (
    ARCHITECTURE_LENSES,
    apply_lens_diagram_config,
    classify_architecture_lenses,
    get_architecture_lens,
)
from archsynth.utils.artifact_editor import (
    apply_conversational_ontology_edit,
    build_storage_file_map,
)
from archsynth.utils.artifacts import build_architecture_artifacts
from archsynth.utils.guardrails import (
    apply_input_guardrails,
    apply_output_guardrails,
    blocked_reply_message,
    build_guarded_system_prompt,
    to_guardrail_metadata,
)
from archsynth.utils.http import SafeHttpClient
from archsynth.utils.serialization import loads_data


class SynthesisService:
    """Orchestrates template-driven synthesis, editing, conversational updates, and decoupled storage."""

    def __init__(
        self,
        repo: Repository,
        registry: PluginRegistry,
        project_service: ProjectService,
        ontology_service: OntologyService,
        template_service: Optional[TemplateService] = None,
        telemetry_service: Optional[TelemetryService] = None,
        settings: Optional[Settings] = None,
        http_client: Optional[SafeHttpClient] = None,
    ) -> None:
        self._repo = repo
        self._registry = registry
        self._projects = project_service
        self._ontology = ontology_service
        self._templates = template_service
        self._telemetry = telemetry_service
        self._settings = settings
        self._http = http_client

    def synthesize(
        self,
        actor: UserRecord,
        project_id: str,
        output_target_override: Optional[str] = None,
        output_format_override: Optional[str] = None,
        rebuild_ontology: bool = True,
        read_channels: Optional[List[str]] = None,
        auto_select_target: bool = False,
        force_regenerate: bool = False,
        architecture_lens: Optional[str] = None,
        code_analyzer: Optional[str] = None,
    ) -> SynthesisRunRecord:
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        project = self._projects.get_project(actor, project_id, include_secrets=True)
        start = time.perf_counter()

        lens_profile = get_architecture_lens(architecture_lens)
        effective_diagram_cfg = apply_lens_diagram_config(project.config.diagram_config, architecture_lens)
        effective_code_analyzer = code_analyzer or (
            "treesitter_networkx" if effective_diagram_cfg.visualizer_3d == "treesitter_networkx" else None
        )

        resolved_target = output_target_override or project.config.output_target
        format_name = output_format_override or project.config.output_format
        serializer = self._registry.get_serializer(format_name)

        state: Dict[str, Any] = {
            "project_name": project.name,
            "output_target": resolved_target,
            "ontology": None,
            "rendered_dict": {},
            "validation_errors": [],
        }

        def _active_formatter(st: Dict[str, Any]) -> Any:
            return self._registry.get_output(str(st["output_target"]))

        def handle_discover(st: Dict[str, Any]) -> Dict[str, Any]:
            ont = (
                self._ontology.build_ontology(
                    actor,
                    project_id,
                    read_channels=read_channels,
                    force_rebuild=force_regenerate,
                    code_analyzer=effective_code_analyzer,
                )
                if (rebuild_ontology or read_channels or force_regenerate or effective_code_analyzer)
                else self._ontology.get_ontology(actor, project_id)
            )
            st["ontology"] = ont
            if auto_select_target and not output_target_override:
                read_profile = ont.metadata.get("read_profile")
                if isinstance(read_profile, dict) and read_profile.get("recommended_output_target"):
                    st["output_target"] = str(read_profile["recommended_output_target"])
            return st

        def handle_render(st: Dict[str, Any]) -> Dict[str, Any]:
            ont: ArchitectureOntology = st["ontology"] or self._ontology.get_ontology(actor, project_id)
            st["ontology"] = ont
            st["rendered_dict"] = _active_formatter(st).render(ont)
            return st

        def handle_validate(st: Dict[str, Any]) -> Dict[str, Any]:
            st["validation_errors"] = _active_formatter(st).validate_output(st["rendered_dict"])
            return st

        def handle_llm_review(st: Dict[str, Any]) -> Dict[str, Any]:
            llm = self._registry.get_llm(project.config.llm_provider)
            review_prompt = str(
                st.get("rendered_prompt")
                or f"Review architecture for {project.name} targeting {st['output_target']}."
            )
            system_prompt = build_guarded_system_prompt(
                "Provide concise architecture review notes.",
                project.config.guardrails,
            )
            raw_notes = llm.complete(
                prompt=review_prompt,
                system_prompt=system_prompt,
                config=project.config.llm_config,
            )
            ont_ref: Optional[ArchitectureOntology] = st.get("ontology")
            ent_names = [e.name for e in ont_ref.entities] if ont_ref else []
            guarded_notes, gr_report = apply_output_guardrails(
                raw_notes,
                project.config.guardrails,
                grounded_entities=ent_names,
            )
            st["review_notes"] = guarded_notes
            st["guardrails_report"] = gr_report.model_dump()
            return st

        orchestrator_name = "direct"
        workflow_spans: List[SpanRecord] = []
        template_id = project.config.template_id
        if template_id and self._templates is not None:
            tpl = self._templates.get_template(template_id)
            orchestrator_name = tpl.orchestrator
            wf_plugin = self._registry.get_workflow(tpl.orchestrator)
            state = wf_plugin.execute_template(
                template=tpl,
                state=state,
                handlers={
                    "discover_ontology": handle_discover,
                    "llm_review": handle_llm_review,
                    "render": handle_render,
                    "validate": handle_validate,
                },
            )
            workflow_spans = list(state.get("workflow_spans") or [])
        else:
            state = handle_discover(state)
            state = handle_render(state)
            state = handle_validate(state)

        target_name = str(state["output_target"])
        ontology: ArchitectureOntology = state["ontology"]
        validation_errors: List[str] = list(state["validation_errors"])
        serialized_text = serializer.serialize(state["rendered_dict"])
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)

        run = SynthesisRunRecord(
            id=f"run-{uuid.uuid4().hex[:12]}",
            project_id=project_id,
            output_target=target_name,
            output_format=format_name,
            ontology_engine=ontology.engine,
            llm_provider=project.config.llm_provider,
            rendered_output=serialized_text,
            validation_errors=validation_errors,
            is_valid=len(validation_errors) == 0,
            summary={
                "entity_count": len(ontology.entities),
                "relation_count": len(ontology.relations),
                "business_term_count": len(ontology.business_terms),
                "ontology_version": ontology.version,
                "template_id": template_id,
                "orchestrator": orchestrator_name,
                "media_type": serializer.media_type,
                "file_extension": serializer.file_extension,
                "auto_selected_target": auto_select_target and not output_target_override,
                "force_regenerated": force_regenerate,
                "code_analyzer": effective_code_analyzer
                or str(project.config.ontology_config.get("code_analyzer", "static_ast")),
                "networkx_code_graph": ontology.metadata.get("networkx_code_graph"),
                "architecture_lens": lens_profile,
                "read_profile": ontology.metadata.get("read_profile", {}),
                "artifacts": build_architecture_artifacts(
                    ontology,
                    diagram_config=effective_diagram_cfg,
                    architecture_lens=lens_profile,
                ),
                "code_files_read": ontology.metadata.get("code_files_read", []),
                "docs_processed": ontology.metadata.get("docs_processed", []),
                "diagrams_processed": ontology.metadata.get("diagrams_processed", []),
                "conversations_processed": ontology.metadata.get("conversations_processed", []),
                "processed_artifacts": ontology.metadata.get("processed_artifacts", []),
            },
        )
        saved_run = self._repo.create_synthesis_run(run)
        if project.config.artifact_storage_provider == "local_storage":
            saved_run = self._persist_to_storage(project, saved_run)

        if self._telemetry is not None:
            gen_span = SpanRecord(
                id=f"gen-{uuid.uuid4().hex[:10]}",
                name=f"synthesize:{target_name}:{format_name}",
                span_type="generation",
                provider=project.config.llm_provider,
                model=str(project.config.llm_config.get("model") or project.config.llm_provider),
                input_preview=f"project={project.name}, entities={len(ontology.entities)}",
                output_preview=serialized_text[:240],
                prompt_tokens=estimate_tokens(project.name + ontology.engine) * 8,
                completion_tokens=estimate_tokens(serialized_text),
                latency_ms=elapsed_ms,
                status="ok" if saved_run.is_valid else "error",
            )
            self._telemetry.record_trace(
                name=f"synthesis.{target_name}",
                project_id=project_id,
                user_id=actor.id,
                template_id=template_id,
                orchestrator=orchestrator_name,
                llm_provider=project.config.llm_provider,
                llm_model=str(project.config.llm_config.get("model") or project.config.llm_provider),
                latency_ms=elapsed_ms,
                status="ok" if saved_run.is_valid else "error",
                spans=[*workflow_spans, gen_span],
                scores=[
                    TraceScore(
                        name="schema_valid",
                        value=1.0 if saved_run.is_valid else 0.0,
                        comment="Target standard JSON Schema conformance",
                    )
                ],
                tags=[
                    target_name,
                    format_name,
                    orchestrator_name,
                    *([str(lens_profile["id"])] if lens_profile else []),
                ],
                metadata={"run_id": saved_run.id, "entity_count": len(ontology.entities)},
                provider_override=project.config.telemetry_provider,
                telemetry_config=project.config.telemetry_config,
            )
        return saved_run

    def synthesize_all_lenses(
        self,
        actor: UserRecord,
        project_id: str,
        output_target_override: Optional[str] = None,
        output_format_override: Optional[str] = None,
        rebuild_ontology: bool = True,
        read_channels: Optional[List[str]] = None,
        auto_select_target: bool = False,
        force_regenerate: bool = False,
        code_analyzer: Optional[str] = None,
    ) -> List[SynthesisRunRecord]:
        """Build the ontology once and synthesize tailored artifacts for every Architecture Lens persona."""
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        if rebuild_ontology or read_channels or force_regenerate or code_analyzer:
            self._ontology.build_ontology(
                actor,
                project_id,
                read_channels=read_channels,
                force_rebuild=force_regenerate,
                code_analyzer=code_analyzer,
            )

        generated: List[SynthesisRunRecord] = []
        for lens_id, profile in ARCHITECTURE_LENSES.items():
            lens_target = (
                output_target_override
                if output_target_override is not None
                else (None if auto_select_target else str(profile["recommended_target"]))
            )
            lens_format = (
                output_format_override
                if output_format_override is not None
                else (None if auto_select_target else str(profile["recommended_format"]))
            )
            run = self.synthesize(
                actor=actor,
                project_id=project_id,
                output_target_override=lens_target,
                output_format_override=lens_format,
                rebuild_ontology=False,
                read_channels=None,
                auto_select_target=auto_select_target,
                force_regenerate=False,
                architecture_lens=lens_id,
            )
            generated.append(run)
        return generated

    def list_runs(self, actor: UserRecord, project_id: str) -> List[SynthesisRunRecord]:
        self._projects.get_project(actor, project_id)
        return self._repo.list_synthesis_runs(project_id)

    def get_run(self, actor: UserRecord, project_id: str, run_id: str) -> SynthesisRunRecord:
        self._projects.get_project(actor, project_id)
        run = self._repo.get_synthesis_run(run_id)
        if run is None or run.project_id != project_id:
            raise NotFoundError(f"Synthesis run {run_id!r} not found")
        return run

    def update_run_artifacts(
        self,
        actor: UserRecord,
        project_id: str,
        run_id: str,
        *,
        rendered_output: Optional[str] = None,
        markdown_blueprint: Optional[str] = None,
        mermaid_diagram: Optional[str] = None,
    ) -> SynthesisRunRecord:
        """Directly edit an artifact's spec, Markdown blueprint, or Mermaid diagram and re-validate."""
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        project = self._projects.get_project(actor, project_id, include_secrets=True)
        run = self.get_run(actor, project_id, run_id)

        updated_summary = dict(run.summary)
        artifacts = dict(updated_summary.get("artifacts") or {})
        if markdown_blueprint is not None:
            artifacts["markdown_blueprint"] = markdown_blueprint
        if mermaid_diagram is not None:
            artifacts["mermaid_diagram"] = mermaid_diagram
        if artifacts:
            updated_summary["artifacts"] = artifacts

        new_rendered = run.rendered_output
        validation_errors = list(run.validation_errors)
        if rendered_output is not None:
            new_rendered = rendered_output
            formatter = self._registry.get_output(run.output_target)
            try:
                parsed = loads_data(new_rendered, run.output_format)
                if run.output_format == "markdown":
                    validation_errors = []
                else:
                    validation_errors = (
                        formatter.validate_output(parsed)
                        if isinstance(parsed, dict)
                        else ["Top-level architecture specification must be a JSON/YAML object."]
                    )
            except Exception as exc:
                validation_errors = [f"Invalid {run.output_format.upper()} syntax: {exc}"]

        updated_summary["edited_by"] = actor.email
        updated_run = run.model_copy(
            update={
                "rendered_output": new_rendered,
                "validation_errors": validation_errors,
                "is_valid": len(validation_errors) == 0,
                "summary": updated_summary,
            }
        )
        persisted = self._repo.update_synthesis_run(updated_run)
        if persisted is None:  # pragma: no cover
            raise NotFoundError(f"Synthesis run {run_id!r} not found")
        if project.config.artifact_storage_provider == "local_storage":
            persisted = self._persist_to_storage(project, persisted)
        return persisted

    def chat_modify_artifact(
        self,
        actor: UserRecord,
        project_id: str,
        run_id: str,
        instruction: str,
        target_section: str = "all",
    ) -> Dict[str, Any]:
        """Modify a specific architecture artifact via guarded natural-language chat instruction."""
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        if not instruction.strip():
            raise ValidationError("Edit instruction cannot be empty")

        project = self._projects.get_project(actor, project_id, include_secrets=True)
        run = self.get_run(actor, project_id, run_id)
        guardrails_cfg = project.config.guardrails
        sanitized, in_report = apply_input_guardrails(instruction.strip(), guardrails_cfg)

        user_msg = self._repo.add_chat_message(
            ChatMessageRecord(
                id=f"msg-{uuid.uuid4().hex[:12]}",
                project_id=project_id,
                sender="user",
                content=f"[Edit {run.output_target.upper()} · {target_section}] {sanitized}",
                metadata={
                    "user_id": actor.id,
                    "run_id": run_id,
                    "guardrails": to_guardrail_metadata(in_report),
                },
            )
        )

        if in_report.status == "blocked":
            refusal = blocked_reply_message(in_report)
            assistant_msg = self._repo.add_chat_message(
                ChatMessageRecord(
                    id=f"msg-{uuid.uuid4().hex[:12]}",
                    project_id=project_id,
                    sender="assistant",
                    content=refusal,
                    metadata={"run_id": run_id, "guardrails": to_guardrail_metadata(in_report)},
                )
            )
            return {"run": run, "messages": [user_msg, assistant_msg], "changes": []}

        ontology = self._ontology.get_ontology(actor, project_id)
        updated_ont, updated_diag_cfg, changes = apply_conversational_ontology_edit(
            ontology, project.config.diagram_config, sanitized
        )
        if changes:
            self._repo.save_ontology(updated_ont)

        formatter = self._registry.get_output(run.output_target)
        serializer = self._registry.get_serializer(run.output_format)
        rendered_dict = formatter.render(updated_ont)
        validation_errors = formatter.validate_output(rendered_dict)
        serialized_spec = serializer.serialize(rendered_dict)
        bundle = build_architecture_artifacts(updated_ont, diagram_config=updated_diag_cfg)

        if not changes:
            llm = self._registry.get_llm(project.config.llm_provider)
            sys_prompt = build_guarded_system_prompt(
                "You are an enterprise architect refining an architecture blueprint section.",
                guardrails_cfg,
            )
            raw_note = llm.complete(
                prompt=(
                    f"Project: {project.name}\nTarget section: {target_section}\n"
                    f"Architect request: {sanitized}\nProvide concise architecture refinement bullets."
                ),
                system_prompt=sys_prompt,
                config=project.config.llm_config,
            )
            guarded_note, out_report = apply_output_guardrails(
                raw_note,
                guardrails_cfg,
                input_report=in_report,
                grounded_entities=[e.name for e in updated_ont.entities[:6]],
            )
            bundle["markdown_blueprint"] = (
                f"{bundle['markdown_blueprint']}\n## Conversational Refinement ({target_section})\n\n"
                f"**Instruction:** {sanitized}\n\n{guarded_note}\n"
            )
            changes.append(f"Refined `{target_section}` blueprint section via guarded LLM assistant.")
        else:
            _, out_report = apply_output_guardrails(
                " ".join(changes),
                guardrails_cfg,
                input_report=in_report,
                grounded_entities=[e.name for e in updated_ont.entities[:6]],
            )

        updated_summary = dict(run.summary)
        updated_summary["entity_count"] = len(updated_ont.entities)
        updated_summary["relation_count"] = len(updated_ont.relations)
        updated_summary["artifacts"] = bundle
        updated_summary["last_chat_edit"] = sanitized

        updated_run = run.model_copy(
            update={
                "rendered_output": serialized_spec,
                "validation_errors": validation_errors,
                "is_valid": len(validation_errors) == 0,
                "summary": updated_summary,
            }
        )
        persisted = self._repo.update_synthesis_run(updated_run) or updated_run
        if project.config.artifact_storage_provider == "local_storage":
            persisted = self._persist_to_storage(project, persisted)

        reply_body, final_report = apply_output_guardrails(
            f"Updated {run.output_target.upper()} artifact ({run.id}): " + " ".join(changes),
            guardrails_cfg,
            input_report=out_report,
            grounded_entities=[e.name for e in updated_ont.entities[:6]],
        )
        assistant_msg = self._repo.add_chat_message(
            ChatMessageRecord(
                id=f"msg-{uuid.uuid4().hex[:12]}",
                project_id=project_id,
                sender="assistant",
                content=reply_body,
                metadata={"run_id": run_id, "guardrails": to_guardrail_metadata(final_report)},
            )
        )
        return {"run": persisted, "messages": [user_msg, assistant_msg], "changes": changes}

    def publish_run(
        self,
        actor: UserRecord,
        project_id: str,
        run_id: str,
        provider_override: Optional[str] = None,
        storage_config_override: Optional[Dict[str, Any]] = None,
    ) -> SynthesisRunRecord:
        """Publish a run's decoupled architecture artifacts to Local, Confluence, SharePoint, or S3."""
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT])
        project = self._projects.get_project(actor, project_id, include_secrets=True)
        run = self.get_run(actor, project_id, run_id)
        return self._persist_to_storage(
            project,
            run,
            provider_override=provider_override,
            storage_config_override=storage_config_override,
        )

    def _persist_to_storage(
        self,
        project: Any,
        run: SynthesisRunRecord,
        provider_override: Optional[str] = None,
        storage_config_override: Optional[Dict[str, Any]] = None,
    ) -> SynthesisRunRecord:
        provider_name = provider_override or project.config.artifact_storage_provider or "local_storage"
        storage_plugin = self._registry.get_storage(provider_name)
        cfg = (
            storage_config_override
            if storage_config_override is not None
            else dict(project.config.artifact_storage_config)
        )
        if provider_name == "local_storage" and "root_dir" not in cfg and self._settings is not None:
            cfg["root_dir"] = self._settings.artifact_store_dir

        files = build_storage_file_map(
            run_id=run.id,
            output_target=run.output_target,
            output_format=run.output_format,
            rendered_output=run.rendered_output,
            summary=run.summary,
        )
        pub_result = storage_plugin.publish(
            project_id=project.id,
            project_name=project.name,
            run_id=run.id,
            files=files,
            config=cfg,
            context={
                "http_client": self._http,
                "artifact_store_dir": self._settings.artifact_store_dir if self._settings else None,
                "allowed_local_roots": self._settings.resolved_allowed_roots() if self._settings else [],
            },
        )
        updated_summary = dict(run.summary)
        updated_summary["storage_publication"] = pub_result
        updated_run = run.model_copy(update={"summary": updated_summary})
        return self._repo.update_synthesis_run(updated_run) or updated_run

    def classify_project_lenses(
        self,
        actor: UserRecord,
        project_id: str,
    ) -> Dict[str, Any]:
        """Run static + LLM Architecture lens applicability & semantic-tier classification."""
        AuthService.require_roles(actor, [Role.ADMIN, Role.ARCHITECT, Role.VIEWER])
        project = self._projects.get_project(actor, project_id, include_secrets=True)
        try:
            ontology = self._ontology.get_ontology(actor, project_id)
        except NotFoundError:
            ontology = self._ontology.build_ontology(actor, project_id)

        llm_provider = self._registry.get_llm(project.config.llm_provider)
        report = classify_architecture_lenses(
            ontology,
            llm_provider=llm_provider,
            llm_config=project.config.llm_config,
        )
        ontology.metadata["lens_classifications"] = report
        self._repo.save_ontology(ontology)
        return report

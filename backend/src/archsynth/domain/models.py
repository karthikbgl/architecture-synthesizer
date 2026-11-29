"""Core domain DTOs and configuration models."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from archsynth.utils.guardrails import LLMGuardrailsConfig


def utc_now() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


class Role(str, Enum):
    """RBAC roles enforced across API and CLI."""

    ADMIN = "admin"
    ARCHITECT = "architect"
    VIEWER = "viewer"


class OutputTarget(str, Enum):
    """Supported architecture output standards (extensible via plugin registry)."""

    C4 = "c4"
    STRUCTURIZR = "structurizr"
    CALM = "calm"
    ONTOLOGY_GRAPH = "ontology_graph"


class OutputFormat(str, Enum):
    """Supported output serialization formats."""

    JSON = "json"
    YAML = "yaml"
    MARKDOWN = "markdown"


class UserPreferences(BaseModel):
    """Per-user UI, persona, and diagram preferences persisted across sessions."""

    theme: str = Field(default="light", pattern="^(light|dark)$")
    ui_density: str = Field(default="comfortable", pattern="^(comfortable|compact)$")
    default_lens: str = Field(
        default="solution_architect",
        pattern=(
            "^(solution_architect|enterprise_architect|database_architect|security_architect|"
            "data_architect|information_architect|infrastructure_architect|cloud_platform_architect|"
            "frontend_architect|backend_architect|event_driven_architect|api_integration_architect|"
            "ai_ml_architect|devops_observability_architect)$"
        ),
    )
    default_diagram_framework: str = Field(
        default="c4",
        pattern="^(c4|togaf|bian|finos_calm|archimate|fsi_payments)$",
    )
    default_visualizer_3d: str = Field(
        default="orbis",
        pattern="^(orbis|mindwalk|treesitter_networkx)$",
    )
    default_output_target: str = Field(default=OutputTarget.CALM.value)
    default_output_format: str = Field(
        default=OutputFormat.JSON.value,
        pattern="^(json|yaml|markdown)$",
    )
    show_chat_dock_by_default: bool = True


class OntologyRulesConfig(BaseModel):
    """Super-Admin configurable ontology discovery and grounding rules."""

    enable_llm_enrichment: bool = True
    auto_link_terms: bool = True
    use_map_reduce: bool = True
    min_confidence: float = Field(default=0.6, ge=0.0, le=1.0)


class SystemRuntimeSettings(BaseModel):
    """Super-Admin runtime switches controlling local mode, ontology engine, and rules."""

    local_mode: bool = True
    require_llm_connectivity_check: bool = True
    default_ontology_engine: str = Field(
        default="nvidia_auto_ontology",
        pattern="^(nvidia_auto_ontology|native_graph)$",
    )
    ontology_rules: OntologyRulesConfig = Field(default_factory=OntologyRulesConfig)


class UserRecord(BaseModel):
    """Domain representation of an application user."""

    id: str
    email: str
    full_name: str
    role: Role = Role.ARCHITECT
    is_active: bool = True
    preferences: UserPreferences = Field(default_factory=UserPreferences)
    created_at: datetime = Field(default_factory=utc_now)


class DiagramStyleConfig(BaseModel):
    """Configurable visual architecture diagram notation and layout options."""

    framework: str = Field(
        default="c4",
        pattern="^(c4|togaf|bian|finos_calm|archimate|fsi_payments)$",
        description="Diagram notation (C4, TOGAF ADM, BIAN, FINOS CALM, ArchiMate, FSI Payments).",
    )
    layout_direction: str = Field(
        default="TB",
        pattern="^(TB|LR)$",
        description="Diagram flow direction: TB (Top-to-Bottom layers) or LR (Left-to-Right).",
    )
    show_trust_boundaries: bool = Field(
        default=True,
        description="Draw swimlane/trust-boundary frames around architectural layers.",
    )
    show_edge_labels: bool = Field(
        default=True,
        description="Render relationship predicates on connector arrows.",
    )
    show_technology_badges: bool = Field(
        default=True,
        description="Show technology/runtime labels on architecture elements.",
    )
    show_controls_overlay: bool = Field(
        default=True,
        description="Include security, compliance, and governance controls in the diagram.",
    )
    visualizer_3d: str = Field(
        default="orbis",
        pattern="^(orbis|mindwalk|treesitter_networkx)$",
        description="Default 3D visualizer engine: Orbis layered or Mindwalk city/tree replay.",
    )
    detail_level: str = Field(
        default="simple",
        pattern="^(simple|balanced|detailed)$",
        description="Diagram abstraction level: simple (executive), balanced, or detailed (full graph).",
    )


class ProjectConfig(BaseModel):
    """Per-project plug-and-play pipeline configuration."""

    output_target: str = OutputTarget.CALM.value
    output_format: str = OutputFormat.JSON.value
    llm_provider: str = "mock"
    llm_config: Dict[str, Any] = Field(default_factory=dict)
    ontology_engine: str = "nvidia_auto_ontology"
    ontology_config: Dict[str, Any] = Field(default_factory=dict)
    eval_engine: str = "native_eval"
    eval_config: Dict[str, Any] = Field(default_factory=dict)
    template_id: Optional[str] = None
    telemetry_provider: str = "langfuse"
    telemetry_config: Dict[str, Any] = Field(default_factory=dict)
    guardrail_provider: str = "native_guardrails"
    guardrail_config: Dict[str, Any] = Field(default_factory=dict)
    guardrails: LLMGuardrailsConfig = Field(default_factory=LLMGuardrailsConfig)
    diagram_config: DiagramStyleConfig = Field(default_factory=DiagramStyleConfig)
    artifact_storage_provider: str = "local_storage"
    artifact_storage_config: Dict[str, Any] = Field(default_factory=dict)


class ProjectRecord(BaseModel):
    """Domain representation of a configurable architecture project."""

    id: str
    name: str
    description: str = ""
    owner_id: str
    config: ProjectConfig = Field(default_factory=ProjectConfig)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    deleted_at: Optional[datetime] = None
    deleted_by: Optional[str] = None


class SourceRecord(BaseModel):
    """Domain representation of an attached pluggable input source."""

    id: str
    project_id: str
    plugin_name: str
    label: str
    config: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)


class ChatMessageRecord(BaseModel):
    """Single turn in a project's conversational architecture studio."""

    id: str
    project_id: str
    sender: str  # "user" | "assistant" | "system"
    content: str
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)


class IngestedArtifact(BaseModel):
    """Normalized document/code/diagram/chat artifact produced by any SourcePlugin."""

    source_id: str
    plugin_name: str
    artifact_type: str  # "code" | "document" | "wiki" | "diagram" | "conversation" | "schema"
    title: str
    content: str
    location: str = ""
    mime_type: str = "text/plain"
    metadata: Dict[str, Any] = Field(default_factory=dict)


class SynthesisRunRecord(BaseModel):
    """Persisted record of a synthesis execution and rendered output."""

    id: str
    project_id: str
    output_target: str
    output_format: str
    ontology_engine: str
    llm_provider: str
    rendered_output: str
    validation_errors: List[str] = Field(default_factory=list)
    is_valid: bool = True
    summary: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)


class EvalRunRecord(BaseModel):
    """Persisted record of an ontology evaluation run."""

    id: str
    project_id: str
    eval_engine: str
    eval_mode: str  # "dual_arm" | "retrieval" | "judge"
    metrics: Dict[str, Any] = Field(default_factory=dict)
    details: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)
    notes: Optional[str] = None

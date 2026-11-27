"""Domain models for LangGraph/LangChain Project Templates and Langfuse Observability."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from archsynth.domain.models import ProjectConfig, utc_now


class WorkflowNodeSpec(BaseModel):
    """Single node inside a LangGraph StateGraph or LangChain chain template."""

    id: str
    stage: str  # "ingest" | "discover_ontology" | "ground_ontology" | "llm_review" | "render" | "validate"
    prompt_template: str = ""
    next_node: Optional[str] = None
    on_validation_error: Optional[str] = None


class ProjectTemplateRecord(BaseModel):
    """Reusable project blueprint powered by LangGraph or LangChain."""

    id: str
    name: str
    description: str = ""
    orchestrator: str = "langgraph"  # "langgraph" | "langchain"
    tags: List[str] = Field(default_factory=list)
    system_prompt: str = (
        "You are an enterprise architect synthesizing verified ontology-grounded architecture specs."
    )
    workflow_nodes: List[WorkflowNodeSpec] = Field(default_factory=list)
    default_config: ProjectConfig = Field(default_factory=ProjectConfig)
    default_sources: List[Dict[str, Any]] = Field(default_factory=list)
    is_builtin: bool = False
    created_by: str = "system"
    created_at: datetime = Field(default_factory=utc_now)


class SpanRecord(BaseModel):
    """Single execution span or LLM generation inside a Langfuse-compatible trace."""

    id: str
    name: str
    span_type: str = "span"  # "span" | "generation" | "event"
    model: Optional[str] = None
    provider: Optional[str] = None
    input_preview: str = ""
    output_preview: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0
    status: str = "ok"
    metadata: Dict[str, Any] = Field(default_factory=dict)


class TraceScore(BaseModel):
    """Quality/eval score attached to a Langfuse trace (e.g., schema_valid, ontology_delta)."""

    name: str
    value: float
    comment: str = ""


class TraceRecord(BaseModel):
    """Langfuse-compatible observability trace for synthesis, chat, ontology, or eval runs."""

    id: str
    name: str
    project_id: Optional[str] = None
    user_id: Optional[str] = None
    template_id: Optional[str] = None
    orchestrator: Optional[str] = None
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None
    status: str = "ok"  # "ok" | "error"
    latency_ms: float = 0.0
    total_tokens: int = 0
    spans: List[SpanRecord] = Field(default_factory=list)
    scores: List[TraceScore] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    langfuse_synced: bool = False
    created_at: datetime = Field(default_factory=utc_now)


class ObservabilityDashboard(BaseModel):
    """Aggregated Langfuse dashboard metrics and recent traces."""

    telemetry_provider: str
    langfuse_host: Optional[str] = None
    langfuse_configured: bool = False
    langfuse_sdk_installed: bool = False
    total_traces: int = 0
    total_generations: int = 0
    total_tokens: int = 0
    avg_latency_ms: float = 0.0
    error_rate: float = 0.0
    avg_scores: Dict[str, float] = Field(default_factory=dict)
    by_provider: Dict[str, int] = Field(default_factory=dict)
    by_template: Dict[str, int] = Field(default_factory=dict)
    recent_traces: List[TraceRecord] = Field(default_factory=list)


def builtin_templates() -> List[ProjectTemplateRecord]:
    """Return curated built-in LangGraph & LangChain project templates."""
    return [
        ProjectTemplateRecord(
            id="tpl-enterprise-calm-langgraph",
            name="Enterprise FINOS CALM (LangGraph)",
            description=(
                "Multi-stage LangGraph StateGraph pipeline discovering a grounded ontology, "
                "validating controls, and compiling FINOS CALM 1.0 YAML with schema verification."
            ),
            orchestrator="langgraph",
            tags=["calm", "enterprise", "langgraph", "security-controls"],
            workflow_nodes=[
                WorkflowNodeSpec(id="ingest", stage="ingest", next_node="discover"),
                WorkflowNodeSpec(id="discover", stage="discover_ontology", next_node="ground"),
                WorkflowNodeSpec(id="ground", stage="ground_ontology", next_node="render"),
                WorkflowNodeSpec(id="render", stage="render", next_node="validate"),
                WorkflowNodeSpec(id="validate", stage="validate", next_node=None),
            ],
            default_config=ProjectConfig(
                output_target="calm",
                output_format="yaml",
                llm_provider="mock",
                ontology_engine="native_graph",
                eval_engine="nvidia_auto_ontology_eval",
                template_id="tpl-enterprise-calm-langgraph",
            ),
            is_builtin=True,
        ),
        ProjectTemplateRecord(
            id="tpl-c4-microservices-langgraph",
            name="C4 Microservices Blueprint (LangGraph)",
            description=(
                "LangGraph workflow tailored for distributed services, API gateways, and datastores "
                "compiled into validated C4 Context/Container/Component JSON."
            ),
            orchestrator="langgraph",
            tags=["c4", "microservices", "langgraph"],
            workflow_nodes=[
                WorkflowNodeSpec(id="ingest", stage="ingest", next_node="discover"),
                WorkflowNodeSpec(id="discover", stage="discover_ontology", next_node="render"),
                WorkflowNodeSpec(id="render", stage="render", next_node="validate"),
                WorkflowNodeSpec(id="validate", stage="validate", next_node=None),
            ],
            default_config=ProjectConfig(
                output_target="c4",
                output_format="json",
                llm_provider="mock",
                ontology_engine="native_graph",
                eval_engine="native_eval",
                template_id="tpl-c4-microservices-langgraph",
            ),
            is_builtin=True,
        ),
        ProjectTemplateRecord(
            id="tpl-structurizr-docs-langchain",
            name="Structurizr Docs & Wiki Chain (LangChain)",
            description=(
                "Sequential LangChain prompt pipeline turning Confluence wikis, Word specs, and "
                "codebases into Structurizr Workspace JSON ready for Structurizr Lite."
            ),
            orchestrator="langchain",
            tags=["structurizr", "wiki", "langchain"],
            workflow_nodes=[
                WorkflowNodeSpec(id="ingest", stage="ingest", next_node="discover"),
                WorkflowNodeSpec(id="discover", stage="discover_ontology", next_node="render"),
                WorkflowNodeSpec(id="render", stage="render", next_node="validate"),
                WorkflowNodeSpec(id="validate", stage="validate", next_node=None),
            ],
            default_config=ProjectConfig(
                output_target="structurizr",
                output_format="json",
                llm_provider="mock",
                ontology_engine="native_graph",
                eval_engine="native_eval",
                template_id="tpl-structurizr-docs-langchain",
            ),
            is_builtin=True,
        ),
        ProjectTemplateRecord(
            id="tpl-nvidia-ontology-langgraph",
            name="NVIDIA Auto Ontology + Eval Graph (LangGraph)",
            description=(
                "Full ontology-first LangGraph template pre-wired for NVIDIA Auto Ontology grounding "
                "and NVIDIA auto-ontology-eval dual-arm benchmarking with CALM JSON output."
            ),
            orchestrator="langgraph",
            tags=["nvidia", "ontology", "eval", "langgraph"],
            workflow_nodes=[
                WorkflowNodeSpec(id="ingest", stage="ingest", next_node="discover"),
                WorkflowNodeSpec(id="discover", stage="discover_ontology", next_node="ground"),
                WorkflowNodeSpec(id="ground", stage="ground_ontology", next_node="render"),
                WorkflowNodeSpec(id="render", stage="render", next_node="validate"),
                WorkflowNodeSpec(id="validate", stage="validate", next_node=None),
            ],
            default_config=ProjectConfig(
                output_target="calm",
                output_format="json",
                llm_provider="mock",
                ontology_engine="nvidia_auto_ontology",
                eval_engine="nvidia_auto_ontology_eval",
                template_id="tpl-nvidia-ontology-langgraph",
            ),
            is_builtin=True,
        ),
    ]

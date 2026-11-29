"""Abstract plugin contracts enabling technology-agnostic plug-and-play pipelines."""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Tuple, Type

from pydantic import BaseModel

from archsynth.domain.eval_models import (
    DualArmBenchmarkReport,
    EvalBenchmarkCase,
    JudgeReport,
    JudgeRow,
    RetrievalCase,
    RetrievalReport,
)
from archsynth.domain.models import IngestedArtifact, Role
from archsynth.domain.ontology import (
    ArchitectureOntology,
    OntologyQueryResult,
    OntologyValidationReport,
)
from archsynth.domain.skills import SkillContext, SkillMatch, SkillSpec, evaluate_triggers
from archsynth.utils.guardrails import GateDecision, LLMGuardrailsConfig, RetrievedChunk


class PluginCategory(str, Enum):
    """Categories registered in the dynamic PluginRegistry."""

    SOURCES = "sources"
    ONTOLOGY = "ontology"
    EVAL = "eval"
    LLM = "llm"
    OUTPUTS = "outputs"
    SERIALIZERS = "serializers"
    WORKFLOWS = "workflows"
    TELEMETRY = "telemetry"
    STORAGE = "storage"
    SKILLS = "skills"
    GUARDRAILS = "guardrails"
    IDENTITY = "identity"


class EmptyConfig(BaseModel):
    """Default empty config model for plugins requiring no parameters."""


class PluginDescriptor(BaseModel):
    """Self-describing plugin metadata + JSON Schema used by React UI and CLI."""

    name: str
    category: PluginCategory
    display_name: str
    description: str
    version: str = "1.0.0"
    config_schema: Dict[str, Any]


class BasePlugin(ABC):
    """Base class for all ArchSynth plugins."""

    name: str
    category: PluginCategory
    display_name: str
    description: str
    version: str = "1.0.0"
    config_model: Type[BaseModel] = EmptyConfig

    def validate_config(self, raw_config: Dict[str, Any]) -> BaseModel:
        """Validate plugin configuration against its Pydantic config_model."""
        return self.config_model.model_validate(raw_config)

    def describe(self) -> PluginDescriptor:
        """Export metadata and JSON Schema for schema-driven UI/CLI forms."""
        return PluginDescriptor(
            name=self.name,
            category=self.category,
            display_name=self.display_name,
            description=self.description,
            version=self.version,
            config_schema=self.config_model.model_json_schema(),
        )


class SourcePlugin(BasePlugin):
    """Pluggable input connector reading code, docs, wikis, diagrams, or chat."""

    category = PluginCategory.SOURCES

    @abstractmethod
    def ingest(
        self,
        source_id: str,
        config: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
    ) -> List[IngestedArtifact]:
        """Read external/local content and return normalized IngestedArtifacts."""


class LLMProviderPlugin(BasePlugin):
    """Pluggable LLM inference provider (Mock, OpenAI, Anthropic, Gemini, Ollama)."""

    category = PluginCategory.LLM

    @abstractmethod
    def complete(
        self,
        prompt: str,
        system_prompt: str = "",
        config: Optional[Dict[str, Any]] = None,
        images_base64: Optional[List[Tuple[str, str]]] = None,
    ) -> str:
        """Generate a text/JSON completion (optionally multimodal with images)."""


class OntologyPlugin(BasePlugin):
    """Pluggable ontology engine implementing Discover -> Ground -> Validate -> Query -> Learn."""

    category = PluginCategory.ONTOLOGY

    @abstractmethod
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
        """Discover entities, relations, and business terms from ingested artifacts."""

    @abstractmethod
    def ground(
        self,
        ontology: ArchitectureOntology,
        config: Optional[Dict[str, Any]] = None,
    ) -> ArchitectureOntology:
        """Ground ontology entities with certified business definitions and lineage."""

    @abstractmethod
    def validate(
        self,
        ontology: ArchitectureOntology,
        config: Optional[Dict[str, Any]] = None,
    ) -> OntologyValidationReport:
        """Validate ontology integrity and grounding coverage."""

    @abstractmethod
    def query(
        self,
        ontology: ArchitectureOntology,
        question: str,
        top_k: int = 5,
        config: Optional[Dict[str, Any]] = None,
    ) -> OntologyQueryResult:
        """Query the ontology for grounded architecture/business answers."""


class OntologyEvalPlugin(BasePlugin):
    """Pluggable ontology evaluation module (dual-arm, retrieval, standalone judge)."""

    category = PluginCategory.EVAL

    @abstractmethod
    def run_dual_arm(
        self,
        ontology: ArchitectureOntology,
        raw_context: str,
        cases: Sequence[EvalBenchmarkCase],
        llm_provider: LLMProviderPlugin,
        llm_config: Optional[Dict[str, Any]] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> DualArmBenchmarkReport:
        """Compare raw baseline (control) vs. ontology-grounded (treatment) performance."""

    @abstractmethod
    def evaluate_retrieval(
        self,
        ontology: ArchitectureOntology,
        cases: Sequence[RetrievalCase],
        config: Optional[Dict[str, Any]] = None,
    ) -> RetrievalReport:
        """Measure Precision@K, Recall@K, and MRR for ontology retrieval."""

    @abstractmethod
    def run_judge(
        self,
        rows: Sequence[JudgeRow],
        llm_provider: Optional[LLMProviderPlugin] = None,
        llm_config: Optional[Dict[str, Any]] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> JudgeReport:
        """Standalone judge / re-scorer for evaluation CSV/JSON outputs."""


class OutputFormatterPlugin(BasePlugin):
    """Pluggable architecture output renderer (C4, Structurizr, CALM, Ontology Graph)."""

    category = PluginCategory.OUTPUTS

    @abstractmethod
    def render(self, ontology: ArchitectureOntology) -> Dict[str, Any]:
        """Project canonical ArchitectureOntology into target standard structure."""

    @abstractmethod
    def validate_output(self, payload: Dict[str, Any]) -> List[str]:
        """Validate rendered payload against target standard schema."""


class SerializerPlugin(BasePlugin):
    """Pluggable output serializer (JSON, YAML)."""

    category = PluginCategory.SERIALIZERS
    media_type: str = "application/json"
    file_extension: str = ".json"

    @abstractmethod
    def serialize(self, payload: Dict[str, Any]) -> str:
        """Serialize structured payload into text output."""


class WorkflowTemplatePlugin(BasePlugin):
    """Pluggable workflow orchestrator (LangGraph StateGraph or LangChain chain)."""

    category = PluginCategory.WORKFLOWS

    @abstractmethod
    def execute_template(
        self,
        template: Any,
        state: Dict[str, Any],
        handlers: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Execute a template's node graph/chain over state and return final state + trace spans."""


class TelemetryPlugin(BasePlugin):
    """Pluggable LLM observability / monitoring sink (Langfuse or Local)."""

    category = PluginCategory.TELEMETRY

    @abstractmethod
    def emit_trace(
        self,
        trace: Any,
        config: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Forward a TraceRecord (with spans & scores) to the monitoring backend."""

    @abstractmethod
    def status(self, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Return connectivity and SDK availability metadata."""


class SkillConfig(BaseModel):
    """Per-skill configuration surfaced in the schema-driven plugin catalog."""

    enabled: bool = True


class SkillPlugin(BasePlugin):
    """Declarative skill pack: deterministic triggers + injected detection heuristics & output schema."""

    category = PluginCategory.SKILLS
    config_model: Type[BaseModel] = SkillConfig

    def __init__(self, spec: SkillSpec) -> None:
        self.spec = spec
        self.name = spec.id
        self.display_name = spec.name
        self.description = spec.description or f"{spec.category} skill ({spec.phase} phase)"

    def applies_to_phase(self, phase: str) -> bool:
        """Return True when this skill participates in the requested Map-Reduce phase."""
        return self.spec.phase == "both" or self.spec.phase == phase

    def matches(self, ctx: SkillContext) -> SkillMatch:
        """Stage 0: evaluate deterministic triggers (zero LLM tokens)."""
        return evaluate_triggers(self.spec.id, self.spec.triggers, ctx)


class ArtifactStoragePlugin(BasePlugin):
    """Pluggable decoupled storage backend for generated project architecture artifacts."""

    category = PluginCategory.STORAGE

    @abstractmethod
    def publish(
        self,
        project_id: str,
        project_name: str,
        run_id: str,
        files: Dict[str, str],
        config: Optional[Dict[str, Any]] = None,
        context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Persist project architecture artifacts outside source code and return location metadata."""


class GuardrailProviderPlugin(BasePlugin):
    """Pluggable 4-Gate Guardrails adapter port (Native, NVIDIA NeMo Guardrails, Meta Llama Guard, BYO)."""

    category = PluginCategory.GUARDRAILS

    @abstractmethod
    def gate1_ingestion(
        self,
        artifacts: Sequence[IngestedArtifact],
        actor_role: str,
        cfg: LLMGuardrailsConfig,
        provider_config: Optional[Dict[str, Any]] = None,
    ) -> Tuple[List[IngestedArtifact], GateDecision]:
        """Gate 1 (Ingestion): PII/secret redaction, malicious payload strip, RBAC metadata tagging."""

    @abstractmethod
    def gate2_input(
        self,
        user_query: str,
        actor_role: str,
        cfg: LLMGuardrailsConfig,
        provider_config: Optional[Dict[str, Any]] = None,
    ) -> Tuple[str, GateDecision]:
        """Gate 2 (Input): Prompt injection/jailbreak detection, topic & scope check, user RBAC filter."""

    @abstractmethod
    def gate3_context(
        self,
        chunks: Sequence[RetrievedChunk],
        actor_role: str,
        cfg: LLMGuardrailsConfig,
        provider_config: Optional[Dict[str, Any]] = None,
    ) -> Tuple[str, List[RetrievedChunk], GateDecision]:
        """Gate 3 (Context): Indirect injection sanitizer, RBAC & confidence filter, delimiter isolation."""

    @abstractmethod
    def gate4_output(
        self,
        reply_text: str,
        cfg: LLMGuardrailsConfig,
        grounded_entities: Sequence[str],
        provider_config: Optional[Dict[str, Any]] = None,
    ) -> Tuple[str, GateDecision]:
        """Gate 4 (Output): Grounding/hallucination check, provenance citation, output PII/policy filter."""

    def status(self, provider_config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Return adapter readiness, SDK availability, and remote endpoint status."""
        return {"provider": self.name, "ready": True}


class DirectoryIdentity(BaseModel):
    """Normalized authenticated user identity and group-mapped RBAC role from any directory."""

    username: str
    email: str
    full_name: str
    role: Role
    groups: List[str] = []
    provider: str = "local"
    external_id: str = ""


class IdentityProviderPlugin(BasePlugin):
    """Pluggable authentication & RBAC directory adapter (Local, LDAP/AD, OIDC/Entra/Okta, BYO)."""

    category = PluginCategory.IDENTITY

    @abstractmethod
    def authenticate(
        self,
        username_or_email: str,
        password: str,
        config: Optional[Dict[str, Any]] = None,
    ) -> Optional[DirectoryIdentity]:
        """Authenticate against the directory and return DirectoryIdentity with mapped RBAC Role."""

    @abstractmethod
    def map_groups_to_role(
        self,
        groups: Sequence[str],
        config: Optional[Dict[str, Any]] = None,
    ) -> Role:
        """Map directory group DNs/names to the highest-privilege ArchSynth RBAC role."""

    def status(self, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Return directory connectivity and SDK availability metadata."""
        return {"provider": self.name, "ready": True}

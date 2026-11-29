"""Pydantic request and response DTOs for FastAPI v1 endpoints."""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from archsynth.domain.eval_models import EvalBenchmarkCase, JudgeRow, RetrievalCase
from archsynth.domain.models import ProjectConfig, Role, UserRecord
from archsynth.domain.templates import WorkflowNodeSpec


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    full_name: str = Field(..., min_length=1, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    role: Role = Role.ARCHITECT


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)
    provider: str = Field(default="local", min_length=1, max_length=64)
    provider_config: Dict[str, Any] = Field(default_factory=dict)


class AuthScheme(str, Enum):
    BEARER = "bearer"


class TokenResponse(BaseModel):
    access_token: str
    token_type: AuthScheme = AuthScheme.BEARER
    user: UserRecord


class UpdateRoleRequest(BaseModel):
    role: Role


class AdminUpdateUserRequest(BaseModel):
    email: Optional[str] = Field(default=None, min_length=5, max_length=255)
    full_name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    role: Optional[Role] = None
    is_active: Optional[bool] = None
    password: Optional[str] = Field(default=None, min_length=8, max_length=128)


class CreateProjectRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: str = Field(default="", max_length=2000)
    config: ProjectConfig = Field(default_factory=ProjectConfig)


class UpdateProjectRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=2000)
    config: Optional[ProjectConfig] = None


class CreateSourceRequest(BaseModel):
    plugin_name: str = Field(..., min_length=1, max_length=64)
    label: str = Field(..., min_length=1, max_length=255)
    config: Dict[str, Any] = Field(default_factory=dict)


class SendChatRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=8000)


class BuildOntologyRequest(BaseModel):
    engine_override: Optional[str] = None


class QueryOntologyRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=25)


class CertifyEntityRequest(BaseModel):
    certified: bool = True


class BatchCertifyEntitiesRequest(BaseModel):
    entity_ids: List[str] = Field(..., min_length=1)
    certified: bool = True


class AddBusinessTermRequest(BaseModel):
    term: str = Field(..., min_length=1, max_length=128)
    definition: str = Field(..., min_length=1, max_length=2000)
    certified: bool = True


class RunDualArmEvalRequest(BaseModel):
    cases: Optional[List[EvalBenchmarkCase]] = None
    engine_override: Optional[str] = None


class RunRetrievalEvalRequest(BaseModel):
    cases: Optional[List[RetrievalCase]] = None
    engine_override: Optional[str] = None


class RunJudgeEvalRequest(BaseModel):
    rows: List[JudgeRow] = Field(..., min_length=1)
    engine_override: Optional[str] = None


class SynthesizeRequest(BaseModel):
    output_target: Optional[str] = None
    output_format: Optional[str] = None
    rebuild_ontology: bool = True
    read_channels: Optional[List[str]] = None
    auto_select_target: bool = False
    force_regenerate: bool = False
    architecture_lens: Optional[str] = Field(
        default=None,
        pattern=(
            "^(solution_architect|enterprise_architect|security_architect|"
            "data_architect|information_architect|cloud_platform_architect)$"
        ),
    )
    code_analyzer: Optional[Literal["static_ast", "treesitter_networkx", "hybrid"]] = None


class UpdateArtifactRunRequest(BaseModel):
    rendered_output: Optional[str] = None
    markdown_blueprint: Optional[str] = None
    mermaid_diagram: Optional[str] = None


class UpdateSourceRequest(BaseModel):
    label: Optional[str] = Field(default=None, max_length=255)
    config: Optional[Dict[str, Any]] = None


class ChatModifyArtifactRequest(BaseModel):
    instruction: str = Field(..., min_length=1, max_length=4000)
    target_section: str = Field(default="all", pattern="^(all|blueprint|mermaid|spec|diagram)$")


class PublishArtifactRequest(BaseModel):
    provider_override: Optional[str] = None
    storage_config: Optional[Dict[str, Any]] = None


class CreateTemplateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: str = Field(default="", max_length=2000)
    orchestrator: str = Field(default="langgraph", pattern="^(langgraph|langchain)$")
    system_prompt: str = Field(default="", max_length=4000)
    workflow_nodes: Optional[List[WorkflowNodeSpec]] = None
    tags: List[str] = Field(default_factory=list)
    default_config: ProjectConfig = Field(default_factory=ProjectConfig)
    default_sources: List[Dict[str, Any]] = Field(default_factory=list)


class SpinOffProjectRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: str = Field(default="", max_length=2000)
    output_target: Optional[str] = None
    output_format: Optional[str] = None
    llm_provider: Optional[str] = None
    llm_config: Optional[Dict[str, Any]] = None
    ontology_engine: Optional[str] = None
    eval_engine: Optional[str] = None

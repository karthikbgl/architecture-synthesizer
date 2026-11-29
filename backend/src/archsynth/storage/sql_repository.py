"""Modular SQLAlchemy 2.0 repository facade composing domain-specific repositories."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from archsynth.domain.models import (
    ChatMessageRecord,
    EvalRunRecord,
    ProjectRecord,
    Role,
    SourceRecord,
    SynthesisRunRecord,
    UserPreferences,
    UserRecord,
)
from archsynth.domain.ontology import ArchitectureOntology
from archsynth.domain.templates import ProjectTemplateRecord, TraceRecord
from archsynth.storage.models import Base
from archsynth.storage.repositories import (
    ChatSqlRepository,
    OntologySqlRepository,
    ProjectSqlRepository,
    RunSqlRepository,
    SourceSqlRepository,
    TelemetrySqlRepository,
    TemplateSqlRepository,
    UserSqlRepository,
)


def _prepare_sqlite_parent(database_url: str) -> None:
    if database_url.startswith("sqlite:///") and ":memory:" not in database_url:
        raw_path = database_url.replace("sqlite:///", "", 1)
        Path(raw_path).parent.mkdir(parents=True, exist_ok=True)


class SqlRepository:
    """Facade implementing Repository Protocol by delegating to focused domain repositories."""

    def __init__(self, database_url: str) -> None:
        _prepare_sqlite_parent(database_url)
        connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
        self.engine: Engine = create_engine(
            database_url,
            future=True,
            pool_pre_ping=True,
            connect_args=connect_args,
        )
        session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.users = UserSqlRepository(session_factory)
        self.projects = ProjectSqlRepository(session_factory)
        self.sources = SourceSqlRepository(session_factory)
        self.chat = ChatSqlRepository(session_factory)
        self.ontology = OntologySqlRepository(session_factory)
        self.runs = RunSqlRepository(session_factory)
        self.templates = TemplateSqlRepository(session_factory)
        self.telemetry = TelemetrySqlRepository(session_factory)

    def init_schema(self) -> None:
        Base.metadata.create_all(self.engine)
        # Non-destructive column upgrade for existing SQLite/Postgres databases lacking soft-delete columns
        cols = {c["name"] for c in inspect(self.engine).get_columns("projects")}
        user_cols = {c["name"] for c in inspect(self.engine).get_columns("users")}
        with self.engine.begin() as conn:
            if "deleted_at" not in cols:
                conn.execute(text("ALTER TABLE projects ADD COLUMN deleted_at DATETIME"))
            if "deleted_by" not in cols:
                conn.execute(text("ALTER TABLE projects ADD COLUMN deleted_by VARCHAR(64)"))
            if "preferences_json" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN preferences_json TEXT DEFAULT '{}'"))

    def health_check(self) -> bool:
        try:
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    # --- Users ---
    def create_user(self, user: UserRecord, password_hash: str) -> UserRecord:
        return self.users.create(user, password_hash)

    def get_user_by_email(self, email: str) -> Optional[Tuple[UserRecord, str]]:
        return self.users.get_by_email(email)

    def get_user_by_id(self, user_id: str) -> Optional[UserRecord]:
        return self.users.get_by_id(user_id)

    def list_users(self) -> List[UserRecord]:
        return self.users.list_all()

    def update_user_role(self, user_id: str, role: Role) -> Optional[UserRecord]:
        return self.users.update_role(user_id, role)

    def update_user_preferences(self, user_id: str, preferences: UserPreferences) -> Optional[UserRecord]:
        return self.users.update_preferences(user_id, preferences)

    def update_user_profile(
        self,
        user_id: str,
        *,
        email: Optional[str] = None,
        full_name: Optional[str] = None,
        role: Optional[Role] = None,
        is_active: Optional[bool] = None,
        password_hash: Optional[str] = None,
    ) -> Optional[UserRecord]:
        return self.users.update_profile(
            user_id,
            email=email,
            full_name=full_name,
            role=role,
            is_active=is_active,
            password_hash=password_hash,
        )

    def delete_user(self, user_id: str) -> bool:
        return self.users.delete(user_id)

    # --- Projects ---
    def create_project(self, project: ProjectRecord, encrypted_config: str) -> ProjectRecord:
        return self.projects.create(project, encrypted_config)

    def get_project(self, project_id: str) -> Optional[Tuple[ProjectRecord, str]]:
        return self.projects.get(project_id)

    def list_projects(self, owner_id: Optional[str] = None) -> List[Tuple[ProjectRecord, str]]:
        return self.projects.list_all(owner_id=owner_id)

    def update_project(self, project: ProjectRecord, encrypted_config: str) -> Optional[ProjectRecord]:
        return self.projects.update(project, encrypted_config)

    def delete_project(self, project_id: str, deleted_by: Optional[str] = None) -> bool:
        return self.projects.delete(project_id, deleted_by=deleted_by)

    # --- Sources ---
    def create_source(self, source: SourceRecord, encrypted_config: str) -> SourceRecord:
        return self.sources.create(source, encrypted_config)

    def list_sources(self, project_id: str) -> List[Tuple[SourceRecord, str]]:
        return self.sources.list_by_project(project_id)

    def update_source(
        self, project_id: str, source_id: str, label: str, encrypted_config: str
    ) -> Optional[SourceRecord]:
        return self.sources.update(project_id, source_id, label, encrypted_config)

    def delete_source(self, project_id: str, source_id: str) -> bool:
        return self.sources.delete(project_id, source_id)

    # --- Chat ---
    def add_chat_message(self, message: ChatMessageRecord) -> ChatMessageRecord:
        return self.chat.add(message)

    def list_chat_messages(self, project_id: str) -> List[ChatMessageRecord]:
        return self.chat.list_by_project(project_id)

    # --- Ontology ---
    def save_ontology(self, ontology: ArchitectureOntology) -> ArchitectureOntology:
        return self.ontology.save(ontology)

    def get_latest_ontology(self, project_id: str) -> Optional[ArchitectureOntology]:
        return self.ontology.get_latest(project_id)

    # --- Runs ---
    def create_synthesis_run(self, run: SynthesisRunRecord) -> SynthesisRunRecord:
        return self.runs.create_synthesis_run(run)

    def list_synthesis_runs(self, project_id: str) -> List[SynthesisRunRecord]:
        return self.runs.list_synthesis_runs(project_id)

    def get_synthesis_run(self, run_id: str) -> Optional[SynthesisRunRecord]:
        return self.runs.get_synthesis_run(run_id)

    def update_synthesis_run(self, run: SynthesisRunRecord) -> Optional[SynthesisRunRecord]:
        return self.runs.update_synthesis_run(run)

    def create_eval_run(self, run: EvalRunRecord) -> EvalRunRecord:
        return self.runs.create_eval_run(run)

    def list_eval_runs(self, project_id: str) -> List[EvalRunRecord]:
        return self.runs.list_eval_runs(project_id)

    # --- Templates ---
    def save_template(
        self, template: ProjectTemplateRecord, encrypted_default_config: str
    ) -> ProjectTemplateRecord:
        return self.templates.save(template, encrypted_default_config)

    def get_template(self, template_id: str) -> Optional[Tuple[ProjectTemplateRecord, str]]:
        return self.templates.get(template_id)

    def list_templates(self) -> List[Tuple[ProjectTemplateRecord, str]]:
        return self.templates.list_all()

    def delete_template(self, template_id: str) -> bool:
        return self.templates.delete(template_id)

    # --- Telemetry ---
    def save_trace(self, trace: TraceRecord) -> TraceRecord:
        return self.telemetry.save_trace(trace)

    def list_traces(self, project_id: Optional[str] = None, limit: int = 100) -> List[TraceRecord]:
        return self.telemetry.list_traces(project_id=project_id, limit=limit)

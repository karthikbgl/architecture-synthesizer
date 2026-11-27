"""Shared pytest fixtures for ArchSynth unit, integration, and security tests."""

from __future__ import annotations

from pathlib import Path
from typing import Dict

import pytest
from fastapi.testclient import TestClient

from archsynth.config import Settings
from archsynth.container import AppContainer, build_container
from archsynth.domain.models import Role
from archsynth.main import create_app


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    """Isolated 12-Factor Settings backed by a temporary SQLite DB and upload root."""
    db_file = tmp_path / "test.db"
    uploads = tmp_path / "uploads"
    return Settings(
        env="test",
        database_url=f"sqlite:///{db_file}",
        jwt_secret_key="test-jwt-secret-key-at-least-32-bytes-long!!",
        secret_encryption_key="test-encryption-passphrase-for-fernet",
        allowed_local_roots=[str(tmp_path)],
        upload_dir=str(uploads),
        max_upload_bytes=1024 * 1024,
    )


@pytest.fixture
def container(test_settings: Settings) -> AppContainer:
    return build_container(settings=test_settings)


@pytest.fixture
def client(container: AppContainer) -> TestClient:
    app = create_app(container=container)
    return TestClient(app)


@pytest.fixture
def admin_headers(container: AppContainer) -> Dict[str, str]:
    container.auth.register(
        email="admin@example.com",
        full_name="Admin User",
        password="AdminPassword123!",
        role=Role.ADMIN,
        allow_admin_bootstrap=True,
    )
    _, token = container.auth.authenticate("admin@example.com", "AdminPassword123!")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def architect_headers(container: AppContainer) -> Dict[str, str]:
    container.auth.register(
        email="architect@example.com",
        full_name="Lead Architect",
        password="ArchPassword123!",
        role=Role.ARCHITECT,
    )
    _, token = container.auth.authenticate("architect@example.com", "ArchPassword123!")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def viewer_headers(container: AppContainer) -> Dict[str, str]:
    container.auth.register(
        email="viewer@example.com",
        full_name="Read Only Viewer",
        password="ViewPassword123!",
        role=Role.VIEWER,
    )
    _, token = container.auth.authenticate("viewer@example.com", "ViewPassword123!")
    return {"Authorization": f"Bearer {token}"}

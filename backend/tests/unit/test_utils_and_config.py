"""Unit tests for 12-Factor config and centralized DRY utility modules."""

from __future__ import annotations

import base64
from pathlib import Path

import httpx
import jwt
import pytest

from archsynth.config import Settings, clear_settings_cache, get_settings
from archsynth.utils.crypto import (
    SECRET_MASK,
    SecretCipher,
    create_access_token,
    decode_access_token,
    hash_password,
    mask_sensitive_config,
    verify_password,
)
from archsynth.utils.files import (
    PathSecurityError,
    ensure_safe_path,
    read_limited_bytes,
    sanitize_filename,
    sha256_text,
    validate_extension,
)
from archsynth.utils.http import SafeHttpClient, SSRFBlockedError, validate_outbound_url
from archsynth.utils.logging import configure_logging, get_logger, redact_dict
from archsynth.utils.pagination import paginate
from archsynth.utils.serialization import dumps_data, loads_data, validate_json_schema

pytestmark = pytest.mark.unit


def test_config_production_validation() -> None:
    clear_settings_cache()
    s = get_settings()
    assert s.app_name == "archsynth"
    assert s.pypi_index_url == "https://pypi.org/simple"
    assert s.resolved_allowed_roots()
    custom_pypi = Settings(pypi_index_url="https://artifactory.corp.internal/pypi/simple")
    assert custom_pypi.pypi_index_url == "https://artifactory.corp.internal/pypi/simple"

    with pytest.raises(ValueError, match="ARCHSYNTH_JWT_SECRET_KEY"):
        Settings(env="production", jwt_secret_key="short", secret_encryption_key="x")

    valid_fernet = base64.urlsafe_b64encode(b"0" * 32).decode("ascii")
    with pytest.raises(ValueError, match="ARCHSYNTH_SECRET_ENCRYPTION_KEY"):
        Settings(
            env="production",
            jwt_secret_key="a" * 40,
            secret_encryption_key="",
        )
    with pytest.raises(ValueError, match="Fernet"):
        Settings(
            env="production",
            jwt_secret_key="a" * 40,
            secret_encryption_key="not-a-valid-key",
        )
    prod = Settings(
        env="production",
        jwt_secret_key="a" * 40,
        secret_encryption_key=valid_fernet,
    )
    assert prod.env == "production"


def test_crypto_password_jwt_and_fernet() -> None:
    with pytest.raises(ValueError, match="at least 8"):
        hash_password("short")
    hashed = hash_password("StrongPassword!123")
    assert verify_password("StrongPassword!123", hashed)
    assert not verify_password("wrong", hashed)
    assert not verify_password("StrongPassword!123", "bad$format")
    assert not verify_password("StrongPassword!123", "pbkdf2$1$2$3$a$b")

    secret = "super-secret-jwt-key-that-is-32-bytes-long"
    token = create_access_token("usr-1", "architect", secret, expire_minutes=15)
    claims = decode_access_token(token, secret)
    assert claims["sub"] == "usr-1"
    assert claims["role"] == "architect"

    with pytest.raises(jwt.InvalidAlgorithmError):
        decode_access_token(token, secret, algorithm="HS512")

    key = base64.urlsafe_b64encode(b"1" * 32).decode("ascii")
    cipher = SecretCipher(key)
    enc = cipher.encrypt_dict({"api_token": "abc", "nested": {"secret": "xyz"}, "host": "ok"})
    assert cipher.decrypt_dict(enc)["api_token"] == "abc"

    other_cipher = SecretCipher(base64.urlsafe_b64encode(b"2" * 32).decode("ascii"))
    with pytest.raises(ValueError, match="Unable to decrypt"):
        other_cipher.decrypt_text(enc)

    bad_payload = cipher.encrypt_text("[1, 2, 3]")
    with pytest.raises(ValueError, match="not a dictionary"):
        cipher.decrypt_dict(bad_payload)

    masked = mask_sensitive_config({"api_token": "abc", "nested": {"password": "pw"}, "host": "h"})
    assert masked["api_token"] == SECRET_MASK
    assert masked["nested"]["password"] == SECRET_MASK
    assert masked["host"] == "h"


def test_http_ssrf_and_retries() -> None:
    with pytest.raises(SSRFBlockedError):
        validate_outbound_url("file:///etc/passwd")
    with pytest.raises(SSRFBlockedError):
        validate_outbound_url("http://169.254.169.254/latest/meta-data/")
    with pytest.raises(SSRFBlockedError):
        validate_outbound_url("http://127.0.0.1:8000/admin")
    with pytest.raises(SSRFBlockedError):
        validate_outbound_url("http://localhost:8000")
    with pytest.raises(SSRFBlockedError):
        validate_outbound_url("https://")

    assert validate_outbound_url("http://localhost:11434", allowed_private_hosts=["localhost"])
    assert validate_outbound_url("https://example.invalid/api")

    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(503, json={"err": "retry"})
        return httpx.Response(200, json={"ok": True, "method": request.method})

    client = SafeHttpClient(
        max_retries=2,
        backoff_seconds=0.001,
        allow_private=True,
        transport=httpx.MockTransport(handler),
    )
    assert client.get_json("https://api.example.com/test") == {"ok": True, "method": "GET"}
    assert client.post_json("https://api.example.com/test", {"a": 1})["method"] == "POST"
    assert attempts["count"] == 3


def test_files_serialization_logging_and_pagination(tmp_path: Path) -> None:
    target = tmp_path / "doc.md"
    target.write_text("hello", encoding="utf-8")
    assert ensure_safe_path(target, [tmp_path]) == target.resolve()
    with pytest.raises(PathSecurityError):
        ensure_safe_path("/etc/passwd", [tmp_path])
    with pytest.raises(PathSecurityError):
        ensure_safe_path(target, [])

    assert sanitize_filename("../../evil file!.md") == "evil_file_.md"
    with pytest.raises(PathSecurityError):
        sanitize_filename("...")

    assert validate_extension("diagram.SVG", [".svg"]) == ".svg"
    with pytest.raises(PathSecurityError):
        validate_extension("malware.exe", [".md"])

    assert read_limited_bytes(target, 100) == b"hello"
    with pytest.raises(PathSecurityError):
        read_limited_bytes(target, 2)
    assert len(sha256_text("abc")) == 64

    json_txt = dumps_data({"a": 1}, "json")
    yaml_txt = dumps_data({"a": 1}, "yaml")
    md_txt = dumps_data(
        {
            "name": "Documind",
            "nodes": [{"id": "n1", "name": "API", "kind": "container"}],
            "tags": ["arch", "api"],
            "empty_list": [],
            "custom": [{"foo": "bar"}],
        },
        "markdown",
    )
    assert "# Documind" in md_txt
    assert "| Name | Id | Kind |" in md_txt
    assert "- arch" in md_txt
    assert loads_data(md_txt, "markdown")["format"] == "markdown"
    with pytest.raises(ValueError, match="cannot be empty"):
        loads_data("   ", "markdown")
    assert loads_data(json_txt, "json") == {"a": 1}
    assert loads_data(yaml_txt, "yaml") == {"a": 1}
    with pytest.raises(ValueError, match="Unsupported serialization format"):
        dumps_data({}, "xml")
    with pytest.raises(ValueError, match="Unsupported serialization format"):
        loads_data("{}", "xml")

    errs = validate_json_schema({"a": "bad"}, {"type": "object", "properties": {"a": {"type": "integer"}}})
    assert len(errs) == 1

    configure_logging("INFO")
    logger = get_logger("test")
    logger.info("event", api_token="secret-val")
    assert redact_dict({"secret_key": "123"})["secret_key"] == SECRET_MASK

    page = paginate([1, 2, 3, 4, 5], offset=1, limit=2)
    assert page.items == [2, 3]
    assert page.total == 5

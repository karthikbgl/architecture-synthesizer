"""Shared reusable DRY utilities across ArchSynth."""

from __future__ import annotations

from archsynth.utils.crypto import (
    SecretCipher,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from archsynth.utils.files import ensure_safe_path, read_limited_bytes, sha256_text, validate_extension
from archsynth.utils.http import SafeHttpClient, validate_outbound_url
from archsynth.utils.logging import configure_logging, get_logger, redact_dict
from archsynth.utils.pagination import Page, paginate
from archsynth.utils.serialization import dumps_data, loads_data, validate_json_schema

__all__ = [
    "Page",
    "SafeHttpClient",
    "SecretCipher",
    "configure_logging",
    "create_access_token",
    "decode_access_token",
    "dumps_data",
    "ensure_safe_path",
    "get_logger",
    "hash_password",
    "loads_data",
    "paginate",
    "read_limited_bytes",
    "redact_dict",
    "sha256_text",
    "validate_extension",
    "validate_json_schema",
    "validate_outbound_url",
    "verify_password",
]

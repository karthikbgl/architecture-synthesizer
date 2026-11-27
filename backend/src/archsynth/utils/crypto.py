"""Centralized cryptography, password hashing, JWT, and secret encryption utilities."""

from __future__ import annotations

import base64
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import jwt
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_LEN = 32
SECRET_MASK = "***REDACTED***"  # noqa: S105  # nosec B105
SENSITIVE_KEY_MARKERS = ("token", "secret", "password", "api_key", "apikey", "key", "auth")


def hash_password(password: str) -> str:
    """Hash a password using memory-hard Scrypt with a random 16-byte salt."""
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long")
    salt = secrets.token_bytes(16)
    kdf = Scrypt(salt=salt, length=SCRYPT_LEN, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P)
    derived = kdf.derive(password.encode("utf-8"))
    salt_b64 = base64.urlsafe_b64encode(salt).decode("ascii")
    derived_b64 = base64.urlsafe_b64encode(derived).decode("ascii")
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt_b64}${derived_b64}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored Scrypt hash in constant time."""
    try:
        scheme, n_str, r_str, p_str, salt_b64, expected_b64 = stored_hash.split("$", 5)
        if scheme != "scrypt":
            return False
        salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
        expected = base64.urlsafe_b64decode(expected_b64.encode("ascii"))
        kdf = Scrypt(
            salt=salt,
            length=len(expected),
            n=int(n_str),
            r=int(r_str),
            p=int(p_str),
        )
        derived = kdf.derive(password.encode("utf-8"))
        return hmac.compare_digest(derived, expected)
    except Exception:
        return False


def create_access_token(
    subject: str,
    role: str,
    secret_key: str,
    algorithm: str = "HS256",
    expire_minutes: int = 60,
    extra_claims: Optional[Dict[str, Any]] = None,
) -> str:
    """Issue a signed JWT access token with standard registered claims."""
    now = datetime.now(timezone.utc)
    payload: Dict[str, Any] = {
        "sub": subject,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=expire_minutes)).timestamp()),
        "iss": "archsynth",
    }
    if extra_claims:
        payload.update(extra_claims)
    return str(jwt.encode(payload, secret_key, algorithm=algorithm))


def decode_access_token(
    token: str,
    secret_key: str,
    algorithm: str = "HS256",
) -> Dict[str, Any]:
    """Decode and strictly verify a JWT token, rejecting unsigned or expired tokens."""
    header = jwt.get_unverified_header(token)
    if header.get("alg") != algorithm:
        raise jwt.InvalidAlgorithmError("Token algorithm mismatch")
    decoded = jwt.decode(
        token,
        secret_key,
        algorithms=[algorithm],
        issuer="archsynth",
        options={"require": ["sub", "exp", "iat", "iss", "role"]},
    )
    return dict(decoded)


class SecretCipher:
    """Symmetric authenticated encryption wrapper (Fernet) for secrets at rest."""

    def __init__(self, fernet_key: str) -> None:
        self._fernet = Fernet(fernet_key.encode("utf-8"))

    def encrypt_text(self, plaintext: str) -> str:
        """Encrypt UTF-8 plaintext into a base64 ciphertext string."""
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt_text(self, ciphertext: str) -> str:
        """Decrypt base64 ciphertext back into UTF-8 plaintext."""
        try:
            return self._fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
        except InvalidToken as exc:
            raise ValueError("Unable to decrypt stored secret with configured key") from exc

    def encrypt_dict(self, data: Dict[str, Any]) -> str:
        """Serialize and encrypt a dictionary of credentials/config."""
        return self.encrypt_text(json.dumps(data, sort_keys=True))

    def decrypt_dict(self, ciphertext: str) -> Dict[str, Any]:
        """Decrypt and deserialize a dictionary of credentials/config."""
        loaded = json.loads(self.decrypt_text(ciphertext))
        if not isinstance(loaded, dict):
            raise ValueError("Decrypted secret payload is not a dictionary")
        return loaded


def mask_sensitive_config(config: Dict[str, Any]) -> Dict[str, Any]:
    """Return a copy of a configuration dictionary with secret-like fields masked."""
    masked: Dict[str, Any] = {}
    for key, value in config.items():
        lowered = key.lower()
        if isinstance(value, dict):
            masked[key] = mask_sensitive_config(value)
        elif isinstance(value, str) and any(marker in lowered for marker in SENSITIVE_KEY_MARKERS) and value:
            masked[key] = SECRET_MASK
        else:
            masked[key] = value
    return masked

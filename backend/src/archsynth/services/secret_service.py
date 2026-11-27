"""Centralized secret management service (encryption at rest, masking, and safe updates)."""

from __future__ import annotations

from typing import Any, Dict

from archsynth.utils.crypto import SECRET_MASK, SecretCipher, mask_sensitive_config


class SecretService:
    """Encapsulates secret encryption, decryption, masking, and redacted-value preservation.

    Abstracted as a dedicated service so Fernet can be swapped for AWS KMS or HashiCorp Vault
    without modifying any business service.
    """

    def __init__(self, cipher: SecretCipher) -> None:
        self._cipher = cipher

    def encrypt_config(self, config: Dict[str, Any]) -> str:
        """Encrypt a configuration dictionary for storage at rest."""
        return self._cipher.encrypt_dict(config)

    def decrypt_config(self, ciphertext: str, mask: bool = False) -> Dict[str, Any]:
        """Decrypt a stored configuration dictionary, optionally masking sensitive keys."""
        raw = self._cipher.decrypt_dict(ciphertext)
        return mask_sensitive_config(raw) if mask else raw

    @staticmethod
    def mask(config: Dict[str, Any]) -> Dict[str, Any]:
        """Return a copy of a configuration dictionary with sensitive fields masked."""
        return mask_sensitive_config(config)

    @classmethod
    def merge_preserving_masked(cls, previous: Dict[str, Any], incoming: Dict[str, Any]) -> Dict[str, Any]:
        """Preserve stored secret values whenever an update submits masked placeholders."""
        merged: Dict[str, Any] = {}
        for key, value in incoming.items():
            prev_val = previous.get(key)
            if isinstance(value, dict) and isinstance(prev_val, dict):
                merged[key] = cls.merge_preserving_masked(prev_val, value)
            elif value == SECRET_MASK and prev_val is not None:
                merged[key] = prev_val
            else:
                merged[key] = value
        return merged

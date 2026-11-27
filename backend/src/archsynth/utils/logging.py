"""12-Factor structured JSON logging with automatic secret redaction."""

from __future__ import annotations

import logging
import sys
from typing import Any, Dict, MutableMapping

import structlog

from archsynth.utils.crypto import mask_sensitive_config


def redact_dict(data: Dict[str, Any]) -> Dict[str, Any]:
    """Redact sensitive keys recursively prior to logging."""
    return mask_sensitive_config(data)


def _redact_processor(
    _logger: Any, _method_name: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    return mask_sensitive_config(dict(event_dict))


def configure_logging(level: str = "INFO") -> None:
    """Configure structured JSON logging routed to stderr so CLI stdout stays machine-parseable."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stderr,
        level=numeric_level,
        force=True,
    )
    structlog.configure(
        processors=[
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.stdlib.add_log_level,
            _redact_processor,
            structlog.processors.JSONRenderer(),
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Return a bound structured logger."""
    return structlog.get_logger(name)  # type: ignore[no-any-return]

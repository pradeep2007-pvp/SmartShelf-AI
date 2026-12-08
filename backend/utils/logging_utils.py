"""Structured backend logging with automatic secret redaction."""

import logging
import re
from typing import Iterable

from utils.config import get_settings

_SECRET_PATTERNS = (
    re.compile(r"gsk_[A-Za-z0-9_-]{8,}"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._-]{8,}"),
    re.compile(r"(?i)(groq_api_key|turso_auth_token|auth_token|api_key|authorization)\s*[=:]\s*['\"]?[^\s,'\";]+"),
    re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}(?:\.[A-Za-z0-9_-]{5,})?"),
)


def redact_secrets(text: str, extra_secrets: Iterable[str] = ()) -> str:
    """Replaces known API key patterns and runtime secret values with [REDACTED]."""
    if not text:
        return ""
    sanitized = str(text)

    settings = get_settings()
    candidates = list(extra_secrets)
    for secret_val in (
        settings.resolved_groq_api_key,
        settings.resolved_turso_token,
        settings.auth_secret_key,
    ):
        if secret_val and len(secret_val) >= 6:
            candidates.append(secret_val)

    for secret in candidates:
        if secret and secret in sanitized:
            sanitized = sanitized.replace(secret, "[REDACTED]")

    sanitized = _SECRET_PATTERNS[0].sub("gsk_[REDACTED]", sanitized)
    sanitized = _SECRET_PATTERNS[1].sub(r"\1[REDACTED]", sanitized)
    sanitized = _SECRET_PATTERNS[2].sub(r"\1=[REDACTED]", sanitized)
    sanitized = _SECRET_PATTERNS[3].sub("[REDACTED_JWT]", sanitized)
    return sanitized


class SecretRedactingFilter(logging.Filter):
    """Logging filter that guarantees secrets never appear in log messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = str(record.msg)
        record.msg = redact_secrets(rendered)
        record.args = ()
        return True


def _configure_redacted_logger(name: str) -> logging.Logger:
    """Returns a stream logger protected by SecretRedactingFilter."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        )
        handler.addFilter(SecretRedactingFilter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


def get_groq_logger() -> logging.Logger:
    """Returns configured logger for Groq API lifecycle events without exposing secrets."""
    return _configure_redacted_logger("smartshelf.groq")


def get_error_logger() -> logging.Logger:
    """Returns redacted application error logger."""
    return _configure_redacted_logger("smartshelf.errors")


def get_security_logger() -> logging.Logger:
    """Returns redacted security audit logger for auth, RBAC, and validation events."""
    return _configure_redacted_logger("smartshelf.security")

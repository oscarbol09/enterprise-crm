"""
Structured Logging Configuration with Secret Redaction & Log-Injection Sanitization.
"""

import logging
import re
from collections.abc import Mapping, MutableMapping
from typing import Any

import structlog

_SENSITIVE_KEY_SUBSTRINGS = ("password", "token", "secret", "authorization", "api_key", "cookie")
_NEWLINE_RE = re.compile(r"[\r\n\t]")
_REDACTED = "[REDACTED]"
# Credential shapes that show up inside free text such as error=str(exc): OpenAI/Anthropic-style
# "sk-" keys, Google API keys and bearer tokens.
_CREDENTIAL_RE = re.compile(
    r"\bsk-[A-Za-z0-9_-]{16,}"
    r"|\bAIza[0-9A-Za-z_-]{30,}"
    r"|\bBearer\s+[A-Za-z0-9._~+/=-]{8,}",
    re.IGNORECASE,
)
# Deeper structures are replaced rather than walked, so a cycle or a huge payload cannot stall logging.
_MAX_DEPTH = 8


def _is_sensitive_key(key: Any) -> bool:
    return isinstance(key, str) and any(s in key.lower() for s in _SENSITIVE_KEY_SUBSTRINGS)


def _scrub_text(value: str) -> str:
    return _CREDENTIAL_RE.sub(_REDACTED, _NEWLINE_RE.sub(" ", value))


def _sanitize(value: Any, depth: int) -> Any:
    """Returns a redacted copy of `value`; the caller's objects are never modified."""
    if isinstance(value, str):
        return _scrub_text(value)
    if isinstance(value, BaseException):
        return _scrub_text(str(value))
    if depth >= _MAX_DEPTH:
        return _REDACTED if isinstance(value, (Mapping, list, tuple, set, frozenset)) else value
    if isinstance(value, Mapping):
        return {k: (_REDACTED if _is_sensitive_key(k) else _sanitize(v, depth + 1)) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        items = [_sanitize(v, depth + 1) for v in value]
        return items if isinstance(value, list) else tuple(items)
    return value


def redact_sensitive_processor(
    logger: Any,
    method_name: str,
    event_dict: MutableMapping[str, Any],
) -> MutableMapping[str, Any]:
    """Redacts sensitive keys at any depth and credential patterns in every string value."""
    for key, value in list(event_dict.items()):
        if _is_sensitive_key(key):
            event_dict[key] = _REDACTED
        else:
            event_dict[key] = _sanitize(value, 1)
    return event_dict


def configure_logging() -> None:
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            redact_sensitive_processor,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        cache_logger_on_first_use=True,
    )

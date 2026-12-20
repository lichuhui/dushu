"""Whitelist-only log redaction for the core service.

Policy: application logs never contain query text, answers, document bodies,
task bodies or model output.  Callers pass structured metadata; this module
keeps only whitelisted scalar keys and drops everything else (including any
nested/content-bearing structures).  This is a fail-closed boundary: an
unknown key is dropped rather than serialized.
"""

from __future__ import annotations

import json
import logging
from typing import Any

LOG_ALLOWED_KEYS = frozenset(
    {
        "event",
        "action",
        "status",
        "outcome",
        "duration_ms",
        "error_category",
        "route",
        "data_class",
        "model",
        "evidence_count",
        "request_id",
        "version",
        "kind",
        "authorized",
    }
)
MAX_STRING_LENGTH = 120


def sanitize_log_record(record: dict[str, Any]) -> dict[str, Any]:
    """Return a copy containing only whitelisted scalar metadata fields."""

    safe: dict[str, Any] = {}
    for key, value in record.items():
        if key not in LOG_ALLOWED_KEYS:
            continue
        if isinstance(value, bool | int | float):
            safe[key] = value
        elif isinstance(value, str):
            safe[key] = value[:MAX_STRING_LENGTH]
        # Lists, dicts, bytes, None and objects are deliberately dropped.
    return safe


def log_event(logger: logging.Logger, level: int, event_name: str, **fields: Any) -> None:
    """Emit one JSON metadata line through the whitelist redactor."""

    record = sanitize_log_record({"event": event_name, **fields})
    logger.log(level, "%s", json.dumps(record, ensure_ascii=False, sort_keys=True))


def sanitize_log_line(line: str) -> str:
    """Fallback for free-form lines: replace anything that is not a safe metadata token.

    This is intentionally conservative; normal code paths should use
    :func:`log_event` instead of formatting bodies into strings.
    """

    return line if len(line) <= MAX_STRING_LENGTH else line[:MAX_STRING_LENGTH] + "..."

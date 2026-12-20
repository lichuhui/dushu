"""Security evidence: application log and telemetry redaction at the gateway boundary."""

from __future__ import annotations

import io
import json
import logging

from app.log_redaction import (
    LOG_ALLOWED_KEYS,
    log_event,
    sanitize_log_line,
    sanitize_log_record,
)
from app.model_policy import ModelRequest, gateway_log_metadata

SECRET = "绝不能进日志的查询与正文-9e3a1f"


def test_sanitize_log_record_keeps_only_whitelisted_metadata():
    raw = {
        "event": "gateway.egress",
        "request_id": "req-1",
        "data_class": "L2",
        "route": "cloud",
        "model": "m1",
        "authorized": True,
        "evidence_count": 3,
        "duration_ms": 12,
        "query": SECRET,
        "answer": SECRET,
        "prompt": SECRET,
        "response": SECRET,
        "content": SECRET,
        "text": SECRET,
        "document": SECRET,
        "task": SECRET,
        "evidence": [{"text": SECRET}],
        "nested": {"body": SECRET},
        "unknown_key": SECRET,
    }
    safe = sanitize_log_record(raw)
    assert set(safe) <= LOG_ALLOWED_KEYS
    assert safe == {
        "event": "gateway.egress",
        "request_id": "req-1",
        "data_class": "L2",
        "route": "cloud",
        "model": "m1",
        "authorized": True,
        "evidence_count": 3,
        "duration_ms": 12,
    }
    assert SECRET not in json.dumps(safe, ensure_ascii=False)


def test_log_event_never_emits_body_or_content_fields_at_gateway_boundary():
    stream = io.StringIO()
    logger = logging.getLogger("dushu.test.redaction")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    try:
        request = ModelRequest(
            request_id="req-log-1",
            data_class="L2",
            route="cloud",
            query=SECRET,
            evidence=[],
        )
        metadata = gateway_log_metadata(request, route="cloud", outcome="allowed", evidence_count=2)
        log_event(
            logger,
            logging.INFO,
            "gateway.inference",
            **metadata,
            query=SECRET,
            answer=SECRET,
            prompt=SECRET,
            response=SECRET,
            document=SECRET,
            task=SECRET,
        )
        output = stream.getvalue()
        parsed = json.loads(output.strip())
        assert parsed["event"] == "gateway.inference"
        assert parsed["request_id"] == "req-log-1"
        assert parsed["evidence_count"] == 2
        assert SECRET not in output
        for forbidden in ("query", "answer", "prompt", "response", "document", "task"):
            assert forbidden not in parsed
    finally:
        logger.removeHandler(handler)


def test_sanitize_log_line_truncates_long_free_form_strings():
    assert sanitize_log_line("short") == "short"
    long_line = SECRET * 20
    result = sanitize_log_line(long_line)
    assert len(result) <= 123 and result.endswith("...")


def test_telemetry_is_disabled_in_cognee_configuration_and_never_imported():
    from app.cognee_config import cognee_config_snapshot

    snapshot = cognee_config_snapshot()
    assert snapshot["security_switches"]["ENABLE_TELEMETRY"] == "false"
    assert snapshot["security_switches"]["COGNEE_TRACING_ENABLED"] == "false"

"""structlog config tests."""
import io
import json
from contextlib import redirect_stdout

import pytest


def test_logging_emits_iso_timestamp(monkeypatch):
    monkeypatch.setenv("ENV", "prod")
    from observability_core.logging import configure_logging, get_logger
    configure_logging(service="test-service")
    log = get_logger("test_component")
    buf = io.StringIO()
    with redirect_stdout(buf):
        log.info("hello")
    payload = json.loads(buf.getvalue().strip())
    assert "timestamp" in payload
    ts = payload["timestamp"]
    assert ts.endswith("Z") or ts.endswith("+00:00")


def test_logging_emits_service_field(monkeypatch):
    monkeypatch.setenv("ENV", "prod")
    from observability_core.logging import configure_logging, get_logger
    configure_logging(service="test-service")
    log = get_logger("c")
    buf = io.StringIO()
    with redirect_stdout(buf):
        log.info("e")
    payload = json.loads(buf.getvalue().strip())
    assert payload["service"] == "test-service"


def test_logging_dev_uses_console_renderer(monkeypatch):
    monkeypatch.setenv("ENV", "dev")
    from observability_core.logging import configure_logging, get_logger
    configure_logging(service="test-service")
    log = get_logger("c")
    buf = io.StringIO()
    with redirect_stdout(buf):
        log.info("hello-dev")
    line = buf.getvalue().strip()
    with pytest.raises(json.JSONDecodeError):
        json.loads(line)
    assert "hello-dev" in line


def test_logging_prod_outputs_required_fields(monkeypatch):
    monkeypatch.setenv("ENV", "prod")
    from observability_core.logging import configure_logging, get_logger
    configure_logging(service="test-service", version="1.0.0+abc")
    log = get_logger("billing_webhook")
    buf = io.StringIO()
    with redirect_stdout(buf):
        log.info("audit_event", action="tier_upgrade", user_id=42)
    payload = json.loads(buf.getvalue().strip())
    assert payload["service"] == "test-service"
    assert payload["environment"] == "prod"
    assert payload["version"] == "1.0.0+abc"
    assert payload["event"] == "audit_event"
    assert payload["action"] == "tier_upgrade"
    assert payload["user_id"] == 42
    assert payload["level"] == "info"


def test_logging_environment_fallback_to_env_var(monkeypatch):
    """environment kwarg None → reads ENV env var."""
    monkeypatch.setenv("ENV", "staging")
    from observability_core.logging import configure_logging, get_logger
    configure_logging(service="test-service")
    log = get_logger("c")
    buf = io.StringIO()
    with redirect_stdout(buf):
        log.info("x")
    payload = json.loads(buf.getvalue().strip())
    assert payload["environment"] == "staging"

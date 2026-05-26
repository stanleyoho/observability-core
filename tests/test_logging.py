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


def test_get_logger_binds_library_tag(monkeypatch):
    """v0.2.0 — library kwarg binds 'library' key on every log line (library-side use)."""
    monkeypatch.setenv("ENV", "prod")
    from observability_core.logging import configure_logging, get_logger

    configure_logging(service="consumer-service")
    log = get_logger("prediction_engine.feedback_loop", library="aae")
    buf = io.StringIO()
    with redirect_stdout(buf):
        log.info("loop_iteration", iter=3)
    payload = json.loads(buf.getvalue().strip())
    assert payload["library"] == "aae"
    assert payload["component"] == "prediction_engine.feedback_loop"
    assert payload["iter"] == 3


def test_get_logger_without_library_kwarg_unchanged(monkeypatch):
    """v0.2.0 — service-side use (no library kwarg) must not gain a 'library' key."""
    monkeypatch.setenv("ENV", "prod")
    from observability_core.logging import configure_logging, get_logger

    configure_logging(service="test-service")
    log = get_logger("billing")
    buf = io.StringIO()
    with redirect_stdout(buf):
        log.info("paid")
    payload = json.loads(buf.getvalue().strip())
    assert "library" not in payload
    assert payload["component"] == "billing"


def test_get_logger_stdlib_fallback_when_structlog_missing(monkeypatch):
    """v0.2.0 — when structlog is unavailable, get_logger returns _StdlibBoundLogger adapter.

    Covers library-side import-safety: AAE / other libraries that ship
    observability-core as a dep must not break consumers who haven't
    installed structlog.
    """
    import observability_core.logging as ocl

    monkeypatch.setattr(ocl, "_HAS_STRUCTLOG", False)
    monkeypatch.setattr(ocl, "_structlog", None)

    log = ocl.get_logger("test.component", library="aae")
    assert isinstance(log, ocl._StdlibBoundLogger)
    # BoundLogger API surface present
    for method in ("info", "warning", "error", "debug", "exception", "bind"):
        assert callable(getattr(log, method))
    # bind() returns same adapter type with merged context
    bound = log.bind(user_id=42)
    assert isinstance(bound, ocl._StdlibBoundLogger)
    assert bound._context == {"component": "test.component", "library": "aae", "user_id": 42}
    # Logger name uses library.component dotted prefix
    assert log._logger.name == "aae.test.component"


def test_configure_logging_raises_without_structlog(monkeypatch):
    """v0.2.0 — configure_logging() is service-only and requires structlog explicitly."""
    import observability_core.logging as ocl

    monkeypatch.setattr(ocl, "_HAS_STRUCTLOG", False)
    monkeypatch.setattr(ocl, "_structlog", None)

    with pytest.raises(ImportError, match="requires structlog"):
        ocl.configure_logging(service="x")

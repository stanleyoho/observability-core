"""metrics_helpers tests."""


def test_common_label_names_canonical():
    from observability_core.metrics_helpers import COMMON_LABEL_NAMES

    assert COMMON_LABEL_NAMES == ("service", "environment", "version")


def test_common_label_values_with_explicit(monkeypatch):
    monkeypatch.delenv("ENV", raising=False)
    monkeypatch.delenv("OBS_VERSION", raising=False)
    from observability_core.metrics_helpers import common_label_values

    out = common_label_values(service="svc", environment="prod", version="1.0")
    assert out == {"service": "svc", "environment": "prod", "version": "1.0"}


def test_common_label_values_falls_back_to_env(monkeypatch):
    monkeypatch.setenv("ENV", "staging")
    monkeypatch.setenv("OBS_VERSION", "9.9.9")
    from observability_core.metrics_helpers import common_label_values

    out = common_label_values(service="svc")
    assert out == {"service": "svc", "environment": "staging", "version": "9.9.9"}


def test_common_label_values_final_default_when_env_missing(monkeypatch):
    monkeypatch.delenv("ENV", raising=False)
    monkeypatch.delenv("OBS_VERSION", raising=False)
    from observability_core.metrics_helpers import common_label_values

    out = common_label_values(service="svc")
    assert out == {"service": "svc", "environment": "dev", "version": "unknown"}

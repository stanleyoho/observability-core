"""Sentry SDK init + filter tests."""

from unittest.mock import patch


def test_init_sentry_returns_false_when_dsn_missing(monkeypatch):
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    monkeypatch.setenv("ENV", "prod")
    from observability_core.sentry import init_sentry

    ok = init_sentry(service="test-service")
    assert ok is False


def test_init_sentry_returns_true_when_dsn_set(monkeypatch):
    monkeypatch.setenv("SENTRY_DSN", "https://fakekey@sentry.io/123")
    monkeypatch.setenv("ENV", "prod")
    with (
        patch("observability_core.sentry.sentry_sdk.init") as mock_init,
        patch("observability_core.sentry.sentry_sdk.set_tag"),
    ):
        from observability_core.sentry import init_sentry

        ok = init_sentry(service="test-service")
    assert ok is True
    mock_init.assert_called_once()


def test_init_sentry_passes_environment_release_sampler(monkeypatch):
    monkeypatch.setenv("SENTRY_DSN", "https://fakekey@sentry.io/123")
    monkeypatch.setenv("ENV", "staging")
    monkeypatch.setenv("OBS_VERSION", "1.2.3+abc")
    with (
        patch("observability_core.sentry.sentry_sdk.init") as mock_init,
        patch("observability_core.sentry.sentry_sdk.set_tag"),
    ):
        from observability_core.sentry import init_sentry

        init_sentry(service="test-service", traces_sample_rate=0.25)
    kwargs = mock_init.call_args.kwargs
    assert kwargs["environment"] == "staging"
    assert kwargs["release"] == "1.2.3+abc"
    assert "traces_sample_rate" not in kwargs
    assert callable(kwargs["traces_sampler"])
    assert callable(kwargs["before_send"])
    assert kwargs["traces_sampler"]({"transaction_context": {"name": "/x"}}) == 0.25
    assert kwargs["send_default_pii"] is False


def test_init_sentry_skipped_in_test_env(monkeypatch):
    monkeypatch.setenv("ENV", "test")
    monkeypatch.setenv("SENTRY_DSN", "https://fakekey@sentry.io/123")
    with patch("observability_core.sentry.sentry_sdk.init") as mock_init:
        from observability_core.sentry import init_sentry

        ok = init_sentry(service="test-service")
    assert ok is False
    mock_init.assert_not_called()


# ── before_send filter (default + override) ─────────────────────────────────


def test_before_send_drops_default_stripe_4xx():
    from observability_core._sentry_filters import build_before_send

    bs = build_before_send()

    class FakeStripeError(Exception):
        http_status = 400

    err = FakeStripeError("invalid card")
    err.__class__.__name__ = "InvalidRequestError"
    event = {"exception": {"values": [{"type": "InvalidRequestError"}]}}
    hint = {"exc_info": (type(err), err, None)}
    assert bs(event, hint) is None


def test_before_send_drops_4xx_by_http_status_regardless_of_class():
    from observability_core._sentry_filters import build_before_send

    bs = build_before_send()

    class UnknownClient4xx(Exception):  # noqa: N818 — HTTP-status fake, not a real error class
        http_status = 404

    err = UnknownClient4xx("not found")
    event = {"exception": {"values": [{"type": "UnknownClient4xx"}]}}
    hint = {"exc_info": (type(err), err, None)}
    assert bs(event, hint) is None


def test_before_send_keeps_5xx():
    from observability_core._sentry_filters import build_before_send

    bs = build_before_send()

    class FakeAPIError(Exception):
        http_status = 502

    err = FakeAPIError("upstream gone")
    event = {"exception": {"values": [{"type": "APIConnectionError"}]}}
    hint = {"exc_info": (type(err), err, None)}
    assert bs(event, hint) is event


def test_before_send_keeps_unhandled_runtime_error():
    from observability_core._sentry_filters import build_before_send

    bs = build_before_send()
    err = RuntimeError("oops")
    event = {"exception": {"values": [{"type": "RuntimeError"}]}}
    hint = {"exc_info": (type(err), err, None)}
    assert bs(event, hint) is event


def test_before_send_drop_exception_classes_works():
    """Service-specific notification-channel exception → dropped via override."""

    class ExpectedDriftAlert(Exception):  # noqa: N818 — semantic "alert" sentinel, not an error
        pass

    from observability_core._sentry_filters import build_before_send

    bs = build_before_send(drop_exception_classes=(ExpectedDriftAlert,))
    err = ExpectedDriftAlert("orange drift on nba")
    event = {"exception": {"values": [{"type": "ExpectedDriftAlert"}]}}
    hint = {"exc_info": (type(err), err, None)}
    assert bs(event, hint) is None


def test_before_send_override_drop_4xx_classes_to_empty():
    """Passing frozenset() disables Stripe defaults so InvalidRequestError raises."""
    from observability_core._sentry_filters import build_before_send

    bs = build_before_send(drop_4xx_classes=frozenset())

    class FakeStripeError(Exception):
        pass  # no http_status -> won't be filtered by status either

    err = FakeStripeError("invalid")
    event = {"exception": {"values": [{"type": "InvalidRequestError"}]}}
    hint = {"exc_info": (type(err), err, None)}
    assert bs(event, hint) is event


# ── traces_sampler ──────────────────────────────────────────────────────────


def test_traces_sampler_defaults():
    from observability_core._sentry_filters import build_traces_sampler

    sampler = build_traces_sampler(baseline=0.1)
    assert sampler({"transaction_context": {"name": "/health"}}) == 0.0
    assert sampler({"transaction_context": {"name": "/metrics"}}) == 0.0
    assert sampler({"transaction_context": {"name": "/ready"}}) == 0.0
    assert sampler({"transaction_context": {"name": "/api/v1/x"}}) == 0.1
    assert sampler({}) == 0.1


def test_traces_sampler_with_full_sample_paths():
    """Service can pin specific paths to 100%."""
    from observability_core._sentry_filters import build_traces_sampler

    sampler = build_traces_sampler(
        baseline=0.1,
        full_sample_paths={"/api/v1/billing/webhook"},
    )
    assert sampler({"transaction_context": {"name": "/api/v1/billing/webhook"}}) == 1.0
    assert sampler({"transaction_context": {"name": "/api/v1/stocks"}}) == 0.1


def test_traces_sampler_with_zero_sample_paths_override():
    """Service can replace the default zero-sample set."""
    from observability_core._sentry_filters import build_traces_sampler

    sampler = build_traces_sampler(
        baseline=0.5,
        zero_sample_paths={"/internal/probe"},
    )
    assert sampler({"transaction_context": {"name": "/internal/probe"}}) == 0.0
    # /health is no longer in the zero set after override
    assert sampler({"transaction_context": {"name": "/health"}}) == 0.5

"""Sentry SDK init helper.

DSN-driven init:
- ``SENTRY_DSN`` env empty → no-op (warning log), returns False
- ``ENV=test`` → no-op (avoid noise during pytest)
- Otherwise initializes sentry_sdk with ``before_send`` filtering and
  ``traces_sampler`` per-path sampling.

Service-specific extension points exposed as kwargs (so 4 repos can
ship their own Stripe class list, webhook paths, notification-channel
exceptions to drop, etc.) without copy-paste-drifting the filter logic.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any, cast

import sentry_sdk
import structlog

from observability_core._sentry_filters import (
    build_before_send,
    build_traces_sampler,
)

if TYPE_CHECKING:
    from sentry_sdk.integrations import Integration

log = structlog.get_logger().bind(component="observability_core.sentry")


def init_sentry(
    *,
    service: str,
    environment: str | None = None,
    release: str | None = None,
    traces_sample_rate: float = 0.1,
    profiles_sample_rate: float = 0.0,
    extra_integrations: list[Integration] | None = None,
    # Filter extension points (service-specific overrides):
    drop_4xx_classes: frozenset[str] | set[str] | None = None,
    drop_exception_classes: tuple[type[BaseException], ...] = (),
    zero_sample_paths: frozenset[str] | set[str] | None = None,
    full_sample_paths: frozenset[str] | set[str] | None = None,
) -> bool:
    """Initialise Sentry SDK; fail-soft when DSN is missing.

    ``traces_sample_rate`` feeds :func:`build_traces_sampler` as the
    baseline; per-path overrides come from ``zero_sample_paths`` /
    ``full_sample_paths``.

    Returns True if init succeeded, False if skipped (no DSN, or ENV=test).
    """
    env = environment or os.getenv("ENV", "dev")
    if env == "test":
        return False

    dsn = os.getenv("SENTRY_DSN", "").strip()
    if not dsn:
        log.warning("sentry_dsn_missing", service=service, environment=env)
        return False

    _before_send = build_before_send(
        drop_4xx_classes=drop_4xx_classes,
        drop_exception_classes=drop_exception_classes,
    )
    _traces_sampler = build_traces_sampler(
        baseline=traces_sample_rate,
        zero_sample_paths=zero_sample_paths,
        full_sample_paths=full_sample_paths,
    )

    # sentry_sdk types `before_send` against its internal `Event` TypedDict;
    # our filter returns the same shape under a more permissive `dict[str, Any]`
    # signature. Cast across the boundary — runtime behaviour is identical.
    sentry_sdk.init(
        dsn=dsn,
        environment=env,
        release=release or os.getenv("OBS_VERSION", "unknown"),
        traces_sampler=_traces_sampler,
        before_send=cast("Any", _before_send),
        profiles_sample_rate=profiles_sample_rate,
        send_default_pii=False,
        integrations=extra_integrations or [],
    )
    sentry_sdk.set_tag("service", service)
    log.info(
        "sentry_initialized",
        service=service,
        environment=env,
        traces_sample_rate=traces_sample_rate,
    )
    return True

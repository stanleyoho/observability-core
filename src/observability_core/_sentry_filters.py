"""Sentry event filter primitives (pure functions).

Decoupled from :mod:`observability_core.sentry` so the filter logic is
unit-testable without spinning up the real ``sentry_sdk`` client.
:func:`observability_core.sentry.init_sentry` builds and passes these into
``sentry_sdk.init()``.

Defaults match the "drop Stripe 4xx + standard health/metrics noise"
policy from Plan 8 T4; per-service overrides go in as init kwargs.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

# Default 4xx exception class names to drop (Stripe SDK errors that are
# user-config issues, not server bugs). Services without Stripe can pass
# an empty set or replace it.
DEFAULT_DROP_4XX_CLASSES: frozenset[str] = frozenset(
    {
        "InvalidRequestError",
        "CardError",
        "AuthenticationError",
        "PermissionError",
        "IdempotencyError",
    }
)

# Default paths sampled at 0% (health / metrics / readiness probes).
DEFAULT_ZERO_SAMPLE_PATHS: frozenset[str] = frozenset(
    {
        "/health",
        "/metrics",
        "/ready",
    }
)


def _exception_class_name(hint: dict[str, Any]) -> str | None:
    info = hint.get("exc_info")
    if not info:
        return None
    exc_type = info[0]
    name: str | None = getattr(exc_type, "__name__", None)
    return name


def _exception_status_code(hint: dict[str, Any]) -> int | None:
    info = hint.get("exc_info")
    if not info:
        return None
    exc = info[1]
    # stripe SDK exposes http_status; httpx puts it on .response.status_code
    if hasattr(exc, "http_status"):
        status: int | None = exc.http_status
        return status
    response = getattr(exc, "response", None)
    if response is not None and hasattr(response, "status_code"):
        rstatus: int | None = response.status_code
        return rstatus
    return None


def build_before_send(
    *,
    drop_4xx_classes: frozenset[str] | set[str] | None = None,
    drop_exception_classes: tuple[type[BaseException], ...] = (),
) -> Callable[[dict[str, Any], dict[str, Any]], dict[str, Any] | None]:
    """Construct the Sentry ``before_send`` callback.

    Args:
        drop_4xx_classes: Exception class names whose 4xx variants should
            never reach Sentry. Defaults to :data:`DEFAULT_DROP_4XX_CLASSES`
            (Stripe SDK errors). Pass ``frozenset()`` to disable.
        drop_exception_classes: Exception classes that should be dropped
            unconditionally (e.g. service-specific notification-channel
            exceptions that masquerade as raises). Subclass relationships
            are honoured via ``isinstance`` check.

    Returns:
        Callable returning the event unchanged when not filtered, or ``None``
        to drop.
    """
    drop_names = (
        frozenset(drop_4xx_classes) if drop_4xx_classes is not None else DEFAULT_DROP_4XX_CLASSES
    )

    def _before_send(event: dict[str, Any], hint: dict[str, Any]) -> dict[str, Any] | None:
        info = hint.get("exc_info")
        if info and drop_exception_classes:
            exc = info[1]
            if isinstance(exc, drop_exception_classes):
                return None

        cls = _exception_class_name(hint)
        if cls in drop_names:
            return None
        status = _exception_status_code(hint)
        if status is not None and 400 <= status < 500:
            return None
        return event

    return _before_send


def build_traces_sampler(
    *,
    baseline: float = 0.1,
    zero_sample_paths: frozenset[str] | set[str] | None = None,
    full_sample_paths: frozenset[str] | set[str] | None = None,
) -> Callable[[dict[str, Any]], float]:
    """Construct the Sentry ``traces_sampler`` callback.

    Args:
        baseline: Default sample rate for transactions without a path-based
            override.
        zero_sample_paths: Paths sampled at 0% (health / metrics / readiness).
            Defaults to :data:`DEFAULT_ZERO_SAMPLE_PATHS`. Pass
            ``frozenset()`` to disable.
        full_sample_paths: Paths sampled at 100% (sensitive endpoints
            you want fully traced — e.g. webhook handlers). Service-specific;
            no default.

    Returns:
        Callable returning a float sample rate per transaction.
    """
    zero = (
        frozenset(zero_sample_paths) if zero_sample_paths is not None else DEFAULT_ZERO_SAMPLE_PATHS
    )
    full = frozenset(full_sample_paths or ())

    def _sampler(ctx: dict[str, Any]) -> float:
        tx = ctx.get("transaction_context") or {}
        name = tx.get("name", "")
        if name in zero:
            return 0.0
        if name in full:
            return 1.0
        return baseline

    return _sampler

"""structlog config — generic across services and libraries.

Two callsite styles:

Service-side (call ``configure_logging()`` once at startup, then
``get_logger("module.name")`` everywhere):
    Two output modes:
    - ``ENV in {dev, test}`` → ``structlog.dev.ConsoleRenderer(colors=True)``
    - otherwise → ``structlog.processors.JSONRenderer()`` (production)
    Common fields injected into every log line: timestamp / level / event /
    service / environment / version. ``trace_id`` is merged from
    ContextVar by :mod:`observability_core.trace`.

Library-side (libraries that ship to multiple consumers must NOT call
``structlog.configure()`` — that is the consumer service's job). Pass
``library="<libname>"`` to ``get_logger()`` so every emitted log line is
attributable in the consumer's log aggregator. When structlog is not
installed in the consumer environment, ``get_logger()`` returns a thin
stdlib adapter exposing the BoundLogger API surface (info / warning /
error / debug / exception / bind) — keeps the library import-safe in
dependency-light environments.
"""
from __future__ import annotations

import logging as _stdlib_logging
import os
import sys
from typing import Any

try:
    import structlog as _structlog
    _HAS_STRUCTLOG = True
except ImportError:  # pragma: no cover - exercised only without structlog
    _structlog = None  # type: ignore[assignment]
    _HAS_STRUCTLOG = False

_CONFIGURED = False


class _StdlibBoundLogger:
    """Minimal BoundLogger-shaped adapter over stdlib ``logging.Logger``.

    Used only when ``structlog`` is unavailable in a library-side caller's
    environment. Implements the slice of the structlog ``BoundLogger``
    surface that library code typically touches (info / warning / error /
    debug / exception / bind). Bound context renders as ``key=value``
    pairs appended to the log message — good enough for engineers reading
    stderr in dev environments that lack structlog.
    """

    def __init__(
        self,
        logger: _stdlib_logging.Logger,
        context: dict[str, Any] | None = None,
    ) -> None:
        self._logger = logger
        self._context = dict(context or {})

    def bind(self, **new_context: Any) -> "_StdlibBoundLogger":
        merged = {**self._context, **new_context}
        return _StdlibBoundLogger(self._logger, merged)

    def _format(self, event: str, **kwargs: Any) -> str:
        merged = {**self._context, **kwargs}
        if not merged:
            return event
        kv = " ".join(f"{k}={v!r}" for k, v in merged.items())
        return f"{event} {kv}"

    def debug(self, event: str, **kwargs: Any) -> None:
        self._logger.debug(self._format(event, **kwargs))

    def info(self, event: str, **kwargs: Any) -> None:
        self._logger.info(self._format(event, **kwargs))

    def warning(self, event: str, **kwargs: Any) -> None:
        self._logger.warning(self._format(event, **kwargs))

    def error(self, event: str, **kwargs: Any) -> None:
        self._logger.error(self._format(event, **kwargs))

    def exception(self, event: str, **kwargs: Any) -> None:
        self._logger.exception(self._format(event, **kwargs))


def configure_logging(
    *,
    service: str,
    environment: str | None = None,
    version: str | None = None,
    log_level: str = "INFO",
) -> None:
    """Configure structlog globally for this process.

    Service-side initialiser. Safe to call multiple times (idempotent
    re-configure); designed to be invoked exactly once at application
    startup. Requires structlog — raises :class:`ImportError` if absent.

    Args:
        service: Service identifier (e.g. "uni-seeker-backend").
        environment: dev / test / staging / prod. Falls back to ``ENV`` env
            var then "dev".
        version: Release / build version. Falls back to ``OBS_VERSION`` env
            var then "unknown".
        log_level: stdlib log level name. Lines below this level are dropped.

    Raises:
        ImportError: structlog is not installed in the current environment.
    """
    if not _HAS_STRUCTLOG:
        raise ImportError(
            "configure_logging() requires structlog. Install structlog or "
            "use get_logger(component, library=...) for library-side logging."
        )
    global _CONFIGURED
    env = environment or os.getenv("ENV", "dev")
    ver = version or os.getenv("OBS_VERSION", "unknown")

    _structlog.contextvars.clear_contextvars()
    _structlog.contextvars.bind_contextvars(
        service=service,
        environment=env,
        version=ver,
    )

    shared_processors: list[Any] = [
        _structlog.contextvars.merge_contextvars,
        _structlog.processors.add_log_level,
        _structlog.processors.TimeStamper(fmt="iso", utc=True),
        _structlog.processors.StackInfoRenderer(),
        _structlog.processors.format_exc_info,
    ]

    if env in {"dev", "test"}:
        renderer: Any = _structlog.dev.ConsoleRenderer(colors=True)
    else:
        renderer = _structlog.processors.JSONRenderer()

    _structlog.configure(
        processors=[*shared_processors, renderer],
        wrapper_class=_structlog.make_filtering_bound_logger(
            _stdlib_logging.getLevelName(log_level)
        ),
        context_class=dict,
        logger_factory=_structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=False,
    )
    _CONFIGURED = True


def get_logger(component: str, *, library: str | None = None) -> Any:
    """Return a logger pre-bound with the caller's component name.

    Service-side usage (after :func:`configure_logging`): returns a
    ``structlog.BoundLogger`` participating in the service's processor
    pipeline.

    Library-side usage (libraries that must NOT call
    ``structlog.configure()``): pass ``library="<libname>"`` to tag every
    log line emitted from the library so consumer log aggregators can
    slice by library. When structlog is not installed in the consumer
    environment, falls back to a stdlib-backed adapter exposing the same
    BoundLogger surface (info / warning / error / debug / exception /
    bind) — keeps the library import-safe in dependency-light
    environments.

    Args:
        component: dotted module-style identifier of the call site,
            e.g. ``"prediction_engine.feedback_loop"``. Bound under the
            ``component`` key.
        library: optional library identifier, e.g. ``"aae"``. When
            provided, bound under the ``library`` key on every log line.

    Returns:
        A ``structlog.BoundLogger`` (structlog available) or
        :class:`_StdlibBoundLogger` adapter (structlog missing). Both
        expose ``info / warning / error / debug / exception / bind``.
    """
    context: dict[str, Any] = {"component": component}
    if library is not None:
        context["library"] = library

    if _HAS_STRUCTLOG:
        return _structlog.get_logger().bind(**context)
    return _StdlibBoundLogger(
        _stdlib_logging.getLogger(
            f"{library}.{component}" if library else component
        ),
        context=context,
    )

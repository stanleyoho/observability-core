"""trace_id ContextVar + helpers + optional FastAPI middleware.

Module-level ``TRACE_ID`` ContextVar carries the current request / job
trace identifier. Helpers bind it both to the ContextVar and to
``structlog.contextvars`` so any subsequent log line picks it up via the
``merge_contextvars`` processor wired in :mod:`observability_core.logging`.

The FastAPI middleware (:class:`TraceIdMiddleware`) is imported lazily — only
services that actually use FastAPI need to import it, and the package's
``fastapi`` optional dep is only required at that import site.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any

import structlog

if TYPE_CHECKING:
    from starlette.requests import Request
    from starlette.responses import Response

TRACE_ID: ContextVar[str | None] = ContextVar("trace_id", default=None)

_HEADER = "x-request-id"


def new_trace_id() -> str:
    """Return a fresh trace identifier. Currently UUIDv4 hex with dashes."""
    return str(uuid.uuid4())


@contextmanager
def trace_context(trace_id: str | None = None) -> Iterator[str]:
    """Bind a trace_id for the duration of the context block.

    Args:
        trace_id: Identifier to bind. ``None`` → ``new_trace_id()``.
    """
    tid = trace_id or new_trace_id()
    token = TRACE_ID.set(tid)
    structlog.contextvars.bind_contextvars(trace_id=tid)
    try:
        yield tid
    finally:
        structlog.contextvars.unbind_contextvars("trace_id")
        TRACE_ID.reset(token)


# ── FastAPI / Starlette middleware ──────────────────────────────────────────


def build_trace_id_middleware() -> Any:
    """Return a Starlette ``BaseHTTPMiddleware`` subclass binding trace_id.

    Lazy import so consumers without FastAPI installed can still use
    ``trace_context`` / ``new_trace_id`` from this module.

    Usage::

        from observability_core.trace import build_trace_id_middleware
        app.add_middleware(build_trace_id_middleware())
    """
    from starlette.middleware.base import BaseHTTPMiddleware

    class TraceIdMiddleware(BaseHTTPMiddleware):
        async def dispatch(
            self,
            request: Request,
            call_next: Callable[[Request], Awaitable[Response]],
        ) -> Response:
            trace_id = request.headers.get(_HEADER) or new_trace_id()
            with trace_context(trace_id):
                response: Response = await call_next(request)
            response.headers["X-Request-Id"] = trace_id
            return response

    return TraceIdMiddleware

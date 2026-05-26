"""observability-core — shared observability primitives.

Exports the stable public API used by 4 service repos. Internal modules
(``_sentry_filters``) are prefixed with underscore.
"""

from __future__ import annotations

from observability_core.logging import configure_logging, get_logger
from observability_core.sentry import init_sentry
from observability_core.trace import (
    TRACE_ID,
    new_trace_id,
    trace_context,
)

__all__ = [
    "TRACE_ID",
    "configure_logging",
    "get_logger",
    "init_sentry",
    "new_trace_id",
    "trace_context",
]

__version__ = "0.1.0"

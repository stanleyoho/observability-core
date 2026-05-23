"""Prometheus label helpers — shared across services.

The 4 service repos all want service / environment / version on every
metric. This module owns:

- :data:`COMMON_LABEL_NAMES` — the canonical label tuple to declare on
  Counter / Histogram / Gauge.
- :func:`common_label_values` — read environment + version from env vars
  (or accept overrides) and pair them with the caller's service identifier.

This intentionally does **not** define any metrics. Each service ships
its own ``metrics.py`` with KPI-specific Counter / Histogram definitions,
imports these helpers, and threads them through ``labels(**...)`` calls
so labels stay normalised.
"""
from __future__ import annotations

import os

COMMON_LABEL_NAMES: tuple[str, ...] = ("service", "environment", "version")


def common_label_values(
    *,
    service: str,
    environment: str | None = None,
    version: str | None = None,
) -> dict[str, str]:
    """Return the standard label dict for a metric ``.labels(**...)`` call.

    Mirrors the contextvar binding done in
    :func:`observability_core.logging.configure_logging` so log lines and
    metrics carry the same identifiers.

    Args:
        service: Service identifier.
        environment: Falls back to ``ENV`` env var then "dev".
        version: Falls back to ``OBS_VERSION`` env var then "unknown".

    Returns:
        Dict with keys ``service``, ``environment``, ``version`` — pass via
        ``my_counter.labels(**common_label_values(service=...))``.
    """
    return {
        "service": service,
        "environment": environment or os.getenv("ENV", "dev"),
        "version": version or os.getenv("OBS_VERSION", "unknown"),
    }

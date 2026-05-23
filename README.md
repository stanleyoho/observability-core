# observability-core

Shared observability primitives for Stanley's service ecosystem (Uni-Seeker, sports-prophet, smart_money, adaptive-alpha-engine).

Originated as Plan 8 Open Q5 "抽 package 時機" — 4 repos copy-pasted the same `obs/` boilerplate and started drifting within 6 days. This package centralises the drift-prone pieces so they evolve in one place.

## What's in / what's out

**In** (drift-prone, fully generic):
- `configure_logging` / `get_logger` — structlog config (dev console / prod JSON, `merge_contextvars`, ISO UTC timestamps).
- `trace_context` / `new_trace_id` / `TRACE_ID` ContextVar — request / job trace_id propagation.
- `build_trace_id_middleware()` — optional FastAPI middleware (lazy-imports Starlette so non-FastAPI services don't need it).
- `init_sentry` — DSN-driven init with `before_send` + `traces_sampler`; **service-specific drops / sample paths exposed as kwargs**.
- `common_label_values` / `COMMON_LABEL_NAMES` — Prometheus label normalisation (service / environment / version).

**Out** (repo-specific, kept in each service's own `obs/`):
- Metric definitions (Counter / Histogram / Gauge names + KPIs).
- Service-specific exception classes (e.g. `ExpectedDriftAlert` — pass via `drop_exception_classes=(YourExc,)` instead).

## Install

```bash
# from a sibling service repo's pyproject.toml:
[project]
dependencies = [
    "observability-core @ git+ssh://git@github.com/stanleyoho/observability-core.git@v0.1.0",
]

# optional extras:
"observability-core[fastapi] @ ...@v0.1.0"     # adds Starlette for middleware
"observability-core[prometheus] @ ...@v0.1.0"  # adds prometheus-client
```

## Usage

```python
from observability_core import (
    configure_logging,
    get_logger,
    init_sentry,
    trace_context,
)
from observability_core.trace import build_trace_id_middleware
from observability_core.metrics_helpers import (
    COMMON_LABEL_NAMES,
    common_label_values,
)
from prometheus_client import Counter

# 1. logging — once at startup
configure_logging(service="my-service")
log = get_logger("my_component")

# 2. Sentry — once at startup; service-specific filters via kwargs
init_sentry(
    service="my-service",
    full_sample_paths={"/api/v1/billing/webhook"},  # service-specific
    drop_exception_classes=(MyNotificationOnlyException,),  # service-specific
)

# 3. FastAPI middleware
from fastapi import FastAPI
app = FastAPI()
app.add_middleware(build_trace_id_middleware())

# 4. Metric with standard labels
my_counter = Counter(
    "my_thing_total",
    "Things processed",
    labelnames=(*COMMON_LABEL_NAMES, "kind"),
)
my_counter.labels(
    **common_label_values(service="my-service"),
    kind="foo",
).inc()
```

## Dev

```bash
uv venv && source .venv/bin/activate
uv pip install -e ".[dev,fastapi,prometheus]"
pytest
```

## Versioning

SemVer. Breaking changes bump major; new optional params / new modules bump minor; bugfix bumps patch. 4 service repos pin a tag in their `pyproject.toml`.

## License

MIT.

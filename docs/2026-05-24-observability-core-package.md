# Plan: observability-core 抽 package (Plan 8 Open Q5 落地提案)

> 狀態：**待 Stanley 拍板**（本文是規劃，未開始實作）
> 對應 backlog：handoff §5 medium #8 / Plan 8 Open Q5 / Plan 8 Backlog 「抽共用 observability-core package」
> 撰寫日期：2026-05-24

---

## 1. 為什麼現在做

Plan 8（2026-05-18）原本說「4 repos 同步穩定 3 個月後評估抽出」，原因是「subagent 一次改 4 處的痛點 > maintenance 痛點」。今天 2026-05-24，距離 Plan 8 只過了 6 天，但盤點顯示：

- 4 repos 的 `obs/logging.py` / `obs/trace.py` / `obs/sentry.py` 已全部 differ
- diff 不是邏輯歧異，而是 **copy-paste-modify drift**（variable 名、idempotent guard、docstring 詳簡）
- 4 repos 仍在主動開發（今天 Uni-Seeker / sports-prophet / smart_money / adaptive-alpha-engine 都有 push），未來 1-3 月 drift 只會擴大

結論：**3 個月閾值已失去意義** — drift 已發生，等下去只會讓 migration 更貴。建議現在抽。

---

## 2. 現狀盤點

### 4 repos obs/ 結構

| Repo | 路徑 | 檔案 | 備註 |
|---|---|---|---|
| Uni-Seeker | `backend/app/obs/` | logging.py (75) / trace.py / sentry.py / _sentry_filters.py / metrics.py | 最完整（idempotent guard、`_CONFIGURED` flag） |
| smart_money | `obs/` | logging.py (58) / trace.py / sentry.py / _sentry_filters.py / metrics.py | 較精簡（var 名簡化） |
| adaptive-alpha-engine | `packages/prediction_engine/src/prediction_engine/obs/` | logging.py (94) / metrics.py / __init__.py | **沒有 trace.py / sentry.py** — partial impl |
| sports-prophet | `src/sports_prophet/obs/` | logging.py / trace.py / sentry.py / _sentry_filters.py / metrics.py | 結構齊全 |

### Drift sample（logging.py: Uni-Seeker vs smart_money）

```diff
- """Plan 8 T1 — structlog config."""              # Uni-Seeker
+ """Plan 8 T1 — structlog config (smart_money)."""

- _CONFIGURED = False                              # Uni-Seeker idempotent guard
+ (沒有)                                            # smart_money 沒實作

- shared_processors: list[Any] = [...]              # Uni-Seeker var 名
+ shared: list[Any] = [...]                        # smart_money 短名

# 兩邊核心邏輯一致：dev/test → ConsoleRenderer, 其他 → JSONRenderer
# 都用 contextvars 注入 service/environment/version
```

### Drift 來源診斷

每個 repo 由不同 subagent / round 落地，subagent 沒看到「sibling repo 的版本」就自己寫。Plan 8 T1 的描述夠精準，但 implementation 細節各自演化。

---

## 3. 抽取候選 / scope

### 抽：高同步、低 repo-specific

| 模組 | 內容 | 抽取理由 |
|---|---|---|
| `logging.py` | structlog config + `get_logger()` helper | 4 repos 邏輯 100% 一致，只差 var 名 |
| `trace.py` | trace_id ContextVar + FastAPI middleware + APScheduler listener | Plan 8 T2 規格化的純 boilerplate |
| `sentry.py` | Sentry SDK init + before_send filter | DSN env 注入 + sample_rate，repo-agnostic |
| `_sentry_filters.py` | 通用 noise filter（HTTP/3xx、健康檢查等） | 4 repos 過濾規則同 |

### 不抽：repo-specific

| 模組 | 為何不抽 | 處理 |
|---|---|---|
| `metrics.py` | 每 repo 暴露不同 KPI（Uni-Seeker: `f13_*` / sports-prophet: `tg_*` / AAE: `prediction_*`） | 留在 repo 內，但 import `observability_core.metrics_helpers`（共用 prefix / labels normalisation） |
| `__init__.py` | export 各 repo 需要的 API | 留在 repo 內 |

---

## 4. Package 結構提案

### 方案 A — 獨立 git repo + `pip install git+ssh://`

```
github.com/stanleyoho/observability-core/
├── pyproject.toml                    # name: observability-core, version: 0.1.0
├── src/observability_core/
│   ├── __init__.py                   # public API
│   ├── logging.py                    # setup_logging(service, env, version, ...)
│   ├── trace.py                      # trace_id ContextVar + middleware
│   ├── sentry.py                     # init_sentry(dsn, env, sample_rate, ...)
│   ├── _sentry_filters.py
│   └── metrics_helpers.py            # 共用 label normalisation
└── tests/...
```

4 repos 各自 `pyproject.toml` 加：
```toml
[project]
dependencies = [
  "observability-core @ git+ssh://git@github.com/stanleyoho/observability-core.git@v0.1.0",
]
```

- 優點：版本可 pin、tag 可 release、CI 可獨立跑、未來 OSS 友善
- 缺點：跨 repo PR 多了一個（observability-core 改 → 4 repos bump dep）

### 方案 B — `stanley-project/packages/observability-core/` + `pip install -e ../`

```
stanley-project/
├── Uni-Seeker/
├── adaptive-alpha-engine/
├── sports-prophet/
├── smart_money/
└── packages/
    └── observability-core/           # 不是 git repo（stanley-project root 也不是）
        └── src/observability_core/
```

4 repos `pip install -e ../../packages/observability-core`（dev）+ prod 打 wheel 上傳 private index。

- 優點：dev 改 package 立刻生效，4 repos 同步無摩擦
- 缺點：prod 要 wheel server / private PyPI，dev/prod parity 較弱

### 推薦：**方案 A**（獨立 repo + git+ install）— **已採用（Q1 final）**

理由：Stanley 整個 ecosystem 已經 8 個 repo（4 服務 + 4 docs/monitoring），多一個 observability-core 不算過載；獨立 repo 對 release / versioning / CI / 未來 OSS 都最乾淨。

### 方案 A — Docker BuildKit SSH mount（prod install 機制，Q4 final）

repo 保持 `--private`，4 repos 的 Dockerfile 用 BuildKit `--mount=type=ssh` 讓 build 時短暫 forward host SSH agent 進 container（**不會留在 image layer**）。

**Dockerfile snippet 模板**（適用 Uni-Seeker / smart_money / sports-prophet backend Dockerfile）：

```dockerfile
# syntax=docker/dockerfile:1.4
FROM python:3.13-slim AS builder

# 安裝 git + openssh-client（git+ssh 需要）
RUN apt-get update && apt-get install -y --no-install-recommends \
    git openssh-client \
    && rm -rf /var/lib/apt/lists/*

# 加 github.com 到 known_hosts，避免 host key prompt
RUN mkdir -p -m 0700 ~/.ssh && ssh-keyscan github.com >> ~/.ssh/known_hosts

WORKDIR /app
COPY pyproject.toml uv.lock* ./

# 關鍵：--mount=type=ssh 把 host SSH agent forward 進 RUN，這條 layer 不留 key
RUN --mount=type=ssh \
    pip install --no-cache-dir uv && \
    uv pip install --system "."
```

**Build 指令**：

```bash
# Local dev / CI：先確認 SSH agent 有 load key
eval "$(ssh-agent -s)" && ssh-add ~/.ssh/id_ed25519

# Build 時加 --ssh default 把 agent forward 進 build
docker build --ssh default -t uni-seeker-backend:latest -f backend/Dockerfile.prod .
```

**CI（GitHub Actions）對應**：

```yaml
- uses: webfactory/ssh-agent@v0.9.0
  with:
    ssh-private-key: ${{ secrets.OBSERVABILITY_CORE_DEPLOY_KEY }}
- run: docker build --ssh default -t ... .
```

需在 observability-core repo Settings → Deploy keys 加一把 read-only key，private key 放各 consuming repo 的 `OBSERVABILITY_CORE_DEPLOY_KEY` secret。

---

## 5. Migration plan (incremental)

### Stage 1 — 建 package（~1 day）

- T1.1 創 `stanleyoho/observability-core` git repo
- T1.2 複製 Uni-Seeker `backend/app/obs/` 為 baseline（最完整版本，含 idempotent guard）
- T1.3 rewrite API 成 generic：`setup_logging(service: str, env: str, version: str, **opts)`
- T1.4 移植 Uni-Seeker `tests/obs/` 4 個 test 檔
- T1.5 tag `v0.1.0`

### Stage 2 — Migrate 4 repos（~0.5 day per repo）

每個 repo 一個 PR：
- 加 dep `observability-core @ git+ssh://git@github.com/stanleyoho/observability-core.git@v0.2.1` + `[tool.uv.sources]` entry
- 把 `obs/logging.py` body 換成 `from observability_core import configure_logging, get_logger` + 呼叫（service-side **不**帶 `library` kwarg；library-side repo 如 AAE 才帶 `library="aae"`）
- 同理 trace.py / sentry.py
- 保留 `obs/metrics.py`（repo-specific）
- 保留 repo-specific exception classes（如 `ExpectedDriftAlert` / `DriftAlert`）+ repo-specific decorators（如 `job_trace_wrapper`）— 透過 kwargs 注入 core 而非塞進 core
- **⚠️ 更新 test patch target**（L.2 + L.3 兩個 sub-agent 獨立揭穿）：原本 mock `app.obs.sentry.sentry_sdk.init` 之類的 tests，migrate 後實際 call site 在 `observability_core.sentry.sentry_sdk.*` —— `mock.patch("observability_core.sentry.sentry_sdk.init")` 才會 hit。grep `mock.patch.*sentry_sdk` 找出全部要改
- Dockerfile（若有）改 BuildKit SSH mount（見 §4 snippet）
- 跑 repo pytest + smoke uvicorn `/metrics` + Sentry init
- 每 repo PR 可獨立 merge / rollback

**順序（Q5 final，2026-05-24 Stanley 拍板）**：

1. **AAE（adaptive-alpha-engine）— first / 驗流程**
   - 理由：AAE 只有 logging + metrics（缺 trace / sentry），migrate = 「補齊空白」零行為改變風險，最適合驗 BuildKit SSH mount + git+ssh install + behavior parity flow
2. **Uni-Seeker** — baseline 來源、最熟、test coverage 最高
3. **smart_money** — drift sample 已揭穿（Logger pattern 差異）
4. **sports-prophet** — 結構齊全，照 L.2 / L.3 經驗套

**Parallelization 建議**：L.1（AAE）單獨先跑通流程；L.2-L.4 可三個 sub-agent 平行（不同 repo / 不同 file / 無依賴）。

### Stage 3 — 後續 hardening（backlog）

- semantic versioning policy（package breaking change → 4 repos bump）
- 把 metric label helpers 也抽進 package（observability_core.metric_labels）
- CI：observability-core push 後 trigger 4 repos 的 contract test

---

## 6. 驗收標準

每個 repo migration PR 必須：
- [ ] `pytest tests/obs/` 全綠（test 也要跟著 migrate）
- [ ] `uvicorn app.main:app` 跑起來 + `curl /metrics` 200 + Prometheus exposition format 正確
- [ ] `obs/sentry.py` init 不噴 ImportError / 配置錯誤（Sentry SDK 載入成功；DSN 缺也只是 warning 不 crash）
- [ ] structlog 輸出格式不變：dev ConsoleRenderer / prod JSON
- [ ] trace_id 在 FastAPI middleware 注入後出現在 log line 上

整體：
- [ ] 4 repos 都 merge 後，4 個 `obs/` 三檔（logging/trace/sentry）總行數 < 100（剩下都是 `from observability_core import ...` 一行 import + 呼叫）
- [ ] observability-core repo CI 綠 + `v0.1.0` tag 推上 GitHub

---

## 7. Final Decisions（Stanley 已拍板 2026-05-24）

| Q | 決定 | Reasoning |
|---|---|---|
| Q1 package 方案 | **A 獨立 repo + `git+ssh://` install** | Versioning / release / CI / 未來 OSS 最乾淨；8 repos ecosystem 多 1 個不過載 |
| Q2 repo 名稱 | **`observability-core`** | 描述精準；ecosystem `*-core` 慣例；import path = `from observability_core import ...` |
| Q3 是否含 `metrics_helpers` | **抽** | 4 repos label naming 已 drift，正是 package 該解的問題（已在 H.5 落地） |
| Q4 prod install 方式 | **git+ssh tag pin + Dockerfile BuildKit SSH mount**（repo 保持 `--private`） | Tag = version source of truth；零基建；SSH key 透過 BuildKit 不留 image（安全） |
| Q5 Stage 2 起手 repo + 順序 | **AAE → Uni-Seeker → smart_money → sports-prophet** | AAE 缺 trace/sentry，migrate = 補齊、零 behavior drift 風險，最適合驗流程；其餘三個有 baseline obs/ 可平行 |
| Q6 Sentry DSN 多 repo 隔離 | **1 個 Sentry project 共用 + `service` tag 區分** | 個人 ecosystem 規模不需獨立 project；共用較好抓跨服務 pattern；`logging.py` 已 inject `service` 進 structlog context |

---

## 8. 估時 / 風險

| Stage | 估時 | 風險 |
|---|---|---|
| Stage 1 建 package | ~1 day (1 agent, sequential) | 低 — copy + rewrite + test，無外部依賴 |
| Stage 2 migrate × 4 | ~0.5 day × 4 = 2 days | 中 — drift 多的 repo（smart_money / AAE）可能踩到細微 behavior 差異 |
| Stage 3 hardening | backlog | — |

**最大風險**：4 repos 都在 active development，migration 期間 `obs/` 改動需要 freeze 或 conflict resolution。建議 Stanley 在 4 repos 主線無 obs 改動的窗口期啟動 Stage 2。

---

## 9. 不做（明確 scope out）

- ❌ `metrics.py` 內容（保留 repo-specific KPI）
- ❌ Alertmanager rules / Grafana dashboards（Plan 8 T10 + ops 範疇）
- ❌ OpenTelemetry traces 整合（Plan 8 Backlog）
- ❌ structlog → loguru 換 lib（純抽，不換實作）
- ❌ Sentry self-host vs SaaS 決策（Plan 8 Open Q1，本 plan 不解這題）

---

## 10. 起手指令（一旦 Stanley 批准 Stage 1）

```bash
# 1. 創獨立 repo (Stanley 在 github.com 上開 stanleyoho/observability-core)
cd /Users/stanley/stanley-project
gh repo create stanleyoho/observability-core --private --clone

# 2. baseline = Uni-Seeker obs/ 內容
cd observability-core
mkdir -p src/observability_core tests
cp ../Uni-Seeker/backend/app/obs/{logging,trace,sentry,_sentry_filters}.py src/observability_core/
cp ../Uni-Seeker/backend/tests/obs/*.py tests/

# 3. 寫 pyproject.toml (Python 3.13, deps: structlog / sentry-sdk / prometheus-client)
# 4. rewrite API generic (service/env/version 變參數)
# 5. pytest + tag v0.1.0 + push
```

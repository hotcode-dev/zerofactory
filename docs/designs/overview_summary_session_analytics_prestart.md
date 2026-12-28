# Design Specification: Overview Summary Cron, AI Session Analytics, Langfuse Removal, and `.zerofactory/prestart.sh`

**Status:** Approved & In Implementation  
**Scope:** Built-in Cron Automation, SQLite Observability/Analytics, Dashboard Top Bar & Agents Tab, Langfuse Removal, and Opt-in Worktree Pre-Start Hook

---

## 1. Goals & Motivation

1. **Zero-Token Operational Overview (`zero-factory-overview-summary`)**: Give operators an at-a-glance, periodically refreshed summary of task progress (with clickable in-app links to tasks) plus daily/windowed operational telemetry (**Scans**, **Cron Runs**, and **Tokens**) directly on the dashboard top bar and archived in the Agents tab — controllable via a global disable switch.
2. **Native SQLite AI Session Analytics (`zero-factory-session-analytics`)**: Replace external Langfuse trace forwarding with a native, wake-gated analytics cron that inspects Hermes's local `~/.hermes/profiles/zf-*/state.db` (`sessions`, `session_model_usage`, `messages`, `tool_attempts`) alongside `zerofactory.db` to uncover token/turn/error hotspots and propose concrete **Zero Factory platform** and **per-board/repo workflow** improvements (such as adding deterministic `.zerofactory/` checks or pre-start scripts), with 1-click "Create Task" handoff.
3. **Remove Langfuse Integration**: Cleanly remove external Langfuse env forwarding, Settings UI card, test endpoint, and profile sync logic in favor of native SQLite telemetry, aligning with Zero Factory's zero-external-dependency design.
4. **Opt-In Deterministic Pre-Implement Hook (`.zerofactory/prestart.sh`)**: Run a repo-defined deterministic script (0 LLM tokens) inside the task's Git worktree immediately before `zf-builder` starts implementing — eliminating repetitive dependency hydration, codegen, and baseline-check token waste.

---

## 2. Database Schema & Migration (`migrations/0008_summaries_and_cron_runs.sql`)

### 2.1 `cron_runs` Table
Append-only ledger of meaningful cron executions (explicitly **excluding** the 30-second `zero-factory-task-queue-check` watchdog ticks so counts reflect real automation work).

```sql
CREATE TABLE IF NOT EXISTS cron_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    category TEXT NOT NULL,
    board_slug TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'ok',
    details TEXT DEFAULT '',
    started_at INTEGER NOT NULL,
    finished_at INTEGER DEFAULT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cron_runs_created ON cron_runs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_cron_runs_category_created ON cron_runs(category, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_cron_runs_board_created ON cron_runs(board_slug, created_at DESC);
```

- **Categories recorded**: `scanner`, `po_ideation`, `openwiki`, `memory`, `overview_summary`, `session_analytics`.
- **Counting semantics**:
  - `scans_count`: `COUNT(*)` where `category IN ('scanner', 'po_ideation')` and `created_at >= window_start`.
  - `cron_runs_count`: `COUNT(*)` across all recorded meaningful categories (`created_at >= window_start`).

### 2.2 `summary_reports` Table
Stores both deterministic overview summaries and LLM-powered session analytics reports.

```sql
CREATE TABLE IF NOT EXISTS summary_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL, -- 'overview_summary' | 'session_analytics'
    window_hours INTEGER NOT NULL DEFAULT 24,
    window_start INTEGER NOT NULL,
    window_end INTEGER NOT NULL,
    headline TEXT NOT NULL DEFAULT '',
    summary_markdown TEXT NOT NULL DEFAULT '',
    stats_json TEXT NOT NULL DEFAULT '{}',
    payload_json TEXT NOT NULL DEFAULT '{}',
    model TEXT DEFAULT NULL,
    status TEXT NOT NULL DEFAULT 'ok',
    error TEXT DEFAULT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_summary_reports_kind_created ON summary_reports(kind, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_summary_reports_created ON summary_reports(created_at DESC);
```

- **Retention**: Pruned automatically alongside `prune_old_activity` (default 30 days for `cron_runs` and `summary_reports`, keeping the latest report of each kind).

### 2.3 Langfuse Cleanup in Migration
```sql
DELETE FROM settings WHERE key IN (
    'langfuse_enabled',
    'langfuse_base_url',
    'langfuse_public_key',
    'langfuse_secret_key',
    'langfuse_capture_mode',
    'langfuse_env'
);
```
Existing `~/.hermes/profiles/zf-*/.env` and `config.yaml` files are left untouched.

---

## 3. Global Settings (`settings.py`)

### Removed Keys
- `langfuse_enabled`, `langfuse_base_url`, `langfuse_public_key`, `langfuse_secret_key`, `langfuse_capture_mode`, `langfuse_env`.

### Added Keys
| Setting Key | Type | Default | Semantics |
|---|---|---|---|
| `overview_summary_enabled` | `bool` | `True` | Master toggle for `zero-factory-overview-summary` cron AND top-bar summary visibility. Disabling pauses the cron and hides the top bar strip/pill while keeping historical reports in **Agents → Summaries**. |
| `overview_summary_interval_hours` | `int` (`1–168`) | `24` | Cadence & telemetry aggregation window (in hours) for the deterministic overview summary. |
| `session_analytics_enabled` | `bool` | `False` | Opt-in master toggle for `zero-factory-session-analytics` cron (disabled by default to protect LLM tokens). |
| `session_analytics_interval_hours` | `int` (`1–168`) | `24` | Cadence & telemetry analysis window (in hours) for AI Session Analytics. |

---

## 4. Cron 1 — Deterministic Overview Summary (`zero-factory-overview-summary`)

- **Category**: `core` (single global job in `Cron -> Core`).
- **Token Cost**: **0 LLM tokens** (100% deterministic Python).
- **Wake-Gate (`evaluate_overview_summary_wake_gate`)**:
  - Requires `enable_cron_scheduler` and `overview_summary_enabled` (also respects `cron_enabled_zero-factory-overview-summary`).
  - Fires when `now - last_run_at >= overview_summary_interval_hours * 3600` (or on first run after activation).
- **Aggregation Window**: `[window_start, window_end]` where `window_end = now` and `window_start = now - interval_hours * 3600`.
- **Telemetry Collected**:
  1. **Task Buckets** (across all active boards, with per-board breakdowns stored in `payload_json["boards"][slug]`):
     - `completed`: tasks in `done` with `updated_at >= window_start`.
     - `needs_human`: live snapshot of tasks in human-gate stages (`awaiting_merge`, `spec_approval`, `interview`, `blocked`).
     - `running`: live snapshot of tasks currently in `status = 'running'`.
     - `created`: tasks with `created_at >= window_start`.
     - Each entry stores `{id, title, board_slug, status, stage, priority, assignee, pr_url, updated_at}`, capped at 10 items per bucket in rendered display with `+N more` overflow indicator.
  2. **Cron & Scan Counts** (from `cron_runs` within window, both global and per-board):
     - `scans_count`: `category IN ('scanner', 'po_ideation')`.
     - `cron_runs_count`: all meaningful categories (`scanner`, `po_ideation`, `openwiki`, `memory`, `overview_summary`, `session_analytics`).
  3. **Token Usage** (from read-only `~/.hermes/profiles/zf-{orchestrator,goldfish,builder,reviewer}/state.db`):
     - Queries `sessions` where `COALESCE(last_activity_at, ended_at, started_at) >= window_start` (and `session_model_usage` fallback if needed).
     - Computes `input_tokens`, `output_tokens`, `total_tokens = input_tokens + output_tokens`, `cache_read_tokens`, `cache_write_tokens`, `reasoning_tokens`, `session_count`, plus per-profile breakdown and best-effort per-board attribution (matching task ID / worktree board slug in `cwd` or `title`; unattributed tokens tracked under `_unattributed` so board-filtered views can fall back to global totals cleanly).
- **Markdown & Link Format**: Uses internal task link syntax `[#task_id](task://task_id)` rendered by `MarkdownView` (and structured clickable buttons) to open `TaskDetailModal` directly in-app.

---

## 5. Cron 2 — AI Session Analytics (`zero-factory-session-analytics`)

- **Category**: `core` (single global job in `Cron -> Core`, covering both Platform and Per-Board/Repo workflow analytics in 1 LLM call).
- **Default**: Disabled (`session_analytics_enabled = False`).
- **Wake-Gate (`evaluate_session_analytics_wake_gate`)**:
  - Requires `enable_cron_scheduler` and `session_analytics_enabled`.
  - Requires interval elapsed (`now - last_run_at >= session_analytics_interval_hours * 3600`).
  - **Zero-token guard**: Checks `zf-*/state.db` for at least 1 session with activity since `max(last_run_at, window_start)`. If zero new sessions occurred, suppresses with reason `no_new_sessions` (0 tokens).
- **Deterministic Pre-Digest (`build_session_analytics_digest`)**:
  - Aggregates bounded metrics (`<= 24 KB` JSON) across the analysis window:
    - Overall token totals, cache hit ratio (`cache_read / (input + cache_read)`), reasoning share, and per-profile averages.
    - Top token-burning sessions & tasks (linked to `task_id`, `board_slug`, `repo_alias`, `stage`, `message_count`, `tool_call_count`, duration).
    - Failure & friction signals: `worker_failed`, `worker_timeout`, `worker_lost`, `pr_conflict`, `changes_requested`, precommit/anti-slop retry loops, high-turn sessions (`>= 60%` of `max_turns`), and top failed/repeated tool patterns from `messages` / `tool_attempts`.
    - Per-board/repo summary: active board slugs, whether `.zerofactory/precommit.sh` / `.zerofactory/prestart.sh` / `openwiki/` exist on each board, and per-board failure/token breakdown.
- **LLM Analysis Call**:
  - Single compact JSON-structured HTTP call via `get_hermes_model_defaults()` (same safe redirect/credential scoping as `cron/summarize` and `reflect`).
  - System prompt instructs the analyst to produce:
    - `headline` (1 concise sentence)
    - `summary_markdown` (concise operational digest)
    - `findings`: array of actionable improvement items (max 8), each with:
      - `id`, `title`, `scope` (`"platform"` | `"board"`), `board_slug` (nullable for platform), `category` (`"zerofactory_platform"` | `"repo_workflow"` | `"deterministic_script"` | `"prompt_tuning"` | `"token_efficiency"`), `severity` (`"high"` | `"medium"` | `"low"`), `problem`, `evidence`, `suggested_fix`, `task_ids` (list of referenced task IDs), `session_ids` (list of referenced session IDs).
  - Prompt explicitly guides the model to look for **both Zero Factory platform improvements** AND **board/repo workflow improvements** (e.g., adding deterministic test/lint scripts in `.zerofactory/precommit.sh`, adding `.zerofactory/prestart.sh` worktree bootstrap/codegen/preflight scripts to eliminate setup turns, fixing repeated build/env failures, or trimming context/prompt waste).
- **1-Click "Create Task"**:
  - Clicking **Create Task** on any finding opens `NewTaskModal` pre-filled with:
    - `title`: finding title
    - `priority`: `P3`
    - `board_slug`: `finding.board_slug` (if board-scoped and active), else `zerofactory` (if present), else currently selected board / first active board
    - `description`: structured Problem + Evidence (with task/session IDs) + Suggested Fix.

---

## 6. Opt-In Deterministic Pre-Implement Script (`.zerofactory/prestart.sh`)

### 6.1 Purpose & Contract
Before spawning `zf-builder` on a task worktree, the dispatcher checks if `<workdir>/.zerofactory/prestart.sh` exists. If absent (or if `ZEROFACTORY_SKIP_PRESTART=1` or `ZEROFACTORY_SKIP_GIT=1`), this step is a zero-cost no-op.

### 6.2 Execution Rules (`dispatcher/worker_spawner.py:run_worktree_prestart`)
- **Trigger scope**: Runs **only for `zf-builder`** right before building the prompt and launching the builder subprocess inside `workdir` (not for `zf-orchestrator`, `zf-goldfish`, or `zf-reviewer`).
- **Execution**:
  - Runs `bash <workdir>/.zerofactory/prestart.sh` (or direct executable if `os.access(..., X_OK)`) with `cwd=workdir`.
  - Clean minimal child environment (`build_minimal_child_env`) plus `ZEROFACTORY_TASK_ID`, `ZEROFACTORY_BOARD_SLUG`, `ZEROFACTORY_REPO_ALIAS`, `ZEROFACTORY_BRANCH`, `ZEROFACTORY_WORKSPACE`.
  - Bounded timeout: `DEFAULT_PRESTART_TIMEOUT_SECONDS = 300` (overridable via `ZEROFACTORY_PRESTART_TIMEOUT_SECONDS`).
  - Captures combined stdout/stderr, truncated safely to `4,000` chars for prompt context injection and logged to `worker_<task_id>.log`.
- **Outcome Handling**:
  - **Exit code 0**:
    - Logs `prestart_ok` step / activity.
    - If stdout is non-empty, injects a compact `## Worktree Pre-Start Context (.zerofactory/prestart.sh)` block into the builder's initial prompt (eliminating exploratory env/toolchain tool calls).
  - **Non-zero exit code or timeout**:
    - Does **not** silently discard the failure: injects a prominent `## ⚠️ Worktree Pre-Start Warning (.zerofactory/prestart.sh failed with exit code N)` block containing the exact failure tail into the builder's prompt so `zf-builder` immediately knows the baseline/env issue without burning turns discovering it, and records `prestart_failed` in `task_activity` + step tracker.
    - (If the script exits with special code `78` [`EX_CONFIG` / hard environment block], `spawn_agent_worker` logs the hard prestart block and returns `(None, None)` so the task can be escalated cleanly without spending any LLM tokens.)

---

## 7. API Endpoints (`dashboard/routes/summaries.py`, `dashboard/routes/cron.py`, `dashboard/routes/settings.py`)

- `GET /api/plugins/zerofactory/summaries?kind=all&limit=20&offset=0&board=<slug>` — Lists stored reports (`overview_summary` and/or `session_analytics`), plus `latest_overview`, `latest_analytics`, `overview_summary_enabled`, and `session_analytics_enabled`.
- `GET /api/plugins/zerofactory/summaries/latest?board=<slug>` — Fast payload for the Top Bar & Header pill (returns latest overview summary filtered for `board`, plus `enabled` flag; if no snapshot exists yet and enabled, computes an on-the-fly deterministic preview or returns empty ready state with Run Now).
- `POST /api/plugins/zerofactory/summaries/overview/run` — Runs deterministic overview summary immediately and persists a report.
- `POST /api/plugins/zerofactory/summaries/analytics/run` — Runs AI session analytics immediately (accepting optional `{board_slug, force}` to bypass `no_new_sessions` on manual run) and persists a report.
- `GET /cron`, `POST /cron/{job_id}/run`, `PUT /cron/{job_id}`, `POST /cron/{job_id}/toggle`, `POST /cron/{job_id}/reset` — Extended to support `zero-factory-overview-summary` and `zero-factory-session-analytics`.
- `DELETE /settings/langfuse/test` — Removed.

---

## 8. Dashboard UI Surfaces

1. **Global Top Bar (`Header.jsx`)**:
   - When `overview_summary_enabled` is true, renders a compact summary pill (`📊 <tokens> · <scans> scans`) next to toolbar controls that toggles/scrolls to the Board Overview summary strip or jumps to **Agents → Summaries**.
2. **Board Overview Summary Strip (`OverviewSummaryStrip.jsx`, above `StatsBar.jsx`)**:
   - Hidden when `overview_summary_enabled` is false.
   - Collapsed row: window badge (e.g., `24h`), stats pills (**Scans**, **Cron Runs**, **Tokens** with hover tooltip showing `Input / Output / Cache / Reasoning`), concise headline, **Refresh / Run Now** button, **History →** link to `Agents -> Summaries`, and **Expand/Collapse** toggle.
   - Expanded body: grouped task lists (Completed, Needs Human Action, Running, Created) with **clickable task links** opening `TaskDetailModal`, per-profile token breakdown, and board-filtered scope matching `selectedBoard`.
3. **Agents Tab (`AgentsView.jsx` + `SummariesTab.jsx`)**:
   - Sub-tab bar becomes: **AI Sessions | Activity | Summaries | Memory**.
   - **Summaries** sub-tab shows:
     - Top action bar: filter pills (`All`, `Overview`, `Session Analytics`), scope filter (`All Scopes`, `Platform`, `Board Workflow`), manual `Run Overview (0 tokens)` and `Run AI Analytics` buttons.
     - Chronological expandable report cards showing full deterministic task overviews (with clickable task links) and AI Session Analytics reports (metrics cards + structured findings cards with severity/scope/board badges, clickable task links, and **+ Create Task** button opening pre-filled `NewTaskModal`).
4. **Settings Tab (`SettingsView.jsx`)**:
   - Removes the Langfuse Observability card.
   - Adds **Overview Summary Cron** (default ON) and **AI Session Analytics Cron** (default OFF) switches under **Automation & Integrations**.
5. **Cron Tab (`CronView.jsx`)**:
   - Displays both new jobs under `Overview` and `Core` with configurable interval hours (`1–168h`), enable/pause toggle, reset, and `Run Now`.

---

## 9. Verification & Documentation Sync

- **Tests**:
  - Unit tests for migration `0008`, `cron_runs` recording, deterministic overview summary & token aggregation (`state.db` fixture), per-board filtering, wake-gates, AI session analytics pre-digest & mocked LLM output, `run_worktree_prestart` (exit 0 + stdout injection, non-zero warning, exit 78 hard block, timeout, absent no-op), settings toggles, and Langfuse removal verification.
- **Docs & Bundles**:
  - Update `docs/ARCHITECTURE.md`, `docs/FLOWS.md`, `docs/DEBUGGING.md`, `README.md`, and `dashboard/src/views/InstructionsView.jsx`.
  - Rebuild `dashboard/dist/` and `desktop/plugin.js` via `npm run build` and pass `.zerofactory/precommit.sh`.

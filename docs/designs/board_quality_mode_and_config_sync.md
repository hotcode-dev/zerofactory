# Per-Board Quality Mode & Root Hermes Config Sync

*   **Author:** ntsd
*   **Status:** Approved for Implementation
*   **Date:** 2026-12-06

--------------------------------------------------------------------------------

## Overview

Zero Factory runs four isolated Hermes Agent profiles across user-configured boards:

*   **`zf-orchestrator`:** Coordinates task triage, specification drafting, multi-repo splitting, recovery, and periodic idle scans.
*   **`zf-builder`:** Implements code changes, runs `.zerofactory/precommit.sh`, and opens or updates pull requests.
*   **`zf-reviewer`:** Audits pull requests in a fresh context against the task specification and repository rules.
*   **`zf-goldfish`:** Audits Elephant-Goldfish Model (EGM) task specifications before implementation begins.

Users run Zero Factory across diverse models and hardware — from fast local quantized models (such as Qwen4-35B-A3B-NVFP4 on a DGX Spark) to hosted cloud models — and manage repositories with varying risk tolerances.

This design introduces two coordinated capabilities while keeping Hermes Agent as the sole owner of model, provider, and sampling configuration:

1.  **Per-board `quality_mode` (`default` | `thorough`):** Lets users choose per board between current defaults (`default`) and higher reasoning effort, larger turn caps, and an extra PR review round (`thorough`) to trade latency and token usage for deeper verification.
2.  **Selective one-way base Hermes LLM config sync:** Updates `hermes zerofactory setup`, `hermes zerofactory sync-profiles`, and `POST /api/plugins/zerofactory/settings/profiles/sync` so `model`, `providers` (including `extra_body` parameters such as `preserve_thinking`, `temperature`, `top_p`, and `top_k`), and base `agent.reasoning_effort` / `agent.reasoning_overrides` from `~/.hermes/config.yaml` propagate to all four `zf-*` profiles without overwriting profile-owned customizations or leaving unused template keys behind.

## The Problem

Two gaps prevent users from tuning Zero Factory across different models and repositories:

1.  **Base Hermes model and provider settings do not propagate to `zf-*` profiles.**
    Today, `profile_manager.py` reads only the `model` block from `~/.hermes/config.yaml` during initial profile creation (or when `--force` resets the entire profile config). It ignores `providers` (dropping custom endpoints and `extra_body` sampling parameters) and ignores `agent.reasoning_effort` / `agent.reasoning_overrides` (keeping template default `medium`). All four templates also ship an unused `default.temperature` key ignored by Hermes's chat-completions transport. When a user updates their base Hermes model or custom endpoint parameters, existing `zf-*` profiles stay stale unless edited manually across four files or reset with `--force`.
2.  **Every board is locked to one fixed accuracy-vs-speed profile.**
    Every board runs the same reasoning effort (`medium`), fixed turn caps (`120` orchestrator / `90` builder / `60` reviewer / `30` goldfish), and a 2-round PR review cap regardless of repository risk or model throughput.

**Proposed Solution:** Add a 2-option per-board `quality_mode` (`default` | `thorough`) that passes per-run Hermes CLI flags (`--reasoning` and `--max-turns`) and adjusts PR review rounds without mutating shared profile files, paired with selective one-way syncing of `model`, `providers`, and base reasoning settings from `~/.hermes/config.yaml` on explicit profile setup/sync actions.

## Goals

*   **Config fidelity on sync:** Running `hermes zerofactory setup`, `hermes zerofactory sync-profiles`, or `POST /api/plugins/zerofactory/settings/profiles/sync` copies root-present `model`, `providers` (including `extra_body`), and `agent.reasoning_effort` / `agent.reasoning_overrides` from `~/.hermes/config.yaml` into all four `zf-*` profiles, removes unused `default.temperature` keys, writes profile configs atomically with `0o600` permissions, and preserves profile-owned settings (`toolsets`, `disabled_toolsets`, `mcp_servers`, `plugins`, `onboarding`).
*   **Per-board accuracy-vs-speed control:** Users can set `quality_mode` to `default` or `thorough` per board via the CLI, REST API, and dashboard UI, with `default` preserving existing behavior for all existing boards.
*   **Concurrency-safe per-run overrides:** Running `default` and `thorough` boards concurrently never races on `~/.hermes/profiles/zf-*/config.yaml`; reasoning and turn limits are passed as per-invocation CLI flags (`--reasoning`, `--max-turns`).
*   **Cross-model safety:** Enabling `thorough` mode caps its override at `high` (avoiding `xhigh` rejections), respects `agent.reasoning_overrides` and disabled reasoning (`none`, `off`, `disabled`, YAML `false`, or dict `enabled: false`), and preserves user-configured `high`, `xhigh`, `max`, `ultra`, or unrecognized higher tiers without downgrading them.
*   **Measurable outcome tracking:** Every worker run records the resolved `quality_mode`, effective reasoning override, and turn-cap override in task session metadata, `StepTracker` logs, and `task_activity.details` so users can compare latency against PR approval rounds.
*   **Automatic schema migration:** Existing Zero Factory SQLite databases receive the new `boards.quality_mode` column on startup without manual steps or concurrent upgrade crashes.

## Non-Goals

*   **No `fast` mode or skipping `zf-goldfish`:** Boards using Elephant-Goldfish Model (EGM) triage keep `zf-goldfish` enabled in both modes; bypassing spec audits is out of scope.
*   **No Zero Factory model/preset catalog:** Zero Factory will not maintain model-specific sampling presets (such as Qwen NVFP4 `top_k` or `preserve_thinking`) or duplicate Hermes's provider/auth schema.
*   **No automatic runtime config syncing:** Syncing `~/.hermes/config.yaml` to `zf-*` profiles runs only during explicit user-triggered `setup`, `sync-profiles`, or `POST /api/plugins/zerofactory/settings/profiles/sync` actions, never passively during plugin registration or task dispatch.
*   **No per-role or per-task tuning controls in the UI:** Configuration remains a single `default` / `thorough` choice per board.
*   **No weakening of deterministic checks or safety gates:** `.zerofactory/precommit.sh`, `dispatcher/slop_gate.py` (deterministic anti-slop diff checks), worktree isolation, and board `automerge` settings remain independent of `quality_mode`.

## Open Questions

None.

## Critical User Journeys (CUJs)

### CUJ 1: Syncing a Custom Local Model and `extra_body` Parameters from Base Hermes

*   **Given:** A user has configured a custom endpoint in `~/.hermes/config.yaml` with `model.default: Qwen4-35B-A3B-NVFP4`, `providers.spark.extra_body` (containing `preserve_thinking`, `temperature`, `top_p`, `top_k`), and `agent.reasoning_effort: xhigh`, and has customized `plugins.enabled` (for example, `langfuse`) on existing `zf-*` profiles.
*   **When:** The user runs `hermes zerofactory sync-profiles` (or `hermes zerofactory setup`).
*   **Then:** All four `~/.hermes/profiles/zf-*/config.yaml` files are updated atomically (`0o600`) with the new `model`, `providers` (including `extra_body`), and `agent.reasoning_effort: xhigh`; any legacy `default.temperature` key is removed; existing `plugins`, `mcp_servers`, and `toolsets` entries remain intact.

### CUJ 2: Enabling `thorough` Mode on a High-Risk Production Board

*   **Given:** A board uses a model with `agent.reasoning_effort: medium`, and the user wants deeper verification for production changes while keeping a low-risk prototype board on `default`.
*   **When:** The user sets the production board's `quality_mode` to `thorough` (via dashboard UI, REST API, or `hermes zerofactory board update`) and dispatches tasks concurrently on both boards.
*   **Then:**
    *   Workers on the `thorough` board launch with `--reasoning high`, elevated per-role turn floors (`150` orchestrator / `120` builder / `80` reviewer / `45` goldfish), and up to 3 PR review rounds.
    *   Workers on the `default` board launch without `--reasoning` or `--max-turns` overrides (inheriting profile `config.yaml`) and keep the 2-round PR review cap.
    *   Neither board modifies `~/.hermes/profiles/zf-*/config.yaml` at dispatch time.
    *   Background idle improvement scans (`dispatcher/scanner.py`) stay on the `default` budget while inheriting base synced `zf-orchestrator/config.yaml`.
    *   Both worker runs record resolved `quality_mode`, `reasoning_override`, and `max_turns_override` in `metadata["sessions"][-1]` and `task_activity.details`.

### CUJ 3: Cross-Model Safety for Non-Reasoning and `xhigh` Users on a `thorough` Board

*   **Given:** Either (a) a user's synced profile disables reasoning (`agent.reasoning_effort: none`, `off`, `false`, or a matching per-model `agent.reasoning_overrides` entry set to `none`), or (b) a user explicitly sets `agent.reasoning_effort: xhigh` (or a per-model `xhigh` override) for a local reasoning model, and sets a board to `quality_mode: thorough`.
*   **When:** Zero Factory spawns `zf-builder` or `zf-reviewer` for a task on that board.
*   **Then:** In both cases, Zero Factory omits `--reasoning` while still applying `thorough` turn caps and 3 review rounds: case (a) avoids sending an unsupported reasoning parameter that causes HTTP 400 errors, and case (b) preserves the user's `xhigh` setting instead of downgrading it to `high`.

## Technical Plan (Architecture)

The design consists of four components that preserve Hermes Agent as the sole owner of model, provider, and sampling configuration while letting Zero Factory control per-board rigor at dispatch time.

### Architecture & Data Flow

```mermaid
flowchart TD
    RootCfg["~/.hermes/config.yaml (model, providers + extra_body, agent.reasoning_*)"]
    SyncCLI["setup / sync-profiles / POST settings/profiles/sync"]
    ProfileMgr["profile_manager.py (Selective One-Way Sync, atomic 0o600)"]
    ProfCfg["~/.hermes/profiles/zf-*/config.yaml (synced LLM config + preserved plugins/MCPs)"]

    BoardUI["Dashboard UI / REST API / Board CLI"]
    BoardsDB["SQLite boards.quality_mode ('default' or 'thorough')"]
    Policy["Quality Policy Resolver (paths.py + dispatcher/config.py)"]

    Scheduler["dispatcher/scheduler.py (single-pass policy lookup)"]
    Spawner["dispatcher/worker_spawner.py"]
    HermesRun["hermes -p zf-* --cli chat [--reasoning high] [--max-turns N] -q ..."]
    Meta["tasks.metadata.sessions & task_activity.details"]

    RootCfg --> SyncCLI --> ProfileMgr --> ProfCfg
    BoardUI --> BoardsDB
    BoardsDB --> Scheduler
    ProfCfg --> Policy
    Scheduler --> Policy
    Policy --> Scheduler
    Scheduler --> Spawner
    Spawner --> HermesRun
    ProfCfg --> HermesRun
    Scheduler --> Meta
```

### 1. Selective One-Way Root Config Sync & Diagnostics

*   **Trigger surfaces:** Sync runs unconditionally inside `ensure_zf_profiles()` during explicit user actions (`hermes zerofactory setup`, `hermes zerofactory sync-profiles`, and `POST /api/plugins/zerofactory/settings/profiles/sync`). Passive plugin registration (`register()`) and runtime task dispatch never call `ensure_zf_profiles()`.
*   **Key-scoped sync contract:** Reads `model`, `providers`, `agent.reasoning_effort`, and `agent.reasoning_overrides` from `~/.hermes/config.yaml` (via existing `get_hermes_home()`). Sibling keys such as `fallback_model` and `auxiliary` remain out of scope.
    *   If a profile's `config.yaml` is missing or `--force` is passed, seed from `templates/zf-*/config.yaml`; otherwise load the existing `zf-*/config.yaml` so profile-owned keys (`toolsets`, `disabled_toolsets`, `mcp_servers`, `plugins`, `onboarding`, `agent.max_turns`) are preserved.
    *   Overwrite only keys explicitly present in root config (`"model" in root_llm`, `"providers" in root_llm` including empty `providers: {}`, `"reasoning_effort"` / `"reasoning_overrides"` in root `agent`). Keys omitted from root are left untouched unless `--force` resets from template.
    *   Remove unused `default.temperature` (and an empty `default` mapping) from all four templates and existing profiles, even when `~/.hermes/config.yaml` is absent.
    *   Write updated profile YAML atomically (`tempfile.mkstemp` + `os.replace`) with `0o600` permissions, skipping disk writes when content is unchanged.
*   **Diagnostics without hot-path overhead:** `check_setup_status()` (polled by dashboard status banners and `hermes zerofactory start`) stays unchanged with no YAML parsing. Config-drift checks run exclusively inside `run_doctor()`, comparing only root-present LLM keys (`model`, `providers`, `agent.reasoning_*`) plus unused `default.temperature` — reporting only profile names/key categories, never raw provider values or credentials.

### 2. Quality Mode Policy & Placement

Shared enum definitions live in `paths.py` (alongside existing domain normalizers); dispatch-only policy helpers live in `dispatcher/config.py` (alongside existing `ZEROFACTORY_*` environment resolvers):

| Policy Lever | `default` | `thorough` |
|---|---|---|
| Per-run `--reasoning` | Omitted (profile `config.yaml` governs) | Floor at `high` (see rule below) |
| Per-run `--max-turns` (`orch / bld / rev / gf`) | Omitted (template/profile defaults: `120 / 90 / 60 / 30`) | Floor at `150 / 120 / 80 / 45` (omitted if profile `agent.max_turns` is already `>=` target) |
| `max_review_rounds` | `2` (`ZEROFACTORY_MAX_REVIEW_ROUNDS` env overrides if integer `>= 1`) | `3` (`ZEROFACTORY_MAX_REVIEW_ROUNDS` env overrides if integer `>= 1`) |
| `zf-goldfish` spec audit (EGM) | Enabled | Enabled |
| Idle scanner (`dispatcher/scanner.py`) | Default budget (direct `hermes` spawn) | Default budget (direct `hermes` spawn) |
| Precommit & Anti-Slop Gate | Always ON | Always ON |

*   **Reasoning floor contract (single profile YAML read):** Evaluate the active profile's `config.yaml` once:
    1.  Check exact-key `agent.reasoning_overrides.get(model.default)` first; fall back to `agent.reasoning_effort`.
    2.  Treat `"none"`, `"off"`, `"disabled"` (case-insensitive), PyYAML boolean `False`, dict `enabled is False`, or dict `effort` in the disabled set as disabled -> return `None`.
    3.  Bump to `"high"` **only** when the effective value is in the explicit below-high set (`None`, `""`, `"minimal"`, `"low"`, `"medium"`, or dict `{"enabled": True}` with omitted/below-high `effort`).
    4.  Return `None` for `"high"`, `"xhigh"`, `"max"`, `"ultra"`, and any unrecognized/future tier so higher user settings are never downgraded.
*   **Turn-cap floor contract:** In `thorough` mode, if the profile's `agent.max_turns` is already an integer `>=` the role's `thorough` target, omit `--max-turns` (`None`) rather than downgrading a user's manual increase; otherwise pass the role's `thorough` turn cap. Unknown roles return `None`.

### 3. Single-Pass Dispatcher Resolution, Review Prompts & Observability

*   **Single-pass resolution (no TOCTOU drift):** `dispatcher/scheduler.py` extends its existing dispatch-cycle `boards` query to include `quality_mode` (via a shared `get_board_quality_mode()` helper with `OperationalError` fallback for minimal test DBs). Before spawning a worker, `scheduler.py` resolves `quality_mode`, `reasoning_override`, and `max_turns_override` once, passes them as optional keyword arguments to `spawn_agent_worker()` (preserving its `(pid, session_id)` 2-tuple return type and allowing direct callers to fall back to internal lookup), and records those exact values on `meta["sessions"][-1]` and in `task_activity.details`.
*   **Hermes CLI invocation contract:** Verified against Hermes Agent `v0.23.0` (`v2026.9.24`, `hermes_cli/_parser.py`), `hermes chat` natively accepts `--reasoning LEVEL` and `--max-turns N` after `"chat"` — matching `plugin.yaml`'s existing `requires_hermes: ">=0.23.0"` with no version bump or runtime probing required:
    `hermes -p <assignee> [--yolo --accept-hooks] --cli chat [--reasoning high] [--max-turns N] -q <prompt>`
    *(Optional `--yolo --accept-hooks` flags apply only when unattended approvals are enabled in global settings.)*
*   **Idle scanner isolation:** `dispatcher/scanner.py` spawns `hermes -p zf-orchestrator` directly rather than calling `spawn_agent_worker()`, so background idle scans automatically stay on the `default` budget while inheriting base synced `zf-orchestrator/config.yaml`.
*   **Unified review cap & prompt alignment:** Both `worker_spawner.py` (reviewer prompt) and `scheduler.py` (`_poll_pr_and_route_review`) resolve `max_review_rounds` through the shared policy helper. Both `templates/zf-reviewer/SOUL.md` (system prompt) and `worker_spawner.py`'s review instructions are updated from hardcoded 2-round wording to dynamic capped-round wording matching `Review Round: Round X of Y`.

### 4. Schema Migration, API, CLI & Dashboard UI

*   **Concurrent-safe migration upgrade:** `migrations/runner.py` exposes a read-only `has_pending_migrations(conn)` helper (verifying `tasks` exists and every `{p.stem for p in get_available_migrations()}` is in `schema_migrations`) and updates `run_migrations()` to re-check applied versions inside the active transaction with `INSERT OR IGNORE INTO schema_migrations`. `dashboard/db.py:init_db()` calls `has_pending_migrations()` inside its existing `get_db_conn()` check, preserving the read-only fast path on up-to-date DBs while applying `migrations/0002_board_quality_mode.sql` safely under concurrent process startup.
*   **REST API & CLI:** Expose `quality_mode` (`"default"` | `"thorough"`) on `/api/plugins/zerofactory/boards` (`GET`, `POST` with additive top-level `"quality_mode"` field) and `/api/plugins/zerofactory/boards/{slug}` (`GET`, `PATCH`, `PUT`), plus `--quality-mode` on `hermes zerofactory board create` / `update` and a `QUALITY` column on `board list`.
*   **Dashboard UI & Docs:** Add a `Quality Mode` selector to board create/edit modals, a `THOROUGH` badge to `BoardSelector.jsx`, updated sync descriptions in `SetupBanners.jsx` and `SettingsModal.jsx`, and synchronize all three documentation surfaces (`docs/`, `README.md`, `InstructionsView.jsx` + rebuilt `dashboard/dist/`).

## Alternatives Considered

### Alternative A: Three-Tier `fast` / `balanced` / `thorough` Mode (with `zf-goldfish` Skip)

*   **Pros:** Gives users an explicit low-rigor option to reduce turns, review rounds, and spec-audit overhead on low-risk prototypes.
*   **Cons:** Splits the EGM triage contract (requiring conditional routing in `dispatcher/reaper.py` and conditional prompts in `dispatcher/worker_spawner.py` to skip `zf-goldfish`), adds a third state across UI/CLI/docs, and weakens spec auditing on EGM boards.
*   **Reason for Rejection:** Users who want faster runs can use standard (non-EGM) triage or configure lower reasoning effort in base Hermes. A two-option `default` / `thorough` switch covers the accuracy-vs-latency trade-off without conditional routing that weakens EGM spec audits.

### Alternative B: Capping `thorough` Mode at `--reasoning xhigh`

*   **Pros:** Extracts maximum reasoning depth automatically on models and inference servers that support `xhigh` (such as Qwen4-35B-A3B-NVFP4 on local vLLM/SGLang).
*   **Cons:** Providers and OpenAI-compatible proxies that do not support `reasoning_effort: "xhigh"` reject requests with HTTP 400 errors, causing `thorough` mode to fail by default on those endpoints.
*   **Reason for Rejection:** `high` is broadly supported across reasoning endpoints. Treating `high` as a floor (bumping `minimal`/`low`/`medium`/unset up to `high`, respecting disabled reasoning, and preserving user-configured `xhigh`/`max`/`ultra` from `~/.hermes/config.yaml`) avoids `xhigh` HTTP 400 failures while letting `xhigh` users keep `xhigh`.

### Alternative C: Zero Factory Built-In Model Preset Catalog

*   **Pros:** Could bundle built-in sampling presets (for example, `temperature`, `top_p`, `top_k`, `preserve_thinking`) for popular local and hosted models.
*   **Cons:** Duplicates Hermes's native `providers.<name>.extra_body` and `model` config schema, goes stale as models and inference servers change field shapes (top-level vs. `chat_template_kwargs`), and creates conflicting sources of truth between `hermes model` and Zero Factory.
*   **Reason for Rejection:** Hermes already owns model, provider, and `extra_body` configuration; selective one-way sync from `~/.hermes/config.yaml` into `zf-*/config.yaml` lets users tune any model using native Hermes config.

### Alternative D: Mutating `~/.hermes/profiles/zf-*/config.yaml` Before Each Worker Spawn

*   **Pros:** Would work without per-run Hermes CLI flags.
*   **Cons:** Concurrent workers dispatched for different boards share the same `~/.hermes/profiles/zf-*` profile directories. Writing `config.yaml` at dispatch time introduces race conditions where a `thorough` board overwrites a `default` board's config mid-startup, and leaves stale overrides on disk if a worker crashes.
*   **Reason for Rejection:** `hermes chat` (`>=0.23.0`) natively supports per-run `--reasoning` and `--max-turns` flags, which are concurrency-safe and leave `config.yaml` untouched at runtime.

### Alternative E: Full-File Overwrite of `zf-*/config.yaml` During `sync-profiles`

*   **Pros:** Simpler implementation — copies the template and injects root `model`/`providers` every time.
*   **Cons:** Erases user-managed profile settings such as `plugins.enabled` (for example, `langfuse`), custom `mcp_servers`, and `toolsets` / `disabled_toolsets` edits on every sync.
*   **Reason for Rejection:** Key-scoped replacement of only root-present `model`, `providers`, and `agent.reasoning_*` keys (plus removing unused `default.temperature`) keeps `setup` and `sync-profiles` safe and idempotent without requiring `--force`.

## Risks & Mitigations

*   **Non-reasoning endpoints rejecting `--reasoning high` (HTTP 400):** Profile templates ship `agent.reasoning_effort: medium`. If a user runs a non-reasoning model without setting `agent.reasoning_effort: none` (or a per-model override) in `~/.hermes/config.yaml` and enables `thorough` mode, Zero Factory will pass `--reasoning high`.
    *   *Mitigation:* Respect `agent.reasoning_overrides` and all disabled forms (`none`, `off`, `disabled`, YAML `false`, dict `enabled: false`); document in `docs/DEBUGGING.md` and `InstructionsView.jsx` that non-reasoning endpoints must set `agent.reasoning_effort: none` (or a per-model override) before enabling `thorough`.
*   **Plaintext credentials inside synced `providers` blocks & non-atomic writes:** `providers.<name>` in `~/.hermes/config.yaml` may hold inline `api_key` or `Authorization` headers; naive `write_text()` creates `0o644` files and can expose half-written YAML to concurrently starting workers.
    *   *Mitigation:* Write `zf-*/config.yaml` atomically via `tempfile.mkstemp` + `os.replace` with `chmod 0o600`; ensure `run_doctor()` never prints raw `providers` contents or values.
*   **Worker / gateway timeouts under `thorough` mode:** Higher reasoning effort plus 25–50% higher turn caps (`150 / 120 / 80 / 45`) can push slow local models closer to `DEFAULT_INACTIVITY_TIMEOUT_SECONDS` (900s), `DEFAULT_TASK_TIMEOUT_SECONDS` (3600s), or `zf-goldfish`'s `gateway_timeout` (1800s).
    *   *Mitigation:* Keep global timeout defaults unchanged for `default` boards, isolate background idle scans to the `default` budget, and document tuning `task_timeout_seconds` / `inactivity_timeout_seconds` in `docs/DEBUGGING.md` for slow local models in `thorough` mode.
*   **Concurrent SQLite upgrade race on existing installations:** Dashboard API, dispatcher loop, cron scripts, and CLI invocations can hit `init_db()` simultaneously on first run after upgrade.
    *   *Mitigation:* Make `run_migrations()` re-check applied migrations inside the transaction and use `INSERT OR IGNORE INTO schema_migrations`, paired with existing `busy_timeout=15000` and duplicate-column tolerance.
*   **Per-role model customization overwritten on sync & YAML comment stripping:** Running `setup` / `sync-profiles` replaces `model`, `providers`, and `agent.reasoning_*` with root `~/.hermes/config.yaml` values, and `yaml.dump(..., sort_keys=False)` strips hand-written YAML comments.
    *   *Mitigation:* Sync is strictly explicit (never automatic on `register()` or dispatch), and CLI help / UI banners clearly explain which keys sync updates vs. preserves.
*   **Missing PyYAML or malformed YAML files:** `profile_manager.py` treats `yaml` as optional, and user-edited `config.yaml` files can contain syntax errors.
    *   *Mitigation:* If PyYAML is unavailable or a config file fails to parse, log a warning and skip LLM config sync (or return `None` from profile reasoning lookup so no `--reasoning` flag is injected) without crashing setup or dispatch.

## Non-Functional Requirements

*   **Security & Privacy:** Root-to-profile sync reads only `~/.hermes/config.yaml` (`model`, `providers`, `agent.reasoning_*`), never reads `~/.hermes/.env`, never writes back to `~/.hermes/config.yaml`, sets `0o600` permissions on written `zf-*/config.yaml` files, and never logs provider secrets.
*   **Performance & Latency:**
    *   `dashboard/db.py:init_db()` retains a read-only `schema_migrations` lookup (`has_pending_migrations()`) on up-to-date databases, avoiding write transactions on repeated CLI calls while ensuring pending migrations run once per upgrade.
    *   `check_setup_status()` performs zero YAML parsing, keeping dashboard polling fast.
    *   `thorough` mode increases latency and token usage (reasoning floor `high`, 25–50% higher turn caps depending on role, and up to 3 PR review rounds); keeping `default` as the board default and capping background idle scans at `default` budget prevents unintended token increases on existing installations.
*   **Rollout & Rollback:**
    *   Backward compatible: existing boards automatically receive `quality_mode = 'default'` via `0002_board_quality_mode.sql`, leaving current CLI invocations and pipeline behavior unchanged.
    *   Rollback: switching any board back to `default` stops passing `--reasoning` and `--max-turns` and restores `max_review_rounds = 2` starting on the next worker spawn (in-flight workers finish with their launch flags), with no profile re-sync required.

## Additional Resources

*   [ARCHITECTURE.md](../ARCHITECTURE.md) — Profile isolation, memory, cron, and precommit architecture
*   [FLOWS.md](../FLOWS.md) — Task lifecycle, PR review loop, and profile configuration overview
*   [DEBUGGING.md](../DEBUGGING.md) — Incident triage, timeouts, and preflight diagnostics
*   [profile_manager.py](../../profile_manager.py) — Current `zf-*` profile provisioning and `doctor` diagnostics

## Future Improvements

*   **Per-task quality override:** If users later need to run a single high-risk task on a `default` board with `thorough` rigor (for example via a task tag or `--quality-mode` flag), the `dispatcher/config.py` policy resolver can accept an optional task-level override above `boards.quality_mode`.
*   **Dashboard latency vs. approval metrics view:** Once session metadata records `quality_mode`, a future analytics panel can compare average task duration and first-pass PR approval rate between `default` and `thorough` boards.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

Work is partitioned into five incremental phases; each phase leaves the repository buildable and passing its targeted tests before moving to the next.

### Phase 1: Schema Migration & Quality Policy Core

#### 1. `migrations/0002_board_quality_mode.sql` (Create)

*   **Type / Scope:** SQLite Schema Migration
*   **Proposed Changes:** Add `ALTER TABLE boards ADD COLUMN quality_mode TEXT NOT NULL DEFAULT 'default';`.

#### 2. `migrations/runner.py` & `dashboard/db.py` (Modify)

*   **Type / Scope:** Migration Runner & DB Initialization
*   **Proposed Changes:**
    *   In `migrations/runner.py`:
        *   Add `has_pending_migrations(conn: sqlite3.Connection) -> bool`: performs read-only `SELECT` checks verifying the `tasks` table exists, `schema_migrations` exists, and `{p.stem for p in get_available_migrations()}.issubset(applied_versions)`. Returns `True` if any check fails or any migration is unapplied; `False` otherwise.
        *   Update `run_migrations()` so it re-checks applied migration versions inside the existing transaction context (do not emit a nested `BEGIN IMMEDIATE`, because `dashboard/db.py:221` wraps `run_migrations(conn)` in `with conn:`) and records applied versions using `INSERT OR IGNORE INTO schema_migrations (version, applied_at) VALUES (?, ?)`.
    *   In `dashboard/db.py`:
        *   In `init_db()` (`if not force and db_path.exists():`), call `from migrations.runner import has_pending_migrations` inside `with get_db_conn() as check_conn:` (preserving test mock delegation on `get_db_conn`). Return early and cache `db_path` in `_DB_INITIALIZED_PATHS` only when `not has_pending_migrations(check_conn)`; otherwise fall through to `run_migrations(conn)`.

#### 3. `paths.py` & `dispatcher/config.py` (Modify)

*   **Type / Scope:** Shared Quality Mode Enum & Dispatch Policy Helpers
*   **Proposed Changes:**
    *   In `paths.py`: Add `DEFAULT_QUALITY_MODE = "default"`, `VALID_QUALITY_MODES = ("default", "thorough")`, and `normalize_quality_mode(value: Any) -> str` (strips/lowercases string values; falls back to `"default"` for `None` or unrecognized values).
    *   In `dispatcher/config.py`:
        *   Add `THOROUGH_MAX_TURNS = {"zf-orchestrator": 150, "zf-builder": 120, "zf-reviewer": 80, "zf-goldfish": 45}` and `QUALITY_MODE_REVIEW_ROUNDS = {"default": 2, "thorough": 3}`.
        *   Add `get_board_quality_mode(conn_or_cursor: Any, board_slug: str | None) -> str`: runs an isolated `SELECT quality_mode FROM boards WHERE slug = ?` wrapped in `try/except sqlite3.OperationalError`, returning `normalize_quality_mode(row[0])` or `"default"` when missing/unavailable.
        *   Add `resolve_max_review_rounds(quality_mode: Any) -> int`: checks `os.environ.get("ZEROFACTORY_MAX_REVIEW_ROUNDS")`; if parseable as an integer `>= 1`, returns it (ignoring blank, non-integer, or `<= 0` values — do not clamp `0` to `1`); otherwise returns `QUALITY_MODE_REVIEW_ROUNDS[normalize_quality_mode(quality_mode)]`.
        *   Add `resolve_worker_max_turns(quality_mode: Any, role: str, profile_max_turns: Any = None) -> int | None`: returns `None` for `"default"` or unknown roles (after `.strip().lower()`); for `"thorough"`, looks up `target = THOROUGH_MAX_TURNS[role]`, returns `None` if `profile_max_turns` is an integer `>= target` (floor semantics — never downgrades higher user config), otherwise returns `target`.
        *   Add `resolve_worker_reasoning_override(quality_mode: Any, profile_cfg: dict[str, Any] | None) -> str | None`: returns `None` for `"default"`. For `"thorough"`, extracts active model ID (`profile_cfg.get("model", {}).get("default")`), checks exact-key `agent.reasoning_overrides.get(model_default)` first and falls back to `agent.reasoning_effort`. Treats `False`, `"none"`, `"off"`, `"disabled"` (case-insensitive), dict `enabled is False`, or dict `effort` in the disabled set as disabled (`None`). Returns `"high"` **only** when the effective value is in `{None, "", "minimal", "low", "medium"}` (or dict `{"enabled": True}` with omitted/below-high `effort`). Returns `None` for `"high"`, `"xhigh"`, `"max"`, `"ultra"`, and any unrecognized value.

*   **Phase 1 Checkpoint:** Run `python3 -m pytest tests/unit/test_migrations.py tests/unit/dashboard/test_db_helpers.py tests/unit/test_paths.py -q` plus new unit tests for `dispatcher/config.py` policy helpers.

---

### Phase 2: Profile Templates, Selective Root Config Sync & Doctor Diagnostics

#### 4. `templates/zf-orchestrator/config.yaml`, `templates/zf-builder/config.yaml`, `templates/zf-reviewer/config.yaml`, `templates/zf-goldfish/config.yaml`, `templates/zf-reviewer/SOUL.md` (Modify)

*   **Type / Scope:** Profile Templates & Reviewer System Prompt
*   **Proposed Changes:**
    *   Remove the unused `default:\n  temperature: 0.0` (and `0.1` in `zf-builder`) block from all four `config.yaml` templates.
    *   Update `templates/zf-reviewer/SOUL.md` (lines 12–29) from hardcoded `"2-Round Capped Review Loop"` / `"hard 2-round cap per PR"` to capped review protocol wording aligned with the task prompt's `Review Round: Round X of Y` header (`2` rounds in `default`, `3` rounds in `thorough`).

#### 5. `profile_manager.py` (Modify)

*   **Type / Scope:** Profile Provisioning, Selective One-Way Sync & Preflight Diagnostics
*   **Proposed Changes:**
    *   Replace `get_root_model_config()` with `get_root_llm_config() -> dict[str, Any]` (updating any in-repo callers/tests directly; no dead shim). Returns a dict containing only the keys explicitly present in `get_hermes_home() / "config.yaml"`:
        *   `"model"`: dict (if `isinstance(data.get("model"), dict)`)
        *   `"providers"`: dict (if `"providers" in data and isinstance(data.get("providers"), dict)`, preserving empty `{}`)
        *   `"agent"`: dict containing `"reasoning_effort"` and/or `"reasoning_overrides"` when explicitly present in root `agent`.
        Returns `{}` if PyYAML is unavailable, the file is missing, or YAML parsing fails (logging a warning on parse failure).
    *   Add `_write_yaml_atomic_0600(path: Path, data: dict[str, Any]) -> None`: writes via `tempfile.mkstemp(dir=path.parent)` + `os.chmod(tmp, 0o600)` + `os.replace(tmp, path)`.
    *   Add `_sync_profile_llm_config(config_dst: Path, root_llm: dict[str, Any]) -> bool`: loads `config_dst`, applies root-present `model`, `providers` (checked by key presence `"providers" in root_llm`), and `agent.reasoning_effort` / `agent.reasoning_overrides` without modifying profile-owned keys (`description`, `toolsets`, `agent.max_turns`, `agent.disabled_toolsets`, `plugins`, `mcp_servers`, `onboarding`), deletes `default.temperature` (and empty `default`), and returns `True` only when the serialized config changed (writing via `_write_yaml_atomic_0600`), or `False` without rewriting disk when unchanged.
    *   In `ensure_zf_profiles()`: call `_sync_profile_llm_config(config_dst, root_llm)` unconditionally whenever `config_dst.exists()` (including when `root_llm == {}` so `default.temperature` is removed and during `hermes zerofactory setup` where `update_prompts=False`), and include `config_synced` in `elif force or update_prompts or config_synced:` so `res["updated"]` reflects synced profiles.
    *   Add `read_profile_config(role: str) -> dict[str, Any]`: reads `get_hermes_home() / "profiles" / role / "config.yaml"` once via `yaml.safe_load`, returning `{}` on missing file, missing PyYAML, or malformed YAML (logging a warning).
    *   Keep `check_setup_status()` unchanged (zero YAML parsing on dashboard polling).
    *   In `run_doctor()`: add a dedicated check (`id: "profile_llm_config"`, `label: "Profile LLM config sync"`) that inspects each existing `zf-*/config.yaml` against root-present `model`, `providers`, `agent.reasoning_effort`, `agent.reasoning_overrides`, and unused `default.temperature`. Emit `status: "warn"` listing only drifted profile names and key categories (never raw provider values/secrets) with hint `"Run 'hermes zerofactory sync-profiles' to sync root LLM settings."`, or `status: "ok"` when aligned.

*   **Phase 2 Checkpoint:** Run `python3 -m pytest tests/unit/test_profile_manager.py tests/unit/test_doctor.py -q`.

---

### Phase 3: Dispatcher Single-Pass Resolution, Spawning, Review Cap & Observability

#### 6. `dispatcher/worker_spawner.py` (Modify)

*   **Type / Scope:** Worker Subprocess Spawning & Reviewer Prompt
*   **Proposed Changes:**
    *   Add optional keyword parameters to `spawn_agent_worker(...)`: `quality_mode: str | None = None`, `reasoning_override: str | None = None`, `max_turns_override: int | None = None` (preserving the existing `(pid, session_id)` 2-tuple return type).
    *   When `quality_mode is None`, resolve `quality_mode = get_board_quality_mode(conn, board_slug)` using an isolated query (do **not** merge into the existing `SELECT automerge FROM boards` query at line 207) and resolve `reasoning_override` and `max_turns_override` via `read_profile_config(assignee)` + `dispatcher/config.py` helpers.
    *   Replace `int(os.environ.get("ZEROFACTORY_MAX_REVIEW_ROUNDS", "2"))` (line 266) with `resolve_max_review_rounds(quality_mode)`.
    *   Update line 324's reviewer prompt from `"routes Round 1 back to the builder..."` to `"routes rounds prior to Round {max_review_rounds} back to the builder and escalates Round {max_review_rounds} to Human blocked"`.
    *   Build the Hermes command with subcommand flags placed after `"chat"`:
        `hermes -p <assignee> [--yolo --accept-hooks] --cli chat [--reasoning <reasoning_override>] [--max-turns <max_turns_override>] -q <prompt>`.
        In `default` mode, omit both flags so existing invocations remain unchanged.
    *   Append `quality_mode={quality_mode} reasoning={reasoning_override or 'inherit'} max_turns={max_turns_override or 'default'}` to `steps.end("ok", ...)` at line 860 (the `StepTracker` completion log).

#### 7. `dispatcher/scheduler.py` (Modify)

*   **Type / Scope:** Single-Pass Dispatch Resolution, Review Cap & Session Observability
*   **Proposed Changes:**
    *   In `run_dispatch_cycle()` (step 2): fetch board `quality_mode` via `get_board_quality_mode(cursor, board_slug)` (isolated fallback safe for minimal DBs), read `profile_cfg = read_profile_config(assignee)` once, compute `reasoning_override` and `max_turns_override`, and pass all three as kwargs to `spawn_agent_worker(...)`.
    *   Record `"quality_mode": quality_mode`, `"reasoning_override": reasoning_override`, and `"max_turns_override": max_turns_override` on `meta["sessions"][-1]` (lines 430–439).
    *   Append `, Mode: {quality_mode}, Reasoning: {reasoning_override or 'inherit'}, MaxTurns: {max_turns_override or 'default'}` to the `details` text inserted into `task_activity` (`action='start'`, line 462).
    *   In `_poll_pr_and_route_review()` (line 1451): replace `int(os.environ.get("ZEROFACTORY_MAX_REVIEW_ROUNDS", "2"))` with `resolve_max_review_rounds(get_board_quality_mode(cursor, board_slug))`.

*   **Phase 3 Checkpoint:** Run `python3 -m pytest tests/unit/dispatcher/test_worker_spawner.py tests/unit/dispatcher/test_review_cap.py tests/unit/dispatcher/test_scanner.py tests/unit/dispatcher/test_scheduler.py -q`.

---

### Phase 4: REST API & CLI

#### 8. `dashboard/models.py` (Modify)

*   **Type / Scope:** Pydantic API Request Models
*   **Proposed Changes:**
    *   Import `Literal` from `typing`.
    *   Add `quality_mode: Literal["default", "thorough"] | None = Field(default="default", description="Per-board quality mode ('default' or 'thorough')")` to `BoardCreate`.
    *   Add `quality_mode: Literal["default", "thorough"] | None = Field(default=None, description="Per-board quality mode ('default' or 'thorough')")` to `BoardUpdate`.

#### 9. `dashboard/routes/boards.py` (Modify)

*   **Type / Scope:** FastAPI Board CRUD Endpoints (`/api/plugins/zerofactory/boards`, `/api/plugins/zerofactory/boards/{slug}`)
*   **Proposed Changes:**
    *   In `create_board()` (`POST /boards`): normalize `quality_mode = normalize_quality_mode(req.quality_mode)` (so explicit `None` becomes `"default"`), persist in `INSERT INTO boards`, and return `"quality_mode": quality_mode` as a top-level field on the existing flat response (`{"ok": True, "slug": slug, "quality_mode": quality_mode, ...}`).
    *   In `update_board()` (`PATCH` / `PUT /boards/{slug}`): when `req.quality_mode is not None`, update `quality_mode = ?` with `normalize_quality_mode(req.quality_mode)` (treating explicit JSON `null` as a no-op, matching existing optional fields).
    *   In `list_boards()` (`GET /boards`), `get_board()` (`GET /boards/{slug}`), and `update_board()` response: normalize and include `"quality_mode"` (defaulting to `"default"` on legacy rows).

#### 10. `__init__.py` (Modify)

*   **Type / Scope:** `hermes zerofactory` CLI
*   **Proposed Changes:**
    *   Add `--quality-mode` (`choices=["default", "thorough"]`, default `"default"` on `board create`, `None` on `board update`) and pass it to `BoardCreate` / `BoardUpdate`.
    *   Add a `QUALITY` column (width 10) to `hermes zerofactory board list` output (`SLUG`, `TASKS`, `RUNNING`, `MAX RUN`, `QUALITY`, `GIT URL`).
    *   Update `sync-profiles` help text (line 347) and stdout (line 1013) to state that it refreshes `SOUL.md` prompts and selectively syncs root `model`, `providers`, and `agent.reasoning_*` settings without overwriting profile plugins, MCP servers, or toolsets (`--force` resets full `config.yaml` from templates).

*   **Phase 4 Checkpoint:** Run `python3 -m pytest tests/unit/dashboard/test_models.py tests/integration/test_boards_api.py tests/e2e/test_cli_lifecycle.py -q`.

---

### Phase 5: Dashboard UI, Documentation Sync & Verification

#### 11. `dashboard/src/App.jsx`, `dashboard/src/modals/NewBoardModal.jsx`, `dashboard/src/modals/EditBoardModal.jsx`, `dashboard/src/components/BoardSelector.jsx`, `dashboard/src/components/SetupBanners.jsx`, `dashboard/src/modals/SettingsModal.jsx` (Modify)

*   **Type / Scope:** Dashboard React UI
*   **Proposed Changes:**
    *   `App.jsx`: Wire `quality_mode: "default"` across all three `newBoardForm` init/reset sites (`useState` line 142, `handleOpenNewBoardModal` line 207, post-submit reset line 1606) and submit payload (line 1587), plus `editBoardForm` init/load/submit (lines 158, 1667, 1709).
    *   `NewBoardModal.jsx` & `EditBoardModal.jsx`: Add a `Quality Mode` `<select>` (`Default` / `Thorough`) with helper text stating that `Thorough` applies a `high` reasoning floor (respecting `none` and preserving `high`/`xhigh`/`max`/`ultra`), increases turn floors (`150/120/80/45`), and raises PR review rounds to 3.
    *   `BoardSelector.jsx`: Render a compact `THOROUGH` pill when `quality_mode === "thorough"` in both the selector trigger button (alongside `automerge`, line 173) and each dropdown board row (alongside `b.automerge`, line 375).
    *   `SetupBanners.jsx` (line 200) & `SettingsModal.jsx` (line 348): Update sync copy so it accurately states that profile sync refreshes `SOUL.md` prompts and syncs root `model`/`providers`/reasoning settings while preserving profile plugins, MCP servers, toolsets, and `.env`.

#### 12. `docs/ARCHITECTURE.md`, `docs/FLOWS.md`, `docs/DEBUGGING.md`, `README.md`, `dashboard/src/views/InstructionsView.jsx`, `dashboard/dist/index.js`, `dashboard/dist/style.css` (Modify)

*   **Type / Scope:** Mandatory Three-Surface Documentation Sync & Built UI Bundle
*   **Proposed Changes:**
    *   `docs/ARCHITECTURE.md`: Document selective one-way root-to-profile LLM config sync (`model`, `providers`/`extra_body`, `agent.reasoning_*`, atomic `0o600`), `run_doctor()` drift check, and per-board `quality_mode` (`default` | `thorough`) via per-run `--reasoning` / `--max-turns` flags.
    *   `docs/FLOWS.md`: Remove references to unused `temp 0.0` / `0.1` on profiles; document `quality_mode` effects on review rounds (`2` vs. `3`), turn floors, and reasoning floor rules.
    *   `docs/DEBUGGING.md`: Document troubleshooting `thorough` mode timeouts on slow local models, resolving `doctor` `profile_llm_config` drift warnings via `sync-profiles`, and setting `agent.reasoning_effort: none` for non-reasoning endpoints.
    *   `README.md`: Document board `quality_mode` (`--quality-mode thorough`) and custom local model tuning via base `~/.hermes/config.yaml` + `hermes zerofactory sync-profiles`.
    *   `dashboard/src/views/InstructionsView.jsx`: Add user-facing guidance covering base Hermes model/`extra_body` sync and per-board `Default` vs. `Thorough` quality mode.
    *   Run `npm run build` to regenerate `dashboard/dist/index.js` and `dashboard/dist/style.css` (ensuring any new Tailwind classes pass `tests/unit/dashboard/test_dashboard_css.py`).

#### 13. Hermetic Unit, Integration & E2E Tests (Modify)

*   **Type / Scope:** Automated Test Coverage
*   **Proposed Changes:**
    *   `tests/unit/test_paths.py` & `tests/unit/dispatcher/test_config.py` (or `tests/unit/test_settings.py`): Test `normalize_quality_mode`, `get_board_quality_mode` (including minimal-DB `OperationalError` fallback), `resolve_max_review_rounds` (env integer `>= 1`, empty/non-int/`0`/`-1` fallback to board policy), `resolve_worker_max_turns` (`default` -> `None`, `thorough` floor when profile `agent.max_turns` is lower vs. higher, unknown role -> `None`), and `resolve_worker_reasoning_override` (`default`, `thorough` with `None`/`""`/`"minimal"`/`"low"`/`"medium"`, `"none"`/`"off"`/`"disabled"`/`False`, `{"enabled": False}`, `{"enabled": True}`, `{"enabled": True, "effort": "xhigh"}`, `"high"`/`"xhigh"`/`"max"`/`"ultra"`/unknown tier, and exact-key `agent.reasoning_overrides` precedence).
    *   `tests/unit/test_profile_manager.py`: Test selective sync on both `setup` (`update_prompts=False`) and `sync-profiles` (`update_prompts=True`): copies `model`, `providers` (including `extra_body` and empty `providers: {}`), `agent.reasoning_effort`, and `agent.reasoning_overrides`; removes `default.temperature` even when root config is absent; preserves `plugins.enabled`, `mcp_servers`, `toolsets`, and `agent.max_turns`; enforces `0o600` file mode and idempotent no-rewrite `False` return when unchanged; updates `res["updated"]` when config changes; handles missing PyYAML and malformed YAML without raising; tests `read_profile_config()` edge cases.
    *   `tests/unit/test_doctor.py`: Verify `profile_llm_config` `warn` check on unused `default.temperature` or drifted root-present `model`/`providers`/`agent.reasoning_*`, verify no raw provider secrets appear in output, and verify `ok` after `sync-profiles`.
    *   `tests/unit/test_migrations.py` & `tests/unit/dashboard/test_db_helpers.py`: Verify `has_pending_migrations()`, verify `init_db()` (with `_DB_INITIALIZED_PATHS` cleared) applies `0002_board_quality_mode.sql` on a pre-existing `0001` DB containing `tasks`, retains the fast read-only path when up to date, and verify concurrent/repeated `run_migrations()` calls do not raise `IntegrityError`.
    *   `tests/unit/dispatcher/test_worker_spawner.py`: Verify `default` board omits `--reasoning` / `--max-turns`; `thorough` board passes `--reasoning high` and elevated `--max-turns` after `"chat"` without mutating `config.yaml`; `thorough` with disabled or `xhigh` profile omits `--reasoning` while passing `--max-turns`; concurrent `thorough` + `default` spawns emit distinct CLI args; minimal DB lacking `quality_mode` falls back to `"default"` without breaking `automerge`; `thorough` reviewer prompt states `Round X of 3` and dynamic prior-rounds routing.
    *   `tests/unit/dispatcher/test_scheduler.py` & `tests/unit/dispatcher/test_review_cap.py`: Verify single-pass resolution persists `quality_mode`, `reasoning_override`, and `max_turns_override` on `meta["sessions"][-1]` and appends mode details to `task_activity.details`; verify PR review cap enforces 2 rounds on `default` and 3 rounds on `thorough` (with `ZEROFACTORY_MAX_REVIEW_ROUNDS` override).
    *   `tests/unit/dispatcher/test_scanner.py`: Verify idle scans omit `--reasoning` and `--max-turns` even when the board is set to `thorough`.
    *   `tests/unit/dashboard/test_models.py`, `tests/integration/test_boards_api.py`, `tests/unit/dashboard/test_dashboard_css.py`, & `tests/e2e/test_cli_lifecycle.py`: Verify Pydantic validation (rejecting invalid values like `"fast"`), `POST` top-level `quality_mode`, `PATCH`/`PUT` updates and `null` no-op, CSS bundle coverage, and CLI `board create --quality-mode thorough`, `board update --quality-mode default`, and `board list` `QUALITY` column.

### Verification Plan

*   **Compilation/Build:** `npm run build` (produces `dashboard/dist/index.js` and `dashboard/dist/style.css` with zero warnings/errors) and `python3 -m compileall -q .`.
*   **Static Analysis & Linting:** `ruff check .` and `ruff format --check .`.
*   **Unit Tests:** `python3 -m pytest tests/unit/ -q`.
*   **Integration Tests:** `python3 -m pytest tests/integration/ -q`.
*   **E2E Tests:** `python3 -m pytest tests/e2e/ -q`.
*   **Full Deterministic Gate:** `.zerofactory/precommit.sh` exits `0`.
*   **Post-Rollout Smoke Checks:**
    *   Run `hermes zerofactory sync-profiles` against a root `~/.hermes/config.yaml` containing `providers.<name>.extra_body` and verify all four `~/.hermes/profiles/zf-*/config.yaml` files contain matching `model`/`providers`, `0o600` permissions, and no `default.temperature` key.
    *   Run one end-to-end task each on a `thorough` board with a `reasoning_effort: none` endpoint and a custom local `xhigh` endpoint, confirming both complete without HTTP 400 reasoning errors and record `quality_mode="thorough"`, `reasoning_override=None`, and expected `max_turns_override` in `tasks.metadata.sessions`.

--------------------------------------------------------------------------------

<!-- Provenance: Indicates initial structural drafting via EGM. -->

*Drafted with EGM*

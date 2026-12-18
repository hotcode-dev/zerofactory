# Zero Factory 24/7 Idle-Scanner Guardrails and OpenWiki Prompt Bounds

*   **Author:** ntsd
*   **Status:** Proposed
*   **Date:** 2026-12-18

--------------------------------------------------------------------------------

## Overview

In the target 24/7 local-model deployment (`qwen4-35b-a3b`, `Qwen3.8-27B-NVFP4`), Zero Factory runs continuously across four isolated Hermes profiles (`zf-orchestrator`, `zf-goldfish`, `zf-builder`, `zf-reviewer`). This design reduces wasted local GPU compute and removes prompt contradictions across two high-volume autonomous workflows—idle repository scanning and OpenWiki documentation sync—while keeping 24/7 operation intact.

## The Problem

14-day production telemetry from `~/.hermes/zerofactory.db` and `~/.hermes/profiles/zf-*/state.db`, cross-checked against an external session-analytics prompt-maturity audit, exposes two operational drains:

1.  **Idle-scanner compute waste (83% of all Zero Factory token volume):** Over 14 days, `zf-orchestrator` consumed 895.8M total tokens (223.7M input + 672.1M cache read), of which `idle_scanner` alone accounted for 856.8M tokens across 1,588 runs while creating only 23 tasks total (~69 runs and ~37M tokens per created task). Because idle-scan cooldowns live only in memory, scanners inherit `max_turns: 120` with no wall-clock timeout, no remote HEAD-change check or no-op backoff exists, and multiple idle boards can spawn scanners simultaneously, the factory repeatedly scans unchanged repositories at full turn budgets.
2.  **Unbounded and contradictory OpenWiki and builder prompts (43% of all builder token volume in 2 runs):** Two OpenWiki sync sessions consumed 47.4M tokens (31.3M and 16.1M) out of 111.3M total `zf-builder` tokens across 50 sessions. The OpenWiki task prompt tells `zf-builder` to run `git add` and `git commit` directly on the default branch—contradicting the builder prompt and `SOUL.md` (the profile system prompt loaded ahead of each user message)—tags the docs-only task with `automerge` (injecting instructions to write unit and integration tests for documentation edits), and runs unbounded inside a 90-turn builder session. Separately, the default builder prompt omits `./.zerofactory/precommit.sh` when present, and `worker_spawner.py` defines `automerge_builder_block` twice.

## Goals

*   **Cut idle-scanner token burn on quiet boards by at least 80%** while preserving 24/7 autonomous discovery when new commits land or after a bounded periodic sweep window (up to 24 hours).
*   **Bring `idle_scanner` to parity with Scheduled PO Ideation (the autonomous product-owner proposal cron)** in [dispatcher/scanner.py](../../dispatcher/scanner.py): durable SQLite KV state across restarts, composite remote HEAD-SHA reset, capped exponential no-op backoff, `--max-turns 25`, 600-second wall-clock timeout, outcome classification, and a global 1-scanner concurrency cap.
*   **Make scanner exit and scope boundaries explicit** by injecting the board's remaining `idle_scan_max_todo` slot count and a zero-finding clean-exit rule into the scanner prompt.
*   **Eliminate OpenWiki prompt contradictions and thorough-mode inflation** by removing direct `git add`/`git commit` instructions (relying on the dispatcher to stage worktree changes and auto-commit with the `docs(openwiki): sync` commit subject), pinning docs-only tasks to `default` quality mode, and suppressing test-writing automerge boilerplate on docs-only tasks.
*   **Tighten default builder verification and prompt hygiene** by instructing `zf-builder` to run `./.zerofactory/precommit.sh` when that script exists in the workspace and removing duplicate `automerge_builder_block` assembly in [dispatcher/worker_spawner.py](../../dispatcher/worker_spawner.py).
*   **Keep all documentation surfaces in sync** ([docs/ARCHITECTURE.md](../ARCHITECTURE.md), [docs/FLOWS.md](../FLOWS.md), [README.md](../../README.md), [dashboard/src/views/InstructionsView.jsx](../../dashboard/src/views/InstructionsView.jsx), plus rebuilt dashboard bundles).

## Non-Goals

*   **Reordering `-q` (the Hermes CLI chat query prompt flag) above `Task ID:`:** [dispatcher/worker_spawner.py](../../dispatcher/worker_spawner.py) matches Hermes `session_id` via `sessions.title LIKE '%{task_id}%'`, which would break attribution for `zf-orchestrator` and `zf-goldfish`.
*   **Immediate `startup_orphan_reap` (Hermes `state.db` end-reason for zero-token crashed startups) code changes:** Deferred until Stage 1's global 1-scanner concurrency cap runs in production and any remaining zero-token orphan timestamps are correlated with local logs.
*   **Duplicating `SOUL.md` into `-q` to raise external prompt-maturity grades:** Static role rules remain in `SOUL.md` to avoid bloating Turn 1 context on 27B–35B models.
*   **Hermes core or external telemetry parser changes:** Missing context-pressure telemetry belongs outside Zero Factory.
*   **Replacing OpenWiki's `zf-builder` execution pipeline:** Keep OpenWiki on the standard board/PR/automerge pipeline unless bounded turns and scope prove insufficient.

## Open Questions

None — all architectural questions are resolved (composite HEAD-SHA uses `sync_repo_main` followed by reading `refs/remotes/origin/<default_branch>` with local `HEAD` fallback; OpenWiki sync keeps `zf-builder`'s default 90-turn budget with no hard page cap to avoid truncating claim verification).

## Critical User Journeys (CUJs)

### CUJ 1: Quiet Board in 24/7 Operation (Zero-Token Backoff & Commit Wakeup)

*   **Given**: A board has `scan_on_idle` enabled, no running tasks, and an idle scan recently finished with 0 tasks filed on commit `SHA-A`.
*   **When**: Subsequent 30-second dispatch cycles run while the remote default branch remains at `SHA-A`, and later a PR merges advancing the remote default branch to `SHA-B`.
*   **Then**: The dispatcher throttles git sync probes to at most once per `base_cooldown`, skips spawning `zf-orchestrator` during the exponential backoff window (`base_cooldown * 2^noop_streak`, capped at 24h) at zero LLM token cost, persists state across restarts, and resets `noop_streak` to `0` to trigger a bounded scan (`--max-turns 25`, 600s timeout) as soon as `SHA-B` is detected (or once the 24h sweep cap elapses).

### CUJ 2: Multi-Board Idle Concurrency Protection

*   **Given**: Three boards become idle during the same dispatch tick.
*   **When**: The scheduler evaluates idle scanning across all three boards.
*   **Then**: At most one `idle_scanner` `zf-orchestrator` process runs globally at a time; the remaining boards wait for the next tick after the active scanner finishes or times out, preventing simultaneous local LLM and `state.db` contention.

### CUJ 3: Contradiction-Free OpenWiki Docs Sync

*   **Given**: Merged commits on a board's default branch trigger [scripts/zf_openwiki_gate.py](../../scripts/zf_openwiki_gate.py) to create an OpenWiki documentation sync task.
*   **When**: `zf-builder` executes the task in an isolated worktree.
*   **Then**: The task runs in `default` quality mode (not `thorough`), instructs `zf-builder` to update affected pages, call `openwiki_finish` (the OpenWiki MCP completion tool), and hand off via the builder prompt's task-completion command (never `git add`/`git commit`). Both builder and reviewer automerge prompts omit unit/integration test requirements, and the dispatcher automatically stages worktree changes and commits with the `docs(openwiki): sync ...` subject so the next gate run recognizes the sync baseline.

### CUJ 4: Default Builder Verification on Repos With and Without Precommit Script

*   **Given**: `zf-builder` is dispatched a standard implementation task (automerge disabled).
*   **When**: The target worktree contains `./.zerofactory/precommit.sh` vs. when it does not.
*   **Then**: When `.zerofactory/precommit.sh` exists, the builder prompt requires running `./.zerofactory/precommit.sh` and exiting 0 before handoff; when it does not exist, the prompt falls back to repository tests, linters, or typechecks without referencing a missing script.

## Technical Plan (Architecture)

The design splits into two stages that reuse existing Zero Factory primitives (`_write_settings_kv`, `sync_repo_main`, `reap_active_scanners`, and `scheduler.py`'s override resolution) without adding new database tables or background daemons.

### Stage 1: Idle-Scanner Guardrails & Unified Wake-Gate

#### 1. Durable Per-Board State (SQLite `settings` KV)

Reuse `_write_settings_kv` and `_load_raw_settings` in [dispatcher/scanner.py](../../dispatcher/scanner.py) to persist five keys per board (matching PO ideation's `po_ideation_last_*_{slug}` status contract):

*   `idle_scan_last_run_at_{slug}` (int epoch seconds): timestamp of the last spawned idle scan (replaces in-memory-only `_last_idle_scan_times` across restarts; the in-memory dict stays synced as a fast cache).
*   `idle_scan_last_sha_{slug}` (str): composite SHA-256 hash of sorted `repo_alias:sha` pairs across all repositories registered on the board, persisted at spawn time when non-empty.
*   `idle_scan_noop_streak_{slug}` (int): consecutive completed idle scans that filed `0` scanner tasks (or failed/timed out). Resets to `0` when a scan files >=1 scanner task or when the composite repository SHA changes.
*   `idle_scan_last_status_{slug}` (str): outcome of the most recent run (`filed | no_finding | failed | timed_out`), displayed in the dashboard Cron modal alongside PO Ideation.
*   `idle_scan_last_error_{slug}` (str): short tail/timeout message from the most recent failed or timed-out run, displayed in the dashboard Cron modal.

Align default drift in the safe opt-in direction by setting `DEFAULT_SCAN_ON_IDLE = False` in [settings.py](../../settings.py) so `get_scanner_cron_config` and [settings.py](../../settings.py) agree without silently enabling idle scanning on unconfigured boards. Keep operational bounds (`IDLE_SCAN_MAX_BACKOFF_SECONDS = 86400`, `IDLE_SCAN_MAX_TURNS = 25`, `IDLE_SCAN_TIMEOUT_SECONDS = 600`) in [dispatcher/config.py](../../dispatcher/config.py) alongside the existing `PO_IDEATION_*` constants.

#### 2. Zero-Token Idle-Scanner Wake-Gate & Throttled Composite SHA Check

Add a read-only wake-gate in [dispatcher/scanner.py](../../dispatcher/scanner.py) called by Step 4a (the idle-scanner scheduling phase) of [dispatcher/scheduler.py](../../dispatcher/scheduler.py):

1.  **Board & toggle gates:** Board enabled, `scan_on_idle` enabled, running tasks below `board_mcr` (per-board max concurrent running tasks), and queued `todo` count below `idle_scan_max_todo`.
2.  **Global concurrency & mutual exclusion gate:** Enforce a **global 1-scanner cap** (`len(active_scanners) >= 1`) and per-board mutual exclusion with Scheduled PO Ideation. Global `max_concurrent_llm_workers` headroom continues to be enforced by the scheduler loop.
3.  **Base cooldown & probe-throttle gate:** Require `(now - last_run_at) >= base_cooldown_seconds`. To avoid running `git fetch` on every 30-second tick during a multi-hour backoff window, also gate SHA probing behind an in-memory `_last_idle_sha_check_times[slug]` timestamp throttled to `base_cooldown_seconds`.
4.  **Composite SHA & exponential backoff gate:**
    *   Resolve all local repository paths for the board via existing worktree helpers.
    *   Unless `ZEROFACTORY_SKIP_GIT` is set, run `sync_repo_main` ([dispatcher/git_ops.py](../../dispatcher/git_ops.py)) on each repo and read `git rev-parse refs/remotes/origin/<default_branch>` (falling back to local `HEAD` if no remote ref exists, so dirty or non-default local checkouts still observe remote merges). Hash the sorted `alias:sha` entries.
    *   If `composite_sha` is non-empty and differs from `last_sha`, allow spawn immediately (and reset `noop_streak = 0` at spawn time).
    *   Otherwise (unchanged SHA, empty SHA, or probe throttled), compute `effective_cooldown = min(base_cooldown_seconds * (2 ** noop_streak), IDLE_SCAN_MAX_BACKOFF_SECONDS)` (capped at 24h) and allow spawn only if `(now - last_run_at) >= effective_cooldown`.

```mermaid
flowchart TD
    A["Scheduler Tick (Idle Board)"] --> B{"Enabled, todo < max_todo, active_scanners == 0?"}
    B -- "No" --> S1["Skip (0 tokens)"]
    B -- "Yes" --> C{"now - last_run_at >= base_cooldown?"}
    C -- "No" --> S2["Skip (base cooldown)"]
    C -- "Yes" --> P{"now - last_probe_at >= base_cooldown?"}
    P -- "No" --> G{"now - last_run_at >= min(base * 2^streak, 24h)?"}
    P -- "Yes" --> D["sync_repo_main + rev-parse origin/default -> composite_sha"]
    D --> E{"composite_sha non-empty and != last_sha?"}
    E -- "Yes" --> F["Reset noop_streak = 0"]
    E -- "No" --> G
    G -- "No" --> S3["Skip (noop_backoff, 0 tokens)"]
    G -- "Yes" --> H["Spawn zf-orchestrator (--max-turns 25)"]
    F --> H
    H --> I["Unified Reaper (600s timeout cap)"]
    I --> J{"exit 0 and >=1 idle_scanner task filed?"}
    J -- "Yes" --> K["noop_streak = 0"]
    J -- "No" --> L["noop_streak += 1"]
```

#### 3. Bounded Execution, Unified Timeout Reaping & Prompt Contract

*   **Turn cap & duplicate-sync avoidance:** Pass `--max-turns 25` in `spawn_board_scanner` (placed after `--cli chat` and before `-q` per Hermes `>=0.23.0` CLI ordering), and skip `spawn_board_scanner`'s internal `sync_repo_main` when the wake-gate already synced the board on the same tick.
*   **Unified timeout reaping & positive outcome attribution:** Extract a shared parameterized background-worker reap helper inside [dispatcher/scanner.py](../../dispatcher/scanner.py) used by both `scanner_*` and `po_ideation_*` workers, using `pid_file.stat().st_mtime` as the authoritative start timestamp to enforce the 600-second wall-clock timeout. Classify outcomes positively by checking for tasks created on `board_slug` at `>= run_started_at` with `metadata.source == "idle_scanner"` (already stamped by [dashboard/routes/tasks.py](../../dashboard/routes/tasks.py) from `ZEROFACTORY_IDLE_SCAN=1`). Commit the scheduler's SQLite transaction before Step 4 and forward `db_path` so `_write_settings_kv` never self-deadlocks against an uncommitted Steps 1–3 write lock.
*   **Scanner prompt tightening:** Inject the exact remaining slot budget (`max(1, max_todo - todo_on_board)`) and append a zero-finding exit rule: *"File at most `remaining_slots` task(s). If no verified high-signal issue meets the Ponytail bar (the repository's 7-rung anti-overengineering rubric), exit immediately with 0 tasks filed—do not invent low-signal work."*
*   **Dashboard Cron status parity ([dashboard/routes/cron.py](../../dashboard/routes/cron.py) & [dashboard/src/modals/CronModal.jsx](../../dashboard/src/modals/CronModal.jsx)):** Expose `last_status`, `last_error`, `noop_streak`, and `suppression_reason` (computed via `evaluate_idle_scan_wake_gate(..., skip_git_probe=True)` so `GET /api/cron` never runs `git fetch`) on each `zero-factory-improvement-scanner-{slug}` job, and render status pills (`filed`, `no_finding`, `timed_out`, `failed`) in `CronModal.jsx` matching PO Ideation.

### Stage 2: OpenWiki Bounds & Builder Prompt Hygiene

#### 1. Contradiction-Free OpenWiki Sync ([scripts/zf_openwiki_gate.py](../../scripts/zf_openwiki_gate.py))

*   **Remove git commands:** Delete step 4 (`git add openwiki/ AGENTS.md` / `git commit -m ...`) from `create_openwiki_task` and instruct `zf-builder` to hand off via the builder prompt's task-completion command (`hermes zerofactory move <task_id> done`). On handoff, the dispatcher automatically stages untracked and modified files in the worktree and commits them with the task title (`docs(openwiki): sync architecture documentation ...`), preserving the commit-subject baseline check in [scripts/zf_openwiki_gate.py](../../scripts/zf_openwiki_gate.py).
*   **Docs-only metadata:** Attach `metadata={"source": "openwiki_sync", "docs_only": True}` on both the API `TaskCreate` path and the direct SQLite fallback insert (used when the API module is unavailable). Keep `zf-builder`'s default 90-turn budget and do not cap page count, so OpenWiki can finish verifying claims and call `openwiki_finish` without truncating updates.

#### 2. Single-Point Docs-Only Quality-Mode Pin & Builder Verification

*   **Single-point resolution in [dispatcher/scheduler.py](../../dispatcher/scheduler.py):** Extend the existing quality-mode override block to pin `docs_only` tasks to `effective_quality_mode = "default"` (preventing `thorough` quality mode—which raises reasoning effort and turn limits to 120—from inflating docs-only OpenWiki syncs) before recording session/activity telemetry and calling `spawn_agent_worker`.
*   **Canonical docs-only prompt handling in [dispatcher/worker_spawner.py](../../dispatcher/worker_spawner.py):** Use `bool(task_meta.get("docs_only"))` as the single docs-only predicate (with DB fallback to `_task_r["metadata"]` when the `metadata` parameter is `None`). Deduplicate `automerge_builder_block` into one definition, and for docs-only automerge tasks replace unit/integration test requirements in both `automerge_builder_block` and `automerge_reviewer_block` with docs-only verification checks (valid frontmatter, accurate links, and `./.zerofactory/precommit.sh` only when present in the workspace).
*   **Conditional `./.zerofactory/precommit.sh` in default builder prompt:** When `.zerofactory/precommit.sh` exists in the workspace, require running `./.zerofactory/precommit.sh` and exiting 0 before handoff; otherwise retain the repository test, linter, or typecheck fallback.
*   **Preserve `Task ID:` at line 1:** Keep the existing `-q` header order unchanged so `sessions.title` session discovery continues to work across all four profiles.

## Risks & Mitigations

*   **Git-fetch stall or dispatch-loop blocking during backoff:** Running `sync_repo_main` synchronously on every 30-second tick during a multi-hour backoff would block the dispatcher lock. *Mitigation:* Throttle SHA probes with an in-memory `_last_idle_sha_check_times` map at `base_cooldown` cadence, respect `ZEROFACTORY_SKIP_GIT`, and skip duplicate `sync_repo_main` in `spawn_board_scanner`.
*   **SQLite lock contention during Step 4 reaping/spawning:** Holding an open write transaction from Steps 1–3 while `_write_settings_kv` opens a second connection can trigger 5-second busy timeouts and dropped KV writes. *Mitigation:* Commit `conn` before Step 4 and forward `db_path=db_path` to `reap_active_scanners` and `spawn_board_scanner`.
*   **Scanner outcome misattribution:** Broadly counting any task created during a scan window as a scanner finding would falsely reset `noop_streak` when humans or OpenWiki file tasks concurrently. *Mitigation:* Filter positively on `metadata.source == "idle_scanner"` (already stamped via `ZEROFACTORY_IDLE_SCAN=1` in [dashboard/routes/tasks.py](../../dashboard/routes/tasks.py)).
*   **Stale local `HEAD` on dirty or non-default checkouts:** `sync_repo_main` skips `git merge --ff-only` if the working tree is dirty or checked out off the default branch. *Mitigation:* Read `refs/remotes/origin/<default_branch>` after fetch (falling back to `HEAD` when no remote ref exists), and never overwrite a stored `last_sha` with an empty string on transient git failure.

## Alternatives Considered

### Alternative A: Full Static-Prefix Reorder of `-q` Prompts (Moving `Task ID:` Below Static Rules)

*   **Pros**: Places identical static instructions at the start of `-q` across sessions, which can improve cross-session Turn-1 KV-cache hits.
*   **Cons**: Breaks `session_id` attribution in [dispatcher/worker_spawner.py](../../dispatcher/worker_spawner.py) (`WHERE title LIKE '%{task_id}%' OR cwd LIKE '%{task_id}%'`) for `zf-orchestrator` and `zf-goldfish`, whose `cwd` is the repository root rather than a task worktree. Expected Turn-1 KV-cache gains on `zf-reviewer` (59% cache-read rate) are structurally bounded because pre-digested diffs finish in 2–4 turns.
*   **Reason for Rejection**: Breaks session tracking for two profiles while delivering bounded KV-cache gain compared to keeping static rules in `SOUL.md` and removing duplicated blocks in [dispatcher/worker_spawner.py](../../dispatcher/worker_spawner.py).

### Alternative B: Strict Git-HEAD-Only Gate for Idle Scanner (No Periodic Backoff Sweep)

*   **Pros**: Reduces idle-scanner token usage on quiet repositories to 0 indefinitely until a new commit lands.
*   **Cons**: Prevents 24/7 re-scanning if a board's `todo` backlog drains, new `board_memories` (persisted per-board gotchas and conventions) are added, or `ROADMAP.md` changes without a matching commit on the checked branch.
*   **Reason for Rejection**: Sacrifices 24/7 autonomous liveness on quiet boards. Capped exponential no-op backoff (up to 24h; assuming a 15-minute `base_cooldown` over a quiet 24-hour window, runs drop from 96/day to ~6/day—an ~85–95% reduction) combined with immediate reset on composite HEAD-SHA changes preserves 24/7 sweeps while cutting idle compute.

### Alternative C: `git ls-remote` Probe or Local-Only `git rev-parse HEAD` for Composite SHA

*   **Pros**: `git ls-remote` avoids touching local checkouts during skipped ticks; local-only `git rev-parse HEAD` avoids all network calls.
*   **Cons**: `git ls-remote` adds new remote-probing logic and depends on `origin` naming/auth; local-only `HEAD` misses PRs merged directly on GitHub until another process pulls the clone.
*   **Reason for Rejection**: Reusing existing `sync_repo_main` (throttled to `base_cooldown`) followed by reading `refs/remotes/origin/<default_branch>` (fallback `HEAD`) avoids new git plumbing and keeps local clones synced with remote default branches.

### Alternative D: Immediate `startup_orphan_reap` Fix Without Log Correlation

*   **Pros**: Attempts to address the 97 zero-token `zf-orchestrator` sessions in the same release.
*   **Cons**: Root cause is unverified (could be concurrent multi-board scanner stampedes colliding on `state.db`/LLM slots, gateway restarts, or model startup timeouts). Patching before correlating timestamps risks modifying the wrong layer.
*   **Reason for Rejection**: Deferred until Stage 1 ships; Stage 1's global 1-scanner concurrency cap may reduce startup orphans if concurrency contention is the cause, after which remaining orphan timestamps can be correlated with logs.

### Alternative E: Hard OpenWiki Turn Cap (`--max-turns 35`) and Page Cap (`6` Pages)

*   **Pros**: Caps worst-case OpenWiki sync token spend on large commit bursts.
*   **Cons**: Production session data (`local-448a7e`) showed a clean 6-page OpenWiki sync requires ~89 turns (`16` MCP lifecycle calls plus code/symbol verification), so a 35-turn cap would abort normal syncs before `openwiki_finish`. A 6-page cap combined with `docs(openwiki): sync ...` auto-commit also advances the baseline past uncovered pages 7..N, lowering documentation accuracy.
*   **Reason for Rejection**: Sacrifices documentation accuracy and causes mid-loop aborts; pinning `docs_only` tasks to `default` quality mode (90 turns, default reasoning) and removing prompt contradictions avoids `thorough`-mode inflation without truncating verification.

## Non-Functional Requirements

*   **Performance & Local GPU Budget**: Idle-scanner SHA probes run at most once per `base_cooldown` (not on every 30-second scheduler tick), preventing continuous git fetch traffic. Global 1-scanner concurrency prevents simultaneous local LLM contention on 27B–35B hardware.
*   **Backward Compatibility & Rollout Safety**: All three new state keys live in the existing SQLite `settings` key-value table with safe defaults (`last_run_at=0`, `last_sha=""`, `noop_streak=0`), requiring zero schema migrations. Aligning `DEFAULT_SCAN_ON_IDLE = False` preserves current opt-in behavior. Existing boards without `.zerofactory/precommit.sh` retain the generic test/lint verification fallback, and existing OpenWiki sync detection (`docs(openwiki): sync` commit subject) continues unchanged via dispatcher auto-commit.
*   **Rollback**: Reverting the changes restores previous cooldown-only scanning and default turn budgets without leaving incompatible database state (unused `idle_scan_*` KV keys in `settings` are ignored).

## Future Improvements

*   **`startup_orphan_reap` forensic follow-up**: After Stage 1 runs in production for 14 days, re-query `~/.hermes/profiles/zf-orchestrator/state.db` for `end_reason = 'startup_orphan_reap'` against the 97-orphan 14-day baseline. If more than 10 zero-token orphans occur in 14 days, correlate timestamps against `scanner_*.log` and gateway restart logs to design a targeted fix.
*   **Decouple `session_id` attribution from `sessions.title`**: If future work needs static `-q` prefixes ahead of `Task ID:`, pass an explicit session tag or query Hermes session metadata rather than matching `sessions.title LIKE '%{task_id}%'`.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

The implementation is partitioned into three incremental phases, each ending with an executable green-build checkpoint.

### Phase 1: Idle-Scanner Guardrails (Target Files to Modify)

#### 1. `settings.py` (Modify)

*   **Type / Scope**: Python Configuration Defaults
*   **Proposed Changes**: Set `DEFAULT_SCAN_ON_IDLE = False` so `settings.py` matches `dispatcher/scanner.py`'s existing opt-in runtime default and does not enable idle scanning on unconfigured boards.

#### 2. `dispatcher/config.py` (Modify)

*   **Type / Scope**: Python Dispatcher Configuration & Re-Export Layer
*   **Proposed Changes**: Re-export `DEFAULT_SCAN_ON_IDLE` from `settings.py` alongside existing `DEFAULT_IDLE_SCAN_*` constants, add operational bounds `IDLE_SCAN_MAX_BACKOFF_SECONDS = 86400`, `IDLE_SCAN_MAX_TURNS = 25`, and `IDLE_SCAN_TIMEOUT_SECONDS = 600` (next to `PO_IDEATION_MAX_TURNS` and `PO_IDEATION_TIMEOUT_SECONDS`), and declare an in-memory `_last_idle_sha_check_times: dict[str, int] = {}` map alongside `_last_idle_scan_times`.

#### 3. `dispatcher/scanner.py` (Modify)

*   **Type / Scope**: Python Dispatcher Module (Idle Scanner Wake-Gate, Unified Reaper & Prompt)
*   **Proposed Changes**:
    *   Update `get_scanner_cron_config(board_slug, cursor=None, db_path=None)` to use `DEFAULT_SCAN_ON_IDLE` (`False`), read durable KV keys (`idle_scan_last_run_at_{slug}`, `idle_scan_last_sha_{slug}`, `idle_scan_noop_streak_{slug}`, `idle_scan_last_status_{slug}`, `idle_scan_last_error_{slug}`) with safe malformed-int fallback to `0`, and return exact keys `last_run_timestamp` (`max` of KV and `_last_idle_scan_times`), `last_sha` (`str`), `noop_streak` (`int`), `last_status` (`str`), and `last_error` (`str`).
    *   Add `compute_board_composite_sha(cursor, board_slug) -> str`: query `board_repositories` for `board_slug` and resolve each repo via `resolve_task_repo_path(cursor, board_slug, None, repo_alias=alias)` (falling back to single-repo `resolve_task_repo_path(cursor, board_slug, None)` with alias `repo_path.name`). For each existing repo, unless `ZEROFACTORY_SKIP_GIT` is set, call `sync_repo_main(repo_path)` (catching and debug-logging errors), then read `git rev-parse refs/remotes/origin/<target_branch>` falling back to `git rev-parse HEAD`. Hash `"\n".join(sorted(entries)).encode("utf-8")` with SHA-256 (returning `""` if no repo SHA is readable).
    *   Add read-only `evaluate_idle_scan_wake_gate(cursor, board_slug, now, running_on_board, board_mcr, todo_on_board, db_path=None, skip_git_probe=False) -> tuple[bool, str, str, int]`: enforce gates in order with exact skip `reason` literals: `"board_disabled"`, `"disabled"`, `"board_busy"`, `"todo_cap_reached"`, `"scanner_active"` (global `len(get_active_scanner_pids()) >= 1`), `"po_ideation_active"` (`board_slug in get_active_po_ideation_pids()`), and `"base_cooldown"` (`(now - last_run_at) < base_cooldown_seconds`). Global `max_concurrent_llm_workers` remains enforced by `scheduler.py`. When `not skip_git_probe` and `(now - _last_idle_sha_check_times.get(board_slug, 0)) >= base_cooldown_seconds`, update `_last_idle_sha_check_times[board_slug] = now` and call `compute_board_composite_sha`. If `composite_sha` is non-empty and `composite_sha != last_sha`, return `(True, "", composite_sha, remaining_slots)`. Otherwise require `(now - last_run_at) >= min(base_cooldown_seconds * (2 ** noop_streak), IDLE_SCAN_MAX_BACKOFF_SECONDS)` or return `(False, "noop_backoff", composite_sha, remaining_slots)`.
    *   Update `spawn_board_scanner(board_slug, repo_path=None, *, remaining_slots=None, composite_sha=None, db_path=None)`: preserve the 2-arg call signature for `dashboard/routes/cron.py`; if `len(get_active_scanner_pids()) >= 1`, skip spawn and return `None`; pass `--max-turns` in Hermes `>=0.23.0` order (`["--cli", "chat", "--max-turns", str(IDLE_SCAN_MAX_TURNS), "-q", prompt]`); skip the internal `sync_repo_main(repo_path)` call when `composite_sha` was passed by the wake-gate; persist `idle_scan_last_run_at_{slug}` (and when `composite_sha` is non-empty, persist `idle_scan_last_sha_{slug}` and reset `idle_scan_noop_streak_{slug} = 0` if it changed) via `_write_settings_kv`; default `remaining_slots` to `cron_cfg["idle_scan_max_todo"]` when `None`; inject `remaining_slots` and the zero-finding clean-exit rule into the scanner prompt.
    *   Extract a shared parameterized background-worker timeout/reap helper inside `dispatcher/scanner.py` used by both `scanner_*` (timeout `IDLE_SCAN_TIMEOUT_SECONDS = 600`) and `po_ideation_*` (timeout `PO_IDEATION_TIMEOUT_SECONDS = 600`) inside `reap_active_scanners(now=None, db_path=None)`, using `pid_file.stat().st_mtime` as the authoritative start timestamp. For `scanner_*`, classify outcomes with strict precedence and write `idle_scan_last_status_{slug}` + `idle_scan_last_error_{slug}` + `idle_scan_noop_streak_{slug}`: `timed_out=True` -> `"timed_out"` & increment `noop_streak`; `exit_code != 0` -> `"failed"` & increment `noop_streak`; `exit_code == 0` -> query `tasks` (`board_slug = ? AND created_at >= ?`) for `metadata.source == "idle_scanner"` -> `"filed"` & reset `noop_streak = 0` if >=1 else `"no_finding"` & increment `noop_streak`.

#### 4. `dispatcher/__init__.py` (Modify)

*   **Type / Scope**: Python Package Exports
*   **Proposed Changes**: Re-export `evaluate_idle_scan_wake_gate` from `dispatcher.scanner` and `DEFAULT_SCAN_ON_IDLE`, `IDLE_SCAN_MAX_BACKOFF_SECONDS`, `IDLE_SCAN_MAX_TURNS`, `IDLE_SCAN_TIMEOUT_SECONDS` from `dispatcher.config` in `__all__` (keeping `compute_board_composite_sha` internal to `dispatcher/scanner.py`).

#### 5. `dispatcher/scheduler.py` (Modify)

*   **Type / Scope**: Python Dispatcher Scheduler Loop
*   **Proposed Changes**: Commit `conn` before Step 4 so `_write_settings_kv` never contends with an uncommitted Steps 1–3 write lock, pass `db_path=db_path` into `_disp.reap_active_scanners(db_path=db_path)`, and in Step 4a replace the inline idle-scanner cooldown/concurrency block with `_disp.evaluate_idle_scan_wake_gate(..., db_path=db_path)`, forwarding `remaining_slots`, `composite_sha`, and `db_path=db_path` to `_disp.spawn_board_scanner(...)` and breaking out of the board loop once a scanner spawns.

#### 6. `tests/unit/dispatcher/test_scanner.py` & `tests/unit/dispatcher/test_scheduler.py` (Modify)

*   **Type / Scope**: Phase 1 Unit Tests
*   **Proposed Changes**:
    *   `test_scanner.py`: test `DEFAULT_SCAN_ON_IDLE == False`, durable KV persistence across restarts, `compute_board_composite_sha` (single-repo, multi-repo, `ZEROFACTORY_SKIP_GIT`, dirty checkout reading `origin/<default_branch>`), `evaluate_idle_scan_wake_gate` (all skip reason literals, in-memory probe throttle, non-empty SHA reset, exponential backoff capped at 24h, global 1-scanner cap, PO mutual exclusion), `spawn_board_scanner` (`--cli chat --max-turns 25 -q`, 2-arg manual call, duplicate-sync skip, non-empty `last_sha` guard, remaining-slot and clean-exit prompt), and unified `reap_active_scanners` (600s `pid_file` mtime timeout, `source == "idle_scanner"` positive attribution, `noop_streak` reset/increment).
    *   `test_scheduler.py`: test `conn.commit()` before Step 4, `db_path` forwarding to `reap_active_scanners` and `spawn_board_scanner`, delegation to `evaluate_idle_scan_wake_gate`, and global 1-scanner cap across multiple idle boards.

*   **Phase 1 Checkpoint**: `python3 -m pytest tests/unit/dispatcher/test_scanner.py tests/unit/dispatcher/test_scheduler.py -q`

---

### Phase 2: OpenWiki & Builder Prompt Hygiene (Target Files to Modify)

#### 7. `scripts/zf_openwiki_gate.py` (Modify)

*   **Type / Scope**: Python Wake-Gate Script
*   **Proposed Changes**:
    *   In `create_openwiki_task`, remove step 4 (`git add openwiki/ AGENTS.md` and `git commit -m ...`) and instruct `zf-builder` to hand off via the task-completion command in the builder prompt (dispatcher stages worktree changes and auto-commits with the `docs(openwiki): sync ...` title).
    *   Pass `metadata={"source": "openwiki_sync", "docs_only": True}` to `TaskCreate`, and in the direct SQLite fallback insert guard `if "metadata" in cols:` and serialize with `json.dumps(...)`.

#### 8. `dispatcher/scheduler.py` & `dispatcher/worker_spawner.py` (Modify)

*   **Type / Scope**: Python Override Resolution & Worker Prompt Assembly
*   **Proposed Changes**:
    *   In `dispatcher/scheduler.py` (extending the existing quality-mode pin around line 465): when `meta.get("docs_only")` is truthy, pin `effective_quality_mode = "default"` before recording `meta["sessions"]`/`task_activity` and calling `spawn_agent_worker`.
    *   In `dispatcher/worker_spawner.py`: when `metadata` param is `None` and `_task_r` was fetched from SQLite, fall back to `_task_r["metadata"]` when building `task_meta`; compute `is_docs_only = bool(task_meta.get("docs_only"))` as the single predicate; deduplicate `automerge_builder_block` into one definition; when `automerge_enabled and is_docs_only`, emit docs-only verification checks (valid frontmatter, accurate links, and `./.zerofactory/precommit.sh` gated on `(Path(workdir) / ".zerofactory" / "precommit.sh").is_file()`) in both `automerge_builder_block` and `automerge_reviewer_block`; in the default builder prompt step 3, require running `./.zerofactory/precommit.sh` (exit 0) when present in `workdir`, else retain the test/linter/typecheck fallback; preserve `Task ID: {task_id}` at line 1 of `-q`.

#### 9. `tests/unit/scripts/test_zf_openwiki_gate.py` & `tests/unit/dispatcher/test_worker_spawner.py` (Modify)

*   **Type / Scope**: Phase 2 Unit Tests
*   **Proposed Changes**:
    *   `test_zf_openwiki_gate.py`: verify `create_openwiki_task` (API and SQLite fallback paths) omits `git add`/`git commit` and writes `metadata` (`source="openwiki_sync"`, `docs_only=True`).
    *   `test_worker_spawner.py` (and `test_scheduler.py` for single-point override resolution): test `docs_only` pinning `effective_quality_mode = "default"` on `thorough` boards, `_task_r["metadata"]` fallback when `metadata=None`, docs-only automerge prompt suppression for both `zf-builder` and `zf-reviewer` (with and without `.zerofactory/precommit.sh`), conditional `./.zerofactory/precommit.sh` in the default builder prompt, and `Task ID:` at line 1.

*   **Phase 2 Checkpoint**: `python3 -m pytest tests/unit/scripts/test_zf_openwiki_gate.py tests/unit/dispatcher/test_worker_spawner.py tests/unit/dispatcher/test_scheduler.py -q`

---

### Phase 3: Mandatory Documentation Sync & Full Verification (Target Files to Modify)

#### 10. `dashboard/routes/cron.py`, `dashboard/src/modals/CronModal.jsx`, `docs/ARCHITECTURE.md`, `docs/FLOWS.md`, `README.md`, `dashboard/src/views/InstructionsView.jsx`, `dashboard/dist/index.js`, `dashboard/dist/style.css`, `desktop/plugin.js` (Modify)

*   **Type / Scope**: Dashboard Cron Status UI, Mandatory Documentation Sync (`AGENTS.md` rule) & Rebuilt Bundles
*   **Proposed Changes**:
    *   `dashboard/routes/cron.py`: on each `zero-factory-improvement-scanner-{slug}` job, populate `last_status` (`"running"` if active, else `scanner_cfg["last_status"]` or `"idle"`), `last_error`, `noop_streak`, and `suppression_reason` (computed via `evaluate_idle_scan_wake_gate(..., skip_git_probe=True)` so `GET /api/cron` stays fast and never runs `git fetch`).
    *   `dashboard/src/modals/CronModal.jsx`: add `scannerStatusMap` (`filed`, `no_finding`, `timed_out`, `failed`) matching `poStatusMap` and wire it into `statusPill` so idle-scanner cards display the same status pills, `last_error`, and `suppression_reason` badges as PO Ideation.
    *   `docs/ARCHITECTURE.md` and `docs/FLOWS.md`: document the idle-scanner wake-gate (composite SHA + capped exponential backoff, global 1-scanner cap, 25-turn / 600s bounds, `DEFAULT_SCAN_ON_IDLE = False`, Cron status parity) and contradiction-free docs-only OpenWiki sync handoff.
    *   `README.md`: update the `zf-orchestrator` role table row (line 48) to note bounded/backoff idle improvement scans.
    *   `dashboard/src/views/InstructionsView.jsx`: update operator instructions for idle-scanner backoff/guardrails and OpenWiki docs-only sync handoff, then run `npm run build` so it exits 0 and regenerates `dashboard/dist/index.js`, `dashboard/dist/style.css`, and `desktop/plugin.js`.

*   **Phase 3 Checkpoint**: `./.zerofactory/precommit.sh`

### Verification Plan

*   **Static Analysis, Linting & Full Precommit Gate**: `./.zerofactory/precommit.sh` (`ruff check`, `ruff format --check`, `python3 -m compileall`, conditional dashboard build, and pytest).
*   **Full Test Tiers**:
    *   `python3 -m pytest tests/unit/ -q`
    *   `python3 -m pytest tests/integration/ -q`
*   **Dashboard Build**: `npm run build` exits 0 and regenerates `dashboard/dist/index.js`, `dashboard/dist/style.css`, and `desktop/plugin.js`.
*   **Production Telemetry Validation (14 days post-deploy)**:
    *   Compare `zf-orchestrator` `idle_scanner` session count and total tokens in `~/.hermes/profiles/zf-orchestrator/state.db` against the 14-day baseline (1,588 runs / 856.8M tokens; target >=80% reduction).
    *   Compare `zf-builder` OpenWiki sync completion rate (`openwiki_finish` reached) and token usage against the 47.4M-token / 2-run baseline (verifying `docs_only` tasks run in `default` quality mode without hitting 120-turn `thorough` loops).
    *   Re-measure `zf-orchestrator` `startup_orphan_reap` count against the 97-orphan 14-day baseline; trigger a Stage 3 forensic follow-up only if >10 zero-token orphans occur in 14 days post-Stage-1.

--------------------------------------------------------------------------------

<!-- Provenance: Indicates initial structural drafting via EGM. -->

*Drafted with EGM*

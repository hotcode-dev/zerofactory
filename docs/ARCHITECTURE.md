# Zero Factory — Architecture & Deep-Dive Reference

This document holds the detailed technical reference for Zero Factory's runtime architecture, multi-repository workspaces, SQLite FTS5 + Git-grounded Reflect memory engine, token-efficient cron gates, precommit pipeline, and OpenWiki integration. For the quickstart and overview, see [README.md](../README.md). For step-by-step state transitions, see [FLOWS.md](FLOWS.md).

---

## Task Lifecycle & Workflow

Zero Factory organizes the Kanban dashboard into **4 Actor-Based Columns** (`Human`, `Todo`, `Running`, `Done`) backed by **13 Canonical Stages** with strict agent ownership:

| UI Column | Purpose | Stages (`task.stage`) |
|---|---|---|
| **`Human`** | All human decision gates & escalations (0 LLM tokens, sorted by urgency) | `awaiting_merge` (PR ready to merge) ➔ `spec_approval` ➔ `interview` ➔ `blocked` ➔ `triage` |
| **`Todo`** | AI execution queue waiting for concurrency slots | `grill` (`zf-orchestrator`), `spec_draft` (`zf-orchestrator`), `spec_audit` (`zf-goldfish`), `building` (`zf-builder`), `review` (`zf-reviewer`), `recovery` (`zf-orchestrator`) |
| **`Running`** | Active AI worker sessions & deterministic packaging | `grill`, `spec_draft`, `spec_audit`, `building`, `packaging` (precommit & PR, 0 LLM tokens), `review`, `recovery` |
| **`Done`** | Terminal completed & merged tasks | `done` |

1. **Goal Ingestion (`Human` ➔ `triage`)**: Submit a goal via CLI, web UI, or synchronized GitHub issues (parked under `human` assignee with 0 LLM tokens until activated via **Grill**, **EGM**, or **Auto EGM**). On boards with `auto_egm_enabled` opted in, newly created non-external `triage` tasks route directly into **Auto EGM** at creation time whenever board EGM WIP `< 2` (legacy parked cards and synced GitHub issues remain untouched).
2. **Sequential EGM & Standalone Auto EGM Pipeline (`spec_draft` ➔ `spec_audit` ➔ `spec_approval`)**:
   - **Elephant Drafting (`zf-orchestrator`)**: Drafts an end-to-end technical specification, system contracts, **Existing Code to Reuse**, **Do Not Touch / Non-Goals**, and acceptance criteria. Interactive `egm` pauses in `Human` (`interview`) when operator clarification is needed; standalone `auto_egm` skips interviews, documents reversible defaults under `## Assumptions & Reversible Defaults`, enforces a CLI workflow boundary guard (`ZEROFACTORY_WORKFLOW_KIND=auto_egm`), and pins execution to the `default` quality mode.
   - **Goldfish Spec Audit (`zf-goldfish`)**: Performs a zero-context, read-only (`toolsets: [file]`, `terminal` disabled, zero prior `task_comments`) adversarial review enforcing the Ponytail 7-Rung Ladder of Laziness, reuse/negative-scope boundaries, and concrete testability criteria. On exit 0, `dispatcher/reaper.py` deterministically harvests the final assistant message from `zf-goldfish`'s read-only `state.db` (matching session ID, session title, user prompt `Task ID`, or worktree `cwd`), persists the audit comment, and parses `### SPEC AUDIT: APPROVED | REVISION REQUESTED` into `metadata["goldfish_audit"]` (failing closed to `unparseable` with `has_blockers = true`). When the verdict is `revision_requested` and `goldfish_revision_count < 2`, the dispatcher automatically routes the task back to `zf-orchestrator` (`elephant_drafting`) so Elephant can address the audit findings without human typing; `approved`, `unparseable`, or reaching the 2-round auto-revision cap parks the task in `Human: spec_approval`.
   - **Human Release Gate (`spec_approval`)**: A human reviews the pinned Assumptions & Goldfish Verdict Banner and approves via web UI (with blocker confirmation when `has_blockers` is true) or CLI (`hermes zerofactory approve <task_id>`), promoting single-repo tasks to `Todo` (`building`, `zf-builder`) or splitting multi-repo epics into sibling sub-tasks. Rejecting a spec (`reject`) clears stale `goldfish_audit` and `goldfish_revision_count`, preserves `auto_egm`, injects the prior specification into the next drafting round, and records the feedback as a deduplicated `rejected_path` board memory.
3. **Autonomous Execution (`Running`)**: The dispatcher validates dependencies, enforces valid `(status, assignee)` invariants (`resolve_status_assignee()`), provisions an isolated Git worktree, and launches the stage's owning agent.
   - **Global LLM capacity**: `Settings -> Global Max Concurrent LLM Workers` caps running task agents and in-flight improvement scanners across all boards. Per-board running limits and Max Active Tasks apply independently. No-Agent queue checks do not consume LLM capacity.
4. **Deterministic Precommit, Anti-Slop Gate & PR Creation (`packaging` ➔ `review`)**: When `zf-builder` finishes, the task enters `packaging` (`status="running"`, `awaiting_pr=True`) while the dispatcher executes `.zerofactory/precommit.sh` in the worktree (format ➔ build ➔ tests) followed by the zero-token **Deterministic Anti-Slop Gate** (`dispatcher/slop_gate.py`, blocking leftover debuggers, unresolved placeholder comments, skipped tests, assertion-free new tests, untested production code diffs `> 20` net lines, and spec `Do Not Touch` file violations; diffs `> 1,000` net lines emit a non-blocking `large_diff` scorecard warning). If precommit or the slop gate fails, the builder receives exact error logs to auto-fix (up to 3 retries). Once clean, the dispatcher commits, merges with latest main, pushes, opens a GitHub PR, and routes it to `zf-reviewer` with a pre-digested **Diff Hygiene Scorecard** for thematic review (up to 2 cumulative rounds per PR; unresolved Round 2 reviews escalate to `Human: blocked`).
5. **Self-Healing & Autonomous Recovery (`recovery` stage)**:
   - **Deterministic Orphan Reaping (0 Tokens)**: Dead or orphaned worker processes are reaped immediately and returned to `Todo` (`worker_recovered`).
   - **Autonomous Orchestrator Diagnosis (`recovery`)**: When a builder/reviewer task exhausts its 3× retry budget and `orchestrator_recovery_count < 1`, it routes to `recovery` (`zf-orchestrator`), which runs `recover --guidance`, `report-bug`, or `block`. Autonomous recovery is strictly capped at 1 attempt per task; unapproved EGM/triage and `zf-goldfish` tasks are excluded from `recovery` (parking directly as `blocked_reason_type = "human-gate"`).
6. **Human Action & Merge (`Human`: `awaiting_merge` / `blocked`)**: Approved PRs surface at the top of `Human` (`awaiting_merge`). Human operators can also recover stuck tickets via the dashboard's **"Recover Task"** button or `hermes zerofactory recover <task_id>`.
7. **Completion (`Done`)**: Once the PR is merged on GitHub, the dispatcher marks the ticket `Done`, prunes the worktree, and triggers background repository memory extraction.

---

## Session Lifecycle & Architecture

Zero Factory uses a **Session-per-Handoff (Stateless Workers, Stateful Substrate)** model rather than resuming a single monolithic conversation across phases:

1. **Initial Implementation (`zf-builder`)**: Provisions an isolated Git worktree and launches `hermes -p zf-builder --cli --accept-hooks chat -q <prompt>` (adding `--yolo` only when `allow_unattended_approvals` is enabled). Session IDs are tracked in `metadata["sessions"]` and token usage is stored in Hermes's `~/.hermes/profiles/zf-*/state.db` (`session_model_usage`).
2. **Review Handoff (`zf-reviewer`)**: Terminates the builder process, packages and opens the PR, pre-digests the git diff and commit log in Python, and spawns a fresh `zf-reviewer` session.
3. **Changes Requested (`zf-reviewer` ➔ `zf-builder`)**: Imports GitHub review comments into `task_comments`, stops the reviewer, and spawns a fresh `zf-builder` session with the review comments injected into its prompt on the live worktree.

Externalizing durable state into Git worktrees, GitHub PR comments, and SQLite (`zerofactory.db`) keeps context windows compact (3k–15k tokens per phase), prevents context drift across review rounds, and isolates bad debugging loops.

---

## Project Workspaces & Multi-Repository Architecture

Project Boards link one or more equal Git repositories side-by-side:

```text
Project Board: checkout-platform
├── Board Settings: slug, architecture notes, max_concurrent_running, quality_mode ('default' | 'thorough'), auto_egm_enabled (0 | 1), enabled (1 | 0)
└── Equal Linked Repositories:
    ├── backend (target: main, .zerofactory/precommit.sh, openwiki/)
    ├── frontend (target: main, .zerofactory/precommit.sh, openwiki/)
    └── common-proto (target: main, .zerofactory/precommit.sh)
```

- **Explicit Board Slugs**: Decoupled from any individual repository name.
- **Equal Peer Repositories**: Each repo has its own Git URL, target branch, trusted reviewers, `.zerofactory/precommit.sh`, `openwiki/`, and GitHub issue templates.
- **Per-Board Quality Mode (`default` | `thorough`)**: Boards default to `default` (profile reasoning, template turn limits `120/90/60/30`, 2 PR review rounds). Setting `quality_mode: thorough` passes per-run Hermes CLI flags (`--reasoning high` only as a floor—respecting `none`/`off`/`false` and per-model `agent.reasoning_overrides`, and never downgrading `high`/`xhigh`/`max`/`ultra`—plus elevated turn floors `150/120/80/45` and 3 PR review rounds) without mutating shared `zf-*/config.yaml` files. Background idle scans (`dispatcher/scanner.py`), `auto_egm` runs, `po_ideation` runs, and `docs_only` tasks (such as OpenWiki syncs) stay on the `default` budget.
- **Per-Board Standalone Auto EGM (`auto_egm_enabled`)**: Opt-in per board (default `0` / disabled; configured via Dashboard board modals or `hermes zerofactory board create|update <slug> --auto-egm on|off`). When enabled, newly created non-external `triage` tasks route directly into `auto_egm` (`spec_draft` ➔ `spec_audit` ➔ `Human: spec_approval`) at creation time whenever board EGM WIP `< 2`. Global triage slot ordering yields `auto_egm` behind `recovery`, in-flight `spec_audit`, and manual `grill`/`egm`.
- **Pause / Disable Board (`enabled`)**: Boards default to `1` (active) and can be paused via Dashboard **Edit Board** or `hermes zerofactory board disable <slug>` (re-enable with `board enable <slug>`). Disabling a board immediately stops running task workers (returning non-recovery `zf-orchestrator` tasks to `triage` and other active tasks to `todo`) and kills active scanners/PO ideation jobs, pauses all dispatch/cron/OpenWiki automation, and hides its tasks from the **All Boards** view and its per-board jobs from **Cron** while preserving all tasks, memories, and settings.
- **Selective One-Way Root Config Sync**: Running `hermes zerofactory setup`, `hermes zerofactory sync-profiles`, or `POST /api/plugins/zerofactory/settings/profiles/sync` copies only non-secret root-present `model`, `providers` (including `extra_body` sampling parameters, excluding inline `api_key`, `headers`/`extra_headers`, `key_cmd`, and URL userinfo so workers resolve credentials in their own scope), and `agent.reasoning_effort` / `agent.reasoning_overrides` from `~/.hermes/config.yaml` into all four `zf-*/config.yaml` files atomically (`0o600`), disables autonomous skill updates (`skills.creation_nudge_interval: 0`, `curator.enabled: false`; `skill_manage` is hard-blocked on `zf-*` profiles via the `pre_tool_call` plugin hook while keeping `skills_list`/`skill_view` read-only), removes legacy `default.temperature` keys, and preserves profile-owned `plugins`, `mcp_servers`, `toolsets`, `agent.max_turns`, profile-scoped credentials, and sibling `skills`/`curator` keys. `hermes zerofactory doctor` reports drift via the `profile_llm_config` check without printing raw provider credentials.
- **Cross-Service Architecture & Contracts**: `boards.architecture` is injected into agent prompts (`## System Architecture & Inter-Service Contracts`).
- **Side-by-Side Worktree Isolation**: Task worktrees live at `~/.zerofactory/workspaces/<board>/worktrees/<task_id>/<repo_alias>` with sibling repos checked out side-by-side for cross-service inspection.

---

## SQLite FTS5 + Git Evidence + Reflect Memory Engine

Zero Factory stores persistent repository memory in SQLite `board_memories` indexed by built-in **FTS5** (`board_memories_fts`) — with zero external vector databases, embedding models, or daemon dependencies.

- **Hybrid Retrieval (`search_board_memories`)**: Filters `status = 'active'` and `role_scope IN ('all', profile)`, then ranks candidates by **file-path overlap** (`scope_paths` intersecting task paths) + **SQLite FTS5 BM25** keyword match + recency. Boards with `<= limit` active memories achieve 100% recall, and stored rules are injected intact without silent truncation.
- **Lifecycle & Supersession**: Every memory tracks `status` (`active`, `superseded`, `needs_reverify`), `role_scope` (`all`, `zf-builder`, `zf-reviewer`, `zf-orchestrator`, `zf-goldfish`), `scope_paths`, `evidence_sha`, `superseded_by`, and `last_verified_at`. Passing `--supersedes <mem_id>` (CLI/API) cleanly invalidates outdated rules without losing audit history.
- **Zero-Token Git Staleness Check (`check_memory_staleness`)**: For active memories anchored with `evidence_sha` and `scope_paths`, runs `git diff --name-only <evidence_sha>..HEAD -- <paths>` and flags modified entries as `needs_reverify`.
- **Hindsight-Style Reflect Pass (`reflect_board_memories`)**: Consolidates a board's memories in two phases — (1) deterministic 0-token staleness sweep, exact-duplicate supersession, and junk/fragment archiving; (2) optional LLM consolidation pass that merges near-duplicates, supersedes contradictions, and verifies/archives stale rules using endpoint-specific, profile-scoped credentials (never forwarding `OPENAI_API_KEY` to non-OpenAI endpoints and blocking cross-origin redirects).
- **`rejected_proposal` Isolation**: Dismissing a pre-approval task or PO proposal (`POST /tasks/{id}/dismiss`, `hermes zerofactory dismiss`, or deleting an unapproved PO proposal) unconditionally records a `rejected_proposal` memory in `board_memories` (even when `auto_record_memory` is off) while excluding it from `search_board_memories()` and `digest_board_memories_context()`. Only the PO Ideation pre-digest reads `rejected_proposal` memories so dismissed ideas never pollute builder, reviewer, or triage prompts.
- **Automated Extraction**: Extracts learnings on PR merge and from reviewer/rejection comments using line-anchored or ALL-CAPS prefixes (`GOTCHA:`, `CONVENTION:`, `RULE:`, `DECISION:`, `ARCH:`, `REJECTED_PATH:`, `LESSON:`, `LEARNING:`, or `TIP:`), rejecting code/CSS fragments and truncated prose.
- **Memory CLI**:
  ```bash
  hermes zerofactory memory list --board <slug> [--status active] [--category <cat>] [-q <query>]
  hermes zerofactory memory add --board <slug> "<content>" --category convention [--role-scope zf-reviewer] [--scope-paths path1,path2] [--supersedes <id>]
  hermes zerofactory memory check-staleness --board <slug> [--dry-run]
  hermes zerofactory memory reflect --board <slug> [--no-llm] [--dry-run]
  hermes zerofactory memory delete <memory_id>
  ```

---

## Built-in Automation & Token-Efficient Cron Architecture

Periodic automation minimizes LLM token usage via **No-Agent Mode (`no_agent: true`)** and **Wake-Gate Change Detection (`{"wakeAgent": false}`)**:

- **`zero-factory-task-queue-check` — Task Queue Watchdog & Dispatcher** (every 30s, **0 tokens when idle**): Pure Python background loop (`dispatcher/scheduler.py`) that reaps stuck workers/scanners, recovers orphans, enforces `(status, assignee)` invariants, claims `Todo` tasks, packages PRs, routes 3× exhausted tasks to `recovery`, and evaluates all Step 4a–4e built-in cron wake-gates. Honors its Active/Paused toggle (`cron_enabled_zero-factory-task-queue-check`) for scheduled ticks and persists durable `last_run_at`/`last_status`/`last_error` in SQLite `settings`.
- **`zero-factory-daily-stats` — Daily Activity Statistics** (24h wake-gated, **0 tokens in-process** + optional Hermes cron agent synthesis): Evaluated deterministically in dispatcher Step 4e and via `Run Now` (`scripts/zf_daily_stats.py:collect_daily_stats`), persisting durable `last_run_at`/`last_status`/`last_error`/`last_summary` in SQLite `settings`. Also registered into the Hermes cron store by `cron sync` as an agent job (`0 9 * * *`).
- **`zero-factory-improvement-scanner-{board_slug}`** (on idle, opt-in via `DEFAULT_SCAN_ON_IDLE = False`, **0 tokens when busy/cooldown/backoff**): Evaluated in dispatcher Step 4a (`dispatcher/scanner.py:evaluate_idle_scan_wake_gate`, gated by `enable_cron_scheduler`). Enforces a global 1-scanner concurrency cap, durable SQLite KV state (`last_run_at`, `last_sha`, `noop_streak`, `last_status`, `last_error`), throttled composite remote HEAD-SHA checks, and capped exponential no-op backoff (up to 24h, reset immediately on new commits or filed tasks). Manual `Run Now` bypasses `scan_on_idle` while still enforcing mutual exclusion and `max_concurrent_llm_workers`. Wakes `zf-orchestrator` (`--max-turns 25`, 600s timeout) with the exact remaining `idle_scan_max_todo` slot budget and surfaces status/suppression pills in the top-level **Cron** tab.
- **`zero-factory-po-ideation-{board_slug}`** (opt-in, default disabled, **0 tokens when suppressed**): Evaluated in dispatcher Step 4b (`dispatcher/scanner.py`, configurable cadence `6–168h`, default `24h`). Enforces a 6-gate zero-token wake-gate (enabled, no active PO/scanner worker on board and `< 1` global PO worker, no unapproved PO proposal pending, cadence elapsed, no queued `P0–P2` non-human triage/recovery work, global LLM capacity). Builds a synchronous `<= 32 KB` multi-repo pre-digest (`boards.description`, `boards.architecture`, per-repo `ROADMAP.md` / `docs/ROADMAP.md`, canonical `openwiki/quickstart.md`, recent task titles, and latest 25 `rejected_proposal` memories) and launches `zf-orchestrator` (`ZEROFACTORY_PO_IDEATION=1`, max 25 turns, 600s timeout) to file at most 1 `P3` proposal in `Human: triage` (or route into `Auto EGM` if enabled on the board).
- **`zero-factory-openwiki-update-{board_slug}`** (configurable `1–168h` cooldown, default 24h, **0 tokens - In-Process Wake-Gate**): Evaluated in dispatcher Step 4d (`dashboard/openwiki_service.py:evaluate_openwiki_wake_gate` → `run_openwiki_sync_for_board`, enabled by default on active boards and toggleable/editable in the **Cron** tab). Syncs base repo `main`, invokes `scripts/zf_openwiki_gate.py:check_openwiki_gate`, syncs `~/.openwiki/wiki-workspaces.json`, skips missing checkouts without starving other boards, and files deterministic `docs_only` `todo` refresh tasks (`source: openwiki_sync`, `docs_only: true`, `automerge` tag) for `zf-builder` on `default` quality mode—relying on dispatcher auto-stage/commit on `move ... done` rather than direct git commands, and suppressing unit/integration test automerge boilerplate.
- **`zero-factory-memory-reflect-{board_slug}`** (configurable `1–168h` cooldown, default 24h, **0 tokens when below threshold or in cooldown**): Evaluated in dispatcher Step 4c (`dashboard/memory_service.py:evaluate_auto_reflect_wake_gate`, enabled by default on active boards and toggleable/editable in the **Cron** tab). Triggers a non-blocking background Reflect pass (Git `evidence_sha` staleness check + deterministic dedup + LLM merge/supersede/archive) only when a board has `>= 40` active/needs-reverify memories or `>= 10` new memories since the last Reflect run, persisting both success and error state to SQLite `settings`.

### Hermes Cron Registration (`zf_cron_registry`)

The executor-less families have no in-process daemon: `hermes zerofactory cron sync` (CLI) and `POST /cron/sync` (dashboard "Sync All") register them into the **real Hermes cron store** of the `zf-orchestrator` profile via the `hermes cron` CLI as a subprocess (`HERMES_HOME=<active home>/profiles/zf-orchestrator`).

- **What gets registered**: `zero-factory-daily-stats` as an **agent** job (`--script zf_daily_stats.py` + a synthesis prompt — the script prints pre-computed metrics plus instructions the agent follows; schedule `0 9 * * *`). The queue-check / scanner / po-ideation / auto-reflect / openwiki-update families run in-process inside the dispatcher loop and are deliberately not registered (any legacy `zero-factory-openwiki-update-*` rows in `zf_cron_registry` are reaped on the next `cron sync`).
- **Registry as lock**: every registration is reserve-then-create — a `zf_cron_registry` row (`UNIQUE(zf_job_id)`) is reserved with `hermes_job_id NULL` before `hermes cron create`, then updated with the parsed id. A timeout or unparseable create output **keeps** the reservation (the next sync adopts the job by name instead of duplicating it); only a definitive exit-1 refusal deletes it. Concurrent adds serialize on the UNIQUE constraint.
- **Reconciliation on every sync**: jobs whose board was deleted are removed from Hermes and the registry; stale ids (jobs removed outside ZF) are re-registered; `cron_enabled_<zf_job_id>=false` unregisters the Hermes job and deletes its registry row (re-enabling re-creates it on the next sync — the job does not linger as `[paused]` in `hermes cron list`); abandoned NULL-id reservations are cleared. `GET /cron` merges registry state into the job list (builtins augmented by id; custom jobs appended as `category: "custom"`).
- **Custom jobs**: `hermes zerofactory cron add` / `POST /cron/add` register operator jobs (the `zero-factory-` prefix is reserved for built-ins); `cron remove` / `POST /cron/remove` delete them (a failed external Hermes removal still deletes the row so the registry cannot wedge).
- **Caveats**: `cron run <job_id>` triggers the built-in in-process path and is **not** a real Hermes fire (use `hermes cron run <hermes_job_id>` for that). Script health is validated by `hermes cron doctor`/run time, not at create time. Running sync from inside a `zf-*` worker profile nests the target under that profile home (v1 has no multi-profile fan-out).

---

## Deterministic Precommit Pipeline (`.zerofactory/precommit.sh`)

Before committing or opening a PR, the dispatcher runs `.zerofactory/precommit.sh [all|format|build|test|install-hook]` inside the task worktree:

1. **`format`**: Runs deterministic formatting/linting (for this repo: pinned `ruff check --fix .` and `ruff format .`, auto-bootstrapped if missing).
2. **`build`**: Compiles sources (`python3 -m compileall -q .`) and, for this repo, conditionally runs `npm run build` whenever files under `dashboard/src/` are modified so `dashboard/dist/` and `desktop/plugin.js` stay in sync.
3. **`test`**: Runs the pinned `pytest tests/ -q` suite.

If precommit fails, the dispatcher captures stdout/stderr and re-spawns `zf-builder` to fix regressions (up to 3 retries). To scaffold precommit for a new board, run:

```bash
hermes zerofactory setup-repo --board <slug>
```

---

## OpenWiki Context Optimization (`openwiki/`)

Zero Factory integrates **OpenWiki** as a native stdio MCP server (`npx -y openwiki@0.9.0 mcp --host=hermes`) pre-configured in `zf-builder` and `zf-reviewer` `config.yaml`:

- Agents read `openwiki/index.md` or query `openwiki_search` / `openwiki_read` just-in-time instead of repeatedly scanning the repository.
- Requires Node.js (`npx`) on `PATH` when enabled; Zero Factory's Python runtime and dashboard work without OpenWiki if `npx` is unavailable.
- Multi-repository boards automatically sync `~/.openwiki/wiki-workspaces.json` so sibling repos can be queried across a workspace.
- Scaffold OpenWiki for a board with:
  ```bash
  hermes zerofactory setup-openwiki --board <slug>
  ```

---

## Testing & Dashboard Build

```bash
# Run all test suites
python3 -m pytest tests/

# Run specific tiers
python3 -m pytest tests/unit/
python3 -m pytest tests/integration/
python3 -m pytest tests/e2e/

# Rebuild UI bundles (dashboard/dist/ + Tailwind v4 CSS + desktop/plugin.js for hermes webapp)
npm install
npm run build
```

`tests/unit/dashboard/test_dashboard_css.py` verifies stylesheet reproducibility and ensures `dashboard/dist/style.css` includes selectors for all variant-prefixed classes referenced by `dashboard/src/`. `desktop/plugin.js` is built by `vite.desktop.config.mjs` as an `@hermes/plugin-sdk` ESM plugin that reuses `dashboard/src/` and routes API requests through `ctx.rest` to the shared `dashboard/plugin_api.py` backend (`/api/plugins/zerofactory`).

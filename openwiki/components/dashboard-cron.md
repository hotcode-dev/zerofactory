---
type: subsystem
title: Dashboard & Automation
description: The operator and automation layer — the FastAPI dashboard REST surface (multi-repository boards with pause/disable, 13-stage task lifecycle, dispatcher start/stop controls, in-process cron jobs incl. scheduled PO ideation, OpenWiki sync with live status, and memory Reflect, FTS5 repository memory with paginated lifecycle filters, GitHub issues sync/import), the idle improvement scanner with wake-gate guardrails, task dismissal, and the deterministic No-Agent Mode wake-gate scripts.
tags: [dashboard, rest-api, cron, automation, no-agent-mode, fastapi, setup-services, gh-issues, ui-components, multi-repo, dispatch-controls, po-ideation, dismiss, auto-egm, fts5, reflect, board-disable, mobile]
sources:
  - id: openwiki-source-4942bcbe129130ccad2b7e2a
    resource: repo://__init__.py
  - id: openwiki-source-4751ad71b24eb2ac313122ba
    resource: repo://dashboard/gh_issues_service.py
  - id: openwiki-source-ed7166b96533513cf627ba0c
    resource: repo://dashboard/manifest.json
  - id: openwiki-source-4de239baa4d579276db7cf80
    resource: repo://dashboard/memory_service.py
  - id: openwiki-source-52ae51442f849fdbd57863a3
    resource: repo://dashboard/models.py
  - id: openwiki-source-ad6531284d0db039367da971
    resource: repo://dashboard/openwiki_service.py
  - id: openwiki-source-556692619b07f09e3b0370a5
    resource: repo://dashboard/precommit_service.py
  - id: openwiki-source-afe67e60bbdbffde9666707f
    resource: repo://dashboard/routes/__init__.py
  - id: openwiki-source-5dab7942415b9cbbce75f59c
    resource: repo://dashboard/routes/agents.py
  - id: openwiki-source-51d54395961048122dcc244f
    resource: repo://dashboard/routes/boards.py
  - id: openwiki-source-4d0299655ec14b97f5aaa9a7
    resource: repo://dashboard/routes/cron.py
  - id: openwiki-source-40abeef1715d8fbc4e418072
    resource: repo://dashboard/routes/dispatch.py
  - id: openwiki-source-bd5f75c9f65299ae52978752
    resource: repo://dashboard/routes/settings.py
  - id: openwiki-source-c705147b9966f3d6f300034a
    resource: repo://dashboard/routes/tasks.py
  - id: openwiki-source-a72e797a3088515aea06b91f
    resource: repo://dashboard/session_service.py
  - id: openwiki-source-9e3e91dd19f899c194f7c69e
    resource: repo://dashboard/setup_common.py
  - id: openwiki-source-197fe42963260f0e91d3bb76
    resource: repo://dashboard/src/App.jsx
  - id: openwiki-source-40df68d7b09966f5acc7b7ff
    resource: repo://dashboard/src/components/KanbanBoard.jsx
  - id: openwiki-source-bd9db10cf8ae31f7cc14e5a9
    resource: repo://dashboard/src/components/MarkdownView.jsx
  - id: openwiki-source-4ed61aeddc44827fa8135492
    resource: repo://dashboard/src/components/Modal.jsx
  - id: openwiki-source-4e30cd4a7d0804e1608dc8d2
    resource: repo://dashboard/src/components/SetupBanners.jsx
  - id: openwiki-source-2cfa5f18edc921e1b93b39fe
    resource: repo://dashboard/src/constants.js
  - id: openwiki-source-4de76aba7bda63ef687081ae
    resource: repo://dashboard/src/modals/EditBoardModal.jsx
  - id: openwiki-source-c743a3c5fa34bd1c9d851f5c
    resource: repo://dashboard/src/modals/NewTaskModal.jsx
  - id: openwiki-source-70a6fb56330050305d908a7f
    resource: repo://dashboard/src/modals/SettingsModal.jsx
  - id: openwiki-source-64a3be5f63001c9ee57ffc8a
    resource: repo://dashboard/src/modals/TaskDetailModal.jsx
  - id: openwiki-source-8258252e9b79b31153b47276
    resource: repo://dashboard/src/utils/grillParser.js
  - id: openwiki-source-19ea7bac8407464f5ece8ad5
    resource: repo://dashboard/src/views/AgentsView.jsx
  - id: openwiki-source-0df7c4ed279b69ff2c2b74cd
    resource: repo://dashboard/src/views/CronView.jsx
  - id: openwiki-source-ecd05021670a16c89458cec0
    resource: repo://dispatcher/scanner.py
  - id: openwiki-source-9f9b3c9d5afeac588f3cdae1
    resource: repo://dispatcher/scheduler.py
  - id: openwiki-source-0d153fd68e7210eb5d3be49d
    resource: repo://paths.py
  - id: openwiki-source-823a6ba05c3e376c5f6176a2
    resource: repo://profile_manager.py
  - id: openwiki-source-9f27c77f1584beee490e0abd
    resource: repo://scripts/setup_gh_issues.py
  - id: openwiki-source-20bc44fdf115b28983477777
    resource: repo://scripts/zf_openwiki_gate.py
  - id: openwiki-source-57b14ecc6ef51ae6212b15f0
    resource: repo://settings.py
  - id: openwiki-source-96922648a7db59a14c0a3b60
    resource: repo://templates/zf-orchestrator/SOUL.md
generated: { by: "hermes", at: "2026-12-26T21:23:23.215Z" }
verified:
  - by: openwiki/0.9.0
    at: 2026-12-26T21:23:23.215Z
---

# Dashboard & Automation

The operator and automation surface has three distinct but linked parts:
the **FastAPI dashboard** (REST + web UI), the **in-process cron layer**
(job families materialized and toggled through `dashboard/routes/cron.py`
and evaluated inside the dispatcher loop), and the **No-Agent Mode scripts**
(0-token deterministic wake-gates). The dashboard is where a human sees and
drives the factory; the cron layer plus the dispatcher's idle-scan logic keep
it moving with minimal LLM spend.

## Dashboard REST surface

The dashboard is a Hermes gateway route declared by
`repo://dashboard/manifest.json` — mounted at the `/zerofactory` tab,
rendered by `dist/index.js` + `dist/style.css`, with its REST backend in
`dashboard/plugin_api.py`. A companion `desktop/plugin.js` bundle (built by
`vite build --config vite.desktop.config.mjs`) serves the same UI inside the
Hermes desktop/webapp shell.

`plugin_api.py` assembles a **master FastAPI `APIRouter`** that aggregates
eight sub-routers — boards, tasks, stats, settings, dispatch, memories,
agents, and cron — wired up in
`repo://dashboard/routes/__init__.py`.

- **boards** — CRUD for project boards plus their linked repositories. A board
  is **multi-repository**: repositories are equal first-class peers linked
  one-to-many via `board_repositories` (`repo_alias`, `git_url`,
  `target_branch`, `additional_reviewer_usernames`), managed by
  `GET /boards/{slug}/repositories` and the add/update/delete variants,
  alongside `POST /boards/test-clone` to validate a git URL before linking.
  Boards also carry a **pause/disable** flag (`boards.enabled`,
  `repo://migrations/0005_board_enabled.sql`): `PATCH/PUT /boards/{slug}`
  accepts `enabled`, and disabling a board stops its running workers and
  background automation (and re-enabling re-triggers a dispatch). Disabled
  boards are skipped by the dispatcher and excluded from cron listings.
  The external-tracker endpoints are per-repo aware:
  `GET/POST /boards/{slug}/sync-gh-issues` and
  `POST /boards/{slug}/import-gh-issue` for GitHub issue synchronization and
  import, `GET /boards/{slug}/gh-issues-status` plus
  `POST /boards/{slug}/setup-gh-issues` for the GitHub issues setup flow
  (files or deduplicates a P0 `zf-builder` setup task instead of writing
  templates directly).
- **tasks** — Kanban card lifecycle (create, update, move, block, comment).
  Task creation accepts an optional explicit `task_id` and `metadata`
  (`repo://dashboard/models.py`): an existing task id returns a
  `duplicate` response with the current status instead of inserting, and
  provided metadata is merged into the stored task metadata — this supports
  deterministic external issue imports (`repo://dashboard/routes/tasks.py`).
  Creations are routed by source: `po_ideation` sources park in `triage` as
  P3/`human` (guarded by the 1-unapproved-proposal-per-board cap and
  deduplication against previously dismissed proposal titles, both 409),
  while `idle_scanner` / `openwiki_sync` sources bypass triage and spec
  approval and land directly in `todo` assigned to `zf-builder`.
  `PATCH /tasks/{task_id}`
  edits fields in one call but **refuses status changes** — status is a
  lifecycle transition with side effects owned by a single code path,
  `POST /tasks/{task_id}/move` (`move_task`), which classifies
  `blocked_reason_type` and manages the `awaiting_pr` / `close_pr` packaging
  flags (`repo://dashboard/routes/tasks.py`, `repo://paths.py`). The
  Grill-with-Docs protocol adds `POST /tasks/{task_id}/triage` (dispatches to
  `zf-orchestrator` for triage in `grill`, `egm`, or interview-free
  `auto-egm` mode) and `POST /tasks/{task_id}/interview-reply`. New lifecycle
  endpoints round out the operator surface: `POST /tasks/{task_id}/split`,
  `POST /tasks/{task_id}/recover` (routes a failure-exhausted blocked task
  back, resetting failure counters and **terminating any lingering worker
  process** before re-dispatch), `POST/PUT /tasks/{task_id}/report-bug`, and
  `POST /tasks/{task_id}/dismiss` (token-free pre-approval deletion that
  records a `rejected_proposal` board memory). The EGM release gate adds
  `POST /tasks/{task_id}/approve` and `POST /tasks/{task_id}/reject` (reject
  auto-records the human feedback as a `rejected_path` board memory via
  `memory_service.record_rejection_memory`).
- **stats** — board velocity/column metrics (`get_stats`) plus a paginated,
  filterable activity feed (`GET /activities`, `repo://dashboard/routes/stats.py`).
- **settings** — global + per-board settings. The legacy `mem0_*` memory keys
  were **removed** in v1.5.2; a new global **`max_turns`** cap (default `100`,
  `repo://settings.py`) is applied uniformly across all agents and cron jobs
  and is editable in the settings modal as "Global Max Turns". Retained keys
  include `auto_record_memory` (now FTS5-indexed), `auto_create_github_issues`,
  `allow_unattended_approvals`, `auto_start_dispatcher`, `enable_cron_scheduler`,
  `done_archive_days`, Langfuse observability, and task/inactivity timeouts
  (`repo://dashboard/routes/settings.py`, `repo://dashboard/models.py`).
  `POST /settings/profiles/sync` re-syncs the `zf-*` profile templates and skills.
- **dispatch** — dispatcher start/stop/status controls and stuck-task health
  (below).
- **cron** — list/toggle/update/reset/run of the in-process built-in jobs (below).
- **memories** — the per-board repository-knowledge substrate, now **FTS5-backed**
  (no Mem0/Qdrant dual-write). `GET /boards/{slug}/memories` returns paginated
  results (`limit`/`offset`) with lifecycle `status` filters
  (`active`/`superseded`/`needs_reverify`), `role_scope`, `category`, and a
  keyword `q` filter, plus `status_counts`/`category_counts` aggregates.
  Writes: `POST /boards/{slug}/memories`, `PUT /memories/{id}`,
  `DELETE /memories/{id}`, `DELETE /boards/{slug}/memories/superseded` (purge),
  `POST /boards/{slug}/memories/check-staleness` (zero-token Git `evidence_sha`
  sweep), and `POST /boards/{slug}/memories/reflect` (Hindsight-style
<!-- openwiki: broken internal link [/openwiki/architecture.md#repository-memory-sqlite-fts5-git-staleness--reflect] link "/openwiki/architecture.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
  consolidation) — see [Architecture](/openwiki/architecture.md#repository-memory-sqlite-fts5-git-staleness--reflect).
- **agents** — agent execution session telemetry and live specialist-profile
  status (`GET /sessions`, `GET /agents`, `POST /sessions/{id}/stop`,
  `repo://dashboard/routes/agents.py`, `repo://dashboard/session_service.py`);
  `GET /agents` computes per-profile telemetry (current task, session progress,
  last activity, actions today, stuck flag) through the shared
  `session_service.collect_agent_activity_telemetry` helper. Powering the
  unified Agents view.

The routes import with a relative/absolute fallback pattern (try `from .routes`,
then `from routes`) so the backend works both as a plugin module and when loaded
directly — a repository-wide convention.

### Dispatcher controls & background start

`dashboard/routes/dispatch.py` exposes explicit operator control over the
background loop: `POST /dispatch/run` triggers one `run_dispatch_cycle`;
`POST /dispatch/start` verifies profile readiness
(`check_setup_status`, answering with a 400 pointing at
`hermes zerofactory setup` when profiles are missing), then starts the
in-process loop (`start_background_dispatcher`,
`repo://dispatcher/scheduler.py`) — it no longer registers any Hermes cron
jobs; `POST /dispatch/stop` stops it; `GET /dispatch/status` lists in-flight
(running/blocked) tasks; and `GET /health/stuck-tasks`,
`POST /health/reap-stuck`, and `POST /tasks/{task_id}/reap` expose the
reaper's inspection and single-task reap (`repo://dashboard/routes/dispatch.py`).

The loop itself auto-starts **only when opted in**: the plugin `register()`
in `__init__.py` runs `_should_auto_start_dispatcher()`, which passes only
when `ZEROFACTORY_SKIP_DISPATCHER` / `ZEROFACTORY_DISABLE_DISPATCHER` are
unset, `zerofactory.db` exists, and the `auto_start_dispatcher` setting
(default **false**) is enabled; it then runs `init_db()` and
`start_background_dispatcher()` (`repo://__init__.py`). The
`on_kanban_dispatch_tick` hook skips with `dispatcher_disabled` when the gate
fails.

### Web UI: 4 columns, 13-stage badges, top-level Cron tab

The React dashboard groups cards into four actor columns — **Human, Todo,
Running, Done** (`repo://dashboard/src/constants.js`) — while each
card renders a stage badge from `STAGE_META`, which maps all 13 canonical
stages to an owner, icon, and urgency. `KanbanBoard.jsx` renders the columns
and cards. The dashboard is **mobile-friendly** (responsive bottom-nav
pinning, single scrollbar, search-overflow and 2-line task-title fixes), and
text selection is restored inside the desktop web plugin root. Task cards no
longer render Markdown per section (plain text), while task descriptions /
issue bodies still render through the zero-dependency `MarkdownView.jsx`. All
dashboard modals compose the shared `Modal.jsx` primitive — uniform responsive
sizing, backdrop, mobile padding, Escape-key close + body scroll lock, rendered
through the host SDK Dialog portal when available so overlays sit above the
Hermes menubar/sidebar stacking contexts.

**Cron automation is a top-level tab** (`CronView.jsx`, reached via
`activeView === "cron"` in `App.jsx`) rather than a modal: it lists every
in-process job with filter tabs (Overview / Core / Scanners / PO Ideation /
OpenWiki / Memory), a live wake-gate `suppression_reason` per job, per-job Run
Now / toggle / update / reset actions, the `enable_cron_scheduler` master
switch, an amber stale-gateway warning when the task-queue watchdog records no
tick for over 2 minutes (suggesting `hermes gateway restart`), and an
on-demand **✨ AI Summary** button that calls `POST /cron/summarize` — a
single-LLM-call digest of the live job states and wake-gates, made only when
the operator invokes it. The unified **Agents** tab (`AgentsView.jsx`, which
replaced the former separate Activities and Sessions views; the legacy
`sessions`/`activities` `activeView` values resolve to the same view) carries
three sub-tabs — **Sessions**, **Activity**, and **Memory**; the **Memory**
sub-tab (`agents/MemoryTab.jsx`) keeps the 🪞 **Reflect** action button (with
an inline status banner) that runs Hindsight-style consolidation for the
selected board via `POST /boards/{slug}/memories/reflect`, plus a memory
lifecycle status filter (`active`/`superseded`/`needs_reverify`) with status
counts backed by the paginated memories API; new memories are added through
`AddMemoryModal.jsx`. The setup-status data from `GET /dispatch/setup/status`
(`repo://dashboard/routes/dispatch.py`, which wraps
`profile_manager.check_setup_status`) also drives the dashboard's readiness
banners (`repo://dashboard/src/components/SetupBanners.jsx`): a "Zero Factory
Setup Checklist" banner, an amber "Agent Profiles Out of Sync" banner with a
one-click "🔄 Sync Profiles" button, and a "Zero Factory Plugin Update
Available" banner.

## Built-in cron jobs (in-process)

Periodic automation runs **entirely inside the dispatcher loop** — there is no
external cron daemon and **no Hermes native cron sync** (the `zf_cron_registry`
table was added by migration `0006` then dropped by `0007`; the CLI `cron sync`
command and `ensure_builtin_cron_jobs` were removed). The built-in job families
are materialized on-read from the `settings` KV table under
`cron_enabled_<job_id>` (plus `scan_on_idle_<slug>` for the scanner,
`po_ideation_interval_hours_<slug>` for PO ideation, and
`memory_reflect_cooldown_hours_<slug>` / `memory_reflect_last_*` for Reflect)
and listed, toggled, updated, reset, and triggered through
`dashboard/routes/cron.py`. The families:

- **`zero-factory-task-queue-check`** (category `core`, every 30s display) —
  the queue watchdog + dispatch cycle. Triggering it runs
  `run_dispatch_cycle`; the actual cadence is the 30s background dispatcher
  loop. It carries durable **watchdog status/pause** state
  (`task_queue_check_last_run_at` / `_last_status` / `_last_error`, written by
  `_record_watchdog_status`); a paused watchdog makes scheduled cycles skip
  with `reason = "watchdog_paused"`.
- **`zero-factory-improvement-scanner-<slug>`** (category `scanner`,
  per-board) — an **idle** scan, **disabled by default**: enabled only when the
  board's `scan_on_idle_<slug>` (or global `scan_on_idle`, or the
  `ZEROFACTORY_SCAN_ON_IDLE` env var) is true. When due it spawns a
  `zf-orchestrator` scanner worker via `spawn_board_scanner`.
- **`zero-factory-po-ideation-<slug>`** (category `po_ideation`, per-board) —
  the opt-in scheduled Product Owner ideation job (**disabled by default**,
  `6–168` hour interval, default `24`). Both the manual `Run Now` trigger and
  the dispatch cycle pass the zero-token `evaluate_po_wake_gate` before spawning.
- **`zero-factory-openwiki-update-<slug>`** (category `openwiki`, per-board) —
  the OpenWiki doc-sync schedule, driven in-dispatcher by
  `run_openwiki_sync_for_board` (which invokes the `zf_openwiki_gate.py`
  wake-gate). The listing exposes **live status** derived from the board's
  latest OpenWiki task (`running` / `queued` / `blocked` / `synced`) and a
  wake-gate `suppression_reason`.
- **`zero-factory-memory-reflect-<slug>`** (category `memory`, per-board) —
  the wake-gated **auto-Reflect** consolidation job: it runs Git `evidence_sha`
  staleness checks, deterministic dedup/junk-pruning, and an optional LLM merge
  pass only when a board accumulates **≥ 40 active or ≥ 10 new** memories
  (default `24h` cooldown, `AUTO_REFLECT_DEFAULT_COOLDOWN_HOURS`), recording
  durable `last_run_at`/`last_status`/`last_error`.

The former **`zero-factory-daily-stats`** job and `scripts/zf_daily_stats.py`
were **removed** (v1.5.x). `scripts/` now contains only `zf_openwiki_gate.py`
and `setup_gh_issues.py`. `GET /cron` reports the `enable_cron_scheduler`
master switch; the CLI mirrors this via `hermes zerofactory cron list | run
<job_id>` (no `cron sync`). Toggling a job persists `cron_enabled_<job_id>`
and — for scanners / PO ideation — kills any live process on disable.

### Idle improvement scans (in the dispatch cycle)

Beyond the on-demand trigger, the dispatch cycle itself spawns idle scans via
the shared zero-token **`evaluate_idle_scan_wake_gate`**
(`repo://dispatcher/scanner.py`), which returns `(should_run, skip_reason,
composite_sha, remaining_slots)` and enforces: board enabled, global
`enable_cron_scheduler`, per-board `scan_on_idle`, `idle_scan_max_todo`
(default 2) backlog cap, board-busy and active-scanner/PO-ideation mutual
exclusion, a base cooldown (`idle_scan_cooldown_minutes`, default 15), a
**composite-SHA change check** (`compute_board_composite_sha` — only scan when
the board's combined repo/tree SHA changed), and a **noop-streak exponential
backoff** (`idle_scan_cooldown_minutes * 2^noop_streak`, capped by
`IDLE_SCAN_MAX_BACKOFF_SECONDS`) so repeated no-op scans back off. When the
gate passes the cycle calls `spawn_board_scanner` for the board
(`repo://dispatcher/scheduler.py`). Tasks the scanner files queue directly into
`todo` assigned to `zf-builder`, so the dispatcher claims them on a subsequent
cycle rather than parking them in `triage`. The scanner prompt also carries a
deduplication context (`_build_scanner_dedup_context`) and an explicit rule
never to file a task that duplicates an open PR or non-done task.
`reap_active_scanners` keeps the scanner and PO ideation PID tables honest
across restarts by reaping dead PID files and enforcing the 600s wall-clock cap.

## No-Agent Mode scripts (0-token automation)

One deterministic script remains, emitting the `wakeAgent` signal Hermes uses
to skip the LLM run entirely:

- **`scripts/zf_openwiki_gate.py`** — the OpenWiki doc-sync wake-gate. It
  skips (`wakeAgent: false`, 0 tokens) when `openwiki/` is missing, the
  working tree is dirty, or HEAD has not advanced past the last
  `docs(openwiki)` sync point; when non-doc commits landed it
  deterministically creates **one** P2 `todo` task for `zf-builder` via
  `create_openwiki_task` — stamped with the `["automerge", "cat:documentation"]`
  tags — and the filed task carries the `automerge` tag so it can auto-merge
  after review. The script always exits 0, so the LLM run is suppressed either
  way. It is also invoked **in-process** by the dispatcher each cycle through
  `run_openwiki_sync_for_board` (`repo://dashboard/openwiki_service.py`), which
  resolves the board repo, syncs `main`, runs `check_openwiki_gate`, and records
  durable per-board status.

This design is what lets Zero Factory run 24/7 while spending near-zero tokens
on the background checks that fire inside the 30s loop.

## Setup services (OpenWiki & precommit)

Three setup services detect when a board repository lacks the standard Zero
Factory artifacts and file a **P0 setup task** for `zf-builder`:

- `openwiki_service.py` — detects the absence of `openwiki/` for a repository
  and keys off the machine-readable ledger `openwiki/.page-manifest.json`
  (its `OPENWIKI_PAGE_MANIFEST_RELPATH` constant), not the generated
  `index.md`. It is multi-repo aware and also hosts the in-dispatcher
  OpenWiki sync (`run_openwiki_sync_for_board`, `evaluate_openwiki_wake_gate`,
  `get_openwiki_cron_config`).
- `precommit_service.py` — detects a missing `.zerofactory/precommit.sh`.
- `gh_issues_service.py` — files the P0 GitHub-issue-templates setup task whose
  prompt runs `python3 scripts/setup_gh_issues.py --path . --align`.

All three route through the shared `setup_common.py` helpers with per-flow
dedup keys — `setup:openwiki`, `setup:precommit`, `setup:gh-issues` — so a
superseded task is replaced rather than duplicated. Deduplication is
deliberately **active-only** (`triage`/`todo`/`running`): `blocked` means
"awaiting human merge", so a finished-but-unmerged setup task must not dedup.

> **Native-cron, not GitHub Actions.** These setup services file a `zf-builder`
> task that runs natively through the Zero Factory dispatcher + in-process cron.
> They do **not** emit `.github/workflows/openwiki-update.yml` or `CLAUDE.md`.
> The OpenWiki setup prompt instructs the worker to delete them if a tool ever
> produces them (`repo://dashboard/openwiki_service.py`).

## Relationships

Upstream: the dashboard exposes the same durable SQLite substrate the
<!-- openwiki: broken internal link [/openwiki/components/dispatcher.md] link "/openwiki/components/dispatcher.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
[Dispatch Engine](/openwiki/components/dispatcher.md) mutates, and the
dispatch/cron routes call `run_dispatch_cycle` and `spawn_board_scanner`
directly. Downstream: setup services file tasks that the dispatcher
provisions a worktree and worker for. Rules for building on this layer
<!-- openwiki: broken internal link [/openwiki/conventions.md] link "/openwiki/conventions.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
live in [Conventions](/openwiki/conventions.md); the big picture in
<!-- openwiki: broken internal link [/openwiki/architecture.md] link "/openwiki/architecture.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
[Architecture](/openwiki/architecture.md).

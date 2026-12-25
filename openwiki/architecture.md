---
type: architecture
title: Zero Factory Architecture
description: High-level map of the Zero Factory Hermes plugin — subsystem contracts, the centralized 13-stage task state machine, the dispatcher control loop (which now also hosts all in-process periodic automation), durable SQLite persistence with an FTS5-indexed board-memory substrate, board pause/disable, and the stateless-worker / stateful-substrate handoff model.
tags: [architecture, system-design, kanban, dispatcher, state-machine, persistence, hermes-plugin]
verified:
  - by: openwiki/0.9.0
    at: 2026-12-25T21:23:24.174Z
sources:
  - id: openwiki-source-4942bcbe129130ccad2b7e2a
    resource: repo://__init__.py
  - id: openwiki-source-9ab161c6e9774cf771b19ced
    resource: repo://.zerofactory/precommit.sh
  - id: openwiki-source-594f18a4ed0f4f061e35fdc9
    resource: repo://dashboard/db.py
  - id: openwiki-source-4de239baa4d579276db7cf80
    resource: repo://dashboard/memory_service.py
  - id: openwiki-source-52ae51442f849fdbd57863a3
    resource: repo://dashboard/models.py
  - id: openwiki-source-ad6531284d0db039367da971
    resource: repo://dashboard/openwiki_service.py
  - id: openwiki-source-51d54395961048122dcc244f
    resource: repo://dashboard/routes/boards.py
  - id: openwiki-source-4d0299655ec14b97f5aaa9a7
    resource: repo://dashboard/routes/cron.py
  - id: openwiki-source-c705147b9966f3d6f300034a
    resource: repo://dashboard/routes/tasks.py
  - id: openwiki-source-78d773f851580c376cac002d
    resource: repo://dispatcher/config.py
  - id: openwiki-source-e9d50a52581348b013457083
    resource: repo://dispatcher/context_builder.py
  - id: openwiki-source-e7a6784a6e1f7f421dd572ed
    resource: repo://dispatcher/reaper.py
  - id: openwiki-source-ecd05021670a16c89458cec0
    resource: repo://dispatcher/scanner.py
  - id: openwiki-source-9f9b3c9d5afeac588f3cdae1
    resource: repo://dispatcher/scheduler.py
  - id: openwiki-source-0445f3be32f0f8efe9dfeca4
    resource: repo://dispatcher/slop_gate.py
  - id: openwiki-source-1cbc0eb99c8b57cd43185064
    resource: repo://dispatcher/state_machine.py
  - id: openwiki-source-b73a2eae57b810a3ad15196e
    resource: repo://dispatcher/worker_spawner.py
  - id: openwiki-source-992af5f6e480f39b3a3a184e
    resource: repo://issues/importer.py
  - id: openwiki-source-73f3b62839035304ececba97
    resource: repo://migrations/0001_initial_schema.sql
  - id: openwiki-source-8e0fdf7a8e14a569f33ebb72
    resource: repo://migrations/0002_board_quality_mode.sql
  - id: openwiki-source-71ba2fea36c6197eeab7089c
    resource: repo://migrations/0003_po_ideation_and_auto_egm.sql
  - id: openwiki-source-c932371fd7e28cba989b98c1
    resource: repo://migrations/0004_memory_fts5_and_reflect.py
  - id: openwiki-source-03b90f4b15d419e77f41196f
    resource: repo://migrations/0005_board_enabled.sql
  - id: openwiki-source-d0969c62d4cc80ee65418d26
    resource: repo://migrations/0007_drop_cron_registry.sql
  - id: openwiki-source-2feae2067f9a49cc4d8f2150
    resource: repo://migrations/runner.py
  - id: openwiki-source-0d153fd68e7210eb5d3be49d
    resource: repo://paths.py
  - id: openwiki-source-81127d20a2ccc07b7626fc4e
    resource: repo://plugin.yaml
  - id: openwiki-source-823a6ba05c3e376c5f6176a2
    resource: repo://profile_manager.py
  - id: openwiki-source-20bc44fdf115b28983477777
    resource: repo://scripts/zf_openwiki_gate.py
  - id: openwiki-source-497e0be528fe500aae09f1e5
    resource: repo://templates/zf-builder/config.yaml
generated: { by: "hermes", at: "2026-12-25T21:23:24.174Z" }
---

# Zero Factory Architecture

Zero Factory is a self-contained **Hermes Agent plugin** (see `repo://plugin.yaml#L1-L8`)
that runs a 24/7 multi-agent software factory. Four specialist agent profiles
— `zf-orchestrator`, `zf-goldfish`, `zf-builder`, `zf-reviewer` — operate on
a durable Kanban board; a dispatcher provisions isolated Git worktrees,
spawns the right specialist, enforces a deterministic precommit gate, opens
GitHub PRs, and routes work through review rounds until a human merges (or
an optional auto-merge — board-level or task-level `automerge` tag — does
it). Triage work for complex or multi-repo goals flows through a sequential
Elephant-Goldfish Model (EGM) pipeline: `zf-orchestrator` drafts the
specification, `zf-goldfish` audits it in a zero-context session, and a human
operator releases it. Two opt-in accelerators extend triage: a standalone
**Auto EGM** mode (interview-free drafting plus deterministic Goldfish verdict
capture) and scheduled **PO ideation** (a per-board cron that files at most
one P3 product proposal from operator-owned sources); declined proposals are
removed through a token-free `dismiss` workflow (see
<!-- openwiki: broken internal link [/openwiki/components/dashboard-cron.md] link "/openwiki/components/dashboard-cron.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
[Dashboard & Automation](/openwiki/components/dashboard-cron.md) and
<!-- openwiki: broken internal link [/openwiki/components/dispatcher.md] link "/openwiki/components/dispatcher.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
[Dispatch Engine](/openwiki/components/dispatcher.md)).

The architecture deliberately follows **stateless workers, stateful substrate**:
durable state lives in Git worktrees, GitHub PR comments, the Kanban
SQLite database, and an FTS5-indexed board-memory substrate — not in any agent's
conversation memory. Each handoff spawns a brand-new agent session, keeping
context windows small and preventing "ghost-code" hallucination across
review rounds.

ZF profiles are deliberately **skill-sterile**: provisioning and config sync
(`hermes zerofactory setup` / `sync-profiles`) disable autonomous skill
creation and background curation in every `zf-*/config.yaml`
(`skills.creation_nudge_interval: 0`, `curator.enabled: false`, stale
`skills.write_approval` removed, sibling `skills`/`curator` keys preserved —
`repo://profile_manager.py`; the shipped templates carry the same
guards, `repo://templates/zf-builder/config.yaml`), and the plugin's
`pre_tool_call` hook hard-blocks the `skill_manage` tool inside zf-* profile
sessions — directing learnings to board memory or repo docs instead — while
`skills_list` / `skill_view` stay read-only and root/non-zf profiles are
unaffected (`repo://__init__.py`, `repo://plugin.yaml`).

## Subsystem map

| Subsystem | Responsibility | Entry |
|---|---|---|
| Plugin shell / CLI | Registers CLI, profiles, hooks with Hermes | `repo://__init__.py` |
| State machine | Canonical task stages, status transitions, assignee resolution | `repo://dispatcher/state_machine.py` |
| Dispatcher | Task claiming, worktrees, worker spawn, precommit, PRs | `repo://dispatcher/scheduler.py` |
| In-process periodic automation | Task-queue watchdog + dispatch cycle, per-board idle improvement scanner, opt-in per-board PO ideation, per-board OpenWiki doc-sync, and per-board auto-Reflect — all run inside the dispatcher loop, no external cron daemon | `repo://dashboard/routes/cron.py` |
| Dashboard | FastAPI REST + services (db, models, setup services, FTS5 memory) | `repo://dashboard/plugin_api.py` |
| Issues import | GitHub issue → Kanban task ingestion (dedup, priority, board resolution), plus dashboard sync/import endpoints and deterministic setup flows | `repo://issues/importer.py` |
| Profile management | Auto-provisioning of `zf-*` profiles; disables autonomous skill updates | `repo://profile_manager.py` |
| Repository memory | SQLite `board_memories` + FTS5 full-text index with Git-anchored staleness and Hindsight-style Reflect consolidation | `repo://dashboard/memory_service.py` |
| Anti-slop gate | Zero-token deterministic diff hygiene checks (debugger residue, placeholder comments, skipped tests, large-diff warning) that gate packaging before commit/PR | `repo://dispatcher/slop_gate.py` |

External issue ingestion flows through the `issues/` package (GitHub-only):
`hermes zerofactory import-gh-issue` fetches a GitHub issue, normalizes it
into an `ExternalIssue` (labels drive deterministic priority and category
inference), and `import_external_issue` resolves the target board, derives a
deterministic task id and an `issue:`-prefixed dedup key, and creates the
Kanban task (`repo://issues/importer.py`). Each imported task also
carries a deterministic normalized `source` tag (`<source>_issue`, e.g.
`github_issue`) in its metadata so downstream routing can distinguish
ingestion provenance. `import-gh-issue --sync`
bulk-imports all open issues flagged with the AI request label, and
`hermes zerofactory setup-gh-issues` provisions tracker integration for a
board. The dashboard also exposes REST endpoints that drive the same
synchronization and import flows. The stored `external_issue` metadata is
later read back by the dispatcher so the PR it opens for the task
links the source issue (`Fixes #42`). See
<!-- openwiki: broken internal link [/openwiki/components/issues-importer.md] link "/openwiki/components/issues-importer.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
[External Issue Import](/openwiki/components/issues-importer.md).

## The 13-stage state machine

The Kanban UI shows four actor columns — Human, Todo, Running, Done
(`repo://dashboard/src/constants.js`) — but each card carries a
finer-grained **13-stage** classification (`triage`, `interview`,
`spec_approval`, `awaiting_merge`, `blocked`, `grill`, `spec_draft`,
`spec_audit`, `building`, `review`, `recovery`, `packaging`, `done`; the
five Human-column stages are `HUMAN_STAGES`) that maps to the five storage
statuses (`triage`, `todo`, `running`, `blocked`, `done`)
(`repo://paths.py`).

`resolve_status_assignee` deterministically derives the canonical assignee
for a target status (e.g. `blocked` goes to `zf-builder` only when
`blocked_reason_type = "changes-requested"`, otherwise `human`; `todo` is
restricted to `zf-builder` / `zf-reviewer` / `zf-goldfish`), and
`derive_task_stage` computes the stage from status + assignee +
`pr_url` + metadata (`repo://paths.py`).

Every status change funnels through **one** primitive: `transition_task`
(`repo://dispatcher/state_machine.py`). It (1) validates the
transition against the `VALID_TRANSITIONS` graph — notably `done` only
transitions back to `triage` (rework), and non-human agents are rejected
from any edge outside the graph (`InvalidStateTransitionError`) — and
(2) runs a two-phase commit: **Phase 1** tears down OS resources *outside*
the DB transaction (terminate the old worker when a human/system actor exits
`running` or when switching workers within `running`, and clear process
artifacts otherwise — an agent actor (`zf-*`) exiting `running` deliberately
leaves the worker process alive so it can finish its own packaging handoff),
and **Phase 2**
atomically updates status, assignee, `worker_pid`, `started_at`,
`blocked_reason`, and metadata (clearing failure counters, `awaiting_pr`,
`triage_phase`, etc. as the target state requires), then logs a
`task_activity` row. Human actors additionally clear stale failure/blocked
metadata. This makes the reaper, scheduler, and dashboard `move_task`
agree on every transition's side effects.

## Control / data flow

The core loop is `run_dispatch_cycle`, which acquires a process-level exclusive
file lock before mutating state so concurrent cycles are serialized
(`repo://dispatcher/scheduler.py`). Each cycle unblocks due tasks
(promoting them to `todo`), claims `todo` tasks under the board and global
concurrency caps, provisions an isolated Git worktree per task, spawns the
assigned specialist's Hermes worker, and — when the worker finishes — keeps the
task in `running` with `awaiting_pr` set so the deterministic packaging phase
(precommit → commit → push → PR → reviewer) can package it; only after a
terminal close (merge, auto-merge, human close, or PR archive) does the task
leave the packaging phase. The same cycle also evaluates each enabled board's
periodic wake-gates and spawns at most one worker per family when due: the
per-board PO ideation gate (`repo://dispatcher/scheduler.py`), the idle
improvement-scanner gate (`evaluate_idle_scan_wake_gate` in
`repo://dispatcher/scanner.py`), the wake-gated auto-Reflect memory gate
(`evaluate_auto_reflect_wake_gate` in `repo://dashboard/memory_service.py`),
and the deterministic OpenWiki doc-sync gate (`evaluate_openwiki_wake_gate` /
`run_openwiki_sync_for_board` in `repo://dashboard/openwiki_service.py`).
Disabled boards (`boards.enabled = 0`) are skipped everywhere. A background
reaper audits and cleans up hung workers.

Worker spawning is deliberately isolated: `spawn_agent_worker` launches
`hermes -p <assignee> ... --cli chat -q <prompt>` as a detached
subprocess with the child env's `HERMES_HOME` pinned to the active Hermes
home (`--yolo --accept-hooks` are appended only when the
`allow_unattended_approvals` setting is enabled, and `quality_mode = "thorough"`
boards additionally get per-role `--reasoning` / `--max-turns` floor overrides
resolved by `resolve_thorough_worker_overrides`,
`repo://dispatcher/config.py`; Auto EGM and PO ideation workers always
resolve to effective quality mode `default` regardless of the board setting,
`repo://dispatcher/scheduler.py`). A **centralized global `max_turns` cap**
(default `100`, `DEFAULT_MAX_TURNS` in `repo://settings.py`) is applied
uniformly across all spawned agent workers and background cron jobs via
`get_global_max_turns` / `resolve_worker_max_turns`
(`repo://dispatcher/config.py`), then the spawner correlates the new `session_id`
against the profile's `state.db` through the shared
`resolve_profile_state_db` helper
(`repo://dispatcher/worker_spawner.py`). The prompt is pre-digested in Python before the agent wakes —
`digest_reviewer_git_context` pre-computes the git log, diffstat, and a bounded
diff (default 400 lines / 24000 chars via `max_diff_lines` / `max_diff_chars`)
so the reviewer does not burn turns on exploratory `git` calls; its
merge-base resolution and lock/min-file exclusion pathspecs are shared with the
anti-slop gate (`_resolve_merge_base`, `EXCLUDED_DIFF_PATHSPECS` in
`repo://dispatcher/slop_gate.py`) and it embeds the diff-hygiene scorecard via
`build_diff_hygiene_scorecard` (`repo://dispatcher/context_builder.py`).
`digest_board_memories_context` retrieves the most relevant board-memory
entries via SQLite FTS5 + file-scope matching into the same prompt so agents do not repeat past mistakes
(`repo://dispatcher/context_builder.py`).

## Self-healing & autonomous recovery

Worker-failure handling is retry-oriented: a crashed or vanished worker
increments `worker_failure_retries` and routes back to `todo` for re-spawn up
to the retry budget. When the budget is exhausted and the task's assignee is
not `zf-orchestrator`, the reaper routes it to `todo` with
`triage_phase = "recovery"` for **one** autonomous diagnostic attempt by
`zf-orchestrator` (gated on `orchestrator_recovery_count < 1`); a second
exhaustion — or any exhaustion of the orchestrator itself — parks the task in
`blocked` with `permanently_blocked` for a human. Triage/EGM/Goldfish tasks
are excluded from recovery routing entirely and park with
`blocked_reason_type = "human-gate"`; builder/reviewer exhaustion parks with
`"stuck"` (`repo://dispatcher/reaper.py`, deduplicated into the
shared `_transition_exhausted_worker` helper). A clean `zf-reviewer`
exit that recorded no verdict (no `block --reason approved|changes-requested|
human-gate`) is not retried: the reaper parks the task in `blocked` with
`blocked_reason_type = "human-gate"` and the reason *"Reviewer exited without
recording a verdict; awaiting human review"*, deliberately clearing `awaiting_pr`
so the task never re-enters the packaging phase
(`repo://dispatcher/reaper.py`). The orchestrator then acts
via `hermes zerofactory recover <task_id> [--guidance ...]` (back to
`zf-builder`), `report-bug` (internal defect → GitHub issue + `blocked`), or
`block` (human gate) — all surfaced through the dashboard's `recover` /
`report-bug` endpoints
(`repo://dashboard/routes/tasks.py`).
Agent recovery is guarded: the `recover` endpoint rejects recovery of
unapproved triage/EGM tasks and caps recovery to one attempt per task
(`repo://dashboard/routes/tasks.py`). Human task recovery additionally
**terminates any lingering worker process** for the task before re-dispatch
(`repo://dashboard/routes/tasks.py`), so a stale worker can never clobber the
recovered task. Exits that happen *after* a handoff are preserved: when a worker
process exits after the task has already moved on (`todo`/`done`/`blocked`/`triage`, or `running` with `awaiting_pr` set — the packaging phase), the reaper only clears the process artifacts (`worker_pid`, `session_id`, `started_at`) instead of re-routing, so an exit-130 handoff never clobbers packaging state (`repo://dispatcher/reaper.py`).

## Durable persistence (the substrate)

All durable state is an embedded SQLite database in **WAL mode** (set during
`init_db`) with `foreign_keys=ON` enabled on every connection
(`repo://dashboard/db.py`):
the main `get_db_conn` connection uses a 15s `busy_timeout` and a 30s
connect timeout. The schema is created by numbered migrations tracked in
`schema_migrations` (`repo://migrations/runner.py`); `0001_initial_schema.sql` defines the base
schema, `0002_board_quality_mode.sql` adds the per-board `quality_mode`
column, `0003_po_ideation_and_auto_egm.sql` adds the per-board
`auto_egm_enabled` flag (default off) that routes newly created non-external
triage tasks into standalone Auto EGM at creation time,
`0004_memory_fts5_and_reflect.py` adds the FTS5 memory index + Reflect lifecycle
columns, and `0005_board_enabled.sql` adds the per-board `enabled` pause/disable
flag. `init_db` short-circuits on repeat calls for the same DB path and
skips migrations entirely when none are pending
(`repo://dashboard/db.py`).

The core schema defines:

- **`boards`** — one row per project board (the explicit user-defined slug)
  with an `automerge` flag (`repo://migrations/0001_initial_schema.sql`),
  a per-board `quality_mode` (`'default' | 'thorough'`,
  `repo://migrations/0002_board_quality_mode.sql`) that raises the worker
  reasoning/turn floors and the PR review round cap, a per-board
  `auto_egm_enabled` flag (`repo://migrations/0003_po_ideation_and_auto_egm.sql`), a per-board
  `enabled` flag (`repo://migrations/0005_board_enabled.sql`; `1` = active,
  `0` = paused/disabled — disabled boards are skipped by the dispatcher and
  excluded from cron listings), and per-board settings. Boards no longer carry a single repository `git_url`:
  repositories are first-class peers linked one-to-many via
  `board_repositories` (`repo://migrations/0001_initial_schema.sql`).
- **`board_repositories`** — the multi-repository linkage: `board_slug`,
  `repo_alias`, `git_url`, `target_branch`, and
  `additional_reviewer_usernames` per repo. Each task targets one
  `repo_alias`; sibling repositories on the same board check out side-by-side
  in the workspace.
- **`tasks`** — the Kanban cards: status, assignee, priority, `repo_alias`,
  workspace path/kind, branch, `pr_url`, and a `metadata` JSON column, keyed by
  `id` and scoped by `board_slug`.
- **`task_links`** — parent/child dependency edges that gate promotion.
- **`task_comments` / `task_activity`** — the durable handoff trail and audit
  log.
- **`settings`** — key/value global configuration, including
  `max_turns` (the centralized worker/cron turn cap, default `100`),
  `max_active_tasks`, `max_concurrent_llm_workers`,
  `auto_create_github_issues`, `allow_unattended_approvals`,
  `auto_start_dispatcher`, `enable_cron_scheduler`, `auto_record_memory`,
  Langfuse observability keys, and task/inactivity timeouts
  (`repo://settings.py`). The legacy `mem0_*` keys were removed in v1.5.2.
- **`board_memories`** — the per-board repository-knowledge substrate
  (category, content, tags, author) that the dispatcher pre-digests into every spawned
  worker's prompt so agents never repeat past mistakes. Since v1.5.2 it also
  carries lifecycle and scoping columns — `status`
  (`active` / `superseded` / `needs_reverify`), `role_scope`, `scope_paths`,
  `evidence_sha`, `superseded_by`, `last_verified_at`
  (`repo://migrations/0004_memory_fts5_and_reflect.py`) — and is indexed by an
  external-content **FTS5** virtual table `board_memories_fts` with sync
  triggers, replacing the former Mem0/Qdrant vector store.

Because the database and worktrees are the source of truth, any worker can be
killed and re-spawned without losing progress — the substrate survives the
session.

### Repository memory: SQLite FTS5, Git staleness & Reflect

On top of SQLite, `dashboard/memory_service.py` provides the repository-memory
substrate natively — no external vector database. Retrieval
(`search_board_memories`) ranks `board_memories` rows by **FTS5 BM25** full-text
match, **file-path overlap** (`scope_paths` vs the task's touched paths), and
recency, with **role scoping** (`role_scope`) so a memory can target a single
agent profile. Memories are **Git-anchored**: each records an `evidence_sha`
(the repo HEAD when it was verified) and `last_verified_at`, and
`check_memory_staleness` flags memories whose evidence commit no longer matches
the current tree as `needs_reverify` (zero tokens). A **Hindsight-style Reflect**
consolidation pass (`reflect_board_memories`) merges duplicates, prunes junk,
and supersedes stale entries — first deterministically, then optionally via a
bounded LLM pass bound to the configured Hermes endpoint with per-profile
scoped secret lookups. A wake-gated **auto-Reflect** cron
(`zero-factory-memory-reflect-<slug>`, `repo://dashboard/memory_service.py`)
runs this in the background when a board accumulates ≥ 40 active or ≥ 10 new
memories (default 24h cooldown), and is driven from the dispatch cycle.
Relevant memories are pre-digested by the dispatcher into `zf-builder` and
`zf-reviewer` prompts, and automated background extraction records lessons on
task completion / PR merge.

## Task status taxonomy & the packaging phase

The task status is strictly **`triage`, `todo`, `running`, `blocked`,
`done`** — the legacy `ready` column was retired (its migration, which folded
stranded `ready` rows into `todo`, was itself removed as dead code
(`repo://migrations/0001_initial_schema.sql`,
`repo://dashboard/models.py`)). Status changes have exactly one code path:
`move_task` on the dashboard (`repo://dashboard/routes/tasks.py`),
reached by `POST /tasks/{id}/move` and `hermes zerofactory move`; `PATCH
/tasks/{id}` refuses a status change with a 400 pointing the caller back to the
move endpoint. `move_task` (and every other transition) applies through the
`transition_task` state-machine primitive described above.

`done` is **strictly terminal**: the moment an agent actor (builder/reviewer)
reports completion the task deliberately stays `running` and is marked
`metadata["awaiting_pr"] = true` — the *packaging phase* — during which the
dispatcher runs the deterministic pipeline (precommit → anti-slop gate →
commit → push → PR → route to reviewer) via `_package_and_open_pr`
(`repo://dispatcher/scheduler.py`). After the precommit check, a
zero-token deterministic **anti-slop gate** (`run_deterministic_slop_gate` in
`repo://dispatcher/slop_gate.py`, wired in at
`repo://dispatcher/scheduler.py`) blocks leftover debuggers,
placeholder `TODO`/`FIXME`/`XXX`/`HACK` comments, and skipped tests; it also
raises an error on assertion-free newly added test functions, on production
code adding more than 20 net lines (`DEFAULT_UNTESTED_PROD_LINE_THRESHOLD`)
without any test lines (overridable per task via the `skip_untested_check`
metadata flag or the `ZEROFACTORY_SKIP_UNTESTED_CHECK` env var), and on any
modification of files named in the task spec's "Do Not Touch" / "Non-Goals"
section (`extract_do_not_touch_patterns` / `_matches_do_not_touch`,
`repo://dispatcher/slop_gate.py`). The former hard net-line budget
(`DEFAULT_MAX_DIFF_LINES` / `diff_budget_exceeded`) was **removed**; a large
diff is now only a **warning** at `DEFAULT_WARN_NET_LINES` (1000) net lines or
`DEFAULT_WARN_FILES` (12) files (`repo://dispatcher/slop_gate.py`). The gate is
invoked with the resolved board target branch plus the task's spec/description
text so spec boundaries are enforced even on paths excluded from the diff. A
failure routes back through `_handle_precommit_failure`, and the gate's
`build_diff_hygiene_scorecard`
(`repo://dispatcher/slop_gate.py`) is pre-digested into the `zf-reviewer`
prompt. Only a terminal event (a human closing the task, a merged PR, an
auto-merge, or a PR archive via `close_pr`) clears the flag and finalizes the
task through `_finalize_terminal_done`, which never commits, pushes, or
re-opens review (`repo://dispatcher/scheduler.py`). Blocked tasks carry a
canonical `metadata["blocked_reason_type"]` classified by
`normalize_blocked_reason_type` into `changes-requested`, `approved`,
`human-gate`, or `stuck` (stamped by the dispatcher when a retry budget is
exhausted; any other free-text reason falls through to
`human-gate`), so downstream routing is deterministic instead of
prose-matching (`repo://paths.py`). The packaging phase itself now
carries its own retry budget: repeated git/PR failures during
`_package_and_open_pr` increment `metadata["packaging_retries"]` and store
`metadata["last_packaging_error"]`; after 3 attempts the task is parked in
`blocked` with `blocked_reason_type = "stuck"` and assignee `human`
(`repo://dispatcher/scheduler.py`), and the `recover` endpoint
resets both fields alongside the other failure counters
(`repo://dashboard/routes/tasks.py`).

## Sequential EGM triage pipeline

Complex triage work runs through a sequential Elephant-Goldfish Model (EGM)
pipeline with a strict 1-worker cap so it never starves implementation
tasks: the claim query counts running `zf-orchestrator` / `zf-goldfish`
tasks plus active PO ideation workers and defers another triage claim while
the cap is reached (`repo://dispatcher/scheduler.py`), and stamps `triage_phase` as
the claim lands — `elephant_drafting` for `zf-orchestrator` (setting
`egm = true` when the task is multi-repo, `category == "epic"`, or already
flagged) and `goldfish_auditing` for `zf-goldfish`
(`repo://dispatcher/scheduler.py`). Phase transitions are
deterministic reaper side effects, not agent decisions: when the
`zf-orchestrator` drafting worker exits cleanly the reaper promotes the task
to `todo` assigned to `zf-goldfish` with `triage_phase = "goldfish_auditing"`,
and when the `zf-goldfish` audit worker exits it parks the task back in
`triage` assigned to `human` with `triage_phase = "human_approval"` and
`awaiting_approval = true`
(`repo://dispatcher/reaper.py`). Each phase runs in a brand-new
zero-context session (the goldfish audit prompt carries no drafting
conversation).

The release gate is human-only. `POST /tasks/{id}/approve` (or `hermes
zerofactory approve <task_id> [--split]`) promotes a single-repo task to
`todo` or splits a multi-repo one into linked `todo` children
(`repo://dashboard/routes/tasks.py`); `POST /tasks/{id}/reject`
(or `hermes zerofactory reject <task_id> --feedback "..."`) bumps
`revision_count` and routes the spec back to `zf-orchestrator` in
`elephant_drafting` — at most 2 revision rounds, after which the task is
blocked for a human with `blocked_reason_type = "human-gate"`
(`repo://dashboard/routes/tasks.py`); rejecting also auto-records the
human's feedback as a `rejected_path` board memory so future runs avoid the
same mistake (`repo://dashboard/routes/tasks.py`,
`repo://dashboard/memory_service.py`). The full protocol is
documented in `repo://docs/designs/sequential_egm_triage.md`.

### Standalone Auto EGM & deterministic verdict capture

**Auto EGM** runs the EGM pipeline without the human interview:
`zf-orchestrator` drafts one specification carrying an explicit
`## Assumptions & Reversible Defaults` section (no Grill pause), then a
single zero-context `zf-goldfish` audit runs, and the task parks in
`Human: spec_approval` with pinned assumption/verdict banners. Trigger it
per card with `hermes zerofactory triage <task_id> --mode auto-egm` (or
`POST /tasks/{id}/triage` with `mode=auto-egm`), which stamps
`metadata.egm = true`, `metadata.auto_egm = true`, and
`triage_phase = "elephant_drafting"`
(`repo://dashboard/routes/tasks.py`). Boards with
`auto_egm_enabled = 1` (`repo://migrations/0003_po_ideation_and_auto_egm.sql`)
additionally route newly created non-external `triage` tasks into Auto EGM at
creation time, subject to a per-board WIP cap of 2 in-flight
`spec_draft`/`spec_audit`/`spec_approval` tasks (`AUTO_EGM_BOARD_WIP_CAP`,
`repo://dashboard/routes/tasks.py`). Auto EGM and PO ideation
workers always run with effective quality mode `default`.

Because `zf-goldfish` stays `terminal`-disabled (read-only), its verdict is
captured deterministically by the reaper: on clean exit the reaper harvests
the final assistant message from the Goldfish profile's Hermes `state.db`
(`_harvest_goldfish_audit`, with fallback session resolution by the
`Task ID: <id>` title marker, then message content, then cwd),
parses the canonical
`### SPEC AUDIT: APPROVED | REVISION REQUESTED` line (`_parse_goldfish_verdict`,
failing closed to `verdict = "unparseable"` with `has_blockers = true` when
missing or ambiguous), persists the structured result into
`metadata["goldfish_audit"]` plus a `task_comments` audit entry, and parks the
task in `triage`/`human` with `triage_phase = "human_approval"` and
`awaiting_approval = true`
(`repo://dispatcher/reaper.py`). A `REVISION REQUESTED` verdict is **not**
immediately human-gated: when `goldfish_revision_count < MAX_GOLDFISH_AUTO_REVISIONS`
(2) the reaper auto-routes the task back to `zf-orchestrator` in
`elephant_drafting` (stamping a `spec_auto_revision` activity row) for an
automatic revision round, and only after the auto-revision budget is exhausted
does it park for a human (`repo://dispatcher/reaper.py`). An Auto EGM draft that exits
without saving a fresh specification is parked directly for human review with
an `unparseable` audit banner
(`repo://dispatcher/reaper.py`).

### Scheduled PO ideation & the dismiss workflow

Each board can opt in to scheduled **Product Owner (PO) ideation** (disabled
by default): a per-board cron persisted in the SQLite `settings` KV
(`po_ideation_interval_hours_<slug>` — 6–168h, default 24h;
`cron_enabled_zero-factory-po-ideation-<slug>`), restart-safe via durable
last-run state and a 600s wall-clock timeout reaper
(`repo://dispatcher/scanner.py`). The dispatch cycle and
`POST /cron/{id}/run` share a zero-token wake gate (`evaluate_po_wake_gate`)
enforcing: global `enable_cron_scheduler`, board opt-in, cadence, **zero
unapproved `po_ideation` proposals on the board**, per-board mutual exclusion
with the improvement scanner plus a global 1-PO-worker cap, board idleness,
the global LLM-worker cap, and queued high-priority triage precedence
(`repo://dispatcher/scanner.py`). The spawned `zf-orchestrator`
worker is grounded only in operator-owned sources — board
description/architecture, `ROADMAP.md`, and linked-repo/OpenWiki digests
capped at 32 KB (`build_po_ideation_digest`,
`repo://dispatcher/context_builder.py`) — and files at most one
creation-time `P3` proposal via `hermes zerofactory create` under
`ZEROFACTORY_PO_IDEATION=1` (or exits `no_proposal`)
(`repo://__init__.py`).

Declining a proposal is token-free: `POST /tasks/{id}/dismiss` and
`hermes zerofactory dismiss <task_id> [--reason "..."]` delete a pre-approval
task (refused with 400 once approved or implementation has started) after
recording a `category = "rejected_proposal"` entry in `board_memories`
(`record_rejected_proposal_memory`), then clean up the
worktree/branch (`repo://dashboard/routes/tasks.py`).
`DELETE /tasks/{id}` runs the same rejection-memory hook for unapproved PO
proposals. `rejected_proposal` memories are excluded from `zf-builder` /
`zf-reviewer` prompt digests and memory retrieval via category filters
(`repo://dashboard/memory_service.py`), so rejection history never
pollutes implementation prompts.

## Session-per-handoff model

On each handoff (implementation → review → changes-requested) the dispatcher
terminates the previous worker, then launches a **new** session for the next
profile. The reviewer receives a clean, pre-digested current delta rather than
the full implementation history; the builder, when asked for changes, gets a
fresh session with the PR comments injected. This keeps token cost flat across
review rounds and makes bad debugging loops self-terminating.

## Design philosophy

The whole system is built around the **Ponytail "Ladder of Laziness"**
anti-overengineering doctrine: prefer the standard library, keep diffs surgical,
eliminate dead code, and cap speculative bloat. The same discipline is
enforced structurally — a deterministic precommit pipeline
(`.zerofactory/precommit.sh`: format → build → test) stands between a worker's
output and a real PR, so a broken build or lint error never reaches a human.

<!-- openwiki: broken internal link [/openwiki/components/dispatcher.md] link "/openwiki/components/dispatcher.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
See [Dispatch Engine](/openwiki/components/dispatcher.md) for the dispatch loop
<!-- openwiki: broken internal link [/openwiki/components/dashboard-cron.md] link "/openwiki/components/dashboard-cron.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
in depth, [Dashboard & Automation](/openwiki/components/dashboard-cron.md)
<!-- openwiki: broken internal link [/openwiki/conventions.md] link "/openwiki/conventions.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
for the operator/automation layer, [Conventions](/openwiki/conventions.md) for
<!-- openwiki: broken internal link [/openwiki/quickstart.md] link "/openwiki/quickstart.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
the coding rules agents must follow, and [Quickstart](/openwiki/quickstart.md)
to run the factory.

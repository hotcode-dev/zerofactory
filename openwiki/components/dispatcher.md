---
type: subsystem
title: Dispatch Engine
description: The dispatcher subsystem — the centralized task state machine, run_dispatch_cycle lifecycle (in-dispatcher improvement scanner, scheduled PO ideation triggers, autonomous recovery routing), multi-repo isolated Git worktrees, worker spawning with a spawn-grace period, Auto EGM triage routing and deterministic zf-goldfish audit capture, the precommit self-healing gate plus the zero-token anti-slop diff gate, git/PR ops incl. the packaging-failure retry budget and the HTTPS-to-SSH push fallback, the per-commit review cap, automerge, and the WAL-tolerant stuck-worker reaper.
tags: [dispatcher, dispatch-loop, state-machine, git-worktree, worker-spawning, precommit, anti-slop, github-pr, reaper, self-healing, multi-repo, automerge, spawn-grace, recovery, auto-egm, goldfish-audit, po-ideation]
sources:
  - id: openwiki-source-c705147b9966f3d6f300034a
    resource: repo://dashboard/routes/tasks.py
  - id: openwiki-source-78d773f851580c376cac002d
    resource: repo://dispatcher/config.py
  - id: openwiki-source-5e3b047b4a47ae6a59b90052
    resource: repo://dispatcher/git_ops.py
  - id: openwiki-source-b9dde5e47d9b9a7f900ad216
    resource: repo://dispatcher/github_pr.py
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
  - id: openwiki-source-bd2c9dd479aa89010adee0f5
    resource: repo://dispatcher/worktree.py
generated: { by: "hermes", at: "2026-12-25T21:23:24.174Z" }
verified:
  - by: openwiki/0.9.0
    at: 2026-12-25T21:23:24.174Z
---

# Dispatch Engine

The dispatcher (`dispatcher/`) is the heart of the factory. Its job is to turn
Kanban `todo` cards into live specialist workers, keep each one inside an
isolated Git worktree, gate its output through a deterministic precommit
pipeline, open a GitHub PR, route it through review (or auto-merge it), and
reap anything that hangs. Every task status/assignee move funnels through one
validated primitive — `transition_task` in `repo://dispatcher/state_machine.py`
— so the reaper, the scheduler, and the dashboard's `move_task` never disagree
about a legal move.

## The centralized 13-stage state machine

`VALID_TRANSITIONS` (`repo://dispatcher/state_machine.py#L13-L287`) defines the
legal edges between the five storage statuses; `transition_task`
(`repo://dispatcher/state_machine.py#L30`) validates each move against that
graph and raises `InvalidStateTransitionError` for illegal edges (non-human
actors are rejected from any edge outside the graph). Canonical assignee
resolution for a target status is delegated to `resolve_status_assignee` in
`repo://paths.py`, keeping the `(status, assignee)` invariant consistent
everywhere a transition happens.

## The core loop: `run_dispatch_cycle`

`run_dispatch_cycle` (`repo://dispatcher/scheduler.py#L84`) is the single
unit of work the dispatcher, the queue watchdog, and the CLI `dispatch` command
all trigger. It runs behind a process-level exclusive file lock so concurrent
cycles never corrupt board state (`repo://dispatcher/scheduler.py#L84-L137`).
Within one cycle it:

1. **Unblocks / promotes** — moves tasks whose parents are all `done` into
   `todo`, honoring task_links dependency gating.
2. **Claims** — picks `todo` tasks under the board's `max_concurrent_running`
   and the global `DEFAULT_MAX_CONCURRENT_WORKERS` /
   `DEFAULT_MAX_CONCURRENT_LLM_WORKERS` caps; the task-timeout (default 1h) and
   inactivity-timeout (default 15 min) budgets are read from the settings table
   with a database fallback
   (`repo://dispatcher/config.py#L435-L454`). Triage work is capped at a
   single concurrent worker: the claim query counts running
   `zf-orchestrator` / `zf-goldfish` tasks plus active PO ideation workers and
   defers another triage claim while the cap is reached
   (`repo://dispatcher/scheduler.py#L217-L225`,
   `repo://dispatcher/scheduler.py#L240-L278`), ordering candidates recovery >
   in-flight goldfish audit > manual triage > Auto EGM
   (`repo://dispatcher/scheduler.py#L240-L278`). The claim stamps
   `triage_phase` (`elephant_drafting` → `goldfish_auditing`) so the reaper
   can advance the phase when each triage worker exits
   (`repo://dispatcher/scheduler.py#L460-L482`,
   `repo://dispatcher/reaper.py#L555-L628`). Auto EGM and PO ideation workers
   always run with effective quality mode `default`
   (`repo://dispatcher/scheduler.py#L510-L521`).
3. **Provisions a worktree** — `setup_worktree` resolves the task's repository
   via `resolve_task_repo_path` against `board_repositories` and creates a
   dedicated `~/.zerofactory/workspaces/<board>/worktrees/<task_id>/<repo_alias>`
   worktree on a `task/<task_id>` branch, so a worker never touches `main`
   directly (`repo://dispatcher/worktree.py#L230-L643`).
4. **Spawns the worker** — `spawn_agent_worker` launches the assigned specialist
   as an isolated `hermes -p <assignee>` subprocess
   (`repo://dispatcher/worker_spawner.py#L122-L947`).
5. **Packages** — on worker completion the task stays `running` with
   `awaiting_pr` set; `_package_and_open_pr` runs the deterministic precommit
   gate, then the zero-token anti-slop gate, commits, merges against latest main,
   pushes (with an HTTPS→SSH fallback when the OAuth token lacks workflow scope),
   opens a GitHub PR, and routes the ticket to `zf-reviewer` (or auto-merges it
   when enabled), retrying up to 3 times before parking the task in `blocked`
   (`repo://dispatcher/scheduler.py#L2036-L2673`).
6. **Reaps** — `reap_stuck_tasks` / `reap_active_workers` detect and clean up
   hung workers (`repo://dispatcher/reaper.py#L1179-L1280`,
   `repo://dispatcher/reaper.py#L417-L983`).

Between claiming and reaping, the cycle also evaluates each enabled board's
periodic wake-gates and spawns at most one worker per family when due: the PO
ideation gate, the idle improvement-scanner gate, the wake-gated auto-Reflect
memory gate (`evaluate_auto_reflect_wake_gate` / `spawn_board_auto_reflect`),
and the deterministic OpenWiki sync gate (`evaluate_openwiki_wake_gate` /
`run_openwiki_sync_for_board`). Disabled boards (`boards.enabled = 0`) are
skipped in unblock/claim/cycle, and scheduled cycles honor the watchdog pause
(`task_queue_check_last_status` → `reason = "watchdog_paused"`).

A background thread (`_dispatcher_loop` → `start_background_dispatcher`)
drives this every `DISPATCH_INTERVAL_SECONDS` (30s,
`repo://dispatcher/config.py#L88`,
`repo://dispatcher/scheduler.py#L2741-L2779`), and the dashboard exposes
start/stop/status controls for that loop via
`repo://dashboard/routes/dispatch.py`.

## The in-dispatcher improvement scanner

The per-board improvement scanner runs **inside the dispatcher process**
rather than as an external cron daemon (`repo://dispatcher/scanner.py`).
Each dispatch cycle reaps dead scanner PIDs with `reap_active_scanners`, and
the shared zero-token **`evaluate_idle_scan_wake_gate`** decides whether to
launch a scan: it returns `(should_run, skip_reason, composite_sha,
remaining_slots)` and enforces board-enabled, global `enable_cron_scheduler`,
per-board `scan_on_idle`, the `idle_scan_max_todo` (default 2) backlog cap,
board-busy and active-scanner/PO-ideation mutual exclusion, a base cooldown
(`idle_scan_cooldown_minutes`, default 15), a **composite-SHA change check**
(`compute_board_composite_sha` — only scan when the board's combined repo/tree
SHA changed), and a **noop-streak exponential backoff**
(`idle_scan_cooldown_minutes * 2^noop_streak`, capped by
`IDLE_SCAN_MAX_BACKOFF_SECONDS`) so repeated no-op scans back off
(`repo://dispatcher/scanner.py#L698-L783`). When the gate passes the cycle launches a
background `zf-orchestrator` scan of the board's repositories via
`spawn_board_scanner` (`repo://dispatcher/scanner.py#L997-L1147`). The scanner prompt instructs `zf-orchestrator` to file
findings directly in `todo` assigned to `zf-builder` (`--status todo --assignee
zf-builder`, respecting `idle_scan_max_todo`) so the dispatcher picks them up
without a human triage step, and carries a deduplication context
(`_build_scanner_dedup_context`) plus an explicit rule never to file a task
that duplicates an open PR or non-done task. Lifecycle helpers —
`get_active_scanner_pids`, `kill_board_scanner`, `reap_active_scanners` —
sit alongside in the same module (`repo://dispatcher/scanner.py#L77-L140`,
`repo://dispatcher/scanner.py#L504-L531`).

### Scheduled PO ideation (in the dispatch cycle)

The same cycle evaluates each board's opt-in PO ideation schedule through the
shared zero-token `evaluate_po_wake_gate` and, when every gate passes, spawns
at most one `zf-orchestrator` proposal worker via `spawn_board_po_ideation`
under the global LLM-worker cap (`repo://dispatcher/scheduler.py#L1036-L1066`,
`repo://dispatcher/scanner.py#L820-L932`). The worker is grounded only in
operator-owned sources via `build_po_ideation_digest` (≤ 32 KB) and files at
most one creation-time `P3` proposal under `ZEROFACTORY_PO_IDEATION=1`; hung
workers are reaped with a 600s wall-clock cap by `reap_active_scanners`
(`repo://dispatcher/scanner.py#L504-L531`,
`repo://dispatcher/config.py#L125-L132`). See
<!-- openwiki: broken internal link [/openwiki/architecture.md#scheduled-po-ideation--the-dismiss-workflow] link "/openwiki/architecture.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
[Architecture](/openwiki/architecture.md#scheduled-po-ideation--the-dismiss-workflow)
for the full wake-gate contract.

## Isolated-worktree invariant

Every task executes in its own Git worktree on its own `task/<task_id>` branch
(`repo://dispatcher/worktree.py#L230-L643`). This is the load-bearing invariant:
workers never mutate `main`, parallel tasks don't clobber each other, and the
worktree + branch are the durable substrate that survives a worker crash. The
multi-repository layout keys the worktree by `<repo_alias>` so that sibling
repositories on the same board check out side-by-side under the shared
`~/.zerofactory/workspaces/<board>/worktrees/<task_id>/` root. Worktree
provisioning is bounded: every `git worktree add` runs under
`_WORKTREE_ADD_TIMEOUT` (30s, `repo://dispatcher/config.py#L112`) and a
timeout/failed add triggers `git worktree prune` plus one retry, so a slow or
stuck checkout can never hang the dispatch cycle
(`repo://dispatcher/worktree.py#L418-L545`). When a task
completes or is abandoned, `_delete_remote_branch` / `_remove_worktree`
prune the worktree and remote branch
(`repo://dispatcher/worktree.py#L760-L926`). Merge conflicts are routed, not
swallowed: `_handle_local_merge_conflict` and `_handle_pr_conflict_from_github`
send the task back to `zf-builder` for conflict resolution
(`repo://dispatcher/worktree.py#L644-L759`,
`repo://dispatcher/worktree.py#L927-L1067`), and once the conflict-retry budget
is exhausted the first exhaustion stamps `triage_phase = "recovery"` and routes
the task to `zf-orchestrator` for one autonomous diagnostic attempt (gated on
`orchestrator_recovery_count < 1`), otherwise parking it in `blocked` for a
human (`repo://dispatcher/worktree.py#L677-L700`).

## Worker spawning

`spawn_agent_worker` resolves the `hermes` binary, builds a prompt (injecting
task context, board repository memories, and the review/handoff instructions),
and launches a **detached** subprocess with `stdin=DEVNULL`,
`start_new_session=True`,
and `stderr=STDOUT` merged into the worker log, pinning `HERMES_HOME` to the
active Hermes home so the worker is fully isolated
(`repo://dispatcher/worker_spawner.py#L828-L879`). It then correlates the new
`session_id` against the profile's `state.db` via `resolve_profile_state_db`
(shared from `paths.py`) so the dashboard and dispatcher agree on which session
a task owns (`repo://dispatcher/worker_spawner.py#L888-L905`). The spawn
command is `--cli chat -q <prompt>`; `--yolo --accept-hooks` are appended only
when the `allow_unattended_approvals` setting is enabled, and
`quality_mode = "thorough"` boards additionally get per-role `--reasoning` /
`--max-turns` floor overrides via `resolve_thorough_worker_overrides`. A
**centralized global `max_turns` cap** (default `100`, `DEFAULT_MAX_TURNS`) is
applied uniformly across all spawned workers and background cron jobs via
`get_global_max_turns` / `resolve_worker_max_turns`; `spawn_agent_worker`
appends `--max-turns <n>` when a resolved override is present
(`repo://dispatcher/worker_spawner.py`, `repo://dispatcher/config.py`). Auto
EGM and PO ideation spawns always resolve to effective quality mode `default`.

For `zf-reviewer` specifically, the spawn resolves the target branch
repo-alias-aware (`board_repositories` by `(board_slug, repo_alias)`, falling
back to the board's first repository row) and injects a
`Review Round: Round X of Y` header into the prompt so the reviewer knows its
position in the review budget before escalating
(`repo://dispatcher/worker_spawner.py#L285-L350`).

Prompt context is **pre-digested in Python** before the agent wakes:
`digest_reviewer_git_context` pre-computes the git log, diffstat, and a bounded
diff (default 400 lines / 24000 chars) so the reviewer spends tokens on review,
not on `git` exploration
(`repo://dispatcher/context_builder.py`), and
`digest_board_memories_context` injects the most relevant board-memory
entries — retrieved via SQLite FTS5 + file-scope matching — into the same
prompt (`repo://dispatcher/context_builder.py`).
The reviewer digest also receives `spec_text` (the task's specification or
description) and `skip_untested_check` so the embedded diff-hygiene scorecard
applies the same Do Not Touch / untested-production boundaries as the
packaging gate. The reviewer prompt instructs a **Ponytail
anti-overengineering review** (diff hygiene, dependency veto, YAGNI) and
submission via `gh pr review --comment` — not `--approve` /
`--request-changes`, which GitHub blocks for the author's own token — with
`[AI:zf-reviewer]`-tagged comments (the attribution example interpolates the
live round number); the builder prompt likewise tags its GitHub output
`[AI:zf-builder]` (`repo://dispatcher/worker_spawner.py#L364-L365`,
`repo://dispatcher/worker_spawner.py#L805`).

## Deterministic precommit + self-healing retry

Before any commit/PR, `run_deterministic_precommit` runs the worktree's
`.zerofactory/precommit.sh` (format → build → test) with a timeout, capturing
the full stdout/stderr (`repo://dispatcher/worktree.py#L1068-L1117`). If it
fails, `_handle_precommit_failure` implements the **self-healing loop**
(`repo://dispatcher/worktree.py#L1118-L1259`):

- it increments `metadata["precommit_retries"]` and stores the last error;
- if retries are within `ZEROFACTORY_MAX_PRECOMMIT_RETRIES` (default **3**), it
  routes the task **back to `zf-builder` as a claimable `todo` retry** (clearing
  `awaiting_pr`) with the exact failing output injected into the respawned
  worker's prompt, so the agent can fix the regressions;
- once retries are exhausted the first exhaustion stamps
  `triage_phase = "recovery"` and routes the task to `zf-orchestrator` for one
  autonomous diagnostic attempt (gated on `orchestrator_recovery_count < 1`);
  a second exhaustion moves the task to **`blocked`** with
  `blocked_reason_type = "stuck"` and assignee `human` for inspection, and
  posts a failure comment
  (`repo://dispatcher/worktree.py#L1153-L1179`,
  `repo://dispatcher/worktree.py#L1240-L1259`).

So a broken build or lint error never silently becomes a PR; the builder gets the
exact error logs to auto-fix (up to 3 retries), and only work that is still stuck
after one orchestrator diagnostic attempt escalates to a human.

## The deterministic anti-slop gate

After precommit passes, the packaging phase runs the **zero-token deterministic
anti-slop gate** (`run_deterministic_slop_gate` in
`repo://dispatcher/slop_gate.py#L712`, wired in at
`repo://dispatcher/scheduler.py#L2257-L2287`) before any commit/PR is authored.
It is invoked with the resolved board target branch plus the task's spec/description
text (`spec_text`) and a `skip_untested_check` flag so spec-level boundaries apply
even to paths excluded from the diff. It scans the full diff for leftover debugger
statements, unresolved `TODO`/`FIXME`/`XXX`/`HACK` placeholder comments, and skipped
tests — any violation is an error that blocks packaging and re-spawns the builder with
the exact findings (routing back through `_handle_precommit_failure`, sharing the same
retry budget). It additionally errors on assertion-free newly added test functions
(`assertion_free_test`), on production code that adds more than 20 net lines
(`DEFAULT_UNTESTED_PROD_LINE_THRESHOLD`) without any test lines
(`untested_production_diff`, skippable per task via `skip_untested_check` or the
`ZEROFACTORY_SKIP_UNTESTED_CHECK` env var), and on modifications of files named in the
task spec's "Do Not Touch" / "Non-Goals" section
(`extract_do_not_touch_patterns` / `_matches_do_not_touch`,
`repo://dispatcher/slop_gate.py`). The former hard net-line budget
(`diff_budget_exceeded` / `DEFAULT_MAX_DIFF_LINES = 800`) was **removed**; a
large diff is now only a **warning** at `DEFAULT_WARN_NET_LINES` (1000) net
lines or `DEFAULT_WARN_FILES` (12) files. Net test-line deletions,
dependency-manifest changes, and newly added lint/type suppressors remain
warnings, and mock-heavy test additions (≥ 4 mocks with more mocks than
assertions) are flagged as a `mock_heavy_test` warning. The gate's compact
markdown (`build_diff_hygiene_scorecard`) is pre-digested into the
`zf-reviewer` prompt so review starts from a quantitative diff summary rather
than a raw diff.

## The packaging phase (`awaiting_pr` / `close_pr`)

`done` is strictly terminal, so the deterministic pipeline (precommit →
anti-slop gate → commit → merge → push → PR → route to reviewer) runs while the
task is still `running`,
marked by `metadata["awaiting_pr"] = true` (set by the dashboard `move_task`
when an agent actor reports completion, and by the reaper when it observes a
worker exit mid-package). `_package_and_open_pr`
(`repo://dispatcher/scheduler.py#L2087-L2673`) is the single owner of that
phase; it is idempotent and re-runs on the next cycle until it succeeds.
The phase also carries its own failure budget: any git/PR command failure
(including timeouts) routes to `_handle_packaging_failure`, which increments
`metadata["packaging_retries"]`, stores the first 2500 chars of the error in
`metadata["last_packaging_error"]`, and — once 3 attempts are exhausted —
parks the task in `blocked` with `blocked_reason_type = "stuck"`, assignee
`human`, a dispatcher comment, and a `packaging_failed` activity entry,
instead of looping the packaging step forever
(`repo://dispatcher/scheduler.py#L2036-L2086`). The `recover` endpoint and
`build_stuck_task_context` both surface/reset these counters
(`repo://dashboard/routes/tasks.py#L2067-L2220`,
`repo://dispatcher/reaper.py#L1281-L1364`). When a task is closed terminally by a human or by a merged PR,
`_finalize_terminal_done` (`repo://dispatcher/scheduler.py#L2674-L2740`) only
cleans up — stopping any stale worker, pruning the worktree, and, when
`close_pr` is set, closing the open PR and deleting the remote branch so
GitHub matches the board. It never commits, pushes, opens a PR, or routes the
task back to review. When automerge is active, the PR-poll path instead marks
the task `done` directly after `attempt_pr_automerge` succeeds (see Git & PR
ops).

## Git & PR ops

- **`git_ops.py`** — low-level git plumbing: resolving the default branch,
  syncing `main`, detecting and resolving **unresolved conflict markers**, and
  cleaning stale git locks (`repo://dispatcher/git_ops.py`).
- **`github_pr.py`** — PR interaction: fetching PR review comments, formatting
  them into task comments, and deciding which comments actually demand builder
  action. **`ai_prefix(text, role="zf-builder")`** prepends a **role-tagged**
  marker `[AI:<role>]` (e.g. `[AI:zf-builder]`, `[AI:zf-reviewer]`) to
  agent-authored GitHub text; it is idempotent — any existing role-tagged
  `[AI:<role>]` marker (matched by `AI_PREFIX_RE`) is left untouched so
  re-writes never double-prefix, and a bare `[AI]` is no longer produced
  (`repo://dispatcher/github_pr.py#L324-L336`).
  **`is_actionable_review_comment`** filters PR comments down to genuine
  reviewer/human critiques: approval verdicts, builder-authored notes,
  automated notifications, and dedup notes are excluded, so only actionable
  feedback re-opens a task (`repo://dispatcher/github_pr.py#L475-L528`).
- **Auto-merge** — when a board (or task) opts into auto-merge, the PR-poll
  path resolves it with `is_task_automerge_enabled` (precedence: opt-out
  `hitl`/`manual-review` tags/labels → false; opt-in `automerge`/`yolo` → true;
  else the board `automerge` default) and executes `attempt_pr_automerge` via
  the `gh` CLI (squash + delete-branch, falling back to `--auto --squash` when
  status checks or required reviews gate the merge)
  (`repo://dispatcher/github_pr.py#L529-L633`). The PR-poll query
  selects the task's `tags` (and `description`) columns when present, and
  `_poll_pr_and_route_review` falls back to a `SELECT tags FROM tasks` lookup
  by task id when the row lacks a `tags` field, so task-level `automerge`
  tags apply even on older query shapes. On success the dispatcher
  stops the worker, prunes the worktree and remote branch, and moves the task
  to `done` directly; on failure it parks the task for a human
  (`repo://dispatcher/scheduler.py#L1904-L1938`).
- **Per-PR review cap** — when a reviewer's actionable comments route a task
  back to the builder, the dispatcher increments `review_round` in task
  metadata (written alongside the legacy `commit_review_count` for
  compatibility). The counter is a **per-PR** round count and is *not* reset
  when the PR head commit changes, so each new commit does not restart the
  budget. The cap is resolved by `resolve_max_review_rounds` (**2** for
  `quality_mode = "default"`, **3** for `"thorough"`; a valid positive
  `ZEROFACTORY_MAX_REVIEW_ROUNDS` env override wins): once
  `review_round >= max` the dispatcher sets `review_cap_reached` and
  `blocked_reason_type = "human-gate"`, assigns the task to `human`, and moves
  it to `blocked` instead of looping builder ↔ reviewer forever. Once
  `review_cap_reached` is set, subsequent polls of that blocked/human task
  early-return when no new PR comments have arrived, so the cap is applied exactly
  once (`repo://dispatcher/scheduler.py#L1650-L1656`,
  `repo://dispatcher/scheduler.py#L1756-L1788`). The `recover` endpoint clears
  `review_cap_reached`, `review_round`, and `commit_review_count`, giving a
  human-recovered task a fresh round budget
  (`repo://dashboard/routes/tasks.py#L2130-L2133`).
- **External-issue PR linkage** — when a task carries `external_issue` metadata
<!-- openwiki: broken internal link [/openwiki/components/issues-importer.md] link "/openwiki/components/issues-importer.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
  (see [External Issue Import](/openwiki/components/issues-importer.md)), the
  PR body the dispatcher opens appends `Fixes #<n>` for GitHub issues so merging
  the PR closes the source issue (`repo://dispatcher/scheduler.py`); the
  dispatcher additionally posts a single idempotent "PR opened" status reply on
  the source issue via `post_issue_pr_comment` (gated on `has_ai_request`,
  marker-deduped with `<!-- zf-task:<task_id> -->`).
- **HTTPS→SSH push fallback** — when `git push` of the task branch is rejected
  because the GitHub OAuth token lacks the `workflow` scope, the dispatcher
  derives the SSH URL from the `https://github.com/…` origin remote, retries the
  push against `git@github.com:…`, and — on success — rewrites the worktree's
  `origin` remote, the base repo's remote, and the `board_repositories.git_url`
  row to the SSH URL so subsequent pushes stay on SSH
  (`repo://dispatcher/scheduler.py#L2409-L2478`).

## Reaper & autonomous recovery

`reaper.py` detects hung workers using a shared `_compute_stuck_state` (a
per-task max running time plus an inactivity timeout) so `reap_active_workers`
(the only path that kills processes) and `check_stuck_tasks` (reporting /
manual reap) cannot drift apart (`repo://dispatcher/reaper.py#L72-L151`).
Because the dashboard holds many open
connections plus an active writer, the reaper opens **WAL-tolerant**
connections: `_open_reaper_conn` sets `PRAGMA busy_timeout`, and
`reap_stuck_tasks` retries on `sqlite3.OperationalError` "database is locked"
with capped exponential backoff (~30s) and returns a clean failure dict instead
of raising, so a busy DB can never abort the watchdog tick
(`repo://dispatcher/reaper.py#L72-L78`,
`repo://dispatcher/reaper.py#L1179-L1280`). `reap_active_workers`
terminates a worker that exceeded its budget and records the session end;
`reap_stuck_tasks` is the entry the watchdog and `check-stuck` CLI use
(`repo://dispatcher/reaper.py#L417-L983`).

Worker-failure handling is **retry-oriented, not terminal**: a crashed or
vanished worker is routed back to `todo` (or `triage` for in-flight EGM drafts)
when it was already `running` (so the
dispatcher re-spawns it on the next cycle, up to `DEFAULT_MAX_WORKER_RETRIES`)
and only escalates when retries are exhausted
(`repo://dispatcher/reaper.py#L417-L983`). Exhaustion routing is deduplicated
into one shared helper, `_transition_exhausted_worker` (behavior unchanged by
the dedupe): triage/EGM/Goldfish tasks are excluded from autonomous recovery
and park in `blocked` with `blocked_reason_type = "human-gate"`, while for
builder/reviewer tasks — when the assignee is not `zf-orchestrator`
and `orchestrator_recovery_count < 1` — the task goes back to `todo` with
`triage_phase = "recovery"` for **one** diagnostic attempt by
`zf-orchestrator` (which can `recover` with guidance, `report-bug` an internal
defect, or `block` for a human gate); a second exhaustion — or any exhaustion
of the orchestrator itself — sets `permanently_blocked` and parks the task in
`blocked` with `blocked_reason_type = "stuck"` for a human
(`repo://dispatcher/reaper.py#L376-L416`,
`repo://dispatcher/reaper.py#L152-L164`,
`repo://dispatcher/reaper.py#L513-L545`). Worker exits that happen *after* the
task has already moved on (`todo`/`done`/`blocked`/`triage`, or `running` with
`awaiting_pr` set) are preserved: the reaper clears only the process artifacts
(`worker_pid`, `session_id`, `started_at`) instead of re-routing
(`repo://dispatcher/reaper.py#L694-L711`). The conflict and precommit failure
handlers share the same two-tier routing, stamping `triage_phase = "recovery"`
after their own retry budgets (`repo://dispatcher/worktree.py#L677-L700`,
`repo://dispatcher/worktree.py#L1153-L1179`). The reaper recognizes two more
states: the **packaging phase** (a `running` task with `awaiting_pr` set is
owned by `_package_and_open_pr` and is deliberately skipped rather than treated
as an orphan, `repo://dispatcher/reaper.py#L808-L809`) and the **spawn grace
period** — a freshly claimed task with a `spawning_at` timestamp younger than
`DEFAULT_SPAWN_GRACE_SECONDS` (180s) is treated as "spawn in flight", not an
orphan, so the reaper does not double-dispatch the builder mid-startup
(`repo://dispatcher/reaper.py#L872-L885`,
`repo://dispatcher/config.py#L85`). A clean `zf-reviewer` exit that recorded no
verdict via `block --reason ...` is not retried: the reaper parks the task in
`blocked` with `blocked_reason_type = "human-gate"` and the reason "Reviewer
exited without recording a verdict; awaiting human review", clearing
`awaiting_pr` so the task never re-enters the packaging phase
(`repo://dispatcher/reaper.py#L630-L645`). `check_stuck_tasks` /
`build_stuck_task_context` power the `check-stuck` CLI and the dashboard's
⚡ Recover Task button (`repo://dispatcher/reaper.py`). Human task recovery
additionally **terminates any lingering worker process** for the task (stopping
the recorded `worker_pid` process group) before re-dispatch, so a stale worker
can never clobber a recovered task (`repo://dashboard/routes/tasks.py#L2112-L2123`).

### Auto EGM phase transitions & deterministic Goldfish verdict capture

Triage phase transitions are deterministic reaper side effects, not agent
decisions: when the `zf-orchestrator` drafting worker exits cleanly the reaper
promotes the task to `todo` assigned to `zf-goldfish` with
`triage_phase = "goldfish_auditing"`; an Auto EGM draft that exits without
saving a fresh specification parks directly for human review with an
`unparseable` audit banner (`repo://dispatcher/reaper.py`). Because
`zf-goldfish` stays `terminal`-disabled (read-only), its verdict is captured
deterministically: `_harvest_goldfish_audit` reads the final assistant message
from the Goldfish profile's Hermes `state.db` (read-only URI, session resolved
by the `Task ID: <id>` title marker, then message content, then cwd),
`_parse_goldfish_verdict` parses the canonical
`### SPEC AUDIT: APPROVED | REVISION REQUESTED` line and fails closed to
`verdict = "unparseable"` with `has_blockers = true` when missing or ambiguous,
and the reaper persists `metadata["goldfish_audit"]` plus an audit
`task_comments` entry. A `REVISION REQUESTED` verdict is **not** immediately
human-gated: while `goldfish_revision_count < MAX_GOLDFISH_AUTO_REVISIONS`
(2) the reaper auto-routes the task back to `zf-orchestrator` in
`elephant_drafting` (stamping a `spec_auto_revision` activity row); only after
the auto-revision budget is exhausted — or on `APPROVED`/`unparseable` — does
it park the task in `triage`/`human` with `triage_phase = "human_approval"` and
`awaiting_approval = true` (`repo://dispatcher/reaper.py`).

## Step logging

Every pipeline step emits paired, grep-able markers in
`~/.hermes/logs/agent.log` — `STEP <name> start | task=<id> | …` and
`STEP <name> end | task=<id> | <outcome> | <duration>s | …` — via
`StepTracker` / `log_step_start` / `log_step_end`
(`repo://dispatcher/config.py`). Steps covered: `worktree.setup`,
`worker.spawn`, `package.precheck` → `package.precommit` → `package.slop_gate`
→ `package.commit` →
`package.merge` → `package.push` → `package.pr` → `package.route_reviewer`,
`done.cleanup`, `move`, and the `pr_poll` verdict check. Recurring gate
decisions use `log_step_state`, which rate-limits repeats (first occurrence
plus every state change, then at most once per 15 minutes) so the 30s poll
loop leaves breadcrumbs — e.g. `skip | no candidate (assignee=human, …)` —
instead of flooding the log. A `start` without a matching `end` pinpoints the
step that died; the full grep playbook lives in
`repo://docs/DEBUGGING.md` §2b.

## Relationships

Upstream: claims work off the durable Kanban SQLite substrate described in
<!-- openwiki: broken internal link [/openwiki/architecture.md] link "/openwiki/architecture.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
[Architecture](/openwiki/architecture.md). Downstream: the deterministic
precommit and PR ops hand off to the reviewer, and the dashboard layer
<!-- openwiki: broken internal link [/openwiki/components/dashboard-cron.md] link "/openwiki/components/dashboard-cron.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
([Dashboard & Automation](/openwiki/components/dashboard-cron.md)) triggers
`run_dispatch_cycle` and inspects worker liveness. Coding rules for touching
this code live in
<!-- openwiki: broken internal link [/openwiki/conventions.md] link "/openwiki/conventions.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
[Conventions](/openwiki/conventions.md).

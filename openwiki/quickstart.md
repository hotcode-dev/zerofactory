---
type: quickstart
title: Quickstart
description: Install the Zero Factory Hermes plugin, provision the zf-* specialist profiles, open the dashboard, verify the deterministic precommit gate, and use the core CLI surface (incl. dismiss and Auto EGM triage) to operate the factory.
tags: [quickstart, installation, cli, dashboard, precommit, tests, hermes-plugin, dismiss, auto-egm, po-ideation]
sources:
  - id: openwiki-source-4942bcbe129130ccad2b7e2a
    resource: repo://__init__.py
  - id: openwiki-source-9ab161c6e9774cf771b19ced
    resource: repo://.zerofactory/precommit.sh
  - id: openwiki-source-4de239baa4d579276db7cf80
    resource: repo://dashboard/memory_service.py
  - id: openwiki-source-c705147b9966f3d6f300034a
    resource: repo://dashboard/routes/tasks.py
  - id: openwiki-source-e7a6784a6e1f7f421dd572ed
    resource: repo://dispatcher/reaper.py
  - id: openwiki-source-9f9b3c9d5afeac588f3cdae1
    resource: repo://dispatcher/scheduler.py
  - id: openwiki-source-0445f3be32f0f8efe9dfeca4
    resource: repo://dispatcher/slop_gate.py
  - id: openwiki-source-81127d20a2ccc07b7626fc4e
    resource: repo://plugin.yaml
  - id: openwiki-source-823a6ba05c3e376c5f6176a2
    resource: repo://profile_manager.py
  - id: openwiki-source-23775c3de52f3ab95a13cb8b
    resource: repo://README.md
  - id: openwiki-source-f0a6e7dc03522b2682f88655
    resource: repo://tests/conftest.py
generated: { by: "hermes", at: "2026-12-26T21:23:23.215Z" }
verified:
  - by: openwiki/0.9.0
    at: 2026-12-26T21:23:23.215Z
---

# Quickstart

> [!WARNING]
> **Active Beta & High-Frequency Changes**  
> Zero Factory is currently in **active beta** and subject to **high-frequency changes**. APIs, CLI commands, agent prompt templates, and internal orchestration mechanics evolve rapidly. Please keep your installation up to date.

This is the canonical entry point to the Zero Factory knowledge base. Use it to
get the factory running and to navigate to the deeper pages. The architecture
<!-- openwiki: broken internal link [/openwiki/architecture.md] link "/openwiki/architecture.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
lives in [Architecture](/openwiki/architecture.md); the moving parts in
<!-- openwiki: broken internal link [/openwiki/components/dispatcher.md] link "/openwiki/components/dispatcher.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
[Dispatch Engine](/openwiki/components/dispatcher.md) and
<!-- openwiki: broken internal link [/openwiki/components/dashboard-cron.md] link "/openwiki/components/dashboard-cron.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
[Dashboard, Cron & Automation](/openwiki/components/dashboard-cron.md); and the
<!-- openwiki: broken internal link [/openwiki/conventions.md] link "/openwiki/conventions.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
coding rules in [Conventions](/openwiki/conventions.md).

## What it is

Zero Factory is a self-contained **Hermes Agent plugin** that runs a 24/7
multi-agent software factory. Four specialist profiles — `zf-orchestrator`
(decomposes goals, audits specs, and scans for tech debt), `zf-goldfish`
(adversarial spec gatekeeper), `zf-builder` (writes code + tests), and
`zf-reviewer` (thematic PR review, up to 2 rounds — 3 on `thorough`
boards) — operate on a durable
Kanban board, each in an isolated Git worktree. No external Node.js daemon or
profile-manager is required.

## Install

```bash
# 1. Install the plugin into Hermes
hermes plugins install hotcode-dev/zerofactory

# 2. Verify or pre-create the zf-* profiles (bootstraps on first run, inheriting
#    the default LLM settings from ~/.hermes/config.yaml; also disables
#    autonomous skill updates on the zf-* profiles)
hermes zerofactory setup

# 3. Open the Kanban UI in `hermes webapp` (or Hermes Desktop):
#    Capabilities → Plugins (or Hermes Market → Plugins) → Rescan →
#    enable Zero Factory → click the Zero Factory sidebar icon
hermes webapp
# (the legacy `hermes dashboard` at http://localhost:9119/zerofactory
#  also remains supported)
```

## Add a codebase board

A *board* is one repository the factory works on. Create one and provision its
standard artifacts (the deterministic precommit gate and the `openwiki/`
agent docs):

```bash
# Add a board (a custom --slug, cross-service --architecture notes, --target-branch
# for a non-main base, and --quality-mode default|thorough are optional; sibling
# repositories are linked side-by-side via the dashboard /
# POST /boards/{slug}/repositories)
hermes zerofactory board create <git_url> [--slug <slug>] [--target-branch <branch>] [--architecture <arch>] [--quality-mode default|thorough] [--auto-egm on|off]

# File a P0 task that generates .zerofactory/precommit.sh for the board
hermes zerofactory setup-repo --board <slug> [--repo <alias>]

# File a P0 task that generates openwiki/ agent documentation (the OpenWiki MCP
# lifecycle) for the board
hermes zerofactory setup-openwiki --board <slug> [--repo <alias>]
```

## Run the deterministic precommit gate

Every task's output is gated by `.zerofactory/precommit.sh` **before** a commit
or PR is opened. It runs three phases in order and exits non-zero on the first
failure:

1. **format** — `ruff check --fix .` then `ruff format .` (pinned ruff; auto-
   installed if missing).
2. **build** — `python3 -m compileall -q .` (static compile, stdlib only).
3. **test** — `python3 -m pytest tests/ -q`.

```bash
.zerofactory/precommit.sh        # run all three phases
# or a single phase:
.zerofactory/precommit.sh format    # / build / test / install-hook
```

If the gate fails, the dispatcher re-spawns `zf-builder` with the exact error
output (up to 3 precommit retries) before the work may become a PR.

After precommit passes, the packaging phase runs a second zero-token gate —
the deterministic **anti-slop gate** (wired into `_package_and_open_pr` with the
resolved board target branch, the task's spec/description text, and a
`skip_untested_check` flag; `repo://dispatcher/scheduler.py#L2257-L2287`): it
blocks leftover debugger statements (`breakpoint()`, `pdb.set_trace()`,
`import pdb`, `debugger;`), unresolved `TODO`/`FIXME`/`XXX`/`HACK` placeholder
comments, skipped tests, assertion-free newly added test functions, production
diffs that add more than 20 net lines with zero test lines, and modifications of
files named in the task spec's "Do Not Touch" / "Non-Goals" section
(`repo://dispatcher/slop_gate.py`); the former hard net-line budget
(`DEFAULT_MAX_DIFF_LINES = 800` / `diff_budget_exceeded`) was **removed** — a
large diff is now only a **warning** at `DEFAULT_WARN_NET_LINES` (1000) net
lines or `DEFAULT_WARN_FILES` (12) files; and flags net
test-line deletions, dependency-manifest changes, new lint/type suppressors, and
mock-heavy test additions as warnings. Its compact diff-hygiene scorecard is
pre-digested into the `zf-reviewer` prompt so review starts from a
quantitative diff summary. Violations re-spawn
`zf-builder` within the same 3-retry budget before any commit or PR is
authored.

## Run the tests

pytest is the framework (defined by `tests/conftest.py`), and the suite is
hermetic — `conftest.py` pins the repository's own `tests` package
(`import tests`) and sets `ZEROFACTORY_SKIP_GIT`,
`ZEROFACTORY_DISABLE_DISPATCHER`, `ZEROFACTORY_SKIP_WORKER_SPAWN`,
`ZEROFACTORY_SKIP_PO_IDEATION`, and `ZEROFACTORY_SKIP_UPDATE_CHECK` (the former
`ZEROFACTORY_SKIP_CRON_SYNC` was removed with the Hermes cron integration),
plus an autouse `hermetic_dispatcher_lock` fixture pinning `ZEROFACTORY_LOCK_PATH`
per test, so tests run without a live factory. Three tiers: `tests/unit/`, `tests/integration/`
(FastAPI REST), `tests/e2e/` (multi-agent workflow + resilience).

```bash
pytest tests/                 # full suite
pytest tests/unit/            # or a single tier: integration/ / e2e/
```

The precommit gate enforces the full suite in its `test` phase — keep the
suite green before opening a PR.

## Core CLI surface

```bash
# Tasks
hermes zerofactory list [--status <status>] [--assignee <profile>]
hermes zerofactory create "Implement Feature X" [--tags automerge,hitl]
hermes zerofactory import-gh-issue 42 [--repo owner/repo] [--board <slug>] [--status triage] [--priority P1] [--assignee zf-builder] [--sync] [--force]
hermes zerofactory approve <task_id> [--split]          # release gate: promote single-repo triage to todo or split multi-repo
hermes zerofactory reject <task_id> --feedback "..."   # send a triage spec back to zf-orchestrator for revision
hermes zerofactory triage <task_id> [--mode grill|egm|auto-egm]  # dispatch triage: grill (small tasks), egm (epics), or auto-egm (interview-free standalone EGM)
hermes zerofactory stats                               # Kanban board statistics
hermes zerofactory migrate [--status]                  # run or inspect SQLite database migrations
hermes zerofactory update <task_id> [--title "..."] [--description "..."] [--assignee <profile>] [--priority P1] [--status <status>]
hermes zerofactory move <task_id> <status> [--reason "..."] [--assignee <profile>]
hermes zerofactory block <task_id> --reason "..."
hermes zerofactory comment <task_id> "Note..."
hermes zerofactory split <task_id> [--repos r1,r2]   # decompose a Triage task into per-repo sub-tasks
hermes zerofactory recover <task_id> [--guidance "..."]  # route a stuck/blocked task back to todo with builder advice
hermes zerofactory report-bug --task <task_id> --title "..." [--body "..."] [--create-issue]  # report an internal defect to GitHub
hermes zerofactory dismiss <task_id> [--reason "..."] [--actor "..."]  # token-free pre-approval dismissal (records rejected_proposal memory)

# Boards
hermes zerofactory board list
hermes zerofactory board update <slug> [--description "..."] [--target-branch <branch>] [--architecture <arch>] [--quality-mode default|thorough] [--auto-egm on|off]
hermes zerofactory board disable <slug>            # pause automation & stop running workers
hermes zerofactory board enable <slug>             # resume a paused board
hermes zerofactory board delete <slug>
hermes zerofactory setup-gh-issues --board <slug>   # file a P0 zf-builder task that ships the issue templates + labels

# Repository memory (the per-board knowledge substrate, FTS5-backed)
hermes zerofactory memory list --board <slug> [--category <cat>] [--status <active|superseded|needs_reverify>] [-q <query>]
hermes zerofactory memory add --board <slug> "<content>" --category convention --tags "test,lint" [--role-scope <profile>] [--scope-paths <p1,p2>] [--evidence-sha <sha>] [--supersedes <id>]
hermes zerofactory memory delete <memory_id>
hermes zerofactory memory reflect --board <slug> [--no-llm] [--dry-run]   # Hindsight-style consolidation
hermes zerofactory memory check-staleness --board <slug> [--dry-run]      # zero-token Git evidence_sha sweep

# Automation / dispatch
hermes zerofactory start             # run the foreground dispatcher loop (requires setup)
hermes zerofactory dispatch          # trigger an immediate dispatch cycle
hermes zerofactory check-stuck       # audit hung worker processes
hermes zerofactory cron list         # view in-process periodic jobs (watchdog, scanner, PO-ideation, OpenWiki, Reflect)
hermes zerofactory cron run <job_id> # run a cron job immediately

# Profiles
hermes zerofactory setup             # check/initialize zf-* profiles
hermes zerofactory sync-profiles     # sync SOUL.md prompts, root LLM config, and disable auto skill updates
```

`import-gh-issue` deterministically ingests a GitHub issue (number, `#42`, URL,
or `owner/repo#42`) into a board as a Kanban task — stable task id, `issue:`
dedup key, label-inferred priority/category — so re-imports report
"Duplicate Skipped" instead of double-filing; `--sync` bulk-imports all open
issues flagged with the AI-request label. `update` edits task fields in one
call; its `--status` option routes through the `move_task` code path in the
CLI handler (the API `PATCH /tasks/{id}` refuses status changes with a 400,
pointing at `POST /tasks/{id}/move`) so lifecycle side effects — worker stop,
flag cleanup, dispatch trigger — always apply. `move` accepts `--assignee` to
reassign ownership while transitioning columns
<!-- openwiki: broken internal link [/openwiki/components/issues-importer.md] link "/openwiki/components/issues-importer.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
([External Issue Import](/openwiki/components/issues-importer.md)). `reject`
records the revision request as a task comment and, as a side effect,
auto-records the human feedback as a `rejected_path` board memory
(`repo://dashboard/routes/tasks.py#L2659-L2668`,
`repo://dashboard/memory_service.py#L582-L697`) so future triage runs on the board
avoid repeating the rejected approach. `dismiss` is the token-free counterpart
for pre-approval proposals: `hermes zerofactory dismiss <task_id> [--reason
"..."]` removes the task and records a `rejected_proposal` memory so similar
proposals are not re-filed (`repo://__init__.py#L1589-L1606`); approved tasks
are refused with a 400.

OpenWiki architecture docs stay in sync automatically: the per-board
`zero-factory-openwiki-update-<slug>` cron job runs the deterministic
`zf_openwiki_gate.py` wake-gate daily; when new commits land on the default
branch it files at most one P2 `zf-builder` doc-sync task (0 LLM tokens when
nothing changed or an OpenWiki task is already active). Boards can also opt
into **Scheduled PO Ideation** (`po_ideation_enabled`, per-board; proposal
tasks are P3 `zf-orchestrator` tasks capped at one unapproved proposal per
board); `hermes zerofactory doctor` warns when PO Ideation is enabled while
the global `enable_cron_scheduler` is false, since the scheduled workers would
never fire (`repo://profile_manager.py#L1547-L1562`). Triage can additionally
run the interview-free **Standalone Auto EGM** (`--mode auto-egm`), which
drafts a full spec in the background and parks it in `Human: spec_approval`
for review. See
<!-- openwiki: broken internal link [/openwiki/components/dashboard-cron.md] link "/openwiki/components/dashboard-cron.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
[Dashboard, Cron & Automation](/openwiki/components/dashboard-cron.md).

## Task lifecycle

`triage → todo → running (zf-builder) → running (zf-reviewer) → blocked (human
merge) → done`. The `ready` status is retired; `done` is **strictly terminal**.
When an agent actor reports completion the task deliberately stays `running`
with `awaiting_pr` set — the **packaging phase** — during which the dispatcher
runs the deterministic pipeline (precommit → commit → push → PR → route to
reviewer) via `_package_and_open_pr`. Approved PRs park in `blocked` awaiting a
human merge on GitHub; the dispatcher moves them to `done` through
`_finalize_terminal_done` (which only cleans up — closing the open PR when
`close_pr` is set — and never re-opens review) and prunes the worktree. The
packaging step retries up to 3 times on git/PR failure before parking the task
in `blocked` for a human. Tasks that exhaust their retry budget (worker
crash/timeout, repeated precommit failures, merge conflicts) are routed to the
`recovery` stage owned by `zf-orchestrator`, which gets exactly one autonomous
diagnosis attempt — `hermes zerofactory recover <task_id> [--guidance "..."]`
sends the task back to `todo` for `zf-builder` — before escalating to
`blocked` for a human; triage/EGM/Goldfish tasks are excluded from autonomous
recovery and park in `blocked` with `blocked_reason_type='human-gate'`
instead. Details
<!-- openwiki: broken internal link [/openwiki/architecture.md#session-per-handoff-model] link "/openwiki/architecture.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
in [Architecture](/openwiki/architecture.md#session-per-handoff-model)
<!-- openwiki: broken internal link [/openwiki/components/dispatcher.md] link "/openwiki/components/dispatcher.md" is root-absolute, which no real consumer resolves against the repository root (not a coding agent reading the page, not GitHub's Markdown renderer, not a local viewer); use a path relative to this file instead. Fix the href or restore the target, then delete this comment. -->
and [Dispatch Engine](/openwiki/components/dispatcher.md).

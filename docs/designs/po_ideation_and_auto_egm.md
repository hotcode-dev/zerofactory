# Scheduled Product Owner Ideation & Standalone Auto EGM

*   **Author:** ntsd
*   **Status:** Proposed
*   **Date:** 2026-12-07

--------------------------------------------------------------------------------

## Overview

Zero Factory automates implementation (`zf-builder`) and pull request review (`zf-reviewer`), and its existing idle scanner (`dispatcher/scanner.py`) queues maintenance tasks (missing tests, bugs, dead code, and net-LOC simplifications) directly into `Todo`. However, new feature delivery stalls whenever an operator runs out of next-feature ideas or does not complete interactive `Grill-with-Docs` interviews for every triage card.

This design introduces two decoupled, opt-in capabilities staged across two independently shippable increments on Zero Factory's existing 4-profile (`zf-orchestrator`, `zf-goldfish`, `zf-builder`, `zf-reviewer`) and 4-column / 13-stage Kanban architecture:

1.  **Increment 1 — Standalone `Auto EGM` Triage & `zf-goldfish` Fixes:** Adds an interview-free Elephant-Goldfish Model (EGM) triage mode (CLI, API, per-card UI, and opt-in creation-time board routing for new non-external tasks). Each run executes one specification draft pass with explicit reversible defaults followed by one zero-context `zf-goldfish` audit, then parks in `Human: spec_approval` with pinned assumption and verdict banners.
2.  **Increment 2 — Opt-in Scheduled Product Owner (PO) Ideation & `dismiss` Workflow:** Adds a per-board opt-in ideation schedule (disabled by default, persisted in SQLite `settings`) using `zf-orchestrator` grounded solely in operator-owned sources. When no unapproved PO proposal exists on the board, it files at most one `P3` proposal via Zero Factory's existing task-creation path. A token-free `dismiss` workflow deletes declined proposals while recording rejection history without polluting builder or reviewer prompts.

Human approval in `Human: spec_approval` remains mandatory before any task is promoted or split into `Todo` for `zf-builder`.

## The Problem

Operators running Zero Factory boards 24/7 encounter five bottlenecks when trying to keep projects advancing with minimal manual effort:

1.  **Feature ideation stalls when operators run out of ideas:** Zero Factory's idle improvement scanner restricts itself to maintenance and refactoring tasks to avoid unrequested feature work. Once initial cleanup and test gaps are addressed, boards sit idle unless a human manually authors new product goals.
2.  **Interactive `Run EGM Spec` blocks unattended specification drafting:** Today, `zf-orchestrator` in EGM mode (`spec_draft`) pauses to post a `Grill-with-Docs` interview question assigned to `human` whenever scope or design choices are ambiguous. Operators who want to review a complete specification and Goldfish critique in one step must first complete multi-turn interviews.
3.  **`zf-goldfish` cannot reliably deliver verdicts or participate in automated triage today:**
    *   `templates/zf-goldfish/config.yaml` disables `terminal` (enabling only `file`), yet the Goldfish prompt instructs it to call `hermes zerofactory comment` via shell, and `dispatcher/reaper.py` moves exit-0 Goldfish runs to `human_approval` without capturing or parsing any verdict.
    *   `dispatcher/scheduler.py` passes pre-claim metadata to `spawn_agent_worker()`, and Step-3 PR packaging exclusions omit `zf-goldfish`.
    *   `dispatcher/worker_spawner.py` omits prior specifications during revisions and injects prior discussion comments into `zf-goldfish`.
    *   Exhausted `zf-goldfish` worker retries route into `recovery`, which can promote an unaudited specification directly to `zf-builder`.
    *   Session, activity, stop, and UI role lists omit `zf-goldfish`.
4.  **Unconstrained feature ideation introduces token, backlog, and security risks:**
    *   Copying `dispatcher/scanner.py`'s in-memory last-run dict causes 12h/24h schedules to fire across every opted-in board after every server restart, ignores the global `enable_cron_scheduler` toggle, leaves hung background workers running without timeout reaping, suffers from a double-`.exit` wrapper suffix bug, and inspects only the first linked repository.
    *   Feeding untrusted public GitHub issues into `zf-orchestrator` (`terminal` + `--yolo`) introduces remote prompt injection and risks reclassifying untrusted external issues past Zero Factory's parked external-issue ingestion (`issues/importer.py`, where imported issues stay assigned to `human` at 0 tokens).
    *   Without a hard pending-proposal cap and durable rejection history, scheduled ideation either floods `Human` with unread proposals or repeats previously rejected ideas.
5.  **No existing task action declines a proposal without side effects:** `POST /tasks/{id}/reject` triggers a spec-revision loop back to `zf-orchestrator` and writes `rejected_path` into `board_memories` (which is injected into builder and reviewer prompts). Hard-deleting a card via `DELETE /tasks/{id}` erases deduplication history, and moving an unbuilt idea to `Done` mixes declined proposals into completed implementation metrics.

## Goals

### Increment 1: Standalone `Auto EGM` & `zf-goldfish` Fixes

*   **Interview-free 2-session `Auto EGM`:** Let operators run `Auto EGM` per card (`--mode auto-egm`, API, UI) or automatically at creation time for new non-external tasks on opted-in boards. Each run executes 1 Elephant draft (explicit `## Assumptions & Reversible Defaults`, no interview pause) + 1 zero-context `zf-goldfish` audit before parking in `Human: spec_approval`.
*   **Deterministic verdict capture for read-only `zf-goldfish`:** Keep `zf-goldfish` `terminal`-disabled while having `dispatcher/reaper.py` capture its final assistant message from Hermes `state.db` into `task_comments`, parse the existing `### SPEC AUDIT:` verdict line (failing closed on missing or ambiguous output), and persist structured `metadata["goldfish_audit"]` for `spec_approval` banners and Kanban warning badges.
*   **Scoped board-wide `Auto EGM` preserving passive `Human` triage:** Default off per board (`boards.auto_egm_enabled = 0`). Route newly created non-external `triage` tasks directly to `spec_draft` at creation time when under the per-board EGM WIP cap (`< 2`), leaving legacy parked cards, external issues, and manually returned cards untouched at 0 tokens, while sorting `recovery`, in-flight `spec_audit`, and manual triage ahead of `Auto EGM`.
*   **`zf-goldfish` runtime and state-machine fixes:** Pass post-claim metadata to worker spawning, exclude `zf-goldfish` and EGM triage phases from `recovery` and Step-3 PR packaging, strip prior comments from Goldfish prompts, block pre-approval `memory add` in `Auto EGM`, inject prior `specification` on human revisions, and include `zf-goldfish` via `AGENT_ROLES` across session, activity, stop, and UI paths.

### Increment 2: Opt-in Scheduled PO Ideation & `dismiss` Workflow

*   **Restart-safe, zero-token-gated scheduling:** Provide per-board opt-in PO ideation in `CronModal` / `/cron` (disabled by default; `6–168` hour cadence with `24` hour default persisted in SQLite `settings` KV alongside durable run status), honoring `enable_cron_scheduler`, global `max_concurrent_llm_workers`, global triage-slot concurrency (max 1 active PO worker globally), per-board mutual exclusion with the improvement scanner, and `600s` wall-clock timeout reaping.
*   **1-pending-proposal cap and bounded operator-owned grounding:** Suppress ideation at 0 tokens whenever any unapproved `po_ideation` task exists on the board. Ground prompts solely in operator-owned context (`boards.description`, `ROADMAP.md`, `boards.architecture`, and linked repository/`openwiki/quickstart.md` digests capped at `32 KB`), targeting `<= 400` net LOC (within the `800`-line anti-slop cap) and filing at most 1 creation-time `P3` task via `hermes zerofactory create` under `ZEROFACTORY_PO_IDEATION=1` (or exiting with `no_proposal`).
*   **Token-free `dismiss` workflow without builder prompt pollution:** Add `POST /tasks/{id}/dismiss`, `hermes zerofactory dismiss <id> [--reason "..."]`, and a UI `Dismiss` action (plus a pre-delete hook on `DELETE /tasks/{id}` for unapproved `po_ideation` tasks) that records a `category = 'rejected_proposal'` entry in `board_memories`—excluded from `zf-builder`/`zf-reviewer` prompt digests and Mem0 via category-exclusion filters in the memory helpers while reusing existing memory CRUD, UI, and CLI.
*   **Actionable observability and synchronized documentation:** Compute live wake-gate skip reasons citing blocking task IDs or busy state in `CronModal` / `POST /cron/{id}/run`, warn in `hermes zerofactory doctor` when PO ideation is enabled while `enable_cron_scheduler = false`, and update `docs/`, `README.md`/`AGENTS.md`, and `dashboard/src/views/InstructionsView.jsx` (`npm run build`).

## Non-Goals

*   **No 5th Hermes profile (`zf-po` or `zf-ceo`):** Reuse `zf-orchestrator` with a Python-assembled PO ideation prompt (matching how Grill, EGM, Auto EGM, and Recovery prompts are assembled).
*   **No simulated multi-turn agent Q&A:** Agents do not roleplay human interview answers across extra sessions.
*   **No automatic Goldfish-blocker self-revision loop in v1:** `Auto EGM` parks after 1 Elephant + 1 Goldfish pass so operators keep their full 2-round `Request Revision` budget and avoid multi-pass unreviewed token burn.
*   **No GitHub issue scanning inside PO ideation:** External GitHub and Jira issues stay owned by deterministic 0-token ingestion (`issues/importer.py`) and remain excluded from board-wide `Auto EGM` by default.
*   **No autonomous approval to `Todo` / `zf-builder`:** Every `Auto EGM` and PO-proposed specification requires explicit human approval in `Human: spec_approval`.
*   **No Git commits for proposals (`./.zerofactory/ideas/`):** Target repositories remain untouched until a human approves a specification for implementation; proposal history lives in SQLite.
*   **No separate `proposals` SQLite table or `tasks.deleted_at` soft-delete:** Avoid dual-state sync drift and modifying every existing `FROM tasks` query across the dispatcher, API, and stats modules.
*   **No standalone Proposals CRUD dashboard page in v1:** Active proposals appear on the Kanban board (`💡 PO Proposal` badge); dismissed history is viewable and deletable through existing Repository Memory UI and CLI (`category = 'rejected_proposal'`).

## Open Questions

None. (Resolved during design alignment and review: `POST /tasks/{id}/dismiss` deletes the `tasks` row after recording `category = 'rejected_proposal'` in `board_memories` and cleaning up worktrees/branches; `po_ideation_interval_hours` enforces a `6–168` hour range with default `24` hours; manual `Run Now` bypasses enablement, `enable_cron_scheduler`, and cadence while still enforcing the 1-unapproved-PO-proposal cap, per-board mutual exclusion, and `max_concurrent_llm_workers`.)

## Critical User Journeys (CUJs)

### CUJ 1: Operator Runs Per-Card `Auto EGM` Without Interactive Interview (Increment 1)

*   **Given:** A board has an operator-created feature goal parked in `Human: triage` (`status = 'triage'`, `assignee = 'human'`), and `board.auto_egm_enabled = 0`.
*   **When:** The operator clicks `Auto EGM` on the card (or runs `hermes zerofactory triage <task_id> --mode auto-egm`).
*   **Then:**
    1.  The task enters the `Todo` column in stage `spec_draft` (`status = 'triage'`, `assignee = 'zf-orchestrator'`, `metadata.egm = true`, `metadata.auto_egm = true`).
    2.  `zf-orchestrator` drafts a specification including `## Assumptions & Reversible Defaults`, `## Existing Code to Reuse`, and `## Do Not Touch / Non-Goals`, without pausing for a human interview or writing to `board_memories`.
    3.  Upon verifying a newly saved non-empty specification, `dispatcher/reaper.py` hands the task to `zf-goldfish` (`spec_audit`, zero prior discussion comments).
    4.  `zf-goldfish` finishes read-only (`terminal` disabled); `reaper.py` captures its final assistant message from Hermes `state.db` into `task_comments`, parses `### SPEC AUDIT:`, stores `metadata.goldfish_audit`, and parks the task in `Human: spec_approval`.
    5.  Opening the card shows a pinned banner with the Auto EGM assumptions and Goldfish verdict (Approved or Revision Requested, with blockers highlighted); the operator retains 2 full manual `Request Revision` rounds and can approve, revise, or delete the card.

### CUJ 2: Board-Wide `Auto EGM` Creation-Time Routing Preserves Legacy Backlogs, External Issues, and Manual Pauses (Increment 1)

*   **Given:** A board already has 5 older tasks and 2 synced GitHub issues (`metadata.external_issue` set) parked in `Human: triage`. The operator enables `Auto EGM` (`boards.auto_egm_enabled = 1`).
*   **When:** The operator creates a new goal (`status = 'triage'`, default assignee) while an existing `recovery` task is queued on another board; later, the operator drags a second newly created `Auto EGM` task back to `Human: triage` to edit it.
*   **Then:**
    1.  None of the 5 existing legacy tasks and neither of the 2 external GitHub issues are dispatched (0 LLM tokens spent on them).
    2.  The newly created goal is routed at creation time directly into `spec_draft` (`assignee = 'zf-orchestrator'`, `metadata.auto_egm = true`), provided board EGM WIP is `< 2` (if `>= 2`, it parks in `Human: triage` with an explanatory notice).
    3.  The `recovery` task claims the global triage slot ahead of the `Auto EGM` task; once free, `Auto EGM` runs its fixed 2-session pass on the `default` quality budget and parks in `Human: spec_approval`.
    4.  Dragging the second task back to `Human: triage` stops any active worker, clears `awaiting_approval`, and leaves it parked indefinitely until the operator explicitly clicks a triage action again.

### CUJ 3: Scheduled PO Ideation Proposes One Grounded Feature & Suppresses at 0 Tokens While Pending (Increment 2)

*   **Given:** A board enables `zero-factory-po-ideation-{slug}` (`interval = 12h`) in `CronModal`, has product goals in `boards.description` / `ROADMAP.md`, is idle (`running = 0`, no active scanner, global `running_triage_workers = 0`), has no unapproved `po_ideation` task, and `po_ideation_last_run_at_{slug}` is older than 12 hours.
*   **When:** The 30-second dispatcher loop runs Step 4.
*   **Then:**
    1.  After passing all wake-gate checks at 0 tokens, Python synchronously builds a bounded operator-owned multi-repo pre-digest (`<= 32 KB`, excluding dismissed ideas in `rejected_proposal` and recent board tasks, enforcing symlink confinement) and spawns `zf-orchestrator` (`default` reasoning, `--max-turns 25`, `600s` wall-clock timeout, `ZEROFACTORY_PO_IDEATION=1`).
    2.  `zf-orchestrator` calls `hermes zerofactory create` to atomically create at most one `P3` card (`metadata.source = 'po_ideation'`, `💡 PO Proposal` badge, Grounding Provenance header) in `Human: triage` (or exits without creating a task), and `po_ideation_last_run_at_{slug}` persists in SQLite `settings` so server restarts do not re-trigger it.
    3.  On subsequent ticks (even past 12 hours) while that proposal remains unapproved in `triage`, `spec_draft`, `spec_audit`, `spec_approval`, or pre-approval `blocked`, the wake-gate suppresses execution at 0 tokens and `CronModal` computes the live skip reason citing the blocking task ID.

### CUJ 4: Operator Dismisses or Deletes an Unwanted PO Proposal Without Polluting Builder Memory (Increment 2)

*   **Given:** An unapproved `po_ideation` proposal sits in `Human: triage` or `Human: spec_approval`, and the operator decides not to build it.
*   **When:** The operator clicks `Dismiss` (confirming optional reason `"Not aligned with v2 priorities"` via `promptAction`), runs `hermes zerofactory dismiss <task_id> --reason "..."`, or deletes the card via `DELETE /tasks/{id}`.
*   **Then:**
    1.  Zero LLM tokens are spent (no revision loop is triggered).
    2.  In one SQLite transaction, Zero Factory writes a `board_memories` row with `category = 'rejected_proposal'`, `tags` containing `proposal:<normalized_title>`, and the rejection reason (or `"deleted_by_user"` on hard delete), then deletes the task row—followed by best-effort worker termination and worktree/branch cleanup.
    3.  Future `zf-builder` and `zf-reviewer` prompts exclude `category = 'rejected_proposal'` (and Mem0 skips indexing it), while future PO ideation runs read `rejected_proposal` entries and `create_task()` rejects duplicate normalized titles with HTTP `409`.
    4.  Because no live unapproved `po_ideation` task remains on the board, the 1-pending-proposal cap clears immediately for the next scheduled cadence window.

### CUJ 5: Unattended PO Ideation + Board-Wide `Auto EGM` Single-Step Morning Review (Increment 1 + 2)

*   **Given:** A board has both Scheduled PO Ideation (`24h`) and Board-Wide `Auto EGM` (`boards.auto_egm_enabled = 1`) enabled, with `allow_unattended_approvals = true` and `enable_cron_scheduler = true`.
*   **When:** Overnight, PO ideation files a `P3` proposal grounded in `ROADMAP.md` via `hermes zerofactory create`.
*   **Then:**
    1.  Because `auto_egm_enabled = 1` (and board EGM WIP `< 2`), `create_task()` routes the new `po_ideation` task directly into `spec_draft`, which runs 1 Elephant draft + 1 Goldfish audit on the `default` quality budget (3 LLM sessions total including ideation, yielding to `P0`–`P2` / `recovery` work).
    2.  If `zf-goldfish` returns `### SPEC AUDIT: REVISION REQUESTED`, the task still parks in `Human: spec_approval` badged `⚠️ Spec Approval • Blocker` instead of looping or auto-discarding.
    3.  In the morning, the operator opens one card showing Grounding Provenance, Auto EGM assumptions, full technical specification, and Goldfish's verdict banner, and chooses `Approve Spec` (requiring confirmation if blockers remain), `Request Revision`, or `Dismiss`.

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

The architecture maintains Zero Factory's two-layer boundary: deterministic Python owns all state transitions, wake-gates, concurrency limits, verdict harvesting, and memory isolation, while stateless one-shot Hermes sessions (`zf-orchestrator` and read-only `zf-goldfish`) perform ideation, specification drafting, and auditing.

All REST paths below are mounted under `/api/plugins/zerofactory`.

### 0. Terminology & Existing System Mapping

For full platform background, see [docs/ARCHITECTURE.md](../ARCHITECTURE.md) and [docs/FLOWS.md](../FLOWS.md).

| Term / Component | Meaning in Zero Factory |
| --- | --- |
| **Hermes / Profiles / `SOUL.md` / `state.db`** | Hermes is the underlying CLI agent runtime (`hermes -p <profile>`). Zero Factory provisions 4 isolated profiles (`zf-orchestrator`, `zf-goldfish`, `zf-builder`, `zf-reviewer`), each with its own system prompt (`SOUL.md`) and conversation SQLite DB (`state.db`), separate from Zero Factory's Kanban SQLite DB (`zerofactory.db`). |
| **EGM / Elephant / Goldfish** | Elephant-Goldfish Model: `zf-orchestrator` acts as the **Elephant** drafting a technical specification (`spec_draft`), then `zf-goldfish` acts as the zero-context read-only **Goldfish** auditing that specification (`spec_audit`). |
| **4 Columns / 5 `KNOWN_STATUSES` / 13 Stages** | DB `tasks.status` uses 5 canonical statuses (`triage`, `todo`, `running`, `blocked`, `done` in `dispatcher/state_machine.py`). UI displays 4 columns (`Human`, `Todo`, `Running`, `Done`) and 13 derived stages based on `(status, assignee, metadata)`. Specifically, `status='triage' + assignee='zf-orchestrator'` renders in the **`Todo`** column as stage `spec_draft` (not `Human`), while `status='triage' + assignee='human'` renders in **`Human`** (`triage`, `interview`, or `spec_approval`). |
| **`Grill Me` (`grill`) vs. `Run EGM Spec` (`egm`)** | `Grill-with-Docs` is `zf-orchestrator`'s interactive Q&A protocol posting option cards to `Human: interview`. `grill` resolves scope interactively then promotes straight to `zf-builder`; `egm` drafts a spec (pausing in `interview` if ambiguous), runs `zf-goldfish`, and parks in `Human: spec_approval`. |
| **`Request Revision` (`POST /tasks/{id}/reject`)** | Requests a spec rewrite from `zf-orchestrator` (capped at 2 manual rounds via `metadata.revision_count`, after which the task blocks) and records feedback as `rejected_path` in `board_memories`. |
| **`allow_unattended_approvals`** | Global setting authorizing headless Hermes CLI tool/hook execution (`--yolo --accept-hooks`). It does **not** bypass Kanban `Human: spec_approval` or PR merge gates; when `false`, unattended CLI workers stall waiting for interactive tool approval. |
| **Dispatcher Cycle (30s)** | Deterministic Python loop in `dispatcher/scheduler.py`: Step 1 (dependency unblock) -> Step 2a (reap finished/stuck workers via `reaper.py`) -> Step 2b (claim `todo` / `triage` tasks; global 1-slot triage cap across `zf-orchestrator` + `zf-goldfish`) -> Step 3 (precommit, anti-slop 800-line gate, PR packaging, review routing) -> Step 4 (background scanner / PO ideation wake-gates). |
| **`recovery` / `recover_task`** | When a builder/reviewer task exhausts worker retries (default 3), `reaper.py` routes it once to `zf-orchestrator` (`triage_phase='recovery'`), which can call `recover_task` to re-queue it to `zf-builder`. Unapproved EGM/`zf-goldfish` tasks must never enter this path. |
| **Parked External Ingestion (`external_unverified`)** | `issues/importer.py` imports GitHub/Jira issues into `Human: triage` (`assignee='human'`, 0 tokens) tagged with `metadata.external_issue` and `metadata.external_unverified=true` to prevent external issue flooding. |
| **`Ponytail` / `Mem0` / `openwiki/` / `quality_mode`** | `Ponytail` is Zero Factory's 7-Rung Ladder of Laziness (Rung 1 = YAGNI) enforced during review and anti-slop checks (`800`-line diff cap in `slop_gate.py`). `Mem0` is an optional semantic vector index paired with SQLite `board_memories`. `openwiki/` holds generated repo documentation (`openwiki/quickstart.md`). `quality_mode` (`default` vs `thorough`) scales per-run reasoning/turn floors (`120/30` default vs `150/45` thorough for orchestrator/goldfish). |

### 1. End-to-End Architecture & Data Flow

```mermaid
flowchart TD
    subgraph INC2["Increment 2: Scheduled PO Ideation (Step 4, 0-token wake-gate)"]
        GATE["Shared Wake-Gate<br/>enabled + cadence + 0 unapproved PO task<br/>+ board idle + LLM & triage slots free"] -->|suppressed| SUP["0 tokens, 0 file/network I/O<br/>Live skip reason computed in /cron"]
        GATE -->|awake| PRE["Synchronous Multi-Repo Pre-Digest (<= 32 KB)<br/>description + architecture + ROADMAP.md<br/>+ openwiki/quickstart.md + tasks + rejected_proposal"]
        PRE --> PO["zf-orchestrator (default, --max-turns 25, 600s)<br/>ZEROFACTORY_PO_IDEATION=1"]
        PO -->|no grounded gap| NOOP["Reaper records: no_proposal"]
        PO -->|existing CLI| CRT["hermes zerofactory create -> create_task()<br/>1-pending cap + proposal: tag dedup + P3"]
    end

    CRT -->|"source='po_ideation'"| ROUTE{"create_task() routing:<br/>auto_egm_enabled=1<br/>& non-external & WIP < 2?"}
    OP["Operator creates task"] --> ROUTE
    GH["GitHub / Jira import<br/>(source='github_issue' | 'jira_issue')"] --> TRI["Human: triage (0 EGM tokens)"]

    ROUTE -->|no| TRI
    ROUTE -->|yes| DRAFT

    subgraph INC1["Increment 1: Standalone Auto EGM (Fixed 2 Sessions)"]
        TRI -->|"Per-card Auto EGM"| DRAFT["Todo -> Running: spec_draft (zf-orchestrator)<br/>No interview pause, no memory add<br/>## Assumptions & Reversible Defaults"]
        DRAFT -->|"reaper: fresh spec saved"| AUDIT["Todo -> Running: spec_audit (zf-goldfish)<br/>Read-only toolsets: [file], zero prior comments<br/>Ends with ### SPEC AUDIT: verdict"]
        AUDIT -->|"reaper harvests state.db<br/>parses verdict"| APP["Human: spec_approval<br/>Pinned Assumptions + Goldfish Verdict Banner"]
    end

    TRI -->|"Dismiss (Inc 2)"| DISM["POST /tasks/{id}/dismiss<br/>Record rejected_proposal + DELETE task<br/>Best-effort stop worker & remove worktree"]
    APP -->|"Dismiss (Inc 2)"| DISM
    TRI -->|"Delete"| DEL["DELETE /tasks/{id}<br/>If unapproved PO: record rejected_proposal<br/>DELETE task + best-effort cleanup"]
    APP -->|"Request Revision"| DRAFT
    APP -->|"Approve [--split]"| BLD["Todo -> zf-builder"]
```

### 2. Data Model & Expand-Only SQLite Schema

No new tables, Kanban columns, status enums, or task stages are introduced (preserving the 5 `KNOWN_STATUSES` in `dispatcher/state_machine.py` and 13 canonical stages in `paths.py` and `dashboard/src/constants.js`).

#### 2.1 Single Declarative `boards` Column (`0003_po_ideation_and_auto_egm.sql`)

Migration `migrations/0003_po_ideation_and_auto_egm.sql` adds **one** declarative column to `boards` (matching `automerge` and `quality_mode`):

```sql
ALTER TABLE boards ADD COLUMN auto_egm_enabled INTEGER NOT NULL DEFAULT 0;
```

All readers wrap queries in `sqlite3.OperationalError` fallbacks (mirroring `get_board_quality_mode()`) so minimal unit-test DBs lacking `schema_migrations` default to `0`.

#### 2.2 PO Ideation Configuration & Runtime State in `settings` KV

Matching existing per-board cron jobs (`zero-factory-improvement-scanner-{slug}`, `zero-factory-openwiki-update-{slug}`), PO ideation config and durable execution state live in the existing `settings` KV table (deleted on `delete_board()` and reset by `reset_builtin_job()`):

| `settings` Key | Default | Purpose |
| --- | --- | --- |
| `cron_enabled_zero-factory-po-ideation-{slug}` | `"false"` | Per-board opt-in enablement toggle |
| `po_ideation_interval_hours_{slug}` | `"24"` | Configurable cadence validated in `[6, 168]` hours |
| `po_ideation_last_run_at_{slug}` | `"0"` | Durable Unix timestamp stamped on spawn (survives restarts; failures wait the configured cadence unless `Run Now` is clicked) |
| `po_ideation_last_status_{slug}` | `""` | Solely written on reap: `"" \| "filed" \| "no_proposal" \| "failed" \| "timed_out"` |
| `po_ideation_last_error_{slug}` | `""` | Bounded (`<= 500` chars) last failure or timeout summary |

Transient suppression reasons are **not** stored in SQLite; one shared `evaluate_po_wake_gate()` helper computes the live skip reason on demand for Step 4, `POST /cron/{id}/run`, and `GET /cron`.

#### 2.3 Minimal `tasks.metadata` Extensions

Reusing existing `egm` and `triage_phase` fields, only four additive keys are used:

```json
{
  "source": "po_ideation | idle_scanner | github_issue | jira_issue | setup | operator",
  "auto_egm": true,
  "specification_updated_at": 1765089950,
  "goldfish_audit": {
    "verdict": "approved | revision_requested | unparseable",
    "has_blockers": false,
    "blocker_count": 0,
    "summary": "First-line summary or parse warning",
    "audited_at": 1765090000,
    "session_id": "sess-..."
  }
}
```

#### 2.4 Isolated Proposal Rejection History in `board_memories`

Dismissed and hard-deleted unapproved PO proposals are stored in `board_memories` with `category = 'rejected_proposal'`, `task_id = NULL`, and a normalized deduplication tag `proposal:<normalized_title>` inside `tags`:

*   **Builder and reviewer prompt isolation:** `search_board_memories()` and `digest_board_memories_context()` exclude `category = 'rejected_proposal'` across both SQLite queries and Mem0 result filtering. `create_board_memory()` and `record_rejected_proposal_memory()` skip Mem0 indexing for `rejected_proposal`, and `update_board_memory()` deletes any existing Mem0 vector if a row is recategorized to `rejected_proposal`.
*   **Unconditional recording:** `record_rejected_proposal_memory()` writes directly via `insert_board_memory()` regardless of `boards.auto_record_memory`, ensuring dismissed proposals are never forgotten on boards with auto-memory disabled.
*   **Operator management:** Existing `/memories` API, `hermes zerofactory memory list --category rejected_proposal`, `memory delete`, and the Dashboard `Agents -> Repository Memory` view expose dismissed proposals with zero new CRUD routes.

### 3. Increment 1: Standalone `Auto EGM` & `zf-goldfish` Fixes

#### 3.1 Triage Modes & Creation-Time Board-Wide `Auto EGM`

*   **Per-card trigger (`POST /tasks/{id}/triage` & `hermes zerofactory triage <id> --mode`):** Accepts `"grill"`, `"egm"`, `"auto-egm"`, or `"auto_egm"` (normalizing `"auto-egm"` -> `"auto_egm"`, returning HTTP `400` on unknown modes). Always clears `specification`, `awaiting_approval`, and `goldfish_audit`. `"auto_egm"` sets `egm = True`, `auto_egm = True`, `triage_phase = "elephant_drafting"`, and `assignee = "zf-orchestrator"`; switching to `"grill"` or `"egm"` explicitly clears `auto_egm`.
*   **Creation-time board routing (preserving passive `Human: triage`):** Inside `create_task()`, when a task is created with `status == "triage"`, default/`human` assignee, no `external_issue` or `external_unverified`, and `boards.auto_egm_enabled == 1`:
    *   If board EGM WIP (`spec_draft` + `spec_audit` + `spec_approval` count) `< 2`, route directly at creation time to `assignee = "zf-orchestrator"`, `egm = True`, `auto_egm = True`, `triage_phase = "elephant_drafting"`, and trigger an asynchronous dispatch cycle.
    *   If EGM WIP `>= 2`, leave parked in `Human: triage` and return a flag so the UI notifies the operator.
    *   Legacy parked tasks, synced external issues (`issues/importer.py`), setup bootstrap tasks (`dashboard/setup_common.py`, created in `todo`), and cards manually dragged back to `Human: triage` are never auto-dispatched. Disabling `auto_egm_enabled` (`1 -> 0`) stops future creation-time routing while letting in-flight `Auto EGM` tasks finish into `Human: spec_approval`.
*   **Manual drag-back cleanup:** Moving a task back to `Human: triage` stops any active worker and clears `worker_pid`, `awaiting_approval`, and `triage_phase`.
*   **Step 2b triage slot precedence & budget:** Order queued triage candidates before claiming the single global triage slot as: `recovery` > in-flight `spec_audit` continuation > manual `grill`/`egm` > `auto_egm` > `created_at ASC` (leaving non-triage builder/reviewer priority order unchanged). Pin `auto_egm` and `po_ideation` tasks to the `default` quality mode in the scheduler so background `Auto EGM` does not inherit `thorough` turn/reasoning floors.

#### 3.2 Prompt Assembly & CLI Workflow Guard

*   **Post-claim metadata & revision continuity:** Pass updated post-claim metadata into worker spawning. Record `specification_updated_at` whenever `specification` is updated, and inject any existing `specification` into `zf-orchestrator`'s prompt on human revisions (`revision_count > 0`).
*   **`Auto EGM` Elephant prompt & CLI boundary guard:** Add an `Auto EGM` prompt branch forbidding `Grill-with-Docs` interviews, `move <id> triage --assignee human`, and pre-approval `memory add`, while requiring `## Assumptions & Reversible Defaults`, `## Existing Code to Reuse`, `## Do Not Touch / Non-Goals`, and testable acceptance criteria. Pass `ZEROFACTORY_WORKFLOW_KIND=auto_egm` into the child env and enforce a flat CLI guard in `__init__.py` rejecting `approve`, `split`, `memory add`, and `move` during `auto_egm` sessions.
*   **Zero-context read-only `zf-goldfish` prompt:** Strip prior `task_comments` from `zf-goldfish` prompts, remove the unusable `hermes zerofactory comment` shell instruction, and instruct `zf-goldfish` to end its final assistant response with the existing canonical line `### SPEC AUDIT: APPROVED` or `### SPEC AUDIT: REVISION REQUESTED`.

#### 3.3 Deterministic Goldfish Verdict Harvesting, Recovery & Packaging Guards

*   **Fresh-spec Elephant exit-0 guard:** Reload fresh `metadata` from SQLite on exit 0. During Elephant drafting (`curr_asgn != "zf-goldfish"`), require a non-empty `specification` updated during the current run (`specification_updated_at >= run_started_at`). Under `Auto EGM`, if no fresh specification was saved or the agent attempted an interview pause, park directly in `Human: spec_approval` with `goldfish_audit.verdict = "unparseable"` and a warning comment instead of entering `interview` or auditing stale/empty content.
*   **Read-only `state.db` Goldfish harvest:** Capture `session_id` and `started_at` before clearing active worker metadata. Query `resolve_profile_state_db("zf-goldfish")` read-only for the matching session (constrained by `started_at >= run_started_at - 5` on fallback) and select the latest completed assistant message (`tool_calls IS NULL`, non-empty `content`). Persist into `task_comments` (`author = 'zf-goldfish'`) idempotently (keyed on `meta["goldfish_audit"]["session_id"]`), strip optional markdown emphasis/backticks on the final non-empty line, and parse `APPROVED` vs `REVISION[_ ]REQUESTED` (failing closed to `unparseable` with `has_blockers = True` if missing or ambiguous—no noisy append-only log scraping). Store `metadata["goldfish_audit"]` (including `blocker_count` and bounded `summary`) and park in `Human: spec_approval`.
*   **Recovery, PR packaging, and telemetry hardening:** Exclude `zf-goldfish` and EGM triage phases from exhausted-retry `recovery` routing (parking directly as `blocked_reason_type = "human-gate"`, excluding them from `check_stuck_tasks(include_blocked=True)`, and rejecting agent-initiated `recover_task()` on unapproved EGM/triage tasks with HTTP `400`). Add `zf-goldfish` to Step-3 PR packaging exclusions, clear `goldfish_audit` in `reject_task()`, and switch hardcoded 3-role lists across session, activity, stop, and UI paths to `AGENT_ROLES` / `AGENT_META`.

### 4. Increment 2: Scheduled PO Ideation & Token-Free `dismiss`

#### 4.1 Unified Background Orchestrator Runner

Generalize `dispatcher/scanner.py` across `job_kind IN ("scanner", "po_ideation")` sharing PID tracking (`scanner_{slug}.pid`, `po_ideation_{slug}.pid`), `_global_llm_occupancy()`, per-board mutual exclusion, and cleanup on board disable/delete:

*   **Exit-code & timeout fixes:** Fix the existing double-`.exit` wrapper prefix bug in `scanner.py` so exit codes are harvested accurately. Enforce the `600s` wall-clock cap in `reap_active_scanners()` using `pid_file.stat().st_mtime` (keeping `check_stuck_tasks()` dedicated to `tasks` rows so `reap_stuck_tasks()` never hits `task_activity.task_id` foreign-key errors).
*   **Single-writer outcome status:** On exit 0, `reap_active_scanners()` checks whether a `po_ideation` task exists on `board_slug` with `created_at >= run_started_at` to record `"filed"` vs `"no_proposal"` in `settings` KV (and records `"failed"` / `"timed_out"` with bounded error summary on non-zero exit or timeout). Open `po_ideation_{slug}.log` in `"wb"` (truncate per run).
*   **Hermetic test guards:** Skip spawning whenever either `ZEROFACTORY_SKIP_WORKER_SPAWN` or `ZEROFACTORY_SKIP_PO_IDEATION` is set.

#### 4.2 Shared Zero-Token Wake-Gate (Scheduled vs. Manual `Run Now`)

One shared `evaluate_po_wake_gate(cursor, board_slug, now, manual=False)` helper evaluates gates in strict order (0 LLM tokens and 0 file/network I/O on suppression):

| Gate | Scheduled (Step 4) | Manual `Run Now` (`POST /cron/.../run`) | Suppression Reason |
| --- | --- | --- | --- |
| 1. Global `enable_cron_scheduler` | Required | Bypassed | `global_cron_paused` |
| 2. Board `po_ideation_enabled` | Required | Bypassed | `disabled` |
| 3. Cadence elapsed (`6–168h` since `last_run_at`) | Required | Bypassed | `cadence_not_due` |
| 4. Zero unapproved PO proposal (`is_unapproved_po_proposal`) | Required | Required | `pending_proposal_exists:<task_id>` |
| 5. Board idle (`running == 0`) & no active scanner/PO worker | Required | Required (mutual exclusion) | `board_busy` / `background_job_active` |
| 6. Global LLM cap & global triage slot (`running_triage_workers == 0`, including active PO PIDs; no queued `P0–P2` `assignee != 'human'` triage/recovery) | Required | Required (LLM cap) | `global_llm_cap` / `triage_slot_busy` |

Step 4 also fixes Improvement Scanner gating to honor `enable_cron_scheduler` and caps concurrent PO ideation to at most 1 active worker globally across all boards.

#### 4.3 Synchronous Multi-Repo Pre-Digest & Python-Only Ideation Rubric

When the wake-gate passes, claim the PID lock, record `po_ideation_last_run_at_{slug} = now` in `settings` KV, and synchronously assemble `build_po_ideation_digest()` (`<= 32 KB`, ~5ms local reads, zero network/git subprocesses) right before spawning:

*   **Operator-owned inputs only (no GitHub issue scanning):** Board `description`, `digest_board_architecture_context(board_slug)`, and—via `get_board_linked_repos()` / `resolve_task_repo_path()` with symlink confinement (`target.resolve().is_relative_to(repo_root.resolve())`)—each linked repository's `ROADMAP.md` (`<= 8 KB` each) and canonical `openwiki/quickstart.md` (`<= 4 KB` each, plus optional `.page-manifest.json` summary).
*   **Deduplication priority:** Always preserve the latest 25 `rejected_proposal` memories and recent board `tasks` titles (40 non-done + 20 done) inside the `32 KB` budget before trimming `ROADMAP.md` or `openwiki` prose.
*   **Subprocess invocation & prompt:** Spawn `hermes -p zf-orchestrator [--yolo --accept-hooks] --cli chat --max-turns 25 -q <prompt>` (omitting `--reasoning` to inherit `default`) with `cwd` set to `~/.zerofactory/workspaces/<board>/repos` (or resolved repo root) and `ZEROFACTORY_PO_IDEATION=1`. Embed the concise single-source PO ideation rubric directly in Python (Grounding Tier 1: board `description` + unchecked `ROADMAP.md` goals; Grounding Tier 2: grounded user-experience and developer-experience gaps targeting `<= 400` net LOC within the `800`-line anti-slop cap; mandatory Grounding Provenance header in description; single `hermes zerofactory create` call or clean `no_proposal` exit). Narrow `templates/zf-orchestrator/SOUL.md` by removing conflicting scanner `--status todo --assignee zf-builder` directives already present in `skills/zf-orchestrator-ponytail/SKILL.md`.

#### 4.4 Single-Writer Proposal Creation & Token-Free `dismiss`

*   **Proposal creation via existing `create_task()`:** When `ZEROFACTORY_PO_IDEATION == "1"`, CLI `hermes zerofactory create` clamps `status = "triage"`, `assignee = "human"`, creation-time `priority = "P3"` (operators can reprioritize later), and `metadata["source"] = "po_ideation"`, while a flat CLI guard rejects non-read commands other than `create`. Inside `create_task()`, when `source == "po_ideation"`, a `BEGIN IMMEDIATE` transaction enforces `is_unapproved_po_proposal` cap (`HTTP 409`) and `proposal:<normalized_title>` dedup against `board_memories` (`HTTP 409`), reusing all existing board/repo validation and creation-time `Auto EGM` routing.
*   **Unapproved-proposal predicate:** Define one shared predicate `is_unapproved_po_proposal(row, meta)` requiring `meta.get("source") == "po_ideation"`, `not meta.get("approved_at")`, `not meta.get("decomposed_from")`, `not row["pr_url"]`, and `row["status"] != "done"`. Strip `egm`, `auto_egm`, `triage_phase`, and `goldfish_audit` when `split_task()` constructs child tasks so post-approval blocked build tasks or split children never deadlock PO ideation or pollute `rejected_proposal`.
*   **Token-free dismissal (`POST /tasks/{id}/dismiss`, `hermes zerofactory dismiss <id> [--reason "..."]`, and `DELETE` pre-hook):**
    *   Restrict `POST /tasks/{id}/dismiss` to pre-approval tasks (`HTTP 400` on `building`, `review`, `done`, or tasks with `approved_at` / `pr_url`).
    *   Share `_delete_task_and_cleanup()` between `dismiss_task()` and `delete_task()`: initialize DB, commit the SQLite transaction **first** (capturing `worker_pid`, `workspace_path`, `board_slug`, `repo_alias`, `branch_name`; writing `rejected_proposal` memory unconditionally on `dismiss`—attaching `"po_ideation"` tag only when `source == "po_ideation"`—and on `DELETE` whenever `is_unapproved_po_proposal` holds with reason `"deleted_by_user"`; then executing `DELETE FROM tasks WHERE id = ?`), and afterward run best-effort `stop_task_worker()`, `resolve_task_repo_path()` + `_remove_worktree()`, and local `git branch -D` cleanup (skipping git commands when `ZEROFACTORY_SKIP_GIT` is set or `repo_path` is missing).

### 5. REST API, CLI, Cron & Dashboard UI Contracts

*   **Board Config API & CLI:** Add optional `auto_egm_enabled` to `BoardCreate`, `BoardUpdate`, `POST /boards`, `PATCH /boards/{slug}` (preserving partial-update semantics), and `hermes zerofactory board create|update <slug> --auto-egm on|off`.
*   **Built-in Cron API (`cron.py` & `CronModal.jsx`):** Register `zero-factory-po-ideation-{slug}` (`category: "po_ideation"`) reading/writing `settings` KV, serializing `last_run_at` as ISO-8601, returning live `suppression_reason` from `evaluate_po_wake_gate()`, handling `po_ideation_interval_hours` (`6–168`) on `CronJobUpdate`, implementing `reset_builtin_job()`, and terminating active PO workers when toggled off or when a board is deleted.
*   **Dashboard UI:**
    *   `App.jsx` & `ConfirmDialog.jsx`: Wire `auto_egm_enabled` into board form state, add `allowEmpty` to `ConfirmDialog` for optional dismiss reasons, pass `confirmAction` to `TaskDetailModal` and a `CronModal` opener to `EditBoardModal`, display `res.message` on `Run Now`, support `po_ideation_interval_hours` in cron editing, fix `handleTriageTask` toasts for `auto_egm`, and include `zf-goldfish` in activity/agent state.
    *   `KanbanBoard.jsx` & `GrillInterviewPanel.jsx`: Drive triage buttons from canonical `task.stage`, render a 2-row compact footer for `Grill`, `EGM`, and `Auto EGM` (`"No interview • Human approval required"`), show a `💡 PO Proposal` badge, and replace `STAGE_META.spec_approval` styling with amber/rose `⚠️ Spec Approval • Blocker` when `goldfish_audit.has_blockers` is true.
    *   `TaskDetailModal.jsx`: Pin an **Assumptions & Goldfish Verdict Banner** above the spec in `spec_approval` (extracting `## Assumptions & Reversible Defaults` if present, else showing an `Auto EGM` indicator), confirm approval when `has_blockers` is true, add `✕ Dismiss` (opening `promptAction` with `allowEmpty: true`) on pre-approval tasks, and reuse `AGENT_META` across both session role locations.
    *   `EditBoardModal.jsx`, `NewBoardModal.jsx`, `NewTaskModal.jsx`, `CronModal.jsx`, `SessionsView.jsx`: Change board `description` to `<textarea>`, add `Auto EGM` toggle + amber warning box (and `CronModal` cross-link in `EditBoardModal` only), note active `Auto EGM` in `NewTaskModal`, group `CronModal` by `job.category` with PO status pills and cadence drawer, and add `rejected_proposal` filter badge in `SessionsView.jsx` (`AddMemoryModal.jsx` intentionally excludes `rejected_proposal`).
*   **`hermes zerofactory doctor`:** Add a concise warning when any board has PO ideation enabled while `enable_cron_scheduler = false` (reusing existing unconditional `allow_unattended_approvals` and profile-sync warnings).

--------------------------------------------------------------------------------

## Alternatives Considered

### Alternative A: Dedicated `proposals` SQLite Table with Multi-Route Transactional Sync

*   **Pros:** Separates product-backlog records into typed columns (`status`, `grounding_tier`, `rejection_reason`), survives hard `DELETE FROM tasks` via `ON DELETE SET NULL`, and simplifies funnel queries.
*   **Cons:** Introduces a second source of truth requiring transactional sync across `approve_task`, `split_task`, `move_task`, `dismiss_task`, `delete_task`, and `delete_board`, a `BEFORE DELETE ON tasks` trigger to prevent orphaned `pending` rows from deadlocking the 1-pending cap, and new CRUD endpoints, CLI commands, and UI views just to inspect or clear dismissed proposals.
*   **Reason for Rejection:** Querying live tasks via `is_unapproved_po_proposal()` eliminates orphan-cap deadlocks, while storing dismissed proposals in `board_memories` (`category = 'rejected_proposal'`, excluded from builder/reviewer prompt digests and Mem0 via category-exclusion filters in the memory helpers) reuses existing `board_slug ON DELETE CASCADE`, REST/CLI CRUD, and Dashboard UI with no dual-state sync surface.

### Alternative B: Step 1.5 Background Polling Sweeper for Board-Wide `Auto EGM`

*   **Pros:** Automatically picks up tasks that arrive in `Human: triage` via any path without modifying `create_task()`.
*   **Cons:** Violates Zero Factory's passive-`Human` column invariant and requires five defensive mechanisms (`boards.auto_egm_enabled_at` cutoff, `metadata.auto_egm_attempted` latch, latch preservation in `move_task()`, a 6-value source allowlist, and a failure-drain circuit breaker) to prevent sweeping legacy backlogs, external issues, or manually paused cards.
*   **Reason for Rejection:** Creation-time routing inside `create_task()` satisfies board-wide `Auto EGM` with zero sweeper, zero cutoff column, and zero latch state while keeping the `Human` column passive.

### Alternative C: Separate `POST /boards/{slug}/proposals` Endpoint & `hermes zerofactory propose` CLI

*   **Pros:** Exposes dedicated proposal-specific flags and request schema separate from `TaskCreate`.
*   **Cons:** Creates a second writer to `tasks` (violating Zero Factory's single-writer rule), duplicates board/repo validation and active-task deduplication, creates a dual-writer `'filed'`/`'no_proposal'` status race, and leaves `hermes zerofactory create` unguarded for `--yolo` PO workers.
*   **Reason for Rejection:** Reusing `hermes zerofactory create` + `ZEROFACTORY_PO_IDEATION=1` mirrors the existing `ZEROFACTORY_IDLE_SCAN=1` pattern, enforces all invariants inside `create_task()`, and keeps `reap_active_scanners()` as the sole writer of PO run outcomes.

### Alternative D: Automatic 1-Round Goldfish-Blocker Self-Revision Loop in v1

*   **Pros:** Gives `zf-orchestrator` one unattended chance to fix concrete `🔴 Blocker` defects flagged by `zf-goldfish` before human review.
*   **Cons:** Under Zero Factory's global 1-slot triage concurrency cap (`running_triage_workers >= 1`), chaining PO Ideation + `Auto EGM` + 1 automatic revision burns up to 5 sequential LLM sessions (up to 325 max turns on `default` boards and 415 on `thorough` boards: `25 + 2×(150 + 45)`) on a single unvetted `P3` proposal while stalling interactive `Grill Me` and `recovery` across other boards.
*   **Reason for Rejection:** Capping v1 `Auto EGM` at a fixed 2-session pass (1 Elephant draft + 1 Goldfish audit) bounds combined PO + Auto EGM spend to 3 sessions, lets operators dismiss unwanted proposals before paying revision tokens, and preserves the operator's full 2-round `Request Revision` budget.

### Alternative E: Scanning Open GitHub Issues as a Grounding Tier Inside PO Ideation

*   **Pros:** Surfaces open user feature requests from GitHub alongside `ROADMAP.md` during scheduled PO ideation runs.
*   **Cons:** Feeds untrusted public GitHub issue text into `zf-orchestrator` (`terminal` + `web` + `--yolo`), creating a remote prompt-injection vector; duplicates deterministic 0-token ingestion in `issues/importer.py`; and risks reclassifying untrusted external issues into `source = 'po_ideation'`, bypassing external-issue exclusion on board-wide `Auto EGM`.
*   **Reason for Rejection:** Existing deterministic ingestion (`issues/importer.py` and `hermes zerofactory import-gh-issue --sync`) already owns GitHub issues at 0 tokens with label opt-in and `external_unverified` tracking; PO ideation remains restricted to operator-owned sources.

### Alternative F: Dedicated 5th Hermes Profile (`zf-po` or `zf-ceo`)

*   **Pros:** Gives PO ideation a standalone `SOUL.md`, read-only repo toolset, separate model override, and isolated profile tab in the Agents view.
*   **Cons:** Adds permanent maintenance across hardcoded 4-profile sites (`profile_manager.py`, `dispatcher/state_machine.py`, `dashboard/session_service.py`, `THOROUGH_MAX_TURNS`, `doctor`, `sync-profiles`, and dashboard tabs) without adding a distinct security boundary once simulated Q&A is dropped.
*   **Reason for Rejection:** Reusing `zf-orchestrator` with a dedicated Python-assembled PO prompt provides mode separation without maintaining a 5th profile.

### Alternative G: Simulated Multi-Turn Human Q&A (`zf-orchestrator` Interviewing `zf-po`)

*   **Pros:** Produces a visible Q&A comment thread mimicking `Grill-with-Docs` before drafting begins.
*   **Cons:** Runs 3 or more sequential LLM sessions where two instances of the same model debate hypotheticals without adding human ground truth, biasing the drafter toward self-invented preferences that weaken `zf-goldfish` scrutiny.
*   **Reason for Rejection:** Committing to explicit `## Assumptions & Reversible Defaults` in one Elephant draft and letting zero-context `zf-goldfish` audit the concrete specification against repository code is simpler, cheaper, and avoids same-model sycophancy.

### Alternative H: Storing Approved/Rejected Proposals in Target Repository Git Files (`./.zerofactory/ideas/`)

*   **Pros:** Version-controlled Markdown files shared automatically whenever someone clones the repository.
*   **Cons:** Violates Zero Factory's Git invariants (agents never commit directly to `main`; dirty base checkouts break `sync_repo_main` and `zf_openwiki_gate.py`), fails on branch-protected repos, clutters target repo history with rejected proposals, and lacks a single home repo on multi-repo boards.
*   **Reason for Rejection:** Proposal history belongs in Zero Factory's SQLite substrate (`tasks` + filtered `board_memories`), keeping target repositories clean until a human approves a specification.

### Alternative I: Storing Proposals Only in `tasks` (`ai_proposal` Tag) + `tasks.deleted_at` Soft-Delete

*   **Pros:** Keeps all proposal records in a single table (`tasks`) without touching `board_memories`.
*   **Cons:** Hard `DELETE FROM tasks` erases deduplication history; adding `deleted_at` requires a SQLite migration, forces auditing and maintaining `WHERE deleted_at IS NULL` across every existing `FROM tasks` query in the dispatcher, API, and stats modules (where any missed filter produces ghost tasks), and breaks `ON DELETE CASCADE` cleanup.
*   **Reason for Rejection:** Modifying every `FROM tasks` query carries a higher regression risk than recording dismissed proposals in `board_memories` (`category = 'rejected_proposal'`) and excluding that category in the memory query and indexing helpers.

### Alternative J: Moving Dismissed PO Proposals to `status = 'done'` (`metadata.proposal_dismissed = true`)

*   **Pros:** Preserves the full specification, Goldfish audit report, and `task_activity` trail, and allows reviving a dismissed card from `Done` back to `Triage`.
*   **Cons:** Requires maintaining `proposal_dismissed` exclusion filters across `Done` rendering, `GET /stats`, and `scripts/zf_daily_stats.py`; any missed filter conflates dismissed AI proposals with completed implementation tasks.
*   **Reason for Rejection:** Deleting the `tasks` row in `POST /tasks/{id}/dismiss` after writing `category = 'rejected_proposal'` into `board_memories` and cleaning up worktrees keeps `Done` and completion stats dedicated to completed implementation tasks with zero query-filter drift.

### Alternative K: Silently Auto-Discarding PO Proposals on Goldfish Blocker or Auto-Triggering `Auto EGM` on External Issues

*   **Pros:** Reduces manual clicks on blocked proposals or synced GitHub issues.
*   **Cons:** Silent auto-discard risks losing viable new features under `zf-goldfish`'s strict Ponytail Rung 1 (YAGNI) lens and creating opaque retry loops; auto-running `Auto EGM` on external issues breaks Zero Factory's parked external-issue flood protection (`issues/importer.py`) and exposes `zf-orchestrator` to untrusted prompt injection.
*   **Reason for Rejection:** Parking blocked proposals in `Human: spec_approval` with a `⚠️ Blocker` warning banner preserves human override authority while rate-limiting via the 1-pending cap, and excluding external issues from board-wide `Auto EGM` preserves 0-token flood protection (manual per-card `Auto EGM` remains available).

--------------------------------------------------------------------------------

## Risks & Mitigations

| Risk / Constraint | Impact | Mitigation |
| --- | --- | --- |
| **CLI workflow guard under `--yolo` is not an OS sandbox** | A `--yolo` `zf-orchestrator` session retains shell access; the CLI guard in `__init__.py` stops accidental LLM tool calls (`create --status todo`, `approve`, `memory add`) rather than adversarial shell bypasses. | Restrict PO ideation strictly to operator-owned local files (zero public GitHub issue ingestion), enforce symlink confinement (`is_relative_to`) in Python pre-digests, and document the boundary explicitly. |
| **Hermes `state.db` harvest or verdict parse failure** | Schema drift in Hermes `state.db`, truncated `max_turns` exits leaving a tool-call turn, or malformed final verdict lines could hide a Goldfish audit. | Require `tool_calls IS NULL` on the harvested message, constrain session fallback to `started_at >= run_started_at - 5`, use a markdown-stripping tolerant regex (`REVISION[_ ]REQUESTED`), and fail closed to `verdict = "unparseable"` (`has_blockers = True`) in `Human: spec_approval` with an explicit UI warning. |
| **Stale base checkouts in PO pre-digest** | Skipping mutating `git pull` on shared base checkouts avoids `.git/index.lock` races with worktree creation, but `ROADMAP.md` or `openwiki/quickstart.md` may trail recent remote commits until the next builder sync. | Acceptable trade-off for lock-free read-only reads; operators can refresh base repos normally or trigger `Run Now` after pulling. |
| **>25 `rejected_proposal` prompt window cliff & paraphrased repeats** | Pre-digest caps injected dismissed history at the 25 most recent entries to keep prompts bounded, and exact normalized-title matching catches identical titles rather than heavily reworded repeats. | Prioritize keeping all 25 recent `rejected_proposal` summaries ahead of prose truncation, check all `rejected_proposal` `proposal:` tags in SQLite during `create_task()`, and let operators refine `boards.description` / `ROADMAP.md` or dismiss repeats in two clicks. |
| **Irreversible deletion of spec/comments on `dismiss`** | Deleting the `tasks` row removes the drafted specification, `task_comments`, and `task_activity` via `ON DELETE CASCADE`; dismissals cannot be undone from `Done`. | Acceptable trade-off to keep `Done` and metrics clean; compact title, summary, and rejection reason persist in `board_memories` (`category = 'rejected_proposal'`). |
| **Repeat `no_proposal` runs on mature unchanged boards** | When a board yields `no_proposal`, PO ideation may re-run once per cadence (`6–168h`) until disabled. | PO ideation is opt-in (default off), defaults to `24h`, is capped at `--max-turns 25` on `default` reasoning, and can be paused per board in `CronModal`. Digest-hash skipping is deferred to Future Improvements. |

--------------------------------------------------------------------------------

## Non-Functional Requirements

*   **Security & Privacy:**
    *   `zf-goldfish` remains read-only (`toolsets: [file]`, `terminal` disabled); `reaper.py` harvests outputs deterministically from `state.db`.
    *   PO ideation reads only operator-owned local files (`boards.description`, `ROADMAP.md`, `boards.architecture`, `openwiki/quickstart.md`) with `resolve().is_relative_to(repo_root.resolve())` symlink confinement and never ingests public GitHub issues.
    *   Board-wide `Auto EGM` routes only non-external `triage` tasks at creation time, and `zf-goldfish`/EGM phases are excluded from `recovery` and Step-3 PR packaging.
*   **Performance, Concurrency & Token Economics:**
    *   **Wake-gate cost:** 0 LLM tokens and 0 file/network I/O when suppressed; Step 4 evaluates only local SQLite and in-process PID state.
    *   **Token & turn budgets:** PO ideation runs on `default` reasoning with `--max-turns 25`, `<= 32 KB` pre-digest (~8k input tokens), and `600s` wall-clock cap. `Auto EGM` runs a fixed 2-session pass pinned to `default` quality (`120` Elephant + `30` Goldfish max turns), capping combined PO + Auto EGM at 3 sessions (`<= 175` max turns per 24h cycle per board, ~25k–60k total tokens typical depending on repo size).
    *   **Concurrency isolation:** Background PO workers count toward global `max_concurrent_llm_workers`, enforce per-board mutual exclusion with the improvement scanner, cap active PO workers at 1 globally across boards, and yield triage slots to `recovery`, in-flight `spec_audit`, and manual triage.
*   **Rollout, Backward Compatibility & Rollback:**
    *   All new capabilities default to disabled (`boards.auto_egm_enabled = 0`, `cron_enabled_zero-factory-po-ideation-{slug} = "false"`).
    *   Migration `0003_po_ideation_and_auto_egm.sql` adds a single `NOT NULL DEFAULT 0` column on `boards`, reuses the 5 `KNOWN_STATUSES` (`dispatcher/state_machine.py`), 13 canonical stages, and all 3 EGM `triage_phase` values (`elephant_drafting`, `goldfish_auditing`, `human_approval`), and guards reads with `sqlite3.OperationalError` fallbacks for minimal test DBs.
    *   Rolling back to `v1.4.1` requires no DB downgrade: `v1.4.1` ignores the additive `boards.auto_egm_enabled` column, `settings` KV keys, and metadata fields, and `v1.4.1`'s `reaper.py` transitions active `zf-goldfish` runs to `Human: spec_approval` without crashing (though without capturing audit comments or verdicts).
    *   `PATCH /boards/{slug}` keeps partial-update semantics so stale browser tabs cannot overwrite `auto_egm_enabled`.
    *   Core Auto EGM and PO ideation rules live in Python-assembled prompts so upgraded installations work immediately before `hermes zerofactory sync-profiles` is run.

--------------------------------------------------------------------------------

## Additional Resources

*   [docs/ARCHITECTURE.md](../ARCHITECTURE.md) — Core 4-profile topology, 13 stages, Mem0 memory, and quality modes.
*   [docs/FLOWS.md](../FLOWS.md) — Deterministic dispatch cycle, worker lifecycle, and anti-slop gate invariants.
*   [docs/DEBUGGING.md](../DEBUGGING.md) — Layer 0 SQLite inspection, single-writer invariant, and Layer 0.5 `STEP` marker playbook.
*   [docs/designs/sequential_egm_triage.md](./sequential_egm_triage.md) — Baseline sequential Elephant-Goldfish triage pipeline and parked external-issue ingestion.
*   [docs/designs/idle_scanner_priority_overhaul.md](./idle_scanner_priority_overhaul.md) — CLI boundary `P3` clamping, `idle_scanner` source tagging, and priority tie-breaking pattern.
*   [docs/designs/board_quality_mode_and_config_sync.md](./board_quality_mode_and_config_sync.md) — Expand-only `boards` migration (`0002`), Hermes CLI flag ordering, and defensive minimal-DB reader pattern.

## Future Improvements

*   **Optional v2 Goldfish Auto-Revision Toggle:** If production `goldfish_audit` outcomes show a high share of `Auto EGM` specs failing with small, mechanically fixable `🔴 Blocker` defects, add an opt-in per-board `auto_egm_max_revisions = 1` knob tracked separately from human `revision_count`.
*   **Digest-Hash Skip for Repeat `no_proposal` Runs:** Store a `sha256` hash of the `<= 32 KB` pre-digest in `settings` KV when a run ends in `no_proposal`, skipping future cadence ticks until inputs change (unless manual `Run Now` is triggered).
*   **PO Proposal Outcome Metrics Widget:** Expose approval vs. `rejected_proposal` dismissal ratios and Goldfish first-pass approval rates per grounding tier in `GET /stats` and the Dashboard Agents view.
*   **Trusted-Maintainer GitHub Issue Signal:** If operators later want PO ideation to evaluate maintainer-authored GitHub issues outside the `zerofactory` label workflow, add an explicit opt-in filtered to repository `OWNER`/`MEMBER`/`COLLABORATOR` authors with `external_unverified` preserved.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

Implementation is organized into **Phase 1 (Increment 1: Standalone `Auto EGM` & `zf-goldfish` Fixes)** and **Phase 2 (Increment 2: Opt-in Scheduled PO Ideation & `dismiss`)**, with shared files explicitly split by `[Increment 1]` and `[Increment 2]` subsections and an explicit runnable verification checkpoint after Phase 1 so Increment 1 can be merged and verified independently before starting Increment 2.

### Target Files to Create/Modify

#### Phase 1 — Increment 1: Standalone `Auto EGM` & `zf-goldfish` Fixes

##### 1. `migrations/0003_po_ideation_and_auto_egm.sql` (Create) `[Increment 1]`

*   **Type / Scope:** SQLite Schema Migration (Expand-Only)
*   **Proposed Changes:** Add `ALTER TABLE boards ADD COLUMN auto_egm_enabled INTEGER NOT NULL DEFAULT 0;`. Preserves rollback compatibility with `v1.4.1` and requires no new tables.

##### 2. `paths.py` (Modify) `[Increment 1 + Increment 2]`

*   **Type / Scope:** Shared Constants & Helpers
*   **Proposed Changes:**
    *   `[Increment 1]` Define `VALID_TRIAGE_MODES = ("grill", "egm", "auto_egm")`.
    *   `[Increment 2]` Add `is_unapproved_po_proposal(task_row: dict[str, Any], meta: dict[str, Any]) -> bool` returning `True` iff `meta.get("source") == "po_ideation"`, `not meta.get("approved_at")`, `not meta.get("decomposed_from")`, `not task_row.get("pr_url")`, and `task_row.get("status") != "done"`.

##### 3. `dashboard/models.py` (Modify) `[Increment 1 + Increment 2]`

*   **Type / Scope:** FastAPI Pydantic Request/Response Schemas
*   **Proposed Changes:**
    *   `[Increment 1]` Add `auto_egm_enabled: bool | None = None` to `BoardCreate` and `BoardUpdate`.
    *   `[Increment 2]` Add `"rejected_proposal"` to `VALID_MEMORY_CATEGORIES`; add `TaskDismissRequest` with `reason: str | None = None` and `actor: str | None = None`; add `po_ideation_interval_hours: int | None = Field(default=None, ge=6, le=168)` to `CronJobUpdate` (`L488–513`).

##### 4. `dispatcher/config.py` (Modify) `[Increment 1 + Increment 2]`

*   **Type / Scope:** Dispatcher Configuration & Defensive Board Readers
*   **Proposed Changes:**
    *   `[Increment 1]` Add `AUTO_EGM_BOARD_WIP_CAP = 2` and `get_board_auto_egm_enabled(cursor, board_slug) -> bool` with `sqlite3.OperationalError` fallback returning `False` on minimal DBs. Update `is_worker_or_child_process()` (`L306`) to also check `ZEROFACTORY_WORKFLOW_KIND`.
    *   `[Increment 2]` Add `PO_IDEATION_DEFAULT_INTERVAL_HOURS = 24`, `PO_IDEATION_MIN_INTERVAL_HOURS = 6`, `PO_IDEATION_MAX_INTERVAL_HOURS = 168`, `PO_IDEATION_MAX_TURNS = 25`, `PO_IDEATION_TIMEOUT_SECONDS = 600`, `PO_IDEATION_MAX_DIGEST_BYTES = 32768`, and check `ZEROFACTORY_PO_IDEATION == "1"` in `is_worker_or_child_process()`.

##### 5. `dispatcher/reaper.py` (Modify) `[Increment 1]`

*   **Type / Scope:** Worker Lifecycle Supervision & Deterministic Goldfish Harvesting
*   **Proposed Changes:**
    *   Extract shared helper `_is_triage_or_goldfish(status: str, assignee: str, meta: dict[str, Any]) -> bool` covering `curr_asgn == "zf-goldfish"`, `status == "triage"`, EGM `triage_phase` values (`"elephant_drafting"`, `"goldfish_auditing"`, `"human_approval"`), `awaiting_interview`, and `awaiting_approval`.
    *   At `L209` (`retcode == 0`), include `metadata` in `SELECT assignee, status, title, metadata FROM tasks WHERE id = ?` and re-parse `meta` so specifications saved immediately before exit are visible. Capture `finished_session_id = meta.get("session_id")` and `run_started_at = int(meta.get("started_at") or 0)` **before** `L225–227` pops them.
    *   In `zf-orchestrator` `spec_draft` exit-0 handling, check `meta.get("auto_egm")` **before** `L256` scoped to `curr_asgn != "zf-goldfish"`: verify `bool(str(meta.get("specification") or "").strip())` and `int(meta.get("specification_updated_at") or 0) >= run_started_at`. If empty, stale, or an interview pause was attempted (`curr_asgn == "human"` / `awaiting_interview` / interview `blocked_reason`), park directly in `Human: spec_approval` (`triage_phase = "human_approval"`, `awaiting_approval = True`) with `goldfish_audit = {"verdict": "unparseable", "has_blockers": True, "blocker_count": 0, "summary": "Auto EGM exited without saving a fresh specification", "audited_at": now, "session_id": finished_session_id}` and post a warning comment.
    *   Add `_harvest_goldfish_audit(conn, task_id, finished_session_id, run_started_at, meta)`: open `resolve_profile_state_db("zf-goldfish")` (`paths.py:379`) read-only (`?mode=ro`), locate the session by `finished_session_id` (falling back to latest `sessions` row matching `Task ID: <task_id>` with `started_at >= run_started_at - 5`), select the latest `messages` row where `role = 'assistant' AND (tool_calls IS NULL OR tool_calls = '') AND content IS NOT NULL AND TRIM(content) != '' ORDER BY timestamp DESC, id DESC LIMIT 1`. If none exists, fail closed to `verdict = "unparseable"`, `has_blockers = True`. Persist harvested markdown into `task_comments` (`author = 'zf-goldfish'`) idempotently (skipping if `meta.get("goldfish_audit", {}).get("session_id") == finished_session_id`). Strip leading/trailing markdown emphasis/backticks on the final non-empty line and parse `^#{0,6}\s*SPEC\s+AUDIT:\s*(APPROVED|REVISION[_ ]REQUESTED)\s*$` (failing closed to `unparseable` and logging `task_activity` `spec_audit_unparseable` on mismatch). Compute `blocker_count` (count of lines matching `🔴` / `Blocker`) and bounded `summary` (`<= 200` chars), store `meta["goldfish_audit"]`, and park in `Human: spec_approval`.
    *   Across all three exhausted-retry paths—non-zero failure (`L402–416`), lost PID (`L499–513`), and timeout/inactivity (`L634–648`)—skip `triage_phase = "recovery"` whenever `_is_triage_or_goldfish(...)` is true, parking directly in `blocked` (`assignee = "human"`, `blocked_reason_type = "human-gate"`, `permanently_blocked = True`). Apply the same exclusion inside `check_stuck_tasks(include_blocked=True)` (`L849–855`). Keep `check_stuck_tasks()` dedicated to `tasks` rows only.

##### 6. `dispatcher/worker_spawner.py` (Modify) `[Increment 1]`

*   **Type / Scope:** Stateless Worker Prompt Assembly
*   **Proposed Changes:**
    *   In `zf-orchestrator` prompt assembly, add an `is_auto_egm` branch (checked after `is_recovery` and before `is_egm`, active on revisions too): forbid `Grill-with-Docs` questions, `move <id> triage --assignee human`, and pre-approval `memory add`; require `## Assumptions & Reversible Defaults`, `## Existing Code to Reuse`, `## Do Not Touch / Non-Goals`, and testable acceptance criteria. Inject existing `task_meta["specification"]` whenever `revision_count > 0` (fixing both `egm` and `auto_egm` revisions). Export `ZEROFACTORY_WORKFLOW_KIND=auto_egm` in `build_minimal_child_env(...)` when `is_auto_egm` is true.
    *   In the `zf-goldfish` block (`L519–591`): remove `task_comments_context` injection to enforce zero-context auditing, remove the `hermes zerofactory comment` shell instruction (unusable while `terminal` is disabled), and instruct `zf-goldfish` to output its critique directly ending with `### SPEC AUDIT: APPROVED` or `### SPEC AUDIT: REVISION REQUESTED`.

##### 7. `dispatcher/scheduler.py` (Modify) `[Increment 1 + Increment 2]`

*   **Type / Scope:** Deterministic Dispatch Loop
*   **Proposed Changes:**
    *   `[Increment 1]` Pass `json.dumps(meta)` instead of stale pre-claim `row["metadata"]` to `_disp.spawn_agent_worker()` at `L417`.
    *   `[Increment 1]` In Step 2b (`L168–224`), sort queued triage candidates using tuple `(0 if is_recovery else (1 if is_goldfish_audit else (2 if is_manual_triage else 3)), priority_rank, is_idle_scanner, created_at)` while preserving existing non-triage builder/reviewer ordering.
    *   `[Increment 1]` At `L398–405`, force `effective_quality_mode = "default"` when `meta.get("auto_egm")` or `meta.get("source") == "po_ideation"` before calling `resolve_thorough_worker_overrides()`.
    *   `[Increment 1]` Add `"zf-goldfish"` to Step-3 PR packaging exclusion tuples (`L515, L523, L533–539, L679–684, L704–709`).
    *   `[Increment 2]` In Step 4 (`L775–869`): honor `settings["enable_cron_scheduler"]` for both Improvement Scanner and PO Ideation; recompute `running_triage_workers` unconditionally including active PO ideation PIDs (`len(_disp.get_active_po_ideation_pids())`); evaluate `_disp.evaluate_po_wake_gate(cursor, board_slug, now, manual=False)` (ensuring at most 1 PO ideation worker runs globally across boards, checking queued `P0–P2` `assignee != 'human'` triage/recovery tasks); spawn via `_disp.spawn_board_po_ideation(board_slug)`; increment `po_ideations_triggered` in cycle stats.

##### 8. `dispatcher/__init__.py` (Modify) `[Increment 1 + Increment 2]`

*   **Type / Scope:** Dispatcher Package Exports
*   **Proposed Changes:**
    *   `[Increment 1]` Re-export `AUTO_EGM_BOARD_WIP_CAP` and `get_board_auto_egm_enabled`.
    *   `[Increment 2]` Re-export `PO_IDEATION_*` constants, `build_po_ideation_digest`, `evaluate_po_wake_gate`, `spawn_board_po_ideation`, `get_active_background_pids`, `get_active_po_ideation_pids`, and `kill_board_background_jobs`.

##### 9. `issues/importer.py` & `dashboard/setup_common.py` (Modify) `[Increment 1]`

*   **Type / Scope:** External Issue & Setup Bootstrap Provenance
*   **Proposed Changes:** Set `metadata["source"] = "github_issue"` or `"jira_issue"` based on `issue.source` in `import_external_issue()` (`issues/importer.py:182–188`), and pass `metadata={"source": "setup"}` inside `create_setup_task()` (`dashboard/setup_common.py:302–315`).

##### 10. `dashboard/session_service.py`, `dashboard/routes/stats.py`, & `dashboard/routes/agents.py` (Modify) `[Increment 1]`

*   **Type / Scope:** `zf-goldfish` Session, Activity & Stop Telemetry Parity
*   **Proposed Changes:**
    *   `dashboard/session_service.py`: Replace hardcoded 3-role lists (`L199, L635`) with `AGENT_ROLES` from `paths.py`; update stale 3-role docstring at `L634`.
    *   `dashboard/routes/stats.py`: Derive agent lists in `get_activities()` actor filters (`L209–221`), SQL `CASE WHEN` / `NOT IN` clauses (`L260–267`), and `filter_options.assignees` (`L577`) from `AGENT_ROLES` (preserving `"dispatcher"` and `"user"`), and add `("zf-goldfish", "Spec Auditor", ...)` to `known_agents` (`L330–349`).
    *   `dashboard/routes/agents.py`: Replace the hardcoded 3-role list in `stop_session()` (`L205`) with `AGENT_ROLES`, and update stale 3-role docstring at `L60`.

##### 11. `templates/zf-goldfish/SOUL.md` (Modify) `[Increment 1]`

*   **Type / Scope:** Spec Auditor System Prompt Template
*   **Proposed Changes:** In the `Structured Output Format` bullet under `## Rules & Constraints`, specify ending with `### SPEC AUDIT: APPROVED` or `### SPEC AUDIT: REVISION REQUESTED` and state that Zero Factory harvests the final assistant message without shell commands.

#### Phase 2 — Increment 2: Memory Isolation, Background PO Runner, `dismiss`, & Cron

##### 12. `dashboard/memory_service.py` & `dashboard/routes/memories.py` (Modify) `[Increment 2]`

*   **Type / Scope:** Repository Memory Isolation & Rejection Recording
*   **Proposed Changes:**
    *   `dashboard/memory_service.py`: Fix latent `TypeError` at `L357` (open `sqlite3.connect(db_path)` when `db_path` is provided, reuse passed `conn` if provided, or call 0-arg `_gdb()`). Exclude `category != 'rejected_proposal'` in both the SQLite `WHERE` clause and Mem0 search post-filtering inside `search_board_memories()`. Add `record_rejected_proposal_memory(conn, board_slug, title, reason, summary="", author="user", is_po_proposal=True)` writing directly via `insert_board_memory()` with `task_id = None` (unconditional regardless of `auto_record_memory`, skipping Mem0, truncating `reason`/`summary` so `content <= 500` chars, storing `f"proposal:{normalize_memory_content(title)}"` in `tags`, and attaching `"po_ideation"` tag only when `is_po_proposal` is true). Add `list_rejected_proposals(conn, board_slug, limit=25)` ordered by `created_at DESC`.
    *   `dashboard/routes/memories.py`: Skip Mem0 `client.add(...)` when `cat == "rejected_proposal"` in `create_board_memory()`, and in `update_board_memory()` delete the Mem0 vector if an existing memory is recategorized to `"rejected_proposal"`.

##### 13. `dispatcher/context_builder.py` (Modify) `[Increment 2]`

*   **Type / Scope:** Prompt Context Digester
*   **Proposed Changes:** Append `AND category != 'rejected_proposal'` in `digest_board_memories_context()` fallback SQL (`L226`). Add `build_po_ideation_digest(conn, board_slug, max_bytes=32768)` using `get_board_linked_repos()` (`dashboard/openwiki_service.py:42–115`) / `resolve_task_repo_path()` with symlink confinement (`target.resolve().is_relative_to(repo_root.resolve())`): assemble `boards.description`, `digest_board_architecture_context()`, latest 25 `rejected_proposal` memories (160 chars each) and titles of the 40 most recent non-done + 20 most recent done tasks (preserved first before trimming prose), plus per-repo `ROADMAP.md` (`<= 8 KB` each) and canonical `openwiki/quickstart.md` (`<= 4 KB` each, plus optional `.page-manifest.json` summary), bounded to `max_bytes`.

##### 14. `dispatcher/scanner.py` (Modify) `[Increment 2]`

*   **Type / Scope:** Unified Background Orchestrator Runner (Scanner + PO Ideation)
*   **Proposed Changes:**
    *   Fix the latent double-`.exit` bug at `L302–305` by passing `log_dir / f"worker_{task_ref}"` (without `.exit`) to `build_shell_wrapper()`.
    *   Generalize PID tracking across `scanner_{slug}.pid` and `po_ideation_{slug}.pid` (`get_active_background_pids()`, `get_active_po_ideation_pids()`), update `_global_llm_occupancy()`, enforce per-board mutual exclusion, add `kill_board_background_jobs(board_slug)`, and enforce `PO_IDEATION_TIMEOUT_SECONDS = 600` via `pid_file.stat().st_mtime` inside `reap_active_scanners()`.
    *   Add `evaluate_po_wake_gate(cursor, board_slug, now, manual=False) -> tuple[bool, str]` implementing the 6-gate table in §4.2 reading `settings` KV.
    *   Add `spawn_board_po_ideation(board_slug, manual=False) -> int | None`: honor both `ZEROFACTORY_SKIP_WORKER_SPAWN` and `ZEROFACTORY_SKIP_PO_IDEATION`; claim PID lock; persist `po_ideation_last_run_at_{slug} = str(now)` and clear `po_ideation_last_error_{slug}` in `settings` KV; synchronously call `build_po_ideation_digest()`; open `po_ideation_{slug}.log` in `"wb"`; spawn `hermes -p zf-orchestrator [--yolo --accept-hooks] --cli chat --max-turns 25 -q <prompt>` (omitting `--reasoning`) with `cwd` at `~/.zerofactory/workspaces/<board>/repos` (or resolved single repo root), `ZEROFACTORY_PO_IDEATION=1`, and the concise single-source Grounding Tier 1/2 rubric embedded in `<prompt>`.
    *   In `reap_active_scanners()`, when a `po_ideation` worker exits, inspect exit code and whether a `po_ideation` task exists on `board_slug` with `created_at >= run_started_at`, writing `po_ideation_last_status_{slug}` (`"filed" | "no_proposal" | "failed" | "timed_out"`) and bounded `po_ideation_last_error_{slug}` (`<= 500` chars) to `settings` KV.

##### 15. `dashboard/routes/tasks.py` (Modify) `[Increment 1 + Increment 2]`

*   **Type / Scope:** Task Creation, Triage, Approval, Revision, Dismissal & Deletion REST API
*   **Proposed Changes:**
    *   `[Increment 1]` Stamp `metadata["source"]` in `create_task()` (`"operator"` default, preserving valid caller sources without overwriting unknown non-empty sources) and scope `_mark_scanner_task_created()` (`L479`) only to `source == "idle_scanner"`. Add creation-time board `Auto EGM` routing in `create_task()` (checking `boards.auto_egm_enabled`, non-external, `status == "triage"`, default/`human` assignee, and EGM WIP `< 2`, triggering `_trigger_async_dispatch()` when routed, or setting `auto_egm_wip_capped = True` in the response when WIP `>= 2`).
    *   `[Increment 1]` Update `POST /tasks/{id}/triage` to accept `mode` in `{"grill", "egm", "auto-egm", "auto_egm"}` (normalizing `"auto-egm"` -> `"auto_egm"`, returning `HTTP 400` on unknown modes), always clearing `specification`, `awaiting_approval`, and `goldfish_audit`, setting `auto_egm = True` for `auto_egm` and clearing `auto_egm` for `grill`/`egm`.
    *   `[Increment 1]` Record `meta["specification_updated_at"] = now` in `update_task()` whenever `req.specification` is non-empty; clear `meta.pop("goldfish_audit", None)` in `reject_task()`; reject agent-initiated `recover_task()` on unapproved EGM/triage tasks (`HTTP 400`); stop running workers and clear `worker_pid`/`awaiting_approval`/`triage_phase` in `move_task()` when returning to `Human: triage`; strip `egm`, `auto_egm`, `triage_phase`, and `goldfish_audit` in `split_task()` when creating `child_meta`; add `"zf-goldfish"` to `wants_packaging` exclusion (`L917`); replace hardcoded 3-role list in `stop_task_session()` (`L656`) with `AGENT_ROLES`.
    *   `[Increment 2]` Inside `create_task()`, when `meta.get("source") == "po_ideation"`, execute inside `BEGIN IMMEDIATE`: enforce `is_unapproved_po_proposal` 1-pending cap (`HTTP 409`) and `proposal:<normalized_title>` dedup against `board_memories` (`HTTP 409`), force creation-time `priority = "P3"`, and then allow creation-time `Auto EGM` routing if enabled.
    *   `[Increment 2]` Add `POST /tasks/{id}/dismiss` (restricted to pre-approval tasks, returning `HTTP 400` on `building`/`review`/`done` or `approved_at`/`pr_url` set; returning `{"ok": True, "dismissed": task_id, "memory_id": ...}`). Share internal `_delete_task_and_cleanup()` between `dismiss_task()` and `delete_task()`: call `init_db()`, commit SQLite transaction FIRST (recording `rejected_proposal` unconditionally on `dismiss` and conditionally on `DELETE` when `is_unapproved_po_proposal` holds with `"deleted_by_user"`, then `DELETE FROM tasks WHERE id = ?`), and afterward run best-effort `stop_task_worker(task_id)`, `resolve_task_repo_path()` + `_remove_worktree()`, and local `git branch -D` cleanup (also cleaning up live worktrees for any deleted task when `ZEROFACTORY_SKIP_GIT` is unset and `repo_path` exists).

##### 16. `dashboard/routes/boards.py` (Modify) `[Increment 1 + Increment 2]`

*   **Type / Scope:** Board Configuration REST API
*   **Proposed Changes:**
    *   `[Increment 1]` Consolidate board-row serialization into one helper including `auto_egm_enabled` (with `OperationalError` fallback); persist `auto_egm_enabled` in `create_board()` (`L285–291`) and support partial update (`if req.auto_egm_enabled is not None:`) in `update_board()`.
    *   `[Increment 2]` In `delete_board()`, call `kill_board_background_jobs(slug)` and delete the 5 per-board PO `settings` KV keys (`cron_enabled_zero-factory-po-ideation-{slug}`, `po_ideation_*_{slug}`).

##### 17. `dashboard/routes/cron.py` (Modify) `[Increment 2]`

*   **Type / Scope:** Built-in Automation Jobs REST API
*   **Proposed Changes:** Register `zero-factory-po-ideation-{slug}` (`category: "po_ideation"`) reading/writing `settings` KV (`last_run_at` formatted as ISO-8601, `last_status`, `last_error`, `po_ideation_interval_hours`, and live `suppression_reason` computed via `evaluate_po_wake_gate()`). Handle `POST /cron/zero-factory-po-ideation-{slug}/run` (`manual=True`, returning exact skip message on suppression), `toggle_builtin_job()` (killing active PO worker when toggled off), `update_builtin_job()` (`po_ideation_interval_hours` validation `6–168`), and `reset_builtin_job()` (resetting PO `settings` keys to defaults).

##### 18. `dashboard/plugin_api.py` (Modify) `[Increment 2]`

*   **Type / Scope:** Dashboard Facade Re-Exports for CLI
*   **Proposed Changes:** Re-export `TaskDismissRequest`, `dismiss_task`, `record_rejected_proposal_memory`, and `list_rejected_proposals` so `__init__.py` CLI handlers import through `dashboard.plugin_api`.

##### 19. `__init__.py` (Modify) `[Increment 1 + Increment 2]`

*   **Type / Scope:** `hermes zerofactory` CLI Entrypoint
*   **Proposed Changes:**
    *   `[Increment 1]` Accept both `"auto-egm"` and `"auto_egm"` on `triage --mode`; add `--auto-egm on|off` to both `board create` and `board update`; add the flat `ZEROFACTORY_WORKFLOW_KIND == "auto_egm"` CLI guard rejecting `approve`, `split`, `memory add`, and `move`.
    *   `[Increment 2]` In `action == "create"`, when `ZEROFACTORY_PO_IDEATION == "1"`, clamp `status = "triage"`, `assignee = "human"`, `priority = "P3"`, `metadata["source"] = "po_ideation"` (and keep `metadata["source"] = "idle_scanner"` for `ZEROFACTORY_IDLE_SCAN == "1"`). Add the flat `ZEROFACTORY_PO_IDEATION == "1"` CLI guard permitting only read commands + `create`. Add `dismiss <task_id> [--reason "..."] [--actor "..."]` calling `dismiss_task()` in-process. Derive `memory add --category` and `memory list --category` choices (`L844, L860`) from `VALID_MEMORY_CATEGORIES`.

##### 20. `profile_manager.py` & `templates/zf-orchestrator/SOUL.md` (Modify) `[Increment 2]`

*   **Type / Scope:** Diagnostics & Orchestrator Template Cleanup
*   **Proposed Changes:**
    *   `profile_manager.py`: Add one concise `run_doctor()` warning when any board has `cron_enabled_zero-factory-po-ideation-{slug} = true` while `enable_cron_scheduler = false` (reusing existing `allow_unattended_approvals` and profile-sync warnings).
    *   `templates/zf-orchestrator/SOUL.md`: Remove conflicting scanner-specific `--status todo --assignee zf-builder` directives (already covered by `skills/zf-orchestrator-ponytail/SKILL.md` and `dispatcher/scanner.py` prompts).

#### Dashboard Frontend & Rebuilt Assets

##### 21. `dashboard/src/App.jsx` (Modify) `[Increment 1 + Increment 2]`

*   **Type / Scope:** Root React State, API Handlers & Modal Prop Wiring
*   **Proposed Changes:**
    *   `[Increment 1]` Add `auto_egm_enabled` to `newBoardForm` / `handleCreateBoardSubmit` (`L142–157, L1590–1625`) and `editBoardForm` / `handleOpenEditBoard` / `handleUpdateBoardSubmit` (`L159–171, L1672–1724`); update `handleTriageTask` (`L1381–1398`) toast for `"auto_egm"`; pass `confirmAction` to `TaskDetailModal` (`L2101–2122`); add `zf-goldfish` to hardcoded 3-agent lists at `L1132–1138, L1188, L1214`; surface toast notice when `create_task` returns `auto_egm_wip_capped`.
    *   `[Increment 2]` Pass `CronModal` opener callback to `EditBoardModal` (`L2149–2177`); update `loadCronJobs` (`L682`, do not default `scan_on_idle: true` on non-scanner jobs; hydrate `po_ideation_interval_hours`), `handleSaveCronJob` (`L784–833`, submit `po_ideation_interval_hours` without overwriting schedule with `idle`), `handleRunCronJob` (`L763–782`, display `res.message` so skip reasons are visible), `filteredCronJobs` (`L1265–1281`, include `po_ideation`), and `handleDismissTask` handler.

##### 22. `dashboard/src/components/ConfirmDialog.jsx` (Modify) `[Increment 2]`

*   **Type / Scope:** React Confirmation & Prompt Modal
*   **Proposed Changes:** Support an optional `allowEmpty: boolean` flag (`L27–29, L63`) so `promptAction` permits submitting an empty optional dismissal reason (resolving `""` on Submit vs. `null` on Cancel).

##### 23. `dashboard/src/components/KanbanBoard.jsx` & `dashboard/src/components/GrillInterviewPanel.jsx` (Modify) `[Increment 1 + Increment 2]`

*   **Type / Scope:** React Kanban Cards & Triage Mode Picker
*   **Proposed Changes:**
    *   `[Increment 1]` Remove raw `JSON.stringify` substring matching (`KanbanBoard.jsx:377–380`) and render triage buttons from `task.stage` in a 2-row compact footer (`Grill`, `EGM`, `Auto EGM`) fitting 220px columns. Replace `STAGE_META.spec_approval` styling with amber/rose `⚠️ Spec Approval • Blocker` when `metadata.goldfish_audit?.has_blockers` is true. Add `Auto EGM` (`"No interview • Human approval required"`) to `GrillInterviewPanel.jsx`.
    *   `[Increment 2]` Render a `💡 PO Proposal` badge on cards where `metadata.source === "po_ideation"`.

##### 24. `dashboard/src/modals/TaskDetailModal.jsx` (Modify) `[Increment 1 + Increment 2]`

*   **Type / Scope:** React Task Detail & Spec Approval Modal
*   **Proposed Changes:**
    *   `[Increment 1]` Add `Auto EGM` trigger button for `triage` tasks; pin an **Assumptions & Goldfish Verdict Banner** above `specification` in `spec_approval` extracting `## Assumptions & Reversible Defaults` from `taskMeta.specification` (falling back to an `Auto EGM` indicator if absent) alongside `goldfish_audit` (`"approved"` -> `APPROVED`, `"revision_requested"` -> `REVISION REQUESTED`, `"unparseable"` -> parse warning); require `confirmAction` confirmation when clicking `Approve Spec` while `has_blockers` is true; reuse `AGENT_META` from `constants.js` for session role rendering at **both** `L712–713` and `L738–739`.
    *   `[Increment 2]` Add a `✕ Dismiss` button (opening `promptAction` with `allowEmpty: true`, closing the modal and refreshing tasks on success) on pre-approval tasks, and display the `💡 PO Proposal` header badge.

##### 25. `dashboard/src/modals/EditBoardModal.jsx`, `dashboard/src/modals/NewBoardModal.jsx`, & `dashboard/src/modals/NewTaskModal.jsx` (Modify) `[Increment 1 + Increment 2]`

*   **Type / Scope:** React Board & Task Modals
*   **Proposed Changes:**
    *   `[Increment 1]` Add `Auto EGM` toggle + inline amber warning callout (matching `Auto-merge`) in `EditBoardModal.jsx` and `NewBoardModal.jsx`; show an inline notice in `NewTaskModal.jsx` stating when the selected board has `Auto EGM` enabled.
    *   `[Increment 2]` Change board `description` from `<input>` to `<textarea>` noting that Scheduled PO Ideation uses it as primary product goals; add a cross-link button opening `CronModal` in `EditBoardModal.jsx` only (no duplicate PO toggle/cadence inputs in board modals).

##### 26. `dashboard/src/modals/CronModal.jsx` & `dashboard/src/views/SessionsView.jsx` (Modify) `[Increment 2]`

*   **Type / Scope:** React Scheduled Jobs Modal & Repository Memory View
*   **Proposed Changes:**
    *   `CronModal.jsx`: Group jobs using `job.category` (`core`, `scanner`, `po_ideation`, `openwiki`) instead of `job.id.startsWith(...)`; label `PO Ideation (Product Proposals -> Human: triage)` distinctly from `Improvement Scanner (Tech Debt -> Todo)`; map PO `last_status` values (`filed`, `no_proposal`, `failed`, `timed_out`) to status pills; display live `job.suppression_reason` and `job.last_error`; render the `po_ideation_interval_hours` (`6–168`) numeric input in the Edit Drawer for `category === "po_ideation"`.
    *   `SessionsView.jsx`: Add `rejected_proposal` category filter chip and badge styling in Repository Memory (`AddMemoryModal.jsx` intentionally omits `rejected_proposal`, keeping creation API/CLI/`dismiss`-only).

##### 27. `dashboard/src/views/InstructionsView.jsx`, `dashboard/dist/index.js`, & `dashboard/dist/style.css` (Modify) `[Increment 1 + Increment 2]`

*   **Type / Scope:** Built-in Documentation View (Doc Sync Surface #3) & Compiled Vite/Tailwind Bundle
*   **Proposed Changes:** Document `Auto EGM`, Scheduled PO Ideation, `rejected_proposal` isolation, and CLI commands (`triage --mode auto-egm`, `dismiss`, `board create|update --auto-egm`), then rebuild `dashboard/dist/index.js` and `dashboard/dist/style.css` via `npm run build`.

#### Mandatory Documentation Sync (`AGENTS.md` Surfaces #1 & #2)

##### 28. `docs/ARCHITECTURE.md`, `docs/FLOWS.md`, `docs/DEBUGGING.md`, `README.md`, & `AGENTS.md` (Modify) `[Increment 1 + Increment 2]`

*   **Type / Scope:** Architecture, Workflow, Debugging, Storefront & Agent Rule Docs (Doc Sync Surfaces #1 & #2)
*   **Proposed Changes:** Update `docs/ARCHITECTURE.md` and `docs/FLOWS.md` with creation-time `Auto EGM`, deterministic verdict capture for read-only `zf-goldfish`, `rejected_proposal` isolation, and unified Step 4 PO ideation (removing stale `zf_scanner_gate.py` references). Update `docs/DEBUGGING.md` with Layer 0 SQLite queries for `settings` PO keys and `rejected_proposal` memories plus triage for unparseable verdicts, suppressed PO runs, and workers stalled by `allow_unattended_approvals = false`. Update `README.md` and `AGENTS.md` with opt-in usage and CLI commands (`triage --mode auto-egm`, `dismiss`, `board create|update --auto-egm`).

#### Automated Test Suites

##### 29. `tests/conftest.py` & `tests/unit/test_migrations.py` (Modify) `[Increment 1 + Increment 2]`

*   **Type / Scope:** Hermetic Test Harness & Migration Unit Tests
*   **Proposed Changes:** Add `ZEROFACTORY_SKIP_PO_IDEATION=1` in `tests/conftest.py` (`L25–29`); test `0003_po_ideation_and_auto_egm.sql` application, idempotency, default `0`, and `OperationalError` fallbacks on minimal DBs in `tests/unit/test_migrations.py`.

##### 30. `tests/unit/dispatcher/test_egm_triage.py`, `test_reaper.py`, & `test_worker_spawner.py` (Modify) `[Increment 1]`

*   **Type / Scope:** Unit Tests (`Auto EGM`, Goldfish Harvest, Recovery & Prompts)
*   **Proposed Changes:**
    *   `test_egm_triage.py`: Verify per-card `Auto EGM`, creation-time board routing (skipping legacy cards, external issues, and WIP `>= 2`), manual drag-back cleanup, Step 2b triage sort precedence (`recovery` > `spec_audit` > manual > `auto_egm`), `default` quality pinning, post-claim `meta` propagation, and `reject` preserving `auto_egm = True` + injecting prior `specification`.
    *   `test_reaper.py`: Verify `_harvest_goldfish_audit()` reading `resolve_profile_state_db("zf-goldfish")` with `started_at >= run_started_at - 5` and `tool_calls IS NULL`, idempotent comment insertion, markdown-stripping `### SPEC AUDIT:` parsing + fail-closed `unparseable`, `specification_updated_at` guard, `curr_asgn != "zf-goldfish"` scoping, and exclusion of `zf-goldfish`/EGM from exhausted-retry `recovery` (failure, lost-PID, timeout paths + `include_blocked=True`).
    *   `test_worker_spawner.py`: Verify `Auto EGM` `zf-orchestrator` prompt (no interview, no `memory add`, `## Assumptions & Reversible Defaults`, prior `specification` injection) and zero-context `zf-goldfish` prompt (no `task_comments`, no CLI command, `### SPEC AUDIT:` format).

##### 31. `tests/unit/dispatcher/test_scanner.py`, `test_scheduler.py`, `test_context_builder.py`, & `tests/unit/dashboard/test_memory_service.py` (Modify) `[Increment 2]`

*   **Type / Scope:** Unit Tests (Background Runner, Wake-Gate, Pre-Digest & Memory Isolation)
*   **Proposed Changes:**
    *   `test_scanner.py` & `test_scheduler.py`: Verify double-`.exit` fix, unified PID/occupancy accounting, per-board mutual exclusion, global 1-PO-worker cap, `600s` `mtime` timeout reaping, `enable_cron_scheduler` enforcement, all 6 wake-gate conditions (scheduled vs `manual=True`), `hermes ... --cli chat --max-turns 25` flag order, `ZEROFACTORY_SKIP_PO_IDEATION` + `ZEROFACTORY_SKIP_WORKER_SPAWN`, and single-writer `'filed'` vs `'no_proposal'` status updates.
    *   `test_context_builder.py`: Verify `digest_board_memories_context()` excludes `rejected_proposal`, and `build_po_ideation_digest()` enforces `<= 32 KB` truncation (preserving dedup lists first), canonical `openwiki/quickstart.md`, and symlink `is_relative_to()` confinement.
    *   `test_memory_service.py`: Verify `search_board_memories()` SQLite fallback fix (`L357`), exclusion of `rejected_proposal` from SQLite and Mem0, unconditional `record_rejected_proposal_memory()` regardless of `auto_record_memory`, and `list_rejected_proposals()` ordered newest-first (`created_at DESC`).

##### 32. `tests/unit/dashboard/test_session_service.py`, `test_cron_routes.py`, `tests/unit/test_doctor.py`, `tests/integration/test_tasks_api.py`, `test_boards_api.py`, `test_memories_api.py`, & `tests/e2e/test_cli_lifecycle.py` (Modify) `[Increment 1 + Increment 2]`

*   **Type / Scope:** Telemetry, Cron, Doctor, Integration & E2E Tests
*   **Proposed Changes:**
    *   `[Increment 1]` Verify `zf-goldfish` across session/activity/stop handlers, `POST /tasks/{id}/triage` (`400` on invalid mode, `auto_egm` clearing on mode switch), `PATCH /boards/{slug}` partial updates, `POST /boards` persisting `auto_egm_enabled`, `recover_task()` rejecting unapproved EGM (`400`), Step-3 excluding `zf-goldfish`, and CLI `triage --mode auto-egm|auto_egm` + `board create|update --auto-egm`.
    *   `[Increment 2]` Verify `create_task()` under `ZEROFACTORY_PO_IDEATION=1` (1-pending `409`, normalized dismissed-title `409`, creation-time `P3`, reprioritizable later, CLI workflow guards), `POST /tasks/{id}/dismiss` (`400` on post-approval tasks, recording `rejected_proposal`, deleting task, cleaning worktree/branch), `DELETE /tasks/{id}` recording `rejected_proposal` on unapproved PO tasks and **not** on post-approval tasks, `POST/PUT /memories` skipping/removing Mem0 vectors for `rejected_proposal` (in `test_memories_api.py`), `DELETE /boards/{slug}` and cron toggle-off terminating active PO workers + deleting PO `settings` keys, `zero-factory-po-ideation-{slug}` cron list/run/update/reset with ISO `last_run_at` and live skip reasons, `doctor` warning when PO enabled with `enable_cron_scheduler = false`, CLI `dismiss` + `memory add/list --category rejected_proposal`, and rebuilt CSS integrity via `tests/unit/dashboard/test_dashboard_css.py`.

### Verification Plan

*   **Increment 1 Checkpoint (Runnable Before Starting Increment 2):**
    *   `python3 -m pytest tests/unit/test_migrations.py tests/unit/dispatcher/test_egm_triage.py tests/unit/dispatcher/test_reaper.py tests/unit/dispatcher/test_worker_spawner.py tests/unit/dashboard/test_session_service.py tests/integration/test_tasks_api.py tests/integration/test_boards_api.py -q`
*   **Compilation & Dashboard Build:**
    *   `npm run build` (must exit `0` and keep `dashboard/dist/index.js` and `dashboard/dist/style.css` synchronized with `dashboard/src/`).
    *   `python3 -m compileall -q .`
*   **Static Analysis & Linting:**
    *   Pinned `ruff check .` and `ruff format --check .` (read-only checks; `.zerofactory/precommit.sh` executes `ruff check --fix .` and `ruff format .`).
*   **Unit Tests:**
    *   `python3 -m pytest tests/unit/ -q` (including `test_dashboard_css.py`).
*   **Integration & E2E Tests:**
    *   `python3 -m pytest tests/integration/ tests/e2e/ -q` (running under hermetic guards `ZEROFACTORY_SKIP_GIT=1`, `ZEROFACTORY_SKIP_WORKER_SPAWN=1`, `ZEROFACTORY_SKIP_PO_IDEATION=1` configured in `tests/conftest.py`).
*   **Full Deterministic Gate:**
    *   `.zerofactory/precommit.sh` must exit `0` (format -> conditional dashboard build -> `python3 -m pytest tests/ -q`); confirm pytest output reports `0 skipped` and all new tests contain explicit assertions matching `dispatcher/slop_gate.py`.

--------------------------------------------------------------------------------

*Drafted with EGM*

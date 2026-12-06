# Zero Factory — Architecture & Deep-Dive Reference

This document holds the detailed technical reference for Zero Factory's runtime architecture, multi-repository workspaces, Mem0 vector memory, token-efficient cron gates, precommit pipeline, and OpenWiki integration. For the quickstart and overview, see [README.md](../README.md). For step-by-step state transitions, see [FLOWS.md](FLOWS.md).

---

## Task Lifecycle & Workflow

Zero Factory organizes the Kanban dashboard into **4 Actor-Based Columns** (`Human`, `Todo`, `Running`, `Done`) backed by **13 Canonical Stages** with strict agent ownership:

| UI Column | Purpose | Stages (`task.stage`) |
|---|---|---|
| **`Human`** | All human decision gates & escalations (0 LLM tokens, sorted by urgency) | `awaiting_merge` (PR ready to merge) ➔ `spec_approval` ➔ `interview` ➔ `blocked` ➔ `triage` |
| **`Todo`** | AI execution queue waiting for concurrency slots | `grill` (`zf-orchestrator`), `spec_draft` (`zf-orchestrator`), `spec_audit` (`zf-goldfish`), `building` (`zf-builder`), `review` (`zf-reviewer`), `recovery` (`zf-orchestrator`) |
| **`Running`** | Active AI worker sessions & deterministic packaging | `grill`, `spec_draft`, `spec_audit`, `building`, `packaging` (precommit & PR, 0 LLM tokens), `review`, `recovery` |
| **`Done`** | Terminal completed & merged tasks | `done` |

1. **Goal Ingestion (`Human` ➔ `triage`)**: Submit a goal via CLI, web UI, or synchronized GitHub issues (parked under `human` assignee with 0 LLM tokens until activated via **Grill Me** or **Run EGM Spec**).
2. **Sequential EGM Triage Pipeline (`spec_draft` ➔ `spec_audit` ➔ `spec_approval`)**:
   - **Elephant Drafting (`zf-orchestrator`)**: Drafts an end-to-end technical specification, system contracts, **Existing Code to Reuse**, **Do Not Touch / Non-Goals**, and acceptance criteria. Pauses in `Human` (`interview`) if operator clarification is needed.
   - **Goldfish Spec Audit (`zf-goldfish`)**: Performs a zero-context adversarial review enforcing the Ponytail 7-Rung Ladder of Laziness, reuse/negative-scope boundaries, and concrete testability criteria.
   - **Human Release Gate (`spec_approval`)**: A human approves via web UI or CLI (`hermes zerofactory approve <task_id>`), promoting single-repo tasks to `Todo` (`building`, `zf-builder`) or splitting multi-repo epics into sibling sub-tasks. Rejecting a spec (`reject`) or requesting changes on a PR automatically records the human feedback as a deduplicated `rejected_path` board memory.
3. **Autonomous Execution (`Running`)**: The dispatcher validates dependencies, enforces valid `(status, assignee)` invariants (`resolve_status_assignee()`), provisions an isolated Git worktree, and launches the stage's owning agent.
   - **Global LLM capacity**: `Settings -> Global Max Concurrent LLM Workers` caps running task agents and in-flight improvement scanners across all boards. Per-board running limits and Max Active Tasks apply independently. No-Agent queue checks do not consume LLM capacity.
4. **Deterministic Precommit, Anti-Slop Gate & PR Creation (`packaging` ➔ `review`)**: When `zf-builder` finishes, the task enters `packaging` (`status="running"`, `awaiting_pr=True`) while the dispatcher executes `.zerofactory/precommit.sh` in the worktree (format ➔ build ➔ tests) followed by the zero-token **Deterministic Anti-Slop Gate** (`dispatcher/slop_gate.py`, blocking leftover debuggers, unresolved placeholder comments, skipped tests, assertion-free new tests, untested production code diffs `> 20` net lines, spec `Do Not Touch` file violations, and a default 800-line `ZEROFACTORY_MAX_DIFF_LINES` cap). If precommit or the slop gate fails, the builder receives exact error logs to auto-fix (up to 3 retries). Once clean, the dispatcher commits, merges with latest main, pushes, opens a GitHub PR, and routes it to `zf-reviewer` with a pre-digested **Diff Hygiene Scorecard** for thematic review (up to 2 cumulative rounds per PR; unresolved Round 2 reviews escalate to `Human: blocked`).
5. **Self-Healing & Autonomous Recovery (`recovery` stage)**:
   - **Deterministic Orphan Reaping (0 Tokens)**: Dead or orphaned worker processes are reaped immediately and returned to `Todo` (`worker_recovered`).
   - **Autonomous Orchestrator Diagnosis (`recovery`)**: When a task exhausts its 3× retry budget and `orchestrator_recovery_count < 1`, it routes to `recovery` (`zf-orchestrator`), which runs `recover --guidance`, `report-bug`, or `block`. Autonomous recovery is strictly capped at 1 attempt per task.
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
├── Board Settings: slug, architecture notes, max_concurrent_running, quality_mode ('default' | 'thorough')
└── Equal Linked Repositories:
    ├── backend (target: main, .zerofactory/precommit.sh, openwiki/)
    ├── frontend (target: main, .zerofactory/precommit.sh, openwiki/)
    └── common-proto (target: main, .zerofactory/precommit.sh)
```

- **Explicit Board Slugs**: Decoupled from any individual repository name.
- **Equal Peer Repositories**: Each repo has its own Git URL, target branch, trusted reviewers, `.zerofactory/precommit.sh`, `openwiki/`, and GitHub issue templates.
- **Per-Board Quality Mode (`default` | `thorough`)**: Boards default to `default` (profile reasoning, template turn limits `120/90/60/30`, 2 PR review rounds). Setting `quality_mode: thorough` passes per-run Hermes CLI flags (`--reasoning high` only as a floor—respecting `none`/`off`/`false` and per-model `agent.reasoning_overrides`, and never downgrading `high`/`xhigh`/`max`/`ultra`—plus elevated turn floors `150/120/80/45` and 3 PR review rounds) without mutating shared `zf-*/config.yaml` files. Background idle scans (`dispatcher/scanner.py`) stay on the `default` budget.
- **Selective One-Way Root Config Sync**: Running `hermes zerofactory setup`, `hermes zerofactory sync-profiles`, or `POST /api/plugins/zerofactory/settings/profiles/sync` copies root-present `model`, `providers` (including `extra_body` sampling parameters), and `agent.reasoning_effort` / `agent.reasoning_overrides` from `~/.hermes/config.yaml` into all four `zf-*/config.yaml` files atomically (`0o600`), removes legacy `default.temperature` keys, and preserves profile-owned `plugins`, `mcp_servers`, `toolsets`, and `agent.max_turns`. `hermes zerofactory doctor` reports drift via the `profile_llm_config` check without printing raw provider credentials.
- **Cross-Service Architecture & Contracts**: `boards.architecture` is injected into agent prompts (`## System Architecture & Inter-Service Contracts`).
- **Side-by-Side Worktree Isolation**: Task worktrees live at `~/.zerofactory/workspaces/<board>/worktrees/<task_id>/<repo_alias>` with sibling repos checked out side-by-side for cross-service inspection.

---

## Mem0 Vector Memory & Agents Dashboard

Zero Factory pairs SQLite `board_memories` with optional **Mem0** (`mem0ai`, `fastembed`, `qdrant-client`) and an embedded Qdrant vector store (`mem0_enabled: false` by default). When Mem0 is disabled or not installed, Zero Factory falls back cleanly to SQLite `board_memories`.

- **Embedders**: `fastembed` (default, 100% local ONNX CPU via `BAAI/bge-small-en-v1.5`, 384-dim) or `openai` (`text-embedding-3-small`, 1536-dim) in dimension-isolated Qdrant collections (`zerofactory_memories_fastembed` vs `zerofactory_memories_openai`).
- **Deterministic Recording (`infer=False`)**: Dual-writes structured facts (`convention`, `gotcha`, `decision`, `rejected_path`, `general`) to Qdrant and SQLite.
- **Automated Extraction**: Extracts learnings on PR merge and from reviewer/rejection comments prefixed with `GOTCHA:`, `CONVENTION:`, `RULE:`, `DECISION:`, `ARCH:`, `REJECTED_PATH:`, `LESSON:`, `LEARNING:`, or `TIP:`.
- **Memory CLI**:
  ```bash
  hermes zerofactory memory list --board <slug> [--category <cat>] [-q <query>]
  hermes zerofactory memory add --board <slug> "<content>" --category convention --tags "test,lint"
  hermes zerofactory memory delete <memory_id>
  ```

---

## Built-in Automation & Token-Efficient Cron Architecture

Periodic automation minimizes LLM token usage via **No-Agent Mode (`no_agent: true`)** and **Wake-Gate Change Detection (`{"wakeAgent": false}`)**:

- **Dispatcher Loop & Reaper** (every 30s, **0 tokens when idle**): Pure Python loop that reaps stuck workers, recovers orphans, enforces `(status, assignee)` invariants, claims `Todo` tasks, and routes 3× exhausted tasks to `recovery`.
- **`zero-factory-improvement-scanner-{board_slug}`** (on idle, **0 tokens when busy/cooldown**): Runs `scripts/zf_scanner_gate.py`. Suppresses execution when repos are unchanged, busy, or in cooldown; wakes `zf-orchestrator` with pre-digested git context when updates exist.
- **`zero-factory-openwiki-update-{board_slug}`** (daily, **0 tokens - No-Agent Mode**): Runs `scripts/zf_openwiki_gate.py`. Syncs `~/.openwiki/wiki-workspaces.json` and files deterministic `todo` refresh tasks when non-doc commits accumulate.

---

## Deterministic Precommit Pipeline (`.zerofactory/precommit.sh`)

Before committing or opening a PR, the dispatcher runs `.zerofactory/precommit.sh [all|format|build|test|install-hook]` inside the task worktree:

1. **`format`**: Runs deterministic formatting/linting (for this repo: pinned `ruff check --fix .` and `ruff format .`, auto-bootstrapped if missing).
2. **`build`**: Compiles sources (`python3 -m compileall -q .`) and, for this repo, conditionally runs `npm run build` whenever files under `dashboard/src/` are modified so `dashboard/dist/` stays in sync.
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

# Rebuild dashboard bundle (JS + Tailwind v4 CSS)
npm install
npm run build
```

`tests/unit/dashboard/test_dashboard_css.py` verifies stylesheet reproducibility and ensures `dashboard/dist/style.css` includes selectors for all variant-prefixed classes referenced by `dashboard/src/`.

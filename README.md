# Zero Factory

**An open-source 24/7 AI software factory for [Hermes Agent](https://github.com/NousResearch/hermes-agent).** Four isolated specialist agents turn GitHub issues and specs into reviewed, precommit-verified Pull Requests inside dedicated Git worktrees—while keeping humans in control of spec approval and final merge.

[Quick Start](#quick-start-zero-to-first-merged-pr) · [Screenshots](#dashboard-screenshots) · [How It Works](#how-it-works) · [Architecture Docs](docs/ARCHITECTURE.md)

> [!NOTE]
> **Active Beta:** Zero Factory is under active development and ships frequent improvements. Run `hermes zerofactory doctor` after upgrades to verify your local setup and profile sync.

---

## See It in Action

* **4-Column Actor Workflow:** Everything requiring a human decision (`awaiting_merge`, `spec_approval`, `interview`, `blocked`, `triage`) lands in **Human** (0 LLM tokens). Queued AI work runs through **Todo** ➔ **Running** (`zf-orchestrator` ➔ `zf-goldfish` ➔ `zf-builder` ➔ `.zerofactory/precommit.sh` + anti-slop gate ➔ `zf-reviewer`) ➔ **Done**.

```text
Human (triage / spec_approval) ──► Todo (AI Queue) ──► Running (Worktree + Agents + Precommit)
                                        ▲                                  │
                                        └── Changes Requested / Recovery ◄─┘
                                                                           ▼
                                              Human (awaiting_merge) ──► Done (Merged PR)
```

---

## Dashboard Screenshots

> See the **[Full Dashboard UI Gallery](docs/SCREENSHOTS.md)** for screenshots of all views (Kanban Board with Overview Summary Strip, Specialist Agents — AI Sessions / Activity / Summaries / Repository Memory, Cron Automation, Global Settings, and the standalone Guide / Instructions page) and modals (Task Detail, New Task, Board Configuration).

#### Kanban Board
4-column actor workflow (`Human`, `Todo`, `Running`, `Done`) with task origin provenance badges (Manual, PO Proposal, Analytics Finding, Idle Scan, OpenWiki, GitHub Issue, Setup), priority/role filters, GitHub issue sync, and live polling.

![Zero Factory Kanban Board](docs/screenshots/board.png)

#### Task Detail Modal
Inspect task stage, priority, target repository, linked Pull Request, acceptance criteria, and advance or manage tasks.

![Task Detail Modal](docs/screenshots/modal-task-detail.png)

---

## How It Works

Zero Factory provisions four isolated Hermes profiles in `~/.hermes/profiles/` so automation never clashes with your personal profile:

| Profile | Role | Responsibility |
|---|---|---|
| **`zf-orchestrator`** | Planner, Analytics & Recovery | Drafts technical specs (interactive EGM or standalone Auto EGM), runs opt-in tech-debt improvement scans (straight to `Todo`), Scheduled PO Ideation (big-feature vertical slices to `Human: triage`), per-board AI Session Analytics tasks (saving reports to **Agents → Summaries**, filing `P3` workflow tasks in `Human: triage`, and optionally publishing sanitized feature requests to `hotcode-dev/zerofactory`), and diagnoses 3× failed tasks (capped at 1 autonomous recovery attempt). |
| **`zf-goldfish`** | Spec Auditor | Runs zero-context adversarial reviews on drafted specs, automatically bouncing `REVISION REQUESTED` verdicts back to `zf-orchestrator` (up to 2 rounds) before human sign-off. |
| **`zf-builder`** | Software Engineer | Implements minimal diffs and tests inside isolated Git worktrees (`~/.zerofactory/workspaces/<board>/worktrees/<task_id>`). |
| **`zf-reviewer`** | PR Gatekeeper | Reviews opened GitHub PRs in up to 2 thematic rounds (Correctness & Tests ➔ Verification & Polish) before human merge. |

Every PR passes through deterministic zero-token hooks and gates:
1. **`.zerofactory/prestart.sh` (opt-in)** — runs in the worktree right before `zf-builder` and `zf-reviewer` begin (dependency hydration, codegen, baseline checks, and optional context injection).
2. **`.zerofactory/precommit.sh`** — format ➔ build ➔ tests, with a configurable timeout (**Settings → Precommit Timeout**, default `300s`) and up to 3 automatic builder fix retries on failure.
3. **Anti-Slop Gate (`dispatcher/slop_gate.py`)** — blocks leftover debuggers, skipped/assertion-free tests, untested diffs >20 lines, and `Do Not Touch` violations (with non-blocking scorecard warnings for >1,000-line diffs).

---

## Quick Start: Zero to First Merged PR

### Prerequisites
* [Hermes Agent](https://github.com/NousResearch/hermes-agent) (`>=0.23.0`) with a configured LLM provider/API key
* `git` and authenticated [GitHub CLI (`gh`)](https://cli.github.com/) (`gh auth login` or `GH_TOKEN`)
* Optional: Node.js (`npx`) if you want OpenWiki MCP enabled inside `zf-builder` / `zf-reviewer`

### 1. Install the Plugin
```bash
hermes plugins install hotcode-dev/zerofactory
```

### 2. Bootstrap Profiles & Run Preflight Diagnostics
For unattended headless execution (recommended for 24/7 operation):
```bash
hermes zerofactory setup --unattended
```
*(Or run `hermes zerofactory setup` to keep `allow_unattended_approvals: false` and approve interactively. Run `hermes zerofactory doctor` at any time to verify `git`, `gh`, LLM keys, profile sync, and approval settings.)*

### 3. Register a Repository Board & Precommit Gate
```bash
hermes zerofactory board create https://github.com/<owner>/<repo>.git --slug my-app
hermes zerofactory setup-repo --board my-app
```
*(Repositories are auto-cloned into `~/.zerofactory/workspaces/<board>/repos/` on creation and on-demand during worktree setup; if a clone fails due to auth or network issues, the Dashboard surfaces a **Repository Not Cloned Locally** banner with a one-click **Clone Now** button.)*

### 4. Start the Dispatcher & Kanban UI
Start the dispatcher in one terminal (or enable `auto_start_dispatcher` in Settings):
```bash
hermes zerofactory start
```
Open the Kanban UI in **`hermes webapp`** (or Hermes Desktop):
```bash
hermes webapp
```
In the Webapp, open **Capabilities → Plugins** (or **Hermes Market → Plugins**), click **Rescan**, enable **Zero Factory**, and click the **Zero Factory** sidebar icon (or press `⌘K` → **Open Zero Factory**).

*(Legacy `hermes dashboard` at `http://localhost:9119/zerofactory` also remains supported.)*

### 5. Ship Your First PR
```bash
# Import a GitHub issue or create a task directly
hermes zerofactory import-gh-issue 42 --board my-app
# or
hermes zerofactory create "Add healthcheck endpoint" --board my-app --status todo --assignee zf-builder
```
Watch the task move through **Todo ➔ Running (`building` ➔ `packaging` ➔ `review`) ➔ Human (`awaiting_merge`)**, then review and merge the PR on GitHub.

---

## Essential CLI Commands

```bash
# Setup & Diagnostics
hermes zerofactory setup [--unattended] [--force]   # Provision zf-* profiles and sync root LLM config
hermes zerofactory doctor                           # Check git, gh auth, profiles, LLM sync drift & settings
hermes zerofactory sync-profiles                    # Sync SOUL.md prompts, root LLM config, and disable auto skill updates
hermes zerofactory start                            # Start foreground dispatcher loop
hermes zerofactory stop [--workers]                 # Stop standalone dispatcher (and active workers/crons with --workers)

# Boards & Tooling
hermes zerofactory board list
hermes zerofactory board create <git_url> [--slug <slug>] [--target-branch <branch>] [--setup-precommit] [--setup-prestart] [--quality-mode default|thorough] [--auto-egm on|off] [--skip-ci on|off]
hermes zerofactory board update <slug> [--quality-mode default|thorough] [--auto-egm on|off] [--skip-ci on|off]
hermes zerofactory board disable <slug>             # Pause automation & stop running workers
hermes zerofactory board enable <slug>              # Resume a paused board
hermes zerofactory setup-repo --board <slug>        # Generate .zerofactory/precommit.sh
hermes zerofactory setup-prestart --board <slug>    # Generate .zerofactory/prestart.sh
hermes zerofactory setup-openwiki --board <slug>    # Generate openwiki/ agent docs

# Tasks
hermes zerofactory list [--status running] [--assignee zf-builder]
hermes zerofactory create "<title>" [--board <slug>] [--target-repos api,web] [--source po_ideation|idle_scanner]
hermes zerofactory triage <task_id> --mode grill|egm|auto-egm
hermes zerofactory import-gh-issue <number> [--board <slug>]
hermes zerofactory approve <task_id> [--split]
hermes zerofactory reject <task_id> --feedback "..."
hermes zerofactory dismiss <task_id> [--reason "..."]  # Dismiss pre-approval task/proposal & record rejected_proposal memory
hermes zerofactory recover <task_id> [--guidance "..."]
hermes zerofactory block <task_id> --reason "..."

# Scheduled Automation (Cron tab UI or CLI — built-in & custom crons)
hermes zerofactory cron list [--board <slug>] [--custom-only] [--json]
hermes zerofactory cron create --name "Dep Drift" --board <slug> --kind both \
  --cron "0 9 * * 1-5" --script ".zerofactory/check-deps.sh" --prompt "Review drift and file triage tasks"
hermes zerofactory cron update custom-dep-drift --interval-hours 12
hermes zerofactory cron enable|disable|delete custom-dep-drift
hermes zerofactory cron run zero-factory-po-ideation-<board_slug>
hermes zerofactory cron logs custom-dep-drift
```

---

## Deep-Dive Documentation

* **[Architecture, Memory, Cron & Precommit Reference](docs/ARCHITECTURE.md)** — Session-per-handoff model, multi-repo boards, SQLite FTS5 + Git-grounded Reflect memory, OpenWiki MCP, and test suites.
* **[Workflow & State Machine Flows](docs/FLOWS.md)** — Step-by-step Mermaid diagrams of every deterministic and agentic path.
* **[Debugging & Incident Playbook](docs/DEBUGGING.md)** — SQLite decision-trail queries, symptom routing, and gotchas.
* **[Strategic Roadmap](docs/ROADMAP.md)** — Multi-repo boards, deep Hermes integrations, and enterprise gates.
* **[Agent Instructions](AGENTS.md)** — Lean repository rules and OpenWiki retrieval contract for coding agents.

## License

See [LICENSE](LICENSE).

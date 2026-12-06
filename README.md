# Zero Factory

**An open-source 24/7 AI software factory for [Hermes Agent](https://github.com/NousResearch/hermes-agent).** Four isolated specialist agents turn GitHub issues and specs into reviewed, precommit-verified Pull Requests inside dedicated Git worktrees—while keeping humans in control of spec approval and final merge.

[Quick Start](#quick-start-zero-to-first-merged-pr) · [Screenshots](#dashboard-screenshots) · [How It Works](#how-it-works) · [Architecture Docs](docs/ARCHITECTURE.md)

> [!NOTE]
> **Active Beta:** Zero Factory is under active development and ships frequent improvements. Run `hermes zerofactory doctor` after upgrades to verify your local setup and profile sync.

---

## See It in Action

* **Kanban + Review Loop Demo:** [zerofactory_demo.mp4](zerofactory_demo.mp4) *(download or host via GitHub release/issue asset URL for inline playback)*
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

### Pages

#### Kanban Board
4-column actor workflow (`Human`, `Todo`, `Running`, `Done`) with priority/role filters, GitHub issue sync, and live polling.

![Zero Factory Kanban Board](docs/screenshots/board.png)

#### Activities & Telemetry
Real-time execution feed across `zf-orchestrator`, `zf-builder`, `zf-reviewer`, and the background dispatcher.

![Zero Factory Activities](docs/screenshots/activities.png)

#### Specialist Agents & Memory
Live status of the 4 specialist profiles, AI session history, and persistent Mem0 repository memory.

![Zero Factory Specialist Agents](docs/screenshots/agents.png)

#### Architecture & Instructions
Built-in reference guide covering architecture, agent roles, lifecycle stages, Git worktrees, and CLI commands.

![Zero Factory Instructions](docs/screenshots/instructions.png)

### Modals

#### Task Detail
Inspect task stage, priority, target repository, linked Pull Request, acceptance criteria, and advance or manage tasks.

![Task Detail Modal](docs/screenshots/modal-task-detail.png)

#### Create New Task
Create tasks directly on any board and target repository with initial stage, priority, and acceptance criteria.

![New Task Modal](docs/screenshots/modal-new-task.png)

#### Board Configuration
Manage linked repositories, target branches, trusted reviewers, `.zerofactory/precommit.sh`, OpenWiki, and issue templates.

![Edit Board Modal](docs/screenshots/modal-board-config.png)

#### Cron Automation
Configure and trigger the task queue watchdog, daily stats, per-board improvement scanners, and OpenWiki sync jobs.

![Cron Automation Modal](docs/screenshots/modal-cron.png)

#### Global Settings
Control WIP limits, max concurrent LLM workers, task timeouts, archive retention, and Mem0 / auto-dispatch toggles.

![Global Settings Modal](docs/screenshots/modal-settings.png)

---

## How It Works

Zero Factory provisions four isolated Hermes profiles in `~/.hermes/profiles/` so automation never clashes with your personal profile:

| Profile | Role | Responsibility |
|---|---|---|
| **`zf-orchestrator`** | Planner & Recovery | Drafts technical specs, runs idle improvement scans, and diagnoses 3× failed tasks (capped at 1 autonomous recovery attempt). |
| **`zf-goldfish`** | Spec Auditor | Runs zero-context adversarial reviews on drafted specs to cut bloat before human sign-off. |
| **`zf-builder`** | Software Engineer | Implements minimal diffs and tests inside isolated Git worktrees (`~/.zerofactory/workspaces/<board>/worktrees/<task_id>`). |
| **`zf-reviewer`** | PR Gatekeeper | Reviews opened GitHub PRs in up to 2 thematic rounds (Correctness & Tests ➔ Verification & Polish) before human merge. |

Every PR passes through two zero-token deterministic gates before reaching review:
1. **`.zerofactory/precommit.sh`** — format ➔ build ➔ tests, with up to 3 automatic builder fix retries on failure.
2. **Anti-Slop Gate (`dispatcher/slop_gate.py`)** — blocks leftover debuggers, skipped/assertion-free tests, untested diffs >20 lines, `Do Not Touch` violations, and oversized PRs.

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

### 4. Start the Dispatcher & Kanban Dashboard
Start the dispatcher in one terminal (or enable `auto_start_dispatcher` in Dashboard Settings):
```bash
hermes zerofactory start
```
Start the dashboard in a second terminal and open **`http://localhost:9119/zerofactory`**:
```bash
hermes dashboard
```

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
hermes zerofactory sync-profiles                    # Sync SOUL.md prompts and root model/providers/reasoning config
hermes zerofactory start                            # Start foreground dispatcher loop

# Boards & Tooling
hermes zerofactory board list
hermes zerofactory board create <git_url> [--slug <slug>] [--target-branch <branch>] [--quality-mode default|thorough]
hermes zerofactory board update <slug> [--quality-mode default|thorough]
hermes zerofactory setup-repo --board <slug>        # Generate .zerofactory/precommit.sh
hermes zerofactory setup-openwiki --board <slug>    # Generate openwiki/ agent docs

# Tasks
hermes zerofactory list [--status running] [--assignee zf-builder]
hermes zerofactory create "<title>" [--board <slug>] [--target-repos api,web]
hermes zerofactory import-gh-issue <number> [--board <slug>]
hermes zerofactory approve <task_id> [--split]
hermes zerofactory reject <task_id> --feedback "..."
hermes zerofactory recover <task_id> [--guidance "..."]
hermes zerofactory block <task_id> --reason "..."
```

---

## Deep-Dive Documentation

* **[Architecture, Memory, Cron & Precommit Reference](docs/ARCHITECTURE.md)** — Session-per-handoff model, multi-repo boards, Mem0 vector memory, OpenWiki MCP, and test suites.
* **[Workflow & State Machine Flows](docs/FLOWS.md)** — Step-by-step Mermaid diagrams of every deterministic and agentic path.
* **[Debugging & Incident Playbook](docs/DEBUGGING.md)** — SQLite decision-trail queries, symptom routing, and gotchas.
* **[Strategic Roadmap](ROADMAP.md)** — Multi-repo boards, standalone runtime plans, and enterprise gates.
* **[Agent Instructions](AGENTS.md)** — Lean repository rules and OpenWiki retrieval contract for coding agents.

## License

See [LICENSE](LICENSE).

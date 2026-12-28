# Zero Factory Dashboard UI Gallery

Visual tour of the Zero Factory Kanban dashboard (`http://localhost:9119/zerofactory`) across all main views and configuration modals.

[← Back to README](../README.md)

---

## Pages

### Kanban Board
4-column actor workflow (`Human`, `Todo`, `Running`, `Done`) with priority/role filters, GitHub issue sync, and live polling.

![Zero Factory Kanban Board](screenshots/board.png)

### Specialist Agents (AI Sessions, Activity & Memory)
Unified **Agents** tab with 4 clickable specialist status cards (`zf-orchestrator`, `zf-goldfish`, `zf-builder`, `zf-reviewer`) above three board-scoped sub-tabs: **AI Sessions** (default), **Activity**, and **Repository Memory**.

![Zero Factory Specialist Agents](screenshots/agents.png)

#### Activity Sub-Tab (Board-Scoped Event Timeline)
Real-time execution log, dispatch states, PR review outcomes, and expandable details under **Agents → Activity**.

![Zero Factory Activities](screenshots/activities.png)

### Cron Automation
Configure and trigger the task queue watchdog, per-board improvement scanners, PO ideation, memory reflect, and OpenWiki sync jobs in the **Cron** tab.

![Cron Automation](screenshots/modal-cron.png)

### Global Settings
Control WIP limits, max concurrent LLM workers, global max turns, task timeouts, archive retention, profile sync, Langfuse tracing, and automation toggles in the **Settings** tab.

![Global Settings](screenshots/modal-settings.png)

### Architecture & Instructions (Guide Page)
Standalone full-width reference guide opened from the header **`📖 Guide`** button covering architecture, agent roles, lifecycle stages, Git worktrees, and CLI commands.

![Zero Factory Instructions](screenshots/instructions.png)

---

## Modals

### Task Detail
Inspect task stage, priority, target repository, linked Pull Request, acceptance criteria, and advance or manage tasks.

![Task Detail Modal](screenshots/modal-task-detail.png)

### Create New Task
Create tasks directly on any board and target repository with initial stage, priority, and acceptance criteria.

![New Task Modal](screenshots/modal-new-task.png)

### Board Configuration
Manage linked repositories, target branches, trusted reviewers, `.zerofactory/precommit.sh`, OpenWiki, and issue templates.

![Edit Board Modal](screenshots/modal-board-config.png)

# Zero Factory — Agent Instructions

Zero Factory is a native **Hermes Agent Plugin** (`requires_hermes: >=0.23.0`) implementing a 24/7 autonomous software factory with four isolated profiles (`zf-orchestrator`, `zf-goldfish`, `zf-builder`, `zf-reviewer`), Git worktree isolation, deterministic precommit/anti-slop gates, and an embedded SQLite + React Kanban dashboard.

> [!IMPORTANT]
> **Documentation Sync Rule (Mandatory)**
> Whenever you change architecture, task lifecycle/states, CLI commands, API behavior, or UI workflows, update all three documentation surfaces in the same change:
> 1. **`docs/`** (`docs/ARCHITECTURE.md`, `docs/FLOWS.md`, `docs/DEBUGGING.md`, and relevant design docs)
> 2. **`README.md`** (human-facing storefront & quickstart) and **`AGENTS.md`** (if agent rules or repo map change)
> 3. **Dashboard Instruction Pages** (`dashboard/src/views/InstructionsView.jsx`) — and rebuild the bundles with `npm run build` (`dashboard/dist/index.js`, `dashboard/dist/style.css`, and `desktop/plugin.js`).

## Key References

- **Architecture, Memory, Cron & Precommit:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **Step-by-step Workflow & State Machine:** [docs/FLOWS.md](docs/FLOWS.md)
- **Incident & Debugging Playbook:** [docs/DEBUGGING.md](docs/DEBUGGING.md)
- **Product Roadmap:** [docs/ROADMAP.md](docs/ROADMAP.md)
- **Human Storefront & Quick Start:** [README.md](README.md)

## Repository Map

- `__init__.py` — Plugin registration, lifecycle hooks, and `hermes zerofactory` CLI commands.
- `profile_manager.py` — Provisioning, template sync, and `doctor` preflight checks for `zf-*` profiles.
- `settings.py` — Global settings defaults and SQLite loader.
- `dispatcher/` — Autonomous dispatch loop, Git worktree manager, precommit/slop gate, and recovery.
- `dashboard/` — FastAPI REST API (`plugin_api.py`, `routes/`) and React/Vite/Tailwind UI (`src/`, `dist/`).
- `desktop/` — Built `@hermes/plugin-sdk` ESM bundle (`plugin.js`) for `hermes webapp` and Hermes Desktop.
- `scripts/` — Zero-token wake-gate and GitHub setup scripts.
- `templates/` & `skills/` — Version-controlled profile templates (`SOUL.md`, `config.yaml`) and Ponytail/OpenWiki skills.
- `tests/` — Hermetic `unit/`, `integration/`, and `e2e/` pytest suites.

## Validation & Build Commands

```bash
# Opt-in deterministic worktree pre-start check (hydrates node_modules, checks toolchain & compileall)
.zerofactory/prestart.sh

# Full deterministic precommit gate (ruff check/format, compileall, conditional dashboard build, pytest)
.zerofactory/precommit.sh

# Targeted test tiers
python3 -m pytest tests/unit/ -q
python3 -m pytest tests/integration/ -q
python3 -m pytest tests/e2e/ -q

# Rebuild dashboard bundle after editing dashboard/src/
npm run build
```

<!-- OPENWIKI:START -->

## OpenWiki

This repository has a generated `openwiki/` evidence index. It is optional just-in-time context, not required startup reading.

- Do not enumerate, preload, or search wikis at task start. Use retrieval when the user asks for it, when unfamiliar architecture or dependency behavior materially affects the task, or when source inspection leaves an important uncertainty. Stop once the question is grounded.
- When those conditions apply and OpenWiki retrieval tools are available, use `openwiki_search` for just-in-time context and `openwiki_read` for the relevant complete sections. If search returns `workspace_required`, ask which listed workspace to use and retry with its ID.
- Use `openwiki_list_workspaces` or `openwiki_list_wikis` when workspace membership itself needs to be discovered.
- If the retrieval tools are unavailable, read `openwiki/quickstart.md` and follow its links to the relevant pages.
- Treat source code and tests as authoritative. A brief's unknowns and review items are verification gaps, not automatic requirements.
- Prefer the narrowest quiet validation that proves the changed behavior. Preserve complete failure output.

Use the repository's documented maintenance process to refresh generated pages after source changes. Check its configuration and completed runs before relying on automatic updates. Do not hand-edit generated OpenWiki pages unless explicitly asked; prefer updating source code/docs and letting OpenWiki regenerate.

<!-- OPENWIKI:END -->

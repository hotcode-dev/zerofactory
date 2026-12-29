"""Zero Factory Pre-Start Service — Status detection, prompt generation, and setup task management."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_PLUGIN_ROOT = str(Path(__file__).resolve().parent.parent)
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)
_DASHBOARD_ROOT = str(Path(__file__).resolve().parent)
if _DASHBOARD_ROOT not in sys.path:
    sys.path.insert(0, _DASHBOARD_ROOT)

try:
    from .setup_common import (
        check_board_setup_status,
        create_setup_task,
        get_repo_resolver,  # noqa: F401  (re-exported for API compatibility)
    )
except (ImportError, ValueError):
    from setup_common import (  # type: ignore
        check_board_setup_status,
        create_setup_task,
        get_repo_resolver,  # noqa: F401  (re-exported for API compatibility)
    )

PRESTART_RELATIVE_PATH = ".zerofactory/prestart.sh"
SETUP_PRESTART_TASK_TITLE = "chore(repo): setup Zero Factory prestart script"
SETUP_PRESTART_TASK_TITLE_PREFIX = "chore(repo): setup Zero Factory prestart"
SETUP_PRESTART_TASK_DEDUP_KEY = "setup:prestart"


def build_prestart_setup_task_prompt(
    board_slug: str, repo_path: Path | None = None, repo_alias: str | None = None
) -> str:
    """Generate structured instructions for zf-builder to inspect repo and generate .zerofactory/prestart.sh."""
    path_hint = f" (`{repo_path}`)" if repo_path else ""
    target_desc = f"repository `{repo_alias}`" if repo_alias else "this repository"
    return f"""Set up the opt-in Zero Factory worktree pre-start script for {target_desc}{path_hint} on board `{board_slug}`.

## Target
File: `{PRESTART_RELATIVE_PATH}`

## Goal
Create a fast, idempotent, deterministic bootstrap script (0 LLM tokens) that the Zero Factory dispatcher runs inside each isolated Git worktree immediately before `zf-builder` or `zf-reviewer` starts — eliminating repetitive dependency hydration, codegen, and environment-discovery turns.

## Dispatcher Contract (`dispatcher/worker_spawner.py:run_worktree_prestart`)
- Executed **for worktree-backed workers (`zf-builder` and `zf-reviewer`)** right before prompt assembly with `cwd=<worktree>` and clean child environment plus:
  `ZEROFACTORY_TASK_ID`, `ZEROFACTORY_BOARD_SLUG`, `ZEROFACTORY_REPO_ALIAS`, `ZEROFACTORY_BRANCH`, `ZEROFACTORY_WORKSPACE`, `ZEROFACTORY_ASSIGNEE`.
- Default timeout: `300s` (target `<5–10s` on the warm path; do **not** run the full slow test suite here — that belongs in `.zerofactory/precommit.sh`).
- **Exit code `0`**: Non-empty stdout (capped at `4,000` chars) is injected directly into the worker's prompt under `## Worktree Pre-Start Context (.zerofactory/prestart.sh)`.
- **Non-zero exit code (not `78`)**: Combined stdout/stderr is injected as `## ⚠️ Worktree Pre-Start Warning` so the worker immediately sees baseline/environment issues without burning turns discovering them.
- **Exit code `78` (`EX_CONFIG`)**: Hard environment block — aborts worker launch without spending any LLM tokens. Reserve exit `78` strictly for unrecoverable hard prerequisites (e.g., primary runtime compiler/interpreter missing from `PATH`).

## Instructions
1. **Inspect Repository Tooling & Worktree Friction**:
   Check project manifests (`pyproject.toml`, `requirements*.txt`, `package.json`, `go.mod`, `Cargo.toml`, `Makefile`, `.zerofactory/precommit.sh`, `.gitignore`) to determine what a fresh `git worktree` lacks or needs before coding:
   - **Node.js / TypeScript**: Fresh Git worktrees do not contain gitignored `node_modules/`. If `package.json` exists and `node_modules/` is absent, hydrate it as a real directory (NEVER a symlink if `.gitignore` uses `node_modules/` with a trailing slash — Git tracks symlinks matching `dir/` patterns!). Copy from the main checkout via `git rev-parse --git-common-dir` when lockfiles match, or run `npm ci --prefer-offline --no-audit --no-fund` / `pnpm install --frozen-lockfile`.
   - **Python**: Unset leaked `PYTHONPATH`, verify `python3` exists (exit `78` if absent), verify/hydrate test & lint deps matching `.zerofactory/precommit.sh`, and run a fast `python3 -m compileall -q` sanity check.
   - **Go / Rust / Codegen**: Verify compiler/toolchain, hydrate caches or run fast codegen (e.g., protobuf/OpenAPI/sqlc) only when generated outputs are gitignored or out of date.

2. **Write `{PRESTART_RELATIVE_PATH}`**:
   - Start with `#!/usr/bin/env bash` and `set -uo pipefail`.
   - Resolve `ROOT_DIR="$(cd "$(dirname "${{BASH_SOURCE[0]}}")/.." && pwd)"` and `cd "$ROOT_DIR"`.
   - Keep it **idempotent** and **git-clean** (must leave `git status --porcelain` unchanged on tracked files and must never create untracked artifacts).
   - Print a compact, high-signal context block (`< 1,500` chars) to stdout containing:
     - Worktree path, task ID (if `ZEROFACTORY_TASK_ID` is set), Git branch, HEAD commit, and dirty file count
     - Detected runtime/toolchain versions and dependency hydration status
     - Fast baseline check result (e.g., `compileall` / `tsc --noEmit` / `go vet` / `cargo check`)
     - Exact copy-pasteable verification commands (`.zerofactory/precommit.sh`, targeted unit test command, build command)
   - Exit `0` when ready, `1` if soft warnings/baseline checks failed, or `78` if a required core runtime is missing.

3. **Verify Execution**:
   - Make executable: `chmod +x {PRESTART_RELATIVE_PATH}`.
   - Run `./{PRESTART_RELATIVE_PATH}` in your workspace and verify:
     - Exits with code `0`
     - Stdout is concise (`< 4,000` chars) and informative
     - Running it twice is idempotent and leaves no unexpected untracked/modified files in `git status`.
   - If `.zerofactory/precommit.sh` exists, run `./.zerofactory/precommit.sh` to verify everything passes.

4. **Complete Task**:
   - Once `{PRESTART_RELATIVE_PATH}` is created, executable, and verified working:
     Mark task done via `hermes zerofactory move <task_id> done`.
   - (NOTE: Do NOT run git add/commit/push manually. The dispatcher automatically verifies precommit and stages/commits/opens PR upon task completion).
"""


def check_board_prestart_status(
    board_slug: str, repo_alias: str | None = None
) -> dict[str, Any]:
    """Check if .zerofactory/prestart.sh exists for a repository and check active setup task status."""
    return check_board_setup_status(
        board_slug,
        repo_alias=repo_alias,
        has_key="has_prestart",
        path_key="prestart_path",
        preview_key="script_preview",
        target_relpath=PRESTART_RELATIVE_PATH,
        title_prefix=SETUP_PRESTART_TASK_TITLE_PREFIX,
        dedup_substring=SETUP_PRESTART_TASK_DEDUP_KEY,
        preview_relpath=PRESTART_RELATIVE_PATH,
    )


def create_prestart_setup_task(
    board_slug: str, repo_alias: str | None = None, actor: str = "user"
) -> dict[str, Any]:
    """Create or return an existing setup task to generate .zerofactory/prestart.sh for a repository."""
    return create_setup_task(
        board_slug,
        repo_alias=repo_alias,
        status_checker=check_board_prestart_status,
        title=SETUP_PRESTART_TASK_TITLE,
        prompt_builder=build_prestart_setup_task_prompt,
        files=[PRESTART_RELATIVE_PATH],
        dedup_key=SETUP_PRESTART_TASK_DEDUP_KEY,
        progress_label="Prestart",
        created_label="prestart",
        actor=actor,
    )

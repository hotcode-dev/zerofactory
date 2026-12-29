"""Unit tests for dashboard/prestart_service.py and the repo's .zerofactory/prestart.sh script."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from dashboard.db import get_db_conn, init_db
from dashboard.prestart_service import (
    PRESTART_RELATIVE_PATH,
    SETUP_PRESTART_TASK_DEDUP_KEY,
    SETUP_PRESTART_TASK_TITLE,
    build_prestart_setup_task_prompt,
    check_board_prestart_status,
    create_prestart_setup_task,
)
from dispatcher.worker_spawner import (
    PRESTART_HARD_BLOCK_EXIT_CODE,
    PRESTART_OUTPUT_MAX_CHARS,
    run_worktree_prestart,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
REPO_PRESTART = REPO_ROOT / ".zerofactory" / "prestart.sh"


def _seed_board(slug: str, repo_alias: str | None = None) -> None:
    from dashboard.models import BoardCreate, BoardRepoCreate
    from dashboard.routes.boards import create_board

    init_db()
    alias = repo_alias or slug
    create_board(
        BoardCreate(
            slug=slug,
            description="Test board",
            auto_setup_precommit=False,
            auto_setup_prestart=False,
            repositories=[
                BoardRepoCreate(
                    repo_alias=alias,
                    git_url=f"https://github.com/org/{alias}.git",
                    target_branch="main",
                )
            ],
        )
    )


def test_build_prestart_setup_task_prompt_contains_contract():
    prompt = build_prestart_setup_task_prompt(
        "demo-board", repo_path=Path("/tmp/demo"), repo_alias="demo-api"
    )
    assert PRESTART_RELATIVE_PATH in prompt
    assert "demo-board" in prompt
    assert "demo-api" in prompt
    assert "78" in prompt
    assert "ZEROFACTORY_TASK_ID" in prompt
    assert "ZEROFACTORY_ASSIGNEE" in prompt
    assert "zf-reviewer" in prompt
    assert "hermes zerofactory move <task_id> done" in prompt


def test_check_and_create_prestart_setup_task_lifecycle(
    initialized_db: Path, tmp_path: Path
):
    _seed_board("ps-board", "ps-repo")
    fake_repo = tmp_path / "ps-repo"
    fake_repo.mkdir()

    with patch(
        "dashboard.setup_common.get_repo_resolver",
        return_value=lambda _cfg: fake_repo,
    ):
        status = check_board_prestart_status("ps-board")
        assert status["ok"] is True
        assert status["has_prestart"] is False
        assert status["prestart_path"] is None
        assert status["pending_task_id"] is None

        created = create_prestart_setup_task("ps-board", actor="zf-orchestrator")
        assert created["ok"] is True
        assert created["already_exists"] is False
        task_id = created["task_id"]
        assert task_id

        # Second call deduplicates to the existing active task
        deduped = create_prestart_setup_task("ps-board", actor="user")
        assert deduped["ok"] is True
        assert deduped["already_exists"] is True
        assert deduped["task_id"] == task_id

        # Status reports pending task while script is still absent
        status_pending = check_board_prestart_status("ps-board")
        assert status_pending["has_prestart"] is False
        assert status_pending["pending_task_id"] == task_id

        # Verify created task metadata & title
        with get_db_conn() as conn:
            row = conn.execute(
                "SELECT title, priority, assignee, metadata FROM tasks WHERE id = ?",
                (task_id,),
            ).fetchone()
        assert row["title"] == SETUP_PRESTART_TASK_TITLE
        assert row["priority"] == "P0"
        assert row["assignee"] == "zf-builder"
        assert SETUP_PRESTART_TASK_DEDUP_KEY in row["metadata"]
        assert '"skip_untested_check": true' in row["metadata"].lower()

        # Once .zerofactory/prestart.sh exists on disk, status detects it + preview
        ps_file = fake_repo / ".zerofactory" / "prestart.sh"
        ps_file.parent.mkdir(parents=True, exist_ok=True)
        ps_file.write_text("#!/usr/bin/env bash\necho 'ready'\n", encoding="utf-8")

        status_present = check_board_prestart_status("ps-board")
        assert status_present["has_prestart"] is True
        assert status_present["prestart_path"] == str(ps_file)
        assert "echo 'ready'" in (status_present["script_preview"] or "")


def test_repo_prestart_script_exists_and_runs_cleanly():
    """This repo's own .zerofactory/prestart.sh is executable and passes via run_worktree_prestart."""
    assert REPO_PRESTART.is_file()
    mode = REPO_PRESTART.stat().st_mode
    assert bool(mode & stat.S_IXUSR), ".zerofactory/prestart.sh must be executable"

    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("ZEROFACTORY_SKIP_PRESTART", None)
        os.environ.pop("ZEROFACTORY_SKIP_GIT", None)
        res = run_worktree_prestart(
            REPO_ROOT,
            task_id="zf-self-check",
            board_slug="zerofactory",
            repo_alias="zerofactory",
            branch_name="main",
        )

    assert res["ran"] is True
    assert res["ok"] is True
    assert res["exit_code"] == 0
    assert res["hard_blocked"] is False
    assert len(res["output"]) <= PRESTART_OUTPUT_MAX_CHARS
    assert "Task: zf-self-check" in res["output"]
    assert "Python:" in res["output"]
    assert "compileall=ok" in res["output"]
    assert (
        "## Worktree Pre-Start Context (.zerofactory/prestart.sh)"
        in res["prompt_block"]
    )


def test_repo_prestart_hydrates_node_modules_as_real_directory_in_worktree(
    tmp_path: Path,
):
    """In a linked git worktree missing node_modules/, prestart.sh copies a real directory (not a symlink)."""
    main_repo = tmp_path / "main-repo"
    main_repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=str(main_repo), check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=str(main_repo),
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test"], cwd=str(main_repo), check=True
    )
    (main_repo / ".gitignore").write_text(
        "node_modules/\n__pycache__/\n", encoding="utf-8"
    )
    (main_repo / "package.json").write_text('{"name":"demo"}\n', encoding="utf-8")
    (main_repo / "package-lock.json").write_text(
        '{"lockfileVersion":3}\n', encoding="utf-8"
    )
    (main_repo / "app.py").write_text("x = 1\n", encoding="utf-8")
    zf_dir = main_repo / ".zerofactory"
    zf_dir.mkdir()
    shutil.copy2(REPO_PRESTART, zf_dir / "prestart.sh")

    subprocess.run(["git", "add", "."], cwd=str(main_repo), check=True)
    subprocess.run(
        ["git", "commit", "-q", "-m", "init"], cwd=str(main_repo), check=True
    )

    # Populate gitignored node_modules in main checkout
    main_nm = main_repo / "node_modules" / "demo-pkg"
    main_nm.mkdir(parents=True)
    (main_nm / "index.js").write_text("module.exports = 42;\n", encoding="utf-8")

    # Add linked worktree (which starts without node_modules)
    wt = tmp_path / "wt-task"
    subprocess.run(
        ["git", "worktree", "add", "-q", "-b", "task/test-wt", str(wt)],
        cwd=str(main_repo),
        check=True,
    )
    assert not (wt / "node_modules").exists()

    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("ZEROFACTORY_SKIP_PRESTART", None)
        os.environ.pop("ZEROFACTORY_SKIP_GIT", None)
        res = run_worktree_prestart(wt, task_id="zf-wt-1", board_slug="demo")

    assert res["ok"] is True
    assert "hydrated (copied from main checkout)" in res["output"]
    wt_nm = wt / "node_modules"
    assert wt_nm.is_dir()
    assert not wt_nm.is_symlink(), (
        "node_modules must be a real dir so .gitignore node_modules/ ignores it"
    )
    assert (wt_nm / "demo-pkg" / "index.js").is_file()

    # Worktree git status must remain completely clean!
    st = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=str(wt),
        capture_output=True,
        text=True,
        check=True,
    )
    assert st.stdout.strip() == ""


def test_repo_prestart_reports_compileall_failure_as_soft_warning(tmp_path: Path):
    """A syntax error in the worktree causes prestart.sh to exit 1 (soft warning, not hard block)."""
    zf_dir = tmp_path / ".zerofactory"
    zf_dir.mkdir()
    shutil.copy2(REPO_PRESTART, zf_dir / "prestart.sh")
    (tmp_path / "broken.py").write_text("def broken(:\n", encoding="utf-8")

    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("ZEROFACTORY_SKIP_PRESTART", None)
        os.environ.pop("ZEROFACTORY_SKIP_GIT", None)
        res = run_worktree_prestart(tmp_path, task_id="zf-broken-1")

    assert res["ran"] is True
    assert res["ok"] is False
    assert res["exit_code"] == 1
    assert res["hard_blocked"] is False
    assert "compileall=failed" in res["output"]
    assert "Worktree Pre-Start Warning" in res["prompt_block"]


def test_repo_prestart_exits_78_when_python3_missing(tmp_path: Path):
    """Missing python3 triggers EX_CONFIG (exit 78) hard block."""
    zf_dir = tmp_path / ".zerofactory"
    zf_dir.mkdir()
    script = zf_dir / "prestart.sh"
    shutil.copy2(REPO_PRESTART, script)

    # Create a tiny bin dir containing only bash/dirname/cd builtins (no python3)
    empty_bin = tmp_path / "empty_bin"
    empty_bin.mkdir()
    bash_path = shutil.which("bash")
    assert bash_path
    proc = subprocess.run(
        [bash_path, str(script)],
        cwd=str(tmp_path),
        env={"PATH": str(empty_bin)},
        capture_output=True,
        text=True,
    )
    assert proc.returncode == PRESTART_HARD_BLOCK_EXIT_CODE
    assert "HARD BLOCK" in proc.stdout

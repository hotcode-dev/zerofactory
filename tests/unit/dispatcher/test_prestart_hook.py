"""Unit tests for the opt-in deterministic .zerofactory/prestart.sh worktree hook."""

from __future__ import annotations

import os
import stat
import sqlite3
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

from dispatcher.worker_spawner import (
    PRESTART_HARD_BLOCK_EXIT_CODE,
    run_worktree_prestart,
    spawn_agent_worker,
)


def _write_prestart(workdir: Path, body: str, executable: bool = True) -> Path:
    zf_dir = workdir / ".zerofactory"
    zf_dir.mkdir(parents=True, exist_ok=True)
    script = zf_dir / "prestart.sh"
    script.write_text("#!/usr/bin/env bash\n" + body + "\n", encoding="utf-8")
    if executable:
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return script


def test_prestart_noop_when_missing(tmp_path: Path):
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("ZEROFACTORY_SKIP_PRESTART", None)
        os.environ.pop("ZEROFACTORY_SKIP_GIT", None)
        res = run_worktree_prestart(tmp_path, task_id="zf-test-1")
    assert res["ran"] is False
    assert res["ok"] is True
    assert res["prompt_block"] == ""


def test_prestart_skipped_when_env_flag_set(tmp_path: Path):
    _write_prestart(tmp_path, 'echo "should not run"')
    with patch.dict(os.environ, {"ZEROFACTORY_SKIP_PRESTART": "1"}):
        res = run_worktree_prestart(tmp_path, task_id="zf-test-2")
    assert res["ran"] is False


def test_prestart_exit_zero_injects_context_block(tmp_path: Path):
    _write_prestart(
        tmp_path,
        'echo "ENV_READY task=$ZEROFACTORY_TASK_ID board=$ZEROFACTORY_BOARD_SLUG role=$ZEROFACTORY_ASSIGNEE"',
    )
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("ZEROFACTORY_SKIP_PRESTART", None)
        os.environ.pop("ZEROFACTORY_SKIP_GIT", None)
        res = run_worktree_prestart(
            tmp_path, task_id="zf-test-3", board_slug="my-app", assignee="zf-reviewer"
        )
    assert res["ran"] is True
    assert res["ok"] is True
    assert res["exit_code"] == 0
    assert "ENV_READY task=zf-test-3 board=my-app role=zf-reviewer" in res["output"]
    assert (
        "## Worktree Pre-Start Context (.zerofactory/prestart.sh)"
        in res["prompt_block"]
    )


def test_prestart_nonzero_exit_produces_warning_block(tmp_path: Path):
    _write_prestart(tmp_path, 'echo "baseline lint broken" >&2; exit 2')
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("ZEROFACTORY_SKIP_PRESTART", None)
        os.environ.pop("ZEROFACTORY_SKIP_GIT", None)
        res = run_worktree_prestart(tmp_path, task_id="zf-test-4")
    assert res["ran"] is True
    assert res["ok"] is False
    assert res["exit_code"] == 2
    assert res["hard_blocked"] is False
    assert "Worktree Pre-Start Warning" in res["prompt_block"]
    assert "baseline lint broken" in res["prompt_block"]


def test_prestart_exit_78_hard_blocks_builder_spawn(tmp_path: Path):
    _write_prestart(
        tmp_path,
        f'echo "missing required SDK" >&2; exit {PRESTART_HARD_BLOCK_EXIT_CODE}',
    )
    db_file = tmp_path / "zf.db"
    with sqlite3.connect(str(db_file)) as conn:
        conn.execute(
            "CREATE TABLE task_activity (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, actor TEXT, action TEXT, details TEXT, created_at INTEGER)"
        )
        conn.commit()

    real_popen = subprocess.Popen
    spawn_calls = []

    def selective_popen(cmd, *args, **kwargs):
        if isinstance(cmd, list) and "zf-runner" in cmd:
            spawn_calls.append((cmd, kwargs))
            m = MagicMock()
            m.pid = 9999
            m.poll.return_value = 0
            return m
        return real_popen(cmd, *args, **kwargs)

    with (
        patch.dict(
            os.environ,
            {"ZEROFACTORY_DB": str(db_file)},
            clear=False,
        ),
        patch(
            "dispatcher.check_unresolved_conflicts_safe", return_value=(True, [], "")
        ),
        patch("subprocess.Popen", side_effect=selective_popen),
    ):
        os.environ.pop("ZEROFACTORY_SKIP_WORKER_SPAWN", None)
        os.environ.pop("ZEROFACTORY_SKIP_PRESTART", None)
        os.environ.pop("ZEROFACTORY_SKIP_GIT", None)
        pid, sess = spawn_agent_worker(
            task_id="zf-test-5",
            title="Build feature",
            description="Details",
            priority="P1",
            assignee="zf-builder",
            workspace_path=str(tmp_path),
            branch_name="task/zf-test-5",
            board_slug="my-app",
        )

    assert pid is None
    assert sess is None
    assert spawn_calls == []
    with sqlite3.connect(str(db_file)) as conn:
        row = conn.execute(
            "SELECT action, details FROM task_activity WHERE task_id = 'zf-test-5'"
        ).fetchone()
        assert row is not None
        assert row[0] == "prestart_failed"
        assert "78" in row[1]


def test_prestart_exit_78_hard_blocks_reviewer_spawn(tmp_path: Path):
    _write_prestart(
        tmp_path,
        f'echo "missing required SDK for $ZEROFACTORY_ASSIGNEE" >&2; exit {PRESTART_HARD_BLOCK_EXIT_CODE}',
    )
    db_file = tmp_path / "zf_rev_hb.db"
    with sqlite3.connect(str(db_file)) as conn:
        conn.execute(
            "CREATE TABLE task_activity (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, actor TEXT, action TEXT, details TEXT, created_at INTEGER)"
        )
        conn.commit()

    real_popen = subprocess.Popen
    spawn_calls = []

    def selective_popen(cmd, *args, **kwargs):
        if isinstance(cmd, list) and "zf-runner" in cmd:
            spawn_calls.append((cmd, kwargs))
            m = MagicMock()
            m.pid = 9998
            m.poll.return_value = 0
            return m
        return real_popen(cmd, *args, **kwargs)

    with (
        patch.dict(os.environ, {"ZEROFACTORY_DB": str(db_file)}, clear=False),
        patch("subprocess.Popen", side_effect=selective_popen),
    ):
        os.environ.pop("ZEROFACTORY_SKIP_WORKER_SPAWN", None)
        os.environ.pop("ZEROFACTORY_SKIP_PRESTART", None)
        os.environ.pop("ZEROFACTORY_SKIP_GIT", None)
        pid, sess = spawn_agent_worker(
            task_id="zf-rev-hb",
            title="Review feature",
            description="Review",
            priority="P1",
            assignee="zf-reviewer",
            workspace_path=str(tmp_path),
            branch_name="task/zf-rev-hb",
            board_slug="my-app",
        )

    assert pid is None
    assert sess is None
    assert spawn_calls == []
    with sqlite3.connect(str(db_file)) as conn:
        row = conn.execute(
            "SELECT action, details FROM task_activity WHERE task_id = 'zf-rev-hb'"
        ).fetchone()
        assert row is not None
        assert row[0] == "prestart_failed"
        assert "78" in row[1]
        assert "zf-reviewer" in row[1]


def test_prestart_runs_for_builder_and_reviewer_not_orchestrator_or_goldfish(
    tmp_path: Path,
):
    log_file = tmp_path / "ran.log"
    _write_prestart(
        tmp_path,
        f'echo "$ZEROFACTORY_ASSIGNEE" >> "{log_file}"; echo "bootstrapped:$ZEROFACTORY_ASSIGNEE"',
    )

    mock_proc = MagicMock()
    mock_proc.pid = 4242
    mock_proc.poll.return_value = 0

    real_popen = subprocess.Popen
    spawn_cmds = []

    def selective_popen(cmd, *args, **kwargs):
        if isinstance(cmd, list) and "zf-runner" in cmd:
            spawn_cmds.append(cmd)
            return mock_proc
        return real_popen(cmd, *args, **kwargs)

    with (
        patch("subprocess.Popen", side_effect=selective_popen),
        patch(
            "dispatcher.check_unresolved_conflicts_safe", return_value=(True, [], "")
        ),
        patch(
            "dispatcher.worker_spawner.resolve_profile_state_db",
            return_value=None,
        ),
        patch(
            "dispatcher.worker_spawner.is_unattended_approvals_enabled",
            return_value=False,
        ),
        patch.dict(os.environ, {}, clear=False),
    ):
        os.environ.pop("ZEROFACTORY_SKIP_WORKER_SPAWN", None)
        os.environ.pop("ZEROFACTORY_SKIP_PRESTART", None)
        os.environ.pop("ZEROFACTORY_SKIP_GIT", None)

        # Non-worktree workers must NOT run prestart.sh
        spawn_agent_worker(
            task_id="zf-orch-1",
            title="Triage task",
            description="Triage",
            priority="P2",
            assignee="zf-orchestrator",
            workspace_path=str(tmp_path),
            branch_name=None,
        )
        spawn_agent_worker(
            task_id="zf-gf-1",
            title="Audit spec",
            description="Audit",
            priority="P2",
            assignee="zf-goldfish",
            workspace_path=str(tmp_path),
            branch_name=None,
        )
        assert not log_file.exists()

        # Reviewer MUST run prestart.sh and receive stdout in prompt
        spawn_agent_worker(
            task_id="zf-rev-1",
            title="Review PR",
            description="Review",
            priority="P2",
            assignee="zf-reviewer",
            workspace_path=str(tmp_path),
            branch_name="task/zf-rev-1",
        )
        assert log_file.read_text(encoding="utf-8").splitlines() == ["zf-reviewer"]
        rev_joined = " ".join(str(x) for x in spawn_cmds[-1])
        assert "Worktree Pre-Start Context" in rev_joined
        assert "bootstrapped:zf-reviewer" in rev_joined

        # Builder MUST run prestart.sh and receive stdout in prompt
        spawn_agent_worker(
            task_id="zf-bld-1",
            title="Implement feature",
            description="Impl",
            priority="P2",
            assignee="zf-builder",
            workspace_path=str(tmp_path),
            branch_name="task/zf-bld-1",
        )
        assert log_file.read_text(encoding="utf-8").splitlines() == [
            "zf-reviewer",
            "zf-builder",
        ]
        assert len(spawn_cmds) == 4
        bld_joined = " ".join(str(x) for x in spawn_cmds[-1])
        assert "Worktree Pre-Start Context" in bld_joined
        assert "bootstrapped:zf-builder" in bld_joined


def test_prestart_launch_exception_classified_and_redacted(tmp_path: Path, caplog):
    _write_prestart(tmp_path, 'echo "ok"')
    db_file = tmp_path / "zf_launch_err.db"
    with sqlite3.connect(str(db_file)) as conn:
        conn.execute(
            "CREATE TABLE task_activity (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, actor TEXT, action TEXT, details TEXT, created_at INTEGER)"
        )
        conn.commit()

    def boom(*args, **kwargs):
        raise ValueError("not enough values to unpack (expected 2, got 0)")

    mock_proc = MagicMock()
    mock_proc.pid = 7777
    mock_proc.poll.return_value = 0

    with (
        caplog.at_level("ERROR", logger="dispatcher.worker_spawner"),
        patch.dict(os.environ, {"ZEROFACTORY_DB": str(db_file)}, clear=False),
        patch("subprocess.run", side_effect=boom),
        patch("subprocess.Popen", return_value=mock_proc),
        patch(
            "dispatcher.check_unresolved_conflicts_safe", return_value=(True, [], "")
        ),
        patch("dispatcher.worker_spawner.resolve_profile_state_db", return_value=None),
        patch(
            "dispatcher.worker_spawner.is_unattended_approvals_enabled",
            return_value=False,
        ),
    ):
        os.environ.pop("ZEROFACTORY_SKIP_WORKER_SPAWN", None)
        os.environ.pop("ZEROFACTORY_SKIP_PRESTART", None)
        os.environ.pop("ZEROFACTORY_SKIP_GIT", None)

        res = run_worktree_prestart(tmp_path, task_id="zf-err-1", board_slug="demo")
        assert res["ran"] is True
        assert res["ok"] is False
        assert res["exit_code"] is None
        assert res["failure_class"] == "launch_error"
        assert "not enough values to unpack" not in res["output"]
        assert "not enough values to unpack" not in res["prompt_block"]
        assert "not enough values to unpack" in caplog.text

        spawn_agent_worker(
            task_id="zf-err-1",
            title="Implement",
            description="Desc",
            priority="P2",
            assignee="zf-builder",
            workspace_path=str(tmp_path),
            branch_name="task/zf-err-1",
            board_slug="demo",
        )

    with sqlite3.connect(str(db_file)) as conn:
        row = conn.execute(
            "SELECT action, details FROM task_activity WHERE task_id = 'zf-err-1'"
        ).fetchone()
        assert row is not None
        assert row[0] == "prestart_internal_error"
        assert "launch_error" in row[1]
        assert "not enough values to unpack" not in row[1]


def test_prestart_activity_respects_foreign_keys_no_orphans(tmp_path: Path):
    _write_prestart(tmp_path, 'echo "bootstrapped"')
    db_file = tmp_path / "zf_fk.db"
    with sqlite3.connect(str(db_file)) as conn:
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY)")
        conn.execute(
            "CREATE TABLE task_activity ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE, "
            "actor TEXT, action TEXT, details TEXT, created_at INTEGER)"
        )
        conn.commit()

    real_popen = subprocess.Popen
    mock_proc = MagicMock()
    mock_proc.pid = 8888
    mock_proc.poll.return_value = 0

    def selective_popen(cmd, *args, **kwargs):
        if isinstance(cmd, list) and "zf-runner" in cmd:
            return mock_proc
        return real_popen(cmd, *args, **kwargs)

    with (
        patch.dict(os.environ, {"ZEROFACTORY_DB": str(db_file)}, clear=False),
        patch("subprocess.Popen", side_effect=selective_popen),
        patch(
            "dispatcher.check_unresolved_conflicts_safe", return_value=(True, [], "")
        ),
        patch("dispatcher.worker_spawner.resolve_profile_state_db", return_value=None),
        patch(
            "dispatcher.worker_spawner.is_unattended_approvals_enabled",
            return_value=False,
        ),
    ):
        os.environ.pop("ZEROFACTORY_SKIP_WORKER_SPAWN", None)
        os.environ.pop("ZEROFACTORY_SKIP_PRESTART", None)
        os.environ.pop("ZEROFACTORY_SKIP_GIT", None)

        spawn_agent_worker(
            task_id="zf-orphan-task",
            title="Orphan",
            description="Desc",
            priority="P2",
            assignee="zf-builder",
            workspace_path=str(tmp_path),
            branch_name="task/zf-orphan-task",
        )

    with sqlite3.connect(str(db_file)) as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM task_activity").fetchone()[0]
        assert cnt == 0

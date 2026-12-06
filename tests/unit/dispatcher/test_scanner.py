"""Unit tests for dispatcher.scanner."""

import json
import os
import sqlite3
from unittest.mock import MagicMock, patch

from dispatcher import scanner
from dispatcher.config import _active_scanners
from dispatcher.process_manager import ProcessState


def test_reap_active_scanners_keeps_running_scanner(tmp_path):
    """Running scanner processes stay in _active_scanners without raising."""
    _active_scanners.clear()
    proc = MagicMock()
    proc.pid = 424242
    proc.poll.return_value = None
    _active_scanners["board-a"] = proc

    try:
        with (
            patch.object(scanner, "get_hermes_home", return_value=tmp_path),
            patch.object(
                scanner,
                "get_process_exit_code",
                return_value=(ProcessState.RUNNING, None),
            ) as mock_exit,
        ):
            reaped = scanner.reap_active_scanners()

        assert reaped == 0
        assert "board-a" in _active_scanners
        mock_exit.assert_called_once_with("scanner_board-a", 424242)
    finally:
        _active_scanners.clear()


def test_reap_active_scanners_reaps_completed_scanner(tmp_path):
    """Completed scanner processes are popped and their artifacts cleaned up."""
    _active_scanners.clear()
    logs_dir = tmp_path / "logs"
    logs_dir.mkdir(parents=True)
    pid_file = logs_dir / "scanner_board-b.pid"
    pid_file.write_text("515151")

    proc = MagicMock()
    proc.pid = 515151
    proc.poll.return_value = 0
    _active_scanners["board-b"] = proc

    try:
        with (
            patch.object(scanner, "get_hermes_home", return_value=tmp_path),
            patch.object(
                scanner,
                "get_process_exit_code",
                return_value=(ProcessState.COMPLETED, 0),
            ) as mock_exit,
            patch.object(scanner, "cleanup_process_artifacts") as mock_cleanup,
        ):
            reaped = scanner.reap_active_scanners()

        assert reaped == 1
        assert "board-b" not in _active_scanners
        assert not pid_file.exists()
        mock_exit.assert_called_once_with("scanner_board-b", 515151)
        mock_cleanup.assert_called_once_with("scanner_board-b")
    finally:
        _active_scanners.clear()


def test_build_scanner_dedup_context_includes_active_tasks_and_open_prs(tmp_path):
    """Dedup context lists non-done board tasks and open PRs with changed files."""
    db_path = tmp_path / "zf.db"
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "CREATE TABLE tasks (id TEXT, board_slug TEXT, status TEXT, title TEXT, updated_at INTEGER)"
        )
        conn.executemany(
            "INSERT INTO tasks VALUES (?, ?, ?, ?, ?)",
            [
                ("t1", "board-a", "blocked", "remove VALID_REPO_ROLES", 200),
                ("t2", "board-a", "todo", "fix timeout helper", 100),
                ("t3", "board-a", "done", "already merged task", 300),
                ("t4", "board-b", "todo", "other board task", 400),
            ],
        )

    fake_pr_output = json.dumps(
        [
            {
                "number": 114,
                "title": "refactor: remove 3 unused symbols",
                "files": [
                    {"path": "dashboard/models.py"},
                    {"path": "scripts/zf_openwiki_gate.py"},
                ],
            }
        ]
    )
    mock_run = MagicMock(returncode=0, stdout=fake_pr_output)

    env = dict(os.environ)
    env.pop("ZEROFACTORY_SKIP_GIT", None)
    with (
        patch.object(scanner, "get_db_path", return_value=db_path),
        patch.dict(os.environ, env, clear=True),
        patch.object(scanner.shutil, "which", return_value="/usr/bin/gh"),
        patch.object(scanner.subprocess, "run", return_value=mock_run),
    ):
        ctx = scanner._build_scanner_dedup_context("board-a", str(tmp_path))

    assert "[blocked] remove VALID_REPO_ROLES" in ctx
    assert "[todo] fix timeout helper" in ctx
    assert "already merged task" not in ctx
    assert "other board task" not in ctx
    assert "#114: refactor: remove 3 unused symbols" in ctx
    assert "dashboard/models.py, scripts/zf_openwiki_gate.py" in ctx


def test_build_scanner_dedup_context_empty_when_no_db_and_git_skipped(tmp_path):
    """Returns empty string cleanly when DB is missing and git checks are skipped."""
    with (
        patch.object(scanner, "get_db_path", return_value=tmp_path / "missing.db"),
        patch.dict(os.environ, {"ZEROFACTORY_SKIP_GIT": "1"}, clear=False),
    ):
        assert scanner._build_scanner_dedup_context("board-a", str(tmp_path)) == ""

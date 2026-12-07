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


def _init_po_db(db_path):
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT, updated_at INTEGER)"
        )
        conn.execute(
            """
            CREATE TABLE boards (
                slug TEXT PRIMARY KEY,
                description TEXT DEFAULT '',
                architecture TEXT DEFAULT '',
                max_concurrent_running INTEGER DEFAULT 1,
                auto_egm_enabled INTEGER DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE tasks (
                id TEXT PRIMARY KEY,
                board_slug TEXT,
                title TEXT,
                status TEXT,
                assignee TEXT,
                priority TEXT,
                pr_url TEXT,
                metadata TEXT,
                created_at INTEGER,
                updated_at INTEGER
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE board_memories (
                id TEXT PRIMARY KEY,
                board_slug TEXT,
                task_id TEXT,
                category TEXT,
                content TEXT,
                tags TEXT,
                author TEXT,
                created_at INTEGER,
                updated_at INTEGER
            )
            """
        )
        conn.execute(
            "INSERT INTO boards (slug, description) VALUES ('board-a', 'Ship clean tools')"
        )
        conn.commit()


def test_spawn_board_scanner_passes_exit_prefix_without_double_suffix(tmp_path):
    """spawn_board_scanner passes worker_scanner_{slug} without .exit to build_shell_wrapper."""
    _active_scanners.clear()
    scanner._active_po_ideations.clear()
    logs_dir = tmp_path / "logs"
    logs_dir.mkdir(parents=True)
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    captured = {}

    def fake_wrapper(cmd, exit_path):
        captured["exit_path"] = str(exit_path)
        return "echo ok"

    fake_proc = MagicMock()
    fake_proc.pid = os.getpid()
    fake_proc.poll.return_value = None

    env = dict(os.environ)
    env.pop("ZEROFACTORY_SKIP_WORKER_SPAWN", None)
    env["HERMES_BIN"] = "/usr/bin/hermes"
    env["ZEROFACTORY_SCAN_ON_IDLE"] = "1"
    try:
        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(scanner, "get_hermes_home", return_value=tmp_path),
            patch.object(scanner, "get_db_path", return_value=tmp_path / "missing.db"),
            patch.object(scanner, "build_shell_wrapper", side_effect=fake_wrapper),
            patch.object(scanner, "build_minimal_child_env", return_value={}),
            patch.object(scanner.subprocess, "Popen", return_value=fake_proc),
            patch.object(scanner, "_build_scanner_dedup_context", return_value=""),
            patch.object(scanner, "sync_repo_main"),
        ):
            pid = scanner.spawn_board_scanner("board-a", repo_dir)
        assert pid == os.getpid()
        assert captured["exit_path"].endswith("worker_scanner_board-a")
        assert not captured["exit_path"].endswith(".exit")
    finally:
        _active_scanners.clear()
        scanner._active_po_ideations.clear()


def test_evaluate_po_wake_gate_all_six_gates_scheduled_vs_manual(tmp_path):
    """evaluate_po_wake_gate enforces all 6 gates in order and relaxes only scheduled gates on manual=True."""
    db_path = tmp_path / "po_gate.db"
    _init_po_db(db_path)
    _active_scanners.clear()
    scanner._active_po_ideations.clear()
    now = 100_000

    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()

        with patch.object(scanner, "get_hermes_home", return_value=tmp_path):
            # Gate 1: global_cron_paused (scheduled only)
            cur.execute(
                "INSERT OR REPLACE INTO settings VALUES ('enable_cron_scheduler', 'false', ?)",
                (now,),
            )
            assert scanner.evaluate_po_wake_gate(cur, "board-a", now, manual=False) == (
                False,
                "global_cron_paused",
            )
            assert scanner.evaluate_po_wake_gate(cur, "board-a", now, manual=True) == (
                True,
                "",
            )
            cur.execute(
                "INSERT OR REPLACE INTO settings VALUES ('enable_cron_scheduler', 'true', ?)",
                (now,),
            )

            # Gate 2: disabled by default (scheduled only)
            assert scanner.evaluate_po_wake_gate(cur, "board-a", now, manual=False) == (
                False,
                "disabled",
            )
            assert scanner.evaluate_po_wake_gate(cur, "board-a", now, manual=True) == (
                True,
                "",
            )
            cur.execute(
                "INSERT OR REPLACE INTO settings VALUES ('cron_enabled_zero-factory-po-ideation-board-a', 'true', ?)",
                (now,),
            )

            # Gate 3: cadence_not_due (scheduled only)
            cur.execute(
                "INSERT OR REPLACE INTO settings VALUES ('po_ideation_interval_hours_board-a', '24', ?)",
                (now,),
            )
            cur.execute(
                "INSERT OR REPLACE INTO settings VALUES ('po_ideation_last_run_at_board-a', ?, ?)",
                (str(now - 3600), now),
            )
            assert scanner.evaluate_po_wake_gate(cur, "board-a", now, manual=False) == (
                False,
                "cadence_not_due",
            )
            assert scanner.evaluate_po_wake_gate(cur, "board-a", now, manual=True) == (
                True,
                "",
            )
            cur.execute(
                "INSERT OR REPLACE INTO settings VALUES ('po_ideation_last_run_at_board-a', ?, ?)",
                (str(now - 25 * 3600), now),
            )

            # Gate 4: pending unapproved PO proposal blocks both scheduled and manual
            cur.execute(
                "INSERT INTO tasks VALUES ('zf-po-1', 'board-a', 'Proposal', 'triage', 'human', 'P3', NULL, ?, ?, ?)",
                (json.dumps({"source": "po_ideation"}), now, now),
            )
            assert scanner.evaluate_po_wake_gate(cur, "board-a", now, manual=False) == (
                False,
                "pending_proposal_exists:zf-po-1",
            )
            assert scanner.evaluate_po_wake_gate(cur, "board-a", now, manual=True) == (
                False,
                "pending_proposal_exists:zf-po-1",
            )
            # Once approved (approved_at set or todo), Gate 4 passes
            cur.execute(
                "UPDATE tasks SET status = 'todo', assignee = 'zf-builder', metadata = ? WHERE id = 'zf-po-1'",
                (json.dumps({"source": "po_ideation", "approved_at": now}),),
            )
            assert scanner.evaluate_po_wake_gate(cur, "board-a", now, manual=False) == (
                True,
                "",
            )

            # Gate 5: mutual exclusion (scanner on board or PO on another board) + board_busy
            fake_proc = MagicMock(pid=os.getpid())
            fake_proc.poll.return_value = None
            _active_scanners["board-a"] = fake_proc
            try:
                assert scanner.evaluate_po_wake_gate(
                    cur, "board-a", now, manual=True
                ) == (
                    False,
                    "background_job_active",
                )
            finally:
                _active_scanners.clear()

            scanner._active_po_ideations["other-board"] = fake_proc
            try:
                assert scanner.evaluate_po_wake_gate(
                    cur, "board-a", now, manual=True
                ) == (
                    False,
                    "background_job_active",
                )
            finally:
                scanner._active_po_ideations.clear()

            cur.execute("UPDATE tasks SET status = 'running' WHERE id = 'zf-po-1'")
            assert scanner.evaluate_po_wake_gate(cur, "board-a", now, manual=False) == (
                False,
                "board_busy",
            )
            assert scanner.evaluate_po_wake_gate(cur, "board-a", now, manual=True) == (
                True,
                "",
            )

            # Gate 6: global_llm_cap (both) and triage_slot_busy (scheduled only)
            cur.execute(
                "INSERT OR REPLACE INTO settings VALUES ('max_concurrent_llm_workers', '1', ?)",
                (now,),
            )
            assert scanner.evaluate_po_wake_gate(cur, "board-a", now, manual=True) == (
                False,
                "global_llm_cap",
            )
            cur.execute(
                "INSERT OR REPLACE INTO settings VALUES ('max_concurrent_llm_workers', '5', ?)",
                (now,),
            )
            cur.execute(
                "UPDATE tasks SET status = 'triage', assignee = 'zf-orchestrator', priority = 'P1' WHERE id = 'zf-po-1'"
            )
            assert scanner.evaluate_po_wake_gate(cur, "board-a", now, manual=False) == (
                False,
                "triage_slot_busy",
            )
            assert scanner.evaluate_po_wake_gate(cur, "board-a", now, manual=True) == (
                True,
                "",
            )


def test_spawn_board_po_ideation_env_guards_and_cli_flags(tmp_path):
    """spawn_board_po_ideation honors skip env vars, enforces mutual exclusion, and uses --cli chat --max-turns 25."""
    db_path = tmp_path / "po_spawn.db"
    _init_po_db(db_path)
    _active_scanners.clear()
    scanner._active_po_ideations.clear()
    repo_dir = tmp_path / "workspaces" / "board-a" / "repos"
    repo_dir.mkdir(parents=True)

    # Skip guards return None without spawning
    with patch.dict(os.environ, {"ZEROFACTORY_SKIP_PO_IDEATION": "1"}, clear=False):
        assert scanner.spawn_board_po_ideation("board-a", db_path=db_path) is None
    with patch.dict(
        os.environ,
        {"ZEROFACTORY_SKIP_PO_IDEATION": "", "ZEROFACTORY_SKIP_WORKER_SPAWN": "1"},
        clear=False,
    ):
        assert scanner.spawn_board_po_ideation("board-a", db_path=db_path) is None

    captured = {}

    def fake_wrapper(cmd, exit_path):
        captured["cmd"] = list(cmd)
        captured["exit_path"] = str(exit_path)
        return "echo po"

    fake_proc = MagicMock(pid=os.getpid())
    fake_proc.poll.return_value = None

    env = dict(os.environ)
    env.pop("ZEROFACTORY_SKIP_PO_IDEATION", None)
    env.pop("ZEROFACTORY_SKIP_WORKER_SPAWN", None)
    env["HERMES_BIN"] = "/usr/bin/hermes"
    try:
        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(scanner, "get_hermes_home", return_value=tmp_path),
            patch.object(scanner, "get_board_repos_dir", return_value=repo_dir),
            patch.object(scanner, "build_shell_wrapper", side_effect=fake_wrapper),
            patch.object(
                scanner,
                "build_minimal_child_env",
                side_effect=lambda extra=None: dict(extra or {}),
            ),
            patch.object(
                scanner.subprocess, "Popen", return_value=fake_proc
            ) as mock_popen,
        ):
            pid = scanner.spawn_board_po_ideation("board-a", db_path=db_path)
            assert pid == os.getpid()
            # Mutual exclusion: second spawn on same board returns None
            assert scanner.spawn_board_po_ideation("board-a", db_path=db_path) is None

            cmd = captured["cmd"]
            assert cmd[:3] == ["/usr/bin/hermes", "-p", "zf-orchestrator"]
            assert "--reasoning" not in cmd
            cli_idx = cmd.index("--cli")
            assert cmd[cli_idx : cli_idx + 4] == ["--cli", "chat", "--max-turns", "25"]
            assert captured["exit_path"].endswith("worker_po_ideation_board-a")
            assert not captured["exit_path"].endswith(".exit")
            popen_env = mock_popen.call_args.kwargs["env"]
            assert popen_env["ZEROFACTORY_PO_IDEATION"] == "1"
            assert "po_ideation_board-a" in scanner.get_active_background_pids()
            assert (
                tmp_path / "logs" / "po_ideation_board-a.pid"
            ).read_text().strip() == str(os.getpid())

        # Verify last_run_at persisted in settings KV
        with sqlite3.connect(str(db_path)) as conn:
            val = conn.execute(
                "SELECT value FROM settings WHERE key = 'po_ideation_last_run_at_board-a'"
            ).fetchone()
            assert val is not None and int(val[0]) > 0
    finally:
        _active_scanners.clear()
        scanner._active_po_ideations.clear()


def test_reap_active_scanners_records_po_outcomes_and_enforces_timeout(tmp_path):
    """reap_active_scanners records filed, no_proposal, failed, and timed_out (600s mtime) in settings KV."""
    db_path = tmp_path / "po_reap.db"
    _init_po_db(db_path)
    logs_dir = tmp_path / "logs"
    logs_dir.mkdir(parents=True)
    _active_scanners.clear()
    scanner._active_po_ideations.clear()

    now = 200_000
    try:
        # 1. Timeout after 600s via pid_file mtime
        pid_file = logs_dir / "po_ideation_board-a.pid"
        pid_file.write_text("60001")
        os.utime(pid_file, (now - 650, now - 650))
        proc_to = MagicMock(pid=60001)
        proc_to.poll.return_value = None
        scanner._active_po_ideations["board-a"] = proc_to

        with (
            patch.object(scanner, "get_hermes_home", return_value=tmp_path),
            patch.object(
                scanner,
                "get_process_exit_code",
                return_value=(ProcessState.RUNNING, None),
            ),
            patch.object(scanner, "is_pid_alive", return_value=True),
            patch.object(scanner, "terminate_process_group") as mock_term,
            patch.object(scanner, "cleanup_process_artifacts"),
        ):
            reaped = scanner.reap_active_scanners(now=now, db_path=db_path)
        assert reaped == 1
        mock_term.assert_called_once()
        with sqlite3.connect(str(db_path)) as conn:
            st = conn.execute(
                "SELECT value FROM settings WHERE key = 'po_ideation_last_status_board-a'"
            ).fetchone()[0]
            err = conn.execute(
                "SELECT value FROM settings WHERE key = 'po_ideation_last_error_board-a'"
            ).fetchone()[0]
            assert st == "timed_out"
            assert "timed out" in err.lower()

        # 2. Clean exit with no PO task -> no_proposal
        with sqlite3.connect(str(db_path)) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO settings VALUES ('po_ideation_last_run_at_board-a', ?, ?)",
                (str(now), now),
            )
            conn.commit()
        proc_ok = MagicMock(pid=60002)
        proc_ok.poll.return_value = 0
        scanner._active_po_ideations["board-a"] = proc_ok
        with (
            patch.object(scanner, "get_hermes_home", return_value=tmp_path),
            patch.object(
                scanner,
                "get_process_exit_code",
                return_value=(ProcessState.COMPLETED, 0),
            ),
            patch.object(scanner, "cleanup_process_artifacts"),
        ):
            assert scanner.reap_active_scanners(now=now + 10, db_path=db_path) == 1
        with sqlite3.connect(str(db_path)) as conn:
            assert (
                conn.execute(
                    "SELECT value FROM settings WHERE key = 'po_ideation_last_status_board-a'"
                ).fetchone()[0]
                == "no_proposal"
            )

        # 3. Clean exit with PO task filed >= run_started_at -> filed
        with sqlite3.connect(str(db_path)) as conn:
            conn.execute(
                "INSERT INTO tasks VALUES ('zf-po-new', 'board-a', 'New Idea', 'triage', 'human', 'P3', NULL, ?, ?, ?)",
                (json.dumps({"source": "po_ideation"}), now + 5, now + 5),
            )
            conn.commit()
        proc_filed = MagicMock(pid=60003)
        proc_filed.poll.return_value = 0
        scanner._active_po_ideations["board-a"] = proc_filed
        with (
            patch.object(scanner, "get_hermes_home", return_value=tmp_path),
            patch.object(
                scanner,
                "get_process_exit_code",
                return_value=(ProcessState.COMPLETED, 0),
            ),
            patch.object(scanner, "cleanup_process_artifacts"),
        ):
            assert scanner.reap_active_scanners(now=now + 20, db_path=db_path) == 1
        with sqlite3.connect(str(db_path)) as conn:
            assert (
                conn.execute(
                    "SELECT value FROM settings WHERE key = 'po_ideation_last_status_board-a'"
                ).fetchone()[0]
                == "filed"
            )

        # 4. Non-zero exit -> failed with bounded log tail
        (logs_dir / "po_ideation_board-a.log").write_text("boom: API 500 error\n")
        proc_fail = MagicMock(pid=60004)
        proc_fail.poll.return_value = 1
        scanner._active_po_ideations["board-a"] = proc_fail
        with (
            patch.object(scanner, "get_hermes_home", return_value=tmp_path),
            patch.object(
                scanner,
                "get_process_exit_code",
                return_value=(ProcessState.COMPLETED, 1),
            ),
            patch.object(scanner, "cleanup_process_artifacts"),
        ):
            assert scanner.reap_active_scanners(now=now + 30, db_path=db_path) == 1
        with sqlite3.connect(str(db_path)) as conn:
            assert (
                conn.execute(
                    "SELECT value FROM settings WHERE key = 'po_ideation_last_status_board-a'"
                ).fetchone()[0]
                == "failed"
            )
            err_msg = conn.execute(
                "SELECT value FROM settings WHERE key = 'po_ideation_last_error_board-a'"
            ).fetchone()[0]
            assert "API 500 error" in err_msg
    finally:
        _active_scanners.clear()
        scanner._active_po_ideations.clear()

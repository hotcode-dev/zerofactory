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
    """spawn_board_po_ideation honors skip env vars, enforces mutual exclusion, and uses centralized global --max-turns."""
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
            assert cmd[cli_idx : cli_idx + 4] == [
                "--cli",
                "chat",
                "--max-turns",
                "100",
            ]
            assert captured["exit_path"].endswith("worker_po_ideation_board-a")
            assert not captured["exit_path"].endswith(".exit")
            popen_env = mock_popen.call_args.kwargs["env"]
            assert popen_env["ZEROFACTORY_PO_IDEATION"] == "1"
            prompt = cmd[cmd.index("-q") + 1]
            # Hermes terminal children don't inherit launcher env; prompt must pass the flag.
            assert "--source po_ideation" in prompt
            assert "## Big Feature Vision" in prompt
            assert "## Increment N Scope (This Proposal)" in prompt
            assert "## Planned Follow-up Increments" in prompt
            assert "~300–600 net LOC" in prompt
            assert "tech debt belongs to the Improvement Scanner" in prompt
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


def test_reap_active_scanners_records_po_outcomes_and_enforces_timeout(
    tmp_path, monkeypatch
):
    """reap_active_scanners records filed, no_proposal, failed, and global task/inactivity timeout in settings KV."""
    monkeypatch.delenv("ZEROFACTORY_TASK_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("ZEROFACTORY_INACTIVITY_TIMEOUT_SECONDS", raising=False)
    db_path = tmp_path / "po_reap.db"
    _init_po_db(db_path)
    logs_dir = tmp_path / "logs"
    logs_dir.mkdir(parents=True)
    _active_scanners.clear()
    scanner._active_po_ideations.clear()

    now = 200_000
    try:
        # 1a. Active PO worker past 600s with fresh log output is NOT reaped
        pid_file = logs_dir / "po_ideation_board-a.pid"
        log_file = logs_dir / "po_ideation_board-a.log"
        pid_file.write_text("60001")
        log_file.write_text("analyzing repo...\n")
        os.utime(pid_file, (now - 1200, now - 1200))
        os.utime(log_file, (now - 30, now - 30))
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
            assert scanner.reap_active_scanners(now=now, db_path=db_path) == 0
            mock_term.assert_not_called()

        # 1b. Silent PO worker exceeding global inactivity_timeout_seconds (default 900s) is reaped
        os.utime(log_file, (now - 950, now - 950))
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
            assert "inactive" in err.lower()
            assert "900s" in err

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

        # 4. Non-zero exit (new run, nothing filed) -> failed with footer-free log tail
        with sqlite3.connect(str(db_path)) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO settings VALUES ('po_ideation_last_run_at_board-a', ?, ?)",
                (str(now + 25), now + 25),
            )
            conn.commit()
        (logs_dir / "po_ideation_board-a.log").write_text(
            "boom: API 500 error\n\nResume this session with:\n"
            "  hermes --resume local-x -p zf-orchestrator\n\n"
            "Session:        local-x\nDuration:       7m 7s\nMessages:       58\n"
        )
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
            assert "Session:" not in err_msg

        # 5. Non-zero exit (e.g. --max-turns exhausted) after filing -> filed, not failed
        with sqlite3.connect(str(db_path)) as conn:
            conn.execute(
                "INSERT INTO tasks VALUES ('zf-po-late', 'board-a', 'Late Idea', 'triage', 'human', 'P3', NULL, ?, ?, ?)",
                (json.dumps({"source": "po_ideation"}), now + 26, now + 26),
            )
            conn.commit()
        proc_budget = MagicMock(pid=60005)
        proc_budget.poll.return_value = 1
        scanner._active_po_ideations["board-a"] = proc_budget
        with (
            patch.object(scanner, "get_hermes_home", return_value=tmp_path),
            patch.object(
                scanner,
                "get_process_exit_code",
                return_value=(ProcessState.COMPLETED, 1),
            ),
            patch.object(scanner, "cleanup_process_artifacts"),
        ):
            assert scanner.reap_active_scanners(now=now + 40, db_path=db_path) == 1
        with sqlite3.connect(str(db_path)) as conn:
            assert (
                conn.execute(
                    "SELECT value FROM settings WHERE key = 'po_ideation_last_status_board-a'"
                ).fetchone()[0]
                == "filed"
            )
            assert (
                conn.execute(
                    "SELECT value FROM settings WHERE key = 'po_ideation_last_error_board-a'"
                ).fetchone()[0]
                == ""
            )
    finally:
        _active_scanners.clear()
        scanner._active_po_ideations.clear()


def test_idle_scan_default_opt_in_and_durable_kv_config(tmp_path):
    """DEFAULT_SCAN_ON_IDLE is False and get_scanner_cron_config reads durable KV state."""
    import settings as zf_settings

    assert zf_settings.DEFAULT_SCAN_ON_IDLE is False

    db_path = tmp_path / "scanner_kv.db"
    _init_po_db(db_path)
    scanner._last_idle_scan_times.clear()

    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        cfg_default = scanner.get_scanner_cron_config("board-a", cursor=conn.cursor())
        assert cfg_default["scan_on_idle"] is False
        assert cfg_default["last_run_timestamp"] == 0
        assert cfg_default["last_sha"] == ""
        assert cfg_default["noop_streak"] == 0

        conn.executemany(
            "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, 100)",
            [
                ("cron_enabled_zero-factory-improvement-scanner-board-a", "true"),
                ("idle_scan_last_run_at_board-a", "1700000000"),
                ("idle_scan_last_sha_board-a", "abc123"),
                ("idle_scan_noop_streak_board-a", "3"),
                ("idle_scan_last_status_board-a", "no_finding"),
                ("idle_scan_last_error_board-a", ""),
            ],
        )
        conn.commit()

        cfg = scanner.get_scanner_cron_config("board-a", cursor=conn.cursor())
        assert cfg["scan_on_idle"] is True
        assert cfg["last_run_timestamp"] == 1700000000
        assert cfg["last_sha"] == "abc123"
        assert cfg["noop_streak"] == 3
        assert cfg["last_status"] == "no_finding"


def test_evaluate_idle_scan_wake_gate_backoff_sha_reset_and_probe_throttle(tmp_path):
    """Wake-gate enforces base cooldown, throttled SHA probes, SHA reset, 24h backoff cap, and global 1-scanner cap."""
    db_path = tmp_path / "idle_gate.db"
    _init_po_db(db_path)
    scanner._last_idle_scan_times.clear()
    scanner._last_idle_sha_check_times.clear()
    now = 2_000_000

    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()

        # Disabled by default
        ok, reason, _, _ = scanner.evaluate_idle_scan_wake_gate(
            cur, "board-a", now, 0, 1, 0, db_path=db_path
        )
        assert (ok, reason) == (False, "disabled")

        # Enable + set explicit 15m base cooldown and streak=2 (effective cooldown = 15m * 4 = 60m = 3600s)
        conn.executemany(
            "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
            [
                ("cron_enabled_zero-factory-improvement-scanner-board-a", "true", now),
                ("idle_scan_cooldown_minutes", "15", now),
                ("idle_scan_last_run_at_board-a", str(now - 1000), now),
                ("idle_scan_last_sha_board-a", "sha-old", now),
                ("idle_scan_noop_streak_board-a", "2", now),
            ],
        )
        conn.commit()

        # Global 1-scanner cap blocks even if another board is scanning
        with patch.object(
            scanner, "get_active_scanner_pids", return_value={"other-board": 999}
        ):
            ok, reason, _, _ = scanner.evaluate_idle_scan_wake_gate(
                cur, "board-a", now, 0, 1, 0, db_path=db_path
            )
            assert (ok, reason) == (False, "scanner_active")

        # Same SHA during backoff -> skipped, and second call within base_cooldown skips git probe
        with (
            patch.object(scanner, "get_active_scanner_pids", return_value={}),
            patch.object(scanner, "get_active_po_ideation_pids", return_value={}),
            patch.object(
                scanner, "compute_board_composite_sha", return_value="sha-old"
            ) as mock_sha,
        ):
            ok1, reason1, _, slots1 = scanner.evaluate_idle_scan_wake_gate(
                cur, "board-a", now, 0, 1, 1, db_path=db_path
            )
            assert (ok1, reason1, slots1) == (False, "noop_backoff", 1)
            assert mock_sha.call_count == 1

            # 30s later: probe is throttled so compute_board_composite_sha is NOT called again
            ok2, reason2, _, _ = scanner.evaluate_idle_scan_wake_gate(
                cur, "board-a", now + 30, 0, 1, 1, db_path=db_path
            )
            assert (ok2, reason2) == (False, "noop_backoff")
            assert mock_sha.call_count == 1

            # skip_git_probe=True never calls compute_board_composite_sha
            scanner._last_idle_sha_check_times.clear()
            ok3, reason3, _, _ = scanner.evaluate_idle_scan_wake_gate(
                cur, "board-a", now, 0, 1, 0, db_path=db_path, skip_git_probe=True
            )
            assert (ok3, reason3) == (False, "noop_backoff")
            assert mock_sha.call_count == 1

        # New non-empty SHA resets backoff immediately
        scanner._last_idle_sha_check_times.clear()
        with (
            patch.object(scanner, "get_active_scanner_pids", return_value={}),
            patch.object(scanner, "get_active_po_ideation_pids", return_value={}),
            patch.object(
                scanner, "compute_board_composite_sha", return_value="sha-new"
            ),
        ):
            ok, reason, sha, slots = scanner.evaluate_idle_scan_wake_gate(
                cur, "board-a", now, 0, 1, 0, db_path=db_path
            )
            assert (ok, reason, sha, slots) == (True, "", "sha-new", 2)

        # Empty SHA on transient git failure does NOT falsely trigger SHA reset
        scanner._last_idle_sha_check_times.clear()
        with (
            patch.object(scanner, "get_active_scanner_pids", return_value={}),
            patch.object(scanner, "get_active_po_ideation_pids", return_value={}),
            patch.object(scanner, "compute_board_composite_sha", return_value=""),
        ):
            ok, reason, _, _ = scanner.evaluate_idle_scan_wake_gate(
                cur, "board-a", now, 0, 1, 0, db_path=db_path
            )
            assert (ok, reason) == (False, "noop_backoff")

        # 24h backoff cap: even with streak=20, after 86400s it wakes up
        scanner._last_idle_sha_check_times.clear()
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
            ("idle_scan_noop_streak_board-a", "20", now),
        )
        conn.commit()
        with (
            patch.object(scanner, "get_active_scanner_pids", return_value={}),
            patch.object(scanner, "get_active_po_ideation_pids", return_value={}),
            patch.object(
                scanner, "compute_board_composite_sha", return_value="sha-old"
            ),
        ):
            ok, reason, _, _ = scanner.evaluate_idle_scan_wake_gate(
                cur, "board-a", now - 1000 + 86400, 0, 1, 0, db_path=db_path
            )
            assert (ok, reason) == (True, "")


def test_spawn_board_scanner_bounds_prompt_and_persists_kv(tmp_path, monkeypatch):
    """spawn_board_scanner passes --max-turns 25, injects remaining slots + clean-exit rule, skips duplicate sync, and persists KV."""
    monkeypatch.delenv("ZEROFACTORY_SKIP_WORKER_SPAWN", raising=False)
    monkeypatch.delenv("ZEROFACTORY_SKIP_SCANNER_SPAWN", raising=False)
    db_path = tmp_path / "spawn_scanner.db"
    _init_po_db(db_path)
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    _active_scanners.clear()

    with sqlite3.connect(str(db_path)) as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, 100)",
            [
                ("cron_enabled_zero-factory-improvement-scanner-board-a", "true"),
                ("idle_scan_last_sha_board-a", "sha-prev"),
                ("idle_scan_noop_streak_board-a", "4"),
            ],
        )
        conn.commit()

    captured_cmd: list[str] = []

    def fake_popen(wrapped_cmd, **kwargs):
        m = MagicMock(pid=77777)
        m.poll.return_value = None
        return m

    def fake_wrapper(cmd, exit_prefix):
        captured_cmd.extend(cmd)
        return cmd

    try:
        with (
            patch.object(scanner, "get_hermes_home", return_value=tmp_path),
            patch.object(scanner, "get_active_scanner_pids", return_value={}),
            patch.object(scanner, "get_active_po_ideation_pids", return_value={}),
            patch.object(scanner, "build_shell_wrapper", side_effect=fake_wrapper),
            patch.object(scanner, "sync_repo_main") as mock_sync,
            patch.object(scanner, "_build_scanner_dedup_context", return_value=""),
            patch.object(scanner.subprocess, "Popen", side_effect=fake_popen),
        ):
            pid = scanner.spawn_board_scanner(
                "board-a",
                repo_dir,
                remaining_slots=1,
                composite_sha="sha-next",
                db_path=db_path,
            )
            assert pid == 77777
            # Duplicate sync_repo_main skipped when composite_sha already computed
            mock_sync.assert_not_called()

            # Hermes >=0.23.0 flag order: --cli chat --max-turns <global> -q <prompt>
            cli_idx = captured_cmd.index("--cli")
            mt_idx = captured_cmd.index("--max-turns")
            q_idx = captured_cmd.index("-q")
            assert cli_idx < mt_idx < q_idx
            assert captured_cmd[mt_idx + 1] == "100"
            prompt = captured_cmd[q_idx + 1]
            assert "AT MOST 1 task(s)" in prompt
            assert "exit immediately with 0 tasks filed" in prompt
            assert "strictly for technical debt" in prompt
            assert (
                "new product features / UX additions, which belong to PO Ideation"
                in prompt
            )
            assert "Audit production source deeply" in prompt
            assert "do NOT create or update rescan logs" in prompt

        with sqlite3.connect(str(db_path)) as conn:
            kv = dict(conn.execute("SELECT key, value FROM settings").fetchall())
            assert kv["idle_scan_last_sha_board-a"] == "sha-next"
            assert kv["idle_scan_noop_streak_board-a"] == "0"
            assert int(kv["idle_scan_last_run_at_board-a"]) > 0
    finally:
        _active_scanners.clear()


def test_reap_active_scanners_idle_scanner_timeout_and_positive_attribution(
    tmp_path, monkeypatch
):
    """Unified reaper enforces global inactivity/task timeouts on idle scanners and uses positive source=='idle_scanner' attribution."""
    monkeypatch.delenv("ZEROFACTORY_TASK_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("ZEROFACTORY_INACTIVITY_TIMEOUT_SECONDS", raising=False)
    db_path = tmp_path / "reap_idle.db"
    _init_po_db(db_path)
    logs_dir = tmp_path / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    _active_scanners.clear()
    now = 3_000_000

    try:
        # Configure custom inactivity_timeout_seconds=1200 and task_timeout_seconds=2400 in settings
        with sqlite3.connect(str(db_path)) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                ("inactivity_timeout_seconds", "1200", now),
            )
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                ("task_timeout_seconds", "2400", now),
            )
            conn.commit()

        # 1a. Active scanner running 700s (> old 600s) with recent log output is NOT reaped
        pid_file = logs_dir / "scanner_board-a.pid"
        log_file = logs_dir / "scanner_board-a.log"
        pid_file.write_text("70001")
        log_file.write_text("scanning files...\n")
        os.utime(pid_file, (now - 1500, now - 1500))
        os.utime(log_file, (now - 100, now - 100))
        proc_hang = MagicMock(pid=70001)
        proc_hang.poll.return_value = None
        _active_scanners["board-a"] = proc_hang

        with (
            patch.object(scanner, "get_hermes_home", return_value=tmp_path),
            patch.object(
                scanner,
                "get_process_exit_code",
                return_value=(ProcessState.RUNNING, None),
            ),
            patch.object(scanner, "terminate_process_group") as mock_term,
            patch.object(scanner, "cleanup_process_artifacts"),
        ):
            assert scanner.reap_active_scanners(now=now, db_path=db_path) == 0
            mock_term.assert_not_called()

        # 1b. Scanner silent past configured inactivity_timeout_seconds (1200s) -> timed_out & noop_streak incremented to 1
        os.utime(log_file, (now - 1250, now - 1250))
        with (
            patch.object(scanner, "get_hermes_home", return_value=tmp_path),
            patch.object(
                scanner,
                "get_process_exit_code",
                return_value=(ProcessState.RUNNING, None),
            ),
            patch.object(scanner, "terminate_process_group") as mock_term,
            patch.object(scanner, "cleanup_process_artifacts"),
        ):
            assert scanner.reap_active_scanners(now=now, db_path=db_path) == 1
            mock_term.assert_called_once()

        with sqlite3.connect(str(db_path)) as conn:
            kv = dict(conn.execute("SELECT key, value FROM settings").fetchall())
            assert kv["idle_scan_last_status_board-a"] == "timed_out"
            assert "1200s" in kv["idle_scan_last_error_board-a"]
            assert kv["idle_scan_noop_streak_board-a"] == "1"

        # 1c. Active scanner exceeding global task_timeout_seconds (2400s) even with fresh log -> timed_out
        pid_file.write_text("70099")
        os.utime(pid_file, (now - 2500, now - 2500))
        os.utime(log_file, (now - 5, now - 5))
        proc_wall = MagicMock(pid=70099)
        proc_wall.poll.return_value = None
        _active_scanners["board-a"] = proc_wall
        with (
            patch.object(scanner, "get_hermes_home", return_value=tmp_path),
            patch.object(
                scanner,
                "get_process_exit_code",
                return_value=(ProcessState.RUNNING, None),
            ),
            patch.object(scanner, "terminate_process_group") as mock_term,
            patch.object(scanner, "cleanup_process_artifacts"),
        ):
            assert scanner.reap_active_scanners(now=now, db_path=db_path) == 1
            mock_term.assert_called_once()

        with sqlite3.connect(str(db_path)) as conn:
            kv = dict(conn.execute("SELECT key, value FROM settings").fetchall())
            assert kv["idle_scan_last_status_board-a"] == "timed_out"
            assert "2400s" in kv["idle_scan_last_error_board-a"]
            assert kv["idle_scan_noop_streak_board-a"] == "2"
            # Reset noop_streak back to 1 before checking subsequent increments below
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                ("idle_scan_noop_streak_board-a", "1", now),
            )
            conn.commit()

        # 2. Clean exit with unrelated operator task -> no_finding & noop_streak incremented to 2
        with sqlite3.connect(str(db_path)) as conn:
            conn.execute(
                "INSERT INTO tasks (id, board_slug, title, status, assignee, priority, metadata, created_at, updated_at) "
                "VALUES ('op-1', 'board-a', 'Manual task', 'todo', 'zf-builder', 'P2', ?, ?, ?)",
                (json.dumps({"source": "operator"}), now + 5, now + 5),
            )
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                ("idle_scan_last_run_at_board-a", str(now), now),
            )
            conn.commit()

        proc_noop = MagicMock(pid=70002)
        proc_noop.poll.return_value = 0
        _active_scanners["board-a"] = proc_noop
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
            kv = dict(conn.execute("SELECT key, value FROM settings").fetchall())
            assert kv["idle_scan_last_status_board-a"] == "no_finding"
            assert kv["idle_scan_noop_streak_board-a"] == "2"

        # 3. Clean exit with source=='idle_scanner' task -> filed & noop_streak reset to 0
        with sqlite3.connect(str(db_path)) as conn:
            conn.execute(
                "INSERT INTO tasks (id, board_slug, title, status, assignee, priority, metadata, created_at, updated_at) "
                "VALUES ('scan-1', 'board-a', 'Dead code cleanup', 'todo', 'zf-builder', 'P2', ?, ?, ?)",
                (json.dumps({"source": "idle_scanner"}), now + 15, now + 15),
            )
            conn.commit()

        proc_filed = MagicMock(pid=70003)
        proc_filed.poll.return_value = 0
        _active_scanners["board-a"] = proc_filed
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
            kv = dict(conn.execute("SELECT key, value FROM settings").fetchall())
            assert kv["idle_scan_last_status_board-a"] == "filed"
            assert kv["idle_scan_noop_streak_board-a"] == "0"
    finally:
        _active_scanners.clear()


def test_rotate_log_if_large_rotates_and_preserves_small(tmp_path):
    """Scanner log rotation moves oversized logs to .log.1 and leaves small ones alone."""
    log_file = tmp_path / "scanner_alpha.log"
    log_file.write_bytes(b"a" * 100)
    assert scanner._rotate_log_if_large(log_file, max_bytes=200) is False
    assert log_file.exists()

    log_file.write_bytes(b"b" * 250)
    assert scanner._rotate_log_if_large(log_file, max_bytes=200) is True
    assert not log_file.exists()
    backup = tmp_path / "scanner_alpha.log.1"
    assert backup.exists()
    assert backup.read_bytes() == b"b" * 250


def test_record_outcomes_finalize_running_cron_runs(tmp_path):
    """Idle scanner and PO ideation outcome recording finalize their running cron_runs rows."""
    import time
    from dashboard.db import init_db
    from dashboard.summary_service import record_cron_run_standalone

    db_path = tmp_path / "zf.db"
    with patch.dict("os.environ", {"ZEROFACTORY_DB": str(db_path)}):
        init_db()
    now = int(time.time())

    record_cron_run_standalone(
        "zero-factory-improvement-scanner-alpha",
        "scanner",
        board_slug="alpha",
        status="running",
        details="PID 42",
        started_at=now - 60,
        finished_at=None,
        db_path=db_path,
    )
    record_cron_run_standalone(
        "zero-factory-po-ideation-alpha",
        "po_ideation",
        board_slug="alpha",
        status="running",
        details="PO ideation spawned",
        started_at=now - 30,
        finished_at=None,
        db_path=db_path,
    )

    scanner._record_idle_scan_outcome(
        "alpha",
        exit_code=0,
        timed_out=False,
        run_started_at=now - 60,
        now=now,
        db_path=db_path,
    )
    scanner._record_po_ideation_outcome(
        "alpha",
        exit_code=-9,
        timed_out=True,
        run_started_at=now - 30,
        now=now,
        db_path=db_path,
    )

    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = {
            r["category"]: dict(r)
            for r in conn.execute(
                "SELECT category, status, details, finished_at FROM cron_runs"
            ).fetchall()
        }
    assert rows["scanner"]["status"] == "ok"
    assert rows["scanner"]["details"] == "no_finding"
    assert rows["scanner"]["finished_at"] == now
    assert rows["po_ideation"]["status"] == "timeout"
    assert rows["po_ideation"]["finished_at"] == now

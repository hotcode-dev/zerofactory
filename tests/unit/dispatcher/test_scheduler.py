"""Unit tests for dispatcher/scheduler.py: dispatch cycle, concurrency flock, dependency unblocking, and WIP limits."""

import fcntl
import json
import os
import sqlite3
from pathlib import Path
from unittest.mock import MagicMock, patch

from dispatcher.scheduler import run_dispatch_cycle


_TASK_COLS = "(id, title, description, status, assignee, priority, metadata, skills, workspace_kind, workspace_path, branch_name, board_slug, tenant, pr_url, updated_at, created_at)"


def _init_test_db(db_path: Path):
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """
            CREATE TABLE tasks (
                id TEXT PRIMARY KEY,
                title TEXT,
                description TEXT,
                status TEXT DEFAULT 'todo',
                assignee TEXT,
                priority TEXT DEFAULT 'P1',
                metadata TEXT,
                skills TEXT,
                workspace_kind TEXT,
                workspace_path TEXT,
                branch_name TEXT,
                board_slug TEXT,
                tenant TEXT,
                pr_url TEXT,
                updated_at INTEGER,
                created_at INTEGER,
                repo_alias TEXT DEFAULT NULL,
                tags TEXT DEFAULT NULL,
                worker_pid INTEGER DEFAULT NULL,
                started_at INTEGER DEFAULT NULL,
                blocked_reason TEXT DEFAULT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE task_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                parent_id TEXT,
                child_id TEXT,
                link_type TEXT,
                created_at INTEGER
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE task_activity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT,
                actor TEXT,
                action TEXT,
                details TEXT,
                created_at INTEGER
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE task_comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT,
                author TEXT,
                body TEXT,
                created_at INTEGER
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE boards (
                slug TEXT PRIMARY KEY,
                name TEXT,
                description TEXT,
                max_concurrent_running INTEGER DEFAULT 1,
                created_at INTEGER,
                updated_at INTEGER
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE board_repositories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                board_slug TEXT NOT NULL,
                repo_alias TEXT NOT NULL,
                git_url TEXT NOT NULL,
                target_branch TEXT NOT NULL DEFAULT 'main',
                additional_reviewer_usernames TEXT NOT NULL DEFAULT '[]',
                created_at INTEGER,
                updated_at INTEGER
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE settings (
                key TEXT PRIMARY KEY,
                value TEXT,
                updated_at INTEGER
            )
            """
        )
        conn.commit()


def test_run_dispatch_cycle_concurrent_flock_skipped(tmp_path: Path):
    """When cross-process lock is already held, cycle skips with concurrent_cycle_active."""
    db_path = tmp_path / "test.db"
    _init_test_db(db_path)

    lock_file = tmp_path / "dispatcher.lock"

    # Hold exclusive flock in this process
    fd = os.open(str(lock_file), os.O_CREAT | os.O_RDWR, 0o666)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    try:
        import dispatcher

        with patch.object(
            dispatcher, "get_dispatcher_lock_path", return_value=lock_file
        ):
            res = run_dispatch_cycle(db_path)
            assert res["ok"] is True
            assert res.get("skipped") is True
            assert res.get("reason") == "concurrent_cycle_active"
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def test_run_dispatch_cycle_unblocks_prerequisite_dependencies(tmp_path: Path):
    """Task blocked on parent task is automatically unblocked when parent is done."""
    db_path = tmp_path / "test.db"
    _init_test_db(db_path)

    now = 1000
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO tasks "
            + _TASK_COLS
            + " VALUES ('parent-1', 'Parent', '', 'done', 'zf-builder', 'P0', '{}', '[]', '', '', '', 'b1', '', '', ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO tasks "
            + _TASK_COLS
            + " VALUES ('child-1', 'Child', '', 'blocked', 'zf-builder', 'P0', '{}', '[]', '', '', '', 'b1', '', '', ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO task_links (parent_id, child_id, link_type, created_at) VALUES ('parent-1', 'child-1', 'blocks', ?)",
            (now,),
        )
        conn.commit()

    lock_file = tmp_path / "dispatcher.lock"
    import dispatcher

    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.dict(
            os.environ,
            {"ZEROFACTORY_SKIP_WORKER_SPAWN": "1", "ZEROFACTORY_SKIP_GIT": "1"},
        ),
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True
        assert res.get("unblocked", 0) >= 1

    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        child = conn.execute("SELECT status FROM tasks WHERE id = 'child-1'").fetchone()
        # Either unblocked to 'todo' or promoted to 'running'
        assert child["status"] in ("todo", "running")


def test_run_dispatch_cycle_promotes_todo_to_running(tmp_path: Path):
    """Eligible todo task is promoted to running."""
    db_path = tmp_path / "test.db"
    _init_test_db(db_path)

    now = 1000
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO tasks "
            + _TASK_COLS
            + " VALUES ('t-todo', 'Work Item', '', 'todo', 'zf-builder', 'P0', '{}', '[]', '', '', '', 'b1', '', '', ?, ?)",
            (now, now),
        )
        conn.commit()

    lock_file = tmp_path / "dispatcher.lock"
    import dispatcher

    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.dict(
            os.environ,
            {"ZEROFACTORY_SKIP_WORKER_SPAWN": "1", "ZEROFACTORY_SKIP_GIT": "1"},
        ),
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True
        assert res.get("dispatched", 0) >= 1

    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT status FROM tasks WHERE id = 't-todo'").fetchone()
        assert row["status"] == "running"


def test_run_dispatch_cycle_skips_pr_conflict_for_queued_or_builder_task(
    tmp_path: Path,
):
    """PR conflict check must not burn retries for tasks already in todo or assigned to builder."""
    db_path = tmp_path / "test.db"
    _init_test_db(db_path)

    now = 1000
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO tasks "
            + _TASK_COLS
            + " VALUES ('t-conf-todo', 'Feature', '', 'todo', 'zf-builder', 'P0', '{\"conflict_retries\": 1}', '[]', '', ?, '', 'b1', '', 'https://github.com/foo/bar/pull/10', ?, ?)",
            (str(tmp_path), now, now),
        )
        conn.commit()

    lock_file = tmp_path / "dispatcher.lock"
    import dispatcher

    def fake_run(cmd, *args, **kwargs):
        if "rev-parse" in cmd:
            return MagicMock(returncode=0, stdout=str(tmp_path))
        return MagicMock(
            returncode=0,
            stdout=json.dumps(
                {
                    "state": "OPEN",
                    "mergeable": "CONFLICTING",
                    "url": "https://github.com/foo/bar/pull/10",
                }
            ),
        )

    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.dict(
            os.environ,
            {"ZEROFACTORY_SKIP_WORKER_SPAWN": "1", "ZEROFACTORY_SKIP_GIT": ""},
        ),
        patch("dispatcher.resolve_task_repo_path", return_value=tmp_path),
        patch("dispatcher.scheduler.subprocess.run", side_effect=fake_run),
        patch.object(
            dispatcher, "_handle_pr_conflict_from_github"
        ) as mock_handle_conflict,
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True
        mock_handle_conflict.assert_not_called()

    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT metadata FROM tasks WHERE id = 't-conf-todo'"
        ).fetchone()
        meta = json.loads(row["metadata"])
        # Conflict retries must not have been incremented
        assert meta.get("conflict_retries", 1) == 1


def test_run_dispatch_cycle_routes_blocked_human_pr_conflict_to_builder(tmp_path: Path):
    """A conflicting PR awaiting human review is routed to zf-builder for resolution."""
    db_path = tmp_path / "test.db"
    _init_test_db(db_path)

    now = 1000
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO tasks "
            + _TASK_COLS
            + " VALUES ('t-conf-blocked', 'Feature', '', 'blocked', 'human', 'P0', '{}', '[]', '', ?, '', 'b1', '', 'https://github.com/foo/bar/pull/20', ?, ?)",
            (str(tmp_path), now, now),
        )
        conn.commit()

    lock_file = tmp_path / "dispatcher.lock"
    import dispatcher

    def fake_run(cmd, *args, **kwargs):
        if "rev-parse" in cmd:
            return MagicMock(returncode=0, stdout=str(tmp_path))
        return MagicMock(
            returncode=0,
            stdout=json.dumps(
                {
                    "state": "OPEN",
                    "mergeable": "CONFLICTING",
                    "url": "https://github.com/foo/bar/pull/20",
                }
            ),
        )

    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.dict(
            os.environ,
            {"ZEROFACTORY_SKIP_WORKER_SPAWN": "1", "ZEROFACTORY_SKIP_GIT": ""},
        ),
        patch("dispatcher.resolve_task_repo_path", return_value=tmp_path),
        patch("dispatcher.scheduler.subprocess.run", side_effect=fake_run),
        patch.object(
            dispatcher, "_handle_pr_conflict_from_github"
        ) as mock_handle_conflict,
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True
        mock_handle_conflict.assert_called_once()


def test_run_dispatch_cycle_routes_blocked_builder_pr_conflict_to_builder(
    tmp_path: Path,
):
    """A conflicting PR in blocked status assigned to zf-builder is routed to zf-builder for resolution."""
    db_path = tmp_path / "test.db"
    _init_test_db(db_path)

    now = 1000
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO tasks "
            + _TASK_COLS
            + " VALUES ('t-conf-builder-blocked', 'Feature', '', 'blocked', 'zf-builder', 'P0', '{}', '[]', '', ?, '', 'b1', '', 'https://github.com/foo/bar/pull/30', ?, ?)",
            (str(tmp_path), now, now),
        )
        conn.commit()

    lock_file = tmp_path / "dispatcher.lock"
    import dispatcher

    def fake_run(cmd, *args, **kwargs):
        if "rev-parse" in cmd:
            return MagicMock(returncode=0, stdout=str(tmp_path))
        return MagicMock(
            returncode=0,
            stdout=json.dumps(
                {
                    "state": "OPEN",
                    "mergeable": "CONFLICTING",
                    "url": "https://github.com/foo/bar/pull/30",
                }
            ),
        )

    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.dict(
            os.environ,
            {"ZEROFACTORY_SKIP_WORKER_SPAWN": "1", "ZEROFACTORY_SKIP_GIT": ""},
        ),
        patch("dispatcher.resolve_task_repo_path", return_value=tmp_path),
        patch("dispatcher.scheduler.subprocess.run", side_effect=fake_run),
        patch.object(
            dispatcher, "_handle_pr_conflict_from_github"
        ) as mock_handle_conflict,
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True
        mock_handle_conflict.assert_called_once()


def test_run_dispatch_cycle_logs_conflict_fixing_activity(tmp_path: Path):
    """When a worker is dispatched on a task with conflict, conflict_fixing activity is logged."""
    db_path = tmp_path / "test.db"
    _init_test_db(db_path)

    now = 1000
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO tasks "
            + _TASK_COLS
            + " VALUES ('t-fix-conf', 'Fix feature', 'desc', 'todo', 'zf-builder', 'P1', '{\"conflict_retries\": 1}', '[]', '', ?, '', 'b1', '', '', ?, ?)",
            (str(tmp_path), now, now),
        )
        conn.commit()

    lock_file = tmp_path / "dispatcher.lock"
    import dispatcher

    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.dict(os.environ, {"ZEROFACTORY_SKIP_GIT": "1"}),
        patch.object(dispatcher, "setup_worktree", return_value=str(tmp_path)),
        patch.object(
            dispatcher, "spawn_agent_worker", return_value=(9999, "sess-conf")
        ),
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True
        assert res["dispatched"] == 1

    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        acts = conn.execute(
            "SELECT action, details FROM task_activity WHERE task_id = 't-fix-conf' ORDER BY id ASC"
        ).fetchall()
        actions = [a["action"] for a in acts]
        assert "start" in actions
        assert "conflict_fixing" in actions
        fixing_act = next(a for a in acts if a["action"] == "conflict_fixing")
        assert "attempt 1" in fixing_act["details"]


def test_run_dispatch_cycle_logs_conflict_resolved_activity(tmp_path: Path):
    """When a conflict task has resolved cleanly and updates PR, conflict_resolved activity is logged."""
    db_path = tmp_path / "test.db"
    _init_test_db(db_path)

    now = 1000
    with sqlite3.connect(str(db_path)) as conn:
        # 'running' + awaiting_pr marks builder-finished work in the dispatcher
        # packaging phase (PR sync); 'done' is strictly terminal.
        conn.execute(
            "INSERT INTO tasks "
            + _TASK_COLS
            + " VALUES ('t-conf-res', 'Fix feature', 'desc', 'running', 'zf-builder', 'P1', '{\"conflict_retries\": 1, \"awaiting_pr\": true}', '[]', '', ?, '', 'b1', '', 'https://github.com/foo/bar/pull/50', ?, ?)",
            (str(tmp_path), now, now),
        )
        conn.commit()

    lock_file = tmp_path / "dispatcher.lock"
    import dispatcher

    def fake_subprocess_run(cmd, *args, **kwargs):
        if "rev-parse" in cmd:
            return MagicMock(returncode=0, stdout=str(tmp_path))
        if "status" in cmd:
            return MagicMock(returncode=0, stdout="")
        if "view" in cmd:
            return MagicMock(
                returncode=0,
                stdout=json.dumps({"url": "https://github.com/foo/bar/pull/50"}),
            )
        return MagicMock(returncode=0, stdout="")

    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.dict(os.environ, {"ZEROFACTORY_SKIP_GIT": ""}),
        patch.object(dispatcher, "resolve_task_repo_path", return_value=tmp_path),
        patch("dispatcher.scheduler.subprocess.run", side_effect=fake_subprocess_run),
        patch.object(dispatcher, "clean_stale_git_locks"),
        patch.object(dispatcher, "get_git_dir", return_value=None),
        patch.object(dispatcher, "get_unmerged_status_files", return_value=[]),
        patch.object(
            dispatcher, "check_unresolved_conflicts_safe", return_value=(True, [], "")
        ),
        patch.object(dispatcher, "pull_and_merge_main", return_value=(True, [], "")),
        patch.object(dispatcher, "stop_task_worker"),
        patch.object(dispatcher, "_remove_worktree"),
        patch.object(dispatcher, "setup_worktree"),
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True
        assert res["prs_opened"] == 1

    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        acts = conn.execute(
            "SELECT action, details FROM task_activity WHERE task_id = 't-conf-res' ORDER BY id ASC"
        ).fetchall()
        actions = [a["action"] for a in acts]
        assert "conflict_resolved" in actions
        assert "pr_opened" in actions


def test_run_dispatch_cycle_manual_done_archives_pr_and_stays_done(tmp_path: Path):
    """A human-closed ('done') task with an open PR is archived once (PR closed,
    remote branch deleted) and never dispatched back to todo."""
    db_path = tmp_path / "test.db"
    _init_test_db(db_path)

    now = 1000
    with sqlite3.connect(str(db_path)) as conn:
        # 'close_pr' is set by move_task when a human closes a task with an open PR
        conn.execute(
            "INSERT INTO tasks "
            + _TASK_COLS
            + " VALUES ('t-manual-done', 'Ship feature', 'desc', 'done', 'zf-reviewer', 'P1', '{\"close_pr\": true}', '[]', '', NULL, '', 'b1', '', 'https://github.com/foo/bar/pull/77', ?, ?)",
            (now, now),
        )
        conn.commit()

    lock_file = tmp_path / "dispatcher.lock"
    import dispatcher

    captured = []

    def fake_subprocess_run(cmd, *args, **kwargs):
        captured.append(list(cmd))
        return MagicMock(returncode=0, stdout="", stderr="")

    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.dict(os.environ, {"ZEROFACTORY_SKIP_GIT": ""}),
        patch.object(dispatcher, "resolve_task_repo_path", return_value=tmp_path),
        patch("dispatcher.scheduler.subprocess.run", side_effect=fake_subprocess_run),
        patch.object(dispatcher, "stop_task_worker"),
        patch.object(dispatcher, "_remove_worktree"),
        patch.object(dispatcher, "_delete_remote_branch") as mock_del_branch,
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True

    close_cmds = [c for c in captured if c[:3] == ["gh", "pr", "close"]]
    assert close_cmds, "gh pr close was never invoked for manually-done task"
    assert "https://github.com/foo/bar/pull/77" in close_cmds[0]
    mock_del_branch.assert_called_once()

    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT status, assignee, workspace_path, metadata FROM tasks WHERE id = 't-manual-done'"
        ).fetchone()
        # Terminal: still done, never re-routed to reviewer/todo
        assert row["status"] == "done"
        assert row["assignee"] == "zf-reviewer"
        assert row["workspace_path"] is None
        assert "close_pr" not in (row["metadata"] or "")
        acts = [
            a["action"]
            for a in conn.execute(
                "SELECT action FROM task_activity WHERE task_id = 't-manual-done'"
            ).fetchall()
        ]
        assert "manual_done" in acts

    # Idempotent: a second cycle must not try to archive the PR again
    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.dict(os.environ, {"ZEROFACTORY_SKIP_GIT": ""}),
        patch.object(dispatcher, "resolve_task_repo_path", return_value=tmp_path),
        patch("dispatcher.scheduler.subprocess.run", side_effect=fake_subprocess_run),
        patch.object(dispatcher, "stop_task_worker"),
        patch.object(dispatcher, "_remove_worktree"),
        patch.object(dispatcher, "_delete_remote_branch"),
    ):
        res2 = run_dispatch_cycle(db_path)
        assert res2["ok"] is True

    close_cmds_2 = [c for c in captured if c[:3] == ["gh", "pr", "close"]]
    assert len(close_cmds_2) == 1, "PR archival must run exactly once"


def test_run_dispatch_cycle_awaiting_pr_handles_conflicting_pr(tmp_path: Path):
    """Builder-finished work (running + awaiting_pr) whose GitHub PR still reports
    CONFLICTING falls through to commit/push instead of wiping the worktree and
    re-entering the conflict loop."""
    db_path = tmp_path / "test.db"
    _init_test_db(db_path)

    now = 1000
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO tasks "
            + _TASK_COLS
            + " VALUES ('t-rev-conf', 'Fix conflict', 'desc', 'running', 'zf-builder', 'P1', '{\"awaiting_pr\": true}', '[]', '', ?, '', 'b1', '', 'https://github.com/foo/bar/pull/50', ?, ?)",
            (str(tmp_path), now, now),
        )
        conn.commit()

    lock_file = tmp_path / "dispatcher.lock"
    import dispatcher

    def fake_subprocess_run(cmd, *args, **kwargs):
        if "rev-parse" in cmd:
            return MagicMock(returncode=0, stdout=str(tmp_path))
        if "status" in cmd:
            return MagicMock(returncode=0, stdout="")
        if "view" in cmd:
            # PR view returns CONFLICTING to simulate GitHub not yet updated
            return MagicMock(
                returncode=0,
                stdout=json.dumps(
                    {
                        "url": "https://github.com/foo/bar/pull/50",
                        "mergeable": "CONFLICTING",
                        "reviewDecision": "",
                    }
                ),
            )
        return MagicMock(returncode=0, stdout="")

    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.dict(os.environ, {"ZEROFACTORY_SKIP_GIT": ""}),
        patch.object(dispatcher, "resolve_task_repo_path", return_value=tmp_path),
        patch("dispatcher.scheduler.subprocess.run", side_effect=fake_subprocess_run),
        patch.object(dispatcher, "clean_stale_git_locks"),
        patch.object(dispatcher, "get_git_dir", return_value=None),
        patch.object(dispatcher, "get_unmerged_status_files", return_value=[]),
        patch.object(
            dispatcher, "check_unresolved_conflicts_safe", return_value=(True, [], "")
        ),
        patch.object(dispatcher, "pull_and_merge_main", return_value=(True, [], "")),
        patch.object(
            dispatcher, "_handle_pr_conflict_from_github"
        ) as mock_handle_github,
        patch.object(dispatcher, "stop_task_worker"),
        patch.object(dispatcher, "_remove_worktree"),
        patch.object(dispatcher, "setup_worktree"),
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True
        assert res["prs_opened"] == 1
        mock_handle_github.assert_not_called()

    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        task = conn.execute(
            "SELECT status, assignee, title FROM tasks WHERE id = 't-rev-conf'"
        ).fetchone()
        assert task["status"] == "todo"
        assert task["assignee"] == "zf-reviewer"
        assert "[PR Conflict]" not in task["title"]


def test_run_dispatch_cycle_per_board_idle_scanning(tmp_path: Path):
    """Dispatcher respects each board scanner cron's scan_on_idle config when triggering idle scanners."""
    db_path = tmp_path / "test.db"
    _init_test_db(db_path)

    lock_file = tmp_path / "dispatcher.lock"

    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """
            INSERT INTO boards (slug, name)
            VALUES 
                ('idle-board-enabled', 'Enabled'),
                ('idle-board-disabled', 'Disabled')
            """
        )
        conn.commit()

    import dispatcher

    spawned_slugs = []

    def mock_spawn(board_slug, repo_path):
        spawned_slugs.append(board_slug)
        return 99999

    def mock_get_scanner_cron_config(board_slug):
        if board_slug == "idle-board-enabled":
            return {
                "scan_on_idle": True,
                "idle_scan_cooldown_minutes": 15,
                "idle_scan_max_todo": 2,
                "enabled": True,
            }
        return {
            "scan_on_idle": False,
            "idle_scan_cooldown_minutes": 15,
            "idle_scan_max_todo": 2,
            "enabled": True,
        }

    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.object(dispatcher, "reap_active_scanners"),
        patch.object(dispatcher, "spawn_board_scanner", side_effect=mock_spawn),
        patch.object(dispatcher, "resolve_task_repo_path", return_value=tmp_path),
        patch.object(dispatcher, "clean_stale_git_locks"),
        patch.object(
            dispatcher,
            "get_scanner_cron_config",
            side_effect=mock_get_scanner_cron_config,
        ),
        # Isolate the idle-scan wake gate from live factory state: the gate
        # refuses to fire ("scanner_active") while ANY scanner/PO-ideation
        # PID is tracked (~/.hermes/logs/*.pid files or the in-memory
        # registries), so a host-side scanner mid-run would make this suite
        # run race against the live dispatcher. Same pattern as
        # tests/unit/dispatcher/test_scanner.py wake-gate tests.
        patch.object(dispatcher.scanner, "get_active_scanner_pids", return_value={}),
        patch.object(
            dispatcher.scanner, "get_active_po_ideation_pids", return_value={}
        ),
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True
        # Enabled board triggers scanner, disabled board does not
        assert "idle-board-enabled" in spawned_slugs
        assert "idle-board-disabled" not in spawned_slugs
        assert res["scans_triggered"] == 1


def test_run_dispatch_cycle_relates_to_does_not_block_task(tmp_path: Path):
    """A soft peer link (relates_to) does not block a task, while 'blocks' link does."""
    db_path = tmp_path / "test.db"
    _init_test_db(db_path)

    now = 1000
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO boards (slug, name, max_concurrent_running) VALUES ('b1', 'Board 1', 10)"
        )
        # Parent 1: done
        conn.execute(
            "INSERT INTO tasks "
            + _TASK_COLS
            + " VALUES ('p-done', 'Parent Done', '', 'done', 'zf-builder', 'P0', '{}', '[]', '', '', '', 'b1', '', '', ?, ?)",
            (now, now),
        )
        # Parent 2: running (unfinished)
        conn.execute(
            "INSERT INTO tasks "
            + _TASK_COLS
            + " VALUES ('p-running', 'Parent Running', '', 'running', 'zf-builder', 'P0', '{}', '[]', '', '', '', 'b1', '', '', ?, ?)",
            (now, now),
        )
        # Child 1: blocked on p-running (link_type = 'blocks') -> must STAY blocked
        conn.execute(
            "INSERT INTO tasks "
            + _TASK_COLS
            + " VALUES ('c-blocked', 'Child Blocked', '', 'blocked', 'zf-builder', 'P0', '{}', '[]', '', '', '', 'b1', '', '', ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO task_links (parent_id, child_id, link_type, created_at) VALUES ('p-running', 'c-blocked', 'blocks', ?)",
            (now,),
        )
        # Child 2: blocked on p-done (link_type = 'blocks') and relates to p-running (relates_to) -> must UNBLOCK
        conn.execute(
            "INSERT INTO tasks "
            + _TASK_COLS
            + " VALUES ('c-relates', 'Child Relates', '', 'blocked', 'zf-builder', 'P0', '{}', '[]', '', '', '', 'b1', '', '', ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO task_links (parent_id, child_id, link_type, created_at) VALUES ('p-done', 'c-relates', 'blocks', ?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO task_links (parent_id, child_id, link_type, created_at) VALUES ('p-running', 'c-relates', 'relates_to', ?)",
            (now,),
        )
        conn.commit()

    lock_file = tmp_path / "dispatcher.lock"
    import dispatcher

    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.dict(
            os.environ,
            {"ZEROFACTORY_SKIP_WORKER_SPAWN": "1", "ZEROFACTORY_SKIP_GIT": "1"},
        ),
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True
        # c-relates is unblocked because p-done is done and p-running is only 'relates_to'
        assert res.get("unblocked", 0) >= 1

    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        c_blocked = conn.execute(
            "SELECT status FROM tasks WHERE id = 'c-blocked'"
        ).fetchone()
        assert c_blocked["status"] == "blocked"

        c_relates = conn.execute(
            "SELECT status FROM tasks WHERE id = 'c-relates'"
        ).fetchone()
        assert c_relates["status"] in ("todo", "running")


def test_zf_board_git_url_resolves_from_board_repositories(tmp_path: Path):
    """_zf_board_git_url falls back to board_repositories when boards has no git_url."""
    from dispatcher.scheduler import _zf_board_git_url

    db_path = tmp_path / "test.db"
    _init_test_db(db_path)
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute("INSERT INTO boards (slug, name) VALUES ('br-board', 'BR Board')")
        conn.execute(
            "INSERT INTO board_repositories (board_slug, repo_alias, git_url) VALUES ('br-board', 'alias1', 'git@github.com:foo/bar.git')"
        )
        conn.commit()
        cursor = conn.cursor()
        url = _zf_board_git_url(cursor, "br-board")
        assert url == "git@github.com:foo/bar.git"


def test_run_dispatch_cycle_respects_scanner_last_run_cooldown(tmp_path: Path):
    """Dispatcher respects last_run_timestamp in scanner cron config to honor cooldown."""
    db_path = tmp_path / "test.db"
    _init_test_db(db_path)
    lock_file = tmp_path / "dispatcher.lock"

    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO boards (slug, name) VALUES ('recent-board', 'Recent')"
        )
        conn.commit()

    import time
    import dispatcher

    spawned = []
    now = int(time.time())

    def mock_spawn(board_slug, repo_path):
        spawned.append(board_slug)
        return 12345

    # last run was 60 seconds ago; cooldown is 15 minutes (900 seconds)
    recent_cfg = {
        "scan_on_idle": True,
        "idle_scan_cooldown_minutes": 15,
        "idle_scan_max_todo": 2,
        "enabled": True,
        "last_run_timestamp": now - 60,
    }

    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.object(dispatcher, "reap_active_scanners"),
        patch.object(dispatcher, "spawn_board_scanner", side_effect=mock_spawn),
        patch.object(dispatcher, "resolve_task_repo_path", return_value=tmp_path),
        patch.object(dispatcher, "clean_stale_git_locks"),
        patch.object(dispatcher, "get_scanner_cron_config", return_value=recent_cfg),
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True
        assert res["scans_triggered"] == 0
        assert "recent-board" not in spawned


def test_handle_packaging_failure_increments_and_blocks(tmp_path: Path):
    """_handle_packaging_failure increments retry count and blocks task on exhausting retries."""
    from dispatcher.scheduler import _handle_packaging_failure

    db_path = tmp_path / "test_pkg_fail.db"
    _init_test_db(db_path)

    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO tasks (id, title, status, assignee, metadata) VALUES ('t-pkg', 'Pkg Task', 'running', 'zf-builder', '{}')"
        )
        conn.commit()
        cursor = conn.cursor()

        meta = {}
        # Attempt 1
        _handle_packaging_failure(cursor, conn, "t-pkg", "push failed", 1000, meta)
        assert meta["packaging_retries"] == 1
        assert meta["last_packaging_error"] == "push failed"

        cursor.execute("SELECT status, metadata FROM tasks WHERE id = 't-pkg'")
        row = cursor.fetchone()
        assert row[0] == "running"

        # Attempt 2
        _handle_packaging_failure(cursor, conn, "t-pkg", "push failed 2", 1010, meta)
        assert meta["packaging_retries"] == 2

        # Attempt 3 - should block
        _handle_packaging_failure(cursor, conn, "t-pkg", "push failed 3", 1020, meta)
        assert meta["packaging_retries"] == 3
        assert meta["permanently_blocked"] is True
        assert "PR packaging failed after 3 attempts" in meta["blocked_reason"]
        assert meta["blocked_reason_type"] == "stuck"
        assert "awaiting_pr" not in meta

        cursor.execute("SELECT status, assignee FROM tasks WHERE id = 't-pkg'")
        row = cursor.fetchone()
        assert row[0] == "blocked"
        assert row[1] == "human"


def test_dispatch_aborts_when_worktree_setup_fails(tmp_path: Path):
    """When setup_worktree returns None for zf-builder, dispatch aborts without setting running or spawning."""
    import dispatcher

    db_path = tmp_path / "test_abort_dispatch.db"
    _init_test_db(db_path)

    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO tasks (id, title, status, assignee, priority, metadata) VALUES ('t-fail', 'Task Fail', 'todo', 'zf-builder', 'P0', '{}')"
        )
        conn.commit()

    lock_file = tmp_path / "dispatcher.lock"
    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.dict(
            os.environ,
            {"ZEROFACTORY_SKIP_GIT": "", "ZEROFACTORY_SKIP_WORKER_SPAWN": "1"},
        ),
        patch.object(dispatcher, "setup_worktree", return_value=None),
        patch.object(dispatcher, "spawn_agent_worker") as mock_spawn,
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True
        assert res["dispatched"] == 0
        assert not mock_spawn.called

    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        task = conn.execute(
            "SELECT status, assignee FROM tasks WHERE id = 't-fail'"
        ).fetchone()
        assert task["status"] == "todo"
        assert task["assignee"] == "zf-builder"


def test_packaging_reprovisions_worktree_when_pr_url_is_none(tmp_path: Path):
    """When awaiting_pr is True and workspace_path is None, packaging attempts setup_worktree even if pr_url is None."""
    import dispatcher

    db_path = tmp_path / "test_reprovision.db"
    _init_test_db(db_path)

    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / ".git").mkdir()

    ws_mock_dir = tmp_path / "ws_mock"
    ws_mock_dir.mkdir()

    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO tasks (id, title, status, assignee, priority, metadata, workspace_path, pr_url, tenant) "
            "VALUES ('t-pkg-no-pr', 'Task Packaging', 'running', 'zf-builder', 'P0', '{\"awaiting_pr\": true}', NULL, NULL, ?)",
            (str(repo_dir),),
        )
        conn.commit()

    called_setup = []

    def mock_setup_wt(*args, **kwargs):
        called_setup.append(True)
        return str(ws_mock_dir)

    lock_file = tmp_path / "dispatcher.lock"
    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.dict(os.environ, {"ZEROFACTORY_SKIP_GIT": ""}),
        patch.object(dispatcher, "setup_worktree", side_effect=mock_setup_wt),
        patch("dispatcher.scheduler._package_and_open_pr", return_value=True),
        patch.object(dispatcher, "reap_active_workers", return_value=0),
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True
        assert len(called_setup) == 1


def test_run_dispatch_cycle_repairs_todo_human_and_dispatches_recovery(tmp_path: Path):
    """Verify todo task with assignee='human' is auto-repaired to 'zf-builder', while recovery todo task stays assigned to 'zf-orchestrator'."""
    import dispatcher

    db_path = tmp_path / "test_repair.db"
    _init_test_db(db_path)
    now = 1000
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO boards (slug, name, max_concurrent_running, created_at, updated_at) VALUES ('b1', 'B1', 5, ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO tasks "
            + _TASK_COLS
            + " VALUES ('t-stray', 'Stray Todo', '', 'todo', 'human', 'P0', '{}', '[]', '', '', '', 'b1', '', '', ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO tasks "
            + _TASK_COLS
            + " VALUES ('t-rec', 'Recovery Todo', '', 'todo', 'zf-orchestrator', 'P1', '{\"triage_phase\": \"recovery\"}', '[]', '', '', '', 'b1', '', '', ?, ?)",
            (now, now + 1),
        )
        conn.commit()

    lock_file = tmp_path / "dispatcher.lock"
    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.dict(
            os.environ,
            {"ZEROFACTORY_SKIP_WORKER_SPAWN": "1", "ZEROFACTORY_SKIP_GIT": "1"},
        ),
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True

    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        r1 = conn.execute(
            "SELECT status, assignee FROM tasks WHERE id = 't-stray'"
        ).fetchone()
        assert r1["status"] == "running"
        assert r1["assignee"] == "zf-builder"

        r2 = conn.execute(
            "SELECT status, assignee FROM tasks WHERE id = 't-rec'"
        ).fetchone()
        assert r2["status"] == "running"
        assert r2["assignee"] == "zf-orchestrator"


def test_clean_exit_after_prior_failure_is_packaged(tmp_path: Path):
    """End-to-end regression for GitHub #91: a builder task that previously
    failed (stale last_worker_failure in DB) and then exits 0 must have its
    stale failure state deleted so the next dispatch cycle packages the PR."""
    import dispatcher
    from dispatcher.config import _active_workers
    from dispatcher.reaper import reap_active_workers

    db_path = tmp_path / "test.db"
    _init_test_db(db_path)

    ws = tmp_path / "ws"
    ws.mkdir()

    now = 1000
    stale_meta = json.dumps(
        {
            "worker_pid": 4321,
            "session_id": "sess-retry",
            "started_at": now - 60,
            "sessions": [
                {
                    "session_id": "sess-retry",
                    "status": "ongoing",
                    "started_at": now - 60,
                }
            ],
            "worker_failure_retries": 1,
            "last_worker_failure": {"retcode": 130, "failed_at": now - 300},
        }
    )
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO tasks "
            + _TASK_COLS
            + " VALUES ('t-gh91', 'Recovered Builder', '', 'running', 'zf-builder', 'P0', "
            + "?, '[]', '', ?, '', 'b1', '', '', ?, ?)",
            (stale_meta, str(ws), now - 60, now - 60),
        )
        conn.commit()

    mock_proc = MagicMock()
    mock_proc.pid = 4321
    mock_proc.poll.return_value = 0
    _active_workers["t-gh91"] = mock_proc
    try:
        with sqlite3.connect(str(db_path)) as conn:
            conn.row_factory = sqlite3.Row
            assert reap_active_workers(conn.cursor(), now=now) == 1
            conn.commit()
    finally:
        _active_workers.pop("t-gh91", None)

    pkg_calls = []

    def fake_package(conn, cursor, row, meta, *args, **kwargs):
        pkg_calls.append(row["id"])
        return True

    lock_file = tmp_path / "dispatcher.lock"
    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch("dispatcher.scheduler._package_and_open_pr", side_effect=fake_package),
        patch.object(dispatcher, "resolve_task_repo_path", return_value=ws),
        patch.dict(os.environ, {"ZEROFACTORY_SKIP_GIT": ""}),
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True

    assert pkg_calls == ["t-gh91"]


def test_step4_honors_enable_cron_scheduler_and_caps_global_po_ideation(tmp_path: Path):
    """Step 4 skips scanner & PO ideation when enable_cron_scheduler=false, and triggers at most 1 PO globally when enabled."""
    import dispatcher

    db_path = tmp_path / "po_step4.db"
    _init_test_db(db_path)
    now = 1000
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO boards (slug, name, description, max_concurrent_running, created_at, updated_at) VALUES ('b1', 'B1', 'Goal 1', 1, ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO boards (slug, name, description, max_concurrent_running, created_at, updated_at) VALUES ('b2', 'B2', 'Goal 2', 1, ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO settings VALUES ('cron_enabled_zero-factory-po-ideation-b1', 'true', ?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO settings VALUES ('cron_enabled_zero-factory-po-ideation-b2', 'true', ?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO settings VALUES ('enable_cron_scheduler', 'false', ?)",
            (now,),
        )
        conn.commit()

    lock_file = tmp_path / "dispatcher.lock"
    spawned = []

    def fake_spawn_po(board_slug, manual=False, db_path=None):
        spawned.append(board_slug)
        return 55500 + len(spawned)

    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.object(dispatcher, "spawn_board_po_ideation", side_effect=fake_spawn_po),
        patch.object(dispatcher, "get_active_scanner_pids", return_value={}),
        patch.object(dispatcher, "get_active_po_ideation_pids", return_value={}),
        patch.dict(
            os.environ,
            {
                "ZEROFACTORY_SKIP_WORKER_SPAWN": "1",
                "ZEROFACTORY_SKIP_GIT": "1",
                "ZEROFACTORY_SKIP_PO_IDEATION": "",
            },
        ),
    ):
        res_disabled = run_dispatch_cycle(db_path)
        assert res_disabled["ok"] is True
        assert res_disabled["po_ideations_triggered"] == 0
        assert spawned == []

        with sqlite3.connect(str(db_path)) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO settings VALUES ('enable_cron_scheduler', 'true', ?)",
                (now,),
            )
            conn.commit()

        res_enabled = run_dispatch_cycle(db_path)
        assert res_enabled["ok"] is True
        assert res_enabled["po_ideations_triggered"] == 1
        # Global cap: at most 1 PO ideation spawned per cycle across b1 and b2
        assert len(spawned) == 1


def test_step2b_counts_active_po_ideation_toward_global_triage_slot(tmp_path: Path):
    """An active PO ideation worker occupies the global triage slot so queued triage tasks wait."""
    import dispatcher

    db_path = tmp_path / "po_triage_slot.db"
    _init_test_db(db_path)
    now = 1000
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO tasks "
            + _TASK_COLS
            + " VALUES ('t-triage-1', 'Draft Spec', '', 'triage', 'zf-orchestrator', 'P2', '{\"egm\": true}', '[]', '', '', '', 'b1', '', '', ?, ?)",
            (now, now),
        )
        conn.commit()

    lock_file = tmp_path / "dispatcher.lock"
    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.object(
            dispatcher, "get_active_po_ideation_pids", return_value={"b1": 44444}
        ),
        patch.object(dispatcher, "get_active_scanner_pids", return_value={}),
        patch.dict(
            os.environ,
            {"ZEROFACTORY_SKIP_WORKER_SPAWN": "1", "ZEROFACTORY_SKIP_GIT": "1"},
        ),
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True
        assert res["dispatched"] == 0

    with sqlite3.connect(str(db_path)) as conn:
        st = conn.execute(
            "SELECT status FROM tasks WHERE id = 't-triage-1'"
        ).fetchone()[0]
        assert st == "triage"


def test_run_dispatch_cycle_enforces_global_single_idle_scanner_cap(tmp_path: Path):
    """Step 4a spawns at most 1 idle scanner globally across multiple idle boards in a single cycle."""
    import dispatcher

    db_path = tmp_path / "global_scanner_cap.db"
    _init_test_db(db_path)
    lock_file = tmp_path / "dispatcher.lock"

    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """
            INSERT INTO boards (slug, name)
            VALUES ('idle-b1', 'B1'), ('idle-b2', 'B2')
            """
        )
        conn.commit()

    spawned: list[str] = []

    def mock_spawn(board_slug, repo_path, **kwargs):
        spawned.append(board_slug)
        return 88888

    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.object(dispatcher, "reap_active_scanners"),
        patch.object(dispatcher, "spawn_board_scanner", side_effect=mock_spawn),
        patch.object(dispatcher, "resolve_task_repo_path", return_value=tmp_path),
        patch.object(dispatcher, "clean_stale_git_locks"),
        patch.object(
            dispatcher,
            "evaluate_idle_scan_wake_gate",
            return_value=(True, "", "sha-1", 2),
        ),
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True
        assert res["scans_triggered"] == 1
        assert len(spawned) == 1


def test_run_dispatch_cycle_pins_docs_only_tasks_to_default_quality_mode(
    tmp_path: Path,
):
    """docs_only tasks (e.g. OpenWiki sync) stay on default quality_mode even on thorough boards."""
    import dispatcher

    db_path = tmp_path / "docs_only_thorough.db"
    _init_test_db(db_path)
    lock_file = tmp_path / "dispatcher.lock"
    now = 1000

    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "ALTER TABLE boards ADD COLUMN quality_mode TEXT DEFAULT 'default'"
        )
        conn.execute(
            "INSERT INTO boards (slug, name, quality_mode, max_concurrent_running) VALUES ('tb', 'Thorough', 'thorough', 2)"
        )
        conn.execute(
            "INSERT INTO tasks "
            + _TASK_COLS
            + " VALUES ('t-ow-1', 'docs(openwiki): sync', 'Sync', 'todo', 'zf-builder', 'P2', '{\"source\": \"openwiki_sync\", \"docs_only\": true}', '[\"automerge\"]', '', '', '', 'tb', '', '', ?, ?)",
            (now, now),
        )
        conn.commit()

    captured_kwargs: list[dict] = []

    def fake_spawn(*args, **kwargs):
        captured_kwargs.append(kwargs)
        return (55555, "sess-ow-1")

    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.object(dispatcher, "reap_active_scanners"),
        patch.object(dispatcher, "clean_stale_git_locks"),
        patch.object(dispatcher, "resolve_task_repo_path", return_value=tmp_path),
        patch.object(dispatcher, "setup_worktree", return_value=tmp_path),
        patch.object(dispatcher, "spawn_agent_worker", side_effect=fake_spawn),
        patch.dict(os.environ, {"ZEROFACTORY_SKIP_GIT": "1"}),
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True
        assert len(captured_kwargs) == 1
        assert captured_kwargs[0]["quality_mode"] == "default"
        assert captured_kwargs[0]["reasoning_override"] is None
        assert captured_kwargs[0]["max_turns_override"] is None


def test_dispatch_cycle_step4d_triggers_openwiki_sync_and_respects_cooldown(tmp_path):
    """Step 4d runs wake-gated OpenWiki sync in-process and enforces 24h cooldown."""
    import time
    import dispatcher
    from dashboard.openwiki_service import evaluate_openwiki_wake_gate

    db_path = tmp_path / "openwiki_step4d.db"
    _init_test_db(db_path)
    lock_file = tmp_path / "dispatcher.lock"

    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO boards (slug, name, max_concurrent_running) VALUES ('ow-board', 'OW', 2)"
        )
        conn.commit()

    sync_calls: list[str] = []

    def fake_run_openwiki(slug, *, repo_path=None, db_path=None, now=None):
        sync_calls.append(slug)
        with sqlite3.connect(str(db_path)) as c:
            c.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                (f"openwiki_last_run_at_{slug}", str(now), now),
            )
            c.commit()
        return {
            "ok": True,
            "created": True,
            "status": "queued",
            "message": "created task",
        }

    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.object(dispatcher, "reap_active_scanners"),
        patch.object(dispatcher, "clean_stale_git_locks"),
        patch.object(dispatcher, "resolve_task_repo_path", return_value=tmp_path),
        patch(
            "dashboard.openwiki_service.run_openwiki_sync_for_board",
            side_effect=fake_run_openwiki,
        ),
        patch.dict(os.environ, {"ZEROFACTORY_SKIP_GIT": "1"}),
    ):
        res1 = run_dispatch_cycle(db_path)
        assert res1["ok"] is True
        assert res1["openwiki_triggered"] == 1
        assert sync_calls == ["ow-board"]

        # Second cycle within 24h cooldown must be suppressed (0 extra calls).
        res2 = run_dispatch_cycle(db_path)
        assert res2["ok"] is True
        assert res2["openwiki_triggered"] == 0
        assert sync_calls == ["ow-board"]

    with sqlite3.connect(str(db_path)) as conn:
        ok, reason = evaluate_openwiki_wake_gate(
            conn.cursor(), "ow-board", int(time.time())
        )
        assert ok is False
        assert reason == "cooldown"


def test_watchdog_pause_skips_scheduled_cycle_and_records_durable_status(tmp_path):
    """Scheduled dispatcher loop skips when zero-factory-task-queue-check is paused, while manual runs still execute and persist status."""
    import dispatcher

    db_path = tmp_path / "watchdog_pause.db"
    _init_test_db(db_path)
    lock_file = tmp_path / "dispatcher.lock"

    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES ('cron_enabled_zero-factory-task-queue-check', 'false', 1000)"
        )
        conn.commit()

    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.object(dispatcher, "reap_active_scanners"),
        patch.object(dispatcher, "clean_stale_git_locks"),
        patch.dict(os.environ, {"ZEROFACTORY_SKIP_GIT": "1"}),
    ):
        res_sched = run_dispatch_cycle(db_path, scheduled=True)
        assert res_sched["ok"] is True
        assert res_sched["skipped"] is True
        assert res_sched["reason"] == "watchdog_paused"

        res_manual = run_dispatch_cycle(db_path, scheduled=False)
        assert res_manual["ok"] is True
        assert not res_manual.get("skipped")

    with sqlite3.connect(str(db_path)) as conn:
        kv = dict(conn.execute("SELECT key, value FROM settings").fetchall())
        assert kv["task_queue_check_last_status"] == "ok"
        assert int(kv["task_queue_check_last_run_at"]) > 0


def test_step4d_openwiki_skip_does_not_starve_next_board_and_step4e_runs_daily_stats(
    tmp_path,
):
    """A skipped OpenWiki board does not starve subsequent boards, and Step 4e computes daily stats on 24h cooldown without inserting tasks."""
    import dispatcher

    db_path = tmp_path / "step4_all_crons.db"
    _init_test_db(db_path)
    lock_file = tmp_path / "dispatcher.lock"

    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO boards (slug, name, max_concurrent_running) VALUES ('b-missing', 'Missing', 1)"
        )
        conn.execute(
            "INSERT INTO boards (slug, name, max_concurrent_running) VALUES ('b-ready', 'Ready', 1)"
        )
        conn.commit()

    ow_calls: list[str] = []

    def fake_openwiki(slug, *, repo_path=None, db_path=None, now=None):
        ow_calls.append(slug)
        if slug == "b-missing":
            return {
                "ok": True,
                "skipped": True,
                "created": False,
                "reason": "repo_missing",
            }
        with sqlite3.connect(str(db_path)) as c:
            c.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                (f"openwiki_last_run_at_{slug}", str(now), now),
            )
            c.commit()
        return {
            "ok": True,
            "created": True,
            "status": "queued",
            "message": "created task",
        }

    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.object(dispatcher, "reap_active_scanners"),
        patch.object(dispatcher, "clean_stale_git_locks"),
        patch.object(dispatcher, "resolve_task_repo_path", return_value=tmp_path),
        patch(
            "dashboard.openwiki_service.run_openwiki_sync_for_board",
            side_effect=fake_openwiki,
        ),
        patch.dict(os.environ, {"ZEROFACTORY_SKIP_GIT": "1"}),
    ):
        res1 = run_dispatch_cycle(db_path)
        assert res1["ok"] is True
        assert ow_calls == ["b-missing", "b-ready"]
        assert res1["openwiki_triggered"] == 1
        assert res1["daily_stats_triggered"] == 1

        # Second cycle within 24h cooldown skips daily_stats
        res2 = run_dispatch_cycle(db_path)
        assert res2["ok"] is True
        assert res2["daily_stats_triggered"] == 0

    with sqlite3.connect(str(db_path)) as conn:
        # Daily stats snapshot must never pollute tasks table
        assert conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0
        kv = dict(conn.execute("SELECT key, value FROM settings").fetchall())
        assert kv["daily_stats_last_status"] == "ok"
        assert int(kv["daily_stats_last_run_at"]) > 0

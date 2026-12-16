"""Unit tests for dispatcher/reaper.py: stuck state computation, active worker reaping, and recovery."""

import json
import os
import sqlite3
from pathlib import Path
from unittest.mock import MagicMock, patch

from dispatcher.reaper import (
    _compute_stuck_state,
    _mark_task_session_ended,
    reap_active_workers,
    reap_stuck_tasks,
)


def test_compute_stuck_state_dead_worker(tmp_path: Path):
    """Dead worker process is immediately flagged stuck."""
    log_file = tmp_path / "worker.log"
    is_stuck, reason, idle = _compute_stuck_state(
        now=1000,
        started_at=900,
        log_path=log_file,
        task_timeout=3600,
        inactivity_timeout=600,
        is_dead=True,
        pid=12345,
    )
    assert is_stuck is True
    assert "dead/not found" in reason


def test_compute_stuck_state_exceeded_task_timeout(tmp_path: Path):
    """Worker running beyond task_timeout is flagged stuck."""
    log_file = tmp_path / "worker.log"
    is_stuck, reason, idle = _compute_stuck_state(
        now=5000,
        started_at=1000,
        log_path=log_file,
        task_timeout=3600,
        inactivity_timeout=600,
        is_dead=False,
    )
    assert is_stuck is True
    assert "Exceeded running timeout" in reason


def test_compute_stuck_state_inactive_log(tmp_path: Path):
    """Worker with mtime older than inactivity_timeout is flagged stuck."""
    log_file = tmp_path / "worker.log"
    log_file.write_text("progress\n")
    # Set log mtime to 800s ago
    now = 2000
    os.utime(str(log_file), (1200, 1200))

    is_stuck, reason, idle = _compute_stuck_state(
        now=now,
        started_at=1000,
        log_path=log_file,
        task_timeout=3600,
        inactivity_timeout=600,
        is_dead=False,
    )
    assert is_stuck is True
    assert "inactive with no updates" in reason
    assert idle == 800


def test_compute_stuck_state_active_healthy(tmp_path: Path):
    """Worker with recent log activity is healthy and not stuck."""
    log_file = tmp_path / "worker.log"
    log_file.write_text("working\n")
    now = 1200
    os.utime(str(log_file), (1150, 1150))

    is_stuck, reason, idle = _compute_stuck_state(
        now=now,
        started_at=1000,
        log_path=log_file,
        task_timeout=3600,
        inactivity_timeout=600,
        is_dead=False,
    )
    assert is_stuck is False
    assert reason is None
    assert idle == 50


def test_mark_task_session_ended():
    """Helper marks ongoing sessions with terminal status and timestamp."""
    meta = {
        "sessions": [
            {"session_id": "s1", "status": "ongoing", "started_at": 100},
            {
                "session_id": "s0",
                "status": "completed",
                "started_at": 50,
                "ended_at": 90,
            },
        ]
    }
    updated = _mark_task_session_ended(meta, now=200, final_status="aborted")
    s1 = next(s for s in updated["sessions"] if s["session_id"] == "s1")
    s0 = next(s for s in updated["sessions"] if s["session_id"] == "s0")

    assert s1["status"] == "aborted"
    assert s1["ended_at"] == 200
    assert s0["status"] == "completed"
    assert s0["ended_at"] == 90


def test_reap_active_workers_transitions_stuck_task(tmp_path: Path):
    """Stuck running task is stopped and queued for retry (claimable 'todo')
    while its failure budget lasts."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE tasks (
            id TEXT PRIMARY KEY,
            title TEXT,
            status TEXT,
            assignee TEXT,
            metadata TEXT,
            updated_at INTEGER,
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

    now = 5000
    started_at = now - 4000  # Exceeded default timeout (3600s)
    meta = json.dumps(
        {
            "started_at": started_at,
            "worker_pid": 1111,
            "sessions": [
                {"session_id": "s1", "status": "ongoing", "started_at": started_at}
            ],
        }
    )
    conn.execute(
        "INSERT INTO tasks VALUES ('t-stuck', 'Stuck Task', 'running', 'zf-builder', ?, ?, ?)",
        (meta, started_at, started_at),
    )
    conn.commit()

    from dispatcher.config import _active_workers

    mock_proc = MagicMock()
    mock_proc.pid = 1111
    mock_proc.poll.return_value = None
    _active_workers["t-stuck"] = mock_proc

    import dispatcher

    with patch.object(dispatcher, "terminate_worker_process") as mock_term:
        reaped = reap_active_workers(conn.cursor(), now=now)
        conn.commit()

    assert reaped == 1
    mock_term.assert_called_once_with(mock_proc, 1111)

    row = conn.execute(
        "SELECT status, metadata FROM tasks WHERE id = 't-stuck'"
    ).fetchone()
    assert row["status"] == "todo"
    saved_meta = json.loads(row["metadata"])
    assert "blocked_reason" in saved_meta
    assert saved_meta["worker_failure_retries"] == 1
    assert not saved_meta.get("permanently_blocked")

    comments = conn.execute(
        "SELECT body FROM task_comments WHERE task_id = 't-stuck'"
    ).fetchall()
    assert any(c[0].startswith("Retrying:") for c in comments)


def test_reap_active_workers_parks_exhausted_stuck_task(tmp_path: Path):
    """Once the failure budget is exhausted, the stuck task is parked in
    'blocked' for a human (permanently_blocked)."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE tasks (
            id TEXT PRIMARY KEY,
            title TEXT,
            status TEXT,
            assignee TEXT,
            metadata TEXT,
            updated_at INTEGER,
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

    now = 5000
    started_at = now - 4000  # Exceeded default timeout (3600s)
    meta = json.dumps(
        {
            "started_at": started_at,
            "worker_pid": 2222,
            "worker_failure_retries": 2,
            "sessions": [
                {"session_id": "s1", "status": "ongoing", "started_at": started_at}
            ],
        }
    )
    conn.execute(
        "INSERT INTO tasks VALUES ('t-stuck2', 'Stuck Task', 'running', 'zf-builder', ?, ?, ?)",
        (meta, started_at, started_at),
    )
    conn.commit()

    from dispatcher.config import _active_workers

    mock_proc = MagicMock()
    mock_proc.pid = 2222
    mock_proc.poll.return_value = None
    _active_workers["t-stuck2"] = mock_proc

    import dispatcher

    with patch.object(dispatcher, "terminate_worker_process") as mock_term:
        reaped = reap_active_workers(conn.cursor(), now=now)
        conn.commit()

    assert reaped == 1
    mock_term.assert_called_once_with(mock_proc, 2222)

    row = conn.execute(
        "SELECT status, assignee, metadata FROM tasks WHERE id = 't-stuck2'"
    ).fetchone()
    # First retry exhaustion (orchestrator_recovery_count == 0) routes to todo (recovery) for zf-orchestrator
    assert row["status"] == "todo"
    assert row["assignee"] == "zf-orchestrator"
    saved_meta = json.loads(row["metadata"])
    assert saved_meta["triage_phase"] == "recovery"
    assert saved_meta["worker_failure_retries"] == 3

    # When orchestrator_recovery_count >= 1, retry exhaustion parks in blocked (human)
    saved_meta["orchestrator_recovery_count"] = 1
    saved_meta["worker_failure_retries"] = 2
    saved_meta["started_at"] = started_at
    saved_meta["worker_pid"] = 3333
    saved_meta.pop("triage_phase", None)
    saved_meta["sessions"] = [
        {"session_id": "s2", "status": "ongoing", "started_at": started_at}
    ]
    conn.execute(
        "UPDATE tasks SET status = 'running', assignee = 'zf-builder', metadata = ? WHERE id = 't-stuck2'",
        (json.dumps(saved_meta),),
    )
    conn.commit()
    mock_proc2 = MagicMock()
    mock_proc2.pid = 3333
    mock_proc2.poll.return_value = None
    _active_workers["t-stuck2"] = mock_proc2
    with patch.object(dispatcher, "terminate_worker_process") as mock_term2:
        reaped2 = reap_active_workers(conn.cursor(), now=now)
        conn.commit()
    assert reaped2 == 1
    mock_term2.assert_called_once_with(mock_proc2, 3333)
    row2 = conn.execute(
        "SELECT status, assignee, metadata FROM tasks WHERE id = 't-stuck2'"
    ).fetchone()
    assert row2["status"] == "blocked"
    assert row2["assignee"] == "human"
    saved_meta2 = json.loads(row2["metadata"])
    assert saved_meta2["permanently_blocked"] is True
    assert saved_meta2["worker_failure_retries"] == 3
    assert saved_meta2["blocked_reason_type"] == "stuck"


def _spawn_grace_conn(task_id: str, meta: dict, now: int) -> sqlite3.Connection:
    """Minimal running-task harness for orphan-recovery tests."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE tasks (
            id TEXT PRIMARY KEY,
            title TEXT,
            status TEXT,
            assignee TEXT,
            metadata TEXT,
            updated_at INTEGER,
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
        "INSERT INTO tasks VALUES (?, 'Spawning Task', 'running', 'zf-builder', ?, ?, ?)",
        (task_id, json.dumps(meta), now, now),
    )
    conn.commit()
    return conn


def test_reaper_respects_spawn_grace_window():
    """A freshly-claimed task whose worker is still spawning is NOT recovered.

    Regression for the zf-hdz-4dc03cee duplicate-worker race: orphan recovery
    fired mid-spawn (age 33s) and double-dispatched the builder onto one
    worktree. The claim stamps `spawning_at`; recovery must wait out the grace.
    """
    now = 5000
    meta = {"spawning_at": now - 33}
    conn = _spawn_grace_conn("t-spawning", meta, now)

    reaped = reap_active_workers(conn.cursor(), now=now)
    conn.commit()

    assert reaped == 0
    row = conn.execute("SELECT status FROM tasks WHERE id = 't-spawning'").fetchone()
    assert row["status"] == "running"
    activity = conn.execute(
        "SELECT COUNT(*) FROM task_activity WHERE task_id = 't-spawning' AND action = 'worker_recovered'"
    ).fetchone()[0]
    assert activity == 0


def test_reaper_recovers_orphan_after_spawn_grace_expires():
    """Once the grace window passes with no worker/session registered, the task
    is genuinely orphaned and is recovered to todo."""
    now = 5000
    meta = {"spawning_at": now - 400}  # grace default 180s
    conn = _spawn_grace_conn("t-orphan", meta, now)

    reaped = reap_active_workers(conn.cursor(), now=now)
    conn.commit()

    assert reaped == 1
    row = conn.execute("SELECT status FROM tasks WHERE id = 't-orphan'").fetchone()
    assert row["status"] == "todo"
    activity = conn.execute(
        "SELECT COUNT(*) FROM task_activity WHERE task_id = 't-orphan' AND action = 'worker_recovered'"
    ).fetchone()[0]
    assert activity == 1


def test_reaper_spawn_grace_env_override(monkeypatch):
    """ZEROFACTORY_SPAWN_GRACE_SECONDS tunes the grace window."""
    import dispatcher

    monkeypatch.setenv("ZEROFACTORY_SPAWN_GRACE_SECONDS", "600")
    assert dispatcher.get_spawn_grace_seconds() == 600

    now = 5000
    meta = {"spawning_at": now - 400}  # within the 600s override
    conn = _spawn_grace_conn("t-long-grace", meta, now)
    reaped = reap_active_workers(conn.cursor(), now=now)
    conn.commit()

    assert reaped == 0


def test_get_task_timeout_seconds_db_fallback(tmp_path: Path, monkeypatch):
    """get_task_timeout_seconds reads settings table from DB even without explicit conn."""
    from dispatcher.config import (
        get_task_timeout_seconds,
        get_inactivity_timeout_seconds,
    )
    import sqlite3

    db_file = tmp_path / "test_zerofactory.db"
    monkeypatch.setenv("ZEROFACTORY_DB", str(db_file))
    monkeypatch.delenv("ZEROFACTORY_TASK_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("ZEROFACTORY_INACTIVITY_TIMEOUT_SECONDS", raising=False)

    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("INSERT INTO settings VALUES ('task_timeout_seconds', '7200')")
    conn.execute("INSERT INTO settings VALUES ('inactivity_timeout_seconds', '1800')")
    conn.commit()

    # Call with conn
    assert get_task_timeout_seconds(conn) == 7200
    assert get_inactivity_timeout_seconds(conn) == 1800

    # Call without conn (should open DB automatically)
    assert get_task_timeout_seconds() == 7200
    assert get_inactivity_timeout_seconds() == 1800

    # Env var override takes precedence
    monkeypatch.setenv("ZEROFACTORY_TASK_TIMEOUT_SECONDS", "9999")
    assert get_task_timeout_seconds() == 9999
    conn.close()


def test_check_stuck_tasks_all_4_states(tmp_path: Path, monkeypatch):
    """check_stuck_tasks accurately identifies the 4 distinct stuck states."""
    import sqlite3
    import json
    from dispatcher.reaper import check_stuck_tasks, build_stuck_task_context

    db_file = tmp_path / "test_stuck_states.db"
    monkeypatch.setenv("ZEROFACTORY_DB", str(db_file))

    conn = sqlite3.connect(str(db_file))
    conn.execute("""
        CREATE TABLE tasks (
            id TEXT PRIMARY KEY,
            title TEXT,
            status TEXT,
            assignee TEXT,
            workspace_path TEXT,
            metadata TEXT,
            created_at INTEGER,
            updated_at INTEGER,
            board_slug TEXT,
            repo_alias TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE task_comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id TEXT,
            author TEXT,
            body TEXT,
            created_at INTEGER
        )
    """)

    now = 10000
    monkeypatch.setattr("time.time", lambda: float(now))

    # State 1: Dead worker / orphan running task
    conn.execute(
        "INSERT INTO tasks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "t-orphan",
            "Orphan Task",
            "running",
            "zf-builder",
            None,
            json.dumps({"sessions": []}),
            now - 500,
            now - 500,
            "default",
            "api",
        ),
    )

    # State 2: Worker timeout / inactivity in running
    conn.execute(
        "INSERT INTO tasks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "t-timeout",
            "Timeout Task",
            "running",
            "zf-builder",
            None,
            json.dumps({"worker_pid": 999999, "started_at": now - 7200}),
            now - 7200,
            now - 7200,
            "default",
            "api",
        ),
    )

    # State 3: Stuck PR packaging
    conn.execute(
        "INSERT INTO tasks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "t-packaging",
            "Packaging Hang",
            "running",
            "zf-builder",
            None,
            json.dumps({"awaiting_pr": True, "started_at": now - 4000}),
            now - 4000,
            now - 4000,
            "default",
            "api",
        ),
    )

    # State 3b: Healthy PR packaging (within timeout, dead worker process must NOT be flagged stuck)
    conn.execute(
        "INSERT INTO tasks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "t-packaging-healthy",
            "Packaging In Flight",
            "running",
            "zf-builder",
            None,
            json.dumps({"awaiting_pr": True, "started_at": now - 60}),
            now - 60,
            now - 60,
            "default",
            "api",
        ),
    )

    # State 4: Failure exhausted in blocked
    conn.execute(
        "INSERT INTO tasks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "t-exhausted",
            "Exhausted Task",
            "blocked",
            "human",
            None,
            json.dumps(
                {
                    "blocked_reason_type": "stuck",
                    "blocked_reason": "Deterministic precommit failed after 3 attempts",
                    "precommit_retries": 3,
                    "orchestrator_recovery_count": 0,
                    "last_precommit_error": "SyntaxError on line 42",
                }
            ),
            now - 1000,
            now - 1000,
            "default",
            "api",
        ),
    )
    conn.commit()

    # 1. Calling with include_blocked=False returns only running stuck tasks
    running_stuck = check_stuck_tasks(
        conn.cursor(), db_path=db_file, include_blocked=False
    )
    stuck_ids = {t["id"]: t for t in running_stuck if t.get("is_stuck")}
    assert "t-orphan" in stuck_ids
    assert stuck_ids["t-orphan"]["stuck_state"] == "dead_worker"
    assert "t-timeout" in stuck_ids
    assert stuck_ids["t-timeout"]["stuck_state"] in (
        "dead_worker",
        "timeout_inactivity",
    )
    assert "t-packaging" in stuck_ids
    assert stuck_ids["t-packaging"]["stuck_state"] == "stuck_packaging"
    assert "t-packaging-healthy" not in stuck_ids
    healthy_entry = next(t for t in running_stuck if t["id"] == "t-packaging-healthy")
    assert healthy_entry["is_stuck"] is False
    assert healthy_entry["stuck_reason"] is None
    assert "t-exhausted" not in stuck_ids

    # 2. Calling with include_blocked=True includes State 4
    all_stuck = check_stuck_tasks(conn.cursor(), db_path=db_file, include_blocked=True)
    all_stuck_map = {t["id"]: t for t in all_stuck if t.get("is_stuck")}
    assert "t-exhausted" in all_stuck_map
    assert all_stuck_map["t-exhausted"]["stuck_state"] == "failure_exhausted"

    # 3. Test build_stuck_task_context
    ctx = build_stuck_task_context("t-exhausted", db_path=db_file)
    assert ctx["id"] == "t-exhausted"
    assert ctx["precommit_retries"] == 3
    assert "SyntaxError" in ctx["last_precommit_error"]

    conn.close()


def test_reap_active_workers_exit0_clears_worker_pid(tmp_path: Path):
    """Exit-0 builder transition moves the task to the deterministic
    packaging phase and clears the live worker identity (worker_pid /
    session_id / started_at) so the dead-PID branch has nothing to misfire on.
    Regression for the GitHub #84 3-day PR-packaging respawn loop."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE tasks (
            id TEXT PRIMARY KEY,
            title TEXT,
            status TEXT,
            assignee TEXT,
            metadata TEXT,
            updated_at INTEGER,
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

    now = 5000
    meta = json.dumps(
        {
            "worker_pid": 4242,
            "session_id": "sess-abc",
            "started_at": now - 100,
            "sessions": [
                {
                    "session_id": "sess-abc",
                    "status": "ongoing",
                    "started_at": now - 100,
                }
            ],
        }
    )
    conn.execute(
        "INSERT INTO tasks VALUES ('t-exit0', 'Done Task', 'running', 'zf-builder', ?, ?, ?)",
        (meta, now - 100, now - 100),
    )
    conn.commit()

    from dispatcher.config import _active_workers

    mock_proc = MagicMock()
    mock_proc.pid = 4242
    mock_proc.poll.return_value = 0
    _active_workers["t-exit0"] = mock_proc
    try:
        reaped = reap_active_workers(conn.cursor(), now=now)
        conn.commit()
    finally:
        _active_workers.pop("t-exit0", None)

    assert reaped == 1
    row = conn.execute(
        "SELECT status, metadata FROM tasks WHERE id = 't-exit0'"
    ).fetchone()
    assert row["status"] == "running"
    saved_meta = json.loads(row["metadata"])
    assert saved_meta.get("awaiting_pr") is True
    assert "worker_pid" not in saved_meta
    assert "session_id" not in saved_meta
    assert "started_at" not in saved_meta
    assert saved_meta.get("worker_failure_retries") in (None, 0)


def test_reaper_does_not_reap_awaiting_pr_stale_pid(tmp_path: Path):
    """A running task in the deterministic packaging phase (awaiting_pr) that
    still carries a stale worker_pid is left alone: no worker_lost activity,
    no failure-budget increment, no route to todo/blocked. Regression for
    GitHub #84 (dead-PID branch misfiring on the packaging phase)."""
    conn = _spawn_grace_conn(
        "t-packaged",
        {
            "awaiting_pr": True,
            "worker_pid": 999999,  # stale; no live _active_workers entry
            "worker_failure_retries": 1,
        },
        now=5000,
    )

    reaped = reap_active_workers(conn.cursor(), now=5000)
    conn.commit()

    assert reaped == 0
    row = conn.execute(
        "SELECT status, metadata FROM tasks WHERE id = 't-packaged'"
    ).fetchone()
    assert row["status"] == "running"
    saved_meta = json.loads(row["metadata"])
    assert saved_meta.get("worker_failure_retries") == 1
    lost = conn.execute(
        "SELECT COUNT(*) FROM task_activity "
        "WHERE task_id = 't-packaged' AND action = 'worker_lost'"
    ).fetchone()[0]
    assert lost == 0


def _reaper_db_file(tmp_path: Path) -> Path:
    """Minimal on-disk DB for reap_stuck_tasks (no stuck tasks)."""
    db_file = tmp_path / "reaper.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute(
        """
        CREATE TABLE tasks (
            id TEXT PRIMARY KEY,
            title TEXT,
            status TEXT,
            assignee TEXT,
            workspace_path TEXT,
            metadata TEXT,
            created_at INTEGER,
            updated_at INTEGER,
            board_slug TEXT,
            repo_alias TEXT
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
    conn.commit()
    conn.close()
    return db_file


def test_reap_stuck_tasks_locked_db_returns_not_ok(tmp_path: Path, monkeypatch):
    """A 'database is locked' OperationalError on the first connect attempt is
    retried with backoff; the call never propagates OperationalError — it
    either succeeds after backoff or returns a clean failure dict. Regression
    for GitHub #84 (watchdog tick aborted on a WAL-locked kanban.db)."""
    import dispatcher.reaper as reaper_mod

    db_file = _reaper_db_file(tmp_path)

    real_connect = sqlite3.connect
    connect_calls = {"n": 0}

    def flaky_connect(*args, **kwargs):
        connect_calls["n"] += 1
        if connect_calls["n"] == 1:
            raise sqlite3.OperationalError("database is locked")
        return real_connect(*args, **kwargs)

    monkeypatch.setattr(reaper_mod.sqlite3, "connect", flaky_connect)
    sleeps = []
    monkeypatch.setattr(reaper_mod.time, "sleep", lambda s: sleeps.append(s))

    res = reap_stuck_tasks(db_path=db_file)

    # No exception propagated; DB unlock was waited out and reaping succeeded.
    assert connect_calls["n"] == 2
    assert sleeps, "expected a backoff sleep between attempts"
    assert res.get("ok") is True
    assert res.get("reaped_count") == 0
    assert res.get("reaped_tasks") == []
    assert res.get("reaped") == []


def test_reap_stuck_tasks_persistently_locked_db_fails_clean(
    tmp_path: Path, monkeypatch
):
    """When the DB stays locked past the retry budget, reap_stuck_tasks logs a
    warning and returns a clean failure dict instead of raising."""
    import dispatcher.reaper as reaper_mod

    db_file = _reaper_db_file(tmp_path)

    def always_locked(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(reaper_mod.sqlite3, "connect", always_locked)
    monkeypatch.setattr(reaper_mod.time, "sleep", lambda s: None)
    # Advance the monotonic clock past the 30s budget on each poll so the
    # retry loop exhausts quickly instead of looping forever.
    clock = [0.0]

    def fake_monotonic():
        clock[0] += 10.0
        return clock[0]

    monkeypatch.setattr(reaper_mod.time, "monotonic", fake_monotonic)

    res = reap_stuck_tasks(db_path=db_file)

    assert res.get("ok") is False
    assert res.get("reason") == "database locked"
    assert res.get("reaped_count") == 0
    assert res.get("reaped_tasks") == []
    assert res.get("reaped") == []


def test_reap_active_workers_reviewer_exit0_without_verdict_parks_blocked():
    """If zf-reviewer exits 0 while the task is still 'running' (e.g. its
    `block --reason ...` call failed), the reaper must park the task in
    blocked (human-gate) instead of stamping awaiting_pr=True in running."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE tasks (
            id TEXT PRIMARY KEY,
            title TEXT,
            status TEXT,
            assignee TEXT,
            metadata TEXT,
            updated_at INTEGER,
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

    now = 6000
    meta = json.dumps(
        {
            "worker_pid": 5151,
            "session_id": "sess-rev",
            "started_at": now - 100,
            "sessions": [
                {
                    "session_id": "sess-rev",
                    "agent": "zf-reviewer",
                    "status": "ongoing",
                    "started_at": now - 100,
                }
            ],
        }
    )
    conn.execute(
        "INSERT INTO tasks VALUES ('t-rev-exit0', 'Reviewed Task', 'running', 'zf-reviewer', ?, ?, ?)",
        (meta, now - 100, now - 100),
    )
    conn.commit()

    from dispatcher.config import _active_workers

    mock_proc = MagicMock()
    mock_proc.pid = 5151
    mock_proc.poll.return_value = 0
    _active_workers["t-rev-exit0"] = mock_proc
    try:
        reaped = reap_active_workers(conn.cursor(), now=now)
        conn.commit()
    finally:
        _active_workers.pop("t-rev-exit0", None)

    assert reaped == 1
    row = conn.execute(
        "SELECT status, assignee, metadata FROM tasks WHERE id = 't-rev-exit0'"
    ).fetchone()
    assert row["status"] == "blocked"
    assert row["assignee"] == "human"
    saved_meta = json.loads(row["metadata"])
    assert not saved_meta.get("awaiting_pr")
    assert saved_meta.get("blocked_reason_type") == "human-gate"
    assert "worker_pid" not in saved_meta


def test_reap_active_workers_exit0_clears_stale_failure_state():
    """A clean exit 0 must delete stale failure keys from stored metadata via
    transition_task (not leave them behind via dict.update), so the scheduler
    packaging gate does not skip the finished task. Regression for GitHub #91."""
    now = 5000
    meta = {
        "worker_pid": 4321,
        "session_id": "sess-ok",
        "started_at": now - 100,
        "sessions": [
            {"session_id": "sess-ok", "status": "ongoing", "started_at": now - 100}
        ],
        "last_worker_failure": {"retcode": 130, "failed_at": now - 500},
        "worker_failure_retries": 2,
        "permanently_blocked": True,
        "blocked_reason": "Worker process exited with code 130 (attempt 2/3)",
        "blocked_reason_type": "stuck",
    }
    conn = _spawn_grace_conn("t-clear-stale", meta, now)

    from dispatcher.config import _active_workers

    mock_proc = MagicMock()
    mock_proc.pid = 4321
    mock_proc.poll.return_value = 0
    _active_workers["t-clear-stale"] = mock_proc
    try:
        reaped = reap_active_workers(conn.cursor(), now=now)
        conn.commit()
    finally:
        _active_workers.pop("t-clear-stale", None)

    assert reaped == 1
    row = conn.execute(
        "SELECT status, metadata FROM tasks WHERE id = 't-clear-stale'"
    ).fetchone()
    assert row["status"] == "running"
    saved_meta = json.loads(row["metadata"])
    assert saved_meta.get("awaiting_pr") is True
    for key in (
        "last_worker_failure",
        "worker_failure_retries",
        "permanently_blocked",
        "blocked_reason",
        "blocked_reason_type",
    ):
        assert key not in saved_meta, f"{key} should have been deleted on exit 0"
    conn.close()


def _make_goldfish_state_db(
    path: Path, sessions: list[tuple], messages: list[tuple]
) -> Path:
    conn = sqlite3.connect(str(path))
    conn.execute(
        "CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT, started_at REAL)"
    )
    conn.execute(
        "CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT, content TEXT, tool_calls TEXT, timestamp REAL)"
    )
    conn.executemany(
        "INSERT INTO sessions (id, title, started_at) VALUES (?, ?, ?)", sessions
    )
    conn.executemany(
        "INSERT INTO messages (session_id, role, content, tool_calls, timestamp) VALUES (?, ?, ?, ?, ?)",
        messages,
    )
    conn.commit()
    conn.close()
    return path


def _make_full_reaper_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE tasks (
            id TEXT PRIMARY KEY,
            title TEXT,
            status TEXT,
            assignee TEXT,
            worker_pid INTEGER,
            started_at INTEGER,
            blocked_reason TEXT,
            metadata TEXT,
            created_at INTEGER,
            updated_at INTEGER,
            board_slug TEXT,
            workspace_path TEXT
        );
        CREATE TABLE task_activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id TEXT,
            actor TEXT,
            action TEXT,
            details TEXT,
            created_at INTEGER
        );
        CREATE TABLE task_comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id TEXT,
            author TEXT,
            body TEXT,
            created_at INTEGER
        );
        """
    )
    return conn


def test_harvest_goldfish_audit_parses_verdicts_ignores_tool_calls_and_is_idempotent(
    tmp_path: Path,
):
    """Goldfish exit 0 harvests final non-tool assistant message from state.db, parses wrapped verdicts, and fails closed."""
    import dispatcher
    from dispatcher.config import _active_workers
    from dispatcher.reaper import _harvest_goldfish_audit, _parse_goldfish_verdict

    # 1. Verdict parser handles standard, wrapped, underscore, and unparseable formats
    v1, hb1, bc1, _ = _parse_goldfish_verdict("Looks solid.\n### SPEC AUDIT: APPROVED")
    assert (v1, hb1, bc1) == ("approved", False, 0)

    v2, hb2, bc2, _ = _parse_goldfish_verdict(
        "- 🔴 **Blocker**: Missing schema\n- 🔴 **Blocker**: Unbounded loop\n**### SPEC AUDIT: REVISION_REQUESTED**"
    )
    assert (v2, hb2, bc2) == ("revision_requested", True, 2)

    v3, hb3, _, _ = _parse_goldfish_verdict("Missing canonical verdict line.")
    assert (v3, hb3) == ("unparseable", True)

    # 2. Full reaper harvest on zf-goldfish exit 0 (including auto_egm=True so auto_egm guard does not hijack goldfish)
    now = 9000
    state_db = _make_goldfish_state_db(
        tmp_path / "goldfish_state.db",
        sessions=[
            ("sess-old", "Task ID: t-gf-1", now - 500),
            ("sess-gf-1", "Task ID: t-gf-1", now - 20),
        ],
        messages=[
            # Older tool-call turn must be ignored even if timestamp is higher
            (
                "sess-gf-1",
                "assistant",
                "Thinking about reading files...",
                '[{"name":"read_file"}]',
                now - 5,
            ),
            (
                "sess-gf-1",
                "assistant",
                "- 🔴 **Blocker**: Missing timeout\n\n### SPEC AUDIT: REVISION REQUESTED",
                None,
                now - 10,
            ),
        ],
    )

    conn = _make_full_reaper_conn()
    meta = {
        "egm": True,
        "auto_egm": True,
        "triage_phase": "goldfish_auditing",
        "worker_pid": 7171,
        "session_id": "sess-gf-1",
        "started_at": now - 25,
        "sessions": [
            {
                "session_id": "sess-gf-1",
                "agent": "zf-goldfish",
                "status": "ongoing",
                "started_at": now - 25,
            }
        ],
    }
    conn.execute(
        "INSERT INTO tasks (id, title, status, assignee, worker_pid, started_at, metadata, created_at, updated_at) "
        "VALUES ('t-gf-1', 'Audit Me', 'running', 'zf-goldfish', 7171, ?, ?, ?, ?)",
        (now - 25, json.dumps(meta), now - 50, now - 25),
    )
    conn.commit()

    mock_proc = MagicMock()
    mock_proc.pid = 7171
    mock_proc.poll.return_value = 0
    _active_workers["t-gf-1"] = mock_proc
    try:
        with patch.object(
            dispatcher, "resolve_profile_state_db", return_value=state_db
        ):
            reaped = reap_active_workers(conn.cursor(), now=now)
            conn.commit()
    finally:
        _active_workers.pop("t-gf-1", None)

    assert reaped == 1
    row = conn.execute(
        "SELECT status, assignee, metadata FROM tasks WHERE id = 't-gf-1'"
    ).fetchone()
    assert row["status"] == "triage"
    assert row["assignee"] == "zf-orchestrator"
    saved = json.loads(row["metadata"])
    assert saved["triage_phase"] == "elephant_drafting"
    assert not saved.get("awaiting_approval")
    assert saved["goldfish_revision_count"] == 1
    assert saved["goldfish_audit"]["verdict"] == "revision_requested"
    assert saved["goldfish_audit"]["has_blockers"] is True
    assert saved["goldfish_audit"]["blocker_count"] == 1
    assert saved["goldfish_audit"]["session_id"] == "sess-gf-1"
    auto_rev_acts = conn.execute(
        "SELECT details FROM task_activity WHERE task_id = 't-gf-1' AND action = 'spec_auto_revision'"
    ).fetchall()
    assert len(auto_rev_acts) == 1
    assert "auto-round 1/2" in auto_rev_acts[0]["details"]

    comments = conn.execute(
        "SELECT author, body FROM task_comments WHERE task_id = 't-gf-1'"
    ).fetchall()
    assert len(comments) == 1
    assert comments[0]["author"] == "zf-goldfish"
    assert "SPEC AUDIT: REVISION REQUESTED" in comments[0]["body"]

    # Idempotency: re-harvesting the same session_id does not duplicate task_comments
    with patch.object(dispatcher, "resolve_profile_state_db", return_value=state_db):
        _harvest_goldfish_audit(conn, "t-gf-1", "sess-gf-1", now - 25, saved, now + 1)
    assert (
        conn.execute(
            "SELECT COUNT(*) FROM task_comments WHERE task_id = 't-gf-1'"
        ).fetchone()[0]
        == 1
    )

    # Fallback session lookup constrained by started_at >= run_started_at - 5 fails closed when only older session exists
    with patch.object(dispatcher, "resolve_profile_state_db", return_value=state_db):
        audit_stale = _harvest_goldfish_audit(
            conn, "t-gf-1", None, now + 100, {}, now + 105
        )
    assert audit_stale["verdict"] == "unparseable"
    assert audit_stale["has_blockers"] is True
    acts = conn.execute(
        "SELECT action FROM task_activity WHERE task_id = 't-gf-1' AND action = 'spec_audit_unparseable'"
    ).fetchall()
    assert len(acts) == 1
    conn.close()


def test_harvest_goldfish_audit_falls_back_to_user_message_and_cwd_when_title_null(
    tmp_path: Path,
):
    """When session_id is missing and sessions.title is NULL/auto-titled, harvest via user prompt or cwd."""
    import dispatcher
    from dispatcher.reaper import _harvest_goldfish_audit

    now = 9200
    state_db = tmp_path / "goldfish_null_title.db"
    s_conn = sqlite3.connect(str(state_db))
    s_conn.execute(
        "CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT, cwd TEXT, started_at REAL)"
    )
    s_conn.execute(
        "CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT, content TEXT, tool_calls TEXT, timestamp REAL)"
    )
    s_conn.executemany(
        "INSERT INTO sessions (id, title, cwd, started_at) VALUES (?, ?, ?, ?)",
        [
            ("sess-msg-fallback", None, "/tmp/other", now - 10),
            (
                "sess-cwd-fallback",
                "Auto-generated title without ID",
                "/worktrees/t-gf-cwd/repo",
                now - 10,
            ),
        ],
    )
    s_conn.executemany(
        "INSERT INTO messages (session_id, role, content, tool_calls, timestamp) VALUES (?, ?, ?, ?, ?)",
        [
            (
                "sess-msg-fallback",
                "user",
                "Task ID: t-gf-msg\nTitle: Render markdown\n",
                None,
                now - 10,
            ),
            (
                "sess-msg-fallback",
                "assistant",
                "All claims verified.\n\n### SPEC AUDIT: APPROVED",
                None,
                now - 5,
            ),
            (
                "sess-cwd-fallback",
                "assistant",
                "Looks good.\n\n### SPEC AUDIT: APPROVED",
                None,
                now - 5,
            ),
        ],
    )
    s_conn.commit()
    s_conn.close()

    conn = _make_full_reaper_conn()
    with patch.object(dispatcher, "resolve_profile_state_db", return_value=state_db):
        audit_msg = _harvest_goldfish_audit(conn, "t-gf-msg", None, now - 15, {}, now)
        audit_cwd = _harvest_goldfish_audit(conn, "t-gf-cwd", None, now - 15, {}, now)

    assert audit_msg["verdict"] == "approved"
    assert audit_msg["has_blockers"] is False
    assert audit_msg["session_id"] == "sess-msg-fallback"

    assert audit_cwd["verdict"] == "approved"
    assert audit_cwd["has_blockers"] is False
    assert audit_cwd["session_id"] == "sess-cwd-fallback"
    conn.close()


def test_goldfish_auto_revision_parks_at_human_approval_on_approved_unparseable_or_cap(
    tmp_path: Path,
):
    """Goldfish parks in human_approval when verdict is approved, unparseable, or auto-revision cap (2) is reached."""
    import dispatcher
    from dispatcher.config import _active_workers
    from dispatcher.reaper import MAX_GOLDFISH_AUTO_REVISIONS

    now = 9300
    state_db = _make_goldfish_state_db(
        tmp_path / "goldfish_cap.db",
        sessions=[
            ("sess-ok", "Task ID: t-ok", now - 20),
            ("sess-cap", "Task ID: t-cap", now - 20),
        ],
        messages=[
            (
                "sess-ok",
                "assistant",
                "Clean.\n\n### SPEC AUDIT: APPROVED",
                None,
                now - 5,
            ),
            (
                "sess-cap",
                "assistant",
                "- 🔴 **Blocker**: Still broken\n\n### SPEC AUDIT: REVISION REQUESTED",
                None,
                now - 5,
            ),
        ],
    )

    conn = _make_full_reaper_conn()
    cases = [
        ("t-ok", "sess-ok", 7201, 0),
        ("t-cap", "sess-cap", 7202, MAX_GOLDFISH_AUTO_REVISIONS),
        ("t-unp", "sess-missing", 7203, 0),
    ]
    for tid, sid, pid, gf_rev in cases:
        meta = {
            "egm": True,
            "auto_egm": True,
            "triage_phase": "goldfish_auditing",
            "worker_pid": pid,
            "session_id": sid,
            "started_at": now - 25,
            "goldfish_revision_count": gf_rev,
        }
        conn.execute(
            "INSERT INTO tasks (id, title, status, assignee, worker_pid, started_at, metadata, created_at, updated_at) "
            "VALUES (?, ?, 'running', 'zf-goldfish', ?, ?, ?, ?, ?)",
            (tid, tid, pid, now - 25, json.dumps(meta), now - 50, now - 25),
        )
        proc = MagicMock()
        proc.pid = pid
        proc.poll.return_value = 0
        _active_workers[tid] = proc
    conn.commit()

    try:
        with patch.object(
            dispatcher, "resolve_profile_state_db", return_value=state_db
        ):
            reaped = reap_active_workers(conn.cursor(), now=now)
            conn.commit()
    finally:
        for tid, _, _, _ in cases:
            _active_workers.pop(tid, None)

    assert reaped == 3
    for tid, expected_verdict in (
        ("t-ok", "approved"),
        ("t-cap", "revision_requested"),
        ("t-unp", "unparseable"),
    ):
        row = conn.execute(
            "SELECT status, assignee, metadata FROM tasks WHERE id = ?", (tid,)
        ).fetchone()
        assert row["status"] == "triage"
        assert row["assignee"] == "human"
        saved = json.loads(row["metadata"])
        assert saved["triage_phase"] == "human_approval"
        assert saved["awaiting_approval"] is True
        assert saved["goldfish_audit"]["verdict"] == expected_verdict
    conn.close()


def test_auto_egm_exit0_requires_fresh_spec_and_blocks_interview_pause():
    """Auto EGM elephant exit 0 with empty/stale spec or interview attempt parks directly in Human: spec_approval."""
    from dispatcher.config import _active_workers

    now = 9500
    conn = _make_full_reaper_conn()

    # Case 1: Stale specification_updated_at (< run_started_at)
    meta_stale = {
        "egm": True,
        "auto_egm": True,
        "triage_phase": "elephant_drafting",
        "specification": "Stale Round 0 spec",
        "specification_updated_at": now - 200,
        "worker_pid": 8181,
        "session_id": "sess-stale",
        "started_at": now - 30,
        "sessions": [
            {"session_id": "sess-stale", "status": "ongoing", "started_at": now - 30}
        ],
    }
    conn.execute(
        "INSERT INTO tasks (id, title, status, assignee, worker_pid, started_at, metadata, created_at, updated_at) "
        "VALUES ('t-aegm-stale', 'Stale Spec', 'running', 'zf-orchestrator', 8181, ?, ?, ?, ?)",
        (now - 30, json.dumps(meta_stale), now - 300, now - 30),
    )

    # Case 2: Fresh spec saved (specification_updated_at >= run_started_at) -> advances to zf-goldfish
    meta_fresh = {
        "egm": True,
        "auto_egm": True,
        "triage_phase": "elephant_drafting",
        "specification": "## Assumptions & Reversible Defaults\n- Fresh spec",
        "specification_updated_at": now - 5,
        "worker_pid": 8282,
        "session_id": "sess-fresh",
        "started_at": now - 30,
        "sessions": [
            {"session_id": "sess-fresh", "status": "ongoing", "started_at": now - 30}
        ],
    }
    conn.execute(
        "INSERT INTO tasks (id, title, status, assignee, worker_pid, started_at, metadata, created_at, updated_at) "
        "VALUES ('t-aegm-fresh', 'Fresh Spec', 'running', 'zf-orchestrator', 8282, ?, ?, ?, ?)",
        (now - 30, json.dumps(meta_fresh), now - 300, now - 30),
    )
    conn.commit()

    p1 = MagicMock(pid=8181)
    p1.poll.return_value = 0
    p2 = MagicMock(pid=8282)
    p2.poll.return_value = 0
    _active_workers["t-aegm-stale"] = p1
    _active_workers["t-aegm-fresh"] = p2
    try:
        reap_active_workers(conn.cursor(), now=now)
        conn.commit()
    finally:
        _active_workers.pop("t-aegm-stale", None)
        _active_workers.pop("t-aegm-fresh", None)

    r_stale = conn.execute(
        "SELECT status, assignee, metadata FROM tasks WHERE id = 't-aegm-stale'"
    ).fetchone()
    assert r_stale["status"] == "triage"
    assert r_stale["assignee"] == "human"
    m_stale = json.loads(r_stale["metadata"])
    assert m_stale["triage_phase"] == "human_approval"
    assert m_stale["awaiting_approval"] is True
    assert m_stale["goldfish_audit"]["verdict"] == "unparseable"
    assert m_stale["goldfish_audit"]["has_blockers"] is True

    r_fresh = conn.execute(
        "SELECT status, assignee, metadata FROM tasks WHERE id = 't-aegm-fresh'"
    ).fetchone()
    assert r_fresh["status"] == "todo"
    assert r_fresh["assignee"] == "zf-goldfish"
    assert json.loads(r_fresh["metadata"])["triage_phase"] == "goldfish_auditing"
    conn.close()


def test_exhausted_goldfish_and_egm_skip_recovery_across_all_three_paths(
    tmp_path: Path,
):
    """Goldfish/EGM tasks exhausting retries park in blocked (human-gate) and are excluded from recovery & check_stuck_tasks(include_blocked=True)."""
    import dispatcher
    from dispatcher.config import _active_workers

    now = 12000
    conn = _make_full_reaper_conn()

    # Path 1: Non-zero exit failure on zf-goldfish at retry limit
    conn.execute(
        "INSERT INTO tasks (id, title, status, assignee, worker_pid, started_at, metadata, created_at, updated_at) "
        "VALUES ('t-gf-fail', 'GF Fail', 'running', 'zf-goldfish', 9101, ?, ?, ?, ?)",
        (
            now - 20,
            json.dumps(
                {
                    "triage_phase": "goldfish_auditing",
                    "worker_failure_retries": 2,
                    "worker_pid": 9101,
                    "sessions": [{"status": "ongoing", "started_at": now - 20}],
                }
            ),
            now - 100,
            now - 20,
        ),
    )

    # Path 2: Lost PID on zf-goldfish at retry limit
    conn.execute(
        "INSERT INTO tasks (id, title, status, assignee, worker_pid, started_at, metadata, created_at, updated_at) "
        "VALUES ('t-gf-lost', 'GF Lost', 'running', 'zf-goldfish', 9102, ?, ?, ?, ?)",
        (
            now - 20,
            json.dumps(
                {
                    "triage_phase": "goldfish_auditing",
                    "worker_failure_retries": 2,
                    "worker_pid": 9102,
                    "sessions": [{"status": "ongoing", "started_at": now - 20}],
                }
            ),
            now - 100,
            now - 20,
        ),
    )

    # Path 3: Timeout on zf-goldfish at retry limit
    conn.execute(
        "INSERT INTO tasks (id, title, status, assignee, worker_pid, started_at, metadata, created_at, updated_at) "
        "VALUES ('t-gf-to', 'GF Timeout', 'running', 'zf-goldfish', 9103, ?, ?, ?, ?)",
        (
            now - 5000,
            json.dumps(
                {
                    "triage_phase": "goldfish_auditing",
                    "worker_failure_retries": 2,
                    "worker_pid": 9103,
                    "started_at": now - 5000,
                    "sessions": [{"status": "ongoing", "started_at": now - 5000}],
                }
            ),
            now - 5000,
            now - 5000,
        ),
    )
    conn.commit()

    p_fail = MagicMock(pid=9101)
    p_fail.poll.return_value = 1
    p_to = MagicMock(pid=9103)
    p_to.poll.return_value = None
    _active_workers["t-gf-fail"] = p_fail
    _active_workers["t-gf-to"] = p_to
    try:
        with (
            patch.object(dispatcher, "is_pid_alive", return_value=False),
            patch.object(dispatcher, "terminate_worker_process"),
            patch.object(dispatcher, "get_task_timeout_seconds", return_value=3600),
            patch.object(
                dispatcher, "get_inactivity_timeout_seconds", return_value=900
            ),
        ):
            reap_active_workers(conn.cursor(), now=now)
            conn.commit()
    finally:
        _active_workers.pop("t-gf-fail", None)
        _active_workers.pop("t-gf-to", None)

    for tid in ("t-gf-fail", "t-gf-lost", "t-gf-to"):
        row = conn.execute(
            "SELECT status, assignee, metadata FROM tasks WHERE id = ?", (tid,)
        ).fetchone()
        assert row["status"] == "blocked", f"{tid} should be blocked, not recovery"
        assert row["assignee"] == "human"
        m = json.loads(row["metadata"])
        assert m.get("triage_phase") != "recovery"
        assert m.get("blocked_reason_type") == "human-gate"
        assert m.get("permanently_blocked") is True

    # Excluded from check_stuck_tasks(include_blocked=True)
    from dispatcher.reaper import check_stuck_tasks

    dummy_db = tmp_path / "dummy.db"
    dummy_db.write_bytes(b"")
    stuck = check_stuck_tasks(
        cursor=conn.cursor(), db_path=dummy_db, include_blocked=True
    )
    stuck_ids = {s["id"] for s in stuck}
    assert not stuck_ids.intersection({"t-gf-fail", "t-gf-lost", "t-gf-to"})
    conn.close()

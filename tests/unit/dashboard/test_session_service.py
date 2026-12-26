"""Unit tests for dashboard/session_service.py worker-log tailing.

Covers the bounded (64KB) tail read in
``resolve_task_session_progress``: correctness of the last-30-lines tail on
both small and large logs, and that the full file is NOT slurped into memory
for large logs.
"""

from __future__ import annotations

import builtins
from pathlib import Path

import pytest

from dashboard import session_service

TAIL_LIMIT = 64 * 1024


def _make_log(log_path: Path, total_lines: int, line_size: int) -> list[str]:
    """Write a log of ``total_lines`` lines each ~``line_size`` chars; return them."""
    lines = [
        f"line {i:05d} " + "x" * (line_size - len(f"line {i:05d} "))
        for i in range(total_lines)
    ]
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lines


@pytest.fixture
def hermes_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Redirect Path.home() (and os.path.expanduser) to a fake home."""
    fake_home = tmp_path / "home"
    (fake_home / ".hermes" / "logs").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", staticmethod(lambda: fake_home))
    monkeypatch.setenv("HOME", str(fake_home))
    # paths.get_hermes_home() prefers the HERMES_HOME env var over
    # Path.home(); clear it so the fake home is authoritative.
    monkeypatch.delenv("HERMES_HOME", raising=False)
    return fake_home


@pytest.fixture
def no_sessions(monkeypatch: pytest.MonkeyPatch):
    """Short-circuit session discovery so the test only exercises log tailing."""
    monkeypatch.setattr(session_service, "resolve_task_all_sessions", lambda task: [])


def _call_progress(task_id: str) -> dict:
    return session_service.resolve_task_session_progress(
        {"id": task_id, "status": "done"}
    )


def test_log_tail_small_file(hermes_home: Path, no_sessions):
    log_path = hermes_home / ".hermes" / "logs" / "worker_t-small.log"
    lines = _make_log(log_path, total_lines=40, line_size=20)
    tail = _call_progress("t-small")["log_tail"]
    assert tail.endswith("\n".join(lines[-30:]))
    assert len(tail.splitlines()) == 30


def test_log_tail_large_file(hermes_home: Path, no_sessions):
    log_path = hermes_home / ".hermes" / "logs" / "worker_t-big.log"
    lines = _make_log(log_path, total_lines=5000, line_size=60)
    assert log_path.stat().st_size > TAIL_LIMIT
    tail = _call_progress("t-big")["log_tail"]
    assert tail.endswith("\n".join(lines[-30:]))
    assert len(tail.splitlines()) == 30


def test_log_tail_large_file_does_not_read_full_file(
    hermes_home: Path, no_sessions, monkeypatch: pytest.MonkeyPatch
):
    log_path = hermes_home / ".hermes" / "logs" / "worker_t-bounded.log"
    _make_log(log_path, total_lines=5000, line_size=60)
    expected = TAIL_LIMIT  # file is larger than the tail window

    reads: list[int] = []
    real_open = builtins.open

    def spy_open(file, mode="r", *args, **kwargs):
        f = real_open(file, mode, *args, **kwargs)
        if str(file) == str(log_path):
            original_read = f.read

            def tracked_read(size=-1):
                data = original_read(size)
                reads.append(len(data))
                return data

            f.read = tracked_read
        return f

    monkeypatch.setattr(builtins, "open", spy_open)
    tail = _call_progress("t-bounded")["log_tail"]

    assert reads, "expected the log to be opened and read"
    assert sum(reads) <= expected, (
        f"read {sum(reads)} bytes; expected bounded tail <= {expected}"
    )
    assert len(tail.splitlines()) == 30


def test_log_tail_missing_file(hermes_home: Path, no_sessions):
    assert _call_progress("t-missing")["log_tail"] == ""


def test_goldfish_included_in_sessions_stop_and_activities(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """zf-goldfish sessions are discovered in list_all_sessions, stopped in stop_session, and surfaced in stats/activities."""
    import sqlite3
    import time

    from dashboard.db import init_db
    from dashboard.routes.agents import stop_session
    from dashboard.routes.stats import get_activities
    from dashboard.session_service import list_all_sessions

    db_file = tmp_path / "gf_tel.db"
    monkeypatch.setenv("ZEROFACTORY_DB", str(db_file))
    init_db(force=True)

    gf_state = tmp_path / "gf_state.db"
    now = int(time.time())
    with sqlite3.connect(str(gf_state)) as sconn:
        sconn.execute(
            """
            CREATE TABLE sessions (
                id TEXT PRIMARY KEY,
                model TEXT,
                started_at REAL,
                ended_at REAL,
                last_activity_at REAL,
                last_activity_description TEXT,
                message_count INTEGER,
                tool_call_count INTEGER,
                cwd TEXT,
                title TEXT,
                profile_name TEXT
            )
            """
        )
        sconn.execute(
            "INSERT INTO sessions VALUES ('sess-gf-live', 'gpt-test', ?, NULL, ?, 'Auditing', 2, 0, '/tmp', 'Task ID: t-1', 'zf-goldfish')",
            (now - 5, now - 1),
        )
        sconn.commit()

    with sqlite3.connect(str(db_file)) as conn:
        conn.execute(
            "INSERT INTO tasks (id, board_slug, title, status, assignee, priority, created_at, updated_at) "
            "VALUES ('t-1', 'default', 'Audit Task', 'triage', 'zf-goldfish', 'P2', ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO task_activity (task_id, actor, action, details, created_at) "
            "VALUES ('t-1', 'zf-goldfish', 'audit', 'Audited spec', ?)",
            (now,),
        )
        conn.commit()

    def fake_resolve(prof: str):
        return gf_state if prof == "zf-goldfish" else None

    monkeypatch.setattr(
        "dashboard.session_service._resolve_profile_state_db_dyn", fake_resolve
    )
    monkeypatch.setattr(
        "dashboard.routes.agents._resolve_profile_state_db_dyn", fake_resolve
    )

    listed = list_all_sessions(role="zf-goldfish")
    assert any(s["session_id"] == "sess-gf-live" for s in listed["sessions"])

    stop_res = stop_session("sess-gf-live")
    assert stop_res["ok"] is True
    with sqlite3.connect(str(gf_state)) as sconn:
        ended_at = sconn.execute(
            "SELECT ended_at FROM sessions WHERE id = 'sess-gf-live'"
        ).fetchone()[0]
        assert ended_at is not None

    acts = get_activities(actor="zf-goldfish")
    assert acts["ok"] is True
    assert len(acts["activities"]) == 1
    assert acts["activities"][0]["actor"] == "zf-goldfish"
    assert "zf-goldfish" in acts["filter_options"]["assignees"]
    assert any(a["id"] == "zf-goldfish" for a in acts["agents"])


def test_agents_and_activities_telemetry_strict_board_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Both /agents and /activities share strict board-scoped telemetry without cross-board leakage."""
    import sqlite3
    import time

    from dashboard.db import init_db
    from dashboard.routes.agents import get_agents_status
    from dashboard.routes.stats import get_activities

    db_file = tmp_path / "zf.db"
    monkeypatch.setenv("ZEROFACTORY_DB", str(db_file))
    init_db(force=True)

    monkeypatch.setattr(
        "dashboard.routes.agents._resolve_profile_state_db_dyn", lambda _prof: None
    )
    monkeypatch.setattr(
        "dashboard.session_service._resolve_profile_state_db_dyn", lambda _prof: None
    )

    now = int(time.time())
    with sqlite3.connect(str(db_file)) as conn:
        conn.execute(
            "INSERT INTO tasks (id, board_slug, title, status, assignee, priority, metadata, created_at, updated_at) "
            "VALUES ('t-alpha', 'board-a', 'Alpha build', 'running', 'zf-builder', 'P1', ?, ?, ?)",
            (
                '{"started_at": ' + str(now - 120) + ', "worker_pid": 999999}',
                now - 120,
                now - 10,
            ),
        )
        conn.execute(
            "INSERT INTO tasks (id, board_slug, title, status, assignee, priority, created_at, updated_at) "
            "VALUES ('t-beta', 'board-b', 'Beta done', 'done', 'zf-builder', 'P2', ?, ?)",
            (now - 60, now - 30),
        )
        conn.execute(
            "INSERT INTO task_activity (task_id, actor, action, details, created_at) "
            "VALUES ('t-alpha', 'zf-builder', 'start', 'Dispatched alpha', ?)",
            (now - 100,),
        )
        conn.execute(
            "INSERT INTO task_activity (task_id, actor, action, details, created_at) "
            "VALUES ('t-beta', 'zf-builder', 'worker_done', 'Completed beta', ?)",
            (now - 30,),
        )
        conn.commit()

    # Board A sees running builder task + 1 action today
    agents_a = get_agents_status(board_slug="board-a")
    assert agents_a["ok"] is True
    builder_a = next(a for a in agents_a["agents"] if a["name"] == "zf-builder")
    assert builder_a["current_task"]["id"] == "t-alpha"
    assert builder_a["actions_today"] == 1
    assert builder_a["last_activity"]["task_id"] == "t-alpha"
    assert builder_a["is_active"] is True
    assert builder_a["status"] in ("active", "stuck")

    # Board B must NOT leak board-a's running task into either /agents or /activities
    agents_b = get_agents_status(board_slug="board-b")
    builder_b = next(a for a in agents_b["agents"] if a["name"] == "zf-builder")
    assert builder_b["current_task"] is None
    assert builder_b["status"] == "idle"
    assert builder_b["actions_today"] == 1
    assert builder_b["last_activity"]["task_id"] == "t-beta"

    acts_b = get_activities(board_slug="board-b")
    assert acts_b["ok"] is True
    act_builder_b = next(a for a in acts_b["agents"] if a["id"] == "zf-builder")
    assert act_builder_b["current_task"] is None
    assert act_builder_b["status"] == "idle"
    assert acts_b["stats"]["total_activities"] == 1
    assert acts_b["stats"]["actions_today"] == 1
    assert acts_b["stats"]["action_breakdown"] == {"worker_done": 1}

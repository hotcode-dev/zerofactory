"""Unit tests for the Sequential Elephant-Goldfish Model (EGM) triage pipeline."""

import json
import os
import sqlite3
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import dispatcher
from dashboard.db import init_db
from dashboard.models import (
    TaskApproveRequest,
    TaskRejectRequest,
    TaskTriageRequest,
)
from dashboard.routes.tasks import approve_task, reject_task, triage_task
from dispatcher.config import _active_workers
from dispatcher.reaper import reap_active_workers
from dispatcher.scheduler import run_dispatch_cycle
from dispatcher.worker_spawner import spawn_agent_worker


@pytest.fixture
def test_db(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "zerofactory.db"
    lock_file = tmp_path / "dispatcher.lock"
    monkeypatch.setenv("ZEROFACTORY_DB", str(db_file))
    monkeypatch.setenv("ZEROFACTORY_LOCK_PATH", str(lock_file))
    monkeypatch.setenv("ZEROFACTORY_SKIP_GIT", "1")
    monkeypatch.setenv("ZEROFACTORY_SKIP_WORKER_SPAWN", "1")
    init_db(force=True)
    return db_file


def test_claim_elephant_drafting(test_db: Path):
    """Dispatcher claims triage task for zf-orchestrator into status='running' with elephant_drafting phase."""
    now = int(time.time())
    with sqlite3.connect(str(test_db)) as conn:
        conn.execute(
            """
            INSERT INTO tasks (id, title, status, assignee, priority, metadata, created_at, updated_at)
            VALUES ('task-egm-1', 'Epic Triage', 'triage', 'zf-orchestrator', 'P1', ?, ?, ?)
            """,
            (json.dumps({"egm": True, "category": "epic"}), now, now),
        )
        conn.commit()

    with patch.object(dispatcher, "spawn_agent_worker", return_value=(999, "sess-1")):
        res = run_dispatch_cycle(db_path=test_db)
        assert res.get("ok")

    with sqlite3.connect(str(test_db)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM tasks WHERE id = 'task-egm-1'").fetchone()
        assert row["status"] == "running"
        assert row["assignee"] == "zf-orchestrator"
        meta = json.loads(row["metadata"])
        assert meta["triage_phase"] == "elephant_drafting"
        assert meta["egm"] is True


def test_triage_worker_concurrency_cap(test_db: Path):
    """At most 1 triage worker (zf-orchestrator or zf-goldfish) can run concurrently."""
    now = int(time.time())
    with sqlite3.connect(str(test_db)) as conn:
        # 1 running orchestrator
        conn.execute(
            """
            INSERT INTO tasks (id, title, status, assignee, priority, metadata, created_at, updated_at)
            VALUES ('running-orch', 'Active Drafting', 'running', 'zf-orchestrator', 'P0', ?, ?, ?)
            """,
            (
                json.dumps({"triage_phase": "elephant_drafting", "worker_pid": 111}),
                now,
                now,
            ),
        )
        # 1 queued triage task
        conn.execute(
            """
            INSERT INTO tasks (id, title, status, assignee, priority, metadata, created_at, updated_at)
            VALUES ('queued-orch', 'Queued Triage', 'triage', 'zf-orchestrator', 'P1', ?, ?, ?)
            """,
            (json.dumps({"egm": True}), now, now),
        )
        conn.commit()

    with patch.object(dispatcher, "spawn_agent_worker") as mock_spawn:
        res = run_dispatch_cycle(db_path=test_db)
        mock_spawn.assert_not_called()

    with sqlite3.connect(str(test_db)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT status FROM tasks WHERE id = 'queued-orch'"
        ).fetchone()
        assert row["status"] == "triage"


def test_reaper_elephant_exit_transitions_to_goldfish(test_db: Path):
    """When elephant exits 0 with spec recorded, reaper transitions task to todo for zf-goldfish."""
    now = int(time.time())
    with sqlite3.connect(str(test_db)) as conn:
        conn.execute(
            """
            INSERT INTO tasks (id, title, status, assignee, priority, metadata, created_at, updated_at)
            VALUES ('task-egm-2', 'Elephant Finished', 'running', 'zf-orchestrator', 'P1', ?, ?, ?)
            """,
            (
                json.dumps(
                    {
                        "triage_phase": "elephant_drafting",
                        "egm": True,
                        "specification": "### System Architecture\nDefined components and contracts.",
                        "worker_pid": 8888,
                        "sessions": [{"status": "ongoing", "started_at": now}],
                    }
                ),
                now,
                now,
            ),
        )
        conn.commit()

    mock_proc = MagicMock()
    mock_proc.poll.return_value = 0
    mock_proc.pid = 8888
    _active_workers["task-egm-2"] = mock_proc

    try:
        with sqlite3.connect(str(test_db)) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            reaped = reap_active_workers(cursor, now)
            conn.commit()
    finally:
        _active_workers.pop("task-egm-2", None)

    with sqlite3.connect(str(test_db)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM tasks WHERE id = 'task-egm-2'").fetchone()
        assert row["status"] == "todo"
        assert row["assignee"] == "zf-goldfish"
        meta = json.loads(row["metadata"])
        assert meta["triage_phase"] == "goldfish_auditing"


def test_grill_interview_prevents_goldfish_advance(test_db: Path):
    """If orchestrator posted a Grill-with-Docs question, task remains parked in triage for human."""
    now = int(time.time())
    with sqlite3.connect(str(test_db)) as conn:
        conn.execute(
            """
            INSERT INTO tasks (id, title, status, assignee, priority, metadata, created_at, updated_at)
            VALUES ('task-grill-1', 'Grill Active', 'running', 'human', 'P1', ?, ?, ?)
            """,
            (
                json.dumps(
                    {
                        "triage_phase": "elephant_drafting",
                        "egm": True,
                        "awaiting_interview": True,
                        "worker_pid": 7777,
                        "sessions": [{"status": "ongoing", "started_at": now}],
                    }
                ),
                now,
                now,
            ),
        )
        conn.commit()

    mock_proc = MagicMock()
    mock_proc.poll.return_value = 0
    mock_proc.pid = 7777
    _active_workers["task-grill-1"] = mock_proc

    try:
        with sqlite3.connect(str(test_db)) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            reap_active_workers(cursor, now)
            conn.commit()
    finally:
        _active_workers.pop("task-grill-1", None)

    with sqlite3.connect(str(test_db)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM tasks WHERE id = 'task-grill-1'").fetchone()
        assert row["status"] == "triage"
        assert row["assignee"] == "human"
        meta = json.loads(row["metadata"])
        assert meta.get("awaiting_interview") is True
        assert meta.get("triage_phase") != "goldfish_auditing"


def test_claim_goldfish_auditing(test_db: Path):
    """Dispatcher claims goldfish task from todo into status='running'."""
    now = int(time.time())
    with sqlite3.connect(str(test_db)) as conn:
        conn.execute(
            """
            INSERT INTO tasks (id, title, status, assignee, priority, metadata, created_at, updated_at)
            VALUES ('task-gold-1', 'Goldfish Audit Task', 'todo', 'zf-goldfish', 'P1', ?, ?, ?)
            """,
            (
                json.dumps(
                    {
                        "triage_phase": "goldfish_auditing",
                        "specification": "### Spec\nTest spec",
                    }
                ),
                now,
                now,
            ),
        )
        conn.commit()

    with patch.object(
        dispatcher, "spawn_agent_worker", return_value=(5555, "goldfish-sess-1")
    ):
        res = run_dispatch_cycle(db_path=test_db)
        assert res.get("ok")

    with sqlite3.connect(str(test_db)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM tasks WHERE id = 'task-gold-1'").fetchone()
        assert row["status"] == "running"
        assert row["assignee"] == "zf-goldfish"
        meta = json.loads(row["metadata"])
        assert meta["triage_phase"] == "goldfish_auditing"


def test_reaper_goldfish_exit_transitions_to_human_approval(test_db: Path):
    """When goldfish worker exits 0, reaper parks task in triage with human_approval phase."""
    now = int(time.time())
    with sqlite3.connect(str(test_db)) as conn:
        conn.execute(
            """
            INSERT INTO tasks (id, title, status, assignee, priority, metadata, created_at, updated_at)
            VALUES ('task-gold-2', 'Goldfish Audit Running', 'running', 'zf-goldfish', 'P1', ?, ?, ?)
            """,
            (
                json.dumps(
                    {
                        "triage_phase": "goldfish_auditing",
                        "specification": "Spec content",
                        "worker_pid": 4444,
                        "sessions": [{"status": "ongoing", "started_at": now}],
                    }
                ),
                now,
                now,
            ),
        )
        conn.commit()

    mock_proc = MagicMock()
    mock_proc.poll.return_value = 0
    mock_proc.pid = 4444
    _active_workers["task-gold-2"] = mock_proc

    try:
        with sqlite3.connect(str(test_db)) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            reap_active_workers(cursor, now)
            conn.commit()
    finally:
        _active_workers.pop("task-gold-2", None)

    with sqlite3.connect(str(test_db)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM tasks WHERE id = 'task-gold-2'").fetchone()
        assert row["status"] == "triage"
        assert row["assignee"] == "human"
        meta = json.loads(row["metadata"])
        assert meta["triage_phase"] == "human_approval"
        assert meta["awaiting_approval"] is True


def test_approve_single_repo(test_db: Path):
    """Approving single-repo triage task moves it to todo for zf-builder."""
    now = int(time.time())
    with sqlite3.connect(str(test_db)) as conn:
        conn.execute(
            """
            INSERT INTO tasks (id, title, status, assignee, priority, metadata, created_at, updated_at)
            VALUES ('task-appr-1', 'Single Repo Spec', 'triage', 'human', 'P1', ?, ?, ?)
            """,
            (
                json.dumps(
                    {
                        "triage_phase": "human_approval",
                        "awaiting_approval": True,
                        "specification": "Single repo implementation spec",
                    }
                ),
                now,
                now,
            ),
        )
        conn.commit()

    res = approve_task("task-appr-1", TaskApproveRequest(actor="reviewer"))
    assert res["status"] == "todo"
    assert res["assignee"] == "zf-builder"

    with sqlite3.connect(str(test_db)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM tasks WHERE id = 'task-appr-1'").fetchone()
        meta = json.loads(row["metadata"])
        assert meta["triage_phase"] == "approved"
        assert meta.get("awaiting_approval") is None
        assert meta["approved_by"] == "reviewer"


def test_approve_multi_repo_splits(test_db: Path):
    """Approving multi-repo triage task decomposes into per-repo child tasks with spec inherited."""
    now = int(time.time())
    with sqlite3.connect(str(test_db)) as conn:
        conn.execute(
            "INSERT INTO boards (slug, description, created_at, updated_at) VALUES ('test-board', 'Test Board', ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO board_repositories (board_slug, repo_alias, git_url, created_at, updated_at) VALUES ('test-board', 'backend', 'https://github.com/org/backend.git', ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO board_repositories (board_slug, repo_alias, git_url, created_at, updated_at) VALUES ('test-board', 'frontend', 'https://github.com/org/frontend.git', ?, ?)",
            (now, now),
        )
        conn.execute(
            """
            INSERT INTO tasks (id, title, description, status, assignee, priority, board_slug, metadata, created_at, updated_at)
            VALUES ('task-split-1', '[Triage] Multi-Repo Epic', 'Parent goal', 'triage', 'human', 'P1', 'test-board', ?, ?, ?)
            """,
            (
                json.dumps(
                    {
                        "triage_phase": "human_approval",
                        "awaiting_approval": True,
                        "target_repos": ["backend", "frontend"],
                        "specification": "Shared interface contracts and boundaries",
                    }
                ),
                now,
                now,
            ),
        )
        conn.commit()

    res = approve_task("task-split-1", TaskApproveRequest(actor="tech-lead"))
    assert "created_tasks" in res
    assert len(res["created_tasks"]) == 2

    # Original parent task should be done
    with sqlite3.connect(str(test_db)) as conn:
        conn.row_factory = sqlite3.Row
        parent = conn.execute(
            "SELECT * FROM tasks WHERE id = 'task-split-1'"
        ).fetchone()
        assert parent["status"] == "done"

        # Check child task inherited specification
        children = conn.execute(
            "SELECT * FROM tasks WHERE id != 'task-split-1'"
        ).fetchall()
        for child in children:
            assert child["status"] == "todo"
            assert child["assignee"] == "zf-builder"
            assert "Shared interface contracts and boundaries" in child["description"]


def test_reject_first_round_returns_to_elephant(test_db: Path):
    """Rejecting spec increments revision_count and routes back to zf-orchestrator in triage."""
    now = int(time.time())
    with sqlite3.connect(str(test_db)) as conn:
        conn.execute(
            """
            INSERT INTO tasks (id, title, status, assignee, priority, metadata, created_at, updated_at)
            VALUES ('task-rej-1', 'Spec to Revise', 'triage', 'human', 'P1', ?, ?, ?)
            """,
            (
                json.dumps(
                    {
                        "triage_phase": "human_approval",
                        "awaiting_approval": True,
                        "specification": "Initial spec draft",
                    }
                ),
                now,
                now,
            ),
        )
        conn.commit()

    res = reject_task(
        "task-rej-1",
        TaskRejectRequest(
            feedback="Please remove unnecessary abstractions", actor="reviewer"
        ),
    )
    assert res["status"] == "triage"
    assert res["assignee"] == "zf-orchestrator"

    with sqlite3.connect(str(test_db)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM tasks WHERE id = 'task-rej-1'").fetchone()
        meta = json.loads(row["metadata"])
        assert meta["revision_count"] == 1
        assert meta["triage_phase"] == "elephant_drafting"
        assert meta.get("awaiting_approval") is None

        # Verify comment was posted
        comments = conn.execute(
            "SELECT * FROM task_comments WHERE task_id = 'task-rej-1'"
        ).fetchall()
        assert len(comments) == 1
        assert "Please remove unnecessary abstractions" in comments[0]["body"]


def test_reject_second_round_blocks_task(test_db: Path):
    """When revision_count reaches 2, task is permanently blocked for human intervention."""
    now = int(time.time())
    with sqlite3.connect(str(test_db)) as conn:
        conn.execute(
            """
            INSERT INTO tasks (id, title, status, assignee, priority, metadata, created_at, updated_at)
            VALUES ('task-rej-2', 'Spec Second Rejection', 'triage', 'human', 'P1', ?, ?, ?)
            """,
            (
                json.dumps(
                    {
                        "triage_phase": "human_approval",
                        "awaiting_approval": True,
                        "revision_count": 1,
                        "specification": "Second spec draft",
                    }
                ),
                now,
                now,
            ),
        )
        conn.commit()

    res = reject_task(
        "task-rej-2", TaskRejectRequest(feedback="Still too complex", actor="reviewer")
    )
    assert res["status"] == "blocked"
    assert res["assignee"] == "human"

    with sqlite3.connect(str(test_db)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM tasks WHERE id = 'task-rej-2'").fetchone()
        meta = json.loads(row["metadata"])
        assert meta["revision_count"] == 2
        assert meta.get("permanently_blocked") is True
        assert "Maximum spec revision rounds reached" in meta.get("blocked_reason", "")


def test_goldfish_prompt_generation(tmp_path: Path):
    """spawn_agent_worker generates contrarian spec audit prompt for zf-goldfish."""
    meta = json.dumps(
        {
            "specification": "### Microservice Interface\nExpose gRPC endpoint.",
            "revision_count": 1,
        }
    )
    with (
        patch("subprocess.Popen") as mock_popen,
        patch.dict(os.environ, {}, clear=False),
    ):
        os.environ.pop("ZEROFACTORY_SKIP_WORKER_SPAWN", None)
        mock_proc = MagicMock()
        mock_proc.pid = 9999
        mock_proc.poll.return_value = None
        mock_popen.return_value = mock_proc

        pid, sess = spawn_agent_worker(
            task_id="task-gold-p",
            title="gRPC Gateway",
            description="Build gateway",
            priority="P1",
            assignee="zf-goldfish",
            workspace_path=str(tmp_path),
            branch_name="main",
            board_slug="test-board",
            metadata=meta,
        )
        assert mock_popen.called
        cmd = mock_popen.call_args[0][0]
        prompt = cmd[-1]
        assert "Spec Auditor (zf-goldfish)" in prompt
        assert "Expose gRPC endpoint" in prompt
        assert "Ponytail 7-Rung Ladder of Laziness" in prompt
        assert "SPEC AUDIT: APPROVED" in prompt
        assert "SPEC AUDIT: REVISION REQUESTED" in prompt


def test_triage_task_grill_mode(test_db: Path):
    """Triggering triage with mode='grill' sets up Grill triage without egm or elephant_drafting."""
    now = int(time.time())
    with sqlite3.connect(str(test_db)) as conn:
        conn.execute(
            """
            INSERT INTO tasks (id, title, status, assignee, priority, metadata, created_at, updated_at)
            VALUES ('task-grill-1', 'Small Fix', 'triage', 'human', 'P2', '{}', ?, ?)
            """,
            (now, now),
        )
        conn.commit()

    res = triage_task("task-grill-1", TaskTriageRequest(mode="grill"))
    assert res["ok"] is True
    assert res["mode"] == "grill"
    assert res["status"] == "triage"
    assert res["assignee"] == "zf-orchestrator"

    with sqlite3.connect(str(test_db)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM tasks WHERE id = 'task-grill-1'").fetchone()
        meta = json.loads(row["metadata"])
        assert meta.get("egm") is False
        assert "triage_phase" not in meta

    with patch.object(
        dispatcher, "spawn_agent_worker", return_value=(888, "sess-grill")
    ):
        run_res = run_dispatch_cycle(db_path=test_db)
        assert run_res.get("ok")

    with sqlite3.connect(str(test_db)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM tasks WHERE id = 'task-grill-1'").fetchone()
        assert row["status"] == "running"
        assert row["assignee"] == "zf-orchestrator"
        meta = json.loads(row["metadata"])
        assert meta.get("egm") is False
        assert "triage_phase" not in meta


def test_triage_task_egm_mode(test_db: Path):
    """Triggering triage with mode='egm' sets up Sequential EGM with elephant_drafting phase."""
    now = int(time.time())
    with sqlite3.connect(str(test_db)) as conn:
        conn.execute(
            """
            INSERT INTO tasks (id, title, status, assignee, priority, metadata, created_at, updated_at)
            VALUES ('task-egm-mode-1', 'Epic Initiative', 'triage', 'human', 'P1', '{}', ?, ?)
            """,
            (now, now),
        )
        conn.commit()

    res = triage_task("task-egm-mode-1", TaskTriageRequest(mode="egm"))
    assert res["ok"] is True
    assert res["mode"] == "egm"
    assert res["status"] == "triage"
    assert res["assignee"] == "zf-orchestrator"

    with sqlite3.connect(str(test_db)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM tasks WHERE id = 'task-egm-mode-1'"
        ).fetchone()
        meta = json.loads(row["metadata"])
        assert meta.get("egm") is True
        assert meta.get("triage_phase") == "elephant_drafting"

    with patch.object(dispatcher, "spawn_agent_worker", return_value=(777, "sess-egm")):
        run_res = run_dispatch_cycle(db_path=test_db)
        assert run_res.get("ok")

    with sqlite3.connect(str(test_db)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM tasks WHERE id = 'task-egm-mode-1'"
        ).fetchone()
        assert row["status"] == "running"
        assert row["assignee"] == "zf-orchestrator"
        meta = json.loads(row["metadata"])
        assert meta.get("egm") is True
        assert meta.get("triage_phase") == "elephant_drafting"


def test_triage_task_auto_egm_and_mode_switching(test_db: Path):
    """POST /tasks/{id}/triage supports auto-egm/auto_egm, clears stale audit/spec, and rejects invalid modes."""
    from fastapi import HTTPException

    now = int(time.time())
    with sqlite3.connect(str(test_db)) as conn:
        conn.execute(
            """
            INSERT INTO tasks (id, title, status, assignee, priority, metadata, created_at, updated_at)
            VALUES ('task-aegm-1', 'Auto EGM Card', 'triage', 'human', 'P2', ?, ?, ?)
            """,
            (
                json.dumps(
                    {
                        "specification": "old spec",
                        "awaiting_approval": True,
                        "goldfish_audit": {
                            "verdict": "revision_requested",
                            "has_blockers": True,
                        },
                    }
                ),
                now,
                now,
            ),
        )
        conn.commit()

    res = triage_task("task-aegm-1", TaskTriageRequest(mode="auto-egm"))
    assert res["ok"] is True
    assert res["mode"] == "auto_egm"
    assert res["assignee"] == "zf-orchestrator"

    with sqlite3.connect(str(test_db)) as conn:
        conn.row_factory = sqlite3.Row
        meta = json.loads(
            conn.execute(
                "SELECT metadata FROM tasks WHERE id = 'task-aegm-1'"
            ).fetchone()["metadata"]
        )
        assert meta["egm"] is True
        assert meta["auto_egm"] is True
        assert meta["triage_phase"] == "elephant_drafting"
        assert "specification" not in meta
        assert "awaiting_approval" not in meta
        assert "goldfish_audit" not in meta

    # Switching back to grill clears auto_egm
    res_grill = triage_task("task-aegm-1", TaskTriageRequest(mode="grill"))
    assert res_grill["mode"] == "grill"
    with sqlite3.connect(str(test_db)) as conn:
        meta = json.loads(
            conn.execute(
                "SELECT metadata FROM tasks WHERE id = 'task-aegm-1'"
            ).fetchone()[0]
        )
        assert meta["egm"] is False
        assert "auto_egm" not in meta

    # Unknown mode returns HTTP 400
    with pytest.raises(HTTPException) as exc_info:
        triage_task("task-aegm-1", TaskTriageRequest(mode="invalid-mode"))
    assert exc_info.value.status_code == 400


def test_creation_time_board_auto_egm_routing_wip_cap_and_exclusions(test_db: Path):
    """Board auto_egm_enabled routes new non-external triage tasks at creation time up to WIP cap 2."""
    from dashboard.models import TaskCreate, TaskMove
    from dashboard.routes.tasks import create_task, move_task

    now = int(time.time())
    with sqlite3.connect(str(test_db)) as conn:
        conn.execute(
            "INSERT INTO boards (slug, description, auto_egm_enabled, created_at, updated_at) VALUES ('b-auto', 'desc', 1, ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO board_repositories (board_slug, repo_alias, git_url, target_branch, created_at, updated_at) "
            "VALUES ('b-auto', 'main', 'https://github.com/org/b-auto.git', 'main', ?, ?)",
            (now, now),
        )
        # Legacy parked task must stay untouched
        conn.execute(
            "INSERT INTO tasks (id, board_slug, title, status, assignee, priority, metadata, created_at, updated_at) "
            "VALUES ('legacy-t1', 'b-auto', 'Legacy Parked', 'triage', 'human', 'P2', '{}', ?, ?)",
            (now - 500, now - 500),
        )
        conn.commit()

    # External issue is excluded from board-wide Auto EGM
    ext_res = create_task(
        TaskCreate(
            title="External Issue",
            board_slug="b-auto",
            status="triage",
            metadata={"source": "github_issue", "external_unverified": True},
        )
    )
    with sqlite3.connect(str(test_db)) as conn:
        conn.row_factory = sqlite3.Row
        r = conn.execute(
            "SELECT status, assignee, metadata FROM tasks WHERE id = ?",
            (ext_res["id"],),
        ).fetchone()
        assert r["assignee"] == "human"
        assert "auto_egm" not in json.loads(r["metadata"])

    # First two operator triage tasks route straight into Auto EGM
    r1 = create_task(
        TaskCreate(title="Feature 1", board_slug="b-auto", status="triage")
    )
    r2 = create_task(
        TaskCreate(title="Feature 2", board_slug="b-auto", status="triage")
    )
    assert r1.get("auto_egm_routed") is True
    assert r2.get("auto_egm_routed") is True

    # Third hits EGM WIP cap (2) and stays parked in Human: triage with flag
    r3 = create_task(
        TaskCreate(title="Feature 3", board_slug="b-auto", status="triage")
    )
    assert r3.get("auto_egm_wip_capped") is True
    assert not r3.get("auto_egm_routed")

    with sqlite3.connect(str(test_db)) as conn:
        conn.row_factory = sqlite3.Row
        row1 = conn.execute(
            "SELECT status, assignee, metadata FROM tasks WHERE id = ?", (r1["id"],)
        ).fetchone()
        assert row1["status"] == "triage"
        assert row1["assignee"] == "zf-orchestrator"
        meta1 = json.loads(row1["metadata"])
        assert meta1["auto_egm"] is True
        assert meta1["triage_phase"] == "elephant_drafting"
        assert meta1["source"] == "operator"

        row3 = conn.execute(
            "SELECT status, assignee, metadata FROM tasks WHERE id = ?", (r3["id"],)
        ).fetchone()
        assert row3["assignee"] == "human"
        assert "auto_egm" not in json.loads(row3["metadata"])

        legacy = conn.execute(
            "SELECT assignee FROM tasks WHERE id = 'legacy-t1'"
        ).fetchone()
        assert legacy["assignee"] == "human"

    # Manual drag-back to Human: triage clears triage_phase and awaiting_approval
    move_task(
        r1["id"],
        TaskMove(status="triage", assignee="human", actor="user"),
    )
    with sqlite3.connect(str(test_db)) as conn:
        conn.row_factory = sqlite3.Row
        r1_after = conn.execute(
            "SELECT status, assignee, metadata FROM tasks WHERE id = ?", (r1["id"],)
        ).fetchone()
        assert r1_after["status"] == "triage"
        assert r1_after["assignee"] == "human"
        m1_after = json.loads(r1_after["metadata"])
        assert "triage_phase" not in m1_after
        assert "awaiting_approval" not in m1_after


def test_step2b_triage_sort_precedence_and_default_quality_pin(test_db: Path):
    """Triage slot order is recovery > spec_audit > manual > auto_egm; auto_egm pins quality_mode to default and passes post-claim metadata."""
    now = int(time.time())
    with sqlite3.connect(str(test_db)) as conn:
        conn.execute(
            "INSERT INTO boards (slug, description, quality_mode, created_at, updated_at) VALUES ('b-thorough', '', 'thorough', ?, ?)",
            (now, now),
        )
        # Insert in reverse priority order to prove explicit triage-tier sort
        conn.execute(
            "INSERT INTO tasks (id, board_slug, title, status, assignee, priority, metadata, created_at, updated_at) "
            "VALUES ('t-auto', 'b-thorough', 'Auto EGM', 'triage', 'zf-orchestrator', 'P0', ?, ?, ?)",
            (
                json.dumps(
                    {"egm": True, "auto_egm": True, "triage_phase": "elephant_drafting"}
                ),
                now - 40,
                now - 40,
            ),
        )
        conn.execute(
            "INSERT INTO tasks (id, board_slug, title, status, assignee, priority, metadata, created_at, updated_at) "
            "VALUES ('t-manual', 'b-thorough', 'Manual EGM', 'triage', 'zf-orchestrator', 'P2', ?, ?, ?)",
            (json.dumps({"egm": True}), now - 30, now - 30),
        )
        conn.execute(
            "INSERT INTO tasks (id, board_slug, title, status, assignee, priority, metadata, created_at, updated_at) "
            "VALUES ('t-audit', 'b-thorough', 'Goldfish Audit', 'todo', 'zf-goldfish', 'P3', ?, ?, ?)",
            (
                json.dumps({"triage_phase": "goldfish_auditing", "auto_egm": True}),
                now - 20,
                now - 20,
            ),
        )
        conn.execute(
            "INSERT INTO tasks (id, board_slug, title, status, assignee, priority, metadata, created_at, updated_at) "
            "VALUES ('t-rec', 'b-thorough', 'Recovery', 'todo', 'zf-orchestrator', 'P3', ?, ?, ?)",
            (json.dumps({"triage_phase": "recovery"}), now - 10, now - 10),
        )
        conn.commit()

    spawned: list[tuple[str, str, str | None, str | None]] = []

    def fake_spawn(task_id, title, desc, prio, assignee, ws, branch, **kwargs):
        spawned.append(
            (task_id, assignee, kwargs.get("quality_mode"), kwargs.get("metadata"))
        )
        return (1234, f"sess-{task_id}")

    # 1. Recovery wins first
    with patch.object(dispatcher, "spawn_agent_worker", side_effect=fake_spawn):
        run_dispatch_cycle(db_path=test_db)
    assert spawned[-1][0] == "t-rec"
    assert spawned[-1][2] == "thorough"

    # Mark recovery done -> spec_audit wins next (and inherits default because auto_egm=True)
    with sqlite3.connect(str(test_db)) as conn:
        conn.execute("UPDATE tasks SET status = 'done' WHERE id = 't-rec'")
        conn.commit()
    with patch.object(dispatcher, "spawn_agent_worker", side_effect=fake_spawn):
        run_dispatch_cycle(db_path=test_db)
    assert spawned[-1][0] == "t-audit"
    assert spawned[-1][2] == "default"

    # Mark audit done -> manual wins over P0 auto_egm, and receives post-claim triage_phase in metadata
    with sqlite3.connect(str(test_db)) as conn:
        conn.execute("UPDATE tasks SET status = 'done' WHERE id = 't-audit'")
        conn.commit()
    with patch.object(dispatcher, "spawn_agent_worker", side_effect=fake_spawn):
        run_dispatch_cycle(db_path=test_db)
    assert spawned[-1][0] == "t-manual"
    assert spawned[-1][2] == "thorough"
    passed_meta = json.loads(spawned[-1][3] or "{}")
    assert passed_meta.get("triage_phase") == "elephant_drafting"

    # Mark manual done -> auto_egm runs last and pins quality_mode to default
    with sqlite3.connect(str(test_db)) as conn:
        conn.execute("UPDATE tasks SET status = 'done' WHERE id = 't-manual'")
        conn.commit()
    with patch.object(dispatcher, "spawn_agent_worker", side_effect=fake_spawn):
        run_dispatch_cycle(db_path=test_db)
    assert spawned[-1][0] == "t-auto"
    assert spawned[-1][2] == "default"


def test_reject_clears_goldfish_audit_and_preserves_auto_egm(test_db: Path):
    """Requesting revision clears stale goldfish_audit while preserving auto_egm and prior specification."""
    now = int(time.time())
    with sqlite3.connect(str(test_db)) as conn:
        conn.execute(
            """
            INSERT INTO tasks (id, title, status, assignee, priority, metadata, created_at, updated_at)
            VALUES ('t-rev-aegm', 'Rev Auto EGM', 'triage', 'human', 'P2', ?, ?, ?)
            """,
            (
                json.dumps(
                    {
                        "egm": True,
                        "auto_egm": True,
                        "triage_phase": "human_approval",
                        "awaiting_approval": True,
                        "specification": "## Assumptions & Reversible Defaults\n- Use SQLite",
                        "goldfish_audit": {
                            "verdict": "revision_requested",
                            "has_blockers": True,
                            "blocker_count": 1,
                        },
                    }
                ),
                now,
                now,
            ),
        )
        conn.commit()

    reject_task("t-rev-aegm", TaskRejectRequest(feedback="Tighten error handling"))
    with sqlite3.connect(str(test_db)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM tasks WHERE id = 't-rev-aegm'").fetchone()
        assert row["status"] == "triage"
        assert row["assignee"] == "zf-orchestrator"
        meta = json.loads(row["metadata"])
        assert meta["auto_egm"] is True
        assert meta["triage_phase"] == "elephant_drafting"
        assert "goldfish_audit" not in meta
        assert "Use SQLite" in meta["specification"]


def test_step3_excludes_zf_goldfish_from_pr_packaging(test_db: Path, monkeypatch):
    """Blocked zf-goldfish tasks are never picked up by Step-3 PR packaging."""
    monkeypatch.delenv("ZEROFACTORY_SKIP_GIT", raising=False)
    now = int(time.time())
    with sqlite3.connect(str(test_db)) as conn:
        conn.execute(
            "INSERT INTO tasks (id, title, status, assignee, priority, metadata, created_at, updated_at) "
            "VALUES ('t-gf-blocked', 'Goldfish Blocked', 'blocked', 'zf-goldfish', 'P2', ?, ?, ?)",
            (json.dumps({"triage_phase": "goldfish_auditing"}), now, now),
        )
        conn.commit()

    with patch("dispatcher.scheduler._package_and_open_pr") as mock_pkg:
        res = run_dispatch_cycle(db_path=test_db)
        assert res.get("ok")
        mock_pkg.assert_not_called()

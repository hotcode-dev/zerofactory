"""Regression tests for dispatcher reliability fixes:
1. Auto-merge omitting --delete-branch + local branch cleanup in _delete_remote_branch.
2. Session finalization across non-running transitions + state.db session_id backfill + stale ongoing sweep.
3. Pre-conflict review comment snapshotting + defense-in-depth approval superseding older AI comments.
4. Refreshed wall-clock timestamps after blocking packaging steps (e.g., slow precommit).
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from unittest.mock import MagicMock, patch

import dispatcher
from dispatcher.reaper import _mark_task_session_ended, reap_active_workers
from dispatcher.scheduler import _package_and_open_pr, _poll_pr_and_route_review
from dispatcher.state_machine import transition_task
from dispatcher.worktree import _delete_remote_branch


def _make_pr_poll_db(tmp_path: Path) -> sqlite3.Connection:
    db_file = tmp_path / "kanban.db"
    conn = sqlite3.connect(str(db_file))
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE boards (slug TEXT PRIMARY KEY, automerge INTEGER, quality_mode TEXT)"
    )
    conn.execute(
        """CREATE TABLE tasks (
            id TEXT PRIMARY KEY,
            title TEXT,
            description TEXT,
            assignee TEXT,
            status TEXT,
            board_slug TEXT,
            repo_alias TEXT,
            pr_url TEXT,
            tags TEXT,
            workspace_path TEXT,
            metadata TEXT,
            updated_at INTEGER,
            created_at INTEGER
        )"""
    )
    conn.execute(
        "CREATE TABLE board_repositories (board_slug TEXT, repo_alias TEXT, additional_reviewer_usernames TEXT, target_branch TEXT)"
    )
    conn.execute(
        "CREATE TABLE task_comments (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, author TEXT, body TEXT, created_at INTEGER)"
    )
    conn.execute(
        "CREATE TABLE task_activity (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, actor TEXT, action TEXT, details TEXT, created_at INTEGER)"
    )
    return conn


# --- Fix 1: local branch cleanup alongside remote delete ---


def test_delete_remote_branch_also_cleans_local_branch(tmp_path: Path):
    """_delete_remote_branch deletes origin branch and best-effort deletes local task branch."""
    repo = tmp_path / "repo"
    repo.mkdir()
    calls: list[list[str]] = []

    def fake_run(cmd, *args, **kwargs):
        calls.append(list(cmd))
        return MagicMock(returncode=0, stdout="", stderr="")

    with patch("dispatcher.worktree.subprocess.run", side_effect=fake_run):
        _delete_remote_branch("zf-abc-12345678", repo)

    assert ["git", "push", "origin", "--delete", "task/zf-abc-12345678"] in calls
    assert ["git", "branch", "-D", "task/zf-abc-12345678"] in calls


# --- Fix 2: session finalization, session_id backfill, stale ongoing sweep ---


def test_transition_task_finalizes_ongoing_sessions():
    """Leaving 'running' closes ongoing sessions: 'finished' for agent block/done, 'aborted' for human interrupt."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE tasks (
            id TEXT PRIMARY KEY,
            status TEXT,
            assignee TEXT,
            blocked_reason TEXT,
            worker_pid INTEGER,
            started_at INTEGER,
            metadata TEXT,
            updated_at INTEGER
        )"""
    )
    conn.execute(
        """CREATE TABLE task_activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id TEXT,
            actor TEXT,
            action TEXT,
            details TEXT,
            created_at INTEGER
        )"""
    )

    def _insert(tid: str, assignee: str) -> None:
        meta = {
            "worker_pid": 99999,
            "started_at": 1000,
            "sessions": [
                {
                    "session_id": None,
                    "agent": assignee,
                    "status": "ongoing",
                    "started_at": 1000,
                    "ended_at": None,
                    "pid": 99999,
                }
            ],
        }
        conn.execute(
            "INSERT INTO tasks VALUES (?, 'running', ?, NULL, 99999, 1000, ?, 1000)",
            (tid, assignee, json.dumps(meta)),
        )

    _insert("t-rev", "zf-reviewer")
    _insert("t-orch", "zf-orchestrator")
    _insert("t-human", "zf-builder")
    conn.commit()

    with patch.object(dispatcher, "resolve_profile_state_db", return_value=None):
        transition_task(
            conn, "t-rev", "blocked", blocked_reason="approved", actor="zf-reviewer"
        )
        transition_task(conn, "t-orch", "done", actor="zf-orchestrator")
        transition_task(
            conn, "t-human", "blocked", blocked_reason="manual pause", actor="user"
        )

    rev_meta = json.loads(
        conn.execute("SELECT metadata FROM tasks WHERE id='t-rev'").fetchone()[
            "metadata"
        ]
    )
    assert rev_meta["sessions"][0]["status"] == "finished"
    assert rev_meta["sessions"][0]["ended_at"] is not None
    assert "worker_pid" not in rev_meta

    orch_meta = json.loads(
        conn.execute("SELECT metadata FROM tasks WHERE id='t-orch'").fetchone()[
            "metadata"
        ]
    )
    assert orch_meta["sessions"][0]["status"] == "finished"
    assert orch_meta["sessions"][0]["ended_at"] is not None

    human_meta = json.loads(
        conn.execute("SELECT metadata FROM tasks WHERE id='t-human'").fetchone()[
            "metadata"
        ]
    )
    assert human_meta["sessions"][0]["status"] == "aborted"
    assert human_meta["sessions"][0]["ended_at"] is not None


def test_mark_task_session_ended_backfills_session_id_from_state_db(tmp_path: Path):
    """When session_id is None at finalization, it is resolved read-only from the profile's state.db."""
    state_db = tmp_path / "state.db"
    s_conn = sqlite3.connect(str(state_db))
    s_conn.execute(
        "CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT, cwd TEXT, started_at REAL)"
    )
    s_conn.execute(
        "INSERT INTO sessions VALUES ('local-abc123', NULL, '/ws/worktrees/zf-hdz-deadbeef/repo', 1005.0)"
    )
    s_conn.commit()
    s_conn.close()

    meta = {
        "sessions": [
            {
                "session_id": None,
                "agent": "zf-reviewer",
                "status": "ongoing",
                "started_at": 1000,
                "ended_at": None,
            }
        ]
    }
    with patch("dispatcher.resolve_profile_state_db", return_value=state_db):
        updated = _mark_task_session_ended(
            meta, now=1200, final_status="finished", task_id="zf-hdz-deadbeef"
        )

    assert updated["sessions"][0]["status"] == "finished"
    assert updated["sessions"][0]["ended_at"] == 1200
    assert updated["sessions"][0]["session_id"] == "local-abc123"


def test_reap_active_workers_sweeps_stale_ongoing_sessions_on_done_and_dead_blocked():
    """reap_active_workers closes stale ongoing sessions on done and dead-PID blocked tasks without changing status."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE tasks (
            id TEXT PRIMARY KEY,
            title TEXT,
            status TEXT,
            assignee TEXT,
            metadata TEXT,
            updated_at INTEGER,
            created_at INTEGER
        )"""
    )
    conn.execute(
        "CREATE TABLE task_activity (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, actor TEXT, action TEXT, details TEXT, created_at INTEGER)"
    )
    conn.execute(
        "CREATE TABLE task_comments (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, author TEXT, body TEXT, created_at INTEGER)"
    )

    done_meta = {
        "sessions": [
            {
                "session_id": None,
                "agent": "zf-reviewer",
                "status": "ongoing",
                "started_at": 100,
                "ended_at": None,
                "pid": 55555,
            }
        ]
    }
    dead_blocked_meta = {
        "worker_pid": 66666,
        "sessions": [
            {
                "session_id": None,
                "agent": "zf-builder",
                "status": "ongoing",
                "started_at": 100,
                "ended_at": None,
                "pid": 66666,
            }
        ],
    }
    live_blocked_meta = {
        "worker_pid": 77777,
        "sessions": [
            {
                "session_id": None,
                "agent": "zf-reviewer",
                "status": "ongoing",
                "started_at": 100,
                "ended_at": None,
                "pid": 77777,
            }
        ],
    }
    conn.execute(
        "INSERT INTO tasks VALUES ('t-done', 'Done', 'done', 'human', ?, 200, 100)",
        (json.dumps(done_meta),),
    )
    conn.execute(
        "INSERT INTO tasks VALUES ('t-dead-blk', 'Dead Blocked', 'blocked', 'human', ?, 200, 100)",
        (json.dumps(dead_blocked_meta),),
    )
    conn.execute(
        "INSERT INTO tasks VALUES ('t-live-blk', 'Live Blocked', 'blocked', 'zf-reviewer', ?, 200, 100)",
        (json.dumps(live_blocked_meta),),
    )
    conn.commit()

    def fake_alive(pid: int) -> bool:
        return pid == 77777

    with (
        patch.object(dispatcher, "is_pid_alive", side_effect=fake_alive),
        patch.object(dispatcher, "resolve_profile_state_db", return_value=None),
    ):
        reap_active_workers(conn.cursor(), now=500)
        conn.commit()

    r_done = conn.execute(
        "SELECT status, assignee, metadata FROM tasks WHERE id='t-done'"
    ).fetchone()
    assert r_done["status"] == "done"
    assert json.loads(r_done["metadata"])["sessions"][0]["status"] == "finished"
    assert json.loads(r_done["metadata"])["sessions"][0]["ended_at"] == 500

    r_dead = conn.execute(
        "SELECT status, assignee, metadata FROM tasks WHERE id='t-dead-blk'"
    ).fetchone()
    assert r_dead["status"] == "blocked"
    assert r_dead["assignee"] == "human"
    m_dead = json.loads(r_dead["metadata"])
    assert m_dead["sessions"][0]["status"] == "finished"
    assert "worker_pid" not in m_dead

    r_live = conn.execute(
        "SELECT status, metadata FROM tasks WHERE id='t-live-blk'"
    ).fetchone()
    assert json.loads(r_live["metadata"])["sessions"][0]["status"] == "ongoing"


# --- Fix 3: conflict stale-comment replay prevention ---


def test_pr_conflict_marks_existing_review_comments_processed(tmp_path: Path):
    """CONFLICTING fast-path snapshots existing review comment IDs before routing to builder."""
    conn = _make_pr_poll_db(tmp_path)
    conn.execute("INSERT INTO boards VALUES ('b1', 1, 'default')")
    conn.execute("INSERT INTO board_repositories VALUES ('b1', 'r1', '[]', 'main')")
    conn.execute(
        """INSERT INTO tasks VALUES (
            't-conf', 'Refactor', 'desc', 'zf-reviewer', 'blocked', 'b1', 'r1',
            'https://github.com/org/repo/pull/125', '[]', '/tmp/ws',
            '{"blocked_reason_type": "changes-requested"}', 1000, 900
        )"""
    )
    conn.commit()

    row = conn.execute("SELECT * FROM tasks WHERE id='t-conf'").fetchone()
    fake_pr_view = {
        "state": "OPEN",
        "reviewDecision": "",
        "url": "https://github.com/org/repo/pull/125",
        "mergeable": "CONFLICTING",
        "headRefOid": "aaa111",
    }
    pre_conflict_comments = [
        {
            "comment_id": "review_501",
            "type": "review_summary",
            "author": "ntsd",
            "state": "COMMENTED",
            "body": "[AI:zf-reviewer] [Reviewer Feedback] Round 1: Changes requested — merge conflict",
            "created_at": "2026-12-30T21:24:03Z",
        }
    ]

    with (
        patch(
            "dispatcher.scheduler.subprocess.run",
            return_value=MagicMock(
                returncode=0, stdout=json.dumps(fake_pr_view), stderr=""
            ),
        ),
        patch.object(
            dispatcher, "fetch_pr_review_comments", return_value=pre_conflict_comments
        ),
        patch.object(dispatcher, "_handle_pr_conflict_from_github") as mock_conflict,
    ):
        handled = _poll_pr_and_route_review(
            conn=conn,
            cursor=conn.cursor(),
            row=row,
            meta={"blocked_reason_type": "changes-requested"},
            workspace_path="/tmp/ws",
            repo_path=tmp_path,
            board_slug="b1",
            tenant=None,
            now=2000,
        )

    assert handled is True
    mock_conflict.assert_called_once()
    saved_meta = json.loads(
        conn.execute("SELECT metadata FROM tasks WHERE id='t-conf'").fetchone()[
            "metadata"
        ]
    )
    assert "review_501" in saved_meta["processed_review_comment_ids"]


def test_newer_ai_approval_supersedes_stale_ai_comment_but_not_human_comment(
    tmp_path: Path,
):
    """Defense in depth: newer [AI:zf-reviewer] approval overrides an older stale AI critique, never a human comment."""
    conn = _make_pr_poll_db(tmp_path)
    conn.execute("INSERT INTO boards VALUES ('b1', 1, 'default')")
    conn.execute("INSERT INTO board_repositories VALUES ('b1', 'r1', '[]', 'main')")

    # Case A: older AI conflict critique + newer AI approval + blocked_reason_type='approved' -> automerge succeeds
    conn.execute(
        """INSERT INTO tasks VALUES (
            't-ai-sup', 'Refactor', 'desc', 'zf-reviewer', 'blocked', 'b1', 'r1',
            'https://github.com/org/repo/pull/125', '[]', '/tmp/ws',
            '{"blocked_reason_type": "approved", "sessions": [{"agent": "zf-reviewer", "status": "ongoing", "started_at": 1500, "ended_at": null}]}',
            1000, 900
        )"""
    )
    # Case B: older HUMAN critique + newer AI approval -> human critique still routes back to builder
    conn.execute(
        """INSERT INTO tasks VALUES (
            't-human-crit', 'Refactor', 'desc', 'zf-reviewer', 'blocked', 'b1', 'r1',
            'https://github.com/org/repo/pull/126', '[]', '/tmp/ws',
            '{"blocked_reason_type": "approved"}', 1000, 900
        )"""
    )
    conn.commit()

    fake_pr_view = {
        "state": "OPEN",
        "reviewDecision": "",
        "url": "https://github.com/org/repo/pull/125",
        "mergeable": "MERGEABLE",
        "headRefOid": "bbb222",
    }
    ai_comments = [
        {
            "comment_id": "review_501",
            "type": "review_summary",
            "author": "ntsd",
            "state": "COMMENTED",
            "body": "[AI:zf-reviewer] [Reviewer Feedback] Round 1: Changes requested — merge conflict",
            "created_at": "2026-12-30T21:24:03Z",
        },
        {
            "comment_id": "review_502",
            "type": "review_summary",
            "author": "ntsd",
            "state": "COMMENTED",
            "body": "[AI:zf-reviewer] [Reviewer Feedback] Round 1: Approved for human review.",
            "created_at": "2026-12-30T21:50:36Z",
        },
    ]

    row_a = conn.execute("SELECT * FROM tasks WHERE id='t-ai-sup'").fetchone()
    with (
        patch(
            "dispatcher.scheduler.subprocess.run",
            return_value=MagicMock(
                returncode=0, stdout=json.dumps(fake_pr_view), stderr=""
            ),
        ),
        patch.object(dispatcher, "fetch_pr_review_comments", return_value=ai_comments),
        patch.object(
            dispatcher,
            "attempt_pr_automerge",
            return_value=(True, "Squash merged successfully"),
        ),
        patch.object(dispatcher, "stop_task_worker"),
        patch.object(dispatcher, "_remove_worktree"),
        patch.object(dispatcher, "_delete_remote_branch"),
        patch.object(dispatcher, "resolve_profile_state_db", return_value=None),
    ):
        _poll_pr_and_route_review(
            conn=conn,
            cursor=conn.cursor(),
            row=row_a,
            meta=json.loads(row_a["metadata"]),
            workspace_path="/tmp/ws",
            repo_path=tmp_path,
            board_slug="b1",
            tenant=None,
            now=2000,
        )

    res_a = conn.execute(
        "SELECT status, metadata FROM tasks WHERE id='t-ai-sup'"
    ).fetchone()
    assert res_a["status"] == "done"
    meta_a = json.loads(res_a["metadata"])
    assert meta_a["sessions"][0]["status"] == "finished"
    assert meta_a["sessions"][0]["ended_at"] == 2000

    human_comments = [
        {
            "comment_id": "review_601",
            "type": "review_summary",
            "author": "ntsd",
            "state": "COMMENTED",
            "body": "Please fix the null check in foo.ts before merging.",
            "created_at": "2026-12-30T21:24:03Z",
        },
        {
            "comment_id": "review_602",
            "type": "review_summary",
            "author": "ntsd",
            "state": "COMMENTED",
            "body": "[AI:zf-reviewer] [Reviewer Feedback] Round 1: Approved for human review.",
            "created_at": "2026-12-30T21:50:36Z",
        },
    ]
    row_b = conn.execute("SELECT * FROM tasks WHERE id='t-human-crit'").fetchone()
    with (
        patch(
            "dispatcher.scheduler.subprocess.run",
            return_value=MagicMock(
                returncode=0,
                stdout=json.dumps(
                    {**fake_pr_view, "url": "https://github.com/org/repo/pull/126"}
                ),
                stderr="",
            ),
        ),
        patch.object(
            dispatcher, "fetch_pr_review_comments", return_value=human_comments
        ),
        patch.object(dispatcher, "stop_task_worker"),
        patch.object(dispatcher, "_remove_worktree"),
        patch.object(dispatcher, "setup_worktree"),
    ):
        _poll_pr_and_route_review(
            conn=conn,
            cursor=conn.cursor(),
            row=row_b,
            meta=json.loads(row_b["metadata"]),
            workspace_path="/tmp/ws",
            repo_path=tmp_path,
            board_slug="b1",
            tenant=None,
            now=2000,
        )

    res_b = conn.execute(
        "SELECT status, assignee FROM tasks WHERE id='t-human-crit'"
    ).fetchone()
    assert res_b["status"] == "todo"
    assert res_b["assignee"] == "zf-builder"


# --- Fix 6: stale `now` timestamps refreshed after slow packaging steps ---


def test_package_and_open_pr_refreshes_timestamps_after_slow_precommit(tmp_path: Path):
    """pr_opened activity, updated_at, and finalized session ended_at reflect elapsed precommit duration."""
    conn = _make_pr_poll_db(tmp_path)
    conn.execute("INSERT INTO boards VALUES ('b1', 1, 'default')")
    conn.execute("INSERT INTO board_repositories VALUES ('b1', 'r1', '[]', 'main')")
    ws = tmp_path / "wt"
    ws.mkdir()
    init_meta = {
        "awaiting_pr": True,
        "sessions": [
            {
                "session_id": None,
                "agent": "zf-builder",
                "status": "ongoing",
                "started_at": 800,
                "ended_at": None,
            }
        ],
    }
    conn.execute(
        """INSERT INTO tasks VALUES (
            't-slow-pkg', 'Slow precommit task', 'desc', 'zf-builder', 'running', 'b1', 'r1',
            '', '[]', ?, ?, 950, 800
        )""",
        (str(ws), json.dumps(init_meta)),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM tasks WHERE id='t-slow-pkg'").fetchone()

    fake_clock = [100.0]

    def fake_monotonic() -> float:
        return fake_clock[0]

    def slow_precommit(*args, **kwargs):
        fake_clock[0] += 320.0
        return True, "ok", 0

    def fake_subproc(cmd, *args, **kwargs):
        if "status" in cmd and "--porcelain" in cmd:
            return MagicMock(returncode=0, stdout="", stderr="")
        if "fetch" in cmd or "merge" in cmd or "push" in cmd or "rev-parse" in cmd:
            return MagicMock(returncode=0, stdout="", stderr="")
        if "pr" in cmd and "view" in cmd:
            return MagicMock(
                returncode=0,
                stdout=json.dumps({"url": "https://github.com/org/repo/pull/200"}),
                stderr="",
            )
        return MagicMock(returncode=0, stdout="", stderr="")

    with (
        patch("dispatcher.scheduler.time.monotonic", side_effect=fake_monotonic),
        patch.object(dispatcher, "clean_stale_git_locks"),
        patch.object(dispatcher, "get_git_dir", return_value=None),
        patch.object(dispatcher, "get_unmerged_status_files", return_value=[]),
        patch.object(
            dispatcher, "check_unresolved_conflicts_safe", return_value=(True, [], "")
        ),
        patch.object(
            dispatcher, "run_deterministic_precommit", side_effect=slow_precommit
        ),
        patch.object(
            dispatcher, "run_deterministic_slop_gate", return_value=(True, "", 0)
        ),
        patch("dispatcher.scheduler.subprocess.run", side_effect=fake_subproc),
        patch.object(dispatcher, "stop_task_worker"),
        patch.object(dispatcher, "_remove_worktree"),
        patch.object(dispatcher, "setup_worktree"),
        patch.object(dispatcher, "resolve_profile_state_db", return_value=None),
    ):
        ok = _package_and_open_pr(
            conn=conn,
            cursor=conn.cursor(),
            row=row,
            meta=dict(init_meta),
            workspace_path=str(ws),
            repo_path=tmp_path,
            board_slug="b1",
            tenant=None,
            now=1000,
        )

    assert ok is True
    task_row = conn.execute(
        "SELECT updated_at, metadata FROM tasks WHERE id='t-slow-pkg'"
    ).fetchone()
    assert task_row["updated_at"] == 1320
    final_meta = json.loads(task_row["metadata"])
    assert final_meta["sessions"][0]["status"] == "finished"
    assert final_meta["sessions"][0]["ended_at"] == 1320

    act = conn.execute(
        "SELECT created_at FROM task_activity WHERE task_id='t-slow-pkg' AND action='pr_opened'"
    ).fetchone()
    assert act is not None
    assert act["created_at"] == 1320

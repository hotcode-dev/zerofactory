"""Zero Factory Dashboard — Agent Telemetry and Sessions Routes (/agents, /sessions)."""

from __future__ import annotations

import logging
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

_PLUGIN_ROOT = str(Path(__file__).resolve().parent.parent.parent)
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)
_DASHBOARD_ROOT = str(Path(__file__).resolve().parent.parent)
if _DASHBOARD_ROOT not in sys.path:
    sys.path.insert(0, _DASHBOARD_ROOT)

from fastapi import APIRouter

try:
    from ...paths import AGENT_ROLES  # type: ignore
except (ImportError, ValueError):
    from paths import AGENT_ROLES  # type: ignore

try:
    from ..db import get_db_conn, init_db
    from ..session_service import (
        AGENT_ICONS,
        AGENT_LABELS,
        _resolve_profile_state_db_dyn,
        collect_agent_activity_telemetry,
    )
    from ..session_service import (
        list_all_sessions as _list_all_sessions,
    )
except (ImportError, ValueError):
    from db import get_db_conn, init_db  # type: ignore
    from session_service import (  # type: ignore
        AGENT_ICONS,
        AGENT_LABELS,
        _resolve_profile_state_db_dyn,
        collect_agent_activity_telemetry,
    )
    from session_service import (
        list_all_sessions as _list_all_sessions,
    )

_log = logging.getLogger(__name__)

router = APIRouter()


@router.get("/sessions")
def list_all_sessions(
    role: str | None = None,
    status: str | None = None,
    board_slug: str | None = None,
    limit: int = 15,
    offset: int = 0,
):
    """List recent and active AI agent sessions across all Zero Factory specialist profiles."""
    return _list_all_sessions(
        role=role, status=status, board_slug=board_slug, limit=limit, offset=offset
    )


@router.get("/agents")
def get_agents_status(board_slug: str | None = None):
    """Retrieve real-time status and telemetry for Zero Factory specialist agents."""
    init_db()
    profiles = list(AGENT_ROLES)
    role_descriptions = {
        "zf-orchestrator": "Backlog planning, triage, workflow coordination & improvement scans",
        "zf-builder": "Autonomous code implementation, bug fixing, test writing & pull requests",
        "zf-reviewer": "Automated pull request review, edge case verification & test suite execution",
        "zf-goldfish": "Adversarial spec audit, acceptance criteria & Ponytail ladder validation",
    }

    telemetry_by_prof = {}
    since_ts = int(time.time()) - 86400
    with get_db_conn() as conn:
        cursor = conn.cursor()
        for prof in profiles:
            telemetry_by_prof[prof] = collect_agent_activity_telemetry(
                cursor, prof, board_slug=board_slug, since_ts=since_ts
            )

    agents_data = []
    for prof in profiles:
        active_sess = None
        total_sessions = 0
        total_tool_calls = 0
        last_active_at = None

        sdb = _resolve_profile_state_db_dyn(prof)
        if sdb and sdb.exists():
            try:
                conn = sqlite3.connect(
                    f"file:{sdb.resolve()}?mode=ro", uri=True, timeout=2.0
                )
                conn.row_factory = sqlite3.Row
                with closing(conn):
                    cur = conn.cursor()
                    rows = cur.execute("""
                        SELECT id, model, started_at, ended_at, last_activity_at, last_activity_description,
                               message_count, tool_call_count, cwd, title
                        FROM sessions
                        ORDER BY started_at DESC
                        LIMIT 100
                    """).fetchall()

                    total_sessions = len(rows)
                    for r in rows:
                        total_tool_calls += r["tool_call_count"] or 0
                        act_ts = r["last_activity_at"] or r["started_at"]
                        if act_ts and (
                            last_active_at is None or act_ts > last_active_at
                        ):
                            last_active_at = act_ts

                        ended = r["ended_at"]
                        is_ongoing = (
                            ended is None
                            and (
                                time.time()
                                - (r["last_activity_at"] or r["started_at"] or 0)
                            )
                            < 300
                        )
                        if is_ongoing and active_sess is None:
                            started = r["started_at"]
                            duration = (
                                max(0, int(time.time() - started)) if started else None
                            )
                            active_sess = {
                                "session_id": str(r["id"]),
                                "model": r["model"],
                                "started_at": started,
                                "duration_seconds": duration,
                                "message_count": r["message_count"] or 0,
                                "tool_calls_count": r["tool_call_count"] or 0,
                                "title": r["title"],
                                "last_action": r["last_activity_description"]
                                or "Active",
                                "cwd": r["cwd"],
                            }
            except Exception as e:
                _log.debug("Error checking agent status for %s: %s", prof, e)

        telem = telemetry_by_prof.get(prof, {})
        current_task = telem.get("current_task")
        session_progress = telem.get("session_progress")
        last_activity = telem.get("last_activity")
        actions_today = telem.get("actions_today", 0)
        is_stuck = bool(telem.get("is_stuck"))

        if is_stuck:
            status = "stuck"
        elif (telem.get("status") == "active") or (active_sess is not None):
            status = "active"
        else:
            status = "idle"
        is_active = status in ("active", "stuck")

        agents_data.append(
            {
                "id": prof,
                "name": prof,
                "label": AGENT_LABELS.get(prof, prof.replace("zf-", "").capitalize()),
                "icon": AGENT_ICONS.get(prof, "🤖"),
                "description": role_descriptions.get(prof, ""),
                "status": status,
                "is_active": is_active,
                "is_stuck": is_stuck,
                "active_session": active_sess,
                "current_task": current_task,
                "session_progress": session_progress,
                "last_activity": last_activity,
                "actions_today": actions_today,
                "stats": {
                    "total_sessions": total_sessions,
                    "total_tool_calls": total_tool_calls,
                    "last_active_at": last_active_at,
                    "actions_today": actions_today,
                },
            }
        )

    return {"ok": True, "agents": agents_data}


@router.post("/sessions/{session_id}/stop")
def stop_session(session_id: str):
    """Stop an active AI session by session_id, terminating its process and updating state."""
    init_db()
    now = int(time.time())

    # Check if session is associated with a task in the tasks table
    with get_db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id FROM tasks WHERE metadata LIKE ?", (f"%{session_id}%",)
        )
        row = cursor.fetchone()
        if row:
            task_id = str(row[0])
            from .tasks import stop_task_session

            return stop_task_session(task_id=task_id)

    # Standalone session fallback: mark ended in profile state.db
    stopped_in_db = False
    for prof in AGENT_ROLES:
        sdb = _resolve_profile_state_db_dyn(prof)
        if sdb and sdb.exists():
            try:
                with sqlite3.connect(str(sdb.resolve()), timeout=2.0) as pconn:
                    pcur = pconn.cursor()
                    pcur.execute(
                        "UPDATE sessions SET ended_at = ? WHERE id = ? AND ended_at IS NULL",
                        (now, session_id),
                    )
                    if pcur.rowcount > 0:
                        stopped_in_db = True
                        pconn.commit()
            except Exception as e:
                _log.debug("Failed updating state.db for profile %s: %s", prof, e)

    return {
        "ok": True,
        "stopped": True,
        "session_id": session_id,
        "message": f"Session {session_id} marked as ended."
        if stopped_in_db
        else f"Session {session_id} stopped.",
    }

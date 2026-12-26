"""Zero Factory Dashboard — Metrics, Stats, and Activities Routes (/stats, /activities)."""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path
from typing import Any

_PLUGIN_ROOT = str(Path(__file__).resolve().parent.parent.parent)
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)
_DASHBOARD_ROOT = str(Path(__file__).resolve().parent.parent)
if _DASHBOARD_ROOT not in sys.path:
    sys.path.insert(0, _DASHBOARD_ROOT)

from fastapi import APIRouter, Query

try:
    from ...paths import AGENT_ROLES  # type: ignore
except (ImportError, ValueError):
    from paths import AGENT_ROLES  # type: ignore

try:
    from ..db import get_db_conn, init_db
    from ..models import ACTIVITY_ACTORS
    from ..session_service import collect_agent_activity_telemetry
except (ImportError, ValueError):
    from db import get_db_conn, init_db  # type: ignore
    from models import ACTIVITY_ACTORS  # type: ignore
    from session_service import collect_agent_activity_telemetry  # type: ignore

_log = logging.getLogger(__name__)

router = APIRouter()


@router.get("/stats")
def get_stats(board: str | None = None):
    """Get board metrics and task distribution."""
    init_db()
    with get_db_conn() as conn:
        cursor = conn.cursor()
        base_filter = " WHERE 1=1"
        params: list[Any] = []
        if board and board != "all":
            base_filter += " AND board_slug = ?"
            params.append(board)
        else:
            try:
                cursor.execute("SELECT enabled FROM boards LIMIT 1")
                base_filter += (
                    " AND (board_slug IS NULL OR board_slug NOT IN ("
                    "SELECT slug FROM boards WHERE COALESCE(enabled, 1) = 0))"
                )
            except Exception:
                pass

        # Status breakdown
        cursor.execute(
            f"SELECT status, COUNT(*) as count FROM tasks{base_filter} GROUP BY status",
            params,
        )
        status_counts = {r["status"]: r["count"] for r in cursor.fetchall()}

        # Priority breakdown
        cursor.execute(
            f"SELECT priority, COUNT(*) as count FROM tasks{base_filter} GROUP BY priority",
            params,
        )
        priority_counts = {r["priority"]: r["count"] for r in cursor.fetchall()}

        # Assignee breakdown
        cursor.execute(
            f"SELECT assignee, COUNT(*) as count FROM tasks{base_filter} GROUP BY assignee",
            params,
        )
        assignee_counts = {r["assignee"]: r["count"] for r in cursor.fetchall()}

        # Total tasks
        cursor.execute(f"SELECT COUNT(*) as count FROM tasks{base_filter}", params)
        total_tasks = cursor.fetchone()["count"]

        # Active worktrees count
        cursor.execute(
            f"SELECT COUNT(*) as count FROM tasks{base_filter} AND workspace_path IS NOT NULL AND status IN ('running')",
            params,
        )
        active_worktrees = cursor.fetchone()["count"]

        # Pull requests count
        cursor.execute(
            f"SELECT COUNT(*) as count FROM tasks{base_filter} AND pr_url IS NOT NULL AND pr_url != ''",
            params,
        )
        pr_count = cursor.fetchone()["count"]

        return {
            "ok": True,
            "total": total_tasks,
            "columns": {
                "triage": status_counts.get("triage", 0),
                "todo": status_counts.get("todo", 0),
                "running": status_counts.get("running", 0),
                "blocked": status_counts.get("blocked", 0),
                "done": status_counts.get("done", 0),
            },
            "priorities": priority_counts,
            "assignees": assignee_counts,
            "active_worktrees": active_worktrees,
            "pr_count": pr_count,
        }


@router.get("/activities")
def get_activities(
    limit: int = Query(15, ge=1, le=200),
    offset: int = Query(0, ge=0),
    actor: str | None = None,
    assignee: str | None = None,
    action: str | None = None,
    board_slug: str | None = None,
    search: str | None = None,
):
    try:
        init_db()
    except Exception:
        pass
    with get_db_conn() as conn:
        cursor = conn.cursor()

        where_clauses = ["1=1"]
        params: list[Any] = []

        known_actors = (*AGENT_ROLES, "dispatcher", "user")
        known_actor_placeholders = ", ".join("?" for _ in known_actors)

        if actor and actor != "all":
            if actor in known_actors:
                where_clauses.append("a.actor = ?")
                params.append(actor)
            elif actor == "other":
                where_clauses.append(f"(a.actor NOT IN ({known_actor_placeholders}))")
                params.extend(known_actors)
            else:
                where_clauses.append("a.actor = ?")
                params.append(actor)

        if assignee and assignee != "all":
            where_clauses.append("(t.assignee = ? OR a.actor = ?)")
            params.extend([assignee, assignee])

        if action and action != "all":
            where_clauses.append("a.action = ?")
            params.append(action)

        if board_slug and board_slug != "all":
            where_clauses.append("t.board_slug = ?")
            params.append(board_slug)

        if search and search.strip():
            term = f"%{search.strip()}%"
            where_clauses.append(
                "(a.details LIKE ? OR a.actor LIKE ? OR a.action LIKE ? OR t.title LIKE ? OR a.task_id LIKE ?)"
            )
            params.extend([term, term, term, term, term])

        where_str = " AND ".join(where_clauses)

        count_sql = f"""
            SELECT COUNT(*) as cnt
            FROM task_activity a
            LEFT JOIN tasks t ON a.task_id = t.id
            WHERE {where_str}
        """
        cursor.execute(count_sql, params)
        total_count = cursor.fetchone()["cnt"]

        query_sql = f"""
            SELECT 
                a.id,
                a.task_id,
                CASE
                    WHEN a.actor IN ({known_actor_placeholders}) THEN a.actor
                    ELSE 'other'
                END AS actor,
                a.action,
                a.details,
                a.created_at,
                t.title AS task_title,
                t.board_slug,
                t.status AS task_status,
                t.priority AS task_priority,
                t.assignee AS task_assignee
            FROM task_activity a
            LEFT JOIN tasks t ON a.task_id = t.id
            WHERE {where_str}
            ORDER BY a.created_at DESC, a.id DESC
            LIMIT ? OFFSET ?
        """
        try:
            actual_limit = int(
                getattr(limit, "default", limit) if hasattr(limit, "default") else limit
            )
        except Exception:
            actual_limit = 15
        try:
            actual_offset = int(
                getattr(offset, "default", offset)
                if hasattr(offset, "default")
                else offset
            )
        except Exception:
            actual_offset = 0

        query_params = list(known_actors) + list(params) + [actual_limit, actual_offset]
        cursor.execute(query_sql, query_params)
        activities = [dict(r) for r in cursor.fetchall()]

        cursor.execute(
            "SELECT DISTINCT action FROM task_activity WHERE action != '' ORDER BY action ASC"
        )
        actions = [r["action"] for r in cursor.fetchall()]

        cursor.execute(
            "SELECT DISTINCT board_slug FROM tasks WHERE board_slug != '' ORDER BY board_slug ASC"
        )
        boards = [r["board_slug"] for r in cursor.fetchall()]

        cursor.execute(
            "SELECT DISTINCT assignee FROM tasks WHERE assignee != '' AND assignee != 'unassigned' ORDER BY assignee ASC"
        )
        assignees = [r["assignee"] for r in cursor.fetchall()]

        known_agents = [
            (
                "zf-orchestrator",
                "Orchestrator",
                "Decomposes goals, designs architecture, coordinates board",
            ),
            (
                "zf-builder",
                "Builder",
                "Executes tasks, tests code, creates PRs in Git worktrees",
            ),
            (
                "zf-reviewer",
                "Reviewer",
                "Performs thematic reviews (up to 3 rounds), approves or requests changes",
            ),
            (
                "zf-goldfish",
                "Spec Auditor",
                "Audits drafted specifications with zero context against Ponytail and acceptance criteria",
            ),
            (
                "dispatcher",
                "Dispatcher Engine",
                "Supervises process lifecycle, auto-unblocks and dispatches workers",
            ),
        ]

        now = int(time.time())
        one_day_ago = now - 86400

        agents_data = []
        for agent_id, agent_name, agent_role in known_agents:
            telem = collect_agent_activity_telemetry(
                cursor, agent_id, board_slug=board_slug, since_ts=one_day_ago
            )
            agents_data.append(
                {
                    "id": agent_id,
                    "name": agent_name,
                    "role": agent_role,
                    "status": telem["status"],
                    "current_task": telem["current_task"],
                    "session_progress": telem["session_progress"],
                    "last_activity": telem["last_activity"],
                    "actions_today": telem["actions_today"],
                }
            )

        stats_join = ""
        stats_where = " WHERE 1=1"
        stats_params: list[Any] = []
        if board_slug and board_slug != "all":
            stats_join = " LEFT JOIN tasks t ON a.task_id = t.id"
            stats_where += " AND t.board_slug = ?"
            stats_params.append(board_slug)

        cursor.execute(
            f"SELECT COUNT(*) as cnt FROM task_activity a{stats_join}{stats_where}",
            stats_params,
        )
        overall_total = cursor.fetchone()["cnt"]

        cursor.execute(
            f"SELECT COUNT(*) as cnt FROM task_activity a{stats_join}{stats_where} AND a.created_at >= ?",
            stats_params + [one_day_ago],
        )
        overall_today = cursor.fetchone()["cnt"]

        cursor.execute(
            f"SELECT a.action, COUNT(*) as cnt FROM task_activity a{stats_join}{stats_where} GROUP BY a.action ORDER BY cnt DESC",
            stats_params,
        )
        action_breakdown = {r["action"]: r["cnt"] for r in cursor.fetchall()}

        active_agents_count = sum(
            1
            for a in agents_data
            if a["status"] in ("active", "stuck") and a["id"] != "dispatcher"
        )

        return {
            "ok": True,
            "activities": activities,
            "total": total_count,
            "limit": limit,
            "offset": offset,
            "filter_options": {
                "actors": ACTIVITY_ACTORS,
                "actions": sorted(list(set(actions + ["scan"]))),
                "boards": boards,
                "assignees": sorted(list(set(assignees + list(AGENT_ROLES)))),
            },
            "agents": agents_data,
            "stats": {
                "total_activities": overall_total,
                "active_agents": active_agents_count,
                "actions_today": overall_today,
                "action_breakdown": action_breakdown,
            },
        }

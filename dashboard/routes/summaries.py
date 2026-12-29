"""Zero Factory Dashboard — Overview Summary & AI Session Analytics Routes (/summaries)."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Any

_PLUGIN_ROOT = str(Path(__file__).resolve().parent.parent.parent)
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)
_DASHBOARD_ROOT = str(Path(__file__).resolve().parent.parent)
if _DASHBOARD_ROOT not in sys.path:
    sys.path.insert(0, _DASHBOARD_ROOT)

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

try:
    from ..db import get_db_conn, init_db
    from ..models import TaskRequestFeatureRequest
    from ..summary_service import (
        create_session_analytics_task,
        filter_overview_report_for_board,
        generate_overview_summary,
        get_board_session_analytics_config,
        get_latest_analytics_improvements,
        get_latest_summary_report,
        get_overview_summary_config,
        get_session_analytics_config,
        is_session_analytics_running,
        list_active_session_analytics_tasks,
        list_summary_reports,
        record_session_analytics_report,
        run_session_analytics,
    )
    from .tasks import create_zerofactory_feature_request
except (ImportError, ValueError):
    from dashboard.db import get_db_conn, init_db  # type: ignore
    from dashboard.models import TaskRequestFeatureRequest  # type: ignore
    from dashboard.routes.tasks import create_zerofactory_feature_request  # type: ignore
    from dashboard.summary_service import (  # type: ignore
        create_session_analytics_task,
        filter_overview_report_for_board,
        generate_overview_summary,
        get_board_session_analytics_config,
        get_latest_analytics_improvements,
        get_latest_summary_report,
        get_overview_summary_config,
        get_session_analytics_config,
        is_session_analytics_running,
        list_active_session_analytics_tasks,
        list_summary_reports,
        record_session_analytics_report,
        run_session_analytics,
    )

_log = logging.getLogger(__name__)

router = APIRouter()


def _trigger_dispatch_nonblocking(reason: str) -> None:
    if os.environ.get("ZEROFACTORY_SKIP_DISPATCHER") or os.environ.get(
        "ZEROFACTORY_DISABLE_DISPATCHER"
    ):
        return
    try:
        from dispatcher import trigger_async_dispatch

        trigger_async_dispatch(reason=reason)
    except Exception:
        pass


class OverviewSummaryRunRequest(BaseModel):
    window_hours: int | None = Field(default=None, ge=1, le=168)


class SessionAnalyticsRunRequest(BaseModel):
    window_hours: int | None = Field(default=None, ge=1, le=168)
    board_slug: str | None = Field(default=None)
    force: bool = Field(default=True)
    inline: bool = Field(
        default=False,
        description="When True, run legacy inline single-call LLM analytics instead of queueing per-board zf-orchestrator task(s).",
    )


class SessionAnalyticsRecordRequest(BaseModel):
    board_slug: str | None = Field(default=None)
    task_id: str | None = Field(default=None)
    window_hours: int | None = Field(default=None, ge=1, le=168)
    headline: str = Field(default="")
    summary_markdown: str = Field(default="")
    findings: list[dict[str, Any]] = Field(default_factory=list)
    model: str | None = Field(default=None)
    actor: str = Field(default="zf-orchestrator")


@router.get("/summaries")
def get_summaries(
    kind: str = Query("all"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    board: str | None = None,
):
    """List persisted Overview Summary and AI Session Analytics reports."""
    init_db()
    with get_db_conn() as conn:
        cursor = conn.cursor()
        ov_cfg = get_overview_summary_config(cursor)
        sa_cfg = (
            get_board_session_analytics_config(board, cursor)
            if (board and board != "all")
            else get_session_analytics_config(cursor)
        )
        reports, total = list_summary_reports(
            conn, kind=kind, limit=limit, offset=offset
        )
        latest_ov = get_latest_summary_report(conn, "overview_summary")
        latest_sa = get_latest_summary_report(conn, "session_analytics")
        active_analytics_tasks = list_active_session_analytics_tasks(
            cursor, board_slug=board
        )

    if board and board != "all":
        latest_ov = filter_overview_report_for_board(latest_ov, board)
        projected = []
        for rep in reports:
            if rep.get("kind") == "overview_summary":
                projected.append(filter_overview_report_for_board(rep, board) or rep)
            else:
                payload = rep.get("payload") or {}
                rep_board = payload.get("board_slug") or payload.get("board_filter")
                if not rep_board or rep_board == "all" or rep_board == board:
                    projected.append(rep)
        reports = projected

    return {
        "ok": True,
        "reports": reports,
        "total": len(reports) if (board and board != "all") else total,
        "limit": limit,
        "offset": offset,
        "latest_overview": latest_ov,
        "latest_analytics": latest_sa,
        "overview_summary_enabled": ov_cfg["enabled"],
        "overview_summary_interval_hours": ov_cfg["interval_hours"],
        "session_analytics_enabled": sa_cfg["enabled"],
        "session_analytics_interval_hours": sa_cfg["interval_hours"],
        "session_analytics_running": is_session_analytics_running()
        or bool(active_analytics_tasks),
        "active_analytics_tasks": active_analytics_tasks,
    }


@router.get("/summaries/latest")
def get_latest_overview_summary(board: str | None = None):
    """Fetch the latest deterministic overview summary projected onto ``board`` for the Top Bar."""
    init_db()
    with get_db_conn() as conn:
        cursor = conn.cursor()
        ov_cfg = get_overview_summary_config(cursor)
        latest = get_latest_summary_report(conn, "overview_summary")
        if latest is None and ov_cfg["enabled"]:
            # Return a lightweight non-persisted deterministic preview so the Top Bar is immediately populated
            latest = generate_overview_summary(
                conn,
                window_hours=ov_cfg["interval_hours"],
                persist=False,
                record_run=False,
            )
        analytics_improvements = get_latest_analytics_improvements(conn, board=board)

    projected = filter_overview_report_for_board(latest, board) if latest else None
    return {
        "ok": True,
        "enabled": ov_cfg["enabled"],
        "interval_hours": ov_cfg["interval_hours"],
        "report": projected,
        "analytics_improvements": analytics_improvements,
    }


@router.post("/summaries/overview/run")
def run_overview_summary_now(req: OverviewSummaryRunRequest | None = None):
    """Trigger an immediate deterministic Overview Summary run (0 LLM tokens)."""
    init_db()
    hours = req.window_hours if req is not None else None
    report = generate_overview_summary(
        window_hours=hours, persist=True, record_run=True
    )
    return {
        "ok": True,
        "report": report,
        "message": report.get("headline") or "Overview summary generated",
    }


@router.post("/summaries/analytics/run")
def run_session_analytics_now(req: SessionAnalyticsRunRequest | None = None):
    """Queue per-board ``zf-orchestrator`` AI Session Analytics task(s) (or run inline when ``inline=True``)."""
    init_db()
    hours = req.window_hours if req is not None else None
    board_slug = req.board_slug if req is not None else None
    force = req.force if req is not None else True
    inline = bool(req.inline) if req is not None else False

    if inline:
        res = run_session_analytics(
            window_hours=hours,
            board_slug=board_slug,
            force=force,
            persist=True,
        )
        if not res.get("ok"):
            raise HTTPException(
                status_code=502,
                detail=res.get("error", "AI Session Analytics failed"),
            )
        return res

    # Task-based per-board execution (default): non-blocking, creates zf-orchestrator task(s)
    target_boards: list[str] = []
    if board_slug and board_slug != "all":
        target_boards = [board_slug]
    else:
        with get_db_conn() as conn:
            try:
                rows = conn.execute(
                    "SELECT slug FROM boards WHERE COALESCE(enabled, 1) != 0 ORDER BY slug ASC"
                ).fetchall()
            except Exception:
                rows = conn.execute(
                    "SELECT slug FROM boards ORDER BY slug ASC"
                ).fetchall()
            target_boards = [str(r[0]) for r in rows if r[0]]

    if not target_boards:
        return {
            "ok": True,
            "queued": False,
            "skipped": True,
            "reason": "no_active_boards",
            "tasks": [],
            "message": "No active boards available for AI Session Analytics.",
        }

    results: list[dict[str, Any]] = []
    created_tasks: list[dict[str, Any]] = []
    for slug in target_boards:
        r = create_session_analytics_task(
            slug,
            window_hours=hours,
            manual=True,
            actor="user",
        )
        results.append(r)
        if r.get("created"):
            created_tasks.append(r)

    if created_tasks:
        _trigger_dispatch_nonblocking("session_analytics_manual")

    if len(target_boards) == 1:
        single = results[0]
        if not single.get("ok"):
            raise HTTPException(
                status_code=400,
                detail=single.get("error", "Failed to queue AI Session Analytics task"),
            )
        return {
            **single,
            "queued": bool(single.get("created")),
            "tasks": results,
        }

    if created_tasks:
        task_ids = [t["task_id"] for t in created_tasks]
        return {
            "ok": True,
            "queued": True,
            "created": True,
            "skipped": False,
            "task_id": task_ids[0],
            "tasks": results,
            "message": f"Queued {len(created_tasks)} AI Session Analytics task(s): {', '.join(task_ids)}.",
        }

    return {
        "ok": True,
        "queued": False,
        "created": False,
        "skipped": True,
        "tasks": results,
        "message": results[0].get("message")
        or "AI Session Analytics tasks are already active for all boards.",
    }


@router.post("/summaries/analytics/record")
def record_session_analytics_now(req: SessionAnalyticsRecordRequest):
    """Persist an agent-authored AI Session Analytics report into ``summary_reports``."""
    init_db()
    res = record_session_analytics_report(
        board_slug=req.board_slug,
        task_id=req.task_id,
        window_hours=req.window_hours,
        headline=req.headline,
        summary_markdown=req.summary_markdown,
        findings=req.findings,
        model=req.model,
        actor=req.actor,
    )
    if not res.get("ok"):
        raise HTTPException(
            status_code=500,
            detail=res.get("error", "Failed to persist analytics report"),
        )
    return res


@router.post("/summaries/analytics/request-feature")
def request_analytics_feature_now(req: TaskRequestFeatureRequest):
    """File a sanitized feature request on ``hotcode-dev/zerofactory`` directly from an analytics finding."""
    return create_zerofactory_feature_request(
        title=req.title,
        body=req.body,
        task_id=None,
        board_slug=req.board_slug,
        actor=req.actor,
        create_issue=req.create_issue,
    )

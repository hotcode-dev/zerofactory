"""Zero Factory Dashboard — Overview Summary & AI Session Analytics Routes (/summaries)."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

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
    from ..summary_service import (
        filter_overview_report_for_board,
        generate_overview_summary,
        get_latest_summary_report,
        get_overview_summary_config,
        get_session_analytics_config,
        is_session_analytics_running,
        list_summary_reports,
        run_session_analytics,
    )
except (ImportError, ValueError):
    from db import get_db_conn, init_db  # type: ignore
    from summary_service import (  # type: ignore
        filter_overview_report_for_board,
        generate_overview_summary,
        get_latest_summary_report,
        get_overview_summary_config,
        get_session_analytics_config,
        is_session_analytics_running,
        list_summary_reports,
        run_session_analytics,
    )

_log = logging.getLogger(__name__)

router = APIRouter()


class OverviewSummaryRunRequest(BaseModel):
    window_hours: int | None = Field(default=None, ge=1, le=168)


class SessionAnalyticsRunRequest(BaseModel):
    window_hours: int | None = Field(default=None, ge=1, le=168)
    board_slug: str | None = Field(default=None)
    force: bool = Field(default=True)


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
        sa_cfg = get_session_analytics_config(cursor)
        reports, total = list_summary_reports(
            conn, kind=kind, limit=limit, offset=offset
        )
        latest_ov = get_latest_summary_report(conn, "overview_summary")
        latest_sa = get_latest_summary_report(conn, "session_analytics")

    if board and board != "all":
        latest_ov = filter_overview_report_for_board(latest_ov, board)
        projected = []
        for rep in reports:
            if rep.get("kind") == "overview_summary":
                projected.append(filter_overview_report_for_board(rep, board) or rep)
            else:
                projected.append(rep)
        reports = projected

    return {
        "ok": True,
        "reports": reports,
        "total": total,
        "limit": limit,
        "offset": offset,
        "latest_overview": latest_ov,
        "latest_analytics": latest_sa,
        "overview_summary_enabled": ov_cfg["enabled"],
        "overview_summary_interval_hours": ov_cfg["interval_hours"],
        "session_analytics_enabled": sa_cfg["enabled"],
        "session_analytics_interval_hours": sa_cfg["interval_hours"],
        "session_analytics_running": is_session_analytics_running(),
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

    projected = filter_overview_report_for_board(latest, board) if latest else None
    return {
        "ok": True,
        "enabled": ov_cfg["enabled"],
        "interval_hours": ov_cfg["interval_hours"],
        "report": projected,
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
    """Trigger an immediate AI Session Analytics run."""
    init_db()
    hours = req.window_hours if req is not None else None
    board_slug = req.board_slug if req is not None else None
    force = req.force if req is not None else True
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

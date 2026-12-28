"""Zero Factory Dashboard — Global Settings Routes (/settings)."""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

_PLUGIN_ROOT = str(Path(__file__).resolve().parent.parent.parent)
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)
_DASHBOARD_ROOT = str(Path(__file__).resolve().parent.parent)
if _DASHBOARD_ROOT not in sys.path:
    sys.path.insert(0, _DASHBOARD_ROOT)

from fastapi import APIRouter

try:
    from ...settings import load_settings  # type: ignore
except (ImportError, ValueError):
    from settings import load_settings  # type: ignore

try:
    from ...profile_manager import ensure_zf_profiles  # type: ignore
except (ImportError, ValueError):
    try:
        from profile_manager import ensure_zf_profiles  # type: ignore
    except (ImportError, ValueError):
        ensure_zf_profiles = None  # type: ignore

try:
    from ..db import get_db_conn
    from ..models import SettingsUpdate
except (ImportError, ValueError):
    from db import get_db_conn  # type: ignore
    from models import SettingsUpdate  # type: ignore

_log = logging.getLogger(__name__)

router = APIRouter()


@router.get("/settings")
def get_settings():
    """Retrieve global Zero Factory settings."""
    with get_db_conn() as conn:
        settings = load_settings(conn)
    return {"ok": True, "settings": settings}


@router.patch("/settings")
@router.put("/settings")
def update_settings(req: SettingsUpdate):
    """Update global Zero Factory settings."""
    now = int(time.time())
    with get_db_conn() as conn:
        cursor = conn.cursor()
        if req.max_active_tasks is not None:
            val = str(max(1, int(req.max_active_tasks)))
            cursor.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('max_active_tasks', ?, ?)",
                (val, now),
            )
        if req.max_concurrent_llm_workers is not None:
            cursor.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('max_concurrent_llm_workers', ?, ?)",
                (str(req.max_concurrent_llm_workers), now),
            )
        if req.max_turns is not None:
            val = str(max(1, int(req.max_turns)))
            cursor.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('max_turns', ?, ?)",
                (val, now),
            )
        if req.activity_retention_days is not None:
            val = str(max(1, int(req.activity_retention_days)))
            cursor.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('activity_retention_days', ?, ?)",
                (val, now),
            )
        if req.done_archive_days is not None:
            val = str(max(0, int(req.done_archive_days)))
            cursor.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('done_archive_days', ?, ?)",
                (val, now),
            )
        if req.task_timeout_seconds is not None:
            val = str(max(1, int(req.task_timeout_seconds)))
            cursor.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('task_timeout_seconds', ?, ?)",
                (val, now),
            )
        if req.inactivity_timeout_seconds is not None:
            val = str(max(1, int(req.inactivity_timeout_seconds)))
            cursor.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('inactivity_timeout_seconds', ?, ?)",
                (val, now),
            )
        if req.overview_summary_enabled is not None:
            val = "true" if req.overview_summary_enabled else "false"
            cursor.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('overview_summary_enabled', ?, ?)",
                (val, now),
            )
            cursor.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('cron_enabled_zero-factory-overview-summary', ?, ?)",
                (val, now),
            )
        if req.overview_summary_interval_hours is not None:
            val = str(max(1, min(168, int(req.overview_summary_interval_hours))))
            cursor.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('overview_summary_interval_hours', ?, ?)",
                (val, now),
            )
        if req.session_analytics_enabled is not None:
            val = "true" if req.session_analytics_enabled else "false"
            cursor.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('session_analytics_enabled', ?, ?)",
                (val, now),
            )
            cursor.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('cron_enabled_zero-factory-session-analytics', ?, ?)",
                (val, now),
            )
        if req.session_analytics_interval_hours is not None:
            val = str(max(1, min(168, int(req.session_analytics_interval_hours))))
            cursor.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('session_analytics_interval_hours', ?, ?)",
                (val, now),
            )
        if req.auto_record_memory is not None:
            val = "true" if req.auto_record_memory else "false"
            cursor.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('auto_record_memory', ?, ?)",
                (val, now),
            )
        if req.auto_create_github_issues is not None:
            val = "true" if req.auto_create_github_issues else "false"
            cursor.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('auto_create_github_issues', ?, ?)",
                (val, now),
            )
        if req.allow_unattended_approvals is not None:
            val = "true" if req.allow_unattended_approvals else "false"
            cursor.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('allow_unattended_approvals', ?, ?)",
                (val, now),
            )
        if req.auto_start_dispatcher is not None:
            val = "true" if req.auto_start_dispatcher else "false"
            cursor.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('auto_start_dispatcher', ?, ?)",
                (val, now),
            )
        conn.commit()

    return get_settings()


@router.post("/settings/profiles/sync")
def sync_profiles(force: bool = False):
    """Synchronize Zero Factory agent profiles (~/.hermes/profiles) with templates and skills.

    Equivalent to `hermes zerofactory sync-profiles` (ensure_zf_profiles(force=force, update_prompts=True)).
    """
    if not callable(ensure_zf_profiles):
        return {
            "ok": False,
            "error": "Profile manager is not available in the current environment.",
        }

    try:
        res = ensure_zf_profiles(force=force, update_prompts=True)
        return {
            "ok": True,
            "message": "Zero Factory profiles synchronized successfully.",
            "result": res,
        }
    except Exception as e:
        _log.exception("Error syncing Zero Factory profiles: %s", e)
        return {
            "ok": False,
            "error": f"Failed to sync profiles: {e}",
        }

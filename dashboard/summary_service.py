"""Zero Factory Dashboard — Deterministic Overview Summary & AI Session Analytics Service.

Provides:
1. Durable ``cron_runs`` recording for meaningful periodic automation executions
   (excluding 30-second task-queue watchdog ticks).
2. Deterministic, 0-token Overview Summary generation (``zero-factory-overview-summary``)
   with clickable task links, per-board breakdowns, scan/cron run counts, and token
   aggregation from Hermes profile ``state.db`` databases.
3. Native SQLite AI Session Analytics (``zero-factory-session-analytics``) — wake-gated
   pre-digest over Hermes ``state.db`` + ``zerofactory.db`` followed by a single compact
   LLM call that identifies both Zero Factory platform and per-board/repo workflow
   improvements.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path
from typing import Any

_PLUGIN_ROOT = str(Path(__file__).resolve().parent.parent)
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)
_DASHBOARD_ROOT = str(Path(__file__).resolve().parent)
if _DASHBOARD_ROOT not in sys.path:
    sys.path.insert(0, _DASHBOARD_ROOT)

try:
    from ..paths import (  # type: ignore
        AGENT_ROLES,
        HUMAN_STAGES,
        derive_task_stage,
        resolve_profile_state_db,
    )
    from ..settings import (  # type: ignore
        DEFAULT_OVERVIEW_SUMMARY_ENABLED,
        DEFAULT_OVERVIEW_SUMMARY_INTERVAL_HOURS,
        DEFAULT_SESSION_ANALYTICS_ENABLED,
        DEFAULT_SESSION_ANALYTICS_INTERVAL_HOURS,
        DEFAULT_SUMMARY_RETENTION_DAYS,
        load_settings,
    )
except (ImportError, ValueError):
    from paths import (  # type: ignore
        AGENT_ROLES,
        HUMAN_STAGES,
        derive_task_stage,
        resolve_profile_state_db,
    )
    from settings import (  # type: ignore
        DEFAULT_OVERVIEW_SUMMARY_ENABLED,
        DEFAULT_OVERVIEW_SUMMARY_INTERVAL_HOURS,
        DEFAULT_SESSION_ANALYTICS_ENABLED,
        DEFAULT_SESSION_ANALYTICS_INTERVAL_HOURS,
        DEFAULT_SUMMARY_RETENTION_DAYS,
        load_settings,
    )

try:
    from .db import generate_task_id, get_db_conn, get_db_path, init_db
except (ImportError, ValueError):
    from db import generate_task_id, get_db_conn, get_db_path, init_db  # type: ignore

# Keep module identity unified across `dashboard.summary_service` and `summary_service`
# so in-process locks and state are never split across duplicate module loads.
if __name__ == "summary_service" and "dashboard.summary_service" not in sys.modules:
    sys.modules["dashboard.summary_service"] = sys.modules[__name__]
elif __name__ == "dashboard.summary_service" and "summary_service" not in sys.modules:
    sys.modules["summary_service"] = sys.modules[__name__]

_log = logging.getLogger(__name__)

OVERVIEW_SUMMARY_JOB_ID = "zero-factory-overview-summary"
SESSION_ANALYTICS_JOB_ID = "zero-factory-session-analytics"
SESSION_ANALYTICS_JOB_PREFIX = "zero-factory-session-analytics-"
SESSION_ANALYTICS_TASK_SOURCE = "session_analytics"
SESSION_ANALYTICS_FINDING_SOURCE = "session_analytics_finding"


def session_analytics_job_id(board_slug: str) -> str:
    return f"{SESSION_ANALYTICS_JOB_PREFIX}{board_slug}"


MIN_SUMMARY_INTERVAL_HOURS = 1
MAX_SUMMARY_INTERVAL_HOURS = 168
BUCKET_DISPLAY_LIMIT = 10
ANALYTICS_DIGEST_MAX_BYTES = 24_000

SCAN_CATEGORIES = ("scanner", "po_ideation")
MEANINGFUL_CRON_CATEGORIES = (
    "scanner",
    "po_ideation",
    "openwiki",
    "memory",
    "overview_summary",
    "session_analytics",
    "custom",
)

_TASK_ID_RE = re.compile(r"\bzf-(?:[a-z0-9]{1,6}-)?[a-f0-9]{6,12}\b", re.IGNORECASE)
_WORKTREE_BOARD_RE = re.compile(r"/workspaces/([^/]+)/worktrees/")

# In-process lock/flag to prevent overlapping background session analytics runs
_analytics_lock = threading.Lock()
_analytics_running = False


def is_session_analytics_running() -> bool:
    with _analytics_lock:
        return _analytics_running


def _resolve_profile_state_db_dyn(profile: str) -> Path | None:
    return resolve_profile_state_db(profile)


def _clamp_interval_hours(val: Any, default: int) -> int:
    try:
        return max(
            MIN_SUMMARY_INTERVAL_HOURS, min(MAX_SUMMARY_INTERVAL_HOURS, int(val))
        )
    except (TypeError, ValueError):
        return default


def _read_raw_settings(cursor: sqlite3.Cursor) -> dict[str, str]:
    raw: dict[str, str] = {}
    try:
        for row in cursor.execute("SELECT key, value FROM settings").fetchall():
            raw[str(row[0])] = str(row[1])
    except Exception:
        pass
    return raw


def _parse_bool_str(val: str | None, default: bool) -> bool:
    if val is None:
        return default
    return str(val).strip().lower() in ("1", "true", "yes")


def _format_compact_tokens(count: int) -> str:
    n = max(0, int(count or 0))
    if n >= 1_000_000_000:
        return f"{n / 1_000_000_000:.2f}B"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(n)


# --- Cron Runs Ledger & Retention --------------------------------------------


def record_cron_run(
    conn_or_cursor: Any,
    job_id: str,
    category: str,
    *,
    board_slug: str = "",
    status: str = "ok",
    details: str = "",
    started_at: int | None = None,
    finished_at: int | None = None,
    now: int | None = None,
) -> bool:
    """Append a meaningful cron execution record to ``cron_runs``.

    Never raises — callers invoke this inside best-effort instrumentation hooks.
    """
    ts = int(now if now is not None else time.time())
    s_at = int(started_at if started_at is not None else ts)
    norm_status = str(status or "ok")
    if finished_at is not None:
        f_at: int | None = int(finished_at)
    elif norm_status == "running":
        f_at = None
    else:
        f_at = ts
    try:
        conn_or_cursor.execute(
            """
            INSERT INTO cron_runs (
                job_id, category, board_slug, status, details,
                started_at, finished_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(job_id or ""),
                str(category or ""),
                str(board_slug or ""),
                norm_status,
                str(details or "")[:500],
                s_at,
                f_at,
                ts,
            ),
        )
        return True
    except Exception as e:
        _log.debug("record_cron_run skipped: %s", e)
        return False


def complete_cron_run(
    conn_or_cursor: Any,
    job_id: str,
    category: str,
    *,
    board_slug: str = "",
    status: str = "ok",
    details: str = "",
    finished_at: int | None = None,
) -> bool:
    """Update the most recent ``running`` row in ``cron_runs`` for a job upon completion.

    Never raises — callers invoke this inside best-effort reaper hooks.
    """
    f_at = int(finished_at if finished_at is not None else time.time())
    norm_status = str(status or "ok")
    norm_details = str(details or "")[:500]
    try:
        cur = conn_or_cursor.execute(
            """
            UPDATE cron_runs
            SET status = ?,
                details = CASE WHEN ? != '' THEN ? ELSE details END,
                finished_at = ?
            WHERE id = (
                SELECT id FROM cron_runs
                WHERE job_id = ? AND category = ? AND board_slug = ? AND status = 'running'
                ORDER BY id DESC
                LIMIT 1
            )
            """,
            (
                norm_status,
                norm_details,
                norm_details,
                f_at,
                str(job_id or ""),
                str(category or ""),
                str(board_slug or ""),
            ),
        )
        return bool(cur.rowcount)
    except Exception as e:
        _log.debug("complete_cron_run skipped: %s", e)
        return False


def complete_cron_run_standalone(
    job_id: str,
    category: str,
    *,
    board_slug: str = "",
    status: str = "ok",
    details: str = "",
    finished_at: int | None = None,
    db_path: str | Path | None = None,
) -> bool:
    """Open a short-lived DB connection and finalize the latest running cron_runs row."""
    try:
        if db_path is not None:
            with sqlite3.connect(str(db_path), timeout=5.0) as conn:
                ok = complete_cron_run(
                    conn,
                    job_id,
                    category,
                    board_slug=board_slug,
                    status=status,
                    details=details,
                    finished_at=finished_at,
                )
                conn.commit()
                return ok
        with get_db_conn() as conn:
            ok = complete_cron_run(
                conn,
                job_id,
                category,
                board_slug=board_slug,
                status=status,
                details=details,
                finished_at=finished_at,
            )
            conn.commit()
            return ok
    except Exception as e:
        _log.debug("complete_cron_run_standalone skipped: %s", e)
        return False


def record_cron_run_standalone(
    job_id: str,
    category: str,
    *,
    board_slug: str = "",
    status: str = "ok",
    details: str = "",
    started_at: int | None = None,
    finished_at: int | None = None,
    db_path: str | Path | None = None,
) -> bool:
    """Open a short-lived DB connection and record a cron run row."""
    try:
        if db_path is not None:
            with sqlite3.connect(str(db_path), timeout=5.0) as conn:
                ok = record_cron_run(
                    conn,
                    job_id,
                    category,
                    board_slug=board_slug,
                    status=status,
                    details=details,
                    started_at=started_at,
                    finished_at=finished_at,
                )
                conn.commit()
                return ok
        with get_db_conn() as conn:
            ok = record_cron_run(
                conn,
                job_id,
                category,
                board_slug=board_slug,
                status=status,
                details=details,
                started_at=started_at,
                finished_at=finished_at,
            )
            conn.commit()
            return ok
    except Exception as e:
        _log.debug("record_cron_run_standalone skipped: %s", e)
        return False


def prune_old_summaries_and_cron_runs(
    conn: sqlite3.Connection,
    retention_days: int = DEFAULT_SUMMARY_RETENTION_DAYS,
    now: int | None = None,
) -> dict[str, int]:
    """Prune old ``cron_runs`` and ``summary_reports`` past ``retention_days``.

    Always preserves the most recent report of each ``kind``.
    """
    days = max(1, int(retention_days or DEFAULT_SUMMARY_RETENTION_DAYS))
    cutoff = int(now if now is not None else time.time()) - days * 86400
    pruned_runs = 0
    pruned_reports = 0
    try:
        cur = conn.execute("DELETE FROM cron_runs WHERE created_at < ?", (cutoff,))
        pruned_runs = cur.rowcount or 0
    except Exception:
        pass
    try:
        cur = conn.execute(
            """
            DELETE FROM summary_reports
            WHERE created_at < ?
              AND id NOT IN (
                  SELECT MAX(id) FROM summary_reports GROUP BY kind
              )
            """,
            (cutoff,),
        )
        pruned_reports = cur.rowcount or 0
    except Exception:
        pass
    return {"cron_runs": pruned_runs, "summary_reports": pruned_reports}


# --- Cron Config & Wake-Gates ------------------------------------------------


def get_overview_summary_config(
    cursor: sqlite3.Cursor | None = None,
) -> dict[str, Any]:
    """Return durable configuration and runtime state for ``zero-factory-overview-summary``."""
    if cursor is None:
        with get_db_conn() as conn:
            return get_overview_summary_config(conn.cursor())

    raw = _read_raw_settings(cursor)
    # Primary setting is overview_summary_enabled; cron_enabled_* stays synced.
    if "overview_summary_enabled" in raw:
        enabled = _parse_bool_str(
            raw.get("overview_summary_enabled"), DEFAULT_OVERVIEW_SUMMARY_ENABLED
        )
    elif f"cron_enabled_{OVERVIEW_SUMMARY_JOB_ID}" in raw:
        enabled = _parse_bool_str(
            raw.get(f"cron_enabled_{OVERVIEW_SUMMARY_JOB_ID}"),
            DEFAULT_OVERVIEW_SUMMARY_ENABLED,
        )
    else:
        enabled = DEFAULT_OVERVIEW_SUMMARY_ENABLED

    interval_hours = _clamp_interval_hours(
        raw.get("overview_summary_interval_hours"),
        DEFAULT_OVERVIEW_SUMMARY_INTERVAL_HOURS,
    )
    try:
        last_run_at = max(0, int(raw.get("overview_summary_last_run_at", "0") or 0))
    except (TypeError, ValueError):
        last_run_at = 0
    last_status = str(raw.get("overview_summary_last_status", "")).strip()
    last_error = str(raw.get("overview_summary_last_error", "")).strip() or None
    return {
        "enabled": enabled,
        "interval_hours": interval_hours,
        "last_run_at": last_run_at,
        "last_status": last_status or ("ok" if last_run_at > 0 else "idle"),
        "last_error": last_error,
    }


def get_session_analytics_config(
    cursor: sqlite3.Cursor | None = None,
) -> dict[str, Any]:
    """Return durable configuration and runtime state for ``zero-factory-session-analytics``."""
    if cursor is None:
        with get_db_conn() as conn:
            return get_session_analytics_config(conn.cursor())

    raw = _read_raw_settings(cursor)
    if "session_analytics_enabled" in raw:
        enabled = _parse_bool_str(
            raw.get("session_analytics_enabled"), DEFAULT_SESSION_ANALYTICS_ENABLED
        )
    elif f"cron_enabled_{SESSION_ANALYTICS_JOB_ID}" in raw:
        enabled = _parse_bool_str(
            raw.get(f"cron_enabled_{SESSION_ANALYTICS_JOB_ID}"),
            DEFAULT_SESSION_ANALYTICS_ENABLED,
        )
    else:
        enabled = DEFAULT_SESSION_ANALYTICS_ENABLED

    interval_hours = _clamp_interval_hours(
        raw.get("session_analytics_interval_hours"),
        DEFAULT_SESSION_ANALYTICS_INTERVAL_HOURS,
    )
    try:
        last_run_at = max(0, int(raw.get("session_analytics_last_run_at", "0") or 0))
    except (TypeError, ValueError):
        last_run_at = 0
    last_status = str(raw.get("session_analytics_last_status", "")).strip()
    last_error = str(raw.get("session_analytics_last_error", "")).strip() or None
    return {
        "enabled": enabled,
        "interval_hours": interval_hours,
        "last_run_at": last_run_at,
        "last_status": last_status or ("ok" if last_run_at > 0 else "idle"),
        "last_error": last_error,
    }


def evaluate_overview_summary_wake_gate(
    cursor: sqlite3.Cursor,
    now: int | None = None,
    *,
    manual: bool = False,
) -> tuple[bool, str | None]:
    """Zero-token wake-gate for ``zero-factory-overview-summary``."""
    now_ts = int(now if now is not None else time.time())
    cfg = get_overview_summary_config(cursor)
    if manual:
        return True, None
    if not cfg["enabled"]:
        return False, "disabled"
    last_run_at = int(cfg["last_run_at"] or 0)
    interval_secs = int(cfg["interval_hours"]) * 3600
    if last_run_at > 0 and (now_ts - last_run_at) < interval_secs:
        return False, "cadence_not_due"
    return True, None


def get_board_session_analytics_config(
    board_slug: str,
    cursor: sqlite3.Cursor | None = None,
) -> dict[str, Any]:
    """Return per-board AI Session Analytics config, inheriting shared global defaults."""
    if cursor is None:
        with get_db_conn() as conn:
            return get_board_session_analytics_config(board_slug, conn.cursor())

    global_cfg = get_session_analytics_config(cursor)
    raw = _read_raw_settings(cursor)
    job_id = session_analytics_job_id(board_slug)
    enabled_key = f"cron_enabled_{job_id}"
    interval_key = f"session_analytics_interval_hours_{board_slug}"
    custom_config = enabled_key in raw or interval_key in raw

    if enabled_key in raw:
        enabled = _parse_bool_str(raw.get(enabled_key), global_cfg["enabled"])
    else:
        enabled = bool(global_cfg["enabled"])

    if interval_key in raw:
        interval_hours = _clamp_interval_hours(
            raw.get(interval_key), global_cfg["interval_hours"]
        )
    else:
        interval_hours = int(global_cfg["interval_hours"])

    try:
        last_run_at = max(
            0, int(raw.get(f"session_analytics_last_run_at_{board_slug}", "0") or 0)
        )
    except (TypeError, ValueError):
        last_run_at = 0
    last_status = str(
        raw.get(f"session_analytics_last_status_{board_slug}", "")
    ).strip()
    last_error = (
        str(raw.get(f"session_analytics_last_error_{board_slug}", "")).strip() or None
    )
    return {
        "board_slug": board_slug,
        "enabled": enabled,
        "interval_hours": interval_hours,
        "last_run_at": last_run_at,
        "last_status": last_status or ("ok" if last_run_at > 0 else "idle"),
        "last_error": last_error,
        "custom_config": custom_config,
        "inherited_enabled": bool(global_cfg["enabled"]),
        "inherited_interval_hours": int(global_cfg["interval_hours"]),
    }


def _get_analytics_task_ids(cursor: sqlite3.Cursor) -> set[str]:
    """Return lowercase task IDs of session_analytics tasks so analytics never analyzes itself."""
    out: set[str] = set()
    try:
        rows = cursor.execute(
            """
            SELECT id FROM tasks
            WHERE COALESCE(metadata, '') LIKE '%"session_analytics"%'
            """
        ).fetchall()
        for r in rows:
            if r[0]:
                out.add(str(r[0]).lower())
    except Exception:
        pass
    return out


def find_active_session_analytics_task(
    cursor: sqlite3.Cursor,
    board_slug: str,
) -> dict[str, Any] | None:
    """Return the active (non-done) session analytics task for ``board_slug``, if any."""
    try:
        row = cursor.execute(
            """
            SELECT id, board_slug, title, status, assignee, metadata, created_at, updated_at
            FROM tasks
            WHERE board_slug = ?
              AND status IN ('triage', 'todo', 'running', 'blocked')
              AND COALESCE(metadata, '') LIKE '%"session_analytics"%'
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (board_slug,),
        ).fetchone()
        if not row:
            return None
        return {
            "task_id": str(row[0]),
            "board_slug": str(row[1] or board_slug),
            "title": str(row[2] or ""),
            "status": str(row[3] or ""),
            "assignee": str(row[4] or ""),
            "created_at": int(row[6] or 0),
            "updated_at": int(row[7] or 0),
        }
    except Exception:
        return None


def list_active_session_analytics_tasks(
    cursor: sqlite3.Cursor,
    board_slug: str | None = None,
) -> list[dict[str, Any]]:
    """Return active (non-done) session analytics tasks across all boards or for ``board_slug``."""
    out: list[dict[str, Any]] = []
    try:
        if board_slug and board_slug != "all":
            rows = cursor.execute(
                """
                SELECT id, board_slug, title, status, assignee, created_at, updated_at
                FROM tasks
                WHERE board_slug = ?
                  AND status IN ('triage', 'todo', 'running', 'blocked')
                  AND COALESCE(metadata, '') LIKE '%"session_analytics"%'
                ORDER BY updated_at DESC
                """,
                (board_slug,),
            ).fetchall()
        else:
            rows = cursor.execute(
                """
                SELECT id, board_slug, title, status, assignee, created_at, updated_at
                FROM tasks
                WHERE status IN ('triage', 'todo', 'running', 'blocked')
                  AND COALESCE(metadata, '') LIKE '%"session_analytics"%'
                ORDER BY updated_at DESC
                """
            ).fetchall()
        for r in rows:
            out.append(
                {
                    "task_id": str(r[0]),
                    "board_slug": str(r[1] or ""),
                    "title": str(r[2] or ""),
                    "status": str(r[3] or ""),
                    "assignee": str(r[4] or ""),
                    "created_at": int(r[5] or 0),
                    "updated_at": int(r[6] or 0),
                }
            )
    except Exception:
        pass
    return out


def _count_sessions_since(
    since_ts: int,
    *,
    board_slug: str | None = None,
    task_board_map: dict[str, str] | None = None,
    active_board_slugs: set[str] | None = None,
    exclude_task_ids: set[str] | None = None,
) -> int:
    """Fast read-only count of sessions with activity >= ``since_ts`` across zf-* profiles."""
    total = 0
    needs_attribution = bool(
        (board_slug and board_slug != "all")
        or (exclude_task_ids and len(exclude_task_ids) > 0)
    )
    tmap = task_board_map or {}
    bslugs = active_board_slugs or (
        {board_slug} if board_slug and board_slug != "all" else set()
    )
    excl = exclude_task_ids or set()
    for prof in AGENT_ROLES:
        db_path = _resolve_profile_state_db_dyn(prof)
        if not db_path or not db_path.exists():
            continue
        try:
            resolved = db_path.resolve()
            uri = resolved.as_uri() + "?mode=ro"
            try:
                s_conn = sqlite3.connect(uri, uri=True, timeout=2.0)
            except Exception:
                s_conn = sqlite3.connect(str(resolved), timeout=2.0)
            with closing(s_conn) as conn:
                if not needs_attribution:
                    row = conn.execute(
                        """
                        SELECT COUNT(*) FROM sessions
                        WHERE COALESCE(last_activity_at, ended_at, started_at, 0) >= ?
                        """,
                        (float(since_ts),),
                    ).fetchone()
                    if row:
                        total += int(row[0] or 0)
                else:
                    cols = {
                        r[1]
                        for r in conn.execute("PRAGMA table_info(sessions)").fetchall()
                    }
                    if not cols:
                        continue
                    cwd_col = "cwd" if "cwd" in cols else "'' AS cwd"
                    title_col = "title" if "title" in cols else "'' AS title"
                    time_expr = (
                        "COALESCE(last_activity_at, ended_at, started_at, 0)"
                        if "last_activity_at" in cols and "ended_at" in cols
                        else "COALESCE(started_at, 0)"
                    )
                    rows = conn.execute(
                        f"""
                        SELECT {cwd_col}, {title_col} FROM sessions
                        WHERE {time_expr} >= ?
                        """,
                        (float(since_ts),),
                    ).fetchall()
                    for r in rows:
                        bs, tid = _attribute_session_to_board(
                            str(r[0] or ""), str(r[1] or ""), tmap, bslugs
                        )
                        if tid and tid.lower() in excl:
                            continue
                        if board_slug and board_slug != "all" and bs != board_slug:
                            continue
                        total += 1
        except Exception:
            continue
    return total


def evaluate_board_session_analytics_wake_gate(
    cursor: sqlite3.Cursor,
    board_slug: str,
    now: int | None = None,
    *,
    manual: bool = False,
    skip_session_probe: bool = False,
) -> tuple[bool, str | None]:
    """Zero-token SQLite wake-gate deciding whether ``board_slug`` should queue an AI Session Analytics task."""
    now_ts = int(now if now is not None else time.time())
    try:
        b_row = cursor.execute(
            "SELECT COALESCE(enabled, 1) FROM boards WHERE slug = ?",
            (board_slug,),
        ).fetchone()
        if b_row is not None and not bool(b_row[0]):
            return False, "board_disabled"
    except Exception:
        pass

    if not manual:
        try:
            sched_row = cursor.execute(
                "SELECT value FROM settings WHERE key = 'enable_cron_scheduler'"
            ).fetchone()
            if sched_row is not None and str(sched_row[0]).strip().lower() not in (
                "1",
                "true",
                "yes",
            ):
                return False, "global_cron_paused"
        except Exception:
            pass

    active = find_active_session_analytics_task(cursor, board_slug)
    if active:
        return False, f"active_task:{active['task_id']}:{active['status']}"

    if manual:
        return True, None

    cfg = get_board_session_analytics_config(board_slug, cursor)
    if not cfg["enabled"]:
        return False, "disabled"

    last_run_at = int(cfg["last_run_at"] or 0)
    interval_secs = int(cfg["interval_hours"]) * 3600
    if last_run_at > 0 and (now_ts - last_run_at) < interval_secs:
        return False, "cadence_not_due"

    if not skip_session_probe:
        probe_since = max(last_run_at, now_ts - interval_secs)
        task_board_map: dict[str, str] = {}
        try:
            for r in cursor.execute(
                "SELECT id, board_slug FROM tasks WHERE board_slug = ? ORDER BY updated_at DESC LIMIT 300",
                (board_slug,),
            ).fetchall():
                if r[0] and r[1]:
                    task_board_map[str(r[0]).lower()] = str(r[1])
        except Exception:
            pass
        excl = _get_analytics_task_ids(cursor)
        if (
            _count_sessions_since(
                probe_since,
                board_slug=board_slug,
                task_board_map=task_board_map,
                active_board_slugs={board_slug},
                exclude_task_ids=excl,
            )
            <= 0
        ):
            return False, "no_new_sessions"

    return True, None


def evaluate_session_analytics_wake_gate(
    cursor: sqlite3.Cursor,
    now: int | None = None,
    *,
    manual: bool = False,
    skip_session_probe: bool = False,
) -> tuple[bool, str | None]:
    """Zero-token wake-gate for global ``zero-factory-session-analytics`` (backward-compatible helper)."""
    now_ts = int(now if now is not None else time.time())
    if is_session_analytics_running():
        return False, "already_running"
    if manual:
        return True, None
    cfg = get_session_analytics_config(cursor)
    if not cfg["enabled"]:
        return False, "disabled"
    last_run_at = int(cfg["last_run_at"] or 0)
    interval_secs = int(cfg["interval_hours"]) * 3600
    if last_run_at > 0 and (now_ts - last_run_at) < interval_secs:
        return False, "cadence_not_due"
    if not skip_session_probe:
        probe_since = max(last_run_at, now_ts - interval_secs)
        excl = _get_analytics_task_ids(cursor)
        if _count_sessions_since(probe_since, exclude_task_ids=excl) <= 0:
            return False, "no_new_sessions"
    return True, None


# --- Hermes state.db Token Telemetry -----------------------------------------


def _attribute_session_to_board(
    cwd: str,
    title: str,
    task_board_map: dict[str, str],
    active_board_slugs: set[str],
) -> tuple[str | None, str | None]:
    """Best-effort map a Hermes session to ``(board_slug, task_id)``."""
    haystack = f"{cwd or ''} {title or ''}"
    matched_task_id: str | None = None
    for m in _TASK_ID_RE.finditer(haystack):
        tid = m.group(0).lower()
        if tid in task_board_map:
            return task_board_map[tid], tid
        if matched_task_id is None:
            matched_task_id = tid

    if cwd:
        wt_m = _WORKTREE_BOARD_RE.search(cwd.replace("\\", "/"))
        if wt_m:
            slug = wt_m.group(1)
            if not active_board_slugs or slug in active_board_slugs:
                return slug, matched_task_id

    for slug in active_board_slugs:
        if slug and (
            f"/{slug}/" in (cwd or "")
            or f"board={slug}" in (title or "")
            or f"board '{slug}'" in (title or "")
        ):
            return slug, matched_task_id

    return None, matched_task_id


def collect_token_stats(
    window_start: int,
    window_end: int,
    *,
    task_board_map: dict[str, str] | None = None,
    active_board_slugs: set[str] | None = None,
) -> dict[str, Any]:
    """Aggregate token usage across ``zf-*`` Hermes ``state.db`` files for ``[window_start, window_end]``.

    Headline ``total_tokens`` = ``input_tokens + output_tokens``; ``cache_read_tokens``,
    ``cache_write_tokens``, and ``reasoning_tokens`` are reported separately for tooltips
    and analytics.
    """
    tmap = {k.lower(): v for k, v in (task_board_map or {}).items()}
    bslugs = set(active_board_slugs or set())

    def _empty_bucket() -> dict[str, Any]:
        return {
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "cache_read_tokens": 0,
            "cache_write_tokens": 0,
            "reasoning_tokens": 0,
            "session_count": 0,
            "message_count": 0,
            "tool_call_count": 0,
        }

    overall = _empty_bucket()
    by_profile: dict[str, dict[str, Any]] = {}
    by_board: dict[str, dict[str, Any]] = {}
    unattributed = _empty_bucket()
    seen_db_paths: set[Path] = set()

    for prof in AGENT_ROLES:
        prof_bucket = _empty_bucket()
        by_profile[prof] = prof_bucket

        db_path = _resolve_profile_state_db_dyn(prof)
        if not db_path or not db_path.exists():
            continue

        try:
            resolved = db_path.resolve()
            if resolved in seen_db_paths:
                continue
            seen_db_paths.add(resolved)
            uri = resolved.as_uri() + "?mode=ro"
            try:
                s_conn = sqlite3.connect(uri, uri=True, timeout=2.0)
            except Exception:
                s_conn = sqlite3.connect(str(resolved), timeout=2.0)

            with closing(s_conn) as conn:
                conn.row_factory = sqlite3.Row
                cols = {
                    r[1] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()
                }
                if not cols:
                    continue

                def _col(name: str) -> str:
                    return (
                        f"COALESCE({name}, 0) AS {name}"
                        if name in cols
                        else f"0 AS {name}"
                    )

                time_expr = (
                    "COALESCE(last_activity_at, ended_at, started_at, 0)"
                    if "last_activity_at" in cols and "ended_at" in cols
                    else "COALESCE(started_at, 0)"
                )
                query = f"""
                    SELECT
                        id,
                        {"cwd" if "cwd" in cols else "'' AS cwd"},
                        {"title" if "title" in cols else "'' AS title"},
                        {_col("input_tokens")},
                        {_col("output_tokens")},
                        {_col("cache_read_tokens")},
                        {_col("cache_write_tokens")},
                        {_col("reasoning_tokens")},
                        {_col("message_count")},
                        {_col("tool_call_count")}
                    FROM sessions
                    WHERE {time_expr} >= ? AND COALESCE(started_at, 0) <= ?
                """
                rows = conn.execute(
                    query, (float(window_start), float(window_end))
                ).fetchall()

                for r in rows:
                    inp = max(0, int(r["input_tokens"] or 0))
                    out = max(0, int(r["output_tokens"] or 0))
                    cr = max(0, int(r["cache_read_tokens"] or 0))
                    cw = max(0, int(r["cache_write_tokens"] or 0))
                    reas = max(0, int(r["reasoning_tokens"] or 0))
                    msgs = max(0, int(r["message_count"] or 0))
                    tools = max(0, int(r["tool_call_count"] or 0))
                    tot = inp + out

                    for b in (overall, prof_bucket):
                        b["input_tokens"] += inp
                        b["output_tokens"] += out
                        b["total_tokens"] += tot
                        b["cache_read_tokens"] += cr
                        b["cache_write_tokens"] += cw
                        b["reasoning_tokens"] += reas
                        b["session_count"] += 1
                        b["message_count"] += msgs
                        b["tool_call_count"] += tools

                    b_slug, _tid = _attribute_session_to_board(
                        str(r["cwd"] or ""),
                        str(r["title"] or ""),
                        tmap,
                        bslugs,
                    )
                    target = (
                        by_board.setdefault(b_slug, _empty_bucket())
                        if b_slug
                        else unattributed
                    )
                    target["input_tokens"] += inp
                    target["output_tokens"] += out
                    target["total_tokens"] += tot
                    target["cache_read_tokens"] += cr
                    target["cache_write_tokens"] += cw
                    target["reasoning_tokens"] += reas
                    target["session_count"] += 1
                    target["message_count"] += msgs
                    target["tool_call_count"] += tools
        except Exception as e:
            _log.debug("collect_token_stats skipped profile %s: %s", prof, e)

    return {
        "overall": overall,
        "by_profile": by_profile,
        "by_board": by_board,
        "unattributed": unattributed,
    }


# --- Cron 1: Deterministic Overview Summary (0 LLM tokens) -------------------


def _serialize_task_item(row: sqlite3.Row) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    raw_meta = row["metadata"] if "metadata" in row.keys() else "{}"
    if isinstance(raw_meta, str):
        try:
            meta = json.loads(raw_meta or "{}")
            if not isinstance(meta, dict):
                meta = {}
        except Exception:
            meta = {}
    elif isinstance(raw_meta, dict):
        meta = raw_meta

    status = str(row["status"] or "")
    assignee = str(row["assignee"] or "unassigned")
    pr_url = row["pr_url"] if "pr_url" in row.keys() else None
    stage = derive_task_stage(status, assignee, pr_url, meta)
    return {
        "id": str(row["id"]),
        "title": str(row["title"] or ""),
        "board_slug": str(row["board_slug"] or ""),
        "status": status,
        "stage": stage,
        "priority": str(row["priority"] or "P2"),
        "assignee": assignee,
        "pr_url": pr_url or "",
        "created_at": int(row["created_at"] or 0),
        "updated_at": int(row["updated_at"] or 0),
    }


def _build_overview_markdown(
    window_hours: int,
    stats: dict[str, Any],
    buckets: dict[str, list[dict[str, Any]]],
    bucket_totals: dict[str, int],
    *,
    board_label: str = "All Active Boards",
) -> str:
    tokens = stats.get("tokens") or {}
    lines: list[str] = [
        f"### Overview Summary ({window_hours}h · {board_label})",
        (
            f"- **Activity:** {stats.get('scans_count', 0)} scans · "
            f"{stats.get('cron_runs_count', 0)} cron runs · "
            f"{_format_compact_tokens(tokens.get('total_tokens', 0))} tokens "
            f"(in: {_format_compact_tokens(tokens.get('input_tokens', 0))}, "
            f"out: {_format_compact_tokens(tokens.get('output_tokens', 0))}, "
            f"cache: {_format_compact_tokens(tokens.get('cache_read_tokens', 0))}, "
            f"reasoning: {_format_compact_tokens(tokens.get('reasoning_tokens', 0))})"
        ),
    ]

    sections = [
        ("needs_human", "Needs Human Action"),
        ("completed", f"Completed (last {window_hours}h)"),
        ("running", "Currently Running"),
        ("created", f"Newly Created (last {window_hours}h)"),
    ]
    any_tasks = False
    for key, label in sections:
        items = buckets.get(key) or []
        total = int(bucket_totals.get(key, len(items)))
        if not items and total == 0:
            continue
        any_tasks = True
        lines.append("")
        lines.append(f"#### {label} ({total})")
        for item in items[:BUCKET_DISPLAY_LIMIT]:
            tid = item["id"]
            b_tag = f"[{item['board_slug']}] " if item.get("board_slug") else ""
            stage_tag = f" `{item['stage']}`" if item.get("stage") else ""
            lines.append(
                f"- [{tid}](task://{tid}) {b_tag}**{item['title']}** ({item['priority']}{stage_tag})"
            )
        if total > BUCKET_DISPLAY_LIMIT:
            lines.append(f"- *+{total - BUCKET_DISPLAY_LIMIT} more*")

    if not any_tasks:
        lines.append("")
        lines.append(
            "_No active, completed, or pending human-gate tasks in this window._"
        )

    return "\n".join(lines)


def generate_overview_summary(
    conn: sqlite3.Connection | None = None,
    *,
    window_hours: int | None = None,
    now: int | None = None,
    persist: bool = True,
    record_run: bool = True,
) -> dict[str, Any]:
    """Generate a 100% deterministic (0-token) overview summary with task links and daily/windowed stats."""
    if conn is None:
        init_db()
        with get_db_conn() as c:
            res = generate_overview_summary(
                c,
                window_hours=window_hours,
                now=now,
                persist=persist,
                record_run=record_run,
            )
            c.commit()
            return res

    cursor = conn.cursor()
    now_ts = int(now if now is not None else time.time())
    cfg = get_overview_summary_config(cursor)
    hours = _clamp_interval_hours(
        window_hours if window_hours is not None else cfg["interval_hours"],
        DEFAULT_OVERVIEW_SUMMARY_INTERVAL_HOURS,
    )
    window_start = now_ts - hours * 3600

    # Active boards
    try:
        board_rows = cursor.execute(
            "SELECT slug FROM boards WHERE COALESCE(enabled, 1) != 0 ORDER BY slug ASC"
        ).fetchall()
    except Exception:
        board_rows = cursor.execute(
            "SELECT slug FROM boards ORDER BY slug ASC"
        ).fetchall()
    active_boards = [str(r[0]) for r in board_rows if r[0]]
    active_board_set = set(active_boards)

    # Fetch tasks on active boards
    if active_boards:
        placeholders = ", ".join("?" for _ in active_boards)
        task_rows = cursor.execute(
            f"""
            SELECT id, title, board_slug, status, assignee, priority, pr_url, metadata, created_at, updated_at
            FROM tasks
            WHERE board_slug IN ({placeholders})
            ORDER BY updated_at DESC, created_at DESC
            """,
            active_boards,
        ).fetchall()
    else:
        task_rows = cursor.execute(
            """
            SELECT id, title, board_slug, status, assignee, priority, pr_url, metadata, created_at, updated_at
            FROM tasks
            ORDER BY updated_at DESC, created_at DESC
            """
        ).fetchall()

    tasks_all = [_serialize_task_item(r) for r in task_rows]
    task_board_map = {t["id"]: t["board_slug"] for t in tasks_all if t["board_slug"]}

    def _bucket_tasks(
        task_list: list[dict[str, Any]],
    ) -> tuple[dict[str, list[dict[str, Any]]], dict[str, int]]:
        completed = [
            t
            for t in task_list
            if t["status"] == "done" and t["updated_at"] >= window_start
        ]
        needs_human = [
            t
            for t in task_list
            if t["stage"] in HUMAN_STAGES and t["stage"] != "triage"
        ]
        # Include triage only if blocked/needs attention? Wait: keep triage separate in created;
        # human decision gates are awaiting_merge, spec_approval, interview, blocked.
        stage_priority = {
            "awaiting_merge": 0,
            "spec_approval": 1,
            "interview": 2,
            "blocked": 3,
        }
        needs_human.sort(
            key=lambda t: (stage_priority.get(t["stage"], 9), -t["updated_at"])
        )
        running = [t for t in task_list if t["status"] == "running"]
        created = [t for t in task_list if t["created_at"] >= window_start]
        full = {
            "needs_human": needs_human,
            "completed": completed,
            "running": running,
            "created": created,
        }
        totals = {k: len(v) for k, v in full.items()}
        capped = {k: v[:BUCKET_DISPLAY_LIMIT] for k, v in full.items()}
        return capped, totals

    global_buckets, global_bucket_totals = _bucket_tasks(tasks_all)

    # Cron & scan counts from cron_runs
    scans_total = 0
    cron_runs_total = 0
    cron_by_category: dict[str, int] = {}
    cron_by_board: dict[str, dict[str, int]] = {}
    try:
        c_rows = cursor.execute(
            """
            SELECT category, board_slug, COUNT(*) AS cnt
            FROM cron_runs
            WHERE created_at >= ? AND created_at <= ?
            GROUP BY category, board_slug
            """,
            (window_start, now_ts),
        ).fetchall()
        for r in c_rows:
            cat = str(r["category"] or "")
            bs = str(r["board_slug"] or "")
            cnt = int(r["cnt"] or 0)
            if cat not in MEANINGFUL_CRON_CATEGORIES:
                continue
            cron_runs_total += cnt
            cron_by_category[cat] = cron_by_category.get(cat, 0) + cnt
            if cat in SCAN_CATEGORIES:
                scans_total += cnt
            if bs:
                entry = cron_by_board.setdefault(
                    bs, {"scans_count": 0, "cron_runs_count": 0}
                )
                entry["cron_runs_count"] += cnt
                if cat in SCAN_CATEGORIES:
                    entry["scans_count"] += cnt
    except Exception as e:
        _log.debug("cron_runs query skipped: %s", e)

    # Include this run itself when persisting/recording so the freshly generated snapshot matches the ledger
    if persist and record_run:
        cron_runs_total += 1
        cron_by_category["overview_summary"] = (
            cron_by_category.get("overview_summary", 0) + 1
        )

    # Token usage from Hermes profile state.db files
    token_data = collect_token_stats(
        window_start,
        now_ts,
        task_board_map=task_board_map,
        active_board_slugs=active_board_set,
    )

    stats = {
        "window_hours": hours,
        "scans_count": scans_total,
        "cron_runs_count": cron_runs_total,
        "cron_by_category": cron_by_category,
        "tokens": token_data["overall"],
        "tokens_by_profile": token_data["by_profile"],
        "task_counts": {
            "completed": global_bucket_totals["completed"],
            "needs_human": global_bucket_totals["needs_human"],
            "running": global_bucket_totals["running"],
            "created": global_bucket_totals["created"],
            "total_active_tasks": len(tasks_all),
        },
    }

    # Build per-board slices for instant Board Selector filtering
    boards_payload: dict[str, Any] = {}
    for slug in active_boards:
        b_tasks = [t for t in tasks_all if t["board_slug"] == slug]
        b_buckets, b_totals = _bucket_tasks(b_tasks)
        b_cron = cron_by_board.get(slug, {"scans_count": 0, "cron_runs_count": 0})
        b_tokens = token_data["by_board"].get(slug)
        boards_payload[slug] = {
            "buckets": b_buckets,
            "bucket_totals": b_totals,
            "scans_count": b_cron["scans_count"],
            "cron_runs_count": b_cron["cron_runs_count"],
            "tokens": b_tokens,
            "task_counts": {
                "completed": b_totals["completed"],
                "needs_human": b_totals["needs_human"],
                "running": b_totals["running"],
                "created": b_totals["created"],
                "total_active_tasks": len(b_tasks),
            },
        }

    headline_parts = [
        f"{global_bucket_totals['completed']} done",
        f"{global_bucket_totals['needs_human']} need human",
        f"{global_bucket_totals['running']} running",
        f"{scans_total} scans",
        f"{cron_runs_total} cron runs",
        f"{_format_compact_tokens(token_data['overall']['total_tokens'])} tokens",
    ]
    headline = f"Last {hours}h: " + " · ".join(headline_parts)

    summary_markdown = _build_overview_markdown(
        hours, stats, global_buckets, global_bucket_totals
    )
    payload = {
        "buckets": global_buckets,
        "bucket_totals": global_bucket_totals,
        "boards": boards_payload,
        "active_boards": active_boards,
    }

    report_id: int | None = None
    if persist:
        cur = cursor.execute(
            """
            INSERT INTO summary_reports (
                kind, window_hours, window_start, window_end,
                headline, summary_markdown, stats_json, payload_json,
                model, status, error, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "overview_summary",
                hours,
                window_start,
                now_ts,
                headline,
                summary_markdown,
                json.dumps(stats, ensure_ascii=False),
                json.dumps(payload, ensure_ascii=False),
                None,
                "ok",
                None,
                now_ts,
            ),
        )
        report_id = cur.lastrowid
        cursor.executemany(
            "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
            [
                ("overview_summary_last_run_at", str(now_ts), now_ts),
                ("overview_summary_last_status", "ok", now_ts),
                ("overview_summary_last_error", "", now_ts),
            ],
        )
        if record_run:
            record_cron_run(
                cursor,
                OVERVIEW_SUMMARY_JOB_ID,
                "overview_summary",
                status="ok",
                details=headline[:200],
                started_at=now_ts,
                finished_at=now_ts,
                now=now_ts,
            )

    return {
        "id": report_id,
        "kind": "overview_summary",
        "window_hours": hours,
        "window_start": window_start,
        "window_end": now_ts,
        "headline": headline,
        "summary_markdown": summary_markdown,
        "stats": stats,
        "payload": payload,
        "model": None,
        "status": "ok",
        "error": None,
        "created_at": now_ts,
    }


def _deserialize_report(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    try:
        stats = json.loads(d.pop("stats_json", "{}") or "{}")
    except Exception:
        stats = {}
    try:
        payload = json.loads(d.pop("payload_json", "{}") or "{}")
    except Exception:
        payload = {}
    d["stats"] = stats if isinstance(stats, dict) else {}
    d["payload"] = payload if isinstance(payload, dict) else {}
    return d


def filter_overview_report_for_board(
    report: dict[str, Any] | None,
    board_slug: str | None,
) -> dict[str, Any] | None:
    """Project a stored overview summary snapshot onto ``board_slug`` (or global if ``all``)."""
    if not report:
        return None
    if not board_slug or board_slug == "all":
        out = dict(report)
        out["board_scope"] = "all"
        out["tokens_scope"] = "global"
        return out

    payload = report.get("payload") or {}
    boards_map = payload.get("boards") or {}
    board_slice = boards_map.get(board_slug)
    if not isinstance(board_slice, dict):
        # Board wasn't in snapshot — return empty board slice with global token fallback
        global_stats = report.get("stats") or {}
        empty_buckets = {
            "needs_human": [],
            "completed": [],
            "running": [],
            "created": [],
        }
        empty_totals = {k: 0 for k in empty_buckets}
        hours = int(report.get("window_hours") or 24)
        b_stats = {
            "window_hours": hours,
            "scans_count": 0,
            "cron_runs_count": 0,
            "tokens": global_stats.get("tokens") or {},
            "tokens_by_profile": global_stats.get("tokens_by_profile") or {},
            "task_counts": {
                "completed": 0,
                "needs_human": 0,
                "running": 0,
                "created": 0,
                "total_active_tasks": 0,
            },
        }
        return {
            **report,
            "board_scope": board_slug,
            "tokens_scope": "global",
            "headline": f"Last {hours}h ({board_slug}): 0 done · 0 need human · 0 running · 0 scans",
            "stats": b_stats,
            "payload": {
                **payload,
                "buckets": empty_buckets,
                "bucket_totals": empty_totals,
            },
            "summary_markdown": _build_overview_markdown(
                hours, b_stats, empty_buckets, empty_totals, board_label=board_slug
            ),
        }

    global_stats = report.get("stats") or {}
    hours = int(report.get("window_hours") or 24)
    b_tokens = board_slice.get("tokens")
    if isinstance(b_tokens, dict) and int(b_tokens.get("total_tokens") or 0) > 0:
        tokens_obj = b_tokens
        tokens_scope = "board"
    else:
        tokens_obj = global_stats.get("tokens") or {}
        tokens_scope = "global"

    b_buckets = board_slice.get("buckets") or {}
    b_totals = board_slice.get("bucket_totals") or {}
    b_scans = int(board_slice.get("scans_count") or 0)
    b_crons = int(board_slice.get("cron_runs_count") or 0)
    b_stats = {
        "window_hours": hours,
        "scans_count": b_scans,
        "cron_runs_count": b_crons,
        "tokens": tokens_obj,
        "tokens_by_profile": global_stats.get("tokens_by_profile") or {},
        "task_counts": board_slice.get("task_counts") or {},
    }
    tok_suffix = " (global)" if tokens_scope == "global" else ""
    headline = (
        f"Last {hours}h ({board_slug}): "
        f"{b_totals.get('completed', 0)} done · "
        f"{b_totals.get('needs_human', 0)} need human · "
        f"{b_totals.get('running', 0)} running · "
        f"{b_scans} scans · {b_crons} cron runs · "
        f"{_format_compact_tokens(tokens_obj.get('total_tokens', 0))} tokens{tok_suffix}"
    )
    return {
        **report,
        "board_scope": board_slug,
        "tokens_scope": tokens_scope,
        "headline": headline,
        "stats": b_stats,
        "payload": {
            **payload,
            "buckets": b_buckets,
            "bucket_totals": b_totals,
        },
        "summary_markdown": _build_overview_markdown(
            hours, b_stats, b_buckets, b_totals, board_label=board_slug
        ),
    }


# --- Cron 2: AI Session Analytics (Platform + Board/Repo Workflow) -----------


def _inspect_board_workflow_tooling(
    cursor: sqlite3.Cursor, board_slugs: list[str]
) -> dict[str, dict[str, Any]]:
    """Inspect whether each active board's base checkout has deterministic .zerofactory tooling."""
    try:
        from dispatcher.worktree import resolve_task_repo_path
    except Exception:
        resolve_task_repo_path = None  # type: ignore

    tooling: dict[str, dict[str, Any]] = {}
    for slug in board_slugs:
        info = {
            "has_precommit": False,
            "has_prestart": False,
            "has_openwiki": False,
        }
        if resolve_task_repo_path is not None:
            try:
                repo_path = resolve_task_repo_path(cursor, slug, None)
                if repo_path:
                    rp = Path(repo_path)
                    if rp.exists():
                        info["has_precommit"] = (
                            rp / ".zerofactory" / "precommit.sh"
                        ).exists()
                        info["has_prestart"] = (
                            rp / ".zerofactory" / "prestart.sh"
                        ).exists()
                        info["has_openwiki"] = (
                            rp / "openwiki" / "quickstart.md"
                        ).exists() or (rp / "openwiki" / "index.md").exists()
            except Exception:
                pass
        tooling[slug] = info
    return tooling


_NONZERO_EXIT_RE = re.compile(
    r"\bexit(?:ed with)?\s+code\s*[=:]?\s*(?!0\b)\d+", re.IGNORECASE
)
_READ_ONLY_TOOLS = frozenset({"read_file", "search_files", "glob", "list_dir"})


def _classify_tool_error(tool_name: str, content: str) -> str | None:
    """Return a concise error reason when a Hermes tool message represents an actual failure.

    Prefers structured JSON tool payloads (``error``, ``success: false``,
    ``status: "error"``, non-zero ``exit_code``, or ``lint.status == "error"``)
    so source code returned by ``read_file`` or ``search_files`` containing
    words like ``Error:`` or ``FAILED`` is never miscounted as a tool error.
    """
    raw = (content or "").strip()
    if not raw:
        return None

    if raw.startswith("{"):
        try:
            obj = json.loads(raw)
        except Exception:
            obj = None
        if isinstance(obj, dict):
            err_val = obj.get("error")
            if err_val not in (None, "", False):
                return " ".join(str(err_val).split())[:120]
            if obj.get("success") is False:
                msg = obj.get("error") or obj.get("message") or "success=false"
                return " ".join(str(msg).split())[:120]
            if obj.get("status") == "error":
                msg = obj.get("output") or obj.get("error") or "status=error"
                return " ".join(str(msg).split())[:120]
            if "exit_code" in obj and obj["exit_code"] not in (0, None):
                out_lines = [
                    ln.strip()
                    for ln in str(
                        obj.get("output") or obj.get("stderr") or ""
                    ).splitlines()
                    if ln.strip()
                ]
                tail = out_lines[-1] if out_lines else ""
                reason = (
                    f"exit={obj['exit_code']}: {tail}"
                    if tail
                    else f"exit={obj['exit_code']}"
                )
                return " ".join(reason.split())[:120]
            lint_obj = obj.get("lint")
            if isinstance(lint_obj, dict) and lint_obj.get("status") == "error":
                lout = " ".join(str(lint_obj.get("output") or "").split())
                return f"lint_error: {lout}"[:120]
            return None

    # Plain-text fallback for non-JSON tool messages (e.g. legacy or test fixtures)
    first_line = raw.splitlines()[0].strip()
    if first_line.startswith(("Error:", "ERROR:", "File not found:")):
        return " ".join(first_line.split())[:120]
    if "Traceback (most recent call last)" in raw:
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        return " ".join((lines[-1] if lines else first_line).split())[:120]
    if (tool_name or "").strip().lower() not in _READ_ONLY_TOOLS:
        if "command not found" in raw.lower() or _NONZERO_EXIT_RE.search(raw):
            return " ".join(first_line.split())[:120]
    return None


def build_session_analytics_digest(
    conn: sqlite3.Connection,
    window_start: int,
    window_end: int,
    *,
    board_slug: str | None = None,
) -> dict[str, Any]:
    """Build a bounded deterministic pre-digest over Hermes ``state.db`` + ``zerofactory.db``."""
    cursor = conn.cursor()
    settings = load_settings(cursor)
    max_turns = int(settings.get("max_turns", 100))

    try:
        b_rows = cursor.execute(
            "SELECT slug FROM boards WHERE COALESCE(enabled, 1) != 0 ORDER BY slug ASC"
        ).fetchall()
    except Exception:
        b_rows = cursor.execute("SELECT slug FROM boards ORDER BY slug ASC").fetchall()
    active_boards = [str(r[0]) for r in b_rows if r[0]]
    if board_slug and board_slug != "all":
        target_boards = [b for b in active_boards if b == board_slug] or [board_slug]
    else:
        target_boards = active_boards
    target_board_set = set(target_boards)

    # Task lookup
    task_rows = cursor.execute(
        """
        SELECT id, title, board_slug, status, assignee, priority, metadata, created_at, updated_at
        FROM tasks
        ORDER BY updated_at DESC
        LIMIT 500
        """
    ).fetchall()
    task_map: dict[str, dict[str, Any]] = {}
    task_board_map: dict[str, str] = {}
    analytics_task_ids: set[str] = set()
    for r in task_rows:
        tid = str(r["id"])
        bs = str(r["board_slug"] or "")
        task_map[tid.lower()] = dict(r)
        if bs:
            task_board_map[tid.lower()] = bs
        raw_meta = str(r["metadata"] or "")
        if f'"{SESSION_ANALYTICS_TASK_SOURCE}"' in raw_meta:
            analytics_task_ids.add(tid.lower())

    # Activity friction signals in window
    friction_actions = (
        "worker_failed",
        "worker_timeout",
        "worker_lost",
        "pr_conflict",
        "pr_conflict_failed",
        "changes_requested",
        "prestart_failed",
        "prestart_internal_error",
    )
    placeholders = ", ".join("?" for _ in friction_actions)
    act_rows = cursor.execute(
        f"""
        SELECT a.task_id, a.actor, a.action, a.details, a.created_at, t.board_slug, t.title
        FROM task_activity a
        INNER JOIN tasks t ON a.task_id = t.id
        WHERE a.created_at >= ? AND a.created_at <= ?
          AND a.action IN ({placeholders})
        ORDER BY a.created_at DESC
        LIMIT 80
        """,
        [window_start, window_end, *friction_actions],
    ).fetchall()

    friction_by_action: dict[str, int] = {}
    friction_by_board: dict[str, dict[str, int]] = {}
    friction_samples: list[dict[str, Any]] = []
    for r in act_rows:
        bs = str(r["board_slug"] or "")
        if board_slug and board_slug != "all" and bs != board_slug:
            continue
        act = str(r["action"] or "")
        friction_by_action[act] = friction_by_action.get(act, 0) + 1
        if bs:
            fb = friction_by_board.setdefault(bs, {})
            fb[act] = fb.get(act, 0) + 1
        if len(friction_samples) < 20:
            friction_samples.append(
                {
                    "task_id": str(r["task_id"] or ""),
                    "board_slug": bs,
                    "actor": str(r["actor"] or ""),
                    "action": act,
                    "details": str(r["details"] or "")[:240],
                }
            )

    # Scan Hermes state.db sessions & failed tool calls
    session_records: list[dict[str, Any]] = []
    profile_totals: dict[str, dict[str, Any]] = {}
    tool_error_counts: dict[str, int] = {}
    tool_error_sample_counts: dict[tuple[str, str, str], int] = {}
    board_session_stats: dict[str, dict[str, Any]] = {}
    profile_state_dbs: dict[str, str] = {}
    seen_db_paths: set[Path] = set()

    for prof in AGENT_ROLES:
        p_stats = {
            "sessions": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "cache_read_tokens": 0,
            "reasoning_tokens": 0,
            "total_tool_calls": 0,
            "high_turn_sessions": 0,
        }
        profile_totals[prof] = p_stats
        db_path = _resolve_profile_state_db_dyn(prof)
        if not db_path or not db_path.exists():
            continue

        try:
            resolved = db_path.resolve()
            if resolved in seen_db_paths:
                continue
            seen_db_paths.add(resolved)
            profile_state_dbs[prof] = str(resolved)
            uri = resolved.as_uri() + "?mode=ro"
            try:
                s_conn = sqlite3.connect(uri, uri=True, timeout=2.0)
            except Exception:
                s_conn = sqlite3.connect(str(resolved), timeout=2.0)
            with closing(s_conn) as sconn:
                sconn.row_factory = sqlite3.Row
                cols = {
                    r[1]
                    for r in sconn.execute("PRAGMA table_info(sessions)").fetchall()
                }
                if not cols:
                    continue

                def _c(name: str) -> str:
                    return (
                        f"COALESCE({name}, 0) AS {name}"
                        if name in cols
                        else f"0 AS {name}"
                    )

                time_expr = (
                    "COALESCE(last_activity_at, ended_at, started_at, 0)"
                    if "last_activity_at" in cols and "ended_at" in cols
                    else "COALESCE(started_at, 0)"
                )
                rows = sconn.execute(
                    f"""
                    SELECT
                        id,
                        {"model" if "model" in cols else "'' AS model"},
                        {"cwd" if "cwd" in cols else "'' AS cwd"},
                        {"title" if "title" in cols else "'' AS title"},
                        {_c("started_at")},
                        {_c("ended_at")},
                        {_c("last_activity_at")},
                        {_c("input_tokens")},
                        {_c("output_tokens")},
                        {_c("cache_read_tokens")},
                        {_c("reasoning_tokens")},
                        {_c("message_count")},
                        {_c("tool_call_count")},
                        {"end_reason" if "end_reason" in cols else "'' AS end_reason"}
                    FROM sessions
                    WHERE {time_expr} >= ? AND COALESCE(started_at, 0) <= ?
                    ORDER BY ({_c("input_tokens").split(" AS ")[0]} + {_c("output_tokens").split(" AS ")[0]}) DESC
                    LIMIT 120
                    """,
                    (float(window_start), float(window_end)),
                ).fetchall()

                matched_session_ids: list[str] = []
                for r in rows:
                    cwd = str(r["cwd"] or "")
                    title = str(r["title"] or "")
                    bs, tid = _attribute_session_to_board(
                        cwd, title, task_board_map, target_board_set
                    )
                    if tid and tid.lower() in analytics_task_ids:
                        continue
                    if board_slug and board_slug != "all" and bs != board_slug:
                        continue
                    inp = max(0, int(r["input_tokens"] or 0))
                    out = max(0, int(r["output_tokens"] or 0))
                    cr = max(0, int(r["cache_read_tokens"] or 0))
                    reas = max(0, int(r["reasoning_tokens"] or 0))
                    msgs = max(0, int(r["message_count"] or 0))
                    tools = max(0, int(r["tool_call_count"] or 0))
                    started = float(r["started_at"] or 0)
                    ended = float(r["ended_at"] or r["last_activity_at"] or started)
                    dur_s = max(0, int(ended - started)) if started > 0 else 0
                    high_turn = msgs >= max(20, int(max_turns * 0.6))

                    p_stats["sessions"] += 1
                    p_stats["input_tokens"] += inp
                    p_stats["output_tokens"] += out
                    p_stats["cache_read_tokens"] += cr
                    p_stats["reasoning_tokens"] += reas
                    p_stats["total_tool_calls"] += tools
                    if high_turn:
                        p_stats["high_turn_sessions"] += 1

                    if bs:
                        bs_entry = board_session_stats.setdefault(
                            bs,
                            {
                                "sessions": 0,
                                "input_tokens": 0,
                                "output_tokens": 0,
                                "cache_read_tokens": 0,
                                "tool_calls": 0,
                                "high_turn_sessions": 0,
                            },
                        )
                        bs_entry["sessions"] += 1
                        bs_entry["input_tokens"] += inp
                        bs_entry["output_tokens"] += out
                        bs_entry["cache_read_tokens"] += cr
                        bs_entry["tool_calls"] += tools
                        if high_turn:
                            bs_entry["high_turn_sessions"] += 1

                    sid = str(r["id"])
                    matched_session_ids.append(sid)
                    session_records.append(
                        {
                            "session_id": sid,
                            "profile": prof,
                            "model": str(r["model"] or ""),
                            "board_slug": bs or "",
                            "task_id": tid or "",
                            "task_title": (
                                str(task_map[tid]["title"])[:100]
                                if tid and tid in task_map
                                else title[:100]
                            ),
                            "input_tokens": inp,
                            "output_tokens": out,
                            "total_tokens": inp + out,
                            "cache_read_tokens": cr,
                            "reasoning_tokens": reas,
                            "message_count": msgs,
                            "tool_call_count": tools,
                            "duration_seconds": dur_s,
                            "end_reason": str(r["end_reason"] or ""),
                        }
                    )

                # Sample structured tool error patterns from messages table if present
                if matched_session_ids:
                    m_tables = {
                        r[0]
                        for r in sconn.execute(
                            "SELECT name FROM sqlite_master WHERE type='table'"
                        ).fetchall()
                    }
                    if "messages" in m_tables:
                        sample_sids = matched_session_ids[:30]
                        sid_ph = ", ".join("?" for _ in sample_sids)
                        try:
                            tool_rows = sconn.execute(
                                f"""
                                SELECT COALESCE(tool_name, 'unknown') AS tname, content
                                FROM messages
                                WHERE session_id IN ({sid_ph})
                                  AND role = 'tool'
                                LIMIT 4000
                                """,
                                sample_sids,
                            ).fetchall()
                            for tr in tool_rows:
                                tn = str(tr["tname"] or "unknown")
                                reason = _classify_tool_error(
                                    tn, str(tr["content"] or "")
                                )
                                if not reason:
                                    continue
                                tool_error_counts[tn] = tool_error_counts.get(tn, 0) + 1
                                skey = (prof, tn, reason[:100])
                                tool_error_sample_counts[skey] = (
                                    tool_error_sample_counts.get(skey, 0) + 1
                                )
                        except Exception:
                            pass
        except Exception as e:
            _log.debug("build_session_analytics_digest skipped %s: %s", prof, e)

    session_records.sort(key=lambda s: s["total_tokens"], reverse=True)
    total_in = sum(p["input_tokens"] for p in profile_totals.values())
    total_out = sum(p["output_tokens"] for p in profile_totals.values())
    total_cr = sum(p["cache_read_tokens"] for p in profile_totals.values())
    total_reas = sum(p["reasoning_tokens"] for p in profile_totals.values())
    total_sessions = sum(p["sessions"] for p in profile_totals.values())
    cache_denom = total_in + total_cr
    cache_hit_pct = (
        round((total_cr / cache_denom) * 100.0, 1) if cache_denom > 0 else 0.0
    )

    board_tooling = _inspect_board_workflow_tooling(cursor, target_boards)

    # Collect current custom crons and recent cron_runs stats per board (0 extra turns for analytics)
    crons_by_board: dict[str, list[dict[str, Any]]] = {s: [] for s in target_boards}
    cron_run_stats: dict[str, dict[str, int]] = {}
    try:
        for cr_row in cursor.execute(
            """
            SELECT job_id, status, COUNT(*) AS cnt
            FROM cron_runs
            WHERE created_at >= ? AND created_at <= ?
            GROUP BY job_id, status
            """,
            (window_start, window_end),
        ).fetchall():
            jid = str(cr_row[0] or "")
            st = str(cr_row[1] or "ok")
            cnt = int(cr_row[2] or 0)
            bucket = cron_run_stats.setdefault(jid, {"total": 0})
            bucket["total"] += cnt
            bucket[st] = bucket.get(st, 0) + cnt
    except Exception:
        pass

    try:
        from .custom_cron_service import list_custom_crons
    except (ImportError, ValueError):
        try:
            from dashboard.custom_cron_service import list_custom_crons  # type: ignore
        except Exception:
            list_custom_crons = None  # type: ignore

    if callable(list_custom_crons):
        try:
            for cc in list_custom_crons(conn=cursor.connection):
                bs = cc.get("board_slug")
                if bs in crons_by_board:
                    jid = str(cc["id"])
                    crons_by_board[bs].append(
                        {
                            "id": jid,
                            "name": cc.get("name"),
                            "kind": cc.get("kind"),
                            "schedule": cc.get("schedule_display"),
                            "enabled": cc.get("enabled"),
                            "created_by": cc.get("created_by"),
                            "last_status": cc.get("last_status"),
                            "last_error": cc.get("last_error"),
                            "suppression_reason": cc.get("suppression_reason"),
                            "window_runs": cron_run_stats.get(jid, {}),
                        }
                    )
        except Exception:
            pass

    board_summaries = []
    for slug in target_boards:
        bs_stat = board_session_stats.get(slug, {})
        board_summaries.append(
            {
                "board_slug": slug,
                "tooling": board_tooling.get(slug, {}),
                "custom_crons": crons_by_board.get(slug, []),
                "sessions": bs_stat.get("sessions", 0),
                "total_tokens": bs_stat.get("input_tokens", 0)
                + bs_stat.get("output_tokens", 0),
                "high_turn_sessions": bs_stat.get("high_turn_sessions", 0),
                "friction": friction_by_board.get(slug, {}),
            }
        )

    tool_error_samples = [
        {
            "profile": prof,
            "tool": tn,
            "count": cnt,
            "sample": sample,
        }
        for (prof, tn, sample), cnt in sorted(
            tool_error_sample_counts.items(),
            key=lambda kv: (-kv[1], kv[0][0], kv[0][1]),
        )[:10]
    ]

    digest = {
        "window_start": window_start,
        "window_end": window_end,
        "window_hours": max(1, round((window_end - window_start) / 3600)),
        "max_turns_setting": max_turns,
        "overview": {
            "total_sessions": total_sessions,
            "input_tokens": total_in,
            "output_tokens": total_out,
            "total_tokens": total_in + total_out,
            "cache_read_tokens": total_cr,
            "reasoning_tokens": total_reas,
            "cache_hit_pct": cache_hit_pct,
        },
        "by_profile": profile_totals,
        "profile_state_dbs": profile_state_dbs,
        "boards": board_summaries,
        "top_token_sessions": session_records[:15],
        "friction_by_action": friction_by_action,
        "friction_samples": friction_samples[:15],
        "tool_error_counts": tool_error_counts,
        "tool_error_samples": tool_error_samples,
    }
    return digest


def _extract_json_object(text: str) -> dict[str, Any] | None:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        pass
    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(raw[start : end + 1])
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            return None
    return None


def _normalize_analytics_findings(
    raw_findings: Any,
    valid_boards: set[str],
) -> list[dict[str, Any]]:
    if not isinstance(raw_findings, list):
        return []
    valid_categories = {
        "zerofactory_platform",
        "repo_workflow",
        "deterministic_script",
        "prompt_tuning",
        "token_efficiency",
    }
    valid_severities = {"high", "medium", "low"}
    out: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_findings[:8], 1):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()[:160]
        if not title:
            continue
        scope = str(item.get("scope") or "platform").strip().lower()
        if scope not in ("platform", "board"):
            scope = "board" if item.get("board_slug") else "platform"
        bs = str(item.get("board_slug") or "").strip() or None
        if scope == "board" and bs and valid_boards and bs not in valid_boards:
            # Keep board_slug string if plausible, otherwise fallback
            pass
        if scope == "platform":
            bs = None
        cat = str(item.get("category") or "zerofactory_platform").strip().lower()
        if cat not in valid_categories:
            cat = "repo_workflow" if scope == "board" else "zerofactory_platform"
        sev = str(item.get("severity") or "medium").strip().lower()
        if sev not in valid_severities:
            sev = "medium"
        task_ids = [
            str(t).strip()
            for t in (item.get("task_ids") or [])
            if isinstance(t, str) and str(t).strip()
        ][:8]
        session_ids = [
            str(s).strip()
            for s in (item.get("session_ids") or [])
            if isinstance(s, str) and str(s).strip()
        ][:8]
        item_out: dict[str, Any] = {
            "id": f"finding-{idx}",
            "title": title,
            "scope": scope,
            "board_slug": bs,
            "category": cat,
            "severity": sev,
            "problem": str(item.get("problem") or "").strip()[:800],
            "evidence": str(item.get("evidence") or "").strip()[:800],
            "suggested_fix": str(item.get("suggested_fix") or "").strip()[:1000],
            "task_ids": task_ids,
            "session_ids": session_ids,
        }
        created_tid = str(item.get("created_task_id") or "").strip()
        if created_tid:
            item_out["created_task_id"] = created_tid
        issue_url = str(item.get("issue_url") or "").strip()
        if issue_url:
            item_out["issue_url"] = issue_url
        out.append(item_out)
    return out


def _call_analytics_llm(digest: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """Execute a single compact LLM call over the pre-digested session telemetry."""
    try:
        from .memory_service import (
            _SameOriginRedirectHandler,
            _ensure_profile_secret_scope,
            _is_openai_official_url,
            _lookup_scoped_secret,
            get_hermes_model_defaults,
        )
    except (ImportError, ValueError):
        from memory_service import (  # type: ignore
            _SameOriginRedirectHandler,
            _ensure_profile_secret_scope,
            _is_openai_official_url,
            _lookup_scoped_secret,
            get_hermes_model_defaults,
        )

    with _ensure_profile_secret_scope():
        model, base_url, api_key = get_hermes_model_defaults()
        if not model:
            raise RuntimeError(
                "No Hermes model configured (check ~/.hermes/config.yaml)"
            )
        scoped_openai_key = (
            ""
            if (not api_key or _is_openai_official_url(base_url))
            else _lookup_scoped_secret("OPENAI_API_KEY")
        )

    digest_json = json.dumps(digest, ensure_ascii=False)
    if len(digest_json.encode("utf-8")) > ANALYTICS_DIGEST_MAX_BYTES:
        trimmed = dict(digest)
        trimmed["top_token_sessions"] = (digest.get("top_token_sessions") or [])[:8]
        trimmed["friction_samples"] = (digest.get("friction_samples") or [])[:8]
        digest_json = json.dumps(trimmed, ensure_ascii=False)[
            :ANALYTICS_DIGEST_MAX_BYTES
        ]

    system_prompt = (
        "You are Zero Factory's Principal AI Systems & Workflow Analyst (a local SQLite replacement for Langfuse). "
        "Analyze the provided AI session telemetry and task friction metrics across specialist agents "
        "(zf-orchestrator, zf-goldfish, zf-builder, zf-reviewer) and boards. "
        "Identify concrete, high-ROI improvements across TWO scopes:\n"
        "1. 'platform': Zero Factory platform improvements (dispatcher rules, prompt/SOUL tuning, turn budgets, "
        "context compression, retry/precommit/anti-slop loops, cache efficiency).\n"
        "2. 'board': Specific board/repository workflow improvements (adding deterministic checks to .zerofactory/precommit.sh, "
        "adding a .zerofactory/prestart.sh worktree bootstrap/codegen/baseline-check script so builders stop burning setup turns, "
        "fixing repeated build/env/tool failures, or refreshing openwiki/ docs).\n"
        "Return ONLY valid JSON with this exact schema:\n"
        "{\n"
        '  "headline": "1 concise operational sentence",\n'
        '  "summary_markdown": "Concise markdown bullets summarizing token efficiency, top hotspots, and key opportunities (reference tasks as [task_id](task://task_id))",\n'
        '  "findings": [\n'
        "    {\n"
        '      "title": "Actionable task-ready title",\n'
        '      "scope": "platform" | "board",\n'
        '      "board_slug": "slug or null if platform",\n'
        '      "category": "zerofactory_platform" | "repo_workflow" | "deterministic_script" | "prompt_tuning" | "token_efficiency",\n'
        '      "severity": "high" | "medium" | "low",\n'
        '      "problem": "What is failing or wasting tokens",\n'
        '      "evidence": "Specific metrics, session IDs, or task IDs from the telemetry",\n'
        '      "suggested_fix": "Concrete engineering change (deterministic script, config, or prompt update)",\n'
        '      "task_ids": ["zf-..."],\n'
        '      "session_ids": ["sess-..."]\n'
        "    }\n"
        "  ]\n"
        "}\n"
        "Be grounded strictly in the provided data. Return at most 6 high-signal findings (fewer if data is sparse)."
    )

    endpoint = (base_url or "https://api.openai.com/v1").rstrip(
        "/"
    ) + "/chat/completions"
    payload = json.dumps(
        {
            "model": model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"Telemetry digest:\n{digest_json}"},
            ],
        }
    ).encode("utf-8")

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if api_key:
        if _is_openai_official_url(endpoint):
            headers["Authorization"] = f"Bearer {api_key}"
        elif not scoped_openai_key or api_key != scoped_openai_key:
            headers["Authorization"] = f"Bearer {api_key}"

    env_timeout = os.environ.get("ZEROFACTORY_SESSION_ANALYTICS_TIMEOUT_SECONDS")
    if env_timeout is not None:
        timeout = float(env_timeout)
    else:
        try:
            from dispatcher.config import get_inactivity_timeout_seconds

            timeout = float(get_inactivity_timeout_seconds())
        except Exception:
            timeout = 900.0
    req = urllib.request.Request(endpoint, data=payload, headers=headers, method="POST")
    opener = urllib.request.build_opener(_SameOriginRedirectHandler())
    try:
        with opener.open(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8", errors="replace")[:200]
        except Exception:
            pass
        raise RuntimeError(
            f"Session analytics LLM request failed (HTTP {e.code}): {err_body or e.reason}"
        )

    choices = body.get("choices") or [{}]
    first_choice = choices[0] if isinstance(choices, list) and choices else {}
    content = ((first_choice.get("message") or {}).get("content", "") or "").strip()
    parsed = _extract_json_object(content)
    if parsed is None:
        if not content:
            raise RuntimeError("Session analytics LLM returned an empty response")
        parsed = {
            "headline": content.splitlines()[0][:180],
            "summary_markdown": content,
            "findings": [],
        }
    return parsed, model


def _run_with_sqlite_retry(fn, *, retries: int = 4, base_delay: float = 0.25):
    """Run a short SQLite write callable with bounded backoff on transient lock contention."""
    for attempt in range(retries):
        try:
            return fn()
        except sqlite3.OperationalError as e:
            if "locked" not in str(e).lower() or attempt >= retries - 1:
                raise
            time.sleep(base_delay * (attempt + 1))


def create_session_analytics_task(
    board_slug: str,
    *,
    window_hours: int | None = None,
    db_path: str | Path | None = None,
    now: int | None = None,
    manual: bool = False,
    actor: str = "cron",
) -> dict[str, Any]:
    """Queue a ``zf-orchestrator`` AI Session Analytics task for ``board_slug`` (idempotent)."""
    now_ts = int(now if now is not None else time.time())
    if not board_slug or board_slug == "all":
        return {
            "ok": False,
            "created": False,
            "error": "board_slug is required to create a board analytics task",
        }

    eff_db = (
        Path(db_path)
        if db_path is not None
        else Path(os.environ.get("ZEROFACTORY_DB") or get_db_path())
    )

    def _op() -> dict[str, Any]:
        if db_path is None:
            init_db()
        conn = sqlite3.connect(str(eff_db), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA busy_timeout=15000;")
        try:
            cursor = conn.cursor()
            b_row = cursor.execute(
                "SELECT slug, COALESCE(enabled, 1) AS enabled FROM boards WHERE slug = ?",
                (board_slug,),
            ).fetchone()
            if not b_row:
                return {
                    "ok": False,
                    "created": False,
                    "error": f"Board '{board_slug}' not found",
                }
            if not bool(b_row["enabled"]):
                return {
                    "ok": True,
                    "skipped": True,
                    "created": False,
                    "reason": "board_disabled",
                    "message": f"Board '{board_slug}' is disabled",
                }

            active = find_active_session_analytics_task(cursor, board_slug)
            if active:
                return {
                    "ok": True,
                    "skipped": True,
                    "created": False,
                    "task_id": active["task_id"],
                    "status": active["status"],
                    "reason": f"active_task:{active['task_id']}:{active['status']}",
                    "message": (
                        f"AI Session Analytics task {active['task_id']} is already "
                        f"{active['status']} for board '{board_slug}'."
                    ),
                }

            cfg = get_board_session_analytics_config(board_slug, cursor)
            hours = _clamp_interval_hours(
                window_hours if window_hours is not None else cfg["interval_hours"],
                DEFAULT_SESSION_ANALYTICS_INTERVAL_HOURS,
            )

            task_id = generate_task_id(board_slug)
            title = (
                f"chore(analytics): analyze AI sessions & workflow for "
                f"{board_slug} ({hours}h)"
            )
            description = (
                f"Periodic AI Session Analytics & Workflow Advisor pass for board `{board_slug}` "
                f"(last {hours}h).\n\n"
                "## Objective\n"
                f"- Inspect local Hermes AI session telemetry, token hotspots, tool errors, and task friction for `{board_slug}`.\n"
                "- Inspect repository workflow scripts (`.zerofactory/prestart.sh`, `.zerofactory/precommit.sh`, `AGENTS.md`, `openwiki/`).\n"
                "- Persist a structured report in **Agents → Summaries** via `hermes zerofactory record-analytics`.\n"
                "- Auto-create up to 3 high-ROI `P3` follow-up tasks in `Human: triage` for concrete board workflow improvements.\n"
                "- Optionally create, tune, or disable board-scoped custom crons via `hermes zerofactory cron` when telemetry reveals a recurring maintenance/monitoring gap.\n"
                "- When platform friction is observed and global `auto_create_github_issues` is enabled, file a sanitized feature request on `hotcode-dev/zerofactory` via `hermes zerofactory request-feature`.\n"
                "- Close this analytics task (`hermes zerofactory move <task_id> done`) without creating a PR."
            )
            meta = {
                "source": SESSION_ANALYTICS_TASK_SOURCE,
                "analytics_only": True,
                "window_hours": hours,
                "board_slug": board_slug,
                "triggered_by": actor,
                "triggered_at": now_ts,
                "manual": bool(manual),
            }
            cursor.execute(
                """
                INSERT INTO tasks (
                    id, board_slug, title, description, status, assignee,
                    priority, skills, tags, metadata, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'todo', 'zf-orchestrator', 'P3', '[]', ?, ?, ?, ?)
                """,
                (
                    task_id,
                    board_slug,
                    title,
                    description,
                    json.dumps(["analytics"]),
                    json.dumps(meta),
                    now_ts,
                    now_ts,
                ),
            )
            cursor.execute(
                """
                INSERT INTO task_activity (task_id, actor, action, details, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    actor,
                    "created",
                    f"Queued AI Session Analytics task ({hours}h window) for board '{board_slug}'",
                    now_ts,
                ),
            )
            cursor.executemany(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                [
                    (
                        f"session_analytics_last_run_at_{board_slug}",
                        str(now_ts),
                        now_ts,
                    ),
                    (f"session_analytics_last_status_{board_slug}", "queued", now_ts),
                    (f"session_analytics_last_error_{board_slug}", "", now_ts),
                ],
            )
            record_cron_run(
                cursor,
                session_analytics_job_id(board_slug),
                "session_analytics",
                board_slug=board_slug,
                status="queued",
                details=f"Queued analytics task {task_id} ({hours}h)",
                started_at=now_ts,
                finished_at=now_ts,
                now=now_ts,
            )
            conn.commit()
            return {
                "ok": True,
                "created": True,
                "skipped": False,
                "task_id": task_id,
                "board_slug": board_slug,
                "window_hours": hours,
                "status": "todo",
                "assignee": "zf-orchestrator",
                "message": (
                    f"Queued AI Session Analytics task {task_id} for board '{board_slug}' ({hours}h)."
                ),
            }
        finally:
            conn.close()

    return _run_with_sqlite_retry(_op)


def record_session_analytics_report(
    *,
    board_slug: str | None = None,
    task_id: str | None = None,
    window_hours: int | None = None,
    headline: str = "",
    summary_markdown: str = "",
    findings: list[dict[str, Any]] | None = None,
    model: str | None = None,
    actor: str = "zf-orchestrator",
    db_path: str | Path | None = None,
    now: int | None = None,
) -> dict[str, Any]:
    """Persist an agent-authored AI Session Analytics report into ``summary_reports``."""
    now_ts = int(now if now is not None else time.time())
    eff_board = (board_slug or "").strip() or None
    if eff_board == "all":
        eff_board = None
    eff_db = (
        Path(db_path)
        if db_path is not None
        else Path(os.environ.get("ZEROFACTORY_DB") or get_db_path())
    )

    def _op() -> dict[str, Any]:
        if db_path is None:
            init_db()
        conn = sqlite3.connect(str(eff_db), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA busy_timeout=15000;")
        try:
            cursor = conn.cursor()
            resolved_board = eff_board
            resolved_hours = window_hours
            if task_id and (not resolved_board or resolved_hours is None):
                t_row = cursor.execute(
                    "SELECT board_slug, metadata FROM tasks WHERE id = ?",
                    (task_id,),
                ).fetchone()
                if t_row:
                    if not resolved_board and t_row["board_slug"]:
                        resolved_board = str(t_row["board_slug"])
                    try:
                        t_meta = json.loads(t_row["metadata"] or "{}")
                        if resolved_hours is None and t_meta.get("window_hours"):
                            resolved_hours = int(t_meta["window_hours"])
                    except Exception:
                        pass

            cfg = (
                get_board_session_analytics_config(resolved_board, cursor)
                if resolved_board
                else get_session_analytics_config(cursor)
            )
            hours = _clamp_interval_hours(
                resolved_hours if resolved_hours is not None else cfg["interval_hours"],
                DEFAULT_SESSION_ANALYTICS_INTERVAL_HOURS,
            )
            window_start = now_ts - hours * 3600

            digest = build_session_analytics_digest(
                conn, window_start, now_ts, board_slug=resolved_board
            )
            total_sessions = int(
                (digest.get("overview") or {}).get("total_sessions") or 0
            )
            valid_boards = {
                str(b.get("board_slug") or "")
                for b in (digest.get("boards") or [])
                if b.get("board_slug")
            }
            if resolved_board:
                valid_boards.add(resolved_board)
            norm_findings = _normalize_analytics_findings(findings or [], valid_boards)
            # Fill board_slug on board-scoped findings if omitted
            if resolved_board:
                for f in norm_findings:
                    if f["scope"] == "board" and not f.get("board_slug"):
                        f["board_slug"] = resolved_board

            eff_headline = str(headline or "").strip() or (
                f"[{resolved_board or 'all'}] Analyzed {total_sessions} sessions ({hours}h): "
                f"{len(norm_findings)} improvement opportunities"
            )
            eff_summary = str(summary_markdown or "").strip() or (
                f"### AI Session Analytics ({resolved_board or 'all'}, {hours}h)\n- {eff_headline}"
            )

            stats = {
                "window_hours": hours,
                "overview": digest["overview"],
                "by_profile": digest["by_profile"],
                "friction_by_action": digest["friction_by_action"],
                "tool_error_counts": digest["tool_error_counts"],
                "findings_count": len(norm_findings),
                "platform_findings_count": sum(
                    1 for f in norm_findings if f["scope"] == "platform"
                ),
                "board_findings_count": sum(
                    1 for f in norm_findings if f["scope"] == "board"
                ),
            }
            payload = {
                "findings": norm_findings,
                "boards": digest["boards"],
                "top_token_sessions": digest["top_token_sessions"][:10],
                "board_filter": resolved_board or "all",
                "board_slug": resolved_board,
                "task_id": task_id,
            }
            cur = cursor.execute(
                """
                INSERT INTO summary_reports (
                    kind, window_hours, window_start, window_end,
                    headline, summary_markdown, stats_json, payload_json,
                    model, status, error, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "session_analytics",
                    hours,
                    window_start,
                    now_ts,
                    eff_headline,
                    eff_summary,
                    json.dumps(stats, ensure_ascii=False),
                    json.dumps(payload, ensure_ascii=False),
                    model or actor,
                    "ok",
                    None,
                    now_ts,
                ),
            )
            report_id = cur.lastrowid

            kv_rows = [
                ("session_analytics_last_run_at", str(now_ts), now_ts),
                ("session_analytics_last_status", "ok", now_ts),
                ("session_analytics_last_error", "", now_ts),
            ]
            if resolved_board:
                kv_rows.extend(
                    [
                        (
                            f"session_analytics_last_run_at_{resolved_board}",
                            str(now_ts),
                            now_ts,
                        ),
                        (
                            f"session_analytics_last_status_{resolved_board}",
                            "ok",
                            now_ts,
                        ),
                        (
                            f"session_analytics_last_error_{resolved_board}",
                            "",
                            now_ts,
                        ),
                    ]
                )
            cursor.executemany(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                kv_rows,
            )
            record_cron_run(
                cursor,
                session_analytics_job_id(resolved_board)
                if resolved_board
                else SESSION_ANALYTICS_JOB_ID,
                "session_analytics",
                board_slug=resolved_board or "",
                status="ok",
                details=f"{total_sessions} sessions, {len(norm_findings)} findings"
                + (f" (task {task_id})" if task_id else ""),
                started_at=now_ts,
                finished_at=int(time.time()),
                now=now_ts,
            )

            if task_id:
                comment_lines = [
                    f"🔬 **[AI Session Analytics Report #{report_id}]** {eff_headline}",
                    "",
                    eff_summary,
                ]
                if norm_findings:
                    comment_lines.append("")
                    comment_lines.append(f"#### Findings ({len(norm_findings)})")
                    for f in norm_findings:
                        scope_tag = (
                            f"board:{f['board_slug']}"
                            if f["scope"] == "board"
                            else "platform"
                        )
                        extra = []
                        if f.get("created_task_id"):
                            extra.append(f"task `{f['created_task_id']}`")
                        if f.get("issue_url"):
                            extra.append(f"issue {f['issue_url']}")
                        suffix = f" ({', '.join(extra)})" if extra else ""
                        comment_lines.append(
                            f"- **[{f['severity'].upper()} / {scope_tag}]** {f['title']}{suffix}"
                        )
                cursor.execute(
                    "INSERT INTO task_comments (task_id, author, body, created_at) VALUES (?, ?, ?, ?)",
                    (task_id, actor, "\n".join(comment_lines), now_ts),
                )
                cursor.execute(
                    "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, ?, ?, ?, ?)",
                    (
                        task_id,
                        actor,
                        "analytics_recorded",
                        f"Saved report #{report_id}: {total_sessions} sessions, {len(norm_findings)} findings",
                        now_ts,
                    ),
                )
            conn.commit()
            return {
                "ok": True,
                "report": {
                    "id": report_id,
                    "kind": "session_analytics",
                    "window_hours": hours,
                    "window_start": window_start,
                    "window_end": now_ts,
                    "headline": eff_headline,
                    "summary_markdown": eff_summary,
                    "stats": stats,
                    "payload": payload,
                    "model": model or actor,
                    "status": "ok",
                    "error": None,
                    "created_at": now_ts,
                },
            }
        finally:
            conn.close()

    return _run_with_sqlite_retry(_op)


def run_session_analytics(
    conn: sqlite3.Connection | None = None,
    *,
    window_hours: int | None = None,
    board_slug: str | None = None,
    force: bool = False,
    now: int | None = None,
    persist: bool = True,
) -> dict[str, Any]:
    """Run inline single-call AI Session Analytics without holding SQLite locks across the LLM call."""
    global _analytics_running
    with _analytics_lock:
        if _analytics_running:
            return {
                "ok": True,
                "skipped": True,
                "reason": "already_running",
                "message": "AI Session Analytics is already running",
            }
        _analytics_running = True

    try:
        if conn is not None:
            return _run_session_analytics_inner(
                conn,
                window_hours=window_hours,
                board_slug=board_slug,
                force=force,
                now=now,
                persist=persist,
            )

        # Phase 1: short read-only snapshot (release DB connection BEFORE the LLM network call!)
        init_db()
        now_ts = int(now if now is not None else time.time())
        with get_db_conn() as read_conn:
            cfg = (
                get_board_session_analytics_config(board_slug, read_conn.cursor())
                if board_slug and board_slug != "all"
                else get_session_analytics_config(read_conn.cursor())
            )
            hours = _clamp_interval_hours(
                window_hours if window_hours is not None else cfg["interval_hours"],
                DEFAULT_SESSION_ANALYTICS_INTERVAL_HOURS,
            )
            window_start = now_ts - hours * 3600
            digest = build_session_analytics_digest(
                read_conn, window_start, now_ts, board_slug=board_slug
            )

        total_sessions = int((digest.get("overview") or {}).get("total_sessions") or 0)
        if not force and total_sessions == 0:
            return {
                "ok": True,
                "skipped": True,
                "reason": "no_new_sessions",
                "message": f"No AI sessions recorded in the last {hours}h (0 tokens spent).",
            }

        valid_boards = {
            str(b.get("board_slug") or "")
            for b in (digest.get("boards") or [])
            if b.get("board_slug")
        }

        # Phase 2: LLM call with NO open SQLite connection
        try:
            llm_res, model = _call_analytics_llm(digest)
            findings = _normalize_analytics_findings(
                llm_res.get("findings"), valid_boards
            )
            headline = str(llm_res.get("headline") or "").strip() or (
                f"Analyzed {total_sessions} sessions ({hours}h): {len(findings)} improvement opportunities"
            )
            summary_md = str(llm_res.get("summary_markdown") or "").strip()
            if not summary_md:
                summary_md = f"### AI Session Analytics ({hours}h)\n- {headline}"

            stats = {
                "window_hours": hours,
                "overview": digest["overview"],
                "by_profile": digest["by_profile"],
                "friction_by_action": digest["friction_by_action"],
                "tool_error_counts": digest["tool_error_counts"],
                "findings_count": len(findings),
                "platform_findings_count": sum(
                    1 for f in findings if f["scope"] == "platform"
                ),
                "board_findings_count": sum(
                    1 for f in findings if f["scope"] == "board"
                ),
            }
            payload = {
                "findings": findings,
                "boards": digest["boards"],
                "top_token_sessions": digest["top_token_sessions"][:10],
                "board_filter": board_slug or "all",
                "board_slug": board_slug
                if (board_slug and board_slug != "all")
                else None,
            }

            # Phase 3: short write transaction with retry
            report_id: int | None = None
            if persist:

                def _write_ok() -> int | None:
                    with get_db_conn() as wconn:
                        cur = wconn.cursor()
                        c_ins = cur.execute(
                            """
                            INSERT INTO summary_reports (
                                kind, window_hours, window_start, window_end,
                                headline, summary_markdown, stats_json, payload_json,
                                model, status, error, created_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                "session_analytics",
                                hours,
                                window_start,
                                now_ts,
                                headline,
                                summary_md,
                                json.dumps(stats, ensure_ascii=False),
                                json.dumps(payload, ensure_ascii=False),
                                model,
                                "ok",
                                None,
                                now_ts,
                            ),
                        )
                        rid = c_ins.lastrowid
                        kv = [
                            ("session_analytics_last_run_at", str(now_ts), now_ts),
                            ("session_analytics_last_status", "ok", now_ts),
                            ("session_analytics_last_error", "", now_ts),
                        ]
                        if board_slug and board_slug != "all":
                            kv.extend(
                                [
                                    (
                                        f"session_analytics_last_run_at_{board_slug}",
                                        str(now_ts),
                                        now_ts,
                                    ),
                                    (
                                        f"session_analytics_last_status_{board_slug}",
                                        "ok",
                                        now_ts,
                                    ),
                                    (
                                        f"session_analytics_last_error_{board_slug}",
                                        "",
                                        now_ts,
                                    ),
                                ]
                            )
                        cur.executemany(
                            "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                            kv,
                        )
                        record_cron_run(
                            cur,
                            session_analytics_job_id(board_slug)
                            if (board_slug and board_slug != "all")
                            else SESSION_ANALYTICS_JOB_ID,
                            "session_analytics",
                            board_slug=board_slug
                            if (board_slug and board_slug != "all")
                            else "",
                            status="ok",
                            details=f"{total_sessions} sessions, {len(findings)} findings",
                            started_at=now_ts,
                            finished_at=int(time.time()),
                            now=now_ts,
                        )
                        wconn.commit()
                        return rid

                report_id = _run_with_sqlite_retry(_write_ok)

            return {
                "ok": True,
                "report": {
                    "id": report_id,
                    "kind": "session_analytics",
                    "window_hours": hours,
                    "window_start": window_start,
                    "window_end": now_ts,
                    "headline": headline,
                    "summary_markdown": summary_md,
                    "stats": stats,
                    "payload": payload,
                    "model": model,
                    "status": "ok",
                    "error": None,
                    "created_at": now_ts,
                },
            }
        except Exception as e:
            err_msg = str(e)[:400]
            _log.warning("AI Session Analytics failed: %s", err_msg)
            if persist:

                def _write_err() -> None:
                    with get_db_conn() as wconn:
                        cur = wconn.cursor()
                        kv = [
                            ("session_analytics_last_run_at", str(now_ts), now_ts),
                            ("session_analytics_last_status", "failed", now_ts),
                            ("session_analytics_last_error", err_msg, now_ts),
                        ]
                        if board_slug and board_slug != "all":
                            kv.extend(
                                [
                                    (
                                        f"session_analytics_last_run_at_{board_slug}",
                                        str(now_ts),
                                        now_ts,
                                    ),
                                    (
                                        f"session_analytics_last_status_{board_slug}",
                                        "failed",
                                        now_ts,
                                    ),
                                    (
                                        f"session_analytics_last_error_{board_slug}",
                                        err_msg,
                                        now_ts,
                                    ),
                                ]
                            )
                        cur.executemany(
                            "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                            kv,
                        )
                        record_cron_run(
                            cur,
                            session_analytics_job_id(board_slug)
                            if (board_slug and board_slug != "all")
                            else SESSION_ANALYTICS_JOB_ID,
                            "session_analytics",
                            board_slug=board_slug
                            if (board_slug and board_slug != "all")
                            else "",
                            status="failed",
                            details=err_msg[:200],
                            started_at=now_ts,
                            finished_at=int(time.time()),
                            now=now_ts,
                        )
                        wconn.commit()

                try:
                    _run_with_sqlite_retry(_write_err)
                except Exception:
                    pass
            return {
                "ok": False,
                "error": err_msg,
            }
    finally:
        with _analytics_lock:
            _analytics_running = False


def _run_session_analytics_inner(
    conn: sqlite3.Connection,
    *,
    window_hours: int | None,
    board_slug: str | None,
    force: bool,
    now: int | None,
    persist: bool,
) -> dict[str, Any]:
    cursor = conn.cursor()
    now_ts = int(now if now is not None else time.time())
    cfg = get_session_analytics_config(cursor)
    hours = _clamp_interval_hours(
        window_hours if window_hours is not None else cfg["interval_hours"],
        DEFAULT_SESSION_ANALYTICS_INTERVAL_HOURS,
    )
    window_start = now_ts - hours * 3600

    try:
        digest = build_session_analytics_digest(
            conn, window_start, now_ts, board_slug=board_slug
        )
        total_sessions = int((digest.get("overview") or {}).get("total_sessions") or 0)
        if not force and total_sessions == 0:
            return {
                "ok": True,
                "skipped": True,
                "reason": "no_new_sessions",
                "message": f"No AI sessions recorded in the last {hours}h (0 tokens spent).",
            }

        valid_boards = {
            str(b.get("board_slug") or "")
            for b in (digest.get("boards") or [])
            if b.get("board_slug")
        }

        llm_res, model = _call_analytics_llm(digest)
        findings = _normalize_analytics_findings(llm_res.get("findings"), valid_boards)
        headline = str(llm_res.get("headline") or "").strip() or (
            f"Analyzed {total_sessions} sessions ({hours}h): {len(findings)} improvement opportunities"
        )
        summary_md = str(llm_res.get("summary_markdown") or "").strip()
        if not summary_md:
            summary_md = f"### AI Session Analytics ({hours}h)\n- {headline}"

        stats = {
            "window_hours": hours,
            "overview": digest["overview"],
            "by_profile": digest["by_profile"],
            "friction_by_action": digest["friction_by_action"],
            "tool_error_counts": digest["tool_error_counts"],
            "findings_count": len(findings),
            "platform_findings_count": sum(
                1 for f in findings if f["scope"] == "platform"
            ),
            "board_findings_count": sum(1 for f in findings if f["scope"] == "board"),
        }
        payload = {
            "findings": findings,
            "boards": digest["boards"],
            "top_token_sessions": digest["top_token_sessions"][:10],
            "board_filter": board_slug or "all",
        }
        report_id: int | None = None
        if persist:
            cur = cursor.execute(
                """
                INSERT INTO summary_reports (
                    kind, window_hours, window_start, window_end,
                    headline, summary_markdown, stats_json, payload_json,
                    model, status, error, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "session_analytics",
                    hours,
                    window_start,
                    now_ts,
                    headline,
                    summary_md,
                    json.dumps(stats, ensure_ascii=False),
                    json.dumps(payload, ensure_ascii=False),
                    model,
                    "ok",
                    None,
                    now_ts,
                ),
            )
            report_id = cur.lastrowid
            cursor.executemany(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                [
                    ("session_analytics_last_run_at", str(now_ts), now_ts),
                    ("session_analytics_last_status", "ok", now_ts),
                    ("session_analytics_last_error", "", now_ts),
                ],
            )
            record_cron_run(
                cursor,
                SESSION_ANALYTICS_JOB_ID,
                "session_analytics",
                board_slug=board_slug if (board_slug and board_slug != "all") else "",
                status="ok",
                details=f"{total_sessions} sessions, {len(findings)} findings",
                started_at=now_ts,
                finished_at=int(time.time()),
                now=now_ts,
            )

        return {
            "ok": True,
            "report": {
                "id": report_id,
                "kind": "session_analytics",
                "window_hours": hours,
                "window_start": window_start,
                "window_end": now_ts,
                "headline": headline,
                "summary_markdown": summary_md,
                "stats": stats,
                "payload": payload,
                "model": model,
                "status": "ok",
                "error": None,
                "created_at": now_ts,
            },
        }
    except Exception as e:
        err_msg = str(e)[:400]
        _log.warning("AI Session Analytics failed: %s", err_msg)
        if persist:
            cursor.executemany(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                [
                    ("session_analytics_last_run_at", str(now_ts), now_ts),
                    ("session_analytics_last_status", "failed", now_ts),
                    ("session_analytics_last_error", err_msg, now_ts),
                ],
            )
            record_cron_run(
                cursor,
                SESSION_ANALYTICS_JOB_ID,
                "session_analytics",
                board_slug=board_slug if (board_slug and board_slug != "all") else "",
                status="failed",
                details=err_msg[:200],
                started_at=now_ts,
                finished_at=int(time.time()),
                now=now_ts,
            )
        return {
            "ok": False,
            "error": err_msg,
        }


def spawn_session_analytics_background(
    *,
    db_path: str | Path | None = None,
    window_hours: int | None = None,
    board_slug: str | None = None,
    force: bool = False,
) -> bool:
    """Spawn AI Session Analytics in a daemon thread so the dispatcher loop never blocks."""
    if is_session_analytics_running():
        return False

    def _worker() -> None:
        try:
            if db_path is not None:
                with sqlite3.connect(str(db_path), timeout=15.0) as conn:
                    conn.row_factory = sqlite3.Row
                    run_session_analytics(
                        conn,
                        window_hours=window_hours,
                        board_slug=board_slug,
                        force=force,
                        persist=True,
                    )
                    conn.commit()
            else:
                run_session_analytics(
                    window_hours=window_hours,
                    board_slug=board_slug,
                    force=force,
                    persist=True,
                )
        except Exception as e:
            _log.warning("Background session analytics thread failed: %s", e)

    t = threading.Thread(target=_worker, name="zf-session-analytics", daemon=True)
    t.start()
    return True


# --- Query Helpers for API Routes --------------------------------------------


def get_latest_summary_report(
    conn: sqlite3.Connection,
    kind: str = "overview_summary",
) -> dict[str, Any] | None:
    try:
        row = conn.execute(
            """
            SELECT * FROM summary_reports
            WHERE kind = ?
            ORDER BY created_at DESC, id DESC
            LIMIT 1
            """,
            (kind,),
        ).fetchone()
        return _deserialize_report(row) if row else None
    except Exception:
        return None


def get_latest_analytics_improvements(
    conn: sqlite3.Connection,
    board: str | None = None,
) -> dict[str, Any] | None:
    """Return latest AI Session Analytics improvements for ``board`` (or latest per board for ``all``).

    Returns ``None`` when no actionable findings are available so the Board Overview
    only surfaces AI Analytics when there is an improvement to review.
    """
    reports, _ = list_summary_reports(
        conn, kind="session_analytics", limit=50, offset=0
    )
    if not reports:
        return None

    def _rep_board(rep: dict[str, Any]) -> str:
        payload = rep.get("payload") or {}
        b = str(payload.get("board_slug") or payload.get("board_filter") or "").strip()
        return "" if b == "all" else b

    if board and board != "all":
        target = next((r for r in reports if _rep_board(r) == board), None)
        if not target:
            return None
        payload = target.get("payload") or {}
        findings = [
            dict(f, report_board=board)
            for f in (payload.get("findings") or [])
            if isinstance(f, dict)
            and not (
                f.get("scope") == "board"
                and f.get("board_slug")
                and f.get("board_slug") != board
            )
        ]
        if not findings:
            return None
        return {
            "report_id": target.get("id"),
            "board_slug": board,
            "headline": target.get("headline") or "",
            "created_at": target.get("created_at"),
            "window_hours": target.get("window_hours") or 24,
            "task_id": payload.get("task_id"),
            "findings": findings,
        }

    # Global ("all") view: keep only the latest report per board so resolved boards clear automatically.
    latest_by_board: dict[str, dict[str, Any]] = {}
    for rep in reports:
        b = _rep_board(rep)
        if b not in latest_by_board:
            latest_by_board[b] = rep

    # Prefer per-board reports when present so legacy unscoped reports don't linger.
    per_board = {k: v for k, v in latest_by_board.items() if k}
    selected = list(per_board.values()) if per_board else list(latest_by_board.values())

    findings: list[dict[str, Any]] = []
    boards_with_findings: list[str] = []
    newest_rep: dict[str, Any] | None = None
    for rep in selected:
        payload = rep.get("payload") or {}
        rb = _rep_board(rep)
        rep_findings = [
            dict(f, report_board=rb or f.get("board_slug") or "")
            for f in (payload.get("findings") or [])
            if isinstance(f, dict)
        ]
        if not rep_findings:
            continue
        if newest_rep is None:
            newest_rep = rep
        if rb and rb not in boards_with_findings:
            boards_with_findings.append(rb)
        findings.extend(rep_findings)

    if not findings or newest_rep is None:
        return None

    newest_payload = newest_rep.get("payload") or {}
    return {
        "report_id": newest_rep.get("id"),
        "board_slug": "all",
        "boards_with_improvements": boards_with_findings,
        "headline": newest_rep.get("headline") or "",
        "created_at": newest_rep.get("created_at"),
        "window_hours": newest_rep.get("window_hours") or 24,
        "task_id": newest_payload.get("task_id"),
        "findings": findings,
    }


def list_summary_reports(
    conn: sqlite3.Connection,
    *,
    kind: str = "all",
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    where = "WHERE 1=1"
    params: list[Any] = []
    if kind and kind != "all":
        where += " AND kind = ?"
        params.append(kind)
    try:
        total = int(
            conn.execute(
                f"SELECT COUNT(*) FROM summary_reports {where}", params
            ).fetchone()[0]
        )
        rows = conn.execute(
            f"""
            SELECT * FROM summary_reports {where}
            ORDER BY created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, max(1, min(100, int(limit))), max(0, int(offset))],
        ).fetchall()
        return [_deserialize_report(r) for r in rows], total
    except Exception:
        return [], 0

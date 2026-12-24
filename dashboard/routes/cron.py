"""Zero Factory Dashboard — Periodic automation and cron routes (/cron).

Clean, native implementation connecting the UI and CLI directly to Zero Factory's
dispatcher, scanner, and SQLite storage without external cron daemons or private
Hermes core imports.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

_PLUGIN_ROOT = str(Path(__file__).resolve().parent.parent.parent)
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)
_DASHBOARD_ROOT = str(Path(__file__).resolve().parent.parent)
if _DASHBOARD_ROOT not in sys.path:
    sys.path.insert(0, _DASHBOARD_ROOT)

from fastapi import APIRouter, HTTPException

try:
    from ..db import get_db_conn, init_db, row_to_dict
    from ..memory_service import (
        AUTO_REFLECT_DEFAULT_COOLDOWN_HOURS,
        evaluate_auto_reflect_wake_gate,
        get_active_reflect_boards,
        get_auto_reflect_config,
        spawn_board_auto_reflect,
    )
    from ..openwiki_service import (
        OPENWIKI_DEFAULT_COOLDOWN_HOURS,
        evaluate_openwiki_wake_gate,
        get_openwiki_cron_config,
        run_openwiki_sync_for_board,
    )
    from ..models import (
        CronAddRequest,
        CronJobUpdate,
        CronRemoveRequest,
        CronToggleRequest,
    )
except (ImportError, ValueError):
    from db import get_db_conn, init_db, row_to_dict  # type: ignore
    from memory_service import (  # type: ignore
        AUTO_REFLECT_DEFAULT_COOLDOWN_HOURS,
        evaluate_auto_reflect_wake_gate,
        get_active_reflect_boards,
        get_auto_reflect_config,
        spawn_board_auto_reflect,
    )
    from openwiki_service import (  # type: ignore
        OPENWIKI_DEFAULT_COOLDOWN_HOURS,
        evaluate_openwiki_wake_gate,
        get_openwiki_cron_config,
        run_openwiki_sync_for_board,
    )
    from models import (  # type: ignore
        CronAddRequest,
        CronJobUpdate,
        CronRemoveRequest,
        CronToggleRequest,
    )

try:
    from dispatcher.config import (
        DEFAULT_MAX_CONCURRENT_LLM_WORKERS,
        DISPATCH_INTERVAL_SECONDS,
        _last_idle_scan_times,
        _last_idle_sha_check_times,
    )
    from dispatcher.scanner import (
        DEFAULT_IDLE_SCAN_COOLDOWN_MINUTES,
        DEFAULT_IDLE_SCAN_MAX_TODO,
        PO_IDEATION_DEFAULT_INTERVAL_HOURS,
        PO_IDEATION_MAX_INTERVAL_HOURS,
        PO_IDEATION_MIN_INTERVAL_HOURS,
        _active_po_ideations,
        _active_scanners,
        _global_llm_occupancy,
        evaluate_idle_scan_wake_gate,
        evaluate_po_wake_gate,
        get_active_po_ideation_pids,
        get_active_scanner_pids,
        get_po_ideation_config,
        get_scanner_cron_config,
        kill_board_po_ideation,
        kill_board_scanner,
        spawn_board_po_ideation,
        spawn_board_scanner,
    )
    from dispatcher.scheduler import run_dispatch_cycle
    from dispatcher.worktree import resolve_task_repo_path
    from settings import load_settings
except Exception:
    try:
        from ...dispatcher.config import (
            DEFAULT_MAX_CONCURRENT_LLM_WORKERS,
            DISPATCH_INTERVAL_SECONDS,
            _last_idle_scan_times,
            _last_idle_sha_check_times,
        )
        from ...dispatcher.scanner import (
            DEFAULT_IDLE_SCAN_COOLDOWN_MINUTES,
            DEFAULT_IDLE_SCAN_MAX_TODO,
            PO_IDEATION_DEFAULT_INTERVAL_HOURS,
            PO_IDEATION_MAX_INTERVAL_HOURS,
            PO_IDEATION_MIN_INTERVAL_HOURS,
            _active_po_ideations,
            _active_scanners,
            _global_llm_occupancy,
            evaluate_idle_scan_wake_gate,
            evaluate_po_wake_gate,
            get_active_po_ideation_pids,
            get_active_scanner_pids,
            get_po_ideation_config,
            get_scanner_cron_config,
            kill_board_po_ideation,
            kill_board_scanner,
            spawn_board_po_ideation,
            spawn_board_scanner,
        )
        from ...dispatcher.scheduler import run_dispatch_cycle
        from ...dispatcher.worktree import resolve_task_repo_path
        from ...settings import load_settings
    except Exception:
        DISPATCH_INTERVAL_SECONDS = 30
        DEFAULT_MAX_CONCURRENT_LLM_WORKERS = 3
        DEFAULT_IDLE_SCAN_COOLDOWN_MINUTES = 15
        DEFAULT_IDLE_SCAN_MAX_TODO = 2
        PO_IDEATION_DEFAULT_INTERVAL_HOURS = 24
        PO_IDEATION_MIN_INTERVAL_HOURS = 6
        PO_IDEATION_MAX_INTERVAL_HOURS = 168
        _active_scanners = {}  # type: ignore
        _active_po_ideations = {}  # type: ignore
        _last_idle_scan_times = {}  # type: ignore
        _last_idle_sha_check_times = {}  # type: ignore
        _global_llm_occupancy = lambda active: active  # type: ignore
        get_active_scanner_pids = lambda: {}  # type: ignore
        get_active_po_ideation_pids = lambda: {}  # type: ignore
        kill_board_scanner = lambda slug: True  # type: ignore
        kill_board_po_ideation = lambda slug: True  # type: ignore
        get_scanner_cron_config = None  # type: ignore
        get_po_ideation_config = None  # type: ignore
        evaluate_idle_scan_wake_gate = None  # type: ignore
        evaluate_po_wake_gate = None  # type: ignore
        spawn_board_scanner = None  # type: ignore
        spawn_board_po_ideation = None  # type: ignore
        resolve_task_repo_path = None  # type: ignore
        run_dispatch_cycle = None  # type: ignore
        load_settings = None  # type: ignore

try:
    from profile_manager import ensure_script_files
except Exception:
    try:
        from ..profile_manager import ensure_script_files  # type: ignore
    except Exception:

        def ensure_script_files(*args, **kwargs):  # type: ignore
            return {"copied": []}


try:
    from ...paths import get_hermes_home
except (ImportError, ValueError):
    from paths import get_hermes_home  # type: ignore


_log = logging.getLogger(__name__)

router = APIRouter()


def list_builtin_jobs(
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """List all periodic automation / cron jobs across Zero Factory.

    Registry-merged: builtins registered in the Hermes cron store are augmented
    by id and custom registry jobs are appended (see _merge_cron_registry).
    """
    init_db()
    if conn is None:
        with get_db_conn() as c:
            jobs = _list_builtin_jobs_with_conn(c)
    else:
        jobs = _list_builtin_jobs_with_conn(conn)
    return _merge_cron_registry(jobs)


DAILY_STATS_DEFAULT_INTERVAL_HOURS = 24


def get_daily_stats_config(
    *,
    cursor: Optional[sqlite3.Cursor] = None,
    raw_settings: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Read durable daily-stats configuration and runtime state from SQLite settings."""
    raw: Dict[str, str] = {}
    if raw_settings is not None:
        raw = raw_settings
    elif cursor is not None:
        try:
            for row in cursor.execute("SELECT key, value FROM settings").fetchall():
                raw[str(row[0])] = str(row[1])
        except Exception:
            pass
    else:
        try:
            with get_db_conn() as conn:
                for row in conn.execute("SELECT key, value FROM settings").fetchall():
                    raw[str(row[0])] = str(row[1])
        except Exception:
            pass

    enabled_raw = raw.get("cron_enabled_zero-factory-daily-stats")
    enabled = (
        True
        if enabled_raw is None
        else enabled_raw.strip().lower() in ("1", "true", "yes")
    )
    try:
        interval_hours = max(
            1,
            min(
                168,
                int(
                    raw.get(
                        "daily_stats_interval_hours",
                        str(DAILY_STATS_DEFAULT_INTERVAL_HOURS),
                    )
                ),
            ),
        )
    except (TypeError, ValueError):
        interval_hours = DAILY_STATS_DEFAULT_INTERVAL_HOURS
    try:
        last_run_at = max(0, int(raw.get("daily_stats_last_run_at", "0")))
    except (TypeError, ValueError):
        last_run_at = 0

    return {
        "enabled": enabled,
        "interval_hours": interval_hours,
        "last_run_at": last_run_at,
        "last_status": str(raw.get("daily_stats_last_status", "")).strip(),
        "last_error": str(raw.get("daily_stats_last_error", "")).strip(),
        "last_summary": str(raw.get("daily_stats_last_summary", "")).strip(),
    }


def evaluate_daily_stats_wake_gate(
    cursor: sqlite3.Cursor, now: int
) -> tuple[bool, str]:
    """Zero-token SQLite wake-gate deciding whether daily activity stats should run."""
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

    cfg = get_daily_stats_config(cursor=cursor)
    if not cfg["enabled"]:
        return False, "disabled"

    try:
        active_boards = int(
            cursor.execute(
                "SELECT COUNT(*) FROM boards WHERE COALESCE(enabled, 1) != 0"
            ).fetchone()[0]
            or 0
        )
    except Exception:
        try:
            active_boards = int(
                cursor.execute("SELECT COUNT(*) FROM boards").fetchone()[0] or 0
            )
        except Exception:
            active_boards = 0
    if active_boards == 0:
        return False, "no_active_boards"

    last_run_at = int(cfg["last_run_at"] or 0)
    cooldown_sec = int(cfg["interval_hours"]) * 3600
    if last_run_at > 0 and (now - last_run_at) < cooldown_sec:
        return False, "cooldown"

    return True, ""


def _write_daily_stats_kv(
    *,
    last_run_at: int,
    status: str,
    error: str = "",
    summary: str = "",
    db_path: str | Path | None = None,
) -> None:
    """Persist durable daily-stats execution status into SQLite settings KV."""
    pairs = (
        ("daily_stats_last_run_at", str(last_run_at), last_run_at),
        ("daily_stats_last_status", status, last_run_at),
        ("daily_stats_last_error", error[:500], last_run_at),
        ("daily_stats_last_summary", summary[:500], last_run_at),
    )
    sql = (
        "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at"
    )
    try:
        if db_path is not None:
            eff_db = Path(db_path)
            if not eff_db.exists():
                return
            with sqlite3.connect(str(eff_db), timeout=5.0) as conn:
                conn.execute("PRAGMA busy_timeout=5000;")
                conn.executemany(sql, pairs)
                conn.commit()
        else:
            with get_db_conn() as conn:
                conn.executemany(sql, pairs)
                conn.commit()
    except Exception:
        pass


def run_daily_stats_job(
    *, db_path: str | Path | None = None, now: int | None = None
) -> Dict[str, Any]:
    """Compute deterministic 24-hour activity stats via scripts/zf_daily_stats.py and record durable status."""
    eff_now = int(now if now is not None else time.time())
    try:
        from scripts.zf_daily_stats import collect_daily_stats

        eff_db = Path(db_path) if db_path is not None else None
        snapshot = collect_daily_stats(db_path=eff_db, now=eff_now)
        if not snapshot.get("ok"):
            err = str(snapshot.get("error") or "Failed to compute daily stats")
            _write_daily_stats_kv(
                last_run_at=eff_now, status="error", error=err, db_path=db_path
            )
            return {"ok": False, "error": err}

        total = int(snapshot.get("total") or 0)
        done_24h = len(snapshot.get("completed_24h") or [])
        blocked = len(snapshot.get("blocked_tasks") or [])
        running = len(snapshot.get("running_tasks") or [])
        boards_cnt = len(snapshot.get("boards") or [])
        summary = (
            f"Daily stats computed: {total} total tasks, {done_24h} done (24h), "
            f"{blocked} blocked, {running} running across {boards_cnt} active board(s)"
        )
        _write_daily_stats_kv(
            last_run_at=eff_now,
            status="ok",
            error="",
            summary=summary,
            db_path=db_path,
        )
        return {
            "ok": True,
            "message": summary,
            "stats": {
                "total": total,
                "completed_24h": done_24h,
                "blocked": blocked,
                "running": running,
                "active_boards": boards_cnt,
            },
        }
    except Exception as e:
        err = f"Daily stats error: {e}"
        _write_daily_stats_kv(
            last_run_at=eff_now, status="error", error=err, db_path=db_path
        )
        return {"ok": False, "error": err}


def _list_builtin_jobs_with_conn(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    jobs: List[Dict[str, Any]] = []
    cursor = conn.cursor()

    raw_settings: Dict[str, str] = {}
    try:
        for row in cursor.execute("SELECT key, value FROM settings").fetchall():
            raw_settings[str(row[0])] = str(row[1])
    except Exception:
        pass

    def _is_job_enabled(job_id: str, default: bool = True) -> bool:
        val = raw_settings.get(f"cron_enabled_{job_id}")
        if val is not None:
            return val.strip().lower() in ("1", "true", "yes")
        return default

    now_ts = int(time.time())

    # 1. Core watchdog & dispatcher job
    queue_enabled = _is_job_enabled("zero-factory-task-queue-check", default=True)
    try:
        wq_last_ts = max(0, int(raw_settings.get("task_queue_check_last_run_at", "0")))
    except (TypeError, ValueError):
        wq_last_ts = 0
    wq_last_iso = (
        datetime.fromtimestamp(wq_last_ts, tz=timezone.utc).isoformat()
        if wq_last_ts > 0
        else None
    )
    wq_last_status = str(
        raw_settings.get("task_queue_check_last_status", "")
    ).strip() or ("ok" if wq_last_iso else "idle")
    wq_last_error = (
        str(raw_settings.get("task_queue_check_last_error", "")).strip() or None
    )
    jobs.append(
        {
            "id": "zero-factory-task-queue-check",
            "name": "Task Queue Watchdog & Dispatcher",
            "category": "core",
            "description": (
                "Audits active worker processes, reaps stuck jobs, dispatches queued work, "
                "and evaluates all built-in periodic cron wake-gates"
            ),
            "schedule": {"kind": "interval", "seconds": DISPATCH_INTERVAL_SECONDS},
            "schedule_display": f"Every {DISPATCH_INTERVAL_SECONDS}s",
            "enabled": queue_enabled,
            "state": "active" if queue_enabled else "paused",
            "last_status": wq_last_status,
            "last_error": wq_last_error,
            "suppression_reason": None if queue_enabled else "disabled",
            "last_run_at": wq_last_iso,
        }
    )

    # 2. Daily activity stats
    ds_cfg = get_daily_stats_config(raw_settings=raw_settings)
    stats_enabled = bool(ds_cfg["enabled"])
    ds_interval_h = int(ds_cfg["interval_hours"])
    ds_last_ts = int(ds_cfg["last_run_at"] or 0)
    ds_last_iso = (
        datetime.fromtimestamp(ds_last_ts, tz=timezone.utc).isoformat()
        if ds_last_ts > 0
        else None
    )
    ds_last_status = ds_cfg["last_status"] or ("ok" if ds_last_iso else "idle")
    ds_last_error = ds_cfg["last_error"] or None
    ds_suppression_reason: str | None = None
    try:
        ds_ok, ds_skip = evaluate_daily_stats_wake_gate(cursor, now_ts)
        if not ds_ok and ds_skip:
            ds_suppression_reason = ds_skip
    except Exception:
        ds_suppression_reason = None if stats_enabled else "disabled"

    jobs.append(
        {
            "id": "zero-factory-daily-stats",
            "name": "Daily Activity Statistics",
            "category": "core",
            "description": "Aggregates 24h task velocity, blockers, and agent activity snapshots",
            "schedule": (
                {"kind": "cron", "expr": "0 9 * * *"}
                if ds_interval_h == DAILY_STATS_DEFAULT_INTERVAL_HOURS
                else {
                    "kind": "interval",
                    "hours": ds_interval_h,
                    "minutes": ds_interval_h * 60,
                }
            ),
            "schedule_display": (
                "Daily 09:00"
                if ds_interval_h == DAILY_STATS_DEFAULT_INTERVAL_HOURS
                else f"Every {ds_interval_h}h (wake-gated)"
            ),
            "enabled": stats_enabled,
            "state": "scheduled" if stats_enabled else "paused",
            "last_status": ds_last_status,
            "last_error": ds_last_error,
            "suppression_reason": ds_suppression_reason,
            "last_run_at": ds_last_iso,
        }
    )

    # 3. Per-board improvement scanners and openwiki sync (active boards only)
    try:
        try:
            cursor.execute(
                "SELECT slug, description, COALESCE(enabled, 1) AS enabled, "
                "COALESCE(max_concurrent_running, 1) AS max_concurrent_running "
                "FROM boards WHERE COALESCE(enabled, 1) != 0 ORDER BY slug ASC"
            )
        except Exception:
            cursor.execute("SELECT slug, description FROM boards ORDER BY slug ASC")
        boards = cursor.fetchall()
    except Exception:
        boards = []

    active_pids = get_active_scanner_pids() if get_active_scanner_pids else {}
    active_po_pids = (
        get_active_po_ideation_pids() if get_active_po_ideation_pids else {}
    )

    for b in boards:
        b_dict = (
            row_to_dict(b)
            if hasattr(b, "keys")
            else {"slug": b[0], "description": b[1]}
        )
        slug = b_dict.get("slug")
        if not slug:
            continue
        if not bool(b_dict.get("enabled", 1)):
            continue

        if get_scanner_cron_config:
            try:
                scanner_cfg = get_scanner_cron_config(slug, cursor=cursor)
            except Exception:
                scanner_cfg = {
                    "enabled": False,
                    "scan_on_idle": False,
                    "idle_scan_cooldown_minutes": DEFAULT_IDLE_SCAN_COOLDOWN_MINUTES,
                    "idle_scan_max_todo": DEFAULT_IDLE_SCAN_MAX_TODO,
                    "last_run_timestamp": 0,
                }
        else:
            scanner_cfg = {
                "enabled": False,
                "scan_on_idle": False,
                "idle_scan_cooldown_minutes": DEFAULT_IDLE_SCAN_COOLDOWN_MINUTES,
                "idle_scan_max_todo": DEFAULT_IDLE_SCAN_MAX_TODO,
                "last_run_timestamp": 0,
            }

        is_running = slug in active_pids or slug in _active_scanners
        is_enabled = scanner_cfg.get("enabled", False) and scanner_cfg.get(
            "scan_on_idle", False
        )
        last_run_ts = int(scanner_cfg.get("last_run_timestamp") or 0)
        last_run = (
            datetime.fromtimestamp(last_run_ts, tz=timezone.utc).isoformat()
            if last_run_ts > 0
            else None
        )
        cooldown = scanner_cfg.get(
            "idle_scan_cooldown_minutes", DEFAULT_IDLE_SCAN_COOLDOWN_MINUTES
        )
        max_todo = scanner_cfg.get("idle_scan_max_todo", DEFAULT_IDLE_SCAN_MAX_TODO)
        scanner_last_status = (
            "running"
            if is_running
            else (scanner_cfg.get("last_status") or ("ok" if last_run else "idle"))
        )
        scanner_last_error = scanner_cfg.get("last_error") or None
        scanner_noop_streak = int(scanner_cfg.get("noop_streak") or 0)
        scanner_suppression_reason: str | None = None
        if not is_running and evaluate_idle_scan_wake_gate:
            try:
                board_mcr = max(1, int(b_dict.get("max_concurrent_running") or 1))
                running_on_board = cursor.execute(
                    "SELECT COUNT(*) FROM tasks WHERE board_slug = ? AND status = 'running'",
                    (slug,),
                ).fetchone()[0]
                todo_on_board = cursor.execute(
                    "SELECT COUNT(*) FROM tasks WHERE board_slug = ? AND status = 'todo'",
                    (slug,),
                ).fetchone()[0]
                gate_ok, skip_reason, _, _ = evaluate_idle_scan_wake_gate(
                    cursor,
                    slug,
                    now_ts,
                    running_on_board,
                    board_mcr,
                    todo_on_board,
                    skip_git_probe=True,
                )
                if not gate_ok and skip_reason:
                    scanner_suppression_reason = skip_reason
            except Exception:
                scanner_suppression_reason = None

        jobs.append(
            {
                "id": f"zero-factory-improvement-scanner-{slug}",
                "name": f"{slug}: Improvement Scanner",
                "category": "scanner",
                "description": f"Autonomously scans {slug} for technical debt and creates tasks using Ponytail principles",
                "schedule": {"kind": "idle", "minutes": cooldown},
                "schedule_display": f"On Idle ({cooldown}m cooldown)",
                "enabled": is_enabled,
                "scan_on_idle": scanner_cfg.get("scan_on_idle", False),
                "idle_scan_cooldown_minutes": cooldown,
                "idle_scan_max_todo": max_todo,
                "state": "running"
                if is_running
                else ("active" if is_enabled else "paused"),
                "status": "running" if is_running else "idle",
                "last_status": scanner_last_status,
                "last_error": scanner_last_error,
                "noop_streak": scanner_noop_streak,
                "suppression_reason": scanner_suppression_reason,
                "last_run_at": last_run,
                "workdir": slug,
            }
        )

        # Scheduled PO Ideation job (per-board opt-in)
        if get_po_ideation_config:
            try:
                po_cfg = get_po_ideation_config(slug, cursor=cursor)
            except Exception:
                po_cfg = {
                    "enabled": False,
                    "interval_hours": PO_IDEATION_DEFAULT_INTERVAL_HOURS,
                    "last_run_at": 0,
                    "last_status": "",
                    "last_error": "",
                }
        else:
            po_cfg = {
                "enabled": False,
                "interval_hours": PO_IDEATION_DEFAULT_INTERVAL_HOURS,
                "last_run_at": 0,
                "last_status": "",
                "last_error": "",
            }
        po_running = slug in active_po_pids or slug in _active_po_ideations
        po_enabled = bool(po_cfg.get("enabled", False))
        po_interval = int(
            po_cfg.get("interval_hours", PO_IDEATION_DEFAULT_INTERVAL_HOURS)
        )
        po_last_ts = int(po_cfg.get("last_run_at") or 0)
        po_last_iso = (
            datetime.fromtimestamp(po_last_ts, tz=timezone.utc).isoformat()
            if po_last_ts > 0
            else None
        )
        po_last_status = (
            "running" if po_running else (po_cfg.get("last_status") or ("idle"))
        )
        po_last_error = po_cfg.get("last_error") or None
        suppression_reason: str | None = None
        if not po_running and evaluate_po_wake_gate:
            try:
                gate_ok, skip_reason = evaluate_po_wake_gate(
                    cursor, slug, now_ts, manual=False
                )
                if not gate_ok and skip_reason:
                    suppression_reason = skip_reason
            except Exception:
                suppression_reason = None

        jobs.append(
            {
                "id": f"zero-factory-po-ideation-{slug}",
                "name": f"{slug}: PO Ideation",
                "category": "po_ideation",
                "description": f"Proposes at most one grounded product feature into Human: triage for {slug} (never auto-builds)",
                "schedule": {
                    "kind": "interval",
                    "hours": po_interval,
                    "minutes": po_interval * 60,
                },
                "schedule_display": f"Every {po_interval}h (wake-gated)",
                "enabled": po_enabled,
                "po_ideation_interval_hours": po_interval,
                "state": "running"
                if po_running
                else ("active" if po_enabled else "paused"),
                "status": "running" if po_running else "idle",
                "last_status": po_last_status,
                "last_error": po_last_error,
                "last_run_at": po_last_iso,
                "suppression_reason": suppression_reason,
                "workdir": slug,
            }
        )

        openwiki_job_id = f"zero-factory-openwiki-update-{slug}"
        ow_cfg = get_openwiki_cron_config(slug, cursor=cursor)
        openwiki_enabled = bool(ow_cfg.get("enabled", True))
        ow_status = "idle"
        ow_last_status = str(ow_cfg.get("last_status") or "idle")
        ow_last_error: str | None = str(ow_cfg.get("last_error") or "") or None
        ow_last_ts = int(ow_cfg.get("last_run_at") or 0)
        ow_last_iso: str | None = (
            datetime.fromtimestamp(ow_last_ts, tz=timezone.utc).isoformat()
            if ow_last_ts > 0
            else None
        )
        ow_suppression_reason: str | None = None
        if not openwiki_enabled:
            ow_suppression_reason = "disabled"

        try:
            ow_row = cursor.execute(
                """
                SELECT id, status, metadata, updated_at
                FROM tasks
                WHERE board_slug = ?
                  AND (
                      LOWER(title) LIKE '%openwiki%'
                      OR COALESCE(metadata, '') LIKE '%"openwiki_sync"%'
                  )
                ORDER BY updated_at DESC
                LIMIT 1
                """,
                (slug,),
            ).fetchone()
            if ow_row:
                ow_id = str(ow_row[0])
                ow_task_status = str(ow_row[1] or "").strip().lower()
                ow_meta_raw = ow_row[2]
                ow_updated = int(ow_row[3] or 0)
                if ow_updated > ow_last_ts:
                    ow_last_iso = datetime.fromtimestamp(
                        ow_updated, tz=timezone.utc
                    ).isoformat()
                try:
                    ow_meta = json.loads(ow_meta_raw or "{}")
                    if not isinstance(ow_meta, dict):
                        ow_meta = {}
                except Exception:
                    ow_meta = {}

                if ow_task_status == "running":
                    ow_status = "running"
                    ow_last_status = "running"
                    ow_suppression_reason = f"active_task:{ow_id}:running"
                elif ow_task_status in ("todo", "triage", "review"):
                    ow_status = "queued"
                    ow_last_status = "queued"
                    ow_suppression_reason = f"active_task:{ow_id}:{ow_task_status}"
                elif ow_task_status == "blocked":
                    ow_status = "idle"
                    ow_last_status = "failed"
                    ow_last_error = str(
                        ow_meta.get("blocked_reason")
                        or f"OpenWiki task {ow_id} is blocked"
                    )
                elif ow_task_status == "done":
                    ow_status = "idle"
                    if ow_updated >= ow_last_ts or ow_last_status in ("", "idle"):
                        ow_last_status = "synced"
                        ow_last_error = None
        except Exception:
            pass

        if ow_suppression_reason is None:
            try:
                gate_ok, skip_reason = evaluate_openwiki_wake_gate(cursor, slug, now_ts)
                if not gate_ok and skip_reason:
                    ow_suppression_reason = skip_reason
            except Exception:
                pass

        ow_cooldown_h = int(
            ow_cfg.get("cooldown_hours", OPENWIKI_DEFAULT_COOLDOWN_HOURS)
        )
        jobs.append(
            {
                "id": openwiki_job_id,
                "name": f"{slug}: OpenWiki Sync",
                "category": "openwiki",
                "description": f"Synchronizes architectural documentation in openwiki/ for board {slug}",
                "schedule": {
                    "kind": "interval",
                    "hours": ow_cooldown_h,
                    "minutes": ow_cooldown_h * 60,
                },
                "schedule_display": f"Every {ow_cooldown_h}h (wake-gated)",
                "enabled": openwiki_enabled,
                "state": "running"
                if ow_status == "running"
                else ("scheduled" if openwiki_enabled else "paused"),
                "status": ow_status,
                "last_status": ow_last_status,
                "last_error": ow_last_error,
                "last_run_at": ow_last_iso,
                "suppression_reason": ow_suppression_reason,
                "workdir": slug,
            }
        )

        # Auto-Reflect Memory job (wake-gated, 0 tokens when below threshold or in cooldown)
        reflect_job_id = f"zero-factory-memory-reflect-{slug}"
        reflect_cfg = get_auto_reflect_config(slug, cursor=cursor)
        reflect_running = slug in get_active_reflect_boards()
        reflect_enabled = bool(reflect_cfg.get("enabled", True))
        reflect_cooldown_h = int(
            reflect_cfg.get("cooldown_hours", AUTO_REFLECT_DEFAULT_COOLDOWN_HOURS)
        )
        reflect_last_ts = int(reflect_cfg.get("last_run_at") or 0)
        reflect_last_iso = (
            datetime.fromtimestamp(reflect_last_ts, tz=timezone.utc).isoformat()
            if reflect_last_ts > 0
            else None
        )
        reflect_last_status = (
            "running" if reflect_running else (reflect_cfg.get("last_status") or "idle")
        )
        reflect_last_error = reflect_cfg.get("last_error") or None
        reflect_suppression_reason: str | None = None
        if not reflect_running:
            try:
                gate_ok, skip_reason = evaluate_auto_reflect_wake_gate(
                    cursor, slug, now_ts
                )
                if not gate_ok and skip_reason:
                    reflect_suppression_reason = skip_reason
            except Exception:
                reflect_suppression_reason = None

        jobs.append(
            {
                "id": reflect_job_id,
                "name": f"{slug}: Memory Reflect",
                "category": "memory",
                "description": (
                    f"Consolidates repository memories for {slug} (Git staleness + dedup + LLM merge) "
                    "when >= 40 active or >= 10 new memories accumulate"
                ),
                "schedule": {
                    "kind": "interval",
                    "hours": reflect_cooldown_h,
                    "minutes": reflect_cooldown_h * 60,
                },
                "schedule_display": f"Every {reflect_cooldown_h}h (wake-gated)",
                "enabled": reflect_enabled,
                "state": "running"
                if reflect_running
                else ("scheduled" if reflect_enabled else "paused"),
                "status": "running" if reflect_running else "idle",
                "last_status": reflect_last_status,
                "last_error": reflect_last_error,
                "last_run_at": reflect_last_iso,
                "suppression_reason": reflect_suppression_reason,
                "workdir": slug,
            }
        )

    return jobs


def ensure_builtin_cron_jobs(
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Ensure all built-in Zero Factory periodic jobs are registered."""
    jobs = list_builtin_jobs(conn)
    return {
        "ok": True,
        "synced": len(jobs),
        "synced_targets": [j["id"] for j in jobs],
    }


def trigger_builtin_job(job_id: str) -> Dict[str, Any]:
    """Trigger an immediate run of a periodic automation job."""
    init_db()
    if job_id == "zero-factory-task-queue-check":
        if run_dispatch_cycle:
            try:
                res = run_dispatch_cycle()
                if not res.get("ok"):
                    return {
                        "ok": False,
                        "error": str(
                            res.get("error")
                            or res.get("message")
                            or "Dispatch cycle failed"
                        ),
                    }
                if res.get("skipped"):
                    reason = res.get("reason") or "concurrent_cycle_active"
                    return {
                        "ok": True,
                        "skipped": True,
                        "suppression_reason": reason,
                        "message": f"Dispatch cycle skipped: {reason}",
                    }
                return {
                    "ok": True,
                    "message": res.get("message")
                    or (
                        f"Dispatched cycle: {res.get('reaped', 0)} reaped, "
                        f"{res.get('dispatched', 0)} dispatched"
                    ),
                }
            except Exception as e:
                return {"ok": False, "error": f"Dispatch cycle error: {e}"}
        return {"ok": True, "message": "Queue watchdog triggered"}

    def _check_board_enabled_for_job(board_slug: str) -> Dict[str, Any] | None:
        try:
            with get_db_conn() as conn:
                row = conn.execute(
                    "SELECT COALESCE(enabled, 1) FROM boards WHERE slug = ?",
                    (board_slug,),
                ).fetchone()
                if row is not None and not bool(row[0]):
                    return {
                        "ok": False,
                        "status_code": 409,
                        "error": f"Board '{board_slug}' is disabled; re-enable it first.",
                    }
        except Exception:
            pass
        return None

    if job_id.startswith("zero-factory-improvement-scanner-"):
        slug = job_id.replace("zero-factory-improvement-scanner-", "")
        disabled_err = _check_board_enabled_for_job(slug)
        if disabled_err is not None:
            return disabled_err
        if spawn_board_scanner:
            try:
                active_scanners = (
                    get_active_scanner_pids() if get_active_scanner_pids else {}
                )
                if len(active_scanners) >= 1:
                    return {
                        "ok": True,
                        "skipped": True,
                        "suppression_reason": "scanner_active",
                        "message": f"Improvement scanner skipped for board '{slug}': scanner_active",
                    }
                active_pos = (
                    get_active_po_ideation_pids() if get_active_po_ideation_pids else {}
                )
                if slug in active_pos:
                    return {
                        "ok": True,
                        "skipped": True,
                        "suppression_reason": "po_ideation_active",
                        "message": f"Improvement scanner skipped for board '{slug}': po_ideation_active",
                    }
                with get_db_conn() as conn:
                    cur = conn.cursor()
                    total_running = int(
                        cur.execute(
                            "SELECT COUNT(*) FROM tasks WHERE status = 'running'"
                        ).fetchone()[0]
                        or 0
                    )
                    max_llm = DEFAULT_MAX_CONCURRENT_LLM_WORKERS
                    if load_settings:
                        try:
                            max_llm = int(
                                load_settings(cur).get(
                                    "max_concurrent_llm_workers",
                                    DEFAULT_MAX_CONCURRENT_LLM_WORKERS,
                                )
                            )
                        except Exception:
                            pass
                    if _global_llm_occupancy(total_running) >= max_llm:
                        return {
                            "ok": True,
                            "skipped": True,
                            "suppression_reason": "global_llm_cap",
                            "message": f"Improvement scanner skipped for board '{slug}': global_llm_cap",
                        }
                    repo_path = (
                        resolve_task_repo_path(cur, slug, None)
                        if resolve_task_repo_path
                        else None
                    )
                try:
                    pid = spawn_board_scanner(slug, repo_path, manual=True)
                except TypeError:
                    pid = spawn_board_scanner(slug, repo_path)
                if pid is not None:
                    return {
                        "ok": True,
                        "pid": pid,
                        "message": f"Improvement scanner spawned for board '{slug}' (PID: {pid})",
                    }
                else:
                    return {
                        "ok": True,
                        "skipped": True,
                        "message": f"Improvement scanner skipped for board '{slug}' (spawn suppressed or worker already active)",
                    }
            except Exception as e:
                return {"ok": False, "error": f"Scanner spawn error: {e}"}
        return {"ok": True, "message": f"Scanner triggered for board '{slug}'"}

    if job_id.startswith("zero-factory-po-ideation-"):
        slug = job_id.replace("zero-factory-po-ideation-", "")
        disabled_err = _check_board_enabled_for_job(slug)
        if disabled_err is not None:
            return disabled_err
        if evaluate_po_wake_gate and spawn_board_po_ideation:
            try:
                now_ts = int(time.time())
                with get_db_conn() as conn:
                    gate_ok, skip_reason = evaluate_po_wake_gate(
                        conn.cursor(), slug, now_ts, manual=True
                    )
                if not gate_ok:
                    return {
                        "ok": True,
                        "skipped": True,
                        "suppression_reason": skip_reason,
                        "message": f"PO ideation skipped for board '{slug}': {skip_reason}",
                    }
                pid = spawn_board_po_ideation(slug, manual=True)
                if pid is not None:
                    return {
                        "ok": True,
                        "pid": pid,
                        "message": f"PO ideation spawned for board '{slug}' (PID: {pid})",
                    }
                return {
                    "ok": True,
                    "skipped": True,
                    "message": f"PO ideation skipped for board '{slug}' (spawn suppressed or worker already active)",
                }
            except Exception as e:
                return {"ok": False, "error": f"PO ideation spawn error: {e}"}
        return {"ok": True, "message": f"PO ideation triggered for board '{slug}'"}

    if job_id == "zero-factory-daily-stats":
        return run_daily_stats_job()

    if job_id.startswith("zero-factory-openwiki-update-"):
        slug = job_id.replace("zero-factory-openwiki-update-", "")
        disabled_err = _check_board_enabled_for_job(slug)
        if disabled_err is not None:
            return disabled_err
        with get_db_conn() as conn:
            repo_path = (
                resolve_task_repo_path(conn.cursor(), slug, None)
                if resolve_task_repo_path
                else None
            )
        return run_openwiki_sync_for_board(slug, repo_path=repo_path)

    if job_id.startswith("zero-factory-memory-reflect-"):
        slug = job_id.replace("zero-factory-memory-reflect-", "")
        disabled_err = _check_board_enabled_for_job(slug)
        if disabled_err is not None:
            return disabled_err
        with get_db_conn() as conn:
            repo_path = (
                resolve_task_repo_path(conn.cursor(), slug, None)
                if resolve_task_repo_path
                else None
            )
        started = spawn_board_auto_reflect(slug, repo_path=repo_path)
        if started:
            return {
                "ok": True,
                "message": f"Memory Reflect started in background for board '{slug}'",
            }
        return {
            "ok": True,
            "skipped": True,
            "message": f"Memory Reflect is already running for board '{slug}'",
        }

    return {"ok": False, "error": f"Unknown job '{job_id}'"}


def toggle_builtin_job(job_id: str, enabled: bool) -> Dict[str, Any]:
    """Toggle a job active or paused."""
    now = int(time.time())
    val_str = "true" if enabled else "false"
    with get_db_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
            (f"cron_enabled_{job_id}", val_str, now),
        )
        if job_id.startswith("zero-factory-improvement-scanner-"):
            slug = job_id.replace("zero-factory-improvement-scanner-", "")
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                (f"scan_on_idle_{slug}", val_str, now),
            )
            if not enabled and kill_board_scanner:
                try:
                    kill_board_scanner(slug)
                except Exception as e:
                    _log.debug("Failed to terminate scanner for %s: %s", slug, e)
        elif job_id.startswith("zero-factory-po-ideation-"):
            slug = job_id.replace("zero-factory-po-ideation-", "")
            if not enabled and kill_board_po_ideation:
                try:
                    kill_board_po_ideation(slug)
                except Exception as e:
                    _log.debug("Failed to terminate PO ideation for %s: %s", slug, e)
        conn.commit()
    return {"ok": True, "id": job_id, "enabled": enabled}


def update_builtin_job(job_id: str, update_data: Dict[str, Any]) -> Dict[str, Any]:
    """Update settings for a job (e.g. cooldown, max_todo, scan_on_idle)."""
    now = int(time.time())
    with get_db_conn() as conn:
        if "enabled" in update_data and update_data["enabled"] is not None:
            val_str = "true" if update_data["enabled"] else "false"
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                (f"cron_enabled_{job_id}", val_str, now),
            )
        if job_id.startswith("zero-factory-improvement-scanner-"):
            slug = job_id.replace("zero-factory-improvement-scanner-", "")
            if (
                "scan_on_idle" in update_data
                and update_data["scan_on_idle"] is not None
            ):
                soi_str = "true" if update_data["scan_on_idle"] else "false"
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                    (f"scan_on_idle_{slug}", soi_str, now),
                )
            if (
                "idle_scan_cooldown_minutes" in update_data
                and update_data["idle_scan_cooldown_minutes"] is not None
            ):
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                    (
                        "idle_scan_cooldown_minutes",
                        str(int(update_data["idle_scan_cooldown_minutes"])),
                        now,
                    ),
                )
            if (
                "idle_scan_max_todo" in update_data
                and update_data["idle_scan_max_todo"] is not None
            ):
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                    (
                        "idle_scan_max_todo",
                        str(int(update_data["idle_scan_max_todo"])),
                        now,
                    ),
                )
        elif job_id.startswith("zero-factory-po-ideation-"):
            slug = job_id.replace("zero-factory-po-ideation-", "")
            if (
                "po_ideation_interval_hours" in update_data
                and update_data["po_ideation_interval_hours"] is not None
            ):
                hours = max(
                    PO_IDEATION_MIN_INTERVAL_HOURS,
                    min(
                        PO_IDEATION_MAX_INTERVAL_HOURS,
                        int(update_data["po_ideation_interval_hours"]),
                    ),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                    (f"po_ideation_interval_hours_{slug}", str(hours), now),
                )
            if update_data.get("enabled") is False and kill_board_po_ideation:
                try:
                    kill_board_po_ideation(slug)
                except Exception as e:
                    _log.debug("Failed to terminate PO ideation for %s: %s", slug, e)
        elif job_id.startswith("zero-factory-openwiki-update-"):
            slug = job_id.replace("zero-factory-openwiki-update-", "")
            if "minutes" in update_data and update_data["minutes"] is not None:
                hours = max(
                    1, min(168, max(1, round(int(update_data["minutes"]) / 60)))
                )
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                    (f"openwiki_cooldown_hours_{slug}", str(hours), now),
                )
        elif job_id.startswith("zero-factory-memory-reflect-"):
            slug = job_id.replace("zero-factory-memory-reflect-", "")
            if "minutes" in update_data and update_data["minutes"] is not None:
                hours = max(
                    1, min(168, max(1, round(int(update_data["minutes"]) / 60)))
                )
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                    (f"memory_reflect_cooldown_hours_{slug}", str(hours), now),
                )
        elif job_id == "zero-factory-daily-stats":
            if "minutes" in update_data and update_data["minutes"] is not None:
                hours = max(
                    1, min(168, max(1, round(int(update_data["minutes"]) / 60)))
                )
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                    ("daily_stats_interval_hours", str(hours), now),
                )
        conn.commit()
    return {"ok": True, "id": job_id, "updated": True}


def reset_builtin_job(job_id: str) -> Dict[str, Any]:
    """Reset a job to default settings."""
    with get_db_conn() as conn:
        conn.execute(
            "DELETE FROM settings WHERE key = ?",
            (f"cron_enabled_{job_id}",),
        )
        if job_id == "zero-factory-task-queue-check":
            conn.executemany(
                "DELETE FROM settings WHERE key = ?",
                [
                    ("task_queue_check_last_run_at",),
                    ("task_queue_check_last_status",),
                    ("task_queue_check_last_error",),
                ],
            )
        elif job_id == "zero-factory-daily-stats":
            conn.executemany(
                "DELETE FROM settings WHERE key = ?",
                [
                    ("daily_stats_interval_hours",),
                    ("daily_stats_last_run_at",),
                    ("daily_stats_last_status",),
                    ("daily_stats_last_error",),
                    ("daily_stats_last_summary",),
                ],
            )
        elif job_id.startswith("zero-factory-improvement-scanner-"):
            slug = job_id.replace("zero-factory-improvement-scanner-", "")
            if kill_board_scanner:
                try:
                    kill_board_scanner(slug)
                except Exception:
                    pass
            _last_idle_scan_times.pop(slug, None)
            _last_idle_sha_check_times.pop(slug, None)
            conn.executemany(
                "DELETE FROM settings WHERE key = ?",
                [
                    (f"scan_on_idle_{slug}",),
                    (f"idle_scan_last_run_at_{slug}",),
                    (f"idle_scan_last_sha_{slug}",),
                    (f"idle_scan_noop_streak_{slug}",),
                    (f"idle_scan_last_status_{slug}",),
                    (f"idle_scan_last_error_{slug}",),
                ],
            )
        elif job_id.startswith("zero-factory-po-ideation-"):
            slug = job_id.replace("zero-factory-po-ideation-", "")
            if kill_board_po_ideation:
                try:
                    kill_board_po_ideation(slug)
                except Exception:
                    pass
            conn.executemany(
                "DELETE FROM settings WHERE key = ?",
                [
                    (f"po_ideation_interval_hours_{slug}",),
                    (f"po_ideation_last_run_at_{slug}",),
                    (f"po_ideation_last_status_{slug}",),
                    (f"po_ideation_last_error_{slug}",),
                ],
            )
        elif job_id.startswith("zero-factory-openwiki-update-"):
            slug = job_id.replace("zero-factory-openwiki-update-", "")
            conn.executemany(
                "DELETE FROM settings WHERE key = ?",
                [
                    (f"openwiki_cooldown_hours_{slug}",),
                    (f"openwiki_last_run_at_{slug}",),
                    (f"openwiki_last_status_{slug}",),
                    (f"openwiki_last_error_{slug}",),
                ],
            )
        elif job_id.startswith("zero-factory-memory-reflect-"):
            slug = job_id.replace("zero-factory-memory-reflect-", "")
            conn.executemany(
                "DELETE FROM settings WHERE key = ?",
                [
                    (f"memory_reflect_cooldown_hours_{slug}",),
                    (f"memory_reflect_last_run_at_{slug}",),
                    (f"memory_reflect_last_status_{slug}",),
                    (f"memory_reflect_last_error_{slug}",),
                    (f"memory_reflect_last_applied_{slug}",),
                ],
            )
        conn.commit()
    return {"ok": True, "id": job_id, "reset": True}


# --- Hermes cron registration (ZF-owned registry) -------------------------------
#
# `cron sync` registers the executor-less ZF families (daily stats) into the
# real Hermes cron store of the zf-orchestrator profile via the `hermes cron`
# CLI subprocess. The queue-check / scanner / po-ideation / auto-reflect /
# openwiki-sync families run in-process (dispatcher loop) and are deliberately
# never registered here. zf_cron_registry is the concurrency lock: reserve a
# row (hermes_job_id NULL, UNIQUE(zf_job_id)) -> `hermes cron create` -> record
# the id. A timed-out/unparseable create KEEPS the reservation so the next
# sync adopts the job by name instead of creating a duplicate.

ZF_CRON_PROFILE = "zf-orchestrator"
RESERVED_NAME_PREFIX = "zero-factory-"
# Operator-chosen defaults (docs pin the daily cadence, not the hour).
DAILY_STATS_SCHEDULE = "0 9 * * *"
_DAILY_STATS_PROMPT = (
    "Synthesize the ZeroFactory daily metrics above into a concise executive "
    "briefing, then create the daily report task exactly as the metrics "
    "footer instructs."
)
_HERMES_CRON_TIMEOUT = 30
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
# `hermes cron list --all` shapes: 2-space-indent id + state badge; 4-space Name rows.
_JOB_LINE_RE = re.compile(r"^  (\S+) \[(active|paused|disabled|completed)\]\s*$")
_NAME_LINE_RE = re.compile(r"^    Name:\s+(.+?)\s*$")
_CREATED_RE = re.compile(r"Created job:\s*(\S+)")
_FAILED_RE = re.compile(r"Failed to create job:\s*(.*)")
_EMPTY_STORE_MARKER = "No scheduled jobs in profile"


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text or "")


def _resolve_hermes_bin() -> str:
    """hermes binary: HERMES_BIN -> PATH -> ~/.local/bin/hermes -> 'hermes'."""
    local = Path.home() / ".local" / "bin" / "hermes"
    return (
        os.environ.get("HERMES_BIN")
        or shutil.which("hermes")
        or (str(local) if local.exists() else "hermes")
    )


def _run_hermes_cron(args: List[str], timeout: int = _HERMES_CRON_TIMEOUT):
    """Run `hermes -p zf-orchestrator <args>`; stdout/stderr piped (no TTY).
    Never raises on non-zero exit — the caller interprets the result."""
    return subprocess.run(
        [_resolve_hermes_bin(), "-p", ZF_CRON_PROFILE, *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


class _CronStoreProbe:
    """`hermes cron list --all` result: ok, jobs {id: {"name", "badge"}}, error."""

    def __init__(
        self, ok: bool, jobs: Optional[Dict] = None, error: Optional[str] = None
    ):
        self.ok = ok
        self.jobs = jobs or {}
        self.error = error


def _hermes_cron_list_all() -> _CronStoreProbe:
    """Three-way contract: job lines -> parsed store; empty-store marker ->
    well-formed empty success; anything else -> probe failure (zero creates)."""
    try:
        proc = _run_hermes_cron(["cron", "list", "--all"])
    except subprocess.TimeoutExpired:
        return _CronStoreProbe(False, error="cron list probe timed out")
    except Exception as e:  # defensive: missing binary etc.
        return _CronStoreProbe(False, error=f"cron list probe error: {e}")
    text = _strip_ansi(proc.stdout or "")
    if proc.returncode != 0:
        detail = _strip_ansi(proc.stderr or proc.stdout or "").strip()
        return _CronStoreProbe(
            False,
            error=detail.splitlines()[0] if detail else f"exit {proc.returncode}",
        )
    jobs: Dict[str, Dict[str, Any]] = {}
    current_id: Optional[str] = None
    for line in text.splitlines():
        m = _JOB_LINE_RE.match(line)
        if m:
            current_id = m.group(1)
            jobs[current_id] = {"name": None, "badge": m.group(2)}
            continue
        dm = _NAME_LINE_RE.match(line)
        if dm and current_id:
            jobs[current_id]["name"] = dm.group(1)
    if jobs:
        return _CronStoreProbe(True, jobs=jobs)
    if _EMPTY_STORE_MARKER in text:
        return _CronStoreProbe(True)
    return _CronStoreProbe(
        False,
        error="unrecognized cron list output (no job lines, no empty-store marker)",
    )


def _job_setting_enabled(conn: sqlite3.Connection, zf_job_id: str) -> bool:
    """Read the cron_enabled_<zf_job_id> pause setting (default: enabled)."""
    row = conn.execute(
        "SELECT value FROM settings WHERE key = ?", (f"cron_enabled_{zf_job_id}",)
    ).fetchone()
    return row is None or str(row[0]).strip().lower() in ("1", "true", "yes")


def _registry_rows(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT * FROM zf_cron_registry ORDER BY id")]


def _reserve_registry_row(
    conn: sqlite3.Connection, family: Dict[str, Any]
) -> tuple[str, Optional[int]]:
    """Committed INSERT of the reserved row — the UNIQUE(zf_job_id) lock.

    Returns ("reserved", row_id) | ("conflict", None) when another process
    reserved/registered the same name | ("locked", None) when SQLite stays
    busy (explicit failure result, never a 500)."""
    now = int(time.time())
    try:
        cur = conn.execute(
            "INSERT INTO zf_cron_registry (zf_job_id, board_slug, hermes_name,"
            " hermes_job_id, schedule, mode, script, prompt, workdir, deliver,"
            " repeat_count, registered_at, last_synced_at)"
            " VALUES (?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                family["zf_job_id"],
                family.get("board_slug"),
                family["hermes_name"],
                family["schedule"],
                family.get("mode") or "agent",
                family.get("script"),
                family.get("prompt"),
                family.get("workdir"),
                family.get("deliver"),
                family.get("repeat_count"),
                now,
                now,
            ),
        )
        # get_db_conn does NOT commit on exit — commit explicitly or the
        # reservation silently rolls back and defeats the UNIQUE lock (N9).
        conn.commit()
        return "reserved", cur.lastrowid
    except sqlite3.IntegrityError:
        return "conflict", None
    except sqlite3.OperationalError as e:
        _log.warning("cron registry busy for %s: %s", family["zf_job_id"], e)
        return "locked", None


def _mark_registry_registered(
    conn: sqlite3.Connection, row_id: int, hermes_job_id: str
) -> None:
    conn.execute(
        "UPDATE zf_cron_registry SET hermes_job_id = ?, last_synced_at = ? WHERE id = ?",
        (hermes_job_id, int(time.time()), row_id),
    )
    conn.commit()


def _release_registry_reservation(conn: sqlite3.Connection, row_id: int) -> None:
    """Delete a reservation only while it is still unregistered (defensive)."""
    conn.execute(
        "DELETE FROM zf_cron_registry WHERE id = ? AND hermes_job_id IS NULL",
        (row_id,),
    )
    conn.commit()


def _hermes_cron_create_argv(family: Dict[str, Any]) -> List[str]:
    argv = ["cron", "create", family["schedule"]]
    if family.get("prompt"):
        argv.append(family["prompt"])
    argv += ["--name", family["hermes_name"]]
    if family.get("script"):
        argv += ["--script", family["script"]]
    if family.get("mode") == "no_agent":
        argv.append("--no-agent")
    if family.get("workdir"):
        argv += ["--workdir", str(family["workdir"])]
    if family.get("deliver"):
        argv += ["--deliver", family["deliver"]]
    if family.get("repeat_count"):
        argv += ["--repeat", str(family["repeat_count"])]
    return argv


def _create_hermes_job(
    family: Dict[str, Any],
) -> tuple[str, Optional[str], Optional[str]]:
    """Run `hermes cron create`; returns (status, hermes_job_id, error).

    - created: parsed "Created job: <id>" at exit 0
    - definitive_failure: hermes refused (exit 1) or binary missing -> the
      reservation may be deleted
    - uncertain: timeout / unparseable output -> the create MAY have
      persisted; the reservation is KEPT so the next sync adopts the job by
      name instead of creating a duplicate."""
    try:
        proc = _run_hermes_cron(_hermes_cron_create_argv(family))
    except subprocess.TimeoutExpired:
        return "uncertain", None, "hermes cron create timed out"
    except Exception as e:
        return "definitive_failure", None, f"hermes cron create error: {e}"
    text = _strip_ansi(proc.stdout or "") + "\n" + _strip_ansi(proc.stderr or "")
    if proc.returncode == 0:
        m = _CREATED_RE.search(text)
        if m:
            return "created", m.group(1), None
    elif proc.returncode == 1:
        m = _FAILED_RE.search(text)
        if m:
            return "definitive_failure", None, m.group(1).strip() or "unknown error"
    return (
        "uncertain",
        None,
        f"unparseable create output (exit {proc.returncode}): {' '.join(text.split())[:200]}",
    )


def _hermes_cron_action(job_id: str, action: str) -> tuple[bool, Optional[str]]:
    """Run `hermes cron <action> <job_id>`; returns (ok, error)."""
    try:
        proc = _run_hermes_cron(["cron", action, job_id])
    except subprocess.TimeoutExpired:
        return False, f"hermes cron {action} timed out"
    except Exception as e:
        return False, f"hermes cron {action} error: {e}"
    if proc.returncode == 0:
        return True, None
    detail = _strip_ansi(proc.stderr or proc.stdout or "").strip()
    return False, (
        f"hermes cron {action} failed: "
        f"{detail.splitlines()[0] if detail else 'exit ' + str(proc.returncode)}"
    )


def _builtin_cron_families(
    conn: sqlite3.Connection,
) -> tuple[List[Dict[str, Any]], List[str]]:
    """Families to register + skip reasons.

    Mode contract: zero-factory-daily-stats is an AGENT job (zf_daily_stats.py
    pre-computes the metrics and prints synthesis instructions; the agent
    turns them into the daily report task — no --no-agent).
    Per-board families (improvement scanner, PO ideation, auto-reflect, and
    OpenWiki sync) run in-process inside the dispatcher loop and are never
    registered into Hermes cron."""
    families: List[Dict[str, Any]] = [
        {
            "zf_job_id": "zero-factory-daily-stats",
            "board_slug": None,
            "hermes_name": "zero-factory-daily-stats",
            "schedule": DAILY_STATS_SCHEDULE,
            "mode": "agent",
            "script": "zf_daily_stats.py",
            "prompt": _DAILY_STATS_PROMPT,
        }
    ]
    return families, []


def cron_registry_summary() -> Dict[str, Any]:
    """Registry totals for the CLI `cron list` footer.

    Returns every key the footer print wrapper reads (a missing key would
    render as "None" — the CLI block in __init__.py is the only consumer).
    """
    init_db()
    try:
        with get_db_conn() as conn:
            total, live = conn.execute(
                "SELECT COUNT(*), SUM(hermes_job_id IS NOT NULL) FROM zf_cron_registry"
            ).fetchone()
    except Exception:
        total, live = 0, 0
    # Mirror hermes core's `-p` resolution (profile_layout_root): a HERMES_HOME
    # pointing at a profile dir (<base>/profiles/<name>) anchors at <base>, so
    # the zf-orchestrator cron store always lives at
    # <base>/profiles/zf-orchestrator (cf. paths.get_zerofactory_db_path).
    home = get_hermes_home()
    if home.parent.name == "profiles":
        home = home.parent.parent
    return {
        "profile": ZF_CRON_PROFILE,
        "registry_rows": int(total or 0),
        "registered_jobs": int(live or 0),
        "hermes_home": str(home / "profiles" / ZF_CRON_PROFILE),
    }


def _sync_cron_families() -> Dict[str, Any]:
    """Register/reconcile the ZF cron families into the Hermes store.

    Idempotent. Per registry row: board-gone -> reap (M6); paused setting ->
    unregister + delete row (M5/AC14); healthy id -> skip; stale id -> report
    + re-create this run (AC11c); NULL-id name match -> adopt, first match
    wins and duplicates are logged (N13); NULL-id no match -> abandoned
    reservation cleared. Then create absent families (reserve -> create ->
    record). Response keeps ok/synced for existing consumers."""
    init_db()
    result: Dict[str, Any] = {
        "ok": True,
        "created": [],
        "skipped": [],
        "failed": [],
        "stale": [],
        "adopted": [],
        "removed": [],
        "abandoned": [],
        "synced": 0,
        "profile": ZF_CRON_PROFILE,
    }
    try:
        # Deploy fresh scripts into profiles/zf-*/scripts for the --script
        # sandbox. Non-fatal: script health is doctor/run-time validated.
        try:
            ensure_script_files()
        except Exception as e:
            _log.warning("ensure_script_files failed during cron sync: %s", e)

        probe = _hermes_cron_list_all()
        if not probe.ok:
            result["ok"] = False
            result["error"] = probe.error or "cron store probe failed"
            return result

        by_name: Dict[str, List[str]] = {}
        for jid, meta in probe.jobs.items():
            if meta.get("name"):
                by_name.setdefault(meta["name"], []).append(jid)

        with get_db_conn() as conn:
            for row in _registry_rows(conn):
                zf_id = row["zf_job_id"]
                hermes_id = row.get("hermes_job_id")
                if zf_id.startswith("zero-factory-openwiki-update-"):
                    # OpenWiki sync now runs in-process in the dispatcher loop;
                    # reap any legacy Hermes cron registration from prior versions.
                    if hermes_id and hermes_id in probe.jobs:
                        _ok, err = _hermes_cron_action(hermes_id, "remove")
                        if err:
                            result["failed"].append({"id": zf_id, "error": err})
                    conn.execute(
                        "DELETE FROM zf_cron_registry WHERE id = ?", (row["id"],)
                    )
                    conn.commit()
                    result["removed"].append(zf_id)
                    continue
                if (
                    row.get("board_slug")
                    and not conn.execute(
                        "SELECT 1 FROM boards WHERE slug = ?", (row["board_slug"],)
                    ).fetchone()
                ):
                    # Board deleted after registration: reap job + row (M6).
                    if hermes_id:
                        _ok, err = _hermes_cron_action(hermes_id, "remove")
                        if err:
                            result["failed"].append({"id": zf_id, "error": err})
                    conn.execute(
                        "DELETE FROM zf_cron_registry WHERE id = ?", (row["id"],)
                    )
                    conn.commit()
                    result["removed"].append(zf_id)
                    continue
                if not _job_setting_enabled(conn, zf_id):
                    # Pause (AC14): unregister the live job (if any) and drop
                    # the row; the family is never created while paused.
                    if hermes_id and hermes_id in probe.jobs:
                        _ok, err = _hermes_cron_action(hermes_id, "remove")
                        if err:
                            result["failed"].append({"id": zf_id, "error": err})
                            continue  # keep the row; retry at the next sync
                    conn.execute(
                        "DELETE FROM zf_cron_registry WHERE id = ?", (row["id"],)
                    )
                    conn.commit()
                    result["removed"].append(zf_id)
                    continue
                if hermes_id:
                    if hermes_id in probe.jobs:
                        result["skipped"].append(zf_id)
                        continue
                    # Stale id (job removed/edited outside ZF): clear it and
                    # re-create in this same run (AC11c).
                    result["stale"].append(zf_id)
                    conn.execute(
                        "DELETE FROM zf_cron_registry WHERE id = ?", (row["id"],)
                    )
                    conn.commit()
                    continue
                matches = by_name.get(row.get("hermes_name") or zf_id, [])
                if matches:
                    if len(matches) > 1:
                        _log.warning(
                            "Duplicate store names for %s: %s (using first)",
                            zf_id,
                            matches,
                        )
                    _mark_registry_registered(conn, int(row["id"]), matches[0])
                    result["adopted"].append(zf_id)
                else:
                    # Abandoned reservation (crash between reserve and create,
                    # or a failed create that never released it): clear the
                    # row so the name is not wedged by a permanent conflict.
                    conn.execute(
                        "DELETE FROM zf_cron_registry WHERE id = ?", (row["id"],)
                    )
                    conn.commit()
                    result["abandoned"].append(zf_id)

            existing = {r["zf_job_id"] for r in _registry_rows(conn)}
            families, skips = _builtin_cron_families(conn)
            result["skipped"].extend(skips)
            for family in families:
                zf_id = family["zf_job_id"]
                if zf_id in existing:
                    continue
                if not _job_setting_enabled(conn, zf_id):
                    result["skipped"].append(zf_id)
                    continue
                state, row_id = _reserve_registry_row(conn, family)
                if state == "conflict":
                    # A concurrent add/sync reserved or registered it first.
                    result["skipped"].append(zf_id)
                    continue
                if state == "locked":
                    result["failed"].append(
                        {"id": zf_id, "error": "database busy; try again"}
                    )
                    continue
                status, hermes_job_id, err = _create_hermes_job(family)
                if status == "created":
                    _mark_registry_registered(
                        conn, int(row_id or 0), hermes_job_id or ""
                    )
                    result["created"].append(zf_id)
                elif status == "definitive_failure":
                    _release_registry_reservation(conn, int(row_id or 0))
                    result["failed"].append(
                        {"id": zf_id, "error": err or "create failed"}
                    )
                else:
                    # Uncertain: KEEP the reservation so the next sync adopts
                    # the job by name instead of creating a duplicate.
                    result["failed"].append(
                        {
                            "id": zf_id,
                            "error": f"{err} (reservation kept; next sync adopts by name)",
                        }
                    )
            result["synced"] = int(
                conn.execute("SELECT COUNT(*) FROM zf_cron_registry").fetchone()[0]
            )
        return result
    except Exception as e:
        _log.warning("cron sync failed: %s", e)
        result["ok"] = False
        result["error"] = str(e)
        return result


def register_custom_cron_job(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Register an operator-defined custom job (reserve -> create -> record).

    Validation precedes ANY subprocess call (AC4). Returns {"ok": bool, ...};
    never raises."""
    init_db()
    name = str(spec.get("name") or "")
    schedule = str(spec.get("schedule") or "").strip()
    if not name.strip():
        return {"ok": False, "error": "Job name is required"}
    if name != name.strip():
        return {"ok": False, "error": "Job name has leading/trailing whitespace"}
    if name.startswith(RESERVED_NAME_PREFIX):
        return {
            "ok": False,
            "error": f"Name '{name}' uses the reserved '{RESERVED_NAME_PREFIX}' prefix for built-in jobs",
        }
    if not schedule:
        return {
            "ok": False,
            "error": "Schedule is required (e.g. '30m', 'every 2h', or '0 9 * * *')",
        }
    script = str(spec.get("script") or "").strip() or None
    prompt = str(spec.get("prompt") or "").strip() or None
    no_agent = bool(spec.get("no_agent"))
    if bool(prompt) == bool(script):
        return {
            "ok": False,
            "error": "Custom jobs need exactly one of --prompt or --script",
        }
    if no_agent and not script:
        return {"ok": False, "error": "--no-agent requires --script"}
    family = {
        "zf_job_id": name,
        "board_slug": None,
        "hermes_name": name,
        "schedule": schedule,
        "mode": "no_agent" if no_agent else "agent",
        "script": script,
        "prompt": prompt,
        "workdir": str(spec.get("workdir") or "").strip() or None,
        "deliver": str(spec.get("deliver") or "").strip() or None,
        "repeat_count": spec.get("repeat_count"),
    }
    with get_db_conn() as conn:
        state, row_id = _reserve_registry_row(conn, family)
        if state == "conflict":
            return {"ok": False, "error": f"Job '{name}' is already registered"}
        if state == "locked":
            return {"ok": False, "error": "Database busy; try again"}
    status, hermes_job_id, err = _create_hermes_job(family)
    if status == "created":
        with get_db_conn() as conn:
            _mark_registry_registered(conn, int(row_id or 0), hermes_job_id or "")
        return {"ok": True, "zf_job_id": name, "hermes_job_id": hermes_job_id}
    if status == "definitive_failure":
        with get_db_conn() as conn:
            _release_registry_reservation(conn, int(row_id or 0))
        return {"ok": False, "error": err or "hermes cron create failed"}
    return {
        "ok": False,
        "error": f"{err} (reservation kept; next sync adopts by name)",
        "zf_job_id": name,
    }


def unregister_custom_cron_job(zf_job_id: str) -> Dict[str, Any]:
    """Remove a registry row and its Hermes job.

    N11c: when the Hermes job was already removed externally, the error is
    surfaced but the row is still deleted so the registry cannot wedge."""
    init_db()
    target = str(zf_job_id or "").strip()
    if not target:
        return {"ok": False, "error": "Job id is required"}
    with get_db_conn() as conn:
        row = conn.execute(
            "SELECT * FROM zf_cron_registry WHERE zf_job_id = ?", (target,)
        ).fetchone()
        if row is None:
            return {"ok": False, "error": f"Job '{target}' is not registered"}
        row_dict = dict(row)
        hermes_id = row_dict.get("hermes_job_id")
        hermes_error: Optional[str] = None
        if hermes_id:
            _ok, hermes_error = _hermes_cron_action(hermes_id, "remove")
        conn.execute("DELETE FROM zf_cron_registry WHERE id = ?", (row_dict["id"],))
        conn.commit()
    result: Dict[str, Any] = {
        "ok": True,
        "zf_job_id": target,
        "removed_from_hermes": bool(hermes_id) and hermes_error is None,
    }
    if hermes_error:
        result["hermes_error"] = hermes_error
    return result


def _merge_cron_registry(jobs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Merge registry state into GET /cron (pinned semantics): registered
    builtins AUGMENT existing entries by id (registered / hermes_job_id /
    hermes_schedule); custom jobs APPEND as category "custom" entries
    (carrying name for the modal title). Ids are never duplicated."""
    try:
        with get_db_conn() as conn:
            rows = _registry_rows(conn)
    except Exception:
        return jobs
    by_id = {str(j.get("id")): j for j in jobs}
    for row in rows:
        zf_id = row["zf_job_id"]
        entry = by_id.get(zf_id)
        if entry is not None:
            entry["registered"] = bool(row.get("hermes_job_id"))
            entry["hermes_job_id"] = row.get("hermes_job_id")
            entry["hermes_schedule"] = row.get("schedule")
        else:
            jobs.append(
                {
                    "id": zf_id,
                    "name": zf_id,
                    "category": "custom",
                    "schedule_display": row.get("schedule"),
                    "enabled": True,
                    "state": "scheduled",
                    "last_status": "registered",
                    "hermes_job_id": row.get("hermes_job_id"),
                    "registered": bool(row.get("hermes_job_id")),
                }
            )
    return jobs


@router.get("/cron")
def get_builtin_cron_jobs():
    """List all built-in Zero Factory cron jobs and their current runtime status."""
    jobs = list_builtin_jobs()
    scheduler_enabled = True
    try:
        with get_db_conn() as conn:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = 'enable_cron_scheduler'"
            ).fetchone()
            if row and row[0] is not None:
                scheduler_enabled = str(row[0]).strip().lower() in ("1", "true", "yes")
    except Exception:
        pass
    return {
        "ok": True,
        "jobs": jobs,
        "count": len(jobs),
        "scheduler_enabled": scheduler_enabled,
    }


@router.post("/cron/scheduler/toggle")
@router.put("/cron/scheduler/toggle")
def toggle_cron_scheduler(req: CronToggleRequest | None = None):
    """Toggle the periodic background cron scheduler on or off."""
    enabled = req.enabled if (req and req.enabled is not None) else True
    now = int(time.time())
    val_str = "true" if enabled else "false"
    try:
        with get_db_conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('enable_cron_scheduler', ?, ?)",
                (val_str, now),
            )
            conn.commit()
    except Exception as e:
        _log.debug("Failed to save enable_cron_scheduler: %s", e)
    return {
        "ok": True,
        "scheduler_enabled": enabled,
    }


@router.post("/cron/sync")
def sync_builtin_cron_jobs():
    """Register/reconcile built-in Zero Factory cron jobs in the Hermes cron store.

    Endpoint name is load-bearing: dashboard/plugin_api.py imports
    ``sync_builtin_cron_jobs`` by name in both fallback import blocks.
    """
    return _sync_cron_families()


@router.post("/cron/add")
def add_custom_cron_job(req: CronAddRequest):
    """Register an operator-defined custom cron job into the Hermes cron store."""
    data = req.model_dump() if hasattr(req, "model_dump") else req.dict()
    res = register_custom_cron_job(data)
    if not res.get("ok"):
        error = str(res.get("error") or "Failed to register job")
        status = 409 if "already registered" in error else 400
        raise HTTPException(status_code=status, detail=error)
    return res


@router.post("/cron/remove")
def remove_custom_cron_job(req: CronRemoveRequest):
    """Remove a registered custom cron job (registry row + Hermes job)."""
    res = unregister_custom_cron_job(req.zf_job_id)
    if not res.get("ok"):
        error = str(res.get("error") or "Failed to remove job")
        status = 404 if "not registered" in error else 400
        raise HTTPException(status_code=status, detail=error)
    return res


@router.post("/cron/{job_id}/run")
def run_builtin_cron_job(job_id: str):
    """Trigger an immediate run of a built-in Zero Factory cron job."""
    res = trigger_builtin_job(job_id)
    if not res.get("ok"):
        raise HTTPException(
            status_code=int(res.get("status_code") or 400),
            detail=res.get("error", "Failed to run job"),
        )
    return res


@router.put("/cron/{job_id}")
@router.post("/cron/{job_id}")
def update_builtin_cron_job(job_id: str, req: CronJobUpdate):
    """Update schedule, enabled state, prompt, model, or workdir of a builtin cron job."""
    update_data = (
        req.model_dump(exclude_unset=True)
        if hasattr(req, "model_dump")
        else req.dict(exclude_unset=True)
    )
    return update_builtin_job(job_id, update_data)


@router.post("/cron/{job_id}/toggle")
@router.put("/cron/{job_id}/toggle")
def toggle_builtin_cron_job(
    job_id: str, req: CronToggleRequest | None = None, enabled: bool | None = None
):
    """Toggle a builtin cron job between enabled and paused."""
    target_enabled = (
        req.enabled
        if (req and req.enabled is not None)
        else (enabled if enabled is not None else True)
    )
    return toggle_builtin_job(job_id, target_enabled)


@router.post("/cron/{job_id}/reset")
@router.put("/cron/{job_id}/reset")
def reset_builtin_cron_job(job_id: str):
    """Reset a builtin cron job to its canonical default configuration."""
    return reset_builtin_job(job_id)

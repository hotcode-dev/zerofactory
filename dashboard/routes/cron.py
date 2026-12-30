"""Zero Factory Dashboard — Periodic automation and cron routes (/cron).

Clean, native implementation connecting the UI and CLI directly to Zero Factory's
dispatcher, scanner, and SQLite storage without external cron daemons or private
Hermes core imports.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request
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
        CronJobUpdate,
        CronToggleRequest,
        CustomCronCreate,
    )
    from ..custom_cron_service import (
        create_custom_cron,
        delete_custom_cron,
        get_cron_run_logs,
        get_custom_cron,
        is_custom_cron_id,
        list_custom_crons,
        toggle_custom_cron,
        trigger_custom_cron,
        update_custom_cron,
    )
    from ..summary_service import (
        OVERVIEW_SUMMARY_JOB_ID,
        SESSION_ANALYTICS_JOB_ID,
        SESSION_ANALYTICS_JOB_PREFIX,
        create_session_analytics_task,
        evaluate_board_session_analytics_wake_gate,
        evaluate_overview_summary_wake_gate,
        find_active_session_analytics_task,
        generate_overview_summary,
        get_board_session_analytics_config,
        get_overview_summary_config,
        session_analytics_job_id,
    )
except (ImportError, ValueError):
    from dashboard.db import get_db_conn, init_db, row_to_dict  # type: ignore
    from dashboard.memory_service import (  # type: ignore
        AUTO_REFLECT_DEFAULT_COOLDOWN_HOURS,
        evaluate_auto_reflect_wake_gate,
        get_active_reflect_boards,
        get_auto_reflect_config,
        spawn_board_auto_reflect,
    )
    from dashboard.openwiki_service import (  # type: ignore
        OPENWIKI_DEFAULT_COOLDOWN_HOURS,
        evaluate_openwiki_wake_gate,
        get_openwiki_cron_config,
        run_openwiki_sync_for_board,
    )
    from dashboard.models import (  # type: ignore
        CronJobUpdate,
        CronToggleRequest,
        CustomCronCreate,
    )
    from dashboard.custom_cron_service import (  # type: ignore
        create_custom_cron,
        delete_custom_cron,
        get_cron_run_logs,
        get_custom_cron,
        is_custom_cron_id,
        list_custom_crons,
        toggle_custom_cron,
        trigger_custom_cron,
        update_custom_cron,
    )
    from dashboard.summary_service import (  # type: ignore
        OVERVIEW_SUMMARY_JOB_ID,
        SESSION_ANALYTICS_JOB_ID,
        SESSION_ANALYTICS_JOB_PREFIX,
        create_session_analytics_task,
        evaluate_board_session_analytics_wake_gate,
        evaluate_overview_summary_wake_gate,
        find_active_session_analytics_task,
        generate_overview_summary,
        get_board_session_analytics_config,
        get_overview_summary_config,
        session_analytics_job_id,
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
        DEFAULT_IDLE_SCAN_COOLDOWN_MINUTES = 60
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

_log = logging.getLogger(__name__)

router = APIRouter()


def list_builtin_jobs(
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """List all periodic automation / cron jobs across Zero Factory."""
    init_db()
    if conn is None:
        with get_db_conn() as c:
            return _list_builtin_jobs_with_conn(c)
    return _list_builtin_jobs_with_conn(conn)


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

    # 1b. Deterministic Overview Summary job (0 LLM tokens, global)
    ov_cfg = get_overview_summary_config(cursor)
    ov_enabled = bool(ov_cfg.get("enabled", True))
    ov_hours = int(ov_cfg.get("interval_hours") or 24)
    ov_last_ts = int(ov_cfg.get("last_run_at") or 0)
    ov_last_iso = (
        datetime.fromtimestamp(ov_last_ts, tz=timezone.utc).isoformat()
        if ov_last_ts > 0
        else None
    )
    ov_gate_ok, ov_skip = evaluate_overview_summary_wake_gate(cursor, now_ts)
    jobs.append(
        {
            "id": OVERVIEW_SUMMARY_JOB_ID,
            "name": "Daily Overview Summary",
            "category": "core",
            "description": (
                "Deterministically summarizes task progress with clickable task links plus "
                "scan, cron run, and token stats (0 LLM tokens)"
            ),
            "schedule": {"kind": "interval", "minutes": ov_hours * 60},
            "schedule_display": f"Every {ov_hours}h (0 tokens)",
            "interval_hours": ov_hours,
            "enabled": ov_enabled,
            "state": "active" if ov_enabled else "paused",
            "last_status": ov_cfg.get("last_status")
            or ("ok" if ov_last_iso else "idle"),
            "last_error": ov_cfg.get("last_error"),
            "suppression_reason": None if ov_gate_ok else ov_skip,
            "last_run_at": ov_last_iso,
        }
    )

    # 2. Per-board improvement scanners, PO ideation, OpenWiki sync, memory reflect, and AI Session Analytics (active boards only)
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

        # Per-board AI Session Analytics & Workflow Advisor (inherits shared global config, creates zf-orchestrator task)
        sa_job_id = session_analytics_job_id(slug)
        sa_cfg = get_board_session_analytics_config(slug, cursor=cursor)
        sa_enabled = bool(sa_cfg.get("enabled", False))
        sa_hours = int(sa_cfg.get("interval_hours") or 24)
        sa_last_ts = int(sa_cfg.get("last_run_at") or 0)
        sa_last_iso = (
            datetime.fromtimestamp(sa_last_ts, tz=timezone.utc).isoformat()
            if sa_last_ts > 0
            else None
        )
        sa_status = "idle"
        sa_last_status = str(
            sa_cfg.get("last_status") or ("ok" if sa_last_iso else "idle")
        )
        sa_last_error: str | None = sa_cfg.get("last_error")
        sa_suppression_reason: str | None = None

        active_sa = find_active_session_analytics_task(cursor, slug)
        if active_sa:
            sa_task_st = str(active_sa.get("status") or "").lower()
            sa_tid = str(active_sa.get("task_id") or "")
            if sa_task_st == "running":
                sa_status = "running"
                sa_last_status = "running"
                sa_suppression_reason = f"active_task:{sa_tid}:running"
            elif sa_task_st in ("todo", "triage"):
                sa_status = "queued"
                sa_last_status = "queued"
                sa_suppression_reason = f"active_task:{sa_tid}:{sa_task_st}"
            elif sa_task_st == "blocked":
                sa_status = "idle"
                sa_last_status = "failed"
                sa_suppression_reason = f"active_task:{sa_tid}:blocked"
                if not sa_last_error:
                    sa_last_error = f"Analytics task {sa_tid} is blocked"
        else:
            sa_gate_ok, sa_skip = evaluate_board_session_analytics_wake_gate(
                cursor, slug, now_ts, skip_session_probe=True
            )
            if not sa_gate_ok and sa_skip:
                sa_suppression_reason = sa_skip

        jobs.append(
            {
                "id": sa_job_id,
                "name": f"{slug}: AI Session Analytics",
                "category": "session_analytics",
                "board_slug": slug,
                "description": (
                    f"Queues a daily zf-orchestrator analytics task for {slug} to inspect AI session telemetry, "
                    "save a summary report, file P3 board workflow tasks in Human: triage, and optionally propose "
                    "Zero Factory feature requests when auto-create GitHub issues is enabled"
                ),
                "schedule": {
                    "kind": "interval",
                    "hours": sa_hours,
                    "minutes": sa_hours * 60,
                },
                "schedule_display": f"Every {sa_hours}h (wake-gated)",
                "interval_hours": sa_hours,
                "enabled": sa_enabled,
                "custom_config": bool(sa_cfg.get("custom_config", False)),
                "state": "running"
                if sa_status == "running"
                else ("scheduled" if sa_enabled else "paused"),
                "status": sa_status,
                "last_status": sa_last_status,
                "last_error": sa_last_error,
                "last_run_at": sa_last_iso,
                "suppression_reason": sa_suppression_reason,
                "active_task_id": active_sa.get("task_id") if active_sa else None,
                "workdir": slug,
            }
        )

    # 3. Custom Crons (global and per-board, stored in SQLite custom_crons)
    try:
        jobs.extend(list_custom_crons(conn=conn))
    except Exception as cc_list_err:
        _log.debug("Failed listing custom crons: %s", cc_list_err)

    return jobs


def trigger_builtin_job(job_id: str, *, wait: bool = False) -> Dict[str, Any]:
    """Trigger an immediate run of a periodic automation job (built-in or custom)."""
    init_db()
    if is_custom_cron_id(job_id):
        return trigger_custom_cron(job_id, manual=True, wait=wait)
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

    if job_id == OVERVIEW_SUMMARY_JOB_ID:
        try:
            report = generate_overview_summary(persist=True, record_run=True)
            return {
                "ok": True,
                "report": report,
                "message": report.get("headline") or "Overview summary generated",
            }
        except Exception as e:
            return {"ok": False, "error": f"Overview summary error: {e}"}

    if job_id.startswith(SESSION_ANALYTICS_JOB_PREFIX):
        slug = job_id.replace(SESSION_ANALYTICS_JOB_PREFIX, "")
        disabled_err = _check_board_enabled_for_job(slug)
        if disabled_err is not None:
            return disabled_err
        try:
            res = create_session_analytics_task(slug, manual=True, actor="user")
            if not res.get("ok"):
                return {
                    "ok": False,
                    "error": res.get(
                        "error", "AI Session Analytics task creation failed"
                    ),
                }
            if res.get("created"):
                try:
                    from dispatcher import trigger_async_dispatch

                    if not os.environ.get(
                        "ZEROFACTORY_SKIP_DISPATCHER"
                    ) and not os.environ.get("ZEROFACTORY_DISABLE_DISPATCHER"):
                        trigger_async_dispatch(reason=f"cron_session_analytics:{slug}")
                except Exception:
                    pass
            return res
        except Exception as e:
            return {"ok": False, "error": f"AI Session Analytics error: {e}"}

    if job_id == SESSION_ANALYTICS_JOB_ID:
        # Legacy alias: queue analytics tasks for all active boards
        try:
            with get_db_conn() as conn:
                try:
                    rows = conn.execute(
                        "SELECT slug FROM boards WHERE COALESCE(enabled, 1) != 0 ORDER BY slug ASC"
                    ).fetchall()
                except Exception:
                    rows = conn.execute(
                        "SELECT slug FROM boards ORDER BY slug ASC"
                    ).fetchall()
                slugs = [str(r[0]) for r in rows if r[0]]
            created = []
            for s in slugs:
                r = create_session_analytics_task(s, manual=True, actor="user")
                if r.get("created"):
                    created.append(r["task_id"])
            if created:
                try:
                    from dispatcher import trigger_async_dispatch

                    if not os.environ.get(
                        "ZEROFACTORY_SKIP_DISPATCHER"
                    ) and not os.environ.get("ZEROFACTORY_DISABLE_DISPATCHER"):
                        trigger_async_dispatch(reason="cron_session_analytics:all")
                except Exception:
                    pass
                return {
                    "ok": True,
                    "created": True,
                    "task_ids": created,
                    "message": f"Queued {len(created)} AI Session Analytics task(s): {', '.join(created)}",
                }
            return {
                "ok": True,
                "skipped": True,
                "message": "No new AI Session Analytics tasks queued (already active or no active boards).",
            }
        except Exception as e:
            return {"ok": False, "error": f"AI Session Analytics error: {e}"}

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
    """Toggle a job active or paused (built-in or custom)."""
    if is_custom_cron_id(job_id):
        return toggle_custom_cron(job_id, enabled)
    now = int(time.time())
    val_str = "true" if enabled else "false"
    with get_db_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
            (f"cron_enabled_{job_id}", val_str, now),
        )
        if job_id == OVERVIEW_SUMMARY_JOB_ID:
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('overview_summary_enabled', ?, ?)",
                (val_str, now),
            )
        elif job_id == SESSION_ANALYTICS_JOB_ID:
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('session_analytics_enabled', ?, ?)",
                (val_str, now),
            )
        elif job_id.startswith("zero-factory-improvement-scanner-"):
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
    """Update settings for a job (built-in or custom)."""
    if is_custom_cron_id(job_id):
        job = update_custom_cron(job_id, update_data)
        return {"ok": True, "id": job_id, "updated": True, "job": job}
    now = int(time.time())
    with get_db_conn() as conn:
        if "enabled" in update_data and update_data["enabled"] is not None:
            val_str = "true" if update_data["enabled"] else "false"
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                (f"cron_enabled_{job_id}", val_str, now),
            )
            if job_id == OVERVIEW_SUMMARY_JOB_ID:
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('overview_summary_enabled', ?, ?)",
                    (val_str, now),
                )
            elif job_id == SESSION_ANALYTICS_JOB_ID:
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('session_analytics_enabled', ?, ?)",
                    (val_str, now),
                )
        if job_id == OVERVIEW_SUMMARY_JOB_ID:
            hours_val = update_data.get("interval_hours")
            if hours_val is None and update_data.get("minutes") is not None:
                hours_val = max(1, round(int(update_data["minutes"]) / 60))
            if hours_val is not None:
                hours = max(1, min(168, int(hours_val)))
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('overview_summary_interval_hours', ?, ?)",
                    (str(hours), now),
                )
        elif job_id.startswith(SESSION_ANALYTICS_JOB_PREFIX):
            slug = job_id.replace(SESSION_ANALYTICS_JOB_PREFIX, "")
            hours_val = update_data.get("interval_hours")
            if hours_val is None and update_data.get("minutes") is not None:
                hours_val = max(1, round(int(update_data["minutes"]) / 60))
            if hours_val is not None:
                hours = max(1, min(168, int(hours_val)))
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                    (f"session_analytics_interval_hours_{slug}", str(hours), now),
                )
        elif job_id == SESSION_ANALYTICS_JOB_ID:
            hours_val = update_data.get("interval_hours")
            if hours_val is None and update_data.get("minutes") is not None:
                hours_val = max(1, round(int(update_data["minutes"]) / 60))
            if hours_val is not None:
                hours = max(1, min(168, int(hours_val)))
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('session_analytics_interval_hours', ?, ?)",
                    (str(hours), now),
                )
        elif job_id.startswith("zero-factory-improvement-scanner-"):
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
        elif job_id == OVERVIEW_SUMMARY_JOB_ID:
            conn.executemany(
                "DELETE FROM settings WHERE key = ?",
                [
                    ("overview_summary_enabled",),
                    ("overview_summary_interval_hours",),
                    ("overview_summary_last_run_at",),
                    ("overview_summary_last_status",),
                    ("overview_summary_last_error",),
                ],
            )
        elif job_id.startswith(SESSION_ANALYTICS_JOB_PREFIX):
            slug = job_id.replace(SESSION_ANALYTICS_JOB_PREFIX, "")
            conn.executemany(
                "DELETE FROM settings WHERE key = ?",
                [
                    (f"session_analytics_interval_hours_{slug}",),
                    (f"session_analytics_last_run_at_{slug}",),
                    (f"session_analytics_last_status_{slug}",),
                    (f"session_analytics_last_error_{slug}",),
                ],
            )
        elif job_id == SESSION_ANALYTICS_JOB_ID:
            conn.executemany(
                "DELETE FROM settings WHERE key = ?",
                [
                    ("session_analytics_enabled",),
                    ("session_analytics_interval_hours",),
                    ("session_analytics_last_run_at",),
                    ("session_analytics_last_status",),
                    ("session_analytics_last_error",),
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


@router.post("/cron/summarize")
def summarize_builtin_cron_jobs():
    """Run a single on-demand LLM summary over the live cron job states (0 tokens unless invoked)."""
    try:
        from ..memory_service import (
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
            raise HTTPException(
                status_code=400,
                detail="No Hermes model configured (check ~/.hermes/config.yaml)",
            )
        scoped_openai_key = (
            ""
            if (not api_key or _is_openai_official_url(base_url))
            else _lookup_scoped_secret("OPENAI_API_KEY")
        )

    status_payload = get_builtin_cron_jobs()
    compact_jobs = [
        {
            "name": j.get("name"),
            "category": j.get("category"),
            "kind": j.get("kind"),
            "board": j.get("board_slug") or j.get("workdir") or None,
            "enabled": j.get("enabled"),
            "created_by": j.get("created_by"),
            "schedule": j.get("schedule_display"),
            "last_status": j.get("last_status"),
            "last_run_at": j.get("last_run_at"),
            "suppression_reason": j.get("suppression_reason"),
            "noop_streak": j.get("noop_streak"),
            "last_error": j.get("last_error"),
        }
        for j in status_payload.get("jobs", [])
    ]
    now_iso = datetime.now(timezone.utc).isoformat()
    prompt = (
        f"Current UTC time: {now_iso}\n"
        f"Master cron scheduler enabled: {status_payload.get('scheduler_enabled')}\n"
        "Summarize the Zero Factory cron jobs below in concise bullet points for an operator:\n"
        "- What ran recently (and outcomes/errors)\n"
        "- Why each suppressed/idle job is waiting (e.g. noop_backoff = cooldown * 2^streak capped at 24h, cadence_not_due, below_threshold)\n"
        "- Anything due now or needing attention (e.g. task-queue-check missing/stale last_run_at suggests `hermes gateway restart`)\n\n"
        f"Jobs:\n{json.dumps(compact_jobs, ensure_ascii=False)}"
    )
    endpoint = (base_url or "https://api.openai.com/v1").rstrip(
        "/"
    ) + "/chat/completions"
    payload = json.dumps(
        {
            "model": model,
            "temperature": 0.2,
            "messages": [
                {
                    "role": "system",
                    "content": "You write brief, factual operational summaries of Zero Factory cron status. Use plain concise bullets, no filler.",
                },
                {"role": "user", "content": prompt},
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
        else:
            if not scoped_openai_key or api_key != scoped_openai_key:
                headers["Authorization"] = f"Bearer {api_key}"

    env_timeout = os.environ.get("ZEROFACTORY_CRON_SUMMARY_TIMEOUT_SECONDS")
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
        raise HTTPException(
            status_code=502,
            detail=f"LLM summary request failed (HTTP {e.code}): {err_body or e.reason}",
        )
    except Exception as e:
        raise HTTPException(
            status_code=502,
            detail=f"LLM summary request failed: {e}",
        )

    summary = (
        body.get("choices", [{}])[0].get("message", {}).get("content", "") or ""
    ).strip()
    if not summary:
        raise HTTPException(status_code=502, detail="LLM returned an empty summary")
    return {
        "ok": True,
        "summary": summary,
        "model": model,
        "generated_at": now_iso,
    }


@router.post("/cron/custom")
def create_custom_cron_endpoint(req: CustomCronCreate):
    """Create a new SQLite-backed custom cron job (global or per-board; script, llm, or both)."""
    init_db()
    payload = (
        req.model_dump(exclude_unset=True)
        if hasattr(req, "model_dump")
        else req.dict(exclude_unset=True)
    )
    if (
        payload.get("interval_hours") is not None
        and payload.get("interval_minutes") is None
    ):
        payload["interval_minutes"] = int(payload["interval_hours"]) * 60
    try:
        job = create_custom_cron(payload)
        return {"ok": True, "job": job}
    except ValueError as e:
        msg = str(e)
        status = 409 if "already exists" in msg.lower() else 400
        raise HTTPException(status_code=status, detail=msg)


@router.get("/cron/custom/{job_id}")
def get_custom_cron_endpoint(job_id: str):
    """Fetch full details of a custom cron job."""
    init_db()
    job = get_custom_cron(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Custom cron '{job_id}' not found")
    return {"ok": True, "job": job}


@router.delete("/cron/custom/{job_id}")
@router.delete("/cron/{job_id}")
def delete_custom_cron_endpoint(job_id: str):
    """Delete a custom cron job (built-in cron jobs cannot be deleted)."""
    init_db()
    try:
        return delete_custom_cron(job_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/cron/{job_id}/runs")
def get_cron_job_runs_endpoint(job_id: str, limit: int = 20, tail_lines: int = 80):
    """Fetch recent cron_runs history and log output tail for a cron job."""
    init_db()
    return get_cron_run_logs(job_id, limit=limit, tail_lines=tail_lines)


@router.post("/cron/{job_id}/run")
def run_builtin_cron_job(job_id: str):
    """Trigger an immediate run of a built-in or custom Zero Factory cron job."""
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
    """Update schedule, enabled state, script, prompt, profile, or workdir of a cron job."""
    update_data = (
        req.model_dump(exclude_unset=True)
        if hasattr(req, "model_dump")
        else req.dict(exclude_unset=True)
    )
    try:
        return update_builtin_job(job_id, update_data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/cron/{job_id}/toggle")
@router.put("/cron/{job_id}/toggle")
def toggle_builtin_cron_job(
    job_id: str, req: CronToggleRequest | None = None, enabled: bool | None = None
):
    """Toggle a built-in or custom cron job between enabled and paused."""
    target_enabled = (
        req.enabled
        if (req and req.enabled is not None)
        else (enabled if enabled is not None else True)
    )
    try:
        return toggle_builtin_job(job_id, target_enabled)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/cron/{job_id}/reset")
@router.put("/cron/{job_id}/reset")
def reset_builtin_cron_job(job_id: str):
    """Reset a builtin cron job to its canonical default configuration."""
    return reset_builtin_job(job_id)

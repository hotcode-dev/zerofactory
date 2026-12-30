"""Zero Factory — SQLite-backed Custom Cron Service.

Provides per-board or global custom periodic automation using the same zero-token
wake-gate standard as built-in Zero Factory crons:
- ``script``: deterministic shell command / script via ``bash -lc`` (0 LLM tokens)
- ``llm``: direct background ``hermes`` subprocess using a ``zf-*`` profile
- ``both``: script-gated LLM — runs script first (0 tokens); exit 0 + non-empty stdout
  wakes the LLM with capped stdout (<= 32 KB) as context; exit 0 + empty stdout or
  exit 75 cleanly suppresses the LLM (0 tokens, ``skipped``); other non-zero fails.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_PLUGIN_ROOT = str(Path(__file__).resolve().parent.parent)
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)
_DASHBOARD_ROOT = str(Path(__file__).resolve().parent)
if _DASHBOARD_ROOT not in sys.path:
    sys.path.insert(0, _DASHBOARD_ROOT)

try:
    from .db import get_db_path, init_db
except (ImportError, ValueError):
    from dashboard.db import get_db_path, init_db  # type: ignore

from paths import get_board_repos_dir, get_hermes_home, get_zerofactory_db_path

_log = logging.getLogger(__name__)

CUSTOM_CRON_ID_PREFIX = "custom-"
VALID_CUSTOM_CRON_KINDS = ("script", "llm", "both")
VALID_SCHEDULE_KINDS = ("interval", "cron")
VALID_PROFILES = (
    "zf-orchestrator",
    "zf-goldfish",
    "zf-builder",
    "zf-reviewer",
)
SCRIPT_SKIP_EXIT_CODE = 75
SCRIPT_OUTPUT_MAX_BYTES = 32768
LAST_OUTPUT_MAX_CHARS = 4000
DEFAULT_SCRIPT_TIMEOUT_SECONDS = 120
DEFAULT_LLM_TIMEOUT_SECONDS = 3600
MIN_SCRIPT_TIMEOUT_SECONDS = 5
MAX_SCRIPT_TIMEOUT_SECONDS = 1800
MIN_LLM_TIMEOUT_SECONDS = 30
MAX_LLM_TIMEOUT_SECONDS = 86400
MIN_INTERVAL_MINUTES = 1
MAX_INTERVAL_MINUTES = 43200  # 30 days

_MONTH_ALIASES = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
_DOW_ALIASES = {
    "sun": 0,
    "mon": 1,
    "tue": 2,
    "wed": 3,
    "thu": 4,
    "fri": 5,
    "sat": 6,
}
_CRON_SHORTHANDS = {
    "@hourly": "0 * * * *",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@weekly": "0 0 * * 0",
    "@monthly": "0 0 1 * *",
}

# In-process registries for active custom cron executions
_lock = threading.Lock()
_active_custom_threads: dict[str, threading.Thread] = {}
_active_custom_script_procs: dict[str, subprocess.Popen] = {}
_active_custom_llm_procs: dict[str, subprocess.Popen] = {}


def is_custom_cron_id(job_id: str | None) -> bool:
    """Return True if job_id belongs to a custom cron."""
    return bool(job_id and str(job_id).startswith(CUSTOM_CRON_ID_PREFIX))


def normalize_custom_cron_id(raw_id: str | None, name: str | None = None) -> str:
    """Normalize and validate a custom cron ID (always prefixed with ``custom-``)."""
    candidate = (raw_id or "").strip().lower()
    if candidate.startswith("zero-factory-"):
        raise ValueError(
            "Custom cron ID cannot use reserved built-in prefix 'zero-factory-'"
        )
    if not candidate:
        candidate = (name or "").strip().lower()
    slug = re.sub(r"[^a-z0-9-]+", "-", candidate)
    slug = re.sub(r"-+", "-", slug).strip("-")
    if slug.startswith(CUSTOM_CRON_ID_PREFIX):
        slug = slug[len(CUSTOM_CRON_ID_PREFIX) :].strip("-")
    if not slug:
        raise ValueError("Custom cron requires a valid alphanumeric id or name")
    max_slug_len = 64 - len(CUSTOM_CRON_ID_PREFIX)
    slug = slug[:max_slug_len].rstrip("-")
    if not slug:
        raise ValueError("Custom cron requires a valid alphanumeric id or name")
    return f"{CUSTOM_CRON_ID_PREFIX}{slug}"


# ---------------------------------------------------------------------------
# Standard 5-field cron expression parser & local-time matcher (stdlib only)
# ---------------------------------------------------------------------------


def _parse_cron_atom(
    token: str,
    min_val: int,
    max_val: int,
    aliases: dict[str, int] | None = None,
    allow_seven_as_zero: bool = False,
) -> int:
    t = token.strip().lower()
    if aliases and t in aliases:
        return aliases[t]
    if not re.fullmatch(r"\d+", t):
        raise ValueError(f"Invalid cron value '{token}'")
    val = int(t)
    if allow_seven_as_zero and val == 7:
        val = 0
    if val < min_val or val > max_val:
        raise ValueError(f"Cron value '{token}' out of range [{min_val}..{max_val}]")
    return val


def _parse_cron_field(
    field_str: str,
    min_val: int,
    max_val: int,
    aliases: dict[str, int] | None = None,
    allow_seven_as_zero: bool = False,
) -> tuple[set[int], bool]:
    """Parse one 5-field cron component into ``(matching_values, is_wildcard)``."""
    raw = (field_str or "").strip()
    if not raw:
        raise ValueError("Empty cron field")
    is_wildcard = raw == "*"
    result: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            raise ValueError(f"Empty segment in cron field '{field_str}'")
        step = 1
        if "/" in part:
            pieces = part.split("/")
            if len(pieces) != 2 or not re.fullmatch(r"\d+", pieces[1].strip()):
                raise ValueError(f"Invalid step syntax '{part}'")
            step = int(pieces[1].strip())
            if step <= 0:
                raise ValueError(f"Cron step must be > 0 in '{part}'")
            base = pieces[0].strip()
        else:
            base = part

        if base == "*":
            start, end = min_val, max_val
        elif "-" in base:
            bounds = base.split("-")
            if len(bounds) != 2:
                raise ValueError(f"Invalid range '{base}'")
            start = _parse_cron_atom(
                bounds[0],
                min_val,
                max_val,
                aliases=aliases,
                allow_seven_as_zero=allow_seven_as_zero,
            )
            end = _parse_cron_atom(
                bounds[1],
                min_val,
                max_val,
                aliases=aliases,
                allow_seven_as_zero=allow_seven_as_zero,
            )
            # Support 5-0 or fri-sun wrap for DOW
            if allow_seven_as_zero and end == 0 and bounds[1].strip() == "7":
                end = 7
            if start > end:
                raise ValueError(f"Cron range start > end in '{base}'")
        else:
            val = _parse_cron_atom(
                base,
                min_val,
                max_val,
                aliases=aliases,
                allow_seven_as_zero=allow_seven_as_zero,
            )
            if "/" in part:
                start, end = val, max_val
            else:
                result.add(val)
                continue

        for v in range(start, end + 1, step):
            if allow_seven_as_zero and v == 7:
                result.add(0)
            elif min_val <= v <= max_val:
                result.add(v)

    if not result:
        raise ValueError(f"Cron field '{field_str}' matches no values")
    return result, is_wildcard


def parse_cron_expr(
    expr: str,
) -> tuple[set[int], set[int], set[int], set[int], set[int], bool, bool]:
    """Validate and parse a 5-field cron expression."""
    raw = (expr or "").strip()
    if not raw:
        raise ValueError("Cron expression cannot be empty")
    expanded = _CRON_SHORTHANDS.get(raw.lower(), raw)
    parts = expanded.split()
    if len(parts) != 5:
        raise ValueError(
            "Cron expression must have exactly 5 fields: 'min hour dom month dow'"
        )
    minutes, _ = _parse_cron_field(parts[0], 0, 59)
    hours, _ = _parse_cron_field(parts[1], 0, 23)
    doms, dom_wild = _parse_cron_field(parts[2], 1, 31)
    months, _ = _parse_cron_field(parts[3], 1, 12, aliases=_MONTH_ALIASES)
    dows, dow_wild = _parse_cron_field(
        parts[4], 0, 6, aliases=_DOW_ALIASES, allow_seven_as_zero=True
    )
    return minutes, hours, doms, months, dows, dom_wild, dow_wild


def validate_cron_expr(expr: str) -> str:
    """Validate a 5-field cron expression and return normalized string."""
    raw = (expr or "").strip()
    expanded = _CRON_SHORTHANDS.get(raw.lower(), raw)
    parse_cron_expr(expanded)
    return " ".join(expanded.split())


def cron_expr_matches_local_time(expr: str, ts: int | float) -> bool:
    """Return True if ``expr`` matches the local wall-clock minute of ``ts``."""
    minutes, hours, doms, months, dows, dom_wild, dow_wild = parse_cron_expr(expr)
    dt = datetime.fromtimestamp(float(ts))
    if dt.minute not in minutes or dt.hour not in hours or dt.month not in months:
        return False
    # Python weekday(): Mon=0..Sun=6 -> cron DOW: Sun=0, Mon=1..Sat=6
    cron_dow = (dt.weekday() + 1) % 7
    dom_match = dt.day in doms
    dow_match = cron_dow in dows
    if not dom_wild and not dow_wild:
        return dom_match or dow_match
    return dom_match and dow_match


# ---------------------------------------------------------------------------
# Process tracking helpers (PID files + active maps)
# ---------------------------------------------------------------------------


def _logs_dir() -> Path:
    d = get_hermes_home() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_file_token(job_id: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "_", str(job_id or "custom"))


def get_custom_cron_log_path(job_id: str) -> Path:
    return _logs_dir() / f"custom_cron_{_safe_file_token(job_id)}.log"


def _pid_file(job_id: str, phase: str) -> Path:
    return _logs_dir() / f"custom_cron_{phase}_{_safe_file_token(job_id)}.pid"


def _is_pid_alive(pid: int) -> bool:
    try:
        from dispatcher.process_manager import is_pid_alive

        return is_pid_alive(pid)
    except Exception:
        if pid <= 0:
            return False
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False


def _terminate_pg(proc: subprocess.Popen | None, pid: int | None) -> None:
    try:
        from dispatcher.process_manager import terminate_process_group

        terminate_process_group(proc, pid)
    except Exception:
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass


def _scan_active_pids(
    phase: str, active_map: dict[str, subprocess.Popen]
) -> dict[str, int]:
    active: dict[str, int] = {}
    prefix = f"custom_cron_{phase}_"
    logs_dir = _logs_dir()
    if logs_dir.exists():
        for pf in logs_dir.glob(f"{prefix}*.pid"):
            jid = pf.stem[len(prefix) :]
            try:
                pid = int(pf.read_text(encoding="utf-8").strip())
                if _is_pid_alive(pid):
                    active[jid] = pid
                else:
                    pf.unlink(missing_ok=True)
            except Exception:
                pf.unlink(missing_ok=True)
    with _lock:
        for jid, proc in list(active_map.items()):
            if proc is not None and proc.poll() is None and _is_pid_alive(proc.pid):
                active[jid] = proc.pid
    return active


def get_active_custom_cron_llm_pids() -> dict[str, int]:
    """Return mapping of custom cron job_id -> active LLM subprocess PID."""
    return _scan_active_pids("llm", _active_custom_llm_procs)


def get_active_custom_cron_script_pids() -> dict[str, int]:
    """Return mapping of custom cron job_id -> active script subprocess PID."""
    return _scan_active_pids("script", _active_custom_script_procs)


def is_custom_cron_running(job_id: str) -> bool:
    """Return True if a script or LLM execution for ``job_id`` is currently active."""
    with _lock:
        th = _active_custom_threads.get(job_id)
        if th is not None and th.is_alive():
            return True
    if job_id in get_active_custom_cron_script_pids():
        return True
    if job_id in get_active_custom_cron_llm_pids():
        return True
    return False


def kill_custom_cron(job_id: str) -> bool:
    """Terminate any active script or LLM process for ``job_id``."""
    killed = False
    for phase, amap in (
        ("script", _active_custom_script_procs),
        ("llm", _active_custom_llm_procs),
    ):
        with _lock:
            proc = amap.pop(job_id, None)
        if proc is not None and proc.poll() is None:
            _terminate_pg(proc, proc.pid)
            killed = True
        pf = _pid_file(job_id, phase)
        if pf.exists():
            try:
                pid = int(pf.read_text(encoding="utf-8").strip())
                if _is_pid_alive(pid):
                    _terminate_pg(None, pid)
                    killed = True
            except Exception:
                pass
            pf.unlink(missing_ok=True)
    return killed


def kill_board_custom_crons(board_slug: str, db_path: str | Path | None = None) -> int:
    """Terminate any active custom cron processes belonging to ``board_slug``."""
    if not board_slug:
        return 0
    count = 0
    try:
        conn = _open_conn(db_path)
        try:
            rows = conn.execute(
                "SELECT id FROM custom_crons WHERE board_slug = ?", (board_slug,)
            ).fetchall()
            for r in rows:
                jid = str(r[0])
                if kill_custom_cron(jid):
                    count += 1
        finally:
            conn.close()
    except Exception as e:
        _log.debug("kill_board_custom_crons(%s) skipped: %s", board_slug, e)
    return count


def delete_custom_crons_for_board(
    board_slug: str,
    conn: sqlite3.Connection | None = None,
    db_path: str | Path | None = None,
) -> int:
    """Kill active custom crons for ``board_slug`` and delete them from SQLite."""
    if not board_slug:
        return 0
    kill_board_custom_crons(board_slug, db_path=db_path)
    if conn is not None:
        try:
            cur = conn.execute(
                "DELETE FROM custom_crons WHERE board_slug = ?", (board_slug,)
            )
            return int(cur.rowcount or 0)
        except sqlite3.OperationalError:
            return 0
    c = _open_conn(db_path)
    try:
        cur = c.execute("DELETE FROM custom_crons WHERE board_slug = ?", (board_slug,))
        c.commit()
        return int(cur.rowcount or 0)
    except sqlite3.OperationalError:
        return 0
    finally:
        c.close()


# ---------------------------------------------------------------------------
# Internal DB helpers
# ---------------------------------------------------------------------------


def _open_conn(db_path: str | Path | None = None) -> sqlite3.Connection:
    if db_path is not None:
        eff = Path(db_path)
    else:
        init_db()
        eff = Path(os.environ.get("ZEROFACTORY_DB") or get_db_path())
    eff.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(eff), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA busy_timeout=15000;")
    return conn


def _table_exists(cursor: sqlite3.Cursor, table_name: str = "custom_crons") -> bool:
    try:
        row = cursor.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        ).fetchone()
        return row is not None
    except Exception:
        return False


def _format_schedule_display(
    schedule_kind: str, interval_minutes: int | None, cron_expr: str | None, kind: str
) -> str:
    if schedule_kind == "cron" and cron_expr:
        base = f"Cron ({cron_expr})"
    else:
        mins = max(1, int(interval_minutes or 60))
        if mins % 1440 == 0:
            days = mins // 1440
            base = f"Every {days}d"
        elif mins % 60 == 0:
            hours = mins // 60
            base = f"Every {hours}h"
        else:
            base = f"Every {mins}m"
    if kind == "script":
        return f"{base} (0 tokens)"
    if kind == "both":
        return f"{base} (script-gated)"
    return f"{base} (LLM)"


def _row_to_job_dict(
    row: sqlite3.Row | dict[str, Any],
    *,
    cursor: sqlite3.Cursor | None = None,
    now_ts: int | None = None,
) -> dict[str, Any]:
    r = dict(row)
    jid = str(r["id"])
    kind = str(r.get("kind") or "script")
    schedule_kind = str(r.get("schedule_kind") or "interval")
    interval_minutes = r.get("interval_minutes")
    if interval_minutes is not None:
        interval_minutes = int(interval_minutes)
    cron_expr = (r.get("cron_expr") or "").strip() or None
    enabled = bool(r.get("enabled", 1))
    board_slug = (r.get("board_slug") or "").strip() or None
    last_run_at = int(r.get("last_run_at") or 0)
    last_run_iso = (
        datetime.fromtimestamp(last_run_at, tz=timezone.utc).isoformat()
        if last_run_at > 0
        else None
    )
    running = is_custom_cron_running(jid)
    last_status = "running" if running else (str(r.get("last_status") or "") or "idle")
    last_error = (str(r.get("last_error") or "").strip()) or None
    last_output = str(r.get("last_output") or "")
    ts = int(now_ts if now_ts is not None else time.time())

    suppression_reason: str | None = None
    if not running:
        gate_ok, skip_reason = evaluate_custom_cron_wake_gate(
            cursor, r, ts, manual=False
        )
        if not gate_ok and skip_reason:
            suppression_reason = skip_reason

    if schedule_kind == "cron" and cron_expr:
        schedule_obj: dict[str, Any] = {"kind": "cron", "expr": cron_expr}
    else:
        schedule_obj = {
            "kind": "interval",
            "minutes": max(1, int(interval_minutes or 60)),
        }

    return {
        "id": jid,
        "name": str(r.get("name") or jid),
        "category": "custom",
        "is_custom": True,
        "kind": kind,
        "description": str(r.get("description") or ""),
        "board_slug": board_slug,
        "schedule": schedule_obj,
        "schedule_kind": schedule_kind,
        "interval_minutes": interval_minutes,
        "cron_expr": cron_expr,
        "schedule_display": _format_schedule_display(
            schedule_kind, interval_minutes, cron_expr, kind
        ),
        "script": str(r.get("script") or ""),
        "prompt": str(r.get("prompt") or ""),
        "profile": str(r.get("profile") or "zf-orchestrator"),
        "workdir": str(r.get("workdir") or ""),
        "script_timeout_seconds": int(
            r.get("script_timeout_seconds") or DEFAULT_SCRIPT_TIMEOUT_SECONDS
        ),
        "llm_timeout_seconds": int(
            r.get("llm_timeout_seconds") or DEFAULT_LLM_TIMEOUT_SECONDS
        ),
        "max_turns": int(r["max_turns"]) if r.get("max_turns") is not None else None,
        "enabled": enabled,
        "created_by": str(r.get("created_by") or "user"),
        "state": "running" if running else ("active" if enabled else "paused"),
        "status": "running" if running else "idle",
        "last_status": last_status,
        "last_error": last_error,
        "last_output": last_output,
        "last_run_at": last_run_iso,
        "suppression_reason": suppression_reason,
        "created_at": int(r.get("created_at") or 0),
        "updated_at": int(r.get("updated_at") or 0),
    }


def _validate_custom_cron_payload(
    merged: dict[str, Any], cursor: sqlite3.Cursor
) -> dict[str, Any]:
    name = str(merged.get("name") or "").strip()
    if not name:
        raise ValueError("Custom cron 'name' is required")
    if len(name) > 120:
        raise ValueError("Custom cron 'name' must be <= 120 characters")

    description = str(merged.get("description") or "").strip()[:1000]

    kind = str(merged.get("kind") or "script").strip().lower()
    if kind not in VALID_CUSTOM_CRON_KINDS:
        raise ValueError(
            f"Invalid kind '{kind}'. Must be one of: {', '.join(VALID_CUSTOM_CRON_KINDS)}"
        )

    schedule_kind = str(merged.get("schedule_kind") or "").strip().lower()
    cron_expr_raw = (merged.get("cron_expr") or "").strip()
    interval_raw = merged.get("interval_minutes")
    if not schedule_kind:
        schedule_kind = "cron" if cron_expr_raw else "interval"
    if schedule_kind not in VALID_SCHEDULE_KINDS:
        raise ValueError(
            f"Invalid schedule_kind '{schedule_kind}'. Must be one of: {', '.join(VALID_SCHEDULE_KINDS)}"
        )

    interval_minutes: int | None = None
    cron_expr: str | None = None
    if schedule_kind == "interval":
        if interval_raw is None:
            raise ValueError(
                "interval_minutes is required when schedule_kind='interval'"
            )
        try:
            interval_minutes = int(interval_raw)
        except (TypeError, ValueError) as exc:
            raise ValueError("interval_minutes must be an integer") from exc
        if (
            interval_minutes < MIN_INTERVAL_MINUTES
            or interval_minutes > MAX_INTERVAL_MINUTES
        ):
            raise ValueError(
                f"interval_minutes must be between {MIN_INTERVAL_MINUTES} and {MAX_INTERVAL_MINUTES}"
            )
    else:
        cron_expr = validate_cron_expr(cron_expr_raw)

    script = str(merged.get("script") or "").strip()
    prompt = str(merged.get("prompt") or "").strip()
    if kind in ("script", "both") and not script:
        raise ValueError(f"'script' is required when kind='{kind}'")
    if kind in ("llm", "both") and not prompt:
        raise ValueError(f"'prompt' is required when kind='{kind}'")

    profile = str(merged.get("profile") or "zf-orchestrator").strip()
    if profile not in VALID_PROFILES:
        raise ValueError(
            f"Invalid profile '{profile}'. Must be one of: {', '.join(VALID_PROFILES)}"
        )

    board_slug = str(merged.get("board_slug") or "").strip() or None
    if board_slug:
        row = cursor.execute(
            "SELECT slug FROM boards WHERE slug = ?", (board_slug,)
        ).fetchone()
        if not row:
            raise ValueError(f"Board '{board_slug}' not found")

    workdir = str(merged.get("workdir") or "").strip()

    try:
        script_timeout = int(
            merged.get("script_timeout_seconds") or DEFAULT_SCRIPT_TIMEOUT_SECONDS
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("script_timeout_seconds must be an integer") from exc
    script_timeout = max(
        MIN_SCRIPT_TIMEOUT_SECONDS, min(MAX_SCRIPT_TIMEOUT_SECONDS, script_timeout)
    )

    try:
        llm_timeout = int(
            merged.get("llm_timeout_seconds") or DEFAULT_LLM_TIMEOUT_SECONDS
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("llm_timeout_seconds must be an integer") from exc
    llm_timeout = max(
        MIN_LLM_TIMEOUT_SECONDS, min(MAX_LLM_TIMEOUT_SECONDS, llm_timeout)
    )

    max_turns_raw = merged.get("max_turns")
    max_turns: int | None = None
    if max_turns_raw is not None and str(max_turns_raw).strip() != "":
        try:
            max_turns = int(max_turns_raw)
        except (TypeError, ValueError) as exc:
            raise ValueError("max_turns must be an integer") from exc
        max_turns = max(1, min(500, max_turns))

    enabled = bool(merged.get("enabled", True))
    created_by = str(merged.get("created_by") or "user").strip()[:80] or "user"

    return {
        "name": name,
        "description": description,
        "board_slug": board_slug,
        "kind": kind,
        "schedule_kind": schedule_kind,
        "interval_minutes": interval_minutes,
        "cron_expr": cron_expr,
        "script": script,
        "prompt": prompt,
        "profile": profile,
        "workdir": workdir,
        "script_timeout_seconds": script_timeout,
        "llm_timeout_seconds": llm_timeout,
        "max_turns": max_turns,
        "enabled": 1 if enabled else 0,
        "created_by": created_by,
    }


# ---------------------------------------------------------------------------
# Public CRUD API
# ---------------------------------------------------------------------------


def list_custom_crons(
    *,
    board_slug: str | None = None,
    include_disabled_boards: bool = False,
    conn: sqlite3.Connection | None = None,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """List custom crons with live status and wake-gate suppression reasons."""
    close_conn = conn is None
    c = conn if conn is not None else _open_conn(db_path)
    try:
        cursor = c.cursor()
        if not _table_exists(cursor):
            return []
        params: list[Any] = []
        where_clauses: list[str] = []
        if board_slug:
            where_clauses.append("c.board_slug = ?")
            params.append(board_slug)
        if not include_disabled_boards:
            where_clauses.append(
                "(c.board_slug IS NULL OR EXISTS ("
                "SELECT 1 FROM boards b WHERE b.slug = c.board_slug AND COALESCE(b.enabled, 1) != 0"
                "))"
            )
        sql = "SELECT c.* FROM custom_crons c"
        if where_clauses:
            sql += " WHERE " + " AND ".join(where_clauses)
        sql += " ORDER BY COALESCE(c.board_slug, '') ASC, c.name ASC, c.id ASC"
        rows = cursor.execute(sql, params).fetchall()
        now_ts = int(time.time())
        return [_row_to_job_dict(r, cursor=cursor, now_ts=now_ts) for r in rows]
    finally:
        if close_conn:
            c.close()


def get_custom_cron(
    job_id: str,
    *,
    conn: sqlite3.Connection | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Fetch a single custom cron by ID."""
    close_conn = conn is None
    c = conn if conn is not None else _open_conn(db_path)
    try:
        cursor = c.cursor()
        if not _table_exists(cursor):
            return None
        row = cursor.execute(
            "SELECT * FROM custom_crons WHERE id = ?", (job_id,)
        ).fetchone()
        if not row:
            return None
        return _row_to_job_dict(row, cursor=cursor, now_ts=int(time.time()))
    finally:
        if close_conn:
            c.close()


def create_custom_cron(
    data: dict[str, Any],
    *,
    conn: sqlite3.Connection | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Validate and insert a new custom cron job."""
    close_conn = conn is None
    c = conn if conn is not None else _open_conn(db_path)
    try:
        cursor = c.cursor()
        validated = _validate_custom_cron_payload(data, cursor)
        explicit_id = (data.get("id") or "").strip()
        base_id = normalize_custom_cron_id(explicit_id or None, validated["name"])
        job_id = base_id
        if explicit_id:
            if cursor.execute(
                "SELECT 1 FROM custom_crons WHERE id = ?", (job_id,)
            ).fetchone():
                raise ValueError(f"Custom cron '{job_id}' already exists")
        else:
            suffix = 2
            while cursor.execute(
                "SELECT 1 FROM custom_crons WHERE id = ?", (job_id,)
            ).fetchone():
                trim = 64 - len(f"-{suffix}")
                job_id = f"{base_id[:trim].rstrip('-')}-{suffix}"
                suffix += 1

        now_ts = int(time.time())
        cursor.execute(
            """
            INSERT INTO custom_crons (
                id, name, description, board_slug, kind, schedule_kind,
                interval_minutes, cron_expr, script, prompt, profile, workdir,
                script_timeout_seconds, llm_timeout_seconds, max_turns,
                enabled, created_by, last_run_at, last_status, last_error,
                last_output, created_at, updated_at
            ) VALUES (
                ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?,
                ?, ?, ?,
                ?, ?, 0, 'idle', '',
                '', ?, ?
            )
            """,
            (
                job_id,
                validated["name"],
                validated["description"],
                validated["board_slug"],
                validated["kind"],
                validated["schedule_kind"],
                validated["interval_minutes"],
                validated["cron_expr"],
                validated["script"],
                validated["prompt"],
                validated["profile"],
                validated["workdir"],
                validated["script_timeout_seconds"],
                validated["llm_timeout_seconds"],
                validated["max_turns"],
                validated["enabled"],
                validated["created_by"],
                now_ts,
                now_ts,
            ),
        )
        if close_conn:
            c.commit()
        row = cursor.execute(
            "SELECT * FROM custom_crons WHERE id = ?", (job_id,)
        ).fetchone()
        return _row_to_job_dict(row, cursor=cursor, now_ts=now_ts)
    finally:
        if close_conn:
            c.close()


def update_custom_cron(
    job_id: str,
    patch: dict[str, Any],
    *,
    conn: sqlite3.Connection | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Update an existing custom cron job and return its updated representation."""
    close_conn = conn is None
    c = conn if conn is not None else _open_conn(db_path)
    try:
        cursor = c.cursor()
        row = cursor.execute(
            "SELECT * FROM custom_crons WHERE id = ?", (job_id,)
        ).fetchone()
        if not row:
            raise LookupError(f"Custom cron '{job_id}' not found")
        merged = dict(row)
        merged["enabled"] = bool(merged.get("enabled", 1))

        # Support convenience aliases from generic CronJobUpdate payload
        normalized_patch = dict(patch)
        if (
            "minutes" in normalized_patch
            and normalized_patch["minutes"] is not None
            and "interval_minutes" not in normalized_patch
        ):
            normalized_patch["interval_minutes"] = normalized_patch["minutes"]
        if (
            "interval_hours" in normalized_patch
            and normalized_patch["interval_hours"] is not None
            and "interval_minutes" not in normalized_patch
        ):
            normalized_patch["interval_minutes"] = (
                int(normalized_patch["interval_hours"]) * 60
            )

        updatable_keys = (
            "name",
            "description",
            "board_slug",
            "kind",
            "schedule_kind",
            "interval_minutes",
            "cron_expr",
            "script",
            "prompt",
            "profile",
            "workdir",
            "script_timeout_seconds",
            "llm_timeout_seconds",
            "max_turns",
            "enabled",
            "created_by",
        )
        for k in updatable_keys:
            if k in normalized_patch and normalized_patch[k] is not None:
                merged[k] = normalized_patch[k]
            elif k in ("board_slug", "max_turns", "cron_expr", "interval_minutes") and (
                k in normalized_patch and normalized_patch[k] is None
            ):
                # Allow explicit clearing when passed intentionally via dedicated patch
                if k == "board_slug" and "clear_board" in normalized_patch:
                    merged[k] = None
                elif k == "max_turns" and "clear_max_turns" in normalized_patch:
                    merged[k] = None

        # If caller switched schedule_kind to interval without giving interval_minutes, default to 60
        if (
            merged.get("schedule_kind") == "interval"
            and merged.get("interval_minutes") is None
        ):
            merged["interval_minutes"] = 60

        validated = _validate_custom_cron_payload(merged, cursor)
        now_ts = int(time.time())
        cursor.execute(
            """
            UPDATE custom_crons SET
                name = ?,
                description = ?,
                board_slug = ?,
                kind = ?,
                schedule_kind = ?,
                interval_minutes = ?,
                cron_expr = ?,
                script = ?,
                prompt = ?,
                profile = ?,
                workdir = ?,
                script_timeout_seconds = ?,
                llm_timeout_seconds = ?,
                max_turns = ?,
                enabled = ?,
                created_by = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                validated["name"],
                validated["description"],
                validated["board_slug"],
                validated["kind"],
                validated["schedule_kind"],
                validated["interval_minutes"],
                validated["cron_expr"],
                validated["script"],
                validated["prompt"],
                validated["profile"],
                validated["workdir"],
                validated["script_timeout_seconds"],
                validated["llm_timeout_seconds"],
                validated["max_turns"],
                validated["enabled"],
                validated["created_by"],
                now_ts,
                job_id,
            ),
        )
        if close_conn:
            c.commit()
        if not validated["enabled"]:
            kill_custom_cron(job_id)
        updated_row = cursor.execute(
            "SELECT * FROM custom_crons WHERE id = ?", (job_id,)
        ).fetchone()
        return _row_to_job_dict(updated_row, cursor=cursor, now_ts=now_ts)
    finally:
        if close_conn:
            c.close()


def toggle_custom_cron(
    job_id: str,
    enabled: bool,
    *,
    conn: sqlite3.Connection | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Enable or pause a custom cron job (kills active process if pausing)."""
    close_conn = conn is None
    c = conn if conn is not None else _open_conn(db_path)
    try:
        cursor = c.cursor()
        row = cursor.execute(
            "SELECT id FROM custom_crons WHERE id = ?", (job_id,)
        ).fetchone()
        if not row:
            raise LookupError(f"Custom cron '{job_id}' not found")
        now_ts = int(time.time())
        cursor.execute(
            "UPDATE custom_crons SET enabled = ?, updated_at = ? WHERE id = ?",
            (1 if enabled else 0, now_ts, job_id),
        )
        if close_conn:
            c.commit()
        if not enabled:
            kill_custom_cron(job_id)
        return {"ok": True, "id": job_id, "enabled": bool(enabled)}
    finally:
        if close_conn:
            c.close()


def delete_custom_cron(
    job_id: str,
    *,
    conn: sqlite3.Connection | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Kill any active process and permanently delete a custom cron job."""
    if not is_custom_cron_id(job_id):
        raise ValueError(
            f"Cannot delete built-in cron job '{job_id}'. Only custom crons ('custom-*') can be deleted."
        )
    kill_custom_cron(job_id)
    close_conn = conn is None
    c = conn if conn is not None else _open_conn(db_path)
    try:
        cursor = c.cursor()
        cur = cursor.execute("DELETE FROM custom_crons WHERE id = ?", (job_id,))
        if cur.rowcount == 0:
            raise LookupError(f"Custom cron '{job_id}' not found")
        if close_conn:
            c.commit()
        return {"ok": True, "id": job_id, "deleted": True}
    finally:
        if close_conn:
            c.close()


# ---------------------------------------------------------------------------
# Wake-gate & Execution Engine
# ---------------------------------------------------------------------------


def _check_global_llm_capacity(
    cursor: sqlite3.Cursor | None, db_path: str | Path | None = None
) -> tuple[bool, str]:
    try:
        from dispatcher.config import DEFAULT_MAX_CONCURRENT_LLM_WORKERS
        from dispatcher.scanner import _global_llm_occupancy
        from settings import load_settings
    except Exception:
        return True, ""

    close_conn = False
    cur = cursor
    conn: sqlite3.Connection | None = None
    if cur is None:
        conn = _open_conn(db_path)
        cur = conn.cursor()
        close_conn = True
    try:
        total_running = int(
            cur.execute(
                "SELECT COUNT(*) FROM tasks WHERE status = 'running'"
            ).fetchone()[0]
            or 0
        )
        try:
            max_llm = int(
                load_settings(cur).get(
                    "max_concurrent_llm_workers", DEFAULT_MAX_CONCURRENT_LLM_WORKERS
                )
            )
        except Exception:
            max_llm = DEFAULT_MAX_CONCURRENT_LLM_WORKERS
        if _global_llm_occupancy(total_running) >= max_llm:
            return False, "global_llm_cap"
        return True, ""
    finally:
        if close_conn and conn is not None:
            conn.close()


def evaluate_custom_cron_wake_gate(
    cursor: sqlite3.Cursor | None,
    job: dict[str, Any] | sqlite3.Row,
    now: int,
    *,
    manual: bool = False,
) -> tuple[bool, str]:
    """Evaluate zero-token wake-gate for a custom cron job."""
    r = dict(job)
    jid = str(r["id"])
    board_slug = (r.get("board_slug") or "").strip() or None

    # 1. Board enabled check (always enforced, even on manual run)
    if board_slug and cursor is not None:
        try:
            b_row = cursor.execute(
                "SELECT COALESCE(enabled, 1) FROM boards WHERE slug = ?",
                (board_slug,),
            ).fetchone()
            if b_row is None or not bool(b_row[0]):
                return False, "board_disabled"
        except Exception:
            pass

    # 2. Single-flight overlap check
    if is_custom_cron_running(jid):
        return False, "already_running"

    if not manual:
        # 3. Job enabled toggle
        if not bool(r.get("enabled", 1)):
            return False, "disabled"

        # 4. Schedule due check
        schedule_kind = str(r.get("schedule_kind") or "interval")
        last_run_at = int(r.get("last_run_at") or 0)
        if schedule_kind == "cron":
            expr = str(r.get("cron_expr") or "").strip()
            if not expr:
                return False, "invalid_schedule"
            if last_run_at > 0 and (last_run_at // 60) == (int(now) // 60):
                return False, "already_ran_this_minute"
            try:
                if not cron_expr_matches_local_time(expr, now):
                    return False, "schedule_not_due"
            except Exception:
                return False, "invalid_schedule"
        else:
            interval_min = max(1, int(r.get("interval_minutes") or 60))
            interval_sec = interval_min * 60
            if last_run_at > 0 and (int(now) - last_run_at) < interval_sec:
                rem_min = max(1, (interval_sec - (int(now) - last_run_at) + 59) // 60)
                return False, f"cooldown:{rem_min}m"

    # 5. Pure LLM crons respect global_llm_cap up front; script-gated ('both') crons
    # run their 0-token script gate first and only check global_llm_cap if waking LLM.
    if str(r.get("kind") or "script") == "llm":
        cap_ok, cap_reason = _check_global_llm_capacity(cursor)
        if not cap_ok:
            return False, cap_reason

    return True, ""


def _resolve_custom_cron_workdir(
    job: dict[str, Any], db_path: str | Path | None = None
) -> str:
    explicit = str(job.get("workdir") or "").strip()
    if explicit:
        p = Path(os.path.expanduser(explicit))
        if p.is_dir():
            return str(p)
    board_slug = (job.get("board_slug") or "").strip() or None
    if board_slug:
        try:
            from dispatcher.worktree import resolve_task_repo_path

            conn = _open_conn(db_path)
            try:
                repo = resolve_task_repo_path(conn.cursor(), board_slug, None)
                if repo and repo.is_dir():
                    return str(repo)
            finally:
                conn.close()
        except Exception:
            pass
        repos_dir = get_board_repos_dir(board_slug)
        if repos_dir.is_dir():
            return str(repos_dir)
    zf_dir = get_zerofactory_db_path().parent
    zf_dir.mkdir(parents=True, exist_ok=True)
    return str(zf_dir)


def _record_custom_cron_result(
    job_id: str,
    *,
    board_slug: str | None,
    status: str,
    error: str = "",
    output: str = "",
    details: str = "",
    started_at: int,
    finished_at: int | None = None,
    db_path: str | Path | None = None,
) -> None:
    fin = int(finished_at if finished_at is not None else time.time())
    err_trim = (error or "").strip()[:1000]
    out_trim = (output or "")[-LAST_OUTPUT_MAX_CHARS:]
    try:
        conn = _open_conn(db_path)
        try:
            conn.execute(
                """
                UPDATE custom_crons
                SET last_status = ?, last_error = ?, last_output = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, err_trim, out_trim, fin, job_id),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        _log.debug("Failed updating custom_crons outcome for %s: %s", job_id, e)

    try:
        from dashboard.summary_service import record_cron_run_standalone

        record_cron_run_standalone(
            job_id,
            "custom",
            board_slug=board_slug or "",
            status=status,
            details=(details or err_trim or out_trim)[:500],
            started_at=started_at,
            finished_at=fin,
            db_path=db_path,
        )
    except Exception as e:
        _log.debug("Failed recording cron_runs for custom cron %s: %s", job_id, e)


def _build_custom_llm_prompt(
    job: dict[str, Any],
    *,
    workdir: str,
    script_output: str | None = None,
) -> str:
    base_prompt = str(job.get("prompt") or "").strip()
    board_slug = (job.get("board_slug") or "").strip()
    header_lines = [
        f"You are executing Zero Factory custom cron '{job['name']}' (id: {job['id']}).",
        f"- Scope: {'board ' + board_slug if board_slug else 'global'}",
        f"- Working directory: {workdir}",
    ]
    if board_slug:
        header_lines.append(
            f"- You may use `hermes zerofactory` CLI commands (e.g. `create`, `list`, `cron list --board {board_slug}`) as needed."
        )
    header = "\n".join(header_lines)

    if script_output is not None:
        encoded = script_output.encode("utf-8", errors="replace")
        if len(encoded) > SCRIPT_OUTPUT_MAX_BYTES:
            capped = (
                encoded[:SCRIPT_OUTPUT_MAX_BYTES].decode("utf-8", errors="replace")
                + "\n... [truncated to 32 KB]"
            )
        else:
            capped = script_output
        if "{{script_output}}" in base_prompt:
            body = base_prompt.replace("{{script_output}}", capped)
        else:
            body = f"{base_prompt}\n\n## Script Gate Output\n```\n{capped}\n```"
    else:
        body = base_prompt

    return f"{header}\n\n{body}"


def _run_script_phase(
    job: dict[str, Any],
    *,
    workdir: str,
    log_path: Path,
) -> tuple[int, str, str, bool]:
    """Execute the script phase via ``bash -lc``.

    Returns ``(returncode, stdout, stderr, timed_out)``.
    """
    job_id = str(job["id"])
    script = str(job.get("script") or "")
    timeout = max(
        MIN_SCRIPT_TIMEOUT_SECONDS,
        min(
            MAX_SCRIPT_TIMEOUT_SECONDS,
            int(job.get("script_timeout_seconds") or DEFAULT_SCRIPT_TIMEOUT_SECONDS),
        ),
    )
    env = os.environ.copy()
    env.update(
        {
            "ZF_CRON_ID": job_id,
            "ZF_CRON_NAME": str(job.get("name") or job_id),
            "ZF_BOARD_SLUG": str(job.get("board_slug") or ""),
            "ZF_WORKDIR": workdir,
            "ZEROFACTORY_DISABLE_DISPATCHER": "1",
        }
    )
    pf = _pid_file(job_id, "script")
    proc: subprocess.Popen | None = None
    timed_out = False
    try:
        proc = subprocess.Popen(
            ["bash", "-lc", script],
            cwd=workdir,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            text=True,
            errors="replace",
            start_new_session=True,
        )
        with _lock:
            _active_custom_script_procs[job_id] = proc
        try:
            pf.write_text(str(proc.pid), encoding="utf-8")
        except Exception:
            pass
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
            rc = int(proc.returncode if proc.returncode is not None else 1)
        except subprocess.TimeoutExpired:
            timed_out = True
            _terminate_pg(proc, proc.pid)
            try:
                stdout, stderr = proc.communicate(timeout=5)
            except Exception:
                stdout, stderr = "", ""
            rc = 124
    except Exception as exc:
        stdout, stderr, rc = "", f"Script spawn failed: {exc}", 1
    finally:
        with _lock:
            _active_custom_script_procs.pop(job_id, None)
        pf.unlink(missing_ok=True)

    try:
        with open(log_path, "a", encoding="utf-8", errors="replace") as lf:
            lf.write(f"[script] exit={rc} timed_out={timed_out}\n")
            if stdout:
                lf.write(f"--- stdout ---\n{stdout}\n")
            if stderr:
                lf.write(f"--- stderr ---\n{stderr}\n")
    except Exception:
        pass

    return rc, stdout or "", stderr or "", timed_out


def _run_llm_phase(
    job: dict[str, Any],
    *,
    workdir: str,
    prompt: str,
    log_path: Path,
    db_path: str | Path | None = None,
) -> tuple[int, str, bool, str | None]:
    """Execute the LLM phase via a direct ``hermes`` subprocess.

    Enforces the global ``task_timeout_seconds`` (wall-clock cap) and
    ``inactivity_timeout_seconds`` (log mtime idle limit) settings shared across
    all Zero Factory LLM workers and crons.

    Returns ``(returncode, output_tail, timed_out, timeout_reason)``.
    """
    job_id = str(job["id"])
    if os.environ.get("ZEROFACTORY_SKIP_WORKER_SPAWN"):
        with open(log_path, "a", encoding="utf-8") as lf:
            lf.write("[llm] skipped via ZEROFACTORY_SKIP_WORKER_SPAWN\n")
        return 0, "LLM spawn skipped via ZEROFACTORY_SKIP_WORKER_SPAWN", False, None

    profile = str(job.get("profile") or "zf-orchestrator")
    eff_db = Path(db_path) if db_path is not None else None
    try:
        from dispatcher.config import (
            evaluate_llm_timeout,
            get_global_max_turns,
            get_inactivity_timeout_seconds,
            get_task_timeout_seconds,
        )

        task_timeout = get_task_timeout_seconds(db_path=eff_db)
        inactivity_timeout = get_inactivity_timeout_seconds(db_path=eff_db)
    except Exception:
        from settings import (
            DEFAULT_INACTIVITY_TIMEOUT_SECONDS,
            DEFAULT_TASK_TIMEOUT_SECONDS,
        )

        task_timeout = DEFAULT_TASK_TIMEOUT_SECONDS
        inactivity_timeout = DEFAULT_INACTIVITY_TIMEOUT_SECONDS
        evaluate_llm_timeout = None
        get_global_max_turns = None

    max_turns = job.get("max_turns")
    if max_turns is None:
        try:
            if get_global_max_turns is not None:
                max_turns = get_global_max_turns(db_path=eff_db)
            else:
                max_turns = 100
        except Exception:
            max_turns = 100
    max_turns = max(1, int(max_turns))

    local_hermes = Path.home() / ".local" / "bin" / "hermes"
    hermes_bin = (
        os.environ.get("HERMES_BIN")
        or shutil.which("hermes")
        or (str(local_hermes) if local_hermes.exists() else "hermes")
    )

    unattended = False
    _sanitize_query = lambda s: s  # noqa: E731
    try:
        from dispatcher.worker_spawner import (
            build_minimal_child_env,
            is_unattended_approvals_enabled,
            sanitize_hermes_query,
        )

        _sanitize_query = sanitize_hermes_query
        unattended = is_unattended_approvals_enabled()
        env = build_minimal_child_env(
            {
                "HERMES_PROFILE": profile,
                "ZF_CRON_ID": job_id,
                "ZF_CRON_NAME": str(job.get("name") or job_id),
                "ZF_BOARD_SLUG": str(job.get("board_slug") or ""),
                "ZF_WORKDIR": workdir,
                "ZEROFACTORY_CUSTOM_CRON_ID": job_id,
                "ZEROFACTORY_DISABLE_DISPATCHER": "1",
            }
        )
    except Exception:
        env = os.environ.copy()
        env.update(
            {
                "HERMES_PROFILE": profile,
                "ZF_CRON_ID": job_id,
                "ZF_CRON_NAME": str(job.get("name") or job_id),
                "ZF_BOARD_SLUG": str(job.get("board_slug") or ""),
                "ZF_WORKDIR": workdir,
                "ZEROFACTORY_CUSTOM_CRON_ID": job_id,
                "ZEROFACTORY_DISABLE_DISPATCHER": "1",
            }
        )

    cmd = [hermes_bin, "-p", profile]
    if unattended:
        cmd.extend(["--yolo", "--accept-hooks"])
    cmd.extend(
        ["--cli", "chat", "--max-turns", str(max_turns), "-q", _sanitize_query(prompt)]
    )

    pf = _pid_file(job_id, "llm")
    proc: subprocess.Popen | None = None
    timed_out = False
    timeout_reason: str | None = None
    start_offset = log_path.stat().st_size if log_path.exists() else 0
    try:
        started_at = int(time.time())
        with open(log_path, "ab") as lf:
            lf.write(
                (
                    f"[llm] spawning profile={profile} max_turns={max_turns} "
                    f"task_timeout={task_timeout}s inactivity_timeout={inactivity_timeout}s\n"
                ).encode("utf-8")
            )
            lf.flush()
            proc = subprocess.Popen(
                cmd,
                cwd=workdir,
                stdin=subprocess.DEVNULL,
                stdout=lf,
                stderr=subprocess.STDOUT,
                env=env,
                start_new_session=True,
            )
        with _lock:
            _active_custom_llm_procs[job_id] = proc
        try:
            pf.write_text(str(proc.pid), encoding="utf-8")
        except Exception:
            pass
        poll_interval = min(1.0, max(0.05, min(task_timeout, inactivity_timeout) / 4.0))
        while True:
            try:
                rc = int(proc.wait(timeout=poll_interval))
                break
            except subprocess.TimeoutExpired:
                now_ts = int(time.time())
                if evaluate_llm_timeout is not None:
                    is_to, to_reason, _ = evaluate_llm_timeout(
                        now=now_ts,
                        started_at=started_at,
                        log_path=log_path,
                        task_timeout=task_timeout,
                        inactivity_timeout=inactivity_timeout,
                        label="LLM",
                    )
                else:
                    running_s = max(0, now_ts - started_at)
                    is_to = running_s > task_timeout
                    to_reason = (
                        f"LLM exceeded running timeout ({running_s}s > {task_timeout}s)"
                        if is_to
                        else None
                    )
                if is_to:
                    timed_out = True
                    timeout_reason = to_reason
                    _terminate_pg(proc, proc.pid)
                    try:
                        proc.wait(timeout=5)
                    except Exception:
                        pass
                    rc = 124
                    break
    except Exception as exc:
        try:
            with open(log_path, "a", encoding="utf-8", errors="replace") as lf:
                lf.write(f"[llm] spawn failed: {exc}\n")
        except Exception:
            pass
        return 1, f"LLM spawn failed: {exc}", False, None
    finally:
        with _lock:
            _active_custom_llm_procs.pop(job_id, None)
        pf.unlink(missing_ok=True)

    output_tail = ""
    try:
        with open(log_path, "rb") as rf:
            rf.seek(start_offset)
            chunk = rf.read().decode("utf-8", errors="replace")
            output_tail = chunk[-LAST_OUTPUT_MAX_CHARS:]
    except Exception:
        pass
    return rc, output_tail, timed_out, timeout_reason


def _execute_custom_cron_worker(
    job: dict[str, Any],
    *,
    started_at: int,
    db_path: str | Path | None = None,
) -> None:
    job_id = str(job["id"])
    board_slug = (job.get("board_slug") or "").strip() or None
    kind = str(job.get("kind") or "script")
    workdir = _resolve_custom_cron_workdir(job, db_path=db_path)
    log_path = get_custom_cron_log_path(job_id)

    ts_iso = datetime.fromtimestamp(started_at, tz=timezone.utc).isoformat()
    try:
        with open(log_path, "w", encoding="utf-8") as lf:
            lf.write(
                f"=== Custom Cron Run: {job_id} ({job.get('name')}) | kind={kind} | cwd={workdir} | started={ts_iso} ===\n"
            )
    except Exception:
        pass

    try:
        if kind == "script":
            rc, stdout, stderr, timed_out = _run_script_phase(
                job, workdir=workdir, log_path=log_path
            )
            combined = (stdout + ("\n" + stderr if stderr else "")).strip()
            if timed_out:
                _record_custom_cron_result(
                    job_id,
                    board_slug=board_slug,
                    status="timed_out",
                    error=f"Script timed out after {job.get('script_timeout_seconds', DEFAULT_SCRIPT_TIMEOUT_SECONDS)}s",
                    output=combined,
                    details="Script timed out",
                    started_at=started_at,
                    db_path=db_path,
                )
            elif rc == 0:
                _record_custom_cron_result(
                    job_id,
                    board_slug=board_slug,
                    status="ok",
                    output=combined,
                    details=(combined[:300] if combined else "Script exited 0"),
                    started_at=started_at,
                    db_path=db_path,
                )
            else:
                err_msg = (stderr or stdout or f"Script exited with code {rc}").strip()
                _record_custom_cron_result(
                    job_id,
                    board_slug=board_slug,
                    status="failed",
                    error=f"Exit {rc}: {err_msg}"[:1000],
                    output=combined,
                    details=f"Script failed (exit {rc})",
                    started_at=started_at,
                    db_path=db_path,
                )
            return

        script_output: str | None = None
        if kind == "both":
            rc, stdout, stderr, timed_out = _run_script_phase(
                job, workdir=workdir, log_path=log_path
            )
            combined = (stdout + ("\n" + stderr if stderr else "")).strip()
            if timed_out:
                _record_custom_cron_result(
                    job_id,
                    board_slug=board_slug,
                    status="timed_out",
                    error=f"Script gate timed out after {job.get('script_timeout_seconds', DEFAULT_SCRIPT_TIMEOUT_SECONDS)}s",
                    output=combined,
                    details="Script gate timed out (LLM not woken)",
                    started_at=started_at,
                    db_path=db_path,
                )
                return
            if rc == SCRIPT_SKIP_EXIT_CODE or (rc == 0 and not stdout.strip()):
                reason = (
                    f"exit {SCRIPT_SKIP_EXIT_CODE}"
                    if rc == SCRIPT_SKIP_EXIT_CODE
                    else "empty stdout"
                )
                _record_custom_cron_result(
                    job_id,
                    board_slug=board_slug,
                    status="skipped",
                    output=combined or f"Suppressed cleanly by script gate ({reason})",
                    details=f"script_gate_skipped ({reason}, 0 tokens)",
                    started_at=started_at,
                    db_path=db_path,
                )
                return
            if rc != 0:
                err_msg = (stderr or stdout or f"Script exited with code {rc}").strip()
                _record_custom_cron_result(
                    job_id,
                    board_slug=board_slug,
                    status="failed",
                    error=f"Script gate exit {rc}: {err_msg}"[:1000],
                    output=combined,
                    details=f"Script gate failed (exit {rc}, LLM not woken)",
                    started_at=started_at,
                    db_path=db_path,
                )
                return

            # Script gate passed with non-empty output -> verify LLM capacity before waking LLM
            cap_ok, cap_reason = _check_global_llm_capacity(None, db_path=db_path)
            if not cap_ok:
                _record_custom_cron_result(
                    job_id,
                    board_slug=board_slug,
                    status="skipped",
                    output=stdout,
                    details=f"Script passed but LLM suppressed: {cap_reason}",
                    started_at=started_at,
                    db_path=db_path,
                )
                return
            script_output = stdout

        # LLM execution (kind == 'llm' or 'both' after passing script gate)
        llm_prompt = _build_custom_llm_prompt(
            job, workdir=workdir, script_output=script_output
        )
        llm_res = _run_llm_phase(
            job,
            workdir=workdir,
            prompt=llm_prompt,
            log_path=log_path,
            db_path=db_path,
        )
        if len(llm_res) == 4:
            rc, out_tail, timed_out, timeout_reason = llm_res
        else:
            rc, out_tail, timed_out = llm_res
            timeout_reason = None
        if timed_out:
            err_detail = timeout_reason or "LLM subprocess timed out"
            _record_custom_cron_result(
                job_id,
                board_slug=board_slug,
                status="timed_out",
                error=err_detail[:1000],
                output=out_tail,
                details=err_detail[:300],
                started_at=started_at,
                db_path=db_path,
            )
        elif rc == 0:
            _record_custom_cron_result(
                job_id,
                board_slug=board_slug,
                status="ok",
                output=out_tail,
                details=f"LLM ({job.get('profile') or 'zf-orchestrator'}) completed",
                started_at=started_at,
                db_path=db_path,
            )
        else:
            _record_custom_cron_result(
                job_id,
                board_slug=board_slug,
                status="failed",
                error=f"LLM exited with code {rc}: {out_tail[-400:]}"[:1000],
                output=out_tail,
                details=f"LLM failed (exit {rc})",
                started_at=started_at,
                db_path=db_path,
            )
    except Exception as exc:
        _record_custom_cron_result(
            job_id,
            board_slug=board_slug,
            status="failed",
            error=f"Unexpected execution error: {exc}"[:1000],
            details=f"Unexpected error: {exc}"[:300],
            started_at=started_at,
            db_path=db_path,
        )
    finally:
        with _lock:
            _active_custom_threads.pop(job_id, None)


def trigger_custom_cron(
    job_id: str,
    *,
    manual: bool = False,
    now: int | None = None,
    db_path: str | Path | None = None,
    wait: bool = False,
) -> dict[str, Any]:
    """Evaluate wake-gate and launch a custom cron execution in the background."""
    now_ts = int(now if now is not None else time.time())
    conn = _open_conn(db_path)
    try:
        cursor = conn.cursor()
        if not _table_exists(cursor):
            return {"ok": False, "status_code": 404, "error": f"Unknown job '{job_id}'"}
        row = cursor.execute(
            "SELECT * FROM custom_crons WHERE id = ?", (job_id,)
        ).fetchone()
        if not row:
            return {"ok": False, "status_code": 404, "error": f"Unknown job '{job_id}'"}
        job = dict(row)
        gate_ok, skip_reason = evaluate_custom_cron_wake_gate(
            cursor, job, now_ts, manual=manual
        )
        if not gate_ok:
            if skip_reason == "board_disabled" and manual:
                return {
                    "ok": False,
                    "status_code": 409,
                    "error": f"Board '{job.get('board_slug')}' is disabled; re-enable it first.",
                }
            return {
                "ok": True,
                "skipped": True,
                "suppression_reason": skip_reason,
                "message": f"Custom cron '{job_id}' skipped: {skip_reason}",
            }

        # Stamp last_run_at & running status atomically before spawning thread
        cursor.execute(
            """
            UPDATE custom_crons
            SET last_run_at = ?, last_status = 'running', last_error = '', updated_at = ?
            WHERE id = ?
            """,
            (now_ts, now_ts, job_id),
        )
        conn.commit()
    finally:
        conn.close()

    t = threading.Thread(
        target=_execute_custom_cron_worker,
        args=(job,),
        kwargs={"started_at": now_ts, "db_path": db_path},
        name=f"zf-custom-cron-{job_id}",
        daemon=True,
    )
    with _lock:
        _active_custom_threads[job_id] = t
    t.start()
    if wait:
        t.join()
        updated = get_custom_cron(job_id, db_path=db_path) or {}
        return {
            "ok": True,
            "id": job_id,
            "status": updated.get("last_status", "ok"),
            "last_error": updated.get("last_error"),
            "last_output": updated.get("last_output", ""),
            "message": f"Custom cron '{job_id}' finished ({updated.get('last_status', 'ok')})",
        }
    return {
        "ok": True,
        "id": job_id,
        "started": True,
        "message": f"Custom cron '{job_id}' started in background ({job.get('kind')})",
    }


def reap_stale_custom_crons(
    db_path: str | Path | None = None, now: int | None = None
) -> int:
    """Clean up dead PID files and reset orphaned 'running' custom_crons rows."""
    reaped = 0
    # Calling these prunes dead PID files automatically
    active_scripts = get_active_custom_cron_script_pids()
    active_llms = get_active_custom_cron_llm_pids()
    now_ts = int(now if now is not None else time.time())
    try:
        conn = _open_conn(db_path)
        try:
            if not _table_exists(conn.cursor()):
                return 0
            rows = conn.execute(
                "SELECT id, last_run_at FROM custom_crons WHERE last_status = 'running'"
            ).fetchall()
            for r in rows:
                jid = str(r["id"])
                if jid in active_scripts or jid in active_llms:
                    continue
                with _lock:
                    th = _active_custom_threads.get(jid)
                    if th is not None and th.is_alive():
                        continue
                # Orphaned running state (e.g. after gateway restart)
                conn.execute(
                    """
                    UPDATE custom_crons
                    SET last_status = 'failed',
                        last_error = CASE
                            WHEN last_error = '' THEN 'Interrupted before completion (gateway restarted or worker exited unexpectedly)'
                            ELSE last_error
                        END,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (now_ts, jid),
                )
                reaped += 1
            if reaped:
                conn.commit()
        finally:
            conn.close()
    except Exception as e:
        _log.debug("reap_stale_custom_crons skipped: %s", e)
    return reaped


def evaluate_and_run_due_custom_crons(
    *,
    now: int | None = None,
    db_path: str | Path | None = None,
) -> int:
    """Evaluate all enabled custom crons and spawn any that pass their wake-gate."""
    now_ts = int(now if now is not None else time.time())
    triggered = 0
    conn = _open_conn(db_path)
    try:
        cursor = conn.cursor()
        if not _table_exists(cursor):
            return 0
        rows = cursor.execute(
            "SELECT * FROM custom_crons WHERE enabled != 0 ORDER BY id ASC"
        ).fetchall()
        due_ids: list[str] = []
        for r in rows:
            gate_ok, _reason = evaluate_custom_cron_wake_gate(
                cursor, r, now_ts, manual=False
            )
            if gate_ok:
                due_ids.append(str(r["id"]))
    finally:
        conn.close()

    for jid in due_ids:
        res = trigger_custom_cron(jid, manual=False, now=now_ts, db_path=db_path)
        if res.get("ok") and not res.get("skipped"):
            triggered += 1
    return triggered


def get_cron_run_logs(
    job_id: str,
    *,
    limit: int = 20,
    tail_lines: int = 80,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Return recent ``cron_runs`` history and log file tail for ``job_id``."""
    lim = max(1, min(100, int(limit or 20)))
    tl = max(1, min(500, int(tail_lines or 80)))
    runs: list[dict[str, Any]] = []
    last_output = ""
    conn = _open_conn(db_path)
    try:
        cursor = conn.cursor()
        if _table_exists(cursor, "cron_runs"):
            rows = cursor.execute(
                """
                SELECT id, job_id, category, board_slug, status, details,
                       started_at, finished_at, created_at
                FROM cron_runs
                WHERE job_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (job_id, lim),
            ).fetchall()
            for r in rows:
                d = dict(r)
                d["started_at_iso"] = (
                    datetime.fromtimestamp(
                        int(d["started_at"]), tz=timezone.utc
                    ).isoformat()
                    if d.get("started_at")
                    else None
                )
                d["finished_at_iso"] = (
                    datetime.fromtimestamp(
                        int(d["finished_at"]), tz=timezone.utc
                    ).isoformat()
                    if d.get("finished_at")
                    else None
                )
                runs.append(d)
        if is_custom_cron_id(job_id) and _table_exists(cursor, "custom_crons"):
            crow = cursor.execute(
                "SELECT last_output FROM custom_crons WHERE id = ?", (job_id,)
            ).fetchone()
            if crow:
                last_output = str(crow["last_output"] or "")
    finally:
        conn.close()

    log_path: Path | None = None
    if is_custom_cron_id(job_id):
        log_path = get_custom_cron_log_path(job_id)
    elif job_id.startswith("zero-factory-improvement-scanner-"):
        slug = job_id.replace("zero-factory-improvement-scanner-", "")
        log_path = _logs_dir() / f"scanner_{slug}.log"
    elif job_id.startswith("zero-factory-po-ideation-"):
        slug = job_id.replace("zero-factory-po-ideation-", "")
        log_path = _logs_dir() / f"po_ideation_{slug}.log"

    log_tail = ""
    if log_path is not None and log_path.is_file():
        try:
            lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            log_tail = "\n".join(lines[-tl:])
        except Exception:
            pass

    return {
        "ok": True,
        "job_id": job_id,
        "runs": runs,
        "count": len(runs),
        "last_output": last_output,
        "log_path": str(log_path) if log_path is not None else None,
        "log_tail": log_tail,
    }

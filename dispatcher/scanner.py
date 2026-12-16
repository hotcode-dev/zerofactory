"""Board background worker spawning (improvement scanner + PO ideation), tracking, and wake-gating."""

from __future__ import annotations

import json
import os
import shutil
import signal
import sqlite3
import subprocess
import time
from pathlib import Path
from typing import Any

from paths import get_board_repos_dir, get_hermes_home, is_unapproved_po_proposal

from .config import (
    DEFAULT_IDLE_SCAN_COOLDOWN_MINUTES,
    DEFAULT_IDLE_SCAN_MAX_TODO,
    DEFAULT_MAX_CONCURRENT_LLM_WORKERS,
    PO_IDEATION_DEFAULT_INTERVAL_HOURS,
    PO_IDEATION_MAX_DIGEST_BYTES,
    PO_IDEATION_MAX_INTERVAL_HOURS,
    PO_IDEATION_MAX_TURNS,
    PO_IDEATION_MIN_INTERVAL_HOURS,
    PO_IDEATION_TIMEOUT_SECONDS,
    _active_scanners,
    _last_idle_scan_times,
    _log,
    get_db_path,
    is_board_enabled,
    load_settings,
)
from .context_builder import build_po_ideation_digest
from .git_ops import sync_repo_main
from .process_manager import (
    build_shell_wrapper,
    cleanup_process_artifacts,
    get_process_exit_code,
    is_pid_alive,
    terminate_process_group,
)
from .worker_spawner import build_minimal_child_env, is_unattended_approvals_enabled

# Registry tracking active PO ideation worker subprocesses per board slug.
_active_po_ideations: dict[str, subprocess.Popen] = {}


def _get_active_pids_by_prefix(
    prefix: str, active_map: dict[str, subprocess.Popen]
) -> dict[str, int]:
    """Return mapping of board_slug -> active PID for a background job prefix."""
    active: dict[str, int] = {}
    logs_dir = get_hermes_home() / "logs"
    if logs_dir.exists():
        for pf in logs_dir.glob(f"{prefix}*.pid"):
            slug = pf.stem[len(prefix) :]
            try:
                pid = int(pf.read_text().strip())
                if is_pid_alive(pid):
                    active[slug] = pid
                else:
                    pf.unlink(missing_ok=True)
            except Exception:
                pf.unlink(missing_ok=True)
    for slug, proc in list(active_map.items()):
        if proc is not None and proc.poll() is None and is_pid_alive(proc.pid):
            active[slug] = proc.pid
    return active


def get_active_scanner_pids() -> dict[str, int]:
    """Return mapping of board_slug -> active scanner PID across all processes."""
    return _get_active_pids_by_prefix("scanner_", _active_scanners)


def get_active_po_ideation_pids() -> dict[str, int]:
    """Return mapping of board_slug -> active PO ideation PID across all processes."""
    return _get_active_pids_by_prefix("po_ideation_", _active_po_ideations)


def get_active_background_pids() -> dict[str, int]:
    """Return combined active background worker PIDs across scanners and PO ideation."""
    combined: dict[str, int] = {}
    for slug, pid in get_active_scanner_pids().items():
        combined[f"scanner_{slug}"] = pid
    for slug, pid in get_active_po_ideation_pids().items():
        combined[f"po_ideation_{slug}"] = pid
    return combined


def _kill_background_job(
    prefix: str, board_slug: str, active_map: dict[str, subprocess.Popen]
) -> bool:
    """Terminate an active background process for board_slug and remove its artifacts."""
    proc = active_map.pop(board_slug, None)
    if proc is not None and proc.poll() is None:
        try:
            terminate_process_group(proc, proc.pid)
        except Exception:
            pass
    logs_dir = get_hermes_home() / "logs"
    pid_file = logs_dir / f"{prefix}{board_slug}.pid"
    if pid_file.exists():
        try:
            pid = int(pid_file.read_text().strip())
            if is_pid_alive(pid):
                try:
                    terminate_process_group(None, pid)
                except Exception:
                    pass
        except Exception:
            pass
        pid_file.unlink(missing_ok=True)
    cleanup_process_artifacts(f"{prefix}{board_slug}")
    return True


def kill_board_scanner(board_slug: str) -> bool:
    """Terminate any active scanner process for board_slug."""
    return _kill_background_job("scanner_", board_slug, _active_scanners)


def kill_board_po_ideation(board_slug: str) -> bool:
    """Terminate any active PO ideation process for board_slug."""
    return _kill_background_job("po_ideation_", board_slug, _active_po_ideations)


def kill_board_background_jobs(board_slug: str) -> bool:
    """Terminate all active background jobs (scanner + PO ideation) for board_slug."""
    kill_board_scanner(board_slug)
    kill_board_po_ideation(board_slug)
    return True


def _load_raw_settings(
    cursor: Any = None, db_path: Path | None = None
) -> dict[str, str]:
    """Load raw key -> value strings from settings table."""
    raw: dict[str, str] = {}
    if cursor is not None:
        try:
            for row in cursor.execute("SELECT key, value FROM settings").fetchall():
                raw[str(row[0])] = str(row[1])
        except Exception:
            pass
        return raw
    try:
        db_p = db_path or get_db_path()
        if db_p.exists():
            with sqlite3.connect(str(db_p), timeout=5.0) as conn:
                for row in conn.execute("SELECT key, value FROM settings").fetchall():
                    raw[str(row[0])] = str(row[1])
    except Exception:
        pass
    return raw


def _write_settings_kv(
    pairs: dict[str, str],
    now: int,
    db_path: Path | None = None,
    conn: sqlite3.Connection | None = None,
) -> None:
    """Upsert one or more keys in the settings KV table."""
    if not pairs:
        return
    if conn is not None:
        for k, v in pairs.items():
            conn.execute(
                "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                (k, str(v), now),
            )
        return
    db_p = db_path or get_db_path()
    if not db_p.exists():
        return
    try:
        with sqlite3.connect(str(db_p), timeout=5.0) as c:
            c.execute("PRAGMA busy_timeout=5000;")
            for k, v in pairs.items():
                c.execute(
                    "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                    (k, str(v), now),
                )
            c.commit()
    except Exception as e:
        _log.debug("Failed writing PO ideation settings KV: %s", e)


def _read_log_tail(log_path: Path | None, max_chars: int = 500) -> str:
    """Read bounded tail of a worker log for failure summaries."""
    if log_path is None or not log_path.is_file():
        return ""
    try:
        size = log_path.stat().st_size
        with open(log_path, "rb") as f:
            if size > 4096:
                f.seek(size - 4096)
            raw = f.read().decode("utf-8", errors="replace")
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        if not lines:
            return ""
        return " | ".join(lines[-3:])[:max_chars]
    except OSError:
        return ""


def _record_po_ideation_outcome(
    board_slug: str,
    exit_code: int | None,
    timed_out: bool,
    run_started_at: int,
    now: int,
    log_path: Path | None = None,
    db_path: Path | None = None,
) -> str:
    """Sole writer of PO ideation run outcome ('filed' | 'no_proposal' | 'failed' | 'timed_out')."""
    eff_db = db_path or get_db_path()
    status = "no_proposal"
    error_msg = ""

    if timed_out:
        status = "timed_out"
        error_msg = f"PO ideation timed out after {PO_IDEATION_TIMEOUT_SECONDS}s"
    elif exit_code is not None and exit_code != 0:
        status = "failed"
        tail = _read_log_tail(log_path, max_chars=420)
        error_msg = (
            f"Exited with code {exit_code}: {tail}"
            if tail
            else f"PO ideation worker exited with code {exit_code}"
        )[:500]
    else:
        filed = False
        if eff_db.exists():
            try:
                with sqlite3.connect(str(eff_db), timeout=5.0) as conn:
                    conn.row_factory = sqlite3.Row
                    rows = conn.execute(
                        "SELECT id, metadata FROM tasks WHERE board_slug = ? AND created_at >= ?",
                        (board_slug, max(0, int(run_started_at))),
                    ).fetchall()
                    for r in rows:
                        try:
                            m = json.loads(r["metadata"] or "{}")
                        except Exception:
                            m = {}
                        if (
                            isinstance(m, dict)
                            and str(m.get("source") or "").strip().lower()
                            == "po_ideation"
                        ):
                            filed = True
                            break
            except Exception as e:
                _log.debug(
                    "Could not inspect filed PO proposal for '%s': %s", board_slug, e
                )
        status = "filed" if filed else "no_proposal"

    _write_settings_kv(
        {
            f"po_ideation_last_status_{board_slug}": status,
            f"po_ideation_last_error_{board_slug}": error_msg[:500],
        },
        now=now,
        db_path=eff_db,
    )
    return status


def reap_active_scanners(now: int | None = None, db_path: Path | None = None) -> int:
    """Clean up finished, exited, or timed-out scanner and PO ideation worker processes."""
    eff_now = int(now if now is not None else time.time())
    reaped = 0
    logs_dir = get_hermes_home() / "logs"

    # 1. Reap in-memory scanners
    for slug, proc in list(_active_scanners.items()):
        task_ref = f"scanner_{slug}"
        pid = proc.pid if proc is not None else None
        _, exit_code = get_process_exit_code(task_ref, pid)
        proc_done = proc is not None and proc.poll() is not None
        if proc_done or exit_code is not None:
            _active_scanners.pop(slug, None)
            cleanup_process_artifacts(task_ref)
            pid_file = logs_dir / f"scanner_{slug}.pid"
            pid_file.unlink(missing_ok=True)
            reaped += 1
            code = exit_code if exit_code is not None else (proc.poll() if proc else 0)
            _log.debug("Scanner process for board '%s' exited with code %s", slug, code)

    # 2. Reap dead cross-process scanner PID files
    if logs_dir.exists():
        for pf in logs_dir.glob("scanner_*.pid"):
            slug = pf.stem[len("scanner_") :]
            if slug not in _active_scanners:
                try:
                    pid = int(pf.read_text().strip())
                    if not is_pid_alive(pid):
                        pf.unlink(missing_ok=True)
                        cleanup_process_artifacts(f"scanner_{slug}")
                        reaped += 1
                except Exception:
                    pf.unlink(missing_ok=True)

    # 3. Reap PO ideation workers (both in-memory and cross-process, with 600s wall-clock cap)
    po_slugs: set[str] = set(_active_po_ideations.keys())
    if logs_dir.exists():
        for pf in logs_dir.glob("po_ideation_*.pid"):
            po_slugs.add(pf.stem[len("po_ideation_") :])

    raw_settings = _load_raw_settings(db_path=db_path) if po_slugs else {}

    for slug in sorted(po_slugs):
        task_ref = f"po_ideation_{slug}"
        proc = _active_po_ideations.get(slug)
        pid_file = logs_dir / f"po_ideation_{slug}.pid"
        log_file = logs_dir / f"po_ideation_{slug}.log"

        pid: int | None = proc.pid if proc is not None else None
        pid_mtime: int = 0
        if pid_file.exists():
            try:
                pid_mtime = int(pid_file.stat().st_mtime)
            except OSError:
                pid_mtime = 0
            if pid is None:
                try:
                    pid = int(pid_file.read_text().strip())
                except Exception:
                    pid = None

        run_started_at = 0
        try:
            run_started_at = int(
                raw_settings.get(f"po_ideation_last_run_at_{slug}", "0")
            )
        except (TypeError, ValueError):
            run_started_at = 0
        if run_started_at <= 0:
            run_started_at = pid_mtime

        _, exit_code = get_process_exit_code(task_ref, pid)
        proc_done = proc is not None and proc.poll() is not None
        pid_dead = pid is not None and not is_pid_alive(pid)

        # Enforce 600s wall-clock timeout via pid_file.stat().st_mtime
        timed_out = (
            not proc_done
            and exit_code is None
            and not pid_dead
            and pid_mtime > 0
            and (eff_now - pid_mtime) >= PO_IDEATION_TIMEOUT_SECONDS
        )

        if timed_out:
            _active_po_ideations.pop(slug, None)
            if proc is not None and proc.poll() is None:
                try:
                    terminate_process_group(proc, proc.pid)
                except Exception:
                    pass
            elif pid and is_pid_alive(pid):
                try:
                    os.killpg(os.getpgid(pid), signal.SIGTERM)
                except Exception:
                    try:
                        os.kill(pid, signal.SIGTERM)
                    except Exception:
                        pass
            pid_file.unlink(missing_ok=True)
            cleanup_process_artifacts(task_ref)
            _record_po_ideation_outcome(
                slug,
                exit_code=-9,
                timed_out=True,
                run_started_at=run_started_at,
                now=eff_now,
                log_path=log_file,
                db_path=db_path,
            )
            _log.warning(
                "PO ideation worker for board '%s' exceeded %ds timeout; terminated",
                slug,
                PO_IDEATION_TIMEOUT_SECONDS,
            )
            reaped += 1
        elif (
            proc_done
            or exit_code is not None
            or pid_dead
            or (proc is None and pid is None)
        ):
            _active_po_ideations.pop(slug, None)
            code = (
                exit_code
                if exit_code is not None
                else (proc.poll() if proc is not None else 0)
            )
            pid_file.unlink(missing_ok=True)
            cleanup_process_artifacts(task_ref)
            outcome = _record_po_ideation_outcome(
                slug,
                exit_code=code,
                timed_out=False,
                run_started_at=run_started_at,
                now=eff_now,
                log_path=log_file,
                db_path=db_path,
            )
            _log.info(
                "PO ideation worker for board '%s' reaped (code=%s, outcome=%s)",
                slug,
                code,
                outcome,
            )
            reaped += 1

    return reaped


def _global_llm_occupancy(running_tasks: int) -> int:
    """LLM workers currently tracked across all Zero Factory processes."""
    return (
        running_tasks
        + len(get_active_scanner_pids())
        + len(get_active_po_ideation_pids())
    )


def get_scanner_cron_config(board_slug: str, cursor: Any = None) -> dict[str, Any]:
    """Retrieve scanner configuration for a board slug from settings or environment defaults."""
    raw_settings = _load_raw_settings(cursor=cursor)

    # Check board-specific or global override (disabled by default)
    setting_val = raw_settings.get(
        f"cron_enabled_zero-factory-improvement-scanner-{board_slug}"
    )
    if setting_val is None:
        setting_val = raw_settings.get(f"scan_on_idle_{board_slug}")
    if setting_val is None:
        setting_val = raw_settings.get("scan_on_idle")

    if setting_val is not None:
        scan_on_idle = setting_val.strip().lower() in ("1", "true", "yes")
    else:
        scan_on_idle = False

    env_soi = os.environ.get("ZEROFACTORY_SCAN_ON_IDLE")
    if env_soi is not None:
        scan_on_idle = env_soi.strip().lower() in ("1", "true", "yes")

    return {
        "enabled": scan_on_idle,
        "scan_on_idle": scan_on_idle,
        "idle_scan_cooldown_minutes": int(
            raw_settings.get(
                "idle_scan_cooldown_minutes", DEFAULT_IDLE_SCAN_COOLDOWN_MINUTES
            )
        ),
        "idle_scan_max_todo": int(
            raw_settings.get("idle_scan_max_todo", DEFAULT_IDLE_SCAN_MAX_TODO)
        ),
        "last_run_timestamp": _last_idle_scan_times.get(board_slug, 0),
    }


def get_po_ideation_config(board_slug: str, cursor: Any = None) -> dict[str, Any]:
    """Retrieve per-board PO ideation config and durable runtime state from settings KV."""
    raw = _load_raw_settings(cursor=cursor)
    raw_enabled = raw.get(
        f"cron_enabled_zero-factory-po-ideation-{board_slug}", "false"
    )
    enabled = raw_enabled.strip().lower() in ("1", "true", "yes")

    try:
        interval_hours = int(
            raw.get(
                f"po_ideation_interval_hours_{board_slug}",
                str(PO_IDEATION_DEFAULT_INTERVAL_HOURS),
            )
        )
    except (TypeError, ValueError):
        interval_hours = PO_IDEATION_DEFAULT_INTERVAL_HOURS
    interval_hours = max(
        PO_IDEATION_MIN_INTERVAL_HOURS,
        min(PO_IDEATION_MAX_INTERVAL_HOURS, interval_hours),
    )

    try:
        last_run_at = int(raw.get(f"po_ideation_last_run_at_{board_slug}", "0"))
    except (TypeError, ValueError):
        last_run_at = 0

    return {
        "enabled": enabled,
        "interval_hours": interval_hours,
        "last_run_at": last_run_at,
        "last_status": raw.get(f"po_ideation_last_status_{board_slug}", ""),
        "last_error": raw.get(f"po_ideation_last_error_{board_slug}", ""),
    }


def evaluate_po_wake_gate(
    cursor: Any,
    board_slug: str,
    now: int,
    manual: bool = False,
) -> tuple[bool, str]:
    """Shared zero-token 6-gate wake check for Step 4, POST /cron/.../run, and GET /cron."""
    if not is_board_enabled(cursor, board_slug):
        return False, "board_disabled"

    try:
        settings = load_settings(cursor)
    except Exception:
        settings = {}
    po_cfg = get_po_ideation_config(board_slug, cursor=cursor)

    # Gate 1: Global enable_cron_scheduler (scheduled only)
    if not manual and not bool(settings.get("enable_cron_scheduler", True)):
        return False, "global_cron_paused"

    # Gate 2: Board opt-in toggle (scheduled only)
    if not manual and not po_cfg["enabled"]:
        return False, "disabled"

    # Gate 3: Cadence elapsed (scheduled only)
    if not manual:
        interval_sec = int(po_cfg["interval_hours"]) * 3600
        last_run_at = int(po_cfg["last_run_at"] or 0)
        if last_run_at > 0 and (now - last_run_at) < interval_sec:
            return False, "cadence_not_due"

    # Gate 4: Zero unapproved PO proposal on board (scheduled + manual)
    try:
        rows = cursor.execute(
            "SELECT id, status, pr_url, metadata FROM tasks WHERE board_slug = ? AND status != 'done'",
            (board_slug,),
        ).fetchall()
        for r in rows:
            if is_unapproved_po_proposal(r):
                return False, f"pending_proposal_exists:{r['id']}"
    except Exception:
        pass

    # Gate 5: Per-board mutual exclusion, global 1-PO-worker cap, and board idle
    active_scanners = get_active_scanner_pids()
    active_pos = get_active_po_ideation_pids()
    if (
        board_slug in active_scanners
        or board_slug in active_pos
        or len(active_pos) >= 1
    ):
        return False, "background_job_active"

    if not manual:
        try:
            running_on_board = cursor.execute(
                "SELECT COUNT(*) FROM tasks WHERE board_slug = ? AND status = 'running'",
                (board_slug,),
            ).fetchone()[0]
            if running_on_board > 0:
                return False, "board_busy"
        except Exception:
            pass

    # Gate 6: Global LLM worker cap (scheduled + manual) and global triage slot (scheduled)
    try:
        total_running = cursor.execute(
            "SELECT COUNT(*) FROM tasks WHERE status = 'running'"
        ).fetchone()[0]
    except Exception:
        total_running = 0
    max_llm = int(
        settings.get("max_concurrent_llm_workers", DEFAULT_MAX_CONCURRENT_LLM_WORKERS)
    )
    if _global_llm_occupancy(total_running) >= max_llm:
        return False, "global_llm_cap"

    if not manual:
        try:
            running_triage = cursor.execute(
                "SELECT COUNT(*) FROM tasks WHERE status = 'running' AND assignee IN ('zf-orchestrator', 'zf-goldfish')"
            ).fetchone()[0]
            if (running_triage + len(active_pos)) > 0:
                return False, "triage_slot_busy"
            try:
                queued_high_triage = cursor.execute(
                    """
                    SELECT COUNT(*) FROM tasks
                    WHERE priority IN ('P0', 'P1', 'P2')
                      AND assignee IN ('zf-orchestrator', 'zf-goldfish')
                      AND status IN ('triage', 'todo')
                      AND (board_slug IS NULL OR board_slug NOT IN (
                          SELECT slug FROM boards WHERE COALESCE(enabled, 1) = 0
                      ))
                    """
                ).fetchone()[0]
            except sqlite3.OperationalError:
                queued_high_triage = cursor.execute(
                    """
                    SELECT COUNT(*) FROM tasks
                    WHERE priority IN ('P0', 'P1', 'P2')
                      AND assignee IN ('zf-orchestrator', 'zf-goldfish')
                      AND status IN ('triage', 'todo')
                    """
                ).fetchone()[0]
            if queued_high_triage > 0:
                return False, "triage_slot_busy"
        except Exception:
            pass

    return True, ""


def _build_scanner_dedup_context(board_slug: str, workdir: str) -> str:
    """Collect active board tasks and open PRs so the idle scanner skips duplicates."""
    lines: list[str] = []

    try:
        db_p = get_db_path()
        if db_p.exists():
            with sqlite3.connect(str(db_p), timeout=2.0) as conn:
                rows = conn.execute(
                    "SELECT status, title FROM tasks "
                    "WHERE board_slug = ? AND status NOT IN ('done', 'cancelled') "
                    "ORDER BY updated_at DESC LIMIT 40",
                    (board_slug,),
                ).fetchall()
            if rows:
                lines.append("Active/open board tasks:")
                lines.extend(f"- [{status}] {title}" for status, title in rows)
    except Exception as e:
        _log.debug("Scanner dedup task lookup failed for '%s': %s", board_slug, e)

    if not os.environ.get("ZEROFACTORY_SKIP_GIT") and shutil.which("gh"):
        try:
            res = subprocess.run(
                [
                    "gh",
                    "pr",
                    "list",
                    "--state",
                    "open",
                    "--limit",
                    "30",
                    "--json",
                    "number,title,files",
                ],
                cwd=workdir,
                capture_output=True,
                text=True,
                timeout=5,
            )
            if res.returncode == 0 and res.stdout.strip():
                prs = json.loads(res.stdout)
                if prs:
                    lines.append("Open GitHub PRs:")
                    for pr in prs:
                        paths = [
                            f.get("path", "")
                            for f in (pr.get("files") or [])[:5]
                            if isinstance(f, dict) and f.get("path")
                        ]
                        suffix = f" (files: {', '.join(paths)})" if paths else ""
                        lines.append(
                            f"- #{pr.get('number')}: {pr.get('title')}{suffix}"
                        )
        except Exception as e:
            _log.debug("Scanner dedup PR lookup failed for '%s': %s", board_slug, e)

    if not lines:
        return ""
    return (
        "\n\nAlready tracked (DO NOT file duplicate or overlapping tasks for these):\n"
        + "\n".join(lines)
    )


def spawn_board_scanner(board_slug: str, repo_path: Path | None = None) -> int | None:
    """Spawn an improvement scanner agent worker process for a specific board."""
    if os.environ.get("ZEROFACTORY_SKIP_WORKER_SPAWN") or os.environ.get(
        "ZEROFACTORY_SKIP_SCANNER_SPAWN"
    ):
        return None

    # Cross-process duplicate & mutual-exclusion prevention check
    active_pids = get_active_scanner_pids()
    if board_slug in active_pids:
        _log.debug(
            "Scanner already active for board '%s' (PID: %d); skipping spawn",
            board_slug,
            active_pids[board_slug],
        )
        return None
    if board_slug in get_active_po_ideation_pids():
        _log.debug(
            "PO ideation already active for board '%s'; skipping scanner spawn",
            board_slug,
        )
        return None

    cron_cfg = get_scanner_cron_config(board_slug)
    if not cron_cfg.get("scan_on_idle"):
        _log.debug(
            "Idle scanning disabled; skipping scanner spawn for '%s'", board_slug
        )
        return None

    local_hermes = Path.home() / ".local" / "bin" / "hermes"
    hermes_bin = (
        os.environ.get("HERMES_BIN")
        or shutil.which("hermes")
        or (str(local_hermes) if local_hermes.exists() else "hermes")
    )

    workdir = str(repo_path) if repo_path and repo_path.exists() else os.getcwd()
    dedup_ctx = _build_scanner_dedup_context(board_slug, workdir)

    prompt = (
        f"Scan repository for board '{board_slug}' for high-signal improvements and "
        "technical debt following the Ponytail 7-Rung Ladder of Laziness. "
        "Anti-slop rules: (1) Only file tasks backed by concrete evidence — verified dead code, "
        "real bugs, duplicate logic, or net-LOC-reducing simplifications (never cosmetic or "
        "speculative rewrites). (2) Cite exact file/line references and the Ponytail rung. "
        "(3) Queue newly filed tasks in `todo` assigned to `zf-builder` "
        "(`--status todo --assignee zf-builder`) so the dispatcher can pick them up "
        "(respecting the board's `idle_scan_max_todo` cap). "
        "(4) Never file a task that duplicates or overlaps an open PR or non-done task listed below."
        f"{dedup_ctx}"
    )
    cmd = [hermes_bin, "-p", "zf-orchestrator"]
    if is_unattended_approvals_enabled():
        cmd.extend(["--yolo", "--accept-hooks"])
    cmd.extend(["--cli", "chat", "-q", prompt])

    log_dir = get_hermes_home() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    task_ref = f"scanner_{board_slug}"
    cleanup_process_artifacts(task_ref)
    exit_prefix = log_dir / f"worker_{task_ref}"
    wrapped_cmd = build_shell_wrapper(cmd, exit_prefix)
    log_file_path = log_dir / f"scanner_{board_slug}.log"

    env = build_minimal_child_env(
        {
            "HERMES_PROFILE": "zf-orchestrator",
            "ZEROFACTORY_IDLE_SCAN": "1",
            "ZEROFACTORY_DISABLE_DISPATCHER": "1",
        }
    )
    env.pop("ZEROFACTORY_PO_IDEATION", None)
    env.pop("ZEROFACTORY_WORKFLOW_KIND", None)

    if repo_path and repo_path.is_dir():
        try:
            sync_repo_main(repo_path)
        except Exception as e:
            _log.debug(
                "Auto-pull before idle scanner spawn failed for '%s': %s",
                board_slug,
                e,
            )

    try:
        log_f = open(log_file_path, "ab")
        proc = subprocess.Popen(
            wrapped_cmd,
            cwd=workdir,
            stdin=subprocess.DEVNULL,
            stdout=log_f,
            stderr=subprocess.STDOUT,
            env=env,
            start_new_session=True,
        )
        log_f.close()
        pid_file = log_dir / f"scanner_{board_slug}.pid"
        try:
            pid_file.write_text(str(proc.pid))
        except Exception as pe:
            _log.debug("Failed to write scanner pid file for %s: %s", board_slug, pe)
        _active_scanners[board_slug] = proc
        _last_idle_scan_times[board_slug] = int(time.time())
        _log.info(
            "Spawned idle improvement scanner for board '%s' (PID: %d, cwd: %s)",
            board_slug,
            proc.pid,
            workdir,
        )
        return proc.pid
    except Exception as e:
        _log.error(
            "Failed to spawn idle improvement scanner for board '%s': %s",
            board_slug,
            e,
        )
        return None


def _resolve_po_workdir(board_slug: str, db_path: Path | None = None) -> str:
    """Resolve read-only working directory for PO ideation across single- and multi-repo boards."""
    repos_dir = get_board_repos_dir(board_slug)
    if repos_dir.is_dir():
        return str(repos_dir)
    try:
        from .worktree import resolve_task_repo_path

        eff_db = db_path or get_db_path()
        if eff_db.exists():
            with sqlite3.connect(str(eff_db), timeout=2.0) as conn:
                conn.row_factory = sqlite3.Row
                single = resolve_task_repo_path(conn.cursor(), board_slug, None)
                if single and single.is_dir():
                    return str(single)
    except Exception:
        pass
    return os.getcwd()


def _build_po_ideation_prompt(board_slug: str, digest: str) -> str:
    """Single-source Python-assembled Product Owner ideation prompt and grounding rubric."""
    return (
        f"You are acting as Product Owner for Zero Factory board '{board_slug}'.\n"
        "Your goal is to propose AT MOST ONE high-signal, concrete product feature or UX/DX improvement "
        "grounded strictly in the operator-owned context below, or exit cleanly with 0 tasks if no grounded gap exists.\n\n"
        "### Grounding Rubric (Mandatory)\n"
        "- **Grounding Tier 1 (Primary):** Unfinished product goals in `boards.description` or unchecked items in `ROADMAP.md` / `docs/ROADMAP.md`.\n"
        "- **Grounding Tier 2 (Secondary):** Concrete, user-facing UX or DX gaps verifiable in repository docs/code (`openwiki/quickstart.md` or local files), "
        "scoped to <= 400 net LOC (well within Zero Factory's 800-line anti-slop cap).\n"
        "- **Prohibited:** Do NOT scan or ingest public GitHub issues. Do NOT propose speculative rewrites, cosmetic churn, "
        "or anything overlapping existing/completed tasks or previously dismissed proposals listed below.\n\n"
        "### Filing Protocol\n"
        "- If you identify one clear, non-duplicate, grounded proposal, file it via:\n"
        f'  hermes zerofactory create "<concise title>" --board {board_slug} --description "<markdown>"\n'
        "- Your `--description` MUST begin with:\n"
        "  `## Grounding Provenance`\n"
        "  citing the exact tier (Tier 1 or Tier 2), source file/section, user value, and concrete acceptance criteria.\n"
        "- Zero Factory automatically clamps PO proposals to `status=triage`, `assignee=human`, `priority=P3`, and `source=po_ideation`.\n"
        "- Do NOT run `move`, `approve`, `split`, `memory add`, or mutate repository files.\n"
        "- If no grounded, non-duplicate proposal meets the bar, exit 0 without calling `create`.\n\n"
        f"{digest}"
    )


def spawn_board_po_ideation(
    board_slug: str,
    manual: bool = False,
    db_path: Path | None = None,
) -> int | None:
    """Synchronously assemble pre-digest and spawn a bounded PO ideation zf-orchestrator worker."""
    if os.environ.get("ZEROFACTORY_SKIP_WORKER_SPAWN") or os.environ.get(
        "ZEROFACTORY_SKIP_PO_IDEATION"
    ):
        return None

    # Mutual exclusion + global 1-PO-worker cap
    if board_slug in get_active_scanner_pids():
        _log.debug(
            "Scanner active for board '%s'; skipping PO ideation spawn", board_slug
        )
        return None
    active_pos = get_active_po_ideation_pids()
    if board_slug in active_pos or len(active_pos) >= 1:
        _log.debug(
            "PO ideation already active (%s); skipping spawn for '%s'",
            active_pos,
            board_slug,
        )
        return None

    eff_db = db_path or get_db_path()
    now = int(time.time())
    log_dir = get_hermes_home() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    pid_file = log_dir / f"po_ideation_{board_slug}.pid"

    # Stamp durable last_run_at and clear stale last_error before spawning
    _write_settings_kv(
        {
            f"po_ideation_last_run_at_{board_slug}": str(now),
            f"po_ideation_last_error_{board_slug}": "",
        },
        now=now,
        db_path=eff_db,
    )

    digest = ""
    if eff_db.exists():
        try:
            with sqlite3.connect(str(eff_db), timeout=5.0) as conn:
                conn.row_factory = sqlite3.Row
                digest = build_po_ideation_digest(
                    conn,
                    board_slug,
                    max_bytes=PO_IDEATION_MAX_DIGEST_BYTES,
                    db_path=eff_db,
                )
        except Exception as e:
            _log.warning(
                "Failed building PO ideation digest for '%s': %s", board_slug, e
            )

    prompt = _build_po_ideation_prompt(board_slug, digest)
    workdir = _resolve_po_workdir(board_slug, db_path=eff_db)

    local_hermes = Path.home() / ".local" / "bin" / "hermes"
    hermes_bin = (
        os.environ.get("HERMES_BIN")
        or shutil.which("hermes")
        or (str(local_hermes) if local_hermes.exists() else "hermes")
    )

    # Hermes >=0.23.0 flag order: --max-turns MUST appear after --cli chat; omit --reasoning (inherit default)
    cmd = [hermes_bin, "-p", "zf-orchestrator"]
    if is_unattended_approvals_enabled():
        cmd.extend(["--yolo", "--accept-hooks"])
    cmd.extend(
        ["--cli", "chat", "--max-turns", str(PO_IDEATION_MAX_TURNS), "-q", prompt]
    )

    task_ref = f"po_ideation_{board_slug}"
    cleanup_process_artifacts(task_ref)
    exit_prefix = log_dir / f"worker_{task_ref}"
    wrapped_cmd = build_shell_wrapper(cmd, exit_prefix)
    log_file_path = log_dir / f"po_ideation_{board_slug}.log"

    env = build_minimal_child_env(
        {
            "HERMES_PROFILE": "zf-orchestrator",
            "ZEROFACTORY_PO_IDEATION": "1",
            "ZEROFACTORY_DISABLE_DISPATCHER": "1",
        }
    )
    env.pop("ZEROFACTORY_IDLE_SCAN", None)
    env.pop("ZEROFACTORY_WORKFLOW_KIND", None)

    try:
        log_f = open(log_file_path, "wb")
        proc = subprocess.Popen(
            wrapped_cmd,
            cwd=workdir,
            stdin=subprocess.DEVNULL,
            stdout=log_f,
            stderr=subprocess.STDOUT,
            env=env,
            start_new_session=True,
        )
        log_f.close()
        try:
            pid_file.write_text(str(proc.pid))
        except Exception as pe:
            _log.debug(
                "Failed to write PO ideation pid file for %s: %s", board_slug, pe
            )
        _active_po_ideations[board_slug] = proc
        _log.info(
            "Spawned PO ideation worker for board '%s' (PID: %d, manual=%s, cwd: %s)",
            board_slug,
            proc.pid,
            manual,
            workdir,
        )
        return proc.pid
    except Exception as e:
        _log.error(
            "Failed to spawn PO ideation worker for board '%s': %s", board_slug, e
        )
        _write_settings_kv(
            {
                f"po_ideation_last_status_{board_slug}": "failed",
                f"po_ideation_last_error_{board_slug}": f"Spawn failed: {e}"[:500],
            },
            now=int(time.time()),
            db_path=eff_db,
        )
        pid_file.unlink(missing_ok=True)
        return None

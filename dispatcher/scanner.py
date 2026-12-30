"""Board background worker spawning (improvement scanner + PO ideation), tracking, and wake-gating."""

from __future__ import annotations

import hashlib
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
    DEFAULT_SCAN_ON_IDLE,
    IDLE_SCAN_MAX_BACKOFF_SECONDS,
    IDLE_SCAN_TIMEOUT_SECONDS,
    PO_IDEATION_DEFAULT_INTERVAL_HOURS,
    PO_IDEATION_MAX_DIGEST_BYTES,
    PO_IDEATION_MAX_INTERVAL_HOURS,
    PO_IDEATION_MIN_INTERVAL_HOURS,
    PO_IDEATION_TIMEOUT_SECONDS,
    _active_scanners,
    _last_idle_scan_times,
    _last_idle_sha_check_times,
    _log,
    evaluate_llm_timeout,
    get_db_path,
    get_global_max_turns,
    get_inactivity_timeout_seconds,
    get_task_timeout_seconds,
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
from .worker_spawner import (
    build_minimal_child_env,
    is_unattended_approvals_enabled,
    sanitize_hermes_query,
)

# Registry tracking active PO ideation worker subprocesses per board slug.
_active_po_ideations: dict[str, subprocess.Popen] = {}

# Cap append-only scanner log files before rotating to `<name>.log.1`.
SCANNER_LOG_MAX_BYTES = 5 * 1024 * 1024


def _rotate_log_if_large(
    log_path: Path, max_bytes: int = SCANNER_LOG_MAX_BYTES
) -> bool:
    """Rotate an append-only background worker log when it exceeds ``max_bytes``."""
    try:
        if log_path.exists() and log_path.stat().st_size >= max_bytes:
            backup = log_path.with_name(f"{log_path.name}.1")
            os.replace(log_path, backup)
            return True
    except Exception as e:
        _log.debug("Failed to rotate log %s: %s", log_path, e)
    return False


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
    """Terminate all active background jobs (scanner + PO ideation + custom crons) for board_slug."""
    kill_board_scanner(board_slug)
    kill_board_po_ideation(board_slug)
    try:
        from dashboard.custom_cron_service import kill_board_custom_crons

        kill_board_custom_crons(board_slug)
    except Exception:
        pass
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
        # Drop Hermes session footer (Resume/Session/Duration/Messages) so the tail shows the real cause.
        footer = (
            "Resume this session",
            "hermes --resume",
            "Session:",
            "Duration:",
            "Messages:",
        )
        lines = [
            ln.strip()
            for ln in raw.splitlines()
            if ln.strip() and not ln.strip().startswith(footer)
        ]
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
    timeout_reason: str | None = None,
) -> str:
    """Sole writer of PO ideation run outcome ('filed' | 'no_proposal' | 'failed' | 'timed_out')."""
    eff_db = db_path or get_db_path()
    status = "no_proposal"
    error_msg = ""

    if timed_out:
        status = "timed_out"
        error_msg = (
            timeout_reason
            or f"PO ideation timed out after {PO_IDEATION_TIMEOUT_SECONDS}s"
        )[:500]
    else:
        # Check for a filed proposal even on non-zero exit: Hermes exits 1 when the
        # --max-turns budget is exhausted, often after the proposal was already filed.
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
        if filed:
            status = "filed"
        elif exit_code is not None and exit_code != 0:
            status = "failed"
            tail = _read_log_tail(log_path, max_chars=420)
            error_msg = (
                f"Exited with code {exit_code}: {tail}"
                if tail
                else f"PO ideation worker exited with code {exit_code}"
            )[:500]
        else:
            status = "no_proposal"

    _write_settings_kv(
        {
            f"po_ideation_last_status_{board_slug}": status,
            f"po_ideation_last_error_{board_slug}": error_msg[:500],
        },
        now=now,
        db_path=eff_db,
    )
    try:
        from dashboard.summary_service import complete_cron_run_standalone

        cron_status = (
            "ok"
            if status in ("filed", "no_proposal")
            else ("timeout" if status == "timed_out" else "failed")
        )
        cron_details = error_msg or status
        complete_cron_run_standalone(
            f"zero-factory-po-ideation-{board_slug}",
            "po_ideation",
            board_slug=board_slug,
            status=cron_status,
            details=cron_details,
            finished_at=now,
            db_path=eff_db,
        )
    except Exception:
        pass
    return status


def _record_idle_scan_outcome(
    board_slug: str,
    exit_code: int | None,
    timed_out: bool,
    run_started_at: int,
    now: int,
    log_path: Path | None = None,
    db_path: Path | None = None,
    timeout_reason: str | None = None,
) -> str:
    """Record idle-scanner outcome ('filed' | 'no_finding' | 'failed' | 'timed_out') and update noop_streak."""
    eff_db = db_path or get_db_path()
    status = "no_finding"
    error_msg = ""

    if timed_out:
        status = "timed_out"
        error_msg = (
            timeout_reason
            or f"Idle scanner timed out after {IDLE_SCAN_TIMEOUT_SECONDS}s"
        )[:500]
    elif exit_code is not None and exit_code != 0:
        status = "failed"
        tail = _read_log_tail(log_path, max_chars=420)
        error_msg = (
            f"Exited with code {exit_code}: {tail}"
            if tail
            else f"Idle scanner worker exited with code {exit_code}"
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
                            == "idle_scanner"
                        ):
                            filed = True
                            break
            except Exception as e:
                _log.debug(
                    "Could not inspect filed idle_scanner tasks for '%s': %s",
                    board_slug,
                    e,
                )
        status = "filed" if filed else "no_finding"

    raw_settings = _load_raw_settings(db_path=eff_db)
    try:
        prev_streak = max(
            0, int(raw_settings.get(f"idle_scan_noop_streak_{board_slug}", "0"))
        )
    except (TypeError, ValueError):
        prev_streak = 0
    new_streak = 0 if status == "filed" else prev_streak + 1

    _write_settings_kv(
        {
            f"idle_scan_last_status_{board_slug}": status,
            f"idle_scan_last_error_{board_slug}": error_msg[:500],
            f"idle_scan_noop_streak_{board_slug}": str(new_streak),
        },
        now=now,
        db_path=eff_db,
    )
    try:
        from dashboard.summary_service import complete_cron_run_standalone

        cron_status = (
            "ok"
            if status in ("filed", "no_finding")
            else ("timeout" if status == "timed_out" else "failed")
        )
        cron_details = error_msg or status
        complete_cron_run_standalone(
            f"zero-factory-improvement-scanner-{board_slug}",
            "scanner",
            board_slug=board_slug,
            status=cron_status,
            details=cron_details,
            finished_at=now,
            db_path=eff_db,
        )
    except Exception:
        pass
    return status


def _reap_background_workers(
    *,
    prefix: str,
    kv_prefix: str,
    label: str,
    active_map: dict[str, subprocess.Popen],
    task_timeout: int,
    inactivity_timeout: int,
    record_outcome: Any,
    eff_now: int,
    logs_dir: Path,
    db_path: Path | None = None,
) -> int:
    """Shared in-memory + cross-process timeout/inactivity reaper for background board workers."""
    reaped = 0
    slugs: set[str] = set(active_map.keys())
    if logs_dir.exists():
        for pf in logs_dir.glob(f"{prefix}*.pid"):
            slugs.add(pf.stem[len(prefix) :])

    raw_settings = _load_raw_settings(db_path=db_path) if slugs else {}

    for slug in sorted(slugs):
        task_ref = f"{prefix}{slug}"
        proc = active_map.get(slug)
        pid_file = logs_dir / f"{prefix}{slug}.pid"
        log_file = logs_dir / f"{prefix}{slug}.log"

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
                raw_settings.get(f"{kv_prefix}_last_run_at_{slug}", "0")
            )
        except (TypeError, ValueError):
            run_started_at = 0
        if run_started_at <= 0:
            run_started_at = pid_mtime

        _, exit_code = get_process_exit_code(task_ref, pid)
        proc_done = proc is not None and proc.poll() is not None
        pid_dead = proc is None and pid is not None and not is_pid_alive(pid)

        # Enforce global task_timeout_seconds (wall-clock) + inactivity_timeout_seconds (log mtime)
        timed_out = False
        timeout_reason: str | None = None
        if not proc_done and exit_code is None and not pid_dead and pid_mtime > 0:
            timed_out, timeout_reason, _ = evaluate_llm_timeout(
                now=eff_now,
                started_at=pid_mtime,
                log_path=log_file,
                task_timeout=task_timeout,
                inactivity_timeout=inactivity_timeout,
                label=label,
            )

        if timed_out:
            active_map.pop(slug, None)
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
            record_outcome(
                slug,
                exit_code=-9,
                timed_out=True,
                run_started_at=run_started_at,
                now=eff_now,
                log_path=log_file,
                db_path=db_path,
                timeout_reason=timeout_reason,
            )
            _log.warning(
                "%s worker for board '%s' terminated: %s",
                label,
                slug,
                timeout_reason,
            )
            reaped += 1
        elif (
            proc_done
            or exit_code is not None
            or pid_dead
            or (proc is None and pid is None)
        ):
            active_map.pop(slug, None)
            code = (
                exit_code
                if exit_code is not None
                else (proc.poll() if proc is not None else 0)
            )
            pid_file.unlink(missing_ok=True)
            cleanup_process_artifacts(task_ref)
            outcome = record_outcome(
                slug,
                exit_code=code,
                timed_out=False,
                run_started_at=run_started_at,
                now=eff_now,
                log_path=log_file,
                db_path=db_path,
            )
            _log.info(
                "%s worker for board '%s' reaped (code=%s, outcome=%s)",
                label,
                slug,
                code,
                outcome,
            )
            reaped += 1

    return reaped


def reap_active_scanners(now: int | None = None, db_path: Path | None = None) -> int:
    """Clean up finished, exited, or timed-out scanner and PO ideation worker processes."""
    eff_now = int(now if now is not None else time.time())
    logs_dir = get_hermes_home() / "logs"
    task_timeout = get_task_timeout_seconds(db_path=db_path)
    inactivity_timeout = get_inactivity_timeout_seconds(db_path=db_path)

    reaped = _reap_background_workers(
        prefix="scanner_",
        kv_prefix="idle_scan",
        label="Idle scanner",
        active_map=_active_scanners,
        task_timeout=task_timeout,
        inactivity_timeout=inactivity_timeout,
        record_outcome=_record_idle_scan_outcome,
        eff_now=eff_now,
        logs_dir=logs_dir,
        db_path=db_path,
    )
    reaped += _reap_background_workers(
        prefix="po_ideation_",
        kv_prefix="po_ideation",
        label="PO ideation",
        active_map=_active_po_ideations,
        task_timeout=task_timeout,
        inactivity_timeout=inactivity_timeout,
        record_outcome=_record_po_ideation_outcome,
        eff_now=eff_now,
        logs_dir=logs_dir,
        db_path=db_path,
    )
    return reaped


def _global_llm_occupancy(running_tasks: int) -> int:
    """LLM workers currently tracked across all Zero Factory processes."""
    custom_llm_count = 0
    try:
        from dashboard.custom_cron_service import get_active_custom_cron_llm_pids

        custom_llm_count = len(get_active_custom_cron_llm_pids())
    except Exception:
        custom_llm_count = 0
    return (
        running_tasks
        + len(get_active_scanner_pids())
        + len(get_active_po_ideation_pids())
        + custom_llm_count
    )


def get_scanner_cron_config(
    board_slug: str, cursor: Any = None, db_path: Path | None = None
) -> dict[str, Any]:
    """Retrieve scanner configuration and durable state for a board slug."""
    raw_settings = _load_raw_settings(cursor=cursor, db_path=db_path)

    # Check board-specific or global override (opt-in via DEFAULT_SCAN_ON_IDLE=False)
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
        scan_on_idle = DEFAULT_SCAN_ON_IDLE

    env_soi = os.environ.get("ZEROFACTORY_SCAN_ON_IDLE")
    if env_soi is not None:
        scan_on_idle = env_soi.strip().lower() in ("1", "true", "yes")

    try:
        kv_last_run = max(
            0, int(raw_settings.get(f"idle_scan_last_run_at_{board_slug}", "0"))
        )
    except (TypeError, ValueError):
        kv_last_run = 0

    try:
        noop_streak = max(
            0, int(raw_settings.get(f"idle_scan_noop_streak_{board_slug}", "0"))
        )
    except (TypeError, ValueError):
        noop_streak = 0

    try:
        cooldown_minutes = int(
            raw_settings.get(
                "idle_scan_cooldown_minutes", DEFAULT_IDLE_SCAN_COOLDOWN_MINUTES
            )
        )
    except (TypeError, ValueError):
        cooldown_minutes = DEFAULT_IDLE_SCAN_COOLDOWN_MINUTES

    try:
        max_todo = int(
            raw_settings.get("idle_scan_max_todo", DEFAULT_IDLE_SCAN_MAX_TODO)
        )
    except (TypeError, ValueError):
        max_todo = DEFAULT_IDLE_SCAN_MAX_TODO

    return {
        "enabled": scan_on_idle,
        "scan_on_idle": scan_on_idle,
        "idle_scan_cooldown_minutes": cooldown_minutes,
        "idle_scan_max_todo": max_todo,
        "last_run_timestamp": max(
            _last_idle_scan_times.get(board_slug, 0), kv_last_run
        ),
        "last_sha": str(
            raw_settings.get(f"idle_scan_last_sha_{board_slug}", "")
        ).strip(),
        "noop_streak": noop_streak,
        "last_status": str(
            raw_settings.get(f"idle_scan_last_status_{board_slug}", "")
        ).strip(),
        "last_error": str(
            raw_settings.get(f"idle_scan_last_error_{board_slug}", "")
        ).strip(),
    }


def _read_repo_tip_sha(repo_path: Path, target_branch: str | None = None) -> str:
    """Read remote tip SHA for target_branch (fallback to local HEAD)."""
    refs: list[str] = []
    if target_branch:
        refs.append(f"refs/remotes/origin/{target_branch}")
    refs.append("HEAD")
    for ref in refs:
        try:
            res = subprocess.run(
                ["git", "rev-parse", "--verify", ref],
                cwd=str(repo_path),
                capture_output=True,
                text=True,
                timeout=5,
            )
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip()
        except Exception:
            continue
    return ""


def compute_board_composite_sha(cursor: Any, board_slug: str) -> str:
    """Sync board repositories (unless ZEROFACTORY_SKIP_GIT) and hash their tip SHAs."""
    from .worktree import resolve_task_repo_path

    skip_git = bool(os.environ.get("ZEROFACTORY_SKIP_GIT"))
    repo_specs: list[tuple[str, Path, str | None]] = []

    try:
        rows = cursor.execute(
            "SELECT repo_alias, target_branch FROM board_repositories WHERE board_slug = ? ORDER BY repo_alias ASC",
            (board_slug,),
        ).fetchall()
    except Exception:
        rows = []

    for r in rows:
        alias = str(
            r["repo_alias"] if isinstance(r, sqlite3.Row) else r[0] or ""
        ).strip()
        branch = (
            str(
                (r["target_branch"] if isinstance(r, sqlite3.Row) else r[1]) or ""
            ).strip()
            or None
        )
        if not alias:
            continue
        rp = resolve_task_repo_path(cursor, board_slug, None, repo_alias=alias)
        if rp and rp.is_dir():
            repo_specs.append((alias, rp, branch))

    if not repo_specs:
        single = resolve_task_repo_path(cursor, board_slug, None)
        if single and single.is_dir():
            repo_specs.append((single.name, single, None))

    entries: list[str] = []
    for alias, rp, branch in repo_specs:
        if not skip_git:
            try:
                sync_repo_main(rp)
            except Exception as e:
                _log.debug(
                    "Composite SHA sync_repo_main failed for '%s' (%s): %s",
                    board_slug,
                    alias,
                    e,
                )
        sha = _read_repo_tip_sha(rp, target_branch=branch)
        if sha:
            entries.append(f"{alias}:{sha}")

    if not entries:
        return ""
    canonical = "\n".join(sorted(entries)).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def evaluate_idle_scan_wake_gate(
    cursor: Any,
    board_slug: str,
    now: int,
    running_on_board: int,
    board_mcr: int,
    todo_on_board: int,
    db_path: Path | None = None,
    skip_git_probe: bool = False,
) -> tuple[bool, str, str, int]:
    """Read-only zero-token wake-gate for idle improvement scanning.

    Returns (should_run, skip_reason, composite_sha, remaining_slots).
    """
    if not is_board_enabled(cursor, board_slug):
        return False, "board_disabled", "", 0

    try:
        settings = load_settings(cursor)
    except Exception:
        settings = {}
    if not bool(settings.get("enable_cron_scheduler", True)):
        return False, "global_cron_paused", "", 0

    import sys as _sys

    _disp_mod = _sys.modules.get("dispatcher")
    _get_cfg = getattr(_disp_mod, "get_scanner_cron_config", get_scanner_cron_config)
    try:
        cron_cfg = _get_cfg(board_slug, cursor=cursor, db_path=db_path)
    except TypeError:
        cron_cfg = _get_cfg(board_slug)
    if not cron_cfg.get("scan_on_idle"):
        return False, "disabled", "", 0

    max_todo = int(cron_cfg.get("idle_scan_max_todo", DEFAULT_IDLE_SCAN_MAX_TODO))
    remaining_slots = max(1, max_todo - todo_on_board)

    if running_on_board >= board_mcr:
        return False, "board_busy", "", remaining_slots

    if todo_on_board >= max_todo:
        return False, "todo_cap_reached", "", 0

    active_scanners = get_active_scanner_pids()
    if len(active_scanners) >= 1:
        return False, "scanner_active", "", remaining_slots

    active_pos = get_active_po_ideation_pids()
    if board_slug in active_pos:
        return False, "po_ideation_active", "", remaining_slots

    base_cooldown_sec = (
        int(
            cron_cfg.get(
                "idle_scan_cooldown_minutes", DEFAULT_IDLE_SCAN_COOLDOWN_MINUTES
            )
        )
        * 60
    )
    last_run_at = int(cron_cfg.get("last_run_timestamp") or 0)
    if last_run_at > 0 and (now - last_run_at) < base_cooldown_sec:
        return False, "base_cooldown", "", remaining_slots

    last_sha = str(cron_cfg.get("last_sha") or "").strip()
    noop_streak = max(0, int(cron_cfg.get("noop_streak") or 0))
    composite_sha = ""

    if not skip_git_probe:
        last_probe = _last_idle_sha_check_times.get(board_slug, 0)
        if last_probe <= 0 or (now - last_probe) >= base_cooldown_sec:
            _last_idle_sha_check_times[board_slug] = now
            composite_sha = compute_board_composite_sha(cursor, board_slug)
            if composite_sha and composite_sha != last_sha:
                return True, "", composite_sha, remaining_slots

    effective_cooldown = min(
        base_cooldown_sec * (2 ** min(noop_streak, 16)),
        IDLE_SCAN_MAX_BACKOFF_SECONDS,
    )
    if last_run_at > 0 and (now - last_run_at) < effective_cooldown:
        return False, "noop_backoff", composite_sha, remaining_slots

    return True, "", composite_sha, remaining_slots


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


def spawn_board_scanner(
    board_slug: str,
    repo_path: Path | None = None,
    *,
    remaining_slots: int | None = None,
    composite_sha: str | None = None,
    db_path: Path | None = None,
    manual: bool = False,
) -> int | None:
    """Spawn a bounded improvement scanner agent worker process for a specific board."""
    if os.environ.get("ZEROFACTORY_SKIP_WORKER_SPAWN") or os.environ.get(
        "ZEROFACTORY_SKIP_SCANNER_SPAWN"
    ):
        return None

    # Cross-process duplicate, global 1-scanner cap & mutual-exclusion check
    active_pids = get_active_scanner_pids()
    if len(active_pids) >= 1:
        _log.debug(
            "Scanner already active (%s); skipping spawn for '%s'",
            active_pids,
            board_slug,
        )
        return None
    if board_slug in get_active_po_ideation_pids():
        _log.debug(
            "PO ideation already active for board '%s'; skipping scanner spawn",
            board_slug,
        )
        return None

    cron_cfg = get_scanner_cron_config(board_slug, db_path=db_path)
    if not manual and not cron_cfg.get("scan_on_idle"):
        _log.debug(
            "Idle scanning disabled; skipping scanner spawn for '%s'", board_slug
        )
        return None

    eff_slots = (
        max(1, int(remaining_slots))
        if remaining_slots is not None
        else max(1, int(cron_cfg.get("idle_scan_max_todo", DEFAULT_IDLE_SCAN_MAX_TODO)))
    )

    local_hermes = Path.home() / ".local" / "bin" / "hermes"
    hermes_bin = (
        os.environ.get("HERMES_BIN")
        or shutil.which("hermes")
        or (str(local_hermes) if local_hermes.exists() else "hermes")
    )

    workdir = str(repo_path) if repo_path and repo_path.exists() else os.getcwd()
    dedup_ctx = _build_scanner_dedup_context(board_slug, workdir)

    prompt = (
        f"Scan repository for board '{board_slug}' strictly for technical debt and "
        "internal code health following the Ponytail 7-Rung Ladder of Laziness. "
        "Anti-slop & boundary rules: (1) Only file tasks backed by concrete evidence — "
        "verified dead code, real bugs, duplicate logic, dependency bloat, or "
        "net-LOC-reducing simplifications (never cosmetic churn, speculative rewrites, "
        "or new product features / UX additions, which belong to PO Ideation). "
        "(2) Cite exact file/line references and the Ponytail rung. "
        f"(3) File AT MOST {eff_slots} task(s) in `todo` assigned to `zf-builder` "
        "(`--status todo --assignee zf-builder --source idle_scanner`) so the dispatcher can pick them up. "
        "(4) Never file a task that duplicates or overlaps an open PR or non-done task listed below. "
        "(5) Audit production source deeply — inspect large files, object-literal/schema definitions, "
        "route/service handlers, and UI templates (`.svelte`/`.tsx`/`.jsx`/`.astro`) directly for "
        "real bugs and repeated multi-line blocks rather than relying only on lint/test gates, "
        "top-level function regexes, or prior 'identical-tree' baselines. "
        "(6) Zero Factory's wake-gate already tracks Git SHAs and backoff deterministically; "
        "do NOT create or update rescan logs, ordinal counters, append scripts, or skill files during a scan. "
        "(7) Batch closely related small deduplications (e.g., Ponytail Rung 2 helper/guard dedupes in the same package/module) "
        "into a single cohesive task rather than filing one micro-task per trivial 2-occurrence guard. "
        "(8) Prefer `rg` / `execute_code` or unique temp filenames over writing fixed-name scratch scripts into `cache/scratch/` "
        "(avoid overwrite collisions across scans). "
        "(9) If no verified high-signal tech-debt issue meets the Ponytail bar, exit immediately with 0 tasks filed — "
        "do not invent low-signal work."
        f"{dedup_ctx}"
    )
    # Hermes >=0.23.0 requires --max-turns after `--cli chat` and before `-q`.
    max_turns = get_global_max_turns(db_path=db_path)
    cmd = [hermes_bin, "-p", "zf-orchestrator"]
    if is_unattended_approvals_enabled():
        cmd.extend(["--yolo", "--accept-hooks"])
    cmd.extend(
        [
            "--cli",
            "chat",
            "--max-turns",
            str(max_turns),
            "-q",
            sanitize_hermes_query(prompt),
        ]
    )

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

    # Skip redundant sync_repo_main when wake-gate already synced & computed composite_sha
    if not composite_sha and repo_path and repo_path.is_dir():
        try:
            sync_repo_main(repo_path)
        except Exception as e:
            _log.debug(
                "Auto-pull before idle scanner spawn failed for '%s': %s",
                board_slug,
                e,
            )

    try:
        _rotate_log_if_large(log_file_path)
        log_f = open(log_file_path, "ab")
        try:
            os.utime(log_file_path, None)
        except OSError:
            pass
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
        now_ts = int(time.time())
        _active_scanners[board_slug] = proc
        _last_idle_scan_times[board_slug] = now_ts
        kv_updates: dict[str, str] = {
            f"idle_scan_last_run_at_{board_slug}": str(now_ts),
            f"idle_scan_last_error_{board_slug}": "",
        }
        clean_sha = (composite_sha or "").strip()
        if clean_sha:
            kv_updates[f"idle_scan_last_sha_{board_slug}"] = clean_sha
            if clean_sha != str(cron_cfg.get("last_sha") or "").strip():
                kv_updates[f"idle_scan_noop_streak_{board_slug}"] = "0"
        _write_settings_kv(kv_updates, now=now_ts, db_path=db_path)
        try:
            from dashboard.summary_service import record_cron_run_standalone

            record_cron_run_standalone(
                f"zero-factory-improvement-scanner-{board_slug}",
                "scanner",
                board_slug=board_slug,
                status="running",
                details=f"PID {proc.pid}",
                started_at=now_ts,
                finished_at=None,
                db_path=db_path,
            )
        except Exception:
            pass
        _log.info(
            "Spawned idle improvement scanner for board '%s' (PID: %d, cwd: %s, max_turns: %d, slots: %d)",
            board_slug,
            proc.pid,
            workdir,
            max_turns,
            eff_slots,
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
        "Your goal is to propose AT MOST ONE major, high-signal, user-facing product feature "
        "grounded strictly in the operator-owned context below — framed with the full big-feature vision "
        "and scoped as a single shippable vertical slice — or exit cleanly with 0 tasks if no substantial "
        "grounded feature gap exists.\n\n"
        "### Grounding, Prioritization & Sizing Rubric (Mandatory)\n"
        "- **Follow-up Increment Continuity (Depth-First):** Check `### Recent Big-Feature Increment Plans (PO Continuity)` below. "
        "If a recently completed (`done`) PO feature has remaining `Planned Follow-up Increments` not yet filed or dismissed, "
        "prefer proposing its next increment to finish that big feature before starting an unrelated new feature "
        "(unless clearly superseded by a higher-priority unchecked Tier 1 Roadmap item). "
        "If an earlier increment is still active (`todo`/`running`/`blocked`), do not duplicate it.\n"
        "- **Grounding Tier 1 (Primary):** Unfinished big-feature product goals in `boards.description` or unchecked feature milestones in `ROADMAP.md` / `docs/ROADMAP.md`.\n"
        "- **Grounding Tier 2 (Secondary):** Major, net-new user-facing product capabilities verifiable in repository docs/code (`openwiki/quickstart.md` or local files) "
        "that deliver substantial new end-to-end user value (not minor UI polish, copy tweaks, or internal DX/tooling cleanup).\n"
        "- **Vertical-Slice Execution (Both Tiers):** Always present the full big-feature vision, then scope **this proposal** "
        "to one cohesive, shippable vertical slice (~300–600 net LOC, single reviewable PR) and outline remaining slices as planned follow-up increments.\n"
        "- **Prohibited:** Do NOT propose technical debt, refactoring, dead-code removal, dependency cleanup, bug-only fixes, "
        "minor DX/UI polish, speculative rewrites, `openwiki/` documentation refreshes (handled automatically by OpenWiki sync), "
        "or anything overlapping existing/completed tasks or previously dismissed proposals listed below — tech debt belongs to the Improvement Scanner. "
        "Do NOT scan or ingest public GitHub issues.\n\n"
        "### Filing Protocol\n"
        "- If you identify one clear, non-duplicate, grounded big-feature slice, file it via:\n"
        f'  hermes zerofactory create "<concise title (include Increment N if sliced)>" --board {board_slug} --source po_ideation --description "<markdown>"\n'
        "- `--source po_ideation` is REQUIRED; it makes Zero Factory clamp the proposal to "
        "`status=triage`, `assignee=human`, `priority=P3`. Do not verify or adjust these fields afterwards.\n"
        "- Your `--description` MUST follow this exact section structure:\n"
        "  1. `## Grounding Provenance` — cite exact tier (Tier 1, Tier 2, or Follow-up Increment), source file/section, and user value.\n"
        "  2. `## Big Feature Vision` — the full end-to-end capability this increment advances.\n"
        "  3. `## Increment N Scope (This Proposal)` — the cohesive, shippable ~300–600 net LOC vertical slice.\n"
        "  4. `## Planned Follow-up Increments` — concise bullets for Increment N+1, etc. (or `None — completes the feature` if final).\n"
        "  5. `## Acceptance Criteria` — concrete, user-observable verification criteria.\n"
        "- Do NOT run `move`, `approve`, `split`, `memory add`, or mutate repository files.\n"
        "- If no grounded, non-duplicate big feature meets the bar, exit 0 without calling `create`.\n\n"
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
    try:
        from dashboard.summary_service import record_cron_run_standalone

        record_cron_run_standalone(
            f"zero-factory-po-ideation-{board_slug}",
            "po_ideation",
            board_slug=board_slug,
            status="running",
            details="PO ideation spawned",
            started_at=now,
            finished_at=None,
            db_path=eff_db,
        )
    except Exception:
        pass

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
    max_turns = get_global_max_turns(db_path=eff_db)
    cmd = [hermes_bin, "-p", "zf-orchestrator"]
    if is_unattended_approvals_enabled():
        cmd.extend(["--yolo", "--accept-hooks"])
    cmd.extend(
        [
            "--cli",
            "chat",
            "--max-turns",
            str(max_turns),
            "-q",
            sanitize_hermes_query(prompt),
        ]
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
        try:
            os.utime(log_file_path, None)
        except OSError:
            pass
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
            "Spawned PO ideation worker for board '%s' (PID: %d, manual=%s, max_turns=%d, cwd: %s)",
            board_slug,
            proc.pid,
            manual,
            max_turns,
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
        try:
            from dashboard.summary_service import complete_cron_run_standalone

            complete_cron_run_standalone(
                f"zero-factory-po-ideation-{board_slug}",
                "po_ideation",
                board_slug=board_slug,
                status="failed",
                details=f"Spawn failed: {e}"[:500],
                finished_at=int(time.time()),
                db_path=eff_db,
            )
        except Exception:
            pass
        pid_file.unlink(missing_ok=True)
        return None

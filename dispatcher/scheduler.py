"""Core dispatch loop, task claiming, scheduling, and background thread management."""

from __future__ import annotations

import fcntl
import json
import os
import re
import sqlite3
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from .config import (
    DEFAULT_MAX_ACTIVE_TASKS,
    DEFAULT_MAX_CONCURRENT_LLM_WORKERS,
    DEFAULT_MAX_CONCURRENT_WORKERS,
    DISPATCH_INTERVAL_SECONDS,
    VALID_TODO_ASSIGNEES,
    _active_workers,
    _dispatcher_lock,
    _dispatcher_thread,
    _last_idle_scan_times,
    _log,
    get_board_quality_mode,
    is_board_enabled,
    is_worker_or_child_process,
    load_settings,
    StepTracker,
    log_step_state,
    normalize_assignee,
    resolve_max_review_rounds,
    resolve_thorough_worker_overrides,
)
from .process_manager import is_pid_alive
from .state_machine import transition_task


def _elapsed_now(base_now: int, started_mono: float) -> int:
    """Advance ``base_now`` by monotonic wall time elapsed since ``started_mono``."""
    return base_now + max(0, int(time.monotonic() - started_mono))


def _resolve_additional_reviewer_usernames(
    cursor: sqlite3.Cursor,
    row: sqlite3.Row,
    board_slug: str | None,
) -> set[str]:
    """Load configured additional GitHub reviewer usernames for a board/repo."""
    additional_reviewer_usernames: set[str] = set()
    if not board_slug:
        return additional_reviewer_usernames
    try:
        task_repo_alias = (
            row["repo_alias"].strip()
            if ("repo_alias" in row.keys() and row["repo_alias"])
            else None
        )
        if task_repo_alias:
            repo_row = cursor.execute(
                "SELECT additional_reviewer_usernames FROM board_repositories WHERE board_slug = ? AND repo_alias = ?",
                (board_slug, task_repo_alias),
            ).fetchone()
            if repo_row and repo_row[0]:
                additional_reviewer_usernames = set(json.loads(repo_row[0]))
        else:
            repo_rows = cursor.execute(
                "SELECT additional_reviewer_usernames FROM board_repositories WHERE board_slug = ?",
                (board_slug,),
            ).fetchall()
            for r in repo_rows:
                if r and r[0]:
                    try:
                        additional_reviewer_usernames.update(json.loads(r[0]))
                    except Exception:
                        pass
    except (TypeError, ValueError, json.JSONDecodeError):
        _log.warning(
            "Ignoring malformed additional reviewer allowlist for board %s",
            board_slug,
        )
    return additional_reviewer_usernames


def _record_watchdog_status(
    db_path: Path,
    now: int,
    *,
    status: str,
    error: str = "",
    cursor: sqlite3.Cursor | None = None,
) -> None:
    """Best-effort durable status tracking for zero-factory-task-queue-check."""
    pairs = (
        ("task_queue_check_last_run_at", str(now), now),
        ("task_queue_check_last_status", status, now),
        ("task_queue_check_last_error", error[:500], now),
    )
    sql = (
        "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at"
    )
    try:
        if cursor is not None:
            cursor.executemany(sql, pairs)
            return
        with sqlite3.connect(str(db_path), timeout=5.0) as err_conn:
            err_conn.execute("PRAGMA busy_timeout=5000;")
            err_conn.executemany(sql, pairs)
            err_conn.commit()
    except Exception:
        pass


def _is_task_queue_watchdog_enabled(cursor: sqlite3.Cursor) -> bool:
    """Return True unless cron_enabled_zero-factory-task-queue-check is explicitly false."""
    try:
        row = cursor.execute(
            "SELECT value FROM settings WHERE key = 'cron_enabled_zero-factory-task-queue-check'"
        ).fetchone()
        if row is not None and row[0] is not None:
            return str(row[0]).strip().lower() in ("1", "true", "yes")
    except Exception:
        pass
    return True


def run_dispatch_cycle(
    db_path: Path | None = None, *, scheduled: bool = False
) -> dict[str, Any]:
    """Execute one full dispatch cycle."""
    import dispatcher as _disp

    _subprocess = getattr(_disp, "subprocess", subprocess)

    if db_path is None:
        db_path = _disp.get_db_path()

    if not db_path.exists():
        return {"ok": False, "message": f"Database not found: {db_path}"}

    unblocked = 0
    promoted = 0
    dispatched = 0
    prs_opened = 0
    reaped = 0
    scans_triggered = 0
    po_ideations_triggered = 0
    reflects_triggered = 0
    openwiki_triggered = 0
    analytics_triggered = 0
    custom_crons_triggered = 0
    now = int(time.time())

    with _dispatcher_lock:
        lock_path = _disp.get_dispatcher_lock_path()
        lock_fd: int | None = None
        try:
            lock_flags = os.O_CREAT | os.O_RDWR
            if hasattr(os, "O_CLOEXEC"):
                lock_flags |= os.O_CLOEXEC
            lock_fd = os.open(str(lock_path), lock_flags, 0o666)
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, OSError):
            if lock_fd is not None:
                try:
                    os.close(lock_fd)
                except Exception:
                    pass
            _log.debug(
                "Another process is currently running a Zero Factory dispatch cycle; skipping."
            )
            return {"ok": True, "skipped": True, "reason": "concurrent_cycle_active"}
        except Exception as e:
            _log.debug("Failed to acquire cross-process lock %s: %s", lock_path, e)
            if lock_fd is not None:
                try:
                    os.close(lock_fd)
                except Exception:
                    pass
            lock_fd = None

        try:
            with sqlite3.connect(str(db_path), timeout=15.0) as conn:
                conn.execute("PRAGMA busy_timeout=15000;")
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()

                # 0. Load global settings
                try:
                    settings = load_settings(cursor)
                except Exception:
                    settings = {}

                if scheduled and not _is_task_queue_watchdog_enabled(cursor):
                    return {
                        "ok": True,
                        "skipped": True,
                        "reason": "watchdog_paused",
                    }

                # 1. Unblock tasks whose parent dependencies are all done
                cursor.execute("""
                    SELECT id, title, board_slug FROM tasks
                    WHERE status = 'blocked'
                    AND id IN (SELECT child_id FROM task_links WHERE link_type = 'blocks' OR link_type IS NULL)
                    AND NOT EXISTS (
                        SELECT 1 FROM task_links tl
                        JOIN tasks pt ON pt.id = tl.parent_id
                        WHERE tl.child_id = tasks.id
                        AND (tl.link_type = 'blocks' OR tl.link_type IS NULL)
                        AND pt.status != 'done'
                    )
                """)
                for row in cursor.fetchall():
                    if not is_board_enabled(cursor, row["board_slug"]):
                        continue
                    transition_task(conn, row["id"], "todo", actor="dispatcher")
                    cursor.execute(
                        "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'unblock', 'All parent dependencies satisfied; moved to todo', ?)",
                        (row["id"], now),
                    )
                    unblocked += 1

                # 2. Reap finished workers and dispatch Todo tasks to Running
                reaped = _disp.reap_active_workers(cursor, now)
                _disp.reap_active_scanners()

                max_active_tasks = int(
                    settings.get("max_active_tasks", DEFAULT_MAX_ACTIVE_TASKS)
                )
                max_llm_workers = int(
                    settings.get(
                        "max_concurrent_llm_workers", DEFAULT_MAX_CONCURRENT_LLM_WORKERS
                    )
                )

                cursor.execute("SELECT COUNT(*) FROM tasks WHERE status = 'running'")
                active_count = cursor.fetchone()[0]
                llm_workers = _disp._global_llm_occupancy(active_count)

                # Per-board concurrent running caps (boards.max_concurrent_running, default 1).
                board_max_running: dict[str, int] = {}
                try:
                    for b_row in cursor.execute(
                        "SELECT slug, max_concurrent_running FROM boards"
                    ).fetchall():
                        b_mcr = b_row["max_concurrent_running"]
                        board_max_running[str(b_row["slug"])] = (
                            max(1, int(b_mcr))
                            if b_mcr
                            else DEFAULT_MAX_CONCURRENT_WORKERS
                        )
                except Exception:
                    board_max_running = {}

                running_per_board: dict[str, int] = {}
                for rc_row in cursor.execute(
                    "SELECT board_slug, COUNT(*) AS cnt FROM tasks WHERE status = 'running' GROUP BY board_slug"
                ).fetchall():
                    running_per_board[str(rc_row["board_slug"] or "")] = rc_row["cnt"]

                if active_count < max_active_tasks and llm_workers < max_llm_workers:
                    cursor.execute(
                        "SELECT COUNT(*) FROM tasks WHERE status = 'running' AND assignee IN ('zf-orchestrator', 'zf-goldfish')"
                    )
                    running_triage_workers = cursor.fetchone()[0] + (
                        len(_disp.get_active_po_ideation_pids())
                        if hasattr(_disp, "get_active_po_ideation_pids")
                        else 0
                    )

                    try:
                        cursor.execute("""
                            SELECT id, title, description, priority, workspace_path, assignee, tenant, branch_name, metadata, board_slug, status, repo_alias, created_at FROM tasks
                            WHERE status = 'todo' OR (status = 'triage' AND assignee = 'zf-orchestrator')
                            ORDER BY CASE priority WHEN 'P0' THEN 0 WHEN 'P1' THEN 1 WHEN 'P2' THEN 2 WHEN 'P3' THEN 3 ELSE 4 END, created_at ASC
                        """)
                    except sqlite3.OperationalError:
                        cursor.execute("""
                            SELECT id, title, description, priority, workspace_path, assignee, tenant, branch_name, metadata, board_slug, status, NULL as repo_alias, created_at FROM tasks
                            WHERE status = 'todo' OR (status = 'triage' AND assignee = 'zf-orchestrator')
                            ORDER BY CASE priority WHEN 'P0' THEN 0 WHEN 'P1' THEN 1 WHEN 'P2' THEN 2 WHEN 'P3' THEN 3 ELSE 4 END, created_at ASC
                        """)
                    candidate_rows = list(cursor.fetchall())
                    _prio_map = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
                    triage_slots: list[int] = []
                    triage_items: list[tuple[tuple[int, int, int, int], Any]] = []
                    for _idx, _crow in enumerate(candidate_rows):
                        _c_asgn = normalize_assignee(_crow["assignee"] or "zf-builder")
                        if _c_asgn in ("zf-orchestrator", "zf-goldfish"):
                            try:
                                _c_meta = json.loads(_crow["metadata"] or "{}")
                                if not isinstance(_c_meta, dict):
                                    _c_meta = {}
                            except Exception:
                                _c_meta = {}
                            _is_rec = (
                                _c_asgn == "zf-orchestrator"
                                and _c_meta.get("triage_phase") == "recovery"
                            )
                            _is_gf = _c_asgn == "zf-goldfish"
                            _is_manual = not bool(_c_meta.get("auto_egm"))
                            _tier = (
                                0
                                if _is_rec
                                else (1 if _is_gf else (2 if _is_manual else 3))
                            )
                            _prio = _prio_map.get(_crow["priority"] or "P2", 4)
                            _is_scan = (
                                1 if _c_meta.get("source") == "idle_scanner" else 0
                            )
                            _created = (
                                int(_crow["created_at"] or 0)
                                if "created_at" in _crow.keys()
                                else 0
                            )
                            triage_slots.append(_idx)
                            triage_items.append(
                                ((_tier, _prio, _is_scan, _created), _crow)
                            )
                    if len(triage_items) > 1:
                        triage_items.sort(key=lambda item: item[0])
                        for _slot, (_, _sorted_row) in zip(triage_slots, triage_items):
                            candidate_rows[_slot] = _sorted_row

                    for row in candidate_rows:
                        if (
                            active_count >= max_active_tasks
                            or llm_workers >= max_llm_workers
                        ):
                            break
                        if not is_board_enabled(cursor, row["board_slug"]):
                            continue
                        task_id = str(row["id"])
                        proc = _active_workers.get(task_id)
                        if proc is not None and proc.poll() is None:
                            continue
                        cand_meta = {}
                        try:
                            cand_meta = json.loads(row["metadata"] or "{}")
                        except Exception:
                            pass
                        assignee = normalize_assignee(row["assignee"] or "zf-builder")
                        if (
                            row["status"] == "todo"
                            and assignee not in VALID_TODO_ASSIGNEES
                            and not (
                                assignee == "zf-orchestrator"
                                and (
                                    cand_meta.get("triage_phase") == "recovery"
                                    or cand_meta.get("source") == "session_analytics"
                                )
                            )
                        ):
                            assignee = "zf-builder"
                            cursor.execute(
                                "UPDATE tasks SET assignee = ?, updated_at = ? WHERE id = ?",
                                (assignee, now, task_id),
                            )
                            conn.commit()
                        if assignee == "human":
                            continue

                        is_triage_worker = assignee in (
                            "zf-orchestrator",
                            "zf-goldfish",
                        )
                        if is_triage_worker and running_triage_workers >= 1:
                            log_step_state(
                                "dispatch",
                                task_id,
                                "deferred",
                                f"triage worker concurrency cap (1) reached ({running_triage_workers} active); will dispatch next cycle",
                            )
                            continue
                        cand_sessions = cand_meta.get("sessions")
                        if isinstance(cand_sessions, list) and any(
                            isinstance(s, dict) and s.get("status") == "ongoing"
                            for s in cand_sessions
                        ):
                            cand_pid = cand_meta.get("worker_pid")
                            if cand_pid and is_pid_alive(int(cand_pid)):
                                continue
                        title = row["title"] or ""
                        description = row["description"] or ""
                        priority = row["priority"] or "P2"
                        tenant = row["tenant"] if "tenant" in row.keys() else None
                        workspace_path = row["workspace_path"]
                        branch_name = (
                            row["branch_name"] if "branch_name" in row.keys() else None
                        )
                        board_slug = (
                            row["board_slug"] if "board_slug" in row.keys() else None
                        )
                        repo_alias = (
                            str(row["repo_alias"]).strip()
                            if ("repo_alias" in row.keys() and row["repo_alias"])
                            else None
                        )
                        board_key = str(board_slug or "")
                        board_cap = board_max_running.get(
                            board_key, DEFAULT_MAX_CONCURRENT_WORKERS
                        )
                        board_active = running_per_board.get(board_key, 0)
                        if board_active >= board_cap:
                            log_step_state(
                                "dispatch",
                                task_id,
                                "deferred",
                                f"board {board_key or 'global'} at running limit {board_active}/{board_cap}; will dispatch next cycle",
                            )
                            continue

                        is_analytics_task = (
                            cand_meta.get("source") == "session_analytics"
                            and assignee == "zf-orchestrator"
                        )
                        if is_analytics_task:
                            # Read-only analysis task: use base repo directory without creating a worktree/branch
                            repo_for_analytics = _disp.resolve_task_repo_path(
                                cursor, board_slug, tenant, repo_alias=repo_alias
                            )
                            workspace_path = (
                                str(repo_for_analytics)
                                if (repo_for_analytics and repo_for_analytics.exists())
                                else str(Path.home())
                            )
                        elif not workspace_path or not Path(workspace_path).exists():
                            wt = _disp.setup_worktree(
                                cursor,
                                task_id,
                                assignee,
                                tenant,
                                board_slug=board_slug,
                                repo_alias=repo_alias,
                            )
                            if wt:
                                workspace_path = wt

                        if (
                            (not workspace_path or not Path(workspace_path).exists())
                            and assignee in ("zf-builder", "zf-reviewer")
                            and not os.environ.get("ZEROFACTORY_SKIP_GIT")
                        ):
                            log_step_state(
                                "dispatch",
                                task_id,
                                "failed",
                                f"could not setup worktree for {assignee} (repository not cloned or auto-clone failed)",
                            )
                            _log.error(
                                "Task %s dispatch aborted: could not provision worktree for %s (check that board '%s' repo '%s' is cloned locally or click 'Clone Now' in Dashboard)",
                                task_id,
                                assignee,
                                board_slug or "",
                                repo_alias or "",
                            )
                            continue

                        meta = {}
                        try:
                            meta = json.loads(row["metadata"] or "{}")
                        except Exception:
                            pass

                        is_conflict_resolution = int(
                            meta.get("conflict_retries", 0)
                        ) > 0 or bool(meta.get("is_conflict_resolution"))

                        # Guardrail: Always pull git to latest before implement
                        if (
                            not os.environ.get("ZEROFACTORY_SKIP_GIT")
                            and assignee == "zf-builder"
                            and workspace_path
                            and Path(workspace_path).exists()
                        ):
                            _pre_verify_ok, _pre_verify_files, _pre_verify_err = (
                                _disp.check_unresolved_conflicts_safe(
                                    Path(workspace_path)
                                )
                            )
                            if _pre_verify_ok and bool(_pre_verify_files):
                                is_conflict_resolution = True
                            if not is_conflict_resolution:
                                if not _pre_verify_ok:
                                    _log.warning(
                                        "Task %s pre-implement conflict check unverifiable; skipping auto-merge: %s",
                                        task_id,
                                        _pre_verify_err,
                                    )
                                else:
                                    repo_for_task = _disp.resolve_task_repo_path(
                                        cursor,
                                        board_slug,
                                        tenant,
                                        repo_alias=repo_alias,
                                    )
                                    if repo_for_task and repo_for_task.exists():
                                        _pre_skip_ci = _disp.get_board_skip_ci_commits(
                                            cursor, board_slug
                                        )
                                        merged_ok, conflict_files, merge_err = (
                                            _disp.pull_and_merge_main(
                                                Path(workspace_path),
                                                repo_for_task,
                                                skip_ci=True,
                                            )
                                            if _pre_skip_ci
                                            else _disp.pull_and_merge_main(
                                                Path(workspace_path), repo_for_task
                                            )
                                        )
                                        if not merged_ok:
                                            _log.warning(
                                                "Task %s pre-implement merge conflict with main: %s (%s)",
                                                task_id,
                                                conflict_files,
                                                merge_err,
                                            )
                                            _disp._handle_local_merge_conflict(
                                                cursor,
                                                task_id,
                                                conflict_files,
                                                now,
                                            )
                                            continue

                        # Atomic claim to prevent double-dispatch across processes
                        task_orig_status = (
                            str(row["status"]) if "status" in row.keys() else "todo"
                        )
                        target_dispatch_status = "running"
                        if (
                            task_orig_status == "triage"
                            and assignee == "zf-orchestrator"
                        ):
                            target_repos_c = meta.get("target_repos") or []
                            is_egm_task = bool(
                                meta.get("egm")
                                or (
                                    isinstance(target_repos_c, list)
                                    and len(target_repos_c) > 1
                                )
                                or meta.get("category") == "epic"
                                or meta.get("triage_phase") == "elephant_drafting"
                            )
                            if is_egm_task:
                                meta["egm"] = True
                                meta["triage_phase"] = "elephant_drafting"
                            else:
                                meta["egm"] = False
                                meta.pop("triage_phase", None)
                        elif assignee == "zf-goldfish":
                            meta["triage_phase"] = "goldfish_auditing"

                        try:
                            cursor.execute(
                                "UPDATE tasks SET status = ?, updated_at = ?, metadata = ? "
                                "WHERE id = ? AND (status = 'todo' OR (status = 'triage' AND assignee = 'zf-orchestrator')) "
                                "AND NOT EXISTS (SELECT 1 FROM boards b WHERE b.slug = tasks.board_slug AND COALESCE(b.enabled, 1) = 0)",
                                (
                                    target_dispatch_status,
                                    now,
                                    json.dumps({**meta, "spawning_at": now}),
                                    task_id,
                                ),
                            )
                        except sqlite3.OperationalError:
                            cursor.execute(
                                "UPDATE tasks SET status = ?, updated_at = ?, metadata = ? "
                                "WHERE id = ? AND (status = 'todo' OR (status = 'triage' AND assignee = 'zf-orchestrator'))",
                                (
                                    target_dispatch_status,
                                    now,
                                    json.dumps({**meta, "spawning_at": now}),
                                    task_id,
                                ),
                            )
                        if cursor.rowcount == 0:
                            continue
                        conn.commit()

                        board_quality_mode = get_board_quality_mode(
                            cursor, row["board_slug"]
                        )
                        effective_quality_mode = (
                            "default"
                            if (
                                meta.get("auto_egm")
                                or meta.get("source")
                                in ("po_ideation", "session_analytics")
                                or meta.get("docs_only")
                            )
                            else board_quality_mode
                        )
                        reasoning_override, max_turns_override = (
                            resolve_thorough_worker_overrides(
                                effective_quality_mode,
                                assignee,
                                conn_or_cursor=cursor,
                            )
                        )

                        try:
                            pid, session_id = _disp.spawn_agent_worker(
                                task_id,
                                title,
                                description,
                                priority,
                                assignee,
                                workspace_path,
                                branch_name,
                                board_slug=row["board_slug"],
                                metadata=json.dumps(meta),
                                repo_alias=repo_alias,
                                quality_mode=effective_quality_mode,
                                reasoning_override=reasoning_override,
                                max_turns_override=max_turns_override,
                            )
                        except Exception as e:
                            _log.error(
                                "Failed to spawn agent worker for %s: %s", task_id, e
                            )
                            revert_status = (
                                "triage" if task_orig_status == "triage" else "todo"
                            )
                            cursor.execute(
                                "UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?",
                                (revert_status, now, task_id),
                            )
                            conn.commit()
                            continue

                        if not is_board_enabled(cursor, row["board_slug"]):
                            _log.info(
                                "Board '%s' was disabled mid-spawn for %s; terminating worker PID %s",
                                row["board_slug"],
                                task_id,
                                pid,
                            )
                            try:
                                _disp.stop_task_worker(task_id, cursor=cursor, pid=pid)
                            except Exception:
                                pass
                            revert_status = (
                                "triage" if task_orig_status == "triage" else "todo"
                            )
                            cursor.execute(
                                "UPDATE tasks SET status = ?, updated_at = ? WHERE id = ? AND status = 'running'",
                                (revert_status, now, task_id),
                            )
                            conn.commit()
                            continue

                        # Refresh timestamp after blocking prestart/spawn work so
                        # `start` and `started_at` reflect real wall time.
                        now = int(time.time())
                        meta = _disp._mark_task_session_ended(
                            meta, now, "finished", task_id=task_id
                        )
                        sessions_list = meta.get("sessions")
                        if not isinstance(sessions_list, list):
                            sessions_list = []
                        sessions_list.append(
                            {
                                "session_id": session_id,
                                "agent": assignee,
                                "status": "ongoing",
                                "started_at": now,
                                "ended_at": None,
                                "pid": pid,
                                "quality_mode": effective_quality_mode,
                                "reasoning_override": reasoning_override,
                                "max_turns_override": max_turns_override,
                            }
                        )
                        meta["sessions"] = sessions_list
                        if pid:
                            meta["worker_pid"] = pid
                        if session_id:
                            meta["session_id"] = session_id
                        meta["started_at"] = now
                        meta.pop("spawning_at", None)

                        try:
                            cursor.execute(
                                "UPDATE tasks SET worker_pid = ?, started_at = ?, metadata = ?, updated_at = ? WHERE id = ? AND status = 'running'",
                                (pid, now, json.dumps(meta), now, task_id),
                            )
                        except sqlite3.OperationalError:
                            cursor.execute(
                                "UPDATE tasks SET metadata = ?, updated_at = ? WHERE id = ? AND status = 'running'",
                                (json.dumps(meta), now, task_id),
                            )
                        cursor.execute(
                            "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'start', ?, ?)",
                            (
                                task_id,
                                (
                                    f"Agent {assignee} dispatched to work on task "
                                    f"(PID: {pid or 'skipped'}, Session: {session_id or 'auto'}, "
                                    f"Mode: {effective_quality_mode}, "
                                    f"Reasoning: {reasoning_override or 'inherit'}, "
                                    f"MaxTurns: {max_turns_override or 'default'})"
                                ),
                                now,
                            ),
                        )
                        if is_conflict_resolution:
                            retry_count = int(meta.get("conflict_retries", 1))
                            cursor.execute(
                                "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'conflict_fixing', ?, ?)",
                                (
                                    task_id,
                                    f"Agent {assignee} dispatched to resolve merge conflicts (attempt {retry_count}, PID: {pid or 'skipped'})",
                                    now,
                                ),
                            )
                        conn.commit()
                        running_per_board[board_key] = board_active + 1
                        active_count += 1
                        llm_workers += 1
                        if is_triage_worker:
                            running_triage_workers += 1
                        dispatched += 1
                        promoted += 1

                # 3. Handle Blocked / Completed Tasks (PR generation & Reviewer handoff)
                if not os.environ.get("ZEROFACTORY_SKIP_GIT"):
                    try:
                        cursor.execute("""
                            SELECT id, title, workspace_path, assignee, tenant, branch_name, pr_url, board_slug, status, metadata, repo_alias, tags, description FROM tasks
                            WHERE (status != 'done' AND pr_url IS NOT NULL AND pr_url != '')
                               OR (status = 'blocked' AND assignee NOT IN ('zf-reviewer', 'human', 'zf-orchestrator', 'zf-goldfish'))
                               OR (status = 'running' AND metadata LIKE '%"awaiting_pr": true%')
                               OR (status = 'done' AND (workspace_path IS NOT NULL OR metadata LIKE '%"close_pr": true%'))
                        """)
                    except sqlite3.OperationalError:
                        cursor.execute("""
                            SELECT id, title, workspace_path, assignee, tenant, branch_name, pr_url, board_slug, status, metadata, NULL as repo_alias, NULL as tags, description FROM tasks
                            WHERE (status != 'done' AND pr_url IS NOT NULL AND pr_url != '')
                               OR (status = 'blocked' AND assignee NOT IN ('zf-reviewer', 'human', 'zf-orchestrator', 'zf-goldfish'))
                               OR (status = 'running' AND metadata LIKE '%"awaiting_pr": true%')
                               OR (status = 'done' AND (workspace_path IS NOT NULL OR metadata LIKE '%"close_pr": true%'))
                        """)
                    for row in cursor.fetchall():
                        if not is_board_enabled(cursor, row["board_slug"]):
                            continue
                        now = int(time.time())
                        task_id = str(row["id"])
                        title = row["title"]
                        assignee = row["assignee"]
                        status = row["status"]
                        # Triage, orchestrator, and goldfish tasks must never be routed to reviewer or PR generation
                        if (
                            assignee
                            in (
                                "zf-reviewer",
                                "human",
                                "zf-orchestrator",
                                "zf-goldfish",
                            )
                            or status == "triage"
                        ) and not row["pr_url"]:
                            log_step_state(
                                "package",
                                task_id,
                                "skip",
                                f"owned by {assignee or 'unassigned'} (status={status}, no PR); not a packaging candidate",
                            )
                            continue
                        workspace_path = row["workspace_path"]
                        tenant = row["tenant"] if "tenant" in row.keys() else None
                        board_slug = (
                            row["board_slug"] if "board_slug" in row.keys() else None
                        )
                        repo_alias = (
                            str(row["repo_alias"]).strip()
                            if ("repo_alias" in row.keys() and row["repo_alias"])
                            else None
                        )
                        raw_meta = row["metadata"] if "metadata" in row.keys() else "{}"
                        meta = {}
                        try:
                            meta = json.loads(raw_meta or "{}")
                        except Exception:
                            pass

                        if not workspace_path or not Path(workspace_path).exists():
                            repo_for_task = _disp.resolve_task_repo_path(
                                cursor, board_slug, tenant, repo_alias=repo_alias
                            )
                            if repo_for_task:
                                target_name = repo_alias or repo_for_task.name
                                if board_slug:
                                    try:
                                        from paths import get_board_worktrees_dir  # type: ignore
                                    except Exception:
                                        try:
                                            from ..paths import get_board_worktrees_dir  # type: ignore
                                        except Exception:
                                            get_board_worktrees_dir = lambda b: (
                                                Path.home()
                                                / ".zerofactory"
                                                / "workspaces"
                                                / b
                                                / "worktrees"
                                            )  # type: ignore
                                    task_root = (
                                        get_board_worktrees_dir(board_slug) / task_id
                                    )
                                else:
                                    task_root = (
                                        repo_for_task.parent
                                        / f"{repo_for_task.name}-worktrees"
                                        / task_id
                                    )

                                cand_wt = getattr(
                                    _disp,
                                    "_find_checked_out_worktree",
                                    lambda r, b: None,
                                )(repo_for_task, f"task/{task_id}")
                                if not cand_wt or not cand_wt.exists():
                                    cand_dirs = [
                                        task_root / target_name,
                                        task_root / repo_for_task.name,
                                        task_root,
                                    ]
                                    if task_root.exists():
                                        try:
                                            for sub in task_root.iterdir():
                                                if (
                                                    sub.is_dir()
                                                    and sub not in cand_dirs
                                                ):
                                                    cand_dirs.append(sub)
                                        except Exception:
                                            pass
                                    for cand in cand_dirs:
                                        if cand.exists() and (
                                            (cand / ".git").is_file()
                                            or (cand / ".git").is_dir()
                                        ):
                                            cand_wt = cand
                                            break

                                if cand_wt and cand_wt.exists():
                                    workspace_path = str(cand_wt)
                                    cursor.execute(
                                        "UPDATE tasks SET workspace_path = ? WHERE id = ?",
                                        (workspace_path, task_id),
                                    )

                        repo_path = None
                        if workspace_path and Path(workspace_path).exists():
                            try:
                                rev_res = _subprocess.run(
                                    [
                                        "git",
                                        "rev-parse",
                                        "--path-format=absolute",
                                        "--git-common-dir",
                                    ],
                                    cwd=workspace_path,
                                    capture_output=True,
                                    text=True,
                                    timeout=5,
                                )
                                if rev_res.returncode == 0:
                                    common_git = Path(rev_res.stdout.strip())
                                    repo_path = (
                                        common_git.parent
                                        if common_git.name == ".git"
                                        else common_git
                                    )
                            except Exception:
                                pass

                        if not repo_path or not repo_path.exists():
                            repo_path = _disp.resolve_task_repo_path(
                                cursor, board_slug, tenant, repo_alias=repo_alias
                            )

                        if not repo_path or not repo_path.exists():
                            log_step_state(
                                "package",
                                task_id,
                                "skip",
                                f"repo path unresolvable (board={board_slug or '-'}, tenant={tenant or '-'})",
                            )
                            continue

                        if status == "done":
                            _finalize_terminal_done(
                                cursor, row, meta, workspace_path, repo_path, now
                            )
                            continue

                        if row["pr_url"]:
                            if (row["status"] in ("done", "triage")) and (
                                assignee
                                in (
                                    "zf-reviewer",
                                    "zf-orchestrator",
                                    "zf-goldfish",
                                    "human",
                                )
                                or not workspace_path
                                or not Path(workspace_path).exists()
                            ):
                                continue

                            if _poll_pr_and_route_review(
                                conn,
                                cursor,
                                row,
                                meta,
                                workspace_path,
                                repo_path,
                                board_slug,
                                tenant,
                                now,
                            ):
                                continue
                        if (
                            assignee
                            not in (
                                "zf-reviewer",
                                "human",
                                "zf-orchestrator",
                                "zf-goldfish",
                            )
                            and row["status"] != "triage"
                            and (
                                not row["pr_url"]
                                or row["status"] in ("done", "blocked")
                                or meta.get("awaiting_pr")
                            )
                        ):
                            if meta.get("permanently_blocked") or meta.get(
                                "last_worker_failure"
                            ):
                                log_step_state(
                                    "package",
                                    task_id,
                                    "skip",
                                    f"permanently_blocked={bool(meta.get('permanently_blocked'))} last_failure={str(meta.get('last_worker_failure') or '')[:80]}",
                                )
                                continue

                            if not workspace_path or not Path(workspace_path).exists():
                                wt = _disp.setup_worktree(
                                    cursor,
                                    task_id,
                                    assignee,
                                    tenant,
                                    board_slug=board_slug,
                                    repo_path=repo_path,
                                    repo_alias=repo_alias,
                                )
                                if wt and Path(wt).exists():
                                    workspace_path = wt
                                else:
                                    log_step_state(
                                        "package",
                                        task_id,
                                        "skip",
                                        "worktree missing and re-provisioning failed",
                                    )
                                    continue
                            if _package_and_open_pr(
                                conn,
                                cursor,
                                row,
                                meta,
                                workspace_path,
                                repo_path,
                                board_slug,
                                tenant,
                                now,
                            ):
                                prs_opened += 1
                        else:
                            # No packaging candidate and no PR handling above took
                            # the task: say why, or the row sits in silence (the
                            # zf-hdz-4dc03cee stall: assignee=human + running +
                            # awaiting_pr matched every selector but no actor).
                            log_step_state(
                                "package",
                                task_id,
                                "skip",
                                f"no candidate (assignee={assignee}, status={row['status']}, pr={bool(row['pr_url'])}, awaiting_pr={bool(meta.get('awaiting_pr'))})",
                            )

                # 4. Capacity-driven Background Cron Checks (Improvement Scanner + Scheduled PO Ideation)
                # Commit Steps 1-3 writes before Step 4 so _write_settings_kv in
                # reap_active_scanners / spawn_board_scanner never contends on conn's write lock.
                conn.commit()
                try:
                    _disp.reap_active_scanners(db_path=db_path)
                except TypeError:
                    _disp.reap_active_scanners()
                try:
                    from dashboard.custom_cron_service import reap_stale_custom_crons

                    reap_stale_custom_crons(db_path=db_path, now=now)
                except Exception as cc_reap_err:
                    _log.debug("reap_stale_custom_crons skipped: %s", cc_reap_err)
                active_count = cursor.execute(
                    "SELECT COUNT(*) FROM tasks WHERE status = 'running'"
                ).fetchone()[0]
                llm_workers = _disp._global_llm_occupancy(active_count)
                running_per_board = {}
                try:
                    for rc_row in cursor.execute(
                        "SELECT board_slug, COUNT(*) AS cnt FROM tasks WHERE status = 'running' GROUP BY board_slug"
                    ).fetchall():
                        running_per_board[str(rc_row["board_slug"] or "")] = rc_row[
                            "cnt"
                        ]
                except Exception:
                    pass
                enable_cron_scheduler = bool(
                    settings.get("enable_cron_scheduler", True)
                )

                try:
                    b_rows = cursor.execute(
                        "SELECT slug, max_concurrent_running FROM boards"
                    ).fetchall()
                except Exception as e:
                    _log.warning("Failed to query boards for idle scanner check: %s", e)
                    b_rows = []

                todo_per_board: dict[str, int] = {}
                try:
                    for td_row in cursor.execute(
                        "SELECT board_slug, COUNT(*) AS cnt FROM tasks WHERE status = 'todo' GROUP BY board_slug"
                    ).fetchall():
                        todo_per_board[str(td_row["board_slug"] or "")] = td_row["cnt"]
                except Exception:
                    pass

                if enable_cron_scheduler:
                    for b_row in b_rows:
                        if llm_workers >= max_llm_workers:
                            break
                        board_slug = str(b_row["slug"] or "")
                        if not board_slug:
                            continue

                        board_mcr = max(
                            1,
                            int(b_row["max_concurrent_running"])
                            if (
                                "max_concurrent_running" in b_row.keys()
                                and b_row["max_concurrent_running"]
                            )
                            else DEFAULT_MAX_CONCURRENT_WORKERS,
                        )
                        board_active_running = running_per_board.get(board_slug, 0)
                        board_todo_count = todo_per_board.get(board_slug, 0)

                        gate_ok, skip_reason, composite_sha, remaining_slots = (
                            _disp.evaluate_idle_scan_wake_gate(
                                cursor,
                                board_slug,
                                now,
                                board_active_running,
                                board_mcr,
                                board_todo_count,
                                db_path=db_path,
                            )
                        )
                        if not gate_ok:
                            _log.debug(
                                "Idle scan skipped for board '%s': %s",
                                board_slug,
                                skip_reason,
                            )
                            continue

                        repo_for_task = _disp.resolve_task_repo_path(
                            cursor, board_slug, None
                        )
                        try:
                            pid = _disp.spawn_board_scanner(
                                board_slug,
                                repo_for_task,
                                remaining_slots=remaining_slots,
                                composite_sha=composite_sha or None,
                                db_path=db_path,
                            )
                        except TypeError:
                            pid = _disp.spawn_board_scanner(board_slug, repo_for_task)
                        if pid is not None:
                            _last_idle_scan_times[board_slug] = now
                            scans_triggered += 1
                            llm_workers += 1
                            _log.info(
                                "Triggered idle improvement scan for board '%s' (running: %d < %d, todo: %d, slots: %d, PID: %d)",
                                board_slug,
                                board_active_running,
                                board_mcr,
                                board_todo_count,
                                remaining_slots,
                                pid,
                            )
                            # Enforce global 1-scanner concurrency cap per dispatch cycle
                            break
                        else:
                            _log.warning(
                                "Idle improvement scan spawn failed for board '%s'; cooldown NOT consumed, will retry next cycle",
                                board_slug,
                            )

                    # 4b. Scheduled PO Ideation (at most 1 active PO ideation worker globally)
                    if llm_workers < max_llm_workers and hasattr(
                        _disp, "evaluate_po_wake_gate"
                    ):
                        for b_row in b_rows:
                            if llm_workers >= max_llm_workers:
                                break
                            board_slug = str(b_row["slug"] or "")
                            if not board_slug:
                                continue
                            gate_ok, _skip_reason = _disp.evaluate_po_wake_gate(
                                cursor, board_slug, now, manual=False
                            )
                            if not gate_ok:
                                continue
                            try:
                                pid = _disp.spawn_board_po_ideation(
                                    board_slug, manual=False, db_path=db_path
                                )
                            except TypeError:
                                pid = _disp.spawn_board_po_ideation(
                                    board_slug, manual=False
                                )
                            if pid is not None:
                                po_ideations_triggered += 1
                                llm_workers += 1
                                _log.info(
                                    "Triggered scheduled PO ideation for board '%s' (PID: %d)",
                                    board_slug,
                                    pid,
                                )
                                break

                    # 4c. Wake-gated Auto-Reflect Memory (0 tokens when suppressed, at most 1 board per cycle)
                    try:
                        from dashboard.memory_service import (
                            evaluate_auto_reflect_wake_gate,
                            spawn_board_auto_reflect,
                        )
                    except Exception:
                        evaluate_auto_reflect_wake_gate = None  # type: ignore
                        spawn_board_auto_reflect = None  # type: ignore

                    if evaluate_auto_reflect_wake_gate and spawn_board_auto_reflect:
                        for b_row in b_rows:
                            board_slug = str(b_row["slug"] or "")
                            if not board_slug:
                                continue
                            gate_ok, _skip_reason = evaluate_auto_reflect_wake_gate(
                                cursor, board_slug, now
                            )
                            if not gate_ok:
                                continue
                            repo_for_task = _disp.resolve_task_repo_path(
                                cursor, board_slug, None
                            )
                            if spawn_board_auto_reflect(
                                board_slug,
                                db_path=db_path,
                                repo_path=repo_for_task,
                            ):
                                reflects_triggered += 1
                                _log.info(
                                    "Triggered background auto-reflect for board '%s'",
                                    board_slug,
                                )
                                break

                    # 4d. Wake-gated OpenWiki Sync (0 tokens, deterministic git check, at most 1 board per cycle)
                    try:
                        from dashboard.openwiki_service import (
                            evaluate_openwiki_wake_gate,
                            run_openwiki_sync_for_board,
                        )
                    except Exception:
                        evaluate_openwiki_wake_gate = None  # type: ignore
                        run_openwiki_sync_for_board = None  # type: ignore

                    if evaluate_openwiki_wake_gate and run_openwiki_sync_for_board:
                        for b_row in b_rows:
                            board_slug = str(b_row["slug"] or "")
                            if not board_slug:
                                continue
                            gate_ok, _skip_reason = evaluate_openwiki_wake_gate(
                                cursor, board_slug, now
                            )
                            if not gate_ok:
                                continue
                            repo_for_task = _disp.resolve_task_repo_path(
                                cursor, board_slug, None
                            )
                            if not repo_for_task:
                                continue
                            ow_res = run_openwiki_sync_for_board(
                                board_slug,
                                repo_path=repo_for_task,
                                db_path=db_path,
                                now=now,
                            )
                            if ow_res.get("skipped"):
                                continue
                            if ow_res.get("created"):
                                openwiki_triggered += 1
                                _log.info(
                                    "Triggered OpenWiki sync task for board '%s': %s",
                                    board_slug,
                                    ow_res.get("message", ""),
                                )
                            break

                    # 4e. Wake-gated Deterministic Overview Summary (0 LLM tokens, global)
                    try:
                        from dashboard.summary_service import (
                            create_session_analytics_task,
                            evaluate_board_session_analytics_wake_gate,
                            evaluate_overview_summary_wake_gate,
                            generate_overview_summary,
                        )
                    except Exception:
                        create_session_analytics_task = None  # type: ignore
                        evaluate_board_session_analytics_wake_gate = None  # type: ignore
                        evaluate_overview_summary_wake_gate = None  # type: ignore
                        generate_overview_summary = None  # type: ignore

                    if (
                        evaluate_overview_summary_wake_gate
                        and generate_overview_summary
                    ):
                        try:
                            ov_ok, _ov_reason = evaluate_overview_summary_wake_gate(
                                cursor, now
                            )
                            if ov_ok:
                                generate_overview_summary(
                                    conn, now=now, persist=True, record_run=True
                                )
                                _log.info(
                                    "Generated scheduled deterministic overview summary"
                                )
                        except Exception as ov_err:
                            _log.warning("Overview summary cron failed: %s", ov_err)

                    # Commit Step 4a-4e before Step 4f opens short-lived per-board task writes
                    conn.commit()

                    # 4f. Per-board Wake-gated AI Session Analytics (creates zf-orchestrator task per board)
                    if (
                        evaluate_board_session_analytics_wake_gate
                        and create_session_analytics_task
                    ):
                        for b_row in b_rows:
                            board_slug = str(b_row["slug"] or "")
                            if not board_slug:
                                continue
                            try:
                                sa_ok, _sa_reason = (
                                    evaluate_board_session_analytics_wake_gate(
                                        cursor, board_slug, now
                                    )
                                )
                                if not sa_ok:
                                    continue
                                sa_res = create_session_analytics_task(
                                    board_slug,
                                    db_path=db_path,
                                    now=now,
                                    manual=False,
                                    actor="cron",
                                )
                                if sa_res.get("created"):
                                    analytics_triggered += 1
                                    _log.info(
                                        "Triggered AI Session Analytics task for board '%s': %s",
                                        board_slug,
                                        sa_res.get("message", ""),
                                    )
                            except Exception as sa_err:
                                _log.warning(
                                    "Session analytics cron failed for board '%s': %s",
                                    board_slug,
                                    sa_err,
                                )

                    # 4g. Wake-gated Custom Crons (global and per-board; script, llm, or script-gated both)
                    conn.commit()
                    try:
                        from dashboard.custom_cron_service import (
                            evaluate_and_run_due_custom_crons,
                        )

                        custom_crons_triggered += evaluate_and_run_due_custom_crons(
                            now=now, db_path=db_path
                        )
                    except Exception as cc_err:
                        _log.warning("Custom cron evaluation failed: %s", cc_err)

                _record_watchdog_status(
                    db_path, int(time.time()), status="ok", cursor=cursor
                )
                conn.commit()

            cycle_summary = (
                f"{unblocked} unblocked, {promoted} promoted, {dispatched} dispatched, "
                f"{reaped} reaped, {prs_opened} PRs, {scans_triggered} scans, "
                f"{po_ideations_triggered} po_ideations, {reflects_triggered} reflects, "
                f"{openwiki_triggered} openwiki, {analytics_triggered} analytics, "
                f"{custom_crons_triggered} custom_crons"
            )
            # Rate-limited heartbeat: repeats of an identical outcome log at most
            # once per interval; any change logs immediately.
            log_step_state("dispatch_cycle", None, "done", cycle_summary)

            return {
                "ok": True,
                "unblocked": unblocked,
                "promoted": promoted,
                "dispatched": dispatched,
                "reaped": reaped,
                "prs_opened": prs_opened,
                "scans_triggered": scans_triggered,
                "po_ideations_triggered": po_ideations_triggered,
                "reflects_triggered": reflects_triggered,
                "openwiki_triggered": openwiki_triggered,
                "analytics_triggered": analytics_triggered,
                "custom_crons_triggered": custom_crons_triggered,
                "message": f"Dispatch cycle complete: {cycle_summary}.",
            }
        except Exception as e:
            _log.error("Error during dispatch cycle: %s", e)
            _record_watchdog_status(db_path, now, status="error", error=str(e))
            return {"ok": False, "error": str(e)}
        finally:
            if lock_fd is not None:
                try:
                    fcntl.flock(lock_fd, fcntl.LOCK_UN)
                except Exception:
                    pass
                try:
                    os.close(lock_fd)
                except Exception:
                    pass


_ZF_GITHUB_GIT_URL_RE = re.compile(
    r"^(?:git\+)?https?://(?:[^@/]+@)?github\.com/([^/]+)/([^/]+?)(?:\.git)?/?$"
)


def _zf_board_git_url(cursor: "sqlite3.Cursor | None", board_slug: str | None) -> str:
    """Best-effort board git_url used as owner/repo fallback for issue comments."""
    if not board_slug or cursor is None:
        return ""
    try:
        row = cursor.execute(
            "SELECT git_url FROM board_repositories WHERE board_slug = ? ORDER BY id ASC LIMIT 1",
            (board_slug,),
        ).fetchone()
        if row and row[0]:
            return str(row[0]).strip()
    except Exception:
        pass
    try:
        row = cursor.execute(
            "SELECT git_url FROM boards WHERE slug = ?", (board_slug,)
        ).fetchone()
        return str(row[0]).strip() if row and row[0] else ""
    except Exception:
        return ""


def _zf_board_owner_repo(
    cursor: "sqlite3.Cursor | None", board_slug: str | None
) -> str:
    """Extract 'owner/repo' from a board git_url, or '' if unparseable."""
    git_url = _zf_board_git_url(cursor, board_slug).strip()
    if not git_url:
        return ""
    match = _ZF_GITHUB_GIT_URL_RE.match(git_url)
    if match:
        return f"{match.group(1)}/{match.group(2)}"
    parts = git_url.rstrip("/").split("/")
    if len(parts) >= 2:
        return f"{parts[-2]}/{parts[-1]}"
    return ""


def _zf_issue_has_pr_marker(issue_id: str, target_repo: str, marker: str) -> bool:
    """Check existing issue comments for the task's dedup marker via `gh issue view`.

    A fetch failure returns False so the caller can still attempt posting (the
    post itself is guarded by its own try/except and stays non-fatal).
    """
    try:
        res = subprocess.run(
            [
                "gh",
                "issue",
                "view",
                issue_id,
                "--repo",
                target_repo,
                "--json",
                "comments",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if res.returncode != 0:
            return False
        comments = json.loads(res.stdout or "[]")
        if not isinstance(comments, list):
            return False
        return any(
            marker in ((c.get("body") or "") if isinstance(c, dict) else str(c or ""))
            for c in comments
        )
    except Exception as e:
        _log.debug(
            "Issue comment dedup check failed for %s#%s: %s", target_repo, issue_id, e
        )
        return False


def post_issue_pr_comment(
    task_id: str,
    ext_issue: dict[str, Any],
    pr_url: str,
    *,
    cursor: "sqlite3.Cursor | None" = None,
    board_slug: str | None = None,
) -> bool:
    """Post a single 'PR opened' status reply onto the source GitHub issue.

    Option B of the reply-on-issue decision: exactly one comment, posted only
    when a PR has just been opened successfully. Gated on
    ``external_issue.source == 'github'`` + a present issue id +
    ``has_ai_request`` (baked in at import time — no label re-fetch). Idempotent
    via the ``<!-- zf-task:<task_id> -->`` HTML marker: existing comments are
    checked through ``gh issue view --json comments`` and a posted comment is
    recorded by the caller in task metadata. Any failure is logged as a
    warning and never propagates.
    """
    marker = f"<!-- zf-task:{task_id} -->"
    issue_id = str(ext_issue.get("id") or "").strip()
    target_repo = str(ext_issue.get("repo_or_project") or "").strip()
    try:
        if ext_issue.get("source") != "github" or not issue_id:
            return False
        if not ext_issue.get("has_ai_request"):
            return False
        if not pr_url:
            return False
        if not target_repo:
            target_repo = _zf_board_owner_repo(cursor, board_slug)
        if not target_repo:
            _log.warning(
                "Cannot resolve owner/repo for issue PR comment on task %s; skipping.",
                task_id,
            )
            return False
        if _zf_issue_has_pr_marker(issue_id, target_repo, marker):
            _log.info(
                "Issue PR comment already posted for task %s (marker found on %s#%s); skipping.",
                task_id,
                target_repo,
                issue_id,
            )
            return True
        body = (
            f"🔀 **PR opened** — task `{task_id}` is now under review.\n\n"
            f"PR: {pr_url}\n\n"
            f"Fixes #{issue_id}\n\n"
            f"{marker}"
        )
        res = subprocess.run(
            [
                "gh",
                "issue",
                "comment",
                issue_id,
                "--repo",
                target_repo,
                "--body",
                body,
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if res.returncode == 0:
            _log.info(
                "Posted PR-opened comment on issue %s#%s for task %s: %s",
                target_repo,
                issue_id,
                task_id,
                pr_url,
            )
            return True
        _log.warning(
            "Failed to post issue PR comment for task %s on %s#%s (exit %s): %s",
            task_id,
            target_repo,
            issue_id,
            res.returncode,
            (res.stderr or res.stdout or "").strip(),
        )
        return False
    except Exception as e:
        _log.warning("Failed to post issue PR comment for task %s: %s", task_id, e)
        return False


def _poll_pr_and_route_review(
    conn: sqlite3.Connection,
    cursor: sqlite3.Cursor,
    row: sqlite3.Row,
    meta: dict[str, Any],
    workspace_path: str | None,
    repo_path: Path,
    board_slug: str | None,
    tenant: str | None,
    now: int,
) -> bool:
    """Poll the task's PR and route on its state and review verdicts.

    Returns True when the row is fully handled (the caller moves on); False
    means fall through to the packaging flow. Handles MERGED/CLOSED
    finalization, GitHub CONFLICTING -> builder conflict flow, and deterministic
    verdict routing (blocked_reason_type code or GitHub reviewDecision).
    """
    import dispatcher as _disp

    task_id = str(row["id"])
    title = row["title"]
    assignee = row["assignee"]
    base_now = now
    poll_mono = time.monotonic()
    try:
        res = subprocess.run(
            [
                "gh",
                "pr",
                "view",
                f"task/{task_id}",
                "--json",
                "reviewDecision,state,url,mergeable,headRefOid",
            ],
            capture_output=True,
            text=True,
            cwd=str(repo_path),
            timeout=10,
        )
        if res.returncode != 0 and row["pr_url"]:
            res = subprocess.run(
                [
                    "gh",
                    "pr",
                    "view",
                    row["pr_url"],
                    "--json",
                    "reviewDecision,state,url,mergeable,headRefOid",
                ],
                capture_output=True,
                text=True,
                cwd=str(repo_path),
                timeout=10,
            )
        now = _elapsed_now(base_now, poll_mono)
        if res.returncode != 0:
            log_step_state(
                "pr_poll",
                task_id,
                "skip",
                f"gh pr view failed (rc={res.returncode}); falling through to packaging",
            )
            return False
        pr_data = json.loads(res.stdout)
        pr_state = pr_data.get("state")
        decision = pr_data.get("reviewDecision")
        mergeable = pr_data.get("mergeable")
        current_pr_url = pr_data.get("url") or row["pr_url"] or ""

        if pr_state == "MERGED":
            log_step_state(
                "pr_poll", task_id, "merged", f"{current_pr_url} merged; completing"
            )
            _disp.stop_task_worker(task_id, cursor)
            _disp._remove_worktree(workspace_path, repo_path)
            _disp._delete_remote_branch(task_id, repo_path)
            now = _elapsed_now(base_now, poll_mono)
            meta = _disp._mark_task_session_ended(
                meta, now, "finished", task_id=task_id
            )
            meta.pop("worker_pid", None)
            meta.pop("session_id", None)
            meta.pop("started_at", None)
            meta.pop("blocked_reason", None)
            meta.pop("blocked_reason_type", None)
            cursor.execute(
                "UPDATE tasks SET status = 'done', metadata = ?, workspace_path = NULL, updated_at = ? WHERE id = ?",
                (
                    json.dumps(meta),
                    now,
                    task_id,
                ),
            )
            cursor.execute(
                "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'merged', 'PR merged by human, task completed', ?)",
                (task_id, now),
            )
            if board_slug:
                try:
                    desc_text = (
                        row["description"]
                        if ("description" in row.keys() and row["description"])
                        else ""
                    )
                    title_text = (
                        row["title"] if ("title" in row.keys() and row["title"]) else ""
                    )
                    task_text = f"{title_text}\n{desc_text}".strip()
                    if task_text:
                        try:
                            from ..dashboard.plugin_api import (
                                extract_and_record_memory,
                            )
                        except (ImportError, ValueError):
                            from dashboard.plugin_api import (
                                extract_and_record_memory,
                            )
                        extract_and_record_memory(
                            conn,
                            board_slug=board_slug,
                            text=task_text,
                            task_id=task_id,
                            author="task-done",
                        )
                except Exception as e:
                    _log.debug(
                        "Auto-record memory on PR merge failed for task %s: %s",
                        task_id,
                        e,
                    )
            return True
        elif pr_state == "CLOSED":
            log_step_state(
                "pr_poll", task_id, "closed", f"{current_pr_url} closed; archiving"
            )
            _disp.stop_task_worker(task_id, cursor)
            _disp._remove_worktree(workspace_path, repo_path)
            _disp._delete_remote_branch(task_id, repo_path)
            now = _elapsed_now(base_now, poll_mono)
            meta = _disp._mark_task_session_ended(
                meta, now, "finished", task_id=task_id
            )
            meta.pop("worker_pid", None)
            meta.pop("session_id", None)
            meta.pop("started_at", None)
            meta.pop("blocked_reason", None)
            meta.pop("blocked_reason_type", None)
            cursor.execute(
                "UPDATE tasks SET status = 'done', metadata = ?, workspace_path = NULL, updated_at = ? WHERE id = ?",
                (
                    json.dumps(meta),
                    now,
                    task_id,
                ),
            )
            cursor.execute(
                "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'closed', 'PR closed on GitHub, task archived', ?)",
                (task_id, now),
            )
            return True

        if meta.get("permanently_blocked") or (
            row["status"] in ("running", "todo") and not meta.get("awaiting_pr")
        ):
            log_step_state(
                "pr_poll",
                task_id,
                "skip",
                f"worker in flight (status={row['status']}, awaiting_pr={bool(meta.get('awaiting_pr'))}, permanently_blocked={bool(meta.get('permanently_blocked'))})",
            )
            return True

        if mergeable == "CONFLICTING" and row["status"] in ("blocked", "done"):
            # PR is conflicted on GitHub: route to
            # the builder's conflict flow (bounded
            # by ZEROFACTORY_MAX_CONFLICT_RETRIES).
            task_meta = {}
            try:
                cursor.execute(
                    "SELECT metadata FROM tasks WHERE id = ?",
                    (task_id,),
                )
                m_res = cursor.fetchone()
                if m_res and m_res[0]:
                    task_meta = json.loads(m_res[0])
            except Exception:
                pass
            max_conflict_retries = int(
                os.environ.get(
                    "ZEROFACTORY_MAX_CONFLICT_RETRIES",
                    "3",
                )
            )
            if int(task_meta.get("conflict_retries", 0)) > max_conflict_retries:
                _log.debug(
                    "Task %s is blocked and already exceeded conflict retries (%d > %d); skipping PR conflict handling",
                    task_id,
                    int(task_meta.get("conflict_retries", 0)),
                    max_conflict_retries,
                )
            else:
                # Mark any already-posted PR review comments as processed before
                # routing to conflict resolution so a pre-conflict "changes
                # requested — merge conflict" review cannot be replayed after
                # the conflict is resolved and the next review round approves.
                try:
                    pre_conflict_reviewers = _resolve_additional_reviewer_usernames(
                        cursor, row, board_slug
                    )
                    pre_conflict_comments = _disp.fetch_pr_review_comments(
                        repo_path=repo_path,
                        pr_url=current_pr_url,
                        task_id=task_id,
                        pr_data=pr_data,
                        additional_reviewer_usernames=pre_conflict_reviewers,
                    )
                    if pre_conflict_comments:
                        seen_ids = set(
                            task_meta.get("processed_review_comment_ids", [])
                        )
                        before_len = len(seen_ids)
                        for c in pre_conflict_comments:
                            if c.get("comment_id"):
                                seen_ids.add(c["comment_id"])
                        if len(seen_ids) != before_len:
                            task_meta["processed_review_comment_ids"] = list(seen_ids)
                            cursor.execute(
                                "UPDATE tasks SET metadata = ? WHERE id = ?",
                                (json.dumps(task_meta), task_id),
                            )
                except Exception as _cmt_err:
                    _log.debug(
                        "Failed to snapshot pre-conflict review comments for %s: %s",
                        task_id,
                        _cmt_err,
                    )
                now = _elapsed_now(base_now, poll_mono)
                _disp._handle_pr_conflict_from_github(
                    cursor,
                    task_id,
                    workspace_path,
                    repo_path,
                    tenant,
                    board_slug,
                    now,
                )
            return True

        if assignee not in ("zf-reviewer", "human") and (
            row["status"] in ("done", "blocked") or meta.get("awaiting_pr")
        ):
            log_step_state(
                "pr_poll",
                task_id,
                "skip",
                f"assignee={assignee} owns task (status={row['status']}, awaiting_pr={bool(meta.get('awaiting_pr'))}); verdict routing deferred",
            )
            return False

        task_meta = {}
        try:
            cursor.execute(
                "SELECT metadata FROM tasks WHERE id = ?",
                (task_id,),
            )
            m_res = cursor.fetchone()
            if m_res and m_res[0]:
                task_meta = json.loads(m_res[0])
        except Exception:
            pass

        processed_cmt_ids = set(task_meta.get("processed_review_comment_ids", []))
        additional_reviewer_usernames = _resolve_additional_reviewer_usernames(
            cursor, row, board_slug
        )
        all_pr_comments = _disp.fetch_pr_review_comments(
            repo_path=repo_path,
            pr_url=current_pr_url,
            task_id=task_id,
            pr_data=pr_data,
            additional_reviewer_usernames=additional_reviewer_usernames,
        )
        new_pr_comments = [
            c for c in all_pr_comments if c["comment_id"] not in processed_cmt_ids
        ]

        # PR author lives in metadata (set at
        # packaging); titles carry no state.
        builder_author = normalize_assignee(
            task_meta.get("packaged_by") or "zf-builder"
        )

        actionable_comments = [
            c
            for c in new_pr_comments
            if _disp.is_actionable_review_comment(c, builder_assignee=builder_author)
        ]

        # Verdict routing is deterministic: GitHub
        # reviewDecision (human reviewers) or the
        # reviewer's canonical blocked_reason_type
        # code (`block --reason <code>`). Comments
        # are forwarded as content only; a reviewer
        # that crashes before signaling self-heals
        # via the worker retry budget.
        blocked_type = str(task_meta.get("blocked_reason_type") or "human-gate")

        # Defense in depth: if the AI reviewer explicitly signaled `approved`
        # and posted a newer `[AI:...]` approval comment, ignore any strictly
        # older `[AI:...]` comment (e.g. a stale pre-conflict review comment
        # that survived a transient fetch failure). Human comments are never
        # suppressed.
        if (
            blocked_type == "approved"
            and decision != "CHANGES_REQUESTED"
            and actionable_comments
        ):
            ai_approval_times = [
                str(c.get("created_at") or "")
                for c in new_pr_comments
                if str(c.get("body") or "").strip().startswith("[AI:")
                and _disp.is_reviewer_approval_comment(
                    c.get("body") or "", c.get("state")
                )
                and str(c.get("created_at") or "")
            ]
            if ai_approval_times:
                latest_ai_approval_ts = max(ai_approval_times)
                actionable_comments = [
                    c
                    for c in actionable_comments
                    if not (
                        str(c.get("body") or "").strip().startswith("[AI:")
                        and str(c.get("created_at") or "")
                        and str(c.get("created_at") or "") < latest_ai_approval_ts
                    )
                ]

        has_actionable_feedback = (
            decision == "CHANGES_REQUESTED"
            or blocked_type == "changes-requested"
            or bool(actionable_comments)
        )
        is_approved = (
            decision == "APPROVED" or blocked_type == "approved"
        ) and not has_actionable_feedback

        if has_actionable_feedback and row["status"] in ("blocked", "todo"):
            if (
                bool(task_meta.get("review_cap_reached"))
                and row["status"] == "blocked"
                and (row["assignee"] or "") == "human"
                and not new_pr_comments
            ):
                return False

            for c in new_pr_comments:
                cmt_body = _disp.format_task_comment_body(c)
                cursor.execute(
                    "INSERT INTO task_comments (task_id, author, body, created_at) VALUES (?, ?, ?, ?)",
                    (
                        task_id,
                        c["author"],
                        cmt_body,
                        now,
                    ),
                )
                cursor.execute(
                    "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, ?, 'review_comment', ?, ?)",
                    (
                        task_id,
                        c["author"],
                        f"PR review comment on {c.get('path') or 'PR'}: {c['body'][:80]}",
                        now,
                    ),
                )
                processed_cmt_ids.add(c["comment_id"])

                if board_slug and c.get("body"):
                    try:
                        try:
                            from ..dashboard.plugin_api import (
                                extract_and_record_memory,
                                record_rejection_memory,
                            )
                        except (ImportError, ValueError):
                            from dashboard.plugin_api import (
                                extract_and_record_memory,
                                record_rejection_memory,
                            )
                        body_str = str(c["body"]).strip()
                        is_human_changes_req = str(
                            c.get("state") or ""
                        ).upper() == "CHANGES_REQUESTED" and not body_str.startswith(
                            "[AI:"
                        )
                        if is_human_changes_req:
                            record_rejection_memory(
                                conn,
                                board_slug=board_slug,
                                feedback=body_str,
                                task_id=task_id,
                                task_title=title,
                                author=c.get("author") or "human",
                            )
                        else:
                            extract_and_record_memory(
                                conn,
                                board_slug=board_slug,
                                text=body_str,
                                task_id=task_id,
                                author=c.get("author") or "zf-reviewer",
                            )
                    except Exception as _mem_e:
                        _log.debug(
                            "Auto-record memory from review comment failed: %s",
                            _mem_e,
                        )

            task_meta["processed_review_comment_ids"] = list(processed_cmt_ids)

            head_commit_sha = (pr_data.get("headRefOid") or "").strip()
            if not head_commit_sha and repo_path:
                try:
                    rev_res = subprocess.run(
                        [
                            "git",
                            "rev-parse",
                            f"origin/task/{task_id}",
                        ],
                        cwd=str(repo_path),
                        capture_output=True,
                        text=True,
                        timeout=5,
                    )
                    if rev_res.returncode == 0:
                        head_commit_sha = rev_res.stdout.strip()
                except Exception:
                    pass

            review_round = (
                int(
                    task_meta.get(
                        "review_round", task_meta.get("commit_review_count", 0)
                    )
                )
                + 1
            )
            if head_commit_sha:
                task_meta["last_reviewed_commit"] = head_commit_sha

            task_meta["review_round"] = review_round
            task_meta["commit_review_count"] = review_round

            max_review_rounds = resolve_max_review_rounds(
                get_board_quality_mode(cursor, board_slug)
            )

            _disp.stop_task_worker(task_id, cursor)
            _disp._remove_worktree(workspace_path, repo_path)
            now = _elapsed_now(base_now, poll_mono)
            task_meta = _disp._mark_task_session_ended(
                task_meta, now, "finished", task_id=task_id
            )
            task_meta.pop("worker_pid", None)
            task_meta.pop("session_id", None)
            task_meta.pop("started_at", None)

            if review_round >= max_review_rounds:
                commit_tag = (
                    f" on commit {head_commit_sha[:7]}" if head_commit_sha else ""
                )
                task_meta["blocked_reason"] = (
                    f"Review cap reached ({max_review_rounds} rounds{commit_tag}); escalating to human review."
                )
                task_meta["blocked_reason_type"] = "human-gate"
                task_meta["review_cap_reached"] = True
                cursor.execute(
                    "UPDATE tasks SET assignee = 'human', status = 'blocked', metadata = ?, workspace_path = NULL, updated_at = ? WHERE id = ?",
                    (
                        json.dumps(task_meta),
                        now,
                        task_id,
                    ),
                )
                cursor.execute(
                    "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'review_cap_reached', ?, ?)",
                    (
                        task_id,
                        f"Review cap reached ({max_review_rounds} review rounds on PR); escalating to human review and merge decision",
                        now,
                    ),
                )
                return True

            task_meta.pop("blocked_reason", None)
            task_meta.pop("blocked_reason_type", None)
            cursor.execute(
                "UPDATE tasks SET assignee = ?, status = 'todo', metadata = ?, updated_at = ? WHERE id = ?",
                (
                    builder_author,
                    json.dumps(task_meta),
                    now,
                    task_id,
                ),
            )
            repo_alias = (
                str(row["repo_alias"]).strip()
                if ("repo_alias" in row.keys() and row["repo_alias"])
                else None
            )
            _disp.setup_worktree(
                cursor,
                task_id,
                builder_author,
                tenant,
                board_slug=board_slug,
                repo_alias=repo_alias,
            )
            reason_text = (
                f"Review feedback received (Round {review_round}/{max_review_rounds}, {len(actionable_comments)} actionable comment(s)), routed back to {builder_author}"
                if actionable_comments
                else f"Changes requested by reviewer (Round {review_round}/{max_review_rounds}), routed back to {builder_author}"
            )
            cursor.execute(
                "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'changes_requested', ?, ?)",
                (task_id, reason_text, now),
            )
            return True
        elif not is_approved and new_pr_comments:
            for c in new_pr_comments:
                cmt_body = _disp.format_task_comment_body(c)
                cursor.execute(
                    "INSERT INTO task_comments (task_id, author, body, created_at) VALUES (?, ?, ?, ?)",
                    (
                        task_id,
                        c["author"],
                        cmt_body,
                        now,
                    ),
                )
                processed_cmt_ids.add(c["comment_id"])
            task_meta["processed_review_comment_ids"] = list(processed_cmt_ids)
            cursor.execute(
                "UPDATE tasks SET metadata = ?, updated_at = ? WHERE id = ?",
                (
                    json.dumps(task_meta),
                    now,
                    task_id,
                ),
            )
        elif is_approved and row["status"] in (
            "blocked",
            "todo",
            "running",
        ):
            for c in new_pr_comments:
                cmt_body = _disp.format_task_comment_body(c)
                cursor.execute(
                    "INSERT INTO task_comments (task_id, author, body, created_at) VALUES (?, ?, ?, ?)",
                    (
                        task_id,
                        c["author"],
                        cmt_body,
                        now,
                    ),
                )
                cursor.execute(
                    "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, ?, 'review_comment', ?, ?)",
                    (
                        task_id,
                        c["author"],
                        f"PR review comment on {c.get('path') or 'PR'}: {c['body'][:80]}",
                        now,
                    ),
                )
                processed_cmt_ids.add(c["comment_id"])

            task_meta["processed_review_comment_ids"] = list(processed_cmt_ids)

            # Check if Auto-Merge is enabled for this task
            board_dict = {}
            if board_slug:
                try:
                    cursor.execute(
                        "SELECT automerge FROM boards WHERE slug = ?",
                        (board_slug,),
                    )
                    board_row = cursor.fetchone()
                    if board_row:
                        try:
                            board_dict = {"automerge": board_row["automerge"]}
                        except (IndexError, KeyError):
                            board_dict = {"automerge": board_row[0]}
                except Exception:
                    board_dict = {}

            tags_val = []
            try:
                if "tags" in row.keys() and row["tags"]:
                    tags_val = row["tags"]
                elif "id" in row.keys() and row["id"]:
                    cursor.execute("SELECT tags FROM tasks WHERE id = ?", (row["id"],))
                    _tr = cursor.fetchone()
                    if _tr and _tr[0]:
                        tags_val = _tr[0]
            except Exception:
                tags_val = []

            task_dict = {"tags": tags_val, "metadata": task_meta}
            automerge_active = _disp.is_task_automerge_enabled(task_dict, board_dict)

            if automerge_active:
                _merge_skip_ci = _disp.get_board_skip_ci_commits(cursor, board_slug)
                merged, merge_msg = (
                    _disp.attempt_pr_automerge(current_pr_url, repo_path, skip_ci=True)
                    if _merge_skip_ci
                    else _disp.attempt_pr_automerge(current_pr_url, repo_path)
                )
                now = _elapsed_now(base_now, poll_mono)
                if merged:
                    log_step_state(
                        "pr_poll",
                        task_id,
                        "automerged",
                        f"{current_pr_url} auto-merged ({merge_msg})",
                    )
                    _disp.stop_task_worker(task_id, cursor)
                    _disp._remove_worktree(workspace_path, repo_path)
                    _disp._delete_remote_branch(task_id, repo_path)
                    task_meta = _disp._mark_task_session_ended(
                        task_meta, now, "finished", task_id=task_id
                    )
                    task_meta.pop("worker_pid", None)
                    task_meta.pop("session_id", None)
                    task_meta.pop("started_at", None)
                    task_meta.pop("blocked_reason", None)
                    task_meta.pop("blocked_reason_type", None)
                    cursor.execute(
                        "UPDATE tasks SET status = 'done', metadata = ?, workspace_path = NULL, updated_at = ? WHERE id = ?",
                        (
                            json.dumps(task_meta),
                            now,
                            task_id,
                        ),
                    )
                    cursor.execute(
                        "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'automerged', ?, ?)",
                        (
                            task_id,
                            f"PR automatically merged via Auto-Merge mode ({merge_msg})",
                            now,
                        ),
                    )
                    return True
                else:
                    log_step_state(
                        "pr_poll",
                        task_id,
                        "automerge_failed",
                        f"Auto-merge failed: {merge_msg}; parking for human",
                    )
                    task_meta["blocked_reason"] = (
                        f"Reviewer approved; auto-merge failed ({merge_msg[:80]}); awaiting human merge"
                    )
                    task_meta["blocked_reason_type"] = "approved"

                    _disp.stop_task_worker(task_id, cursor)
                    _disp._remove_worktree(workspace_path, repo_path)
                    task_meta = _disp._mark_task_session_ended(
                        task_meta, now, "finished", task_id=task_id
                    )
                    task_meta.pop("worker_pid", None)
                    task_meta.pop("session_id", None)
                    task_meta.pop("started_at", None)
                    cursor.execute(
                        "UPDATE tasks SET assignee = 'human', status = 'blocked', metadata = ?, workspace_path = NULL, updated_at = ? WHERE id = ?",
                        (
                            json.dumps(task_meta),
                            now,
                            task_id,
                        ),
                    )
                    cursor.execute(
                        "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'approved', ?, ?)",
                        (
                            task_id,
                            f"Reviewer approved PR; auto-merge failed ({merge_msg[:100]}); task assigned to human awaiting merge",
                            now,
                        ),
                    )
                    return True

            already_parked = (
                row["status"] == "blocked"
                and assignee == "human"
                and str(task_meta.get("blocked_reason_type") or "") == "approved"
            )
            if already_parked:
                # Idempotent park gate: the task already sits at the
                # approved-for-human-merge gate. Re-running the park side effects
                # every cycle stamped one `approved` activity row per pass (450x
                # on zf-hdz-4dc03cee) and re-ran worker/worktree teardown every
                # 30s. Only newly-arrived comments are worth persisting here.
                if new_pr_comments:
                    cursor.execute(
                        "UPDATE tasks SET metadata = ?, updated_at = ? WHERE id = ?",
                        (json.dumps(task_meta), now, task_id),
                    )
                log_step_state(
                    "pr_poll",
                    task_id,
                    "already_parked",
                    f"approved awaiting human merge; new_comments={len(new_pr_comments)}",
                )
                return True

            task_meta["blocked_reason"] = "Reviewer approved; awaiting human merge"
            task_meta["blocked_reason_type"] = "approved"

            _disp.stop_task_worker(task_id, cursor)
            _disp._remove_worktree(workspace_path, repo_path)
            now = _elapsed_now(base_now, poll_mono)
            task_meta = _disp._mark_task_session_ended(
                task_meta, now, "finished", task_id=task_id
            )
            task_meta.pop("worker_pid", None)
            task_meta.pop("session_id", None)
            task_meta.pop("started_at", None)
            # Awaiting-human-merge state lives in
            # assignee/status only (assignee=human
            # + blocked); titles carry no state.
            cursor.execute(
                "UPDATE tasks SET assignee = 'human', status = 'blocked', metadata = ?, workspace_path = NULL, updated_at = ? WHERE id = ?",
                (
                    json.dumps(task_meta),
                    now,
                    task_id,
                ),
            )
            cursor.execute(
                "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'approved', 'Reviewer approved PR; task assigned to human awaiting merge', ?)",
                (task_id, now),
            )
            log_step_state(
                "pr_poll",
                task_id,
                "approved",
                f"verdict=APPROVED blocked_type={blocked_type}; parked for human merge",
            )
            return True
        log_step_state(
            "pr_poll",
            task_id,
            "no_verdict",
            f"state={pr_state} decision={decision or '-'} blocked_type={blocked_type} new_comments={len(new_pr_comments)}; no routing action",
        )
        return False
    except Exception as e:
        log_step_state("pr_poll", task_id, "error", str(e))
        _log.info("Reviewer PR check skipped for task %s: %s", task_id, e)
        return False


def _handle_packaging_failure(
    cursor: sqlite3.Cursor,
    conn: sqlite3.Connection,
    task_id: str,
    err_msg: str,
    now: int,
    meta: dict[str, Any],
) -> None:
    max_retries = 3
    retries = int(meta.get("packaging_retries", 0)) + 1
    meta["packaging_retries"] = retries
    meta["last_packaging_error"] = err_msg[:2500]

    if retries >= max_retries:
        meta["blocked_reason"] = (
            f"PR packaging failed after {retries} attempts: {err_msg[:300]}"
        )
        meta["blocked_reason_type"] = "stuck"
        meta["permanently_blocked"] = True
        meta.pop("awaiting_pr", None)
        cursor.execute(
            "UPDATE tasks SET assignee = 'human', status = 'blocked', metadata = ?, updated_at = ? WHERE id = ?",
            (json.dumps(meta), now, task_id),
        )
        cursor.execute(
            "INSERT INTO task_comments (task_id, author, body, created_at) VALUES (?, 'dispatcher', ?, ?)",
            (
                task_id,
                f"🚨 **PR Packaging Failed**: git/gh command failed after {retries} attempts:\n\n```\n{err_msg[:1000]}\n```\nMoved task to **blocked** for operator intervention.",
                now,
            ),
        )
        cursor.execute(
            "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'packaging_failed', ?, ?)",
            (
                task_id,
                f"PR packaging failed after {retries} attempts: {err_msg[:200]}",
                now,
            ),
        )
    else:
        cursor.execute(
            "UPDATE tasks SET metadata = ?, updated_at = ? WHERE id = ?",
            (json.dumps(meta), now, task_id),
        )
    try:
        conn.commit()
    except Exception:
        pass


def _package_and_open_pr(
    conn: sqlite3.Connection,
    cursor: sqlite3.Cursor,
    row: sqlite3.Row,
    meta: dict[str, Any],
    workspace_path: str | None,
    repo_path: Path,
    board_slug: str | None,
    tenant: str | None,
    now: int,
) -> bool:
    """Deterministic packaging: precommit -> commit -> merge -> push -> PR.

    Returns True when a PR was opened/synced and the task was routed to the
    reviewer. On failure the task is left in place and the next cycle retries
    idempotently. "No commits between" completes the task as done.
    """
    import dispatcher as _disp

    task_id = str(row["id"])
    title = row["title"]
    assignee = row["assignee"]
    had_conflict = False
    base_now = now
    pkg_mono = time.monotonic()
    steps = StepTracker(task_id)
    try:
        steps.start("package.precheck", f"worktree={workspace_path}")
        _disp.clean_stale_git_locks(Path(workspace_path))
        git_dir = _disp.get_git_dir(Path(workspace_path))
        is_merging = bool(git_dir and (git_dir / "MERGE_HEAD").exists())
        # Conflict history lives in metadata
        # (conflict_retries set by the conflict handlers);
        # titles carry no state.
        had_conflict = bool(
            is_merging or int((meta or {}).get("conflict_retries") or 0) > 0
        )

        unmerged_files = _disp.get_unmerged_status_files(Path(workspace_path))
        if is_merging or unmerged_files:
            files_to_scan = (
                unmerged_files
                if unmerged_files
                else _disp.get_modified_status_files(Path(workspace_path))
            )
            markers = _disp.check_files_for_conflict_markers(
                Path(workspace_path), files_to_scan
            )
            if markers:
                _log.warning(
                    "Task %s has unresolved conflict markers in worktree: %s",
                    task_id,
                    markers,
                )
                steps.end("fail", f"unresolved conflict markers: {markers}")
                _disp._handle_local_merge_conflict(
                    cursor,
                    task_id,
                    markers,
                    now,
                )
                return False
            try:
                subprocess.run(
                    ["git", "add", "."],
                    check=True,
                    cwd=workspace_path,
                    capture_output=True,
                    timeout=60,
                )
            except Exception as e:
                _log.warning(
                    "Task %s failed to stage resolved conflict files: %s", task_id, e
                )

        _initial_verified, initial_conflicts, _initial_err = (
            _disp.check_unresolved_conflicts_safe(Path(workspace_path))
        )
        if not _initial_verified:
            _log.warning(
                "Task %s worktree conflict state unverifiable; leaving blocked: %s",
                task_id,
                _initial_err,
            )
            steps.end("fail", f"conflict state unverifiable: {_initial_err}")
            meta["blocked_reason"] = (
                f"Worktree conflict state unverifiable; manual resolution required: {_initial_err}"
            )
            meta["blocked_reason_type"] = "stuck"
            cursor.execute(
                "UPDATE tasks SET assignee = 'human', status = 'blocked', metadata = ?, updated_at = ? WHERE id = ?",
                (json.dumps(meta), now, task_id),
            )
            cursor.execute(
                "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'conflict_unverifiable', ?, ?)",
                (
                    task_id,
                    f"Worktree conflict state could not be verified; left in blocked state (fail-closed): {_initial_err}",
                    now,
                ),
            )
            conn.commit()
            return False
        if initial_conflicts:
            _log.warning(
                "Task %s has unresolved conflicts in worktree: %s",
                task_id,
                initial_conflicts,
            )
            steps.end("fail", f"unresolved conflicts: {initial_conflicts}")
            _disp._handle_local_merge_conflict(
                cursor,
                task_id,
                initial_conflicts,
                now,
            )
            return False

        # Deterministic Precommit check
        steps.start("package.precommit")
        precommit_ok, precommit_out, precommit_code = _disp.run_deterministic_precommit(
            Path(workspace_path),
            conn_or_cursor=cursor,
        )
        now = _elapsed_now(base_now, pkg_mono)
        if not precommit_ok:
            _log.warning(
                "Task %s deterministic precommit check failed (code %s): %s",
                task_id,
                precommit_code,
                precommit_out,
            )
            steps.end("fail", f"precommit exit={precommit_code}")
            _disp._handle_precommit_failure(
                cursor,
                task_id,
                workspace_path,
                precommit_out,
                now,
                code=precommit_code,
            )
            conn.commit()
            return False

        target_branch = ""
        repo_alias = str(dict(row).get("repo_alias") or "").strip()
        if board_slug:
            try:
                if repo_alias:
                    cursor.execute(
                        "SELECT target_branch FROM board_repositories WHERE board_slug = ? AND repo_alias = ?",
                        (board_slug, repo_alias),
                    )
                    br_row = cursor.fetchone()
                    if br_row and br_row[0]:
                        target_branch = str(br_row[0]).strip()
                if not target_branch:
                    cursor.execute(
                        "SELECT target_branch FROM board_repositories WHERE board_slug = ? ORDER BY id ASC LIMIT 1",
                        (board_slug,),
                    )
                    br_row = cursor.fetchone()
                    if br_row and br_row[0]:
                        target_branch = str(br_row[0]).strip()
                if not target_branch:
                    cursor.execute(
                        "SELECT target_branch FROM boards WHERE slug = ?", (board_slug,)
                    )
                    b_row = cursor.fetchone()
                    if b_row and b_row[0]:
                        target_branch = str(b_row[0]).strip()
            except Exception:
                pass

        # Deterministic Anti-Slop Gate (0 LLM tokens)
        steps.start("package.slop_gate")
        row_dict = dict(row)
        spec_text = str(
            (meta or {}).get("specification") or row_dict.get("description") or ""
        )
        skip_untested = bool(
            (meta or {}).get("skip_untested_check")
            or (meta or {}).get("source") == "setup"
        )
        slop_ok, slop_out, slop_code = _disp.run_deterministic_slop_gate(
            Path(workspace_path),
            target_branch=target_branch or None,
            spec_text=spec_text,
            skip_untested_check=skip_untested,
        )
        if not slop_ok:
            _log.warning(
                "Task %s deterministic slop gate failed (code %s): %s",
                task_id,
                slop_code,
                slop_out,
            )
            steps.end("fail", f"slop_gate exit={slop_code}")
            _disp._handle_precommit_failure(
                cursor,
                task_id,
                workspace_path,
                slop_out,
                now,
                code=slop_code,
            )
            conn.commit()
            return False

        if meta and ("precommit_retries" in meta or "last_precommit_error" in meta):
            meta.pop("precommit_retries", None)
            meta.pop("last_precommit_error", None)
            cursor.execute(
                "UPDATE tasks SET metadata = ?, updated_at = ? WHERE id = ?",
                (json.dumps(meta), now, task_id),
            )
            conn.commit()

        steps.start("package.commit")
        skip_ci = _disp.get_board_skip_ci_commits(cursor, board_slug)
        subject, commit_body = _disp.format_conventional_message(title, task_id)
        status_res = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=workspace_path,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if status_res.stdout.strip() or is_merging:
            subprocess.run(
                ["git", "add", "."],
                check=True,
                cwd=workspace_path,
                capture_output=True,
                timeout=60,
            )
            commit_cmd = ["git", "commit", "--no-verify"]
            if is_merging:
                merge_commit_body = f"Task: {task_id}\n\n{title}"
                if skip_ci and "[skip ci]" not in merge_commit_body.lower():
                    merge_commit_body = f"{merge_commit_body}\n\n[skip ci]"
                commit_cmd.extend(
                    [
                        "-m",
                        "fix(merge): resolve merge conflicts with main",
                        "-m",
                        merge_commit_body,
                    ]
                )
            else:
                if (
                    skip_ci
                    and "[skip ci]" not in subject.lower()
                    and "[skip ci]" not in commit_body.lower()
                ):
                    commit_body = (
                        f"{commit_body}\n\n[skip ci]" if commit_body else "[skip ci]"
                    )
                commit_cmd.extend(["-m", subject, "-m", commit_body])
            subprocess.run(
                commit_cmd,
                check=True,
                cwd=workspace_path,
                capture_output=True,
                text=True,
                timeout=60,
            )

        steps.start("package.merge", f"target={target_branch or 'default'}")
        merged_ok, conflict_files, merge_err = (
            _disp.pull_and_merge_main(
                Path(workspace_path),
                repo_path,
                default_branch=target_branch or None,
                skip_ci=True,
            )
            if skip_ci
            else _disp.pull_and_merge_main(
                Path(workspace_path), repo_path, default_branch=target_branch or None
            )
        )
        if not merged_ok:
            _log.warning(
                "Task %s merge conflict with main detected: %s (%s)",
                task_id,
                conflict_files,
                merge_err,
            )
            steps.end("fail", merge_err)
            _disp._handle_local_merge_conflict(
                cursor,
                task_id,
                conflict_files,
                now,
            )
            return False

        _leftover_verified, leftover_conflicts, _leftover_err = (
            _disp.check_unresolved_conflicts_safe(Path(workspace_path))
        )
        if not _leftover_verified:
            _log.warning(
                "Task %s post-merge conflict state unverifiable; not pushing: %s",
                task_id,
                _leftover_err,
            )
            steps.end(
                "fail", f"post-merge conflict state unverifiable: {_leftover_err}"
            )
            meta["blocked_reason"] = (
                f"Post-merge conflict state unverifiable; manual resolution required: {_leftover_err}"
            )
            meta["blocked_reason_type"] = "stuck"
            cursor.execute(
                "UPDATE tasks SET assignee = 'human', status = 'blocked', metadata = ?, updated_at = ? WHERE id = ?",
                (json.dumps(meta), now, task_id),
            )
            cursor.execute(
                "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'conflict_unverifiable', ?, ?)",
                (
                    task_id,
                    f"Post-merge conflict state could not be verified; not pushing (fail-closed): {_leftover_err}",
                    now,
                ),
            )
            conn.commit()
            return False
        if leftover_conflicts:
            steps.end("fail", f"leftover conflict markers: {leftover_conflicts}")
            _disp._handle_local_merge_conflict(
                cursor,
                task_id,
                leftover_conflicts,
                now,
            )
            return False

        steps.start("package.push")
        push_cmd = ["git", "push", "-u", "origin", f"task/{task_id}"]
        push_res = subprocess.run(
            push_cmd,
            cwd=workspace_path,
            capture_output=True,
            text=True,
            timeout=180,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
        if push_res.returncode != 0:
            push_err = (push_res.stderr or "").strip()
            # If rejected because GitHub OAuth token lacks workflow scope,
            # attempt fallback to SSH if the remote is an HTTPS GitHub URL.
            if (
                "without `workflow` scope" in push_err
                or "without workflow scope" in push_err
            ) and "github.com" in push_err:
                try:
                    rem_proc = subprocess.run(
                        ["git", "remote", "get-url", "origin"],
                        cwd=workspace_path,
                        capture_output=True,
                        text=True,
                    )
                    origin_url = (rem_proc.stdout or "").strip()
                    if origin_url.startswith("https://github.com/"):
                        path_part = origin_url[len("https://github.com/") :]
                        if not path_part.endswith(".git"):
                            path_part += ".git"
                        ssh_url = f"git@github.com:{path_part}"
                        _log.info(
                            "Task %s: HTTPS push rejected for workflow scope; attempting SSH fallback (%s)",
                            task_id,
                            ssh_url,
                        )
                        push_ssh = subprocess.run(
                            ["git", "push", "-u", ssh_url, f"task/{task_id}"],
                            cwd=workspace_path,
                            capture_output=True,
                            text=True,
                            timeout=180,
                            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
                        )
                        if push_ssh.returncode == 0:
                            subprocess.run(
                                ["git", "remote", "set-url", "origin", ssh_url],
                                cwd=workspace_path,
                                capture_output=True,
                            )
                            try:
                                r_alias = (
                                    str(row["repo_alias"]).strip()
                                    if (
                                        "repo_alias" in row.keys() and row["repo_alias"]
                                    )
                                    else None
                                )
                                if board_slug and r_alias:
                                    cursor.execute(
                                        "UPDATE board_repositories SET git_url = ? WHERE board_slug = ? AND repo_alias = ?",
                                        (ssh_url, board_slug, r_alias),
                                    )
                                elif board_slug:
                                    cursor.execute(
                                        "UPDATE board_repositories SET git_url = ? WHERE board_slug = ? AND git_url = ?",
                                        (ssh_url, board_slug, origin_url),
                                    )
                                if repo_path and repo_path.exists():
                                    subprocess.run(
                                        ["git", "remote", "set-url", "origin", ssh_url],
                                        cwd=str(repo_path),
                                        capture_output=True,
                                    )
                            except Exception as _sync_e:
                                _log.debug(
                                    "Could not sync SSH remote to DB/base repo: %s",
                                    _sync_e,
                                )
                            push_res = push_ssh
                except Exception as _fb_err:
                    _log.warning(
                        "SSH fallback attempt failed for task %s: %s",
                        task_id,
                        _fb_err,
                    )

            if push_res.returncode != 0:
                raise subprocess.CalledProcessError(
                    push_res.returncode,
                    push_cmd,
                    output=push_res.stdout,
                    stderr=push_res.stderr,
                )

        steps.start("package.pr")
        pr_url = row["pr_url"] or ""
        if not pr_url:
            gh_view = subprocess.run(
                ["gh", "pr", "view", f"task/{task_id}", "--json", "url"],
                cwd=workspace_path,
                capture_output=True,
                text=True,
                timeout=30,
            )
            if gh_view.returncode == 0:
                try:
                    pr_url = json.loads(gh_view.stdout).get("url") or ""
                except Exception:
                    pr_url = ""
            else:
                pr_title = _disp.ai_prefix(subject, role=assignee or "zf-builder")
                ext_issue = (meta or {}).get("external_issue") or {}
                issue_ref = ""
                if ext_issue.get("source") == "github" and ext_issue.get("id"):
                    issue_ref = f"\n\nFixes #{ext_issue['id']}"

                pr_body = _disp.ai_prefix(
                    f"{commit_body}\n\nAutomated PR for task {task_id}{issue_ref}\n\nCompleted by: @{assignee}",
                    role=assignee or "zf-builder",
                )
                pr_cmd = ["gh", "pr", "create", "--title", pr_title, "--body", pr_body]
                if target_branch:
                    pr_cmd.extend(["--base", target_branch])
                pr_res = subprocess.run(
                    pr_cmd,
                    check=True,
                    cwd=workspace_path,
                    capture_output=True,
                    text=True,
                    timeout=180,
                )
                pr_url = pr_res.stdout.strip()

        steps.start("package.route_reviewer")
        _disp.stop_task_worker(task_id, cursor)
        _disp._remove_worktree(workspace_path, repo_path)
        now = _elapsed_now(base_now, pkg_mono)

        meta = {}
        try:
            cursor.execute("SELECT metadata FROM tasks WHERE id = ?", (task_id,))
            m_row = cursor.fetchone()
            if m_row and m_row[0]:
                meta = json.loads(m_row[0])
                meta.pop("conflict_retries", None)
        except Exception:
            pass

        meta = _disp._mark_task_session_ended(meta, now, "finished", task_id=task_id)

        for key in (
            "worker_pid",
            "session_id",
            "started_at",
            "last_worker_failure",
            "worker_failure_retries",
            "blocked_reason",
            "blocked_reason_type",
            "permanently_blocked",
            "awaiting_pr",
            "packaging_retries",
            "last_packaging_error",
        ):
            meta.pop(key, None)

        # PR author is tracked in metadata; titles carry
        # no state.
        meta["packaged_by"] = assignee

        ext_issue = meta.get("external_issue") or {}
        if ext_issue.get("source") == "github" and pr_url:
            try:
                if post_issue_pr_comment(
                    task_id,
                    ext_issue,
                    pr_url,
                    cursor=cursor,
                    board_slug=board_slug,
                ):
                    meta["issue_pr_comment_posted"] = True
            except Exception as _cmt_err:
                _log.warning(
                    "Issue PR reply failed for task %s (non-fatal): %s",
                    task_id,
                    _cmt_err,
                )

        cursor.execute(
            "UPDATE tasks SET assignee = 'zf-reviewer', pr_url = ?, metadata = ?, status = 'todo', updated_at = ? WHERE id = ?",
            (pr_url, json.dumps(meta), now, task_id),
        )
        repo_alias = (
            str(row["repo_alias"]).strip()
            if ("repo_alias" in row.keys() and row["repo_alias"])
            else None
        )
        _disp.setup_worktree(
            cursor,
            task_id,
            "zf-reviewer",
            tenant,
            board_slug=board_slug,
            repo_alias=repo_alias,
        )
        if had_conflict:
            cursor.execute(
                "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'conflict_resolved', ?, ?)",
                (
                    task_id,
                    f"Merge conflicts resolved and verified cleanly with main branch. PR updated: {pr_url}",
                    now,
                ),
            )
        cursor.execute(
            "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'pr_opened', ?, ?)",
            (
                task_id,
                f"PR synced with main, routed to reviewer: {pr_url}",
                now,
            ),
        )
        steps.end("ok", f"routed to reviewer: {pr_url}")
        return True
    except subprocess.CalledProcessError as e:
        now = _elapsed_now(base_now, pkg_mono)
        parts: list[str] = []
        for raw in (e.stderr, e.output):
            if not raw:
                continue
            text = (
                raw.decode("utf-8", errors="replace").strip()
                if isinstance(raw, bytes)
                else str(raw).strip()
            )
            if text and text not in parts:
                parts.append(text)
        err_msg = "\n".join(parts) or str(e)
        if "No commits between" in err_msg:
            steps.end("skip", "no commits between branch and main")
            _log.info(
                "Task %s has no commits between main and branch; completing task without PR.",
                task_id,
            )
            _disp.stop_task_worker(task_id, cursor)
            _disp._remove_worktree(workspace_path, repo_path)
            done_meta = dict(meta or {})
            done_meta = _disp._mark_task_session_ended(
                done_meta, now, "finished", task_id=task_id
            )
            done_meta.pop("worker_pid", None)
            done_meta.pop("session_id", None)
            done_meta.pop("started_at", None)
            done_meta.pop("awaiting_pr", None)
            cursor.execute(
                "UPDATE tasks SET workspace_path = NULL, status = 'done', metadata = ?, updated_at = ? WHERE id = ?",
                (json.dumps(done_meta), now, task_id),
            )
            if had_conflict:
                cursor.execute(
                    "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'conflict_resolved', 'Merge conflicts resolved cleanly with main branch', ?)",
                    (task_id, now),
                )
            cursor.execute(
                "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'completed_no_diff', 'No commits between branch and main; task marked done', ?)",
                (task_id, now),
            )
        else:
            steps.end("fail", f"git command failed: {err_msg[:200]}")
            _log.warning("Task %s commit/PR command failed: %s", task_id, err_msg)
            _handle_packaging_failure(cursor, conn, task_id, err_msg, now, meta)
        return False
    except subprocess.TimeoutExpired as e:
        now = _elapsed_now(base_now, pkg_mono)
        steps.end("error", f"timeout after {e.timeout}s: {e.cmd}")
        err_msg = f"Timed out after {e.timeout}s executing: {e.cmd}"
        _log.warning(
            "Task %s commit/PR step timed out after %ss: %s",
            task_id,
            e.timeout,
            e.cmd,
        )
        _handle_packaging_failure(cursor, conn, task_id, err_msg, now, meta)
        return False
    except Exception as e:
        now = _elapsed_now(base_now, pkg_mono)
        steps.end("error", f"{type(e).__name__}: {e}")
        _log.warning("Task %s commit/PR failed: %s", task_id, e)
        _handle_packaging_failure(cursor, conn, task_id, str(e), now, meta)
        return False


def _finalize_terminal_done(
    cursor: sqlite3.Cursor,
    row: sqlite3.Row,
    meta: dict[str, Any],
    workspace_path: str | None,
    repo_path: Path,
    now: int,
) -> None:
    """Terminal-done cleanup: 'done' is strictly terminal.

    Never commit, push, open PRs, or route the task back to review — only clean
    up leftovers (stale worker / worktree / open PR & branch) and clear the
    workspace pointer.
    """
    import dispatcher as _disp

    task_id = str(row["id"])
    steps = StepTracker(task_id)
    steps.start("done.cleanup", f"pr={row['pr_url'] or '-'}")
    if workspace_path and Path(workspace_path).exists():
        try:
            _disp.stop_task_worker(task_id, cursor)
            _disp._remove_worktree(workspace_path, repo_path)
        except Exception as cleanup_err:
            _log.debug(
                "Terminal-done cleanup failed for task %s: %s", task_id, cleanup_err
            )
    if meta.pop("close_pr", None):
        # Human closed the task with an open PR: archive it (close PR + delete
        # remote branch) so GitHub matches the board instead of lingering open.
        try:
            subprocess.run(
                [
                    "gh",
                    "pr",
                    "close",
                    row["pr_url"] or f"task/{task_id}",
                    "--comment",
                    "Task manually closed in Zero Factory; archiving this PR.",
                ],
                cwd=str(repo_path),
                capture_output=True,
                text=True,
                timeout=30,
            )
        except Exception as close_err:
            _log.debug(
                "PR archive for manually-done task %s failed: %s", task_id, close_err
            )
        try:
            _disp._delete_remote_branch(task_id, repo_path)
        except Exception:
            pass
        cursor.execute(
            "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'manual_done', 'Task manually closed by human; PR closed and remote branch deleted', ?)",
            (task_id, now),
        )
    meta = _disp._mark_task_session_ended(meta, now, "finished", task_id=task_id)
    meta.pop("worker_pid", None)
    meta.pop("session_id", None)
    meta.pop("started_at", None)
    cursor.execute(
        "UPDATE tasks SET workspace_path = NULL, metadata = ?, updated_at = ? WHERE id = ?",
        (json.dumps(meta), now, task_id),
    )
    steps.end("ok")


_dispatcher_stop_event = threading.Event()


def _dispatcher_loop():
    """Background polling daemon thread for Kanban dispatch."""
    while not _dispatcher_stop_event.is_set():
        try:
            run_dispatch_cycle(scheduled=True)
        except Exception as e:
            _log.error("Unexpected error in background dispatcher loop: %s", e)

        if _dispatcher_stop_event.wait(DISPATCH_INTERVAL_SECONDS):
            break


def start_background_dispatcher() -> bool:
    """Start background dispatcher daemon thread if not already running.

    Returns True if a new thread was started, False if already running or skipped.
    """
    if is_worker_or_child_process():
        _log.debug(
            "Skipping background dispatcher in worker/child process (profile=%s)",
            os.environ.get("HERMES_PROFILE"),
        )
        return False
    global _dispatcher_thread
    with _dispatcher_lock:
        if _dispatcher_thread is None or not _dispatcher_thread.is_alive():
            _dispatcher_stop_event.clear()
            _dispatcher_thread = threading.Thread(
                target=_dispatcher_loop, name="ZeroFactoryKanbanDispatcher", daemon=True
            )
            _dispatcher_thread.start()
            _log.info(
                "Zero Factory Kanban background dispatcher started (interval: %ss)",
                DISPATCH_INTERVAL_SECONDS,
            )
            return True
    return False


def stop_background_dispatcher(timeout: float = 2.0) -> bool:
    """Signal the in-process background dispatcher daemon thread to stop.

    Returns True if a running thread was signalled to stop, False if none was running.
    """
    global _dispatcher_thread
    with _dispatcher_lock:
        thread = _dispatcher_thread
        if thread is None or not thread.is_alive():
            return False
        _dispatcher_stop_event.set()
    thread.join(timeout=timeout)
    with _dispatcher_lock:
        if _dispatcher_thread is thread and not thread.is_alive():
            _dispatcher_thread = None
    _log.info("Zero Factory Kanban background dispatcher stopped")
    return True


def stop_standalone_dispatcher(timeout: float = 5.0) -> dict[str, Any]:
    """Stop a standalone ``hermes zerofactory start`` process tracked via its PID file."""
    import signal

    from .config import get_dispatcher_pid_path
    from .process_manager import is_pid_alive

    pid_path = get_dispatcher_pid_path()
    if not pid_path.exists():
        return {
            "stopped": False,
            "pid": None,
            "stale_cleaned": False,
            "escalated": False,
        }

    try:
        pid = int(pid_path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        pid_path.unlink(missing_ok=True)
        return {
            "stopped": False,
            "pid": None,
            "stale_cleaned": True,
            "escalated": False,
        }

    if pid <= 0 or pid == os.getpid() or not is_pid_alive(pid):
        if pid != os.getpid():
            pid_path.unlink(missing_ok=True)
        return {
            "stopped": False,
            "pid": None,
            "stale_cleaned": pid != os.getpid(),
            "escalated": False,
        }

    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pid_path.unlink(missing_ok=True)
        return {
            "stopped": False,
            "pid": None,
            "stale_cleaned": True,
            "escalated": False,
        }

    deadline = time.monotonic() + max(0.0, timeout)
    while time.monotonic() < deadline and is_pid_alive(pid):
        time.sleep(0.1)

    escalated = False
    if is_pid_alive(pid):
        escalated = True
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        kill_deadline = time.monotonic() + 2.0
        while time.monotonic() < kill_deadline and is_pid_alive(pid):
            time.sleep(0.05)

    try:
        if pid_path.exists() and pid_path.read_text(encoding="utf-8").strip() == str(
            pid
        ):
            pid_path.unlink(missing_ok=True)
    except OSError:
        pass

    return {"stopped": True, "pid": pid, "stale_cleaned": False, "escalated": escalated}


def stop_all_active_workers(db_path: Path | str | None = None) -> dict[str, list[str]]:
    """Stop all running task workers, scanners, PO ideation runs, and custom crons.

    Running tasks are cleanly returned to ``triage`` (non-recovery ``zf-orchestrator``) or
    ``todo`` (all other active tasks), matching ``board disable`` semantics.
    """
    from .scanner import (
        get_active_po_ideation_pids,
        get_active_scanner_pids,
        kill_board_po_ideation,
        kill_board_scanner,
    )

    stopped_tasks: list[str] = []
    stopped_scanners: list[str] = []
    stopped_pos: list[str] = []
    stopped_custom_crons: list[str] = []

    import dispatcher as _disp

    resolved_db = Path(db_path) if db_path is not None else _disp.get_db_path()
    running_to_stop: list[tuple[str, str]] = []
    if resolved_db.exists():
        try:
            conn = sqlite3.connect(str(resolved_db), timeout=5.0)
            conn.row_factory = sqlite3.Row
            try:
                rows = conn.execute(
                    "SELECT id, assignee, metadata FROM tasks WHERE status = 'running'"
                ).fetchall()
                for row in rows:
                    asgn = (row["assignee"] or "").strip()
                    try:
                        meta = json.loads(row["metadata"] or "{}")
                        if not isinstance(meta, dict):
                            meta = {}
                    except Exception:
                        meta = {}
                    target_status = (
                        "triage"
                        if asgn == "zf-orchestrator"
                        and meta.get("triage_phase") != "recovery"
                        else "todo"
                    )
                    running_to_stop.append((str(row["id"]), target_status))
            finally:
                conn.close()
        except Exception as exc:
            _log.warning(
                "Failed querying running tasks during stop_all_active_workers: %s", exc
            )

    if running_to_stop:
        stop_task_session = None
        try:
            from dashboard.routes.tasks import stop_task_session as _sts

            stop_task_session = _sts
        except Exception:
            try:
                from routes.tasks import stop_task_session as _sts  # type: ignore

                stop_task_session = _sts
            except Exception:
                pass

        if stop_task_session is not None and db_path is None:
            for tid, target_st in running_to_stop:
                try:
                    stop_task_session(
                        tid,
                        to_status=target_st,
                        trigger_dispatch=False,
                        comment="⏹ Stopped via 'hermes zerofactory stop --workers'.",
                    )
                    stopped_tasks.append(tid)
                except Exception as exc:
                    _log.warning("Failed stopping task %s: %s", tid, exc)
        else:
            from .process_manager import stop_task_worker

            now = int(time.time())
            conn = sqlite3.connect(str(resolved_db), timeout=5.0)
            conn.row_factory = sqlite3.Row
            try:
                cur = conn.cursor()
                for tid, target_st in running_to_stop:
                    try:
                        stop_task_worker(tid, cur)
                        cur.execute(
                            "UPDATE tasks SET status = ?, worker_pid = NULL, updated_at = ? WHERE id = ?",
                            (target_st, now, tid),
                        )
                        stopped_tasks.append(tid)
                    except Exception as exc:
                        _log.warning("Failed stopping task %s: %s", tid, exc)
                conn.commit()
            finally:
                conn.close()

    for slug in list(get_active_scanner_pids()):
        if kill_board_scanner(slug):
            stopped_scanners.append(slug)

    for slug in list(get_active_po_ideation_pids()):
        if kill_board_po_ideation(slug):
            stopped_pos.append(slug)

    try:
        try:
            from dashboard.custom_cron_service import (
                get_active_custom_cron_llm_pids,
                get_active_custom_cron_script_pids,
                kill_custom_cron,
            )
        except ImportError:
            from custom_cron_service import (  # type: ignore
                get_active_custom_cron_llm_pids,
                get_active_custom_cron_script_pids,
                kill_custom_cron,
            )

        active_cron_ids = sorted(
            set(get_active_custom_cron_script_pids())
            | set(get_active_custom_cron_llm_pids())
        )
        for jid in active_cron_ids:
            if kill_custom_cron(jid):
                stopped_custom_crons.append(jid)
    except Exception as exc:
        _log.debug("Skipping custom cron stop: %s", exc)

    return {
        "tasks": stopped_tasks,
        "scanners": stopped_scanners,
        "po_ideations": stopped_pos,
        "custom_crons": stopped_custom_crons,
    }

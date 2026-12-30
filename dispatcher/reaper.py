"""Worker process reaping, stuck task detection, and recovery for Zero Factory."""

from __future__ import annotations

import json
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any

from .config import (
    _active_workers,
    _d,
    _dispatcher_lock,
    _log,
    evaluate_llm_timeout,
    log_step_state,
)
from .process_manager import (
    ProcessState,
    cleanup_process_artifacts,
    get_process_exit_code,
)
from .state_machine import transition_task


def _worker_log_path(task_id: str) -> Path:
    """Return the canonical worker log path for a task."""
    from paths import get_hermes_home

    return get_hermes_home() / "logs" / f"worker_{task_id}.log"


_APPROVAL_FAILURE_MARKERS = (
    "approval required",
    "command requires approval",
    "requires user approval",
    "interactive approval",
    "eof when reading a line",
)


def _is_unattended_approval_failure(task_id: str) -> bool:
    """Return True when unattended approvals are off and worker log indicates an approval prompt."""
    from .worker_spawner import is_unattended_approvals_enabled

    if is_unattended_approvals_enabled():
        return False
    log_path = _worker_log_path(task_id)
    if not log_path.is_file():
        return False
    try:
        size = log_path.stat().st_size
        with open(log_path, "rb") as f:
            if size > 4096:
                f.seek(size - 4096)
            tail = f.read().decode("utf-8", errors="ignore").lower()
        return any(marker in tail for marker in _APPROVAL_FAILURE_MARKERS)
    except OSError:
        return False


# Ad-hoc reaper DB connections match the dispatcher convention
# (dispatcher/scheduler.py run_dispatch_cycle uses busy_timeout=15000): a WAL
# database can be briefly held by the dashboard process (many open connections
# plus an active writer), and a plain connect() with no busy window aborts the
# watchdog tick with sqlite3.OperationalError "database is locked".
_BUSY_TIMEOUT_MS = 15000


def _open_reaper_conn(db_path: Path) -> sqlite3.Connection:
    """Open a reaper DB connection with a WAL-tolerant busy timeout."""
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.execute(f"PRAGMA busy_timeout={_BUSY_TIMEOUT_MS};")
    return conn


def _compute_stuck_state(
    now: int,
    started_at: Any,
    log_path: Path,
    task_timeout: int,
    inactivity_timeout: int,
    is_dead: bool | None = None,
    pid: int | None = None,
) -> tuple[bool, str | None, int]:
    """Compute (is_stuck, stuck_reason, idle_seconds) for a running task.

    Single source of truth for stuck-worker semantics, shared by
    ``reap_active_workers()`` (the only path that kills processes) and
    ``check_stuck_tasks()`` (the reporting/manual-reap detector) so the two
    gates cannot drift apart.
    """
    if is_dead is None and pid:
        is_dead = not _d().is_pid_alive(int(pid))

    if is_dead:
        stuck_reason = (
            f"Worker process PID {pid} is dead/not found"
            if pid
            else "Worker process not found / session lost"
        )
        _, _, reported_idle = evaluate_llm_timeout(
            now=now,
            started_at=int(started_at),
            log_path=log_path,
            task_timeout=task_timeout,
            inactivity_timeout=inactivity_timeout,
            label="Worker",
        )
        return True, stuck_reason, reported_idle

    return evaluate_llm_timeout(
        now=now,
        started_at=int(started_at),
        log_path=log_path,
        task_timeout=task_timeout,
        inactivity_timeout=inactivity_timeout,
        label="Worker",
    )


_EGM_TRIAGE_PHASES = frozenset(
    {"elephant_drafting", "goldfish_auditing", "human_approval"}
)
MAX_GOLDFISH_AUTO_REVISIONS = 2

_SPEC_AUDIT_VERDICT_RE = re.compile(
    r"^SPEC\s+AUDIT:\s*(APPROVED|REVISION[_ ]REQUESTED)$",
    re.IGNORECASE,
)
_BLOCKER_LINE_RE = re.compile(r"🔴|\bblocker\b", re.IGNORECASE)
_NO_BLOCKER_LINE_RE = re.compile(r"\b(?:no|zero|0)\s+blockers?\b", re.IGNORECASE)


def _is_triage_or_goldfish(status: str, assignee: str, meta: dict[str, Any]) -> bool:
    """Return True when a task is in triage, EGM, or Goldfish auditing (not builder/reviewer)."""
    phase = str(meta.get("triage_phase") or "")
    source = str(meta.get("source") or "").strip().lower()
    if source == "session_analytics":
        return False
    return (
        assignee == "zf-goldfish"
        or status == "triage"
        or (assignee == "zf-orchestrator" and phase != "recovery")
        or phase in _EGM_TRIAGE_PHASES
        or bool(meta.get("awaiting_interview"))
        or bool(meta.get("awaiting_approval"))
    )


def _parse_goldfish_verdict(body: str) -> tuple[str, bool, int, str]:
    """Parse canonical Goldfish verdict line and compute (verdict, has_blockers, blocker_count, summary)."""
    non_empty = [ln.strip() for ln in body.splitlines() if ln.strip()]
    if not non_empty:
        return (
            "unparseable",
            True,
            0,
            "Goldfish audit response was empty",
        )

    last_line = non_empty[-1]
    stripped_last = re.sub(r"^#{1,6}\s*", "", last_line.strip("*_` \t")).strip("*_` \t")
    match = _SPEC_AUDIT_VERDICT_RE.match(stripped_last)
    if match:
        raw_verdict = match.group(1).upper().replace(" ", "_")
        if raw_verdict == "APPROVED":
            verdict = "approved"
            has_blockers = False
        else:
            verdict = "revision_requested"
            has_blockers = True
    else:
        verdict = "unparseable"
        has_blockers = True

    content_lines = non_empty[:-1] if match else non_empty
    blocker_count = sum(
        1
        for ln in content_lines
        if _BLOCKER_LINE_RE.search(ln) and not _NO_BLOCKER_LINE_RE.search(ln)
    )
    if verdict == "approved":
        blocker_count = 0

    summary = ""
    for ln in content_lines:
        candidate = re.sub(r"^#{1,6}\s*", "", ln).strip("*_` \t-")
        if candidate:
            summary = candidate[:200]
            break
    if not summary:
        if verdict == "unparseable":
            summary = "Goldfish audit missing canonical SPEC AUDIT verdict line"
        elif verdict == "approved":
            summary = "Goldfish audit approved specification"
        else:
            summary = "Goldfish audit requested specification revision"

    return verdict, has_blockers, blocker_count, summary[:200]


def _harvest_goldfish_audit(
    conn: sqlite3.Connection,
    task_id: str,
    finished_session_id: str | None,
    run_started_at: int,
    meta: dict[str, Any],
    now: int,
) -> dict[str, Any]:
    """Read final assistant message from read-only zf-goldfish state.db and persist audit comment + verdict."""
    from paths import resolve_profile_state_db

    resolved_session_id = str(finished_session_id or "").strip() or None
    audit_body: str | None = None

    state_db_path = getattr(_d(), "resolve_profile_state_db", resolve_profile_state_db)(
        "zf-goldfish"
    )
    if state_db_path is not None and state_db_path.exists():
        resolved_state = state_db_path.resolve()
        uri = resolved_state.as_uri() + "?mode=ro"
        try:
            try:
                s_conn = sqlite3.connect(uri, uri=True, timeout=2.0)
            except Exception:
                s_conn = sqlite3.connect(str(resolved_state), timeout=2.0)
            with closing(s_conn) as s_conn:
                s_cur = s_conn.cursor()
                if not resolved_session_id:
                    min_started = (
                        max(0, int(run_started_at) - 5) if run_started_at else 0
                    )
                    s_row = s_cur.execute(
                        """
                        SELECT id FROM sessions
                        WHERE started_at >= ?
                          AND title IS NOT NULL
                          AND title LIKE ?
                        ORDER BY started_at DESC
                        LIMIT 1
                        """,
                        (min_started, f"%Task ID: {task_id}%"),
                    ).fetchone()
                    if not s_row:
                        s_row = s_cur.execute(
                            """
                            SELECT s.id FROM sessions s
                            JOIN messages m ON m.session_id = s.id
                            WHERE s.started_at >= ?
                              AND m.role = 'user'
                              AND m.content IS NOT NULL
                              AND m.content LIKE ?
                            ORDER BY s.started_at DESC, m.id ASC
                            LIMIT 1
                            """,
                            (min_started, f"%Task ID: {task_id}%"),
                        ).fetchone()
                    if not s_row:
                        cols = {
                            r[1]
                            for r in s_cur.execute(
                                "PRAGMA table_info(sessions)"
                            ).fetchall()
                        }
                        if "cwd" in cols:
                            s_row = s_cur.execute(
                                """
                                SELECT id FROM sessions
                                WHERE started_at >= ?
                                  AND cwd IS NOT NULL
                                  AND cwd LIKE ?
                                ORDER BY started_at DESC
                                LIMIT 1
                                """,
                                (min_started, f"%{task_id}%"),
                            ).fetchone()
                    if s_row:
                        resolved_session_id = str(s_row[0])

                if resolved_session_id:
                    m_row = s_cur.execute(
                        """
                        SELECT content FROM messages
                        WHERE session_id = ?
                          AND role = 'assistant'
                          AND (tool_calls IS NULL OR tool_calls = '')
                          AND content IS NOT NULL
                          AND TRIM(content) != ''
                        ORDER BY timestamp DESC, id DESC
                        LIMIT 1
                        """,
                        (resolved_session_id,),
                    ).fetchone()
                    if m_row and m_row[0]:
                        audit_body = str(m_row[0]).strip()
        except Exception as exc:
            _log.warning(
                "Failed harvesting zf-goldfish state.db for task %s: %s", task_id, exc
            )

    if not audit_body:
        audit_payload = {
            "verdict": "unparseable",
            "has_blockers": True,
            "blocker_count": 0,
            "summary": "Could not harvest Goldfish audit output from zf-goldfish state.db",
            "audited_at": now,
            "session_id": resolved_session_id,
        }
        conn.execute(
            "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'spec_audit_unparseable', ?, ?)",
            (task_id, audit_payload["summary"], now),
        )
        return audit_payload

    prev_audit = meta.get("goldfish_audit")
    prev_session_id = (
        prev_audit.get("session_id") if isinstance(prev_audit, dict) else None
    )
    if not (resolved_session_id and prev_session_id == resolved_session_id):
        conn.execute(
            "INSERT INTO task_comments (task_id, author, body, created_at) VALUES (?, 'zf-goldfish', ?, ?)",
            (task_id, audit_body, now),
        )

    verdict, has_blockers, blocker_count, summary = _parse_goldfish_verdict(audit_body)
    audit_payload = {
        "verdict": verdict,
        "has_blockers": has_blockers,
        "blocker_count": blocker_count,
        "summary": summary,
        "audited_at": now,
        "session_id": resolved_session_id,
    }
    if verdict == "unparseable":
        conn.execute(
            "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'spec_audit_unparseable', ?, ?)",
            (
                task_id,
                f"Goldfish audit verdict unparseable for session {resolved_session_id or 'unknown'}",
                now,
            ),
        )
    return audit_payload


def _resolve_session_id_from_state_db(
    agent: str, task_id: str, started_at: int | float | None = None
) -> str | None:
    """Best-effort lookup of the Hermes session_id for a task run in the profile's state.db."""
    if not agent or not task_id:
        return None
    try:
        try:
            from ..paths import resolve_profile_state_db as _default_resolver
        except (ImportError, ValueError):
            from paths import resolve_profile_state_db as _default_resolver  # type: ignore
    except Exception:
        _default_resolver = None
    try:
        resolver = getattr(_d(), "resolve_profile_state_db", _default_resolver)
        if resolver is None:
            return None
        state_db_path = resolver(agent)
    except Exception:
        return None
    if state_db_path is None or not state_db_path.exists():
        return None
    resolved_state = state_db_path.resolve()
    uri = resolved_state.as_uri() + "?mode=ro"
    min_started = max(0, int(started_at) - 10) if started_at else 0
    try:
        try:
            s_conn = sqlite3.connect(uri, uri=True, timeout=1.0)
        except Exception:
            s_conn = sqlite3.connect(str(resolved_state), timeout=1.0)
        with closing(s_conn) as s_conn:
            s_cur = s_conn.cursor()
            cols = {
                r[1] for r in s_cur.execute("PRAGMA table_info(sessions)").fetchall()
            }
            if "cwd" in cols:
                s_row = s_cur.execute(
                    """
                    SELECT id FROM sessions
                    WHERE started_at >= ?
                      AND (
                          (cwd IS NOT NULL AND cwd LIKE ?)
                          OR (title IS NOT NULL AND title LIKE ?)
                      )
                    ORDER BY started_at DESC
                    LIMIT 1
                    """,
                    (min_started, f"%{task_id}%", f"%{task_id}%"),
                ).fetchone()
                if s_row and s_row[0]:
                    return str(s_row[0])
            s_row = s_cur.execute(
                """
                SELECT s.id FROM sessions s
                JOIN messages m ON m.session_id = s.id
                WHERE s.started_at >= ?
                  AND m.role = 'user'
                  AND m.content IS NOT NULL
                  AND m.content LIKE ?
                ORDER BY s.started_at DESC, m.id ASC
                LIMIT 1
                """,
                (min_started, f"%Task ID: {task_id}%"),
            ).fetchone()
            if s_row and s_row[0]:
                return str(s_row[0])
    except Exception:
        return None
    return None


def _mark_task_session_ended(
    meta: dict[str, Any],
    now: int,
    final_status: str = "finished",
    *,
    task_id: str | None = None,
) -> dict[str, Any]:
    """Helper to finalize the ongoing session entry in task metadata.

    When ``task_id`` is provided and an ongoing session entry has no
    ``session_id`` (common when Hermes finishes booting after the spawn poll
    window), best-effort resolves it from the agent profile's ``state.db``.
    """
    sessions = meta.get("sessions")
    if isinstance(sessions, list):
        for s in sessions:
            if isinstance(s, dict) and s.get("status") == "ongoing":
                s["status"] = final_status
                if not s.get("ended_at"):
                    s["ended_at"] = now
                if task_id and not s.get("session_id") and s.get("agent"):
                    resolved = _resolve_session_id_from_state_db(
                        str(s["agent"]), task_id, s.get("started_at")
                    )
                    if resolved:
                        s["session_id"] = resolved
    return meta


def _transition_exhausted_worker(
    conn: sqlite3.Connection,
    task_id: str,
    meta: dict[str, Any],
    row_status: str,
    curr_asgn: str,
    reason: str,
) -> None:
    """Park or recover a task whose worker retry budget is exhausted."""
    is_triage_or_gf = _is_triage_or_goldfish(row_status, curr_asgn, meta)
    if (
        not is_triage_or_gf
        and curr_asgn != "zf-orchestrator"
        and int(meta.get("orchestrator_recovery_count", 0)) < 1
    ):
        meta["awaiting_pr"] = None
        meta["triage_phase"] = "recovery"
        transition_task(
            conn,
            task_id,
            "todo",
            target_assignee="zf-orchestrator",
            blocked_reason=reason,
            metadata_patch=meta,
            actor="dispatcher",
        )
    else:
        meta["permanently_blocked"] = True
        meta["blocked_reason_type"] = "human-gate" if is_triage_or_gf else "stuck"
        transition_task(
            conn,
            task_id,
            "blocked",
            target_assignee="human",
            blocked_reason=reason,
            metadata_patch=meta,
            actor="dispatcher",
            comment=f"Blocked: {reason}",
        )


def reap_active_workers(cursor: sqlite3.Cursor, now: int) -> int:
    """Check running tasks and reap finished, crashed, or stuck worker processes."""
    cursor.execute(
        "SELECT id, title, status, assignee, metadata, updated_at, created_at FROM tasks WHERE status = 'running' OR (status = 'triage' AND metadata LIKE '%\"status\": \"ongoing\"%')"
    )
    running_rows = cursor.fetchall()
    reaped = 0

    task_timeout = _d().get_task_timeout_seconds(cursor)
    inactivity_timeout = _d().get_inactivity_timeout_seconds(cursor)
    conn = cursor.connection

    for row in running_rows:
        task_id = str(row["id"])
        row_status = str(row["status"]) if "status" in row.keys() else "running"
        curr_asgn = (
            str(row["assignee"])
            if ("assignee" in row.keys() and row["assignee"])
            else ""
        )
        meta = {}
        try:
            meta = json.loads(row["metadata"] or "{}")
        except Exception:
            pass

        proc = _active_workers.get(task_id)
        pid = meta.get("worker_pid") or (proc.pid if proc else None)

        sessions = meta.get("sessions")
        has_ongoing_session = isinstance(sessions, list) and any(
            isinstance(session, dict) and session.get("status") == "ongoing"
            for session in sessions
        )
        if proc is None and pid and not has_ongoing_session:
            meta.pop("worker_pid", None)
            meta.pop("session_id", None)
            meta.pop("started_at", None)
            pid = None
            cursor.execute(
                "UPDATE tasks SET metadata = ? WHERE id = ?",
                (json.dumps(meta), task_id),
            )

        # Detect exit using either in-memory proc or atomic .exit file
        retcode = None
        if proc is not None:
            retcode = proc.poll()
        else:
            proc_state, file_rc = get_process_exit_code(task_id, pid)
            if proc_state == ProcessState.COMPLETED and file_rc is not None:
                retcode = file_rc

        if retcode is not None:
            _active_workers.pop(task_id, None)
            cleanup_process_artifacts(task_id)
            if retcode == 0:
                cursor.execute(
                    "SELECT assignee, status, title, metadata FROM tasks WHERE id = ?",
                    (task_id,),
                )
                t_check = cursor.fetchone()
                if t_check:
                    curr_asgn = t_check["assignee"] or curr_asgn
                    curr_stat = t_check["status"] or row_status
                    if "metadata" in t_check.keys() and t_check["metadata"]:
                        try:
                            fresh_meta = json.loads(t_check["metadata"])
                            if isinstance(fresh_meta, dict):
                                meta = fresh_meta
                        except Exception:
                            pass
                else:
                    curr_stat = row_status

                finished_session_id = meta.get("session_id")
                run_started_at = int(meta.get("started_at") or 0)
                if (not finished_session_id or not run_started_at) and isinstance(
                    meta.get("sessions"), list
                ):
                    for _s in reversed(meta["sessions"]):
                        if isinstance(_s, dict) and _s.get("status") == "ongoing":
                            if not finished_session_id:
                                finished_session_id = _s.get("session_id")
                            if not run_started_at:
                                run_started_at = int(_s.get("started_at") or 0)
                            break

                meta = _d()._mark_task_session_ended(
                    meta, now, "finished", task_id=task_id
                )
                # Set to None so transition_task deletes these keys from stored
                # metadata (transition_task re-reads the row and merges the patch;
                # a popped key would survive the merge).
                meta["worker_failure_retries"] = None
                meta["last_worker_failure"] = None
                meta.pop("worker_pid", None)
                meta.pop("session_id", None)
                meta.pop("started_at", None)

                is_triage_task = _is_triage_or_goldfish(curr_stat, curr_asgn, meta)
                blocked_reason = str(meta.get("blocked_reason") or "").lower()
                target_asgn = curr_asgn
                exit_comment: str | None = None

                if meta.get("triage_phase") == "recovery":
                    if curr_stat == "running":
                        meta["orchestrator_recovery_count"] = max(
                            1, int(meta.get("orchestrator_recovery_count", 0))
                        )
                        meta["permanently_blocked"] = True
                        meta["blocked_reason_type"] = "stuck"
                        meta["triage_phase"] = None
                        target_status = "blocked"
                        target_asgn = "human"
                    else:
                        target_status = curr_stat
                        target_asgn = curr_asgn
                elif (
                    curr_asgn != "zf-goldfish"
                    and bool(meta.get("auto_egm"))
                    and is_triage_task
                ):
                    spec_text = str(meta.get("specification") or "").strip()
                    spec_updated_at = int(meta.get("specification_updated_at") or 0)
                    has_fresh_spec = bool(spec_text) and (
                        spec_updated_at >= run_started_at
                        if run_started_at > 0
                        else True
                    )
                    attempted_interview = (
                        "grill" in blocked_reason
                        or "interview" in blocked_reason
                        or "human" in blocked_reason
                        or curr_asgn == "human"
                        or bool(meta.get("awaiting_interview"))
                    )
                    if not has_fresh_spec or attempted_interview:
                        target_status = "triage"
                        target_asgn = "human"
                        meta["triage_phase"] = "human_approval"
                        meta["awaiting_approval"] = True
                        meta["awaiting_interview"] = None
                        meta["blocked_reason"] = None
                        meta["goldfish_audit"] = {
                            "verdict": "unparseable",
                            "has_blockers": True,
                            "blocker_count": 0,
                            "summary": "Auto EGM exited without saving a fresh specification",
                            "audited_at": now,
                            "session_id": finished_session_id,
                        }
                        exit_comment = (
                            "⚠️ Auto EGM exited without saving a fresh specification; "
                            "parked directly for human review."
                        )
                    else:
                        target_status = "todo"
                        target_asgn = "zf-goldfish"
                        meta["triage_phase"] = "goldfish_auditing"
                elif is_triage_task and (
                    "grill" in blocked_reason
                    or "interview" in blocked_reason
                    or "human" in blocked_reason
                    or curr_asgn == "human"
                    or meta.get("awaiting_interview")
                ):
                    target_status = "triage"
                    target_asgn = "human"
                    meta["blocked_reason"] = None
                    meta["awaiting_interview"] = True
                elif curr_asgn == "zf-goldfish":
                    audit_result = _harvest_goldfish_audit(
                        conn,
                        task_id,
                        finished_session_id,
                        run_started_at,
                        meta,
                        now,
                    )
                    meta["goldfish_audit"] = audit_result
                    goldfish_revisions = int(meta.get("goldfish_revision_count") or 0)
                    if (
                        audit_result.get("verdict") == "revision_requested"
                        and goldfish_revisions < MAX_GOLDFISH_AUTO_REVISIONS
                    ):
                        goldfish_revisions += 1
                        meta["goldfish_revision_count"] = goldfish_revisions
                        meta.pop("awaiting_approval", None)
                        meta["triage_phase"] = "elephant_drafting"
                        target_status = "triage"
                        target_asgn = "zf-orchestrator"
                        conn.execute(
                            "INSERT INTO task_activity (task_id, actor, action, details, created_at) "
                            "VALUES (?, 'dispatcher', 'spec_auto_revision', ?, ?)",
                            (
                                task_id,
                                f"Goldfish requested revision (auto-round {goldfish_revisions}/{MAX_GOLDFISH_AUTO_REVISIONS}); returned to zf-orchestrator",
                                now,
                            ),
                        )
                    else:
                        target_status = "triage"
                        target_asgn = "human"
                        meta["triage_phase"] = "human_approval"
                        meta["awaiting_approval"] = True
                elif curr_asgn == "zf-orchestrator" and (
                    meta.get("triage_phase") == "elephant_drafting"
                    or meta.get("egm")
                    or (meta.get("specification") and meta.get("egm") is not False)
                ):
                    target_status = "todo"
                    target_asgn = "zf-goldfish"
                    meta["triage_phase"] = "goldfish_auditing"
                elif curr_stat in ("blocked", "todo", "triage"):
                    target_status = curr_stat
                elif is_triage_task:
                    target_status = "triage"
                elif (
                    curr_asgn == "zf-orchestrator"
                    and str(meta.get("source") or "").strip().lower()
                    == "session_analytics"
                ):
                    # Analytics task exited cleanly: close terminally without PR packaging
                    target_status = "done"
                    target_asgn = "zf-orchestrator"
                    meta["awaiting_pr"] = None
                    meta["blocked_reason"] = None
                    meta["blocked_reason_type"] = None
                elif curr_asgn == "zf-reviewer":
                    # Reviewer exited cleanly without recording a verdict via
                    # `block --reason approved|changes-requested|human-gate`.
                    # Never stamp awaiting_pr (builder-only packaging state);
                    # park in blocked (human-gate) so pr_poll can still act on
                    # GitHub review decisions/comments or a human can resolve it.
                    target_status = "blocked"
                    target_asgn = "human"
                    meta["awaiting_pr"] = None
                    meta["blocked_reason"] = (
                        "Reviewer exited without recording a verdict; awaiting human review"
                    )
                    meta["blocked_reason_type"] = "human-gate"
                else:
                    target_status = "running"
                    meta["awaiting_pr"] = True
                    meta["permanently_blocked"] = None
                    meta["blocked_reason"] = None
                    meta["blocked_reason_type"] = None

                transition_task(
                    conn,
                    task_id,
                    target_status,
                    target_assignee=target_asgn,
                    metadata_patch=meta,
                    actor="dispatcher",
                    comment=exit_comment,
                )
                cursor.execute(
                    "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'worker_done', ?, ?)",
                    (
                        task_id,
                        f"Worker process completed successfully (exit 0); status set to {target_status} ({target_asgn})",
                        now,
                    ),
                )
                _log.info(
                    "Worker for task %s finished successfully (exit 0); moved to %s (%s)",
                    task_id,
                    target_status,
                    target_asgn,
                )
            else:
                cursor.execute(
                    "SELECT assignee, status, title, metadata FROM tasks WHERE id = ?",
                    (task_id,),
                )
                t_check = cursor.fetchone()
                curr_stat = t_check["status"] if t_check else row_status
                curr_meta = dict(meta)
                if t_check and t_check["metadata"]:
                    try:
                        curr_meta = json.loads(t_check["metadata"])
                    except Exception:
                        pass
                already_handed_off = curr_stat in (
                    "todo",
                    "done",
                    "blocked",
                    "triage",
                ) or (curr_stat == "running" and bool(curr_meta.get("awaiting_pr")))
                if already_handed_off:
                    curr_meta = _d()._mark_task_session_ended(
                        curr_meta, now, "finished", task_id=task_id
                    )
                    curr_meta.pop("worker_pid", None)
                    curr_meta.pop("session_id", None)
                    curr_meta.pop("started_at", None)
                    cursor.execute(
                        "UPDATE tasks SET metadata = ?, updated_at = ? WHERE id = ?",
                        (json.dumps(curr_meta), now, task_id),
                    )
                    _log.info(
                        "Worker for task %s exited with code %d after handoff (status=%s, awaiting_pr=%s); preserving state",
                        task_id,
                        retcode,
                        curr_stat,
                        bool(curr_meta.get("awaiting_pr")),
                    )
                    reaped += 1
                    continue

                meta = _d()._mark_task_session_ended(
                    meta, now, "failed", task_id=task_id
                )
                if _is_unattended_approval_failure(task_id):
                    reason = (
                        "Worker stopped on an approval prompt while unattended approvals are disabled. "
                        "Configure command allowlists in zf-*/config.yaml or enable allow_unattended_approvals."
                    )
                    meta["blocked_reason"] = reason
                    meta["blocked_reason_type"] = "human-gate"
                    transition_task(
                        conn,
                        task_id,
                        "blocked",
                        blocked_reason=reason,
                        metadata_patch=meta,
                        actor="dispatcher",
                        comment=f"Blocked: {reason}",
                    )
                    cursor.execute(
                        "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'worker_approval_blocked', ?, ?)",
                        (task_id, reason, now),
                    )
                    _log.warning(
                        "Worker for task %s blocked on unattended approval prompt (code %d)",
                        task_id,
                        retcode,
                    )
                    reaped += 1
                    continue

                fail_retries = int(meta.get("worker_failure_retries", 0)) + 1
                meta["worker_failure_retries"] = fail_retries
                meta["last_worker_failure"] = {"retcode": retcode, "failed_at": now}
                max_worker_retries = _d().get_max_worker_retries()
                if fail_retries >= max_worker_retries:
                    reason = f"Worker process failed {fail_retries} times (limit {max_worker_retries})"
                    meta["blocked_reason"] = reason
                    _transition_exhausted_worker(
                        conn, task_id, meta, row_status, curr_asgn, reason
                    )
                    cursor.execute(
                        "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'worker_failed_permanently', ?, ?)",
                        (
                            task_id,
                            f"Worker process failed with exit code {retcode} ({fail_retries}/{max_worker_retries} retries exceeded); task permanently blocked",
                            now,
                        ),
                    )
                    _log.warning(
                        "Worker for task %s permanently blocked after %d failures (code %d)",
                        task_id,
                        fail_retries,
                        retcode,
                    )
                else:
                    reason = f"Worker process exited with code {retcode} (attempt {fail_retries}/{max_worker_retries})"
                    meta["blocked_reason"] = reason
                    retry_status = (
                        "triage"
                        if (
                            row_status == "running"
                            and curr_asgn == "zf-orchestrator"
                            and meta.get("triage_phase") != "recovery"
                        )
                        else ("todo" if row_status == "running" else "blocked")
                    )
                    transition_task(
                        conn,
                        task_id,
                        retry_status,
                        blocked_reason=reason,
                        metadata_patch=meta,
                        actor="dispatcher",
                        comment=f"Retrying: {reason}",
                    )
                    cursor.execute(
                        "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'worker_failed', ?, ?)",
                        (
                            task_id,
                            f"Worker process exited with code {retcode} (attempt {fail_retries}/{max_worker_retries}); queued for retry",
                            now,
                        ),
                    )
                    _log.warning(
                        "Worker for task %s failed with exit code %d; queued for retry",
                        task_id,
                        retcode,
                    )
            reaped += 1
            continue
        elif proc is None and pid:
            proc_state, _ = get_process_exit_code(task_id, pid)
            if proc_state == ProcessState.CRASHED or not _d().is_pid_alive(int(pid)):
                if row_status == "running" and meta.get("awaiting_pr"):
                    continue
                meta = _d()._mark_task_session_ended(meta, now, "lost", task_id=task_id)
                fail_retries = int(meta.get("worker_failure_retries", 0)) + 1
                meta["worker_failure_retries"] = fail_retries
                meta["last_worker_failure"] = {
                    "retcode": -1,
                    "reason": "PID not found",
                    "failed_at": now,
                }
                max_worker_retries = _d().get_max_worker_retries()
                if fail_retries >= max_worker_retries:
                    reason = (
                        f"Worker lost {fail_retries} times (limit {max_worker_retries})"
                    )
                    meta["blocked_reason"] = reason
                    _transition_exhausted_worker(
                        conn, task_id, meta, row_status, curr_asgn, reason
                    )
                    cursor.execute(
                        "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'worker_failed_permanently', ?, ?)",
                        (
                            task_id,
                            f"Worker process PID {pid} not found ({fail_retries}/{max_worker_retries} retries exceeded); task permanently blocked",
                            now,
                        ),
                    )
                else:
                    reason = f"Worker process PID {pid} not found (attempt {fail_retries}/{max_worker_retries})"
                    meta["blocked_reason"] = reason
                    retry_status = (
                        "triage"
                        if (
                            row_status == "running"
                            and curr_asgn == "zf-orchestrator"
                            and meta.get("triage_phase") != "recovery"
                        )
                        else ("todo" if row_status == "running" else "blocked")
                    )
                    transition_task(
                        conn,
                        task_id,
                        retry_status,
                        blocked_reason=reason,
                        metadata_patch=meta,
                        actor="dispatcher",
                        comment=f"Retrying: {reason}",
                    )
                    cursor.execute(
                        "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'worker_lost', ?, ?)",
                        (
                            task_id,
                            f"Worker process PID {pid} not found (attempt {fail_retries}/{max_worker_retries}); queued for retry",
                            now,
                        ),
                    )
                _log.warning(
                    "Worker PID %d for task %s not found; moved to blocked",
                    pid,
                    task_id,
                )
                reaped += 1
                continue
        elif row_status == "running" and meta.get("awaiting_pr"):
            continue
        elif row_status == "running" and not has_ongoing_session:
            claim_age = max(0, now - int(row["updated_at"] or now))
            spawning_at = meta.get("spawning_at")
            spawn_age = max(0, now - int(spawning_at)) if spawning_at else claim_age
            if spawn_age < _d().get_spawn_grace_seconds():
                log_step_state(
                    "reap",
                    task_id,
                    "spawning",
                    f"spawn in flight for {spawn_age}s (grace {_d().get_spawn_grace_seconds()}s); not an orphan yet",
                )
                continue
            orphan_status = (
                "triage"
                if (
                    curr_asgn == "zf-orchestrator"
                    and meta.get("triage_phase") != "recovery"
                )
                else "todo"
            )
            transition_task(conn, task_id, orphan_status, actor="dispatcher")
            cursor.execute(
                "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'worker_recovered', 'Orphaned running task (no active worker process or session) recovered to todo', ?)",
                (task_id, now),
            )
            _log.warning(
                "Recovered orphaned running task %s to %s (no active worker or session, age %ds)",
                task_id,
                orphan_status,
                claim_age,
            )
            reaped += 1
            continue

        started_at = (
            meta.get("started_at") or row["updated_at"] or row["created_at"] or now
        )
        is_stuck, stuck_reason, _idle = _d()._compute_stuck_state(
            now=now,
            started_at=started_at,
            log_path=_d()._worker_log_path(task_id),
            task_timeout=task_timeout,
            inactivity_timeout=inactivity_timeout,
            is_dead=False,
        )

        if is_stuck:
            _d().terminate_worker_process(proc, pid)
            _active_workers.pop(task_id, None)
            meta = _d()._mark_task_session_ended(
                meta, now, "timed_out", task_id=task_id
            )
            fail_retries = int(meta.get("worker_failure_retries", 0)) + 1
            meta["worker_failure_retries"] = fail_retries
            meta["last_worker_failure"] = {
                "retcode": -9,
                "reason": stuck_reason,
                "failed_at": now,
            }
            max_worker_retries = _d().get_max_worker_retries()
            if fail_retries >= max_worker_retries:
                reason = f"Worker timeout/inactivity {fail_retries} times (limit {max_worker_retries}): {stuck_reason}"
                meta["blocked_reason"] = reason
                _transition_exhausted_worker(
                    conn, task_id, meta, row_status, curr_asgn, reason
                )
                cursor.execute(
                    "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'worker_timeout_permanently', ?, ?)",
                    (
                        task_id,
                        f"Task exceeded timeout/inactivity limit ({fail_retries}/{max_worker_retries}): {stuck_reason}; task permanently blocked",
                        now,
                    ),
                )
            else:
                reason = f"{stuck_reason} (attempt {fail_retries}/{max_worker_retries})"
                meta["blocked_reason"] = reason
                retry_status = (
                    "triage"
                    if (
                        row_status == "running"
                        and curr_asgn == "zf-orchestrator"
                        and meta.get("triage_phase") != "recovery"
                    )
                    else ("todo" if row_status == "running" else "blocked")
                )
                transition_task(
                    conn,
                    task_id,
                    retry_status,
                    blocked_reason=reason,
                    metadata_patch=meta,
                    actor="dispatcher",
                    comment=f"Retrying: {reason}",
                )
                cursor.execute(
                    "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'worker_timeout', ?, ?)",
                    (
                        task_id,
                        f"{stuck_reason} (attempt {fail_retries}/{max_worker_retries}); queued for retry",
                        now,
                    ),
                )
            _log.warning(
                "Task %s reaped due to timeout/inactivity: %s; moved to blocked",
                task_id,
                stuck_reason,
            )
            reaped += 1

    # Sweep non-running tasks (blocked, done, todo) that still have a stale
    # "ongoing" session in metadata (e.g. an agent self-moved to blocked/done
    # before its process exited or before this fix landed). Never alter status,
    # assignee, or retry budgets — only close finished/dead session records.
    cursor.execute(
        "SELECT id, status, metadata FROM tasks "
        "WHERE status NOT IN ('running', 'triage') "
        'AND metadata LIKE \'%"status": "ongoing"%\''
    )
    stale_rows = cursor.fetchall()
    for srow in stale_rows:
        st_id = str(srow["id"])
        st_status = str(srow["status"] or "")
        st_meta: dict[str, Any] = {}
        try:
            st_meta = json.loads(srow["metadata"] or "{}")
        except Exception:
            continue
        if not isinstance(st_meta, dict):
            continue
        sessions = st_meta.get("sessions")
        if not (
            isinstance(sessions, list)
            and any(
                isinstance(s, dict) and s.get("status") == "ongoing" for s in sessions
            )
        ):
            continue

        proc = _active_workers.get(st_id)
        if proc is not None and proc.poll() is None and st_status != "done":
            continue

        live_pid = None
        if st_status != "done":
            cand_pids: list[int] = []
            if st_meta.get("worker_pid"):
                try:
                    cand_pids.append(int(st_meta["worker_pid"]))
                except (TypeError, ValueError):
                    pass
            for s in sessions:
                if (
                    isinstance(s, dict)
                    and s.get("status") == "ongoing"
                    and s.get("pid")
                ):
                    try:
                        cand_pids.append(int(s["pid"]))
                    except (TypeError, ValueError):
                        pass
            for cand_pid in cand_pids:
                if _d().is_pid_alive(cand_pid):
                    live_pid = cand_pid
                    break
        if live_pid is not None:
            continue

        if proc is not None:
            _active_workers.pop(st_id, None)
        cleanup_process_artifacts(st_id)
        st_meta = _d()._mark_task_session_ended(st_meta, now, "finished", task_id=st_id)
        st_meta.pop("worker_pid", None)
        st_meta.pop("session_id", None)
        st_meta.pop("started_at", None)
        cursor.execute(
            "UPDATE tasks SET metadata = ? WHERE id = ?",
            (json.dumps(st_meta), st_id),
        )

    return reaped


def check_stuck_tasks(
    cursor: sqlite3.Cursor | None = None,
    db_path: Path | None = None,
    include_blocked: bool = False,
) -> list[dict[str, Any]]:
    """Inspect tasks and identify any that are stuck, inactive, or exhausted."""
    if db_path is None:
        db_path = _d().get_db_path()

    if not db_path.exists():
        return []

    close_conn = False
    if cursor is None:
        conn = _open_reaper_conn(db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        close_conn = True

    now = int(time.time())
    task_timeout = _d().get_task_timeout_seconds(cursor)
    inactivity_timeout = _d().get_inactivity_timeout_seconds(cursor)

    results = []
    try:
        cursor.execute(
            "SELECT id, title, status, assignee, workspace_path, metadata, created_at, updated_at, board_slug FROM tasks WHERE status = 'running'"
        )
        col_names = [d[0] for d in cursor.description] if cursor.description else []
        for raw_row in cursor.fetchall():
            row = (
                dict(zip(col_names, raw_row))
                if not hasattr(raw_row, "keys")
                else raw_row
            )
            task_id = str(row["id"])
            meta = {}
            try:
                meta = json.loads(row["metadata"] or "{}")
            except Exception:
                pass

            proc = _active_workers.get(task_id)
            pid = meta.get("worker_pid") or (proc.pid if proc else None)

            is_alive = False
            if proc is not None:
                is_alive = proc.poll() is None
            elif pid:
                is_alive = _d().is_pid_alive(int(pid))

            started_at = (
                meta.get("started_at") or row["updated_at"] or row["created_at"] or now
            )
            running_seconds = max(0, now - int(started_at))

            is_dead = (not is_alive) and bool(pid)
            if proc is None and not pid and not meta.get("awaiting_pr"):
                sessions = meta.get("sessions")
                has_ongoing = isinstance(sessions, list) and any(
                    isinstance(s, dict) and s.get("status") == "ongoing"
                    for s in sessions
                )
                claim_age = max(0, now - int(row["updated_at"] or now))
                if not has_ongoing and claim_age > _d().get_spawn_grace_seconds():
                    is_dead = True

            is_stuck, stuck_reason, idle_seconds = _d()._compute_stuck_state(
                now=now,
                started_at=started_at,
                log_path=_d()._worker_log_path(task_id),
                task_timeout=task_timeout,
                inactivity_timeout=inactivity_timeout,
                is_dead=is_dead,
                pid=pid,
            )

            stuck_state = None
            if meta.get("awaiting_pr"):
                # State 3: Stuck PR packaging
                pack_age = max(0, now - int(row["updated_at"] or started_at))
                if pack_age > task_timeout:
                    is_stuck = True
                    stuck_reason = f"PR packaging phase timed out after {pack_age}s (limit {task_timeout}s)"
                    stuck_state = "stuck_packaging"
                else:
                    is_stuck = False
                    stuck_reason = None
                    stuck_state = None
            elif is_stuck:
                if is_dead:
                    stuck_state = "dead_worker"
                else:
                    stuck_state = "timeout_inactivity"

            results.append(
                {
                    "id": task_id,
                    "title": row["title"],
                    "board_slug": row["board_slug"]
                    if "board_slug" in row.keys()
                    else None,
                    "assignee": row["assignee"] or "zf-builder",
                    "status": "running",
                    "worker_pid": pid,
                    "is_alive": is_alive,
                    "started_at": started_at,
                    "running_seconds": running_seconds,
                    "idle_seconds": idle_seconds,
                    "is_stuck": is_stuck,
                    "stuck_reason": stuck_reason,
                    "stuck_state": stuck_state,
                    "orchestrator_recovery_count": int(
                        meta.get("orchestrator_recovery_count", 0)
                    ),
                    "timeout_limit": task_timeout,
                    "inactivity_limit": inactivity_timeout,
                }
            )

        if include_blocked:
            cursor.execute(
                "SELECT id, title, status, assignee, workspace_path, metadata, created_at, updated_at, board_slug FROM tasks WHERE status = 'blocked'"
            )
            b_col_names = (
                [d[0] for d in cursor.description] if cursor.description else []
            )
            for raw_row in cursor.fetchall():
                row = (
                    dict(zip(b_col_names, raw_row))
                    if not hasattr(raw_row, "keys")
                    else raw_row
                )
                task_id = str(row["id"])
                meta = {}
                try:
                    meta = json.loads(row["metadata"] or "{}")
                except Exception:
                    meta = {}

                # State 4: Failure exhausted stuck tasks eligible for orchestrator recovery
                is_triage_or_gf = _is_triage_or_goldfish(
                    str(row["status"] or ""), str(row["assignee"] or ""), meta
                )
                b_type = str(meta.get("blocked_reason_type") or "").strip().lower()
                is_perm = bool(meta.get("permanently_blocked"))
                if (
                    not is_triage_or_gf
                    and b_type != "human-gate"
                    and (b_type == "stuck" or is_perm)
                ):
                    recovery_count = int(meta.get("orchestrator_recovery_count", 0))
                    if recovery_count < 1:
                        reason = (
                            meta.get("blocked_reason")
                            or "Failure retry budget exhausted; task permanently blocked"
                        )
                        results.append(
                            {
                                "id": task_id,
                                "title": row["title"],
                                "board_slug": row["board_slug"]
                                if "board_slug" in row.keys()
                                else None,
                                "assignee": row["assignee"] or "human",
                                "status": "blocked",
                                "worker_pid": None,
                                "is_alive": False,
                                "started_at": row["updated_at"]
                                or row["created_at"]
                                or now,
                                "running_seconds": max(
                                    0, now - int(row["updated_at"] or now)
                                ),
                                "idle_seconds": max(
                                    0, now - int(row["updated_at"] or now)
                                ),
                                "is_stuck": True,
                                "stuck_reason": reason,
                                "stuck_state": "failure_exhausted",
                                "orchestrator_recovery_count": recovery_count,
                                "timeout_limit": task_timeout,
                                "inactivity_limit": inactivity_timeout,
                            }
                        )

        return results
    finally:
        if close_conn:
            try:
                conn.close()
            except Exception:
                pass


def reap_stuck_tasks(
    task_id: str | None = None, db_path: Path | None = None
) -> dict[str, Any]:
    """Manually or programmatically reap stuck tasks or a specific running task.

    Tolerates a WAL database that is briefly locked by another process (the
    dashboard holds many connections plus an active writer). The connection
    sets ``busy_timeout`` (matching the dispatcher convention) and the write
    section retries on ``sqlite3.OperationalError`` "database is locked" with
    exponential backoff, capped at ~30s total. On final failure it logs a
    warning and returns a clean failure dict instead of raising, so a busy DB
    can never abort the watchdog tick again.
    """
    db: Path = db_path if db_path is not None else _d().get_db_path()

    now = int(time.time())
    max_wait = 30.0
    deadline = time.monotonic() + max_wait
    attempt = 0
    base_delay = 0.5

    with _dispatcher_lock:
        while True:
            attempt += 1
            reaped_tasks = []
            try:
                with _open_reaper_conn(db) as conn:
                    conn.row_factory = sqlite3.Row
                    cursor = conn.cursor()

                    stuck_list = _d().check_stuck_tasks(cursor=cursor)
                    for item in stuck_list:
                        t_id = item["id"]
                        if task_id and t_id != task_id:
                            continue
                        if task_id or item["is_stuck"]:
                            proc = _active_workers.pop(t_id, None)
                            pid = item["worker_pid"]
                            _d().terminate_worker_process(proc, pid)

                            reason = (
                                item["stuck_reason"]
                                or f"Manually reaped after running {item['running_seconds']}s"
                            )
                            _meta = {}
                            _row = cursor.execute(
                                "SELECT metadata FROM tasks WHERE id = ?", (t_id,)
                            ).fetchone()
                            if _row is not None:
                                try:
                                    _meta = json.loads(_row["metadata"] or "{}")
                                except Exception:
                                    _meta = {}
                            _meta["blocked_reason"] = reason
                            _meta["blocked_reason_type"] = "stuck"
                            _meta = _d()._mark_task_session_ended(
                                _meta,
                                now,
                                "aborted" if task_id else "timed_out",
                                task_id=t_id,
                            )
                            _meta.pop("worker_pid", None)
                            cursor.execute(
                                "UPDATE tasks SET assignee = 'human', status = 'blocked', metadata = ?, updated_at = ? WHERE id = ?",
                                (json.dumps(_meta), now, t_id),
                            )
                            cursor.execute(
                                "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, 'dispatcher', 'worker_timeout', ?, ?)",
                                (t_id, reason, now),
                            )
                            reaped_tasks.append(
                                {"id": t_id, "title": item["title"], "reason": reason}
                            )

                    conn.commit()
                break
            except sqlite3.OperationalError as e:
                if "database is locked" not in str(e).lower():
                    raise
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    _log.warning(
                        "reap_stuck_tasks: database locked after %d attempts "
                        "(~%ds total); leaving reaping to the next watchdog tick",
                        attempt,
                        int(max_wait),
                    )
                    return {
                        "ok": False,
                        "reason": "database locked",
                        "reaped_count": 0,
                        "reaped_tasks": [],
                        "reaped": [],
                    }
                delay = min(base_delay * (2 ** (attempt - 1)), 5.0, remaining)
                time.sleep(delay)

    return {
        "ok": True,
        "reaped_count": len(reaped_tasks),
        "reaped_tasks": reaped_tasks,
        "reaped": reaped_tasks,
    }


def build_stuck_task_context(
    task_id: str, db_path: Path | None = None
) -> dict[str, Any]:
    """Gather diagnostic logs, error snippets, and worktree info for a stuck task."""
    if db_path is None:
        db_path = _d().get_db_path()

    result = {
        "id": task_id,
        "title": "",
        "board_slug": "",
        "repo_alias": "",
        "status": "",
        "assignee": "",
        "stuck_reason": "",
        "worker_failure_retries": 0,
        "precommit_retries": 0,
        "packaging_retries": 0,
        "orchestrator_recovery_count": 0,
        "last_worker_failure": None,
        "last_precommit_error": None,
        "last_packaging_error": None,
        "worker_log_tail": None,
        "comments": [],
    }

    if not db_path.exists():
        return result

    try:
        with _open_reaper_conn(db_path) as conn:
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()
            cur.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
            t_row = cur.fetchone()
            if not t_row:
                return result

            t = dict(t_row)
            result["title"] = t.get("title", "")
            result["board_slug"] = t.get("board_slug", "default")
            result["repo_alias"] = t.get("repo_alias", "default")
            result["status"] = t.get("status", "")
            result["assignee"] = t.get("assignee", "")

            meta = {}
            try:
                meta = json.loads(t.get("metadata") or "{}")
            except Exception:
                meta = {}

            result["stuck_reason"] = meta.get("blocked_reason") or ""
            result["worker_failure_retries"] = int(
                meta.get("worker_failure_retries", 0)
            )
            result["precommit_retries"] = int(meta.get("precommit_retries", 0))
            result["packaging_retries"] = int(meta.get("packaging_retries", 0))
            result["orchestrator_recovery_count"] = int(
                meta.get("orchestrator_recovery_count", 0)
            )
            result["last_worker_failure"] = meta.get("last_worker_failure")
            result["last_precommit_error"] = meta.get("last_precommit_error")
            result["last_packaging_error"] = meta.get("last_packaging_error")

            cur.execute(
                "SELECT author, body, created_at FROM task_comments WHERE task_id = ? ORDER BY created_at DESC LIMIT 5",
                (task_id,),
            )
            result["comments"] = [dict(c) for c in cur.fetchall()]
    except Exception as e:
        _log.warning(
            "Failed querying db in build_stuck_task_context for %s: %s", task_id, e
        )

    # Tail worker log if available
    log_path = _worker_log_path(task_id)
    if log_path.exists():
        try:
            lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            result["worker_log_tail"] = "\n".join(lines[-40:])
        except Exception as e:
            _log.debug("Failed reading worker log for %s: %s", task_id, e)

    return result

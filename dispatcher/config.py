"""Configuration, paths, runtime state, and environment helpers for Zero Factory dispatcher."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

try:
    from ..settings import (  # type: ignore
        DEFAULT_IDLE_SCAN_ACTIVE_THRESHOLD,
        DEFAULT_IDLE_SCAN_COOLDOWN_MINUTES,
        DEFAULT_IDLE_SCAN_COOLDOWN_SECONDS,
        DEFAULT_IDLE_SCAN_MAX_TODO,
        DEFAULT_INACTIVITY_TIMEOUT_SECONDS,
        DEFAULT_MAX_ACTIVE_TASKS,
        DEFAULT_MAX_CONCURRENT_LLM_WORKERS,
        DEFAULT_MAX_CONCURRENT_WORKERS,
        DEFAULT_MAX_TURNS,
        DEFAULT_PRECOMMIT_TIMEOUT_SECONDS,
        DEFAULT_SCAN_ON_IDLE,
        DEFAULT_TASK_TIMEOUT_SECONDS,
        load_settings,
    )
except (ImportError, ValueError):
    from settings import (  # type: ignore
        DEFAULT_IDLE_SCAN_ACTIVE_THRESHOLD,
        DEFAULT_IDLE_SCAN_COOLDOWN_MINUTES,
        DEFAULT_IDLE_SCAN_COOLDOWN_SECONDS,
        DEFAULT_IDLE_SCAN_MAX_TODO,
        DEFAULT_INACTIVITY_TIMEOUT_SECONDS,
        DEFAULT_MAX_ACTIVE_TASKS,
        DEFAULT_MAX_CONCURRENT_LLM_WORKERS,
        DEFAULT_MAX_CONCURRENT_WORKERS,
        DEFAULT_MAX_TURNS,
        DEFAULT_PRECOMMIT_TIMEOUT_SECONDS,
        DEFAULT_SCAN_ON_IDLE,
        DEFAULT_TASK_TIMEOUT_SECONDS,
        load_settings,
    )

try:
    from ..paths import (  # type: ignore
        DEFAULT_QUALITY_MODE,
        HUMAN,
        PROFILE_MAP,
        UNASSIGNED,
        VALID_TODO_ASSIGNEES,
        get_board_repos_dir,
        get_board_worktrees_dir,
        get_workspaces_root,
        normalize_assignee,
        normalize_quality_mode,
        resolve_profile_state_db,
        resolve_status_assignee,
    )
except (ImportError, ValueError):
    from paths import (  # type: ignore
        DEFAULT_QUALITY_MODE,
        HUMAN,
        PROFILE_MAP,
        UNASSIGNED,
        VALID_TODO_ASSIGNEES,
        get_board_repos_dir,
        get_board_worktrees_dir,
        get_workspaces_root,
        normalize_assignee,
        normalize_quality_mode,
        resolve_profile_state_db,
        resolve_status_assignee,
    )

_log = logging.getLogger("zerofactory.kanban.dispatcher")

# Maximum worker failure/timeout retries before task is permanently blocked.
DEFAULT_MAX_WORKER_RETRIES = 3

# Grace window (seconds) during which a freshly-claimed task is treated as
# "spawn in flight" rather than an orphan. Covers hermes worker startup plus
# session registration; recovering inside this window double-dispatched the
# builder on task zf-hdz-4dc03cee (two concurrent sessions on one worktree).
DEFAULT_SPAWN_GRACE_SECONDS = 180

# Interval (in seconds) between background dispatcher polling cycles.
DISPATCH_INTERVAL_SECONDS = 30

# Background thread handle running the continuous dispatch loop.
_dispatcher_thread: threading.Thread | None = None

# Global re-entrant lock ensuring only one dispatch cycle executes at any given time.
_dispatcher_lock = threading.RLock()

# Registry tracking active worker subprocesses keyed by task_id: {task_id: subprocess.Popen}
_active_workers: dict[str, subprocess.Popen] = {}

# Timestamp tracking when an idle improvement scan was last triggered per board slug: {board_slug: timestamp}
_last_idle_scan_times: dict[str, int] = {}

# In-memory throttle tracking when composite SHA sync was last probed per board slug: {board_slug: timestamp}
_last_idle_sha_check_times: dict[str, int] = {}

# Registry tracking active scanner worker subprocesses per board slug: {board_slug: subprocess.Popen}
_active_scanners: dict[str, subprocess.Popen] = {}

# Bounded timeout (seconds) for `git worktree remove` cleanup on the PR-lifecycle hot path.
_WORKTREE_REMOVE_TIMEOUT = 30

# Bounded timeout (seconds) for `git worktree add` during worktree provisioning.
_WORKTREE_ADD_TIMEOUT = 30

# Bounded timeout (seconds) for best-effort remote branch deletion on the PR MERGED/CLOSED archive path.
_REMOTE_BRANCH_DELETE_TIMEOUT = 30

VALID_PROFILES = tuple(PROFILE_MAP)

# Per-board EGM WIP cap (spec_draft + spec_audit + spec_approval) for creation-time Auto EGM routing.
AUTO_EGM_BOARD_WIP_CAP = 2

# Idle improvement scanner operational bounds.
IDLE_SCAN_MAX_BACKOFF_SECONDS = 86400
IDLE_SCAN_MAX_TURNS = DEFAULT_MAX_TURNS
IDLE_SCAN_TIMEOUT_SECONDS = DEFAULT_TASK_TIMEOUT_SECONDS

# Scheduled PO Ideation bounds and defaults.
PO_IDEATION_DEFAULT_INTERVAL_HOURS = 24
PO_IDEATION_MIN_INTERVAL_HOURS = 6
PO_IDEATION_MAX_INTERVAL_HOURS = 168
PO_IDEATION_MAX_TURNS = DEFAULT_MAX_TURNS
PO_IDEATION_TIMEOUT_SECONDS = DEFAULT_TASK_TIMEOUT_SECONDS
PO_IDEATION_MAX_DIGEST_BYTES = 32768

# Per-board quality_mode dispatch policy constants.
QUALITY_MODE_REVIEW_ROUNDS: dict[str, int] = {
    "default": 2,
    "thorough": 3,
}
_REASONING_DISABLED_VALUES = frozenset({"none", "off", "disabled"})
_REASONING_BELOW_HIGH_VALUES = frozenset({"", "minimal", "low", "medium"})


def get_board_quality_mode(conn_or_cursor: Any, board_slug: str | None) -> str:
    """Safely look up ``boards.quality_mode`` with minimal-DB fallback to ``"default"``."""
    if not board_slug or conn_or_cursor is None:
        return DEFAULT_QUALITY_MODE
    try:
        row = conn_or_cursor.execute(
            "SELECT quality_mode FROM boards WHERE slug = ?",
            (board_slug,),
        ).fetchone()
        if row is not None:
            try:
                val = row["quality_mode"]
            except Exception:
                val = row[0]
            return normalize_quality_mode(val)
    except Exception:
        pass
    return DEFAULT_QUALITY_MODE


def get_board_auto_egm_enabled(conn_or_cursor: Any, board_slug: str | None) -> bool:
    """Safely look up ``boards.auto_egm_enabled`` with minimal-DB fallback to ``False``."""
    if not board_slug or conn_or_cursor is None:
        return False
    try:
        row = conn_or_cursor.execute(
            "SELECT auto_egm_enabled FROM boards WHERE slug = ?",
            (board_slug,),
        ).fetchone()
        if row is not None:
            try:
                val = row["auto_egm_enabled"]
            except Exception:
                val = row[0]
            return bool(val)
    except Exception:
        pass
    return False


def get_board_skip_ci_commits(conn_or_cursor: Any, board_slug: str | None) -> bool:
    """Safely look up ``boards.skip_ci_commits`` with minimal-DB fallback to ``False``."""
    if not board_slug or conn_or_cursor is None:
        return False
    try:
        row = conn_or_cursor.execute(
            "SELECT skip_ci_commits FROM boards WHERE slug = ?",
            (board_slug,),
        ).fetchone()
        if row is not None:
            try:
                val = row["skip_ci_commits"]
            except Exception:
                val = row[0]
            return bool(val)
    except Exception:
        pass
    return False


def is_board_enabled(conn_or_cursor: Any, board_slug: str | None) -> bool:
    """Safely look up ``boards.enabled`` with minimal-DB fallback to ``True``."""
    if not board_slug or conn_or_cursor is None:
        return True
    try:
        row = conn_or_cursor.execute(
            "SELECT COALESCE(enabled, 1) FROM boards WHERE slug = ?",
            (board_slug,),
        ).fetchone()
        if row is not None:
            try:
                val = row["enabled"]
            except Exception:
                val = row[0]
            return bool(val)
    except Exception:
        pass
    return True


def resolve_max_review_rounds(quality_mode: Any) -> int:
    """Resolve PR review round cap (valid positive env override beats board quality_mode)."""
    raw_env = os.environ.get("ZEROFACTORY_MAX_REVIEW_ROUNDS")
    if raw_env is not None:
        stripped = raw_env.strip()
        if stripped:
            try:
                parsed = int(stripped)
                if parsed >= 1:
                    return parsed
            except (ValueError, TypeError):
                pass
    mode = normalize_quality_mode(quality_mode)
    return QUALITY_MODE_REVIEW_ROUNDS[mode]


def get_global_max_turns(
    conn_or_cursor: Any = None, db_path: Path | None = None
) -> int:
    """Return centralized global ``max_turns`` from SQLite settings (fallback ``DEFAULT_MAX_TURNS``)."""
    if conn_or_cursor is not None:
        try:
            return max(
                1,
                int(load_settings(conn_or_cursor).get("max_turns", DEFAULT_MAX_TURNS)),
            )
        except Exception:
            return DEFAULT_MAX_TURNS
    try:
        import sqlite3

        eff_db = db_path or Path(os.environ.get("ZEROFACTORY_DB") or get_db_path())
        if not eff_db.exists():
            return DEFAULT_MAX_TURNS
        with sqlite3.connect(str(eff_db), timeout=2.0) as conn:
            conn.row_factory = sqlite3.Row
            return max(1, int(load_settings(conn).get("max_turns", DEFAULT_MAX_TURNS)))
    except Exception:
        return DEFAULT_MAX_TURNS


def resolve_worker_max_turns(
    quality_mode: Any = None,
    role: str = "",
    profile_max_turns: Any = None,
    *,
    conn_or_cursor: Any = None,
    db_path: Path | None = None,
) -> int:
    """Resolve centralized global ``--max-turns`` limit applied uniformly across all worker runs."""
    return get_global_max_turns(conn_or_cursor=conn_or_cursor, db_path=db_path)


def resolve_worker_reasoning_override(
    quality_mode: Any, profile_cfg: dict[str, Any] | None
) -> str | None:
    """Resolve per-run ``--reasoning`` floor override for ``thorough`` boards.

    Uses an explicit below-high allowlist so disabled endpoints (``none``/``off``/
    ``disabled``/``False``/dict ``enabled: false``) and user-configured ``high`` /
    ``xhigh`` / ``max`` / ``ultra`` / unknown future tiers are never overridden.
    Exact-key ``agent.reasoning_overrides[model.default]`` takes precedence over
    ``agent.reasoning_effort``.
    """
    if normalize_quality_mode(quality_mode) != "thorough":
        return None

    cfg = profile_cfg if isinstance(profile_cfg, dict) else {}
    agent_sec = cfg.get("agent") if isinstance(cfg.get("agent"), dict) else {}
    model_sec = cfg.get("model") if isinstance(cfg.get("model"), dict) else {}
    model_default = model_sec.get("default")
    overrides = (
        agent_sec.get("reasoning_overrides")
        if isinstance(agent_sec.get("reasoning_overrides"), dict)
        else {}
    )

    if isinstance(model_default, str) and model_default in overrides:
        effective = overrides[model_default]
    else:
        effective = agent_sec.get("reasoning_effort")

    # Handle Hermes dict form: {"enabled": bool, "effort": str}
    if isinstance(effective, dict):
        if effective.get("enabled") is False:
            return None
        effort_val = effective.get("effort")
        if effort_val is None:
            # {"enabled": True} without explicit effort -> bump to high
            return "high"
        effective = effort_val

    if effective is False:
        return None
    if effective is True or effective is None:
        return "high"
    if isinstance(effective, str):
        norm = effective.strip().lower()
        if norm in _REASONING_DISABLED_VALUES:
            return None
        if norm in _REASONING_BELOW_HIGH_VALUES:
            return "high"
        # "high", "xhigh", "max", "ultra", or any unrecognized future tier -> do not override
        return None
    return None


def resolve_thorough_worker_overrides(
    quality_mode: Any,
    assignee: str,
    reasoning: str | None = None,
    max_turns: int | None = None,
    *,
    conn_or_cursor: Any = None,
    db_path: Path | None = None,
) -> tuple[str | None, int | None]:
    """Resolve per-run ``--reasoning`` (thorough floor) and global ``--max-turns`` overrides.

    Single source of truth shared by the dispatch loop (scheduler) and
    ``spawn_agent_worker`` so the two sites cannot drift. Honors pre-set
    values: a non-``None`` ``reasoning``/``max_turns`` is returned untouched.
    ``max_turns`` always resolves from the centralized global ``max_turns``
    setting; ``reasoning`` is only bumped on ``thorough`` boards.
    """
    if max_turns is None:
        max_turns = get_global_max_turns(conn_or_cursor=conn_or_cursor, db_path=db_path)
    if normalize_quality_mode(quality_mode) != "thorough":
        return reasoning, max_turns
    if reasoning is None:
        try:
            try:
                from ..profile_manager import read_profile_config
            except (ImportError, ValueError):
                from profile_manager import read_profile_config  # type: ignore

            _prof_cfg: dict[str, Any] = read_profile_config(assignee)
        except Exception:
            _prof_cfg = {}
        reasoning = resolve_worker_reasoning_override(quality_mode, _prof_cfg)
    return reasoning, max_turns


def _d():
    """Return top-level dispatcher module/package for dynamic dispatch and mocking compatibility."""
    return (
        sys.modules.get("dispatcher")
        or sys.modules.get(__package__)
        or sys.modules.get(__name__)
    )


def get_dispatcher_lock_path() -> Path:
    """Path to the cross-process lock file for Kanban dispatch cycles."""
    env_lock = os.environ.get("ZEROFACTORY_LOCK_PATH")
    if env_lock:
        return Path(env_lock)
    from paths import get_hermes_home

    return get_hermes_home() / "zerofactory_dispatcher.lock"


def get_dispatcher_pid_path() -> Path:
    """Path to the PID file written by ``hermes zerofactory start``."""
    env_pid = os.environ.get("ZEROFACTORY_PID_PATH")
    if env_pid:
        return Path(env_pid)
    from paths import get_hermes_home

    return get_hermes_home() / "zerofactory_dispatcher.pid"


def is_worker_or_child_process() -> bool:
    """Return True if current process is a worker, cron runner, or child CLI process."""
    if (
        os.environ.get("ZEROFACTORY_DISABLE_DISPATCHER") == "1"
        or os.environ.get("ZEROFACTORY_SKIP_DISPATCHER") == "1"
    ):
        return True
    from paths import get_active_profile

    profile = get_active_profile() or ""
    if profile in ("zf-builder", "zf-reviewer", "zf-orchestrator", "zf-goldfish"):
        return True
    if os.environ.get("ZEROFACTORY_IDLE_SCAN") == "1":
        return True
    if os.environ.get("ZEROFACTORY_PO_IDEATION") == "1":
        return True
    if os.environ.get("ZEROFACTORY_WORKFLOW_KIND"):
        return True
    if os.environ.get("HERMES_KANBAN_TASK"):
        return True
    if os.environ.get("_HERMES_CRON_EXTERNAL_WORKER"):
        return True
    return False


def get_max_worker_retries() -> int:
    """Return maximum allowed worker failure/timeout retries before task is permanently blocked."""
    return int(
        os.environ.get(
            "ZEROFACTORY_MAX_WORKER_RETRIES", str(DEFAULT_MAX_WORKER_RETRIES)
        )
    )


def get_spawn_grace_seconds() -> int:
    """Return how long a claimed task may spend spawning before it counts as orphaned."""
    return int(
        os.environ.get(
            "ZEROFACTORY_SPAWN_GRACE_SECONDS", str(DEFAULT_SPAWN_GRACE_SECONDS)
        )
    )


def _resolve_timeout_seconds(
    env_var: str,
    settings_key: str,
    default: int,
    conn_or_cursor: Any = None,
    db_path: Path | None = None,
) -> int:
    """Shared resolver: env override -> settings value -> default, clamp >= 1."""
    env_val = os.environ.get(env_var)
    if env_val is not None:
        try:
            return max(1, int(env_val))
        except (ValueError, TypeError):
            pass
    try:
        if conn_or_cursor is not None:
            settings = load_settings(conn_or_cursor)
        else:
            db_p = db_path or get_db_path()
            if not db_p.exists():
                return default
            import sqlite3

            with sqlite3.connect(str(db_p), timeout=2.0) as conn:
                settings = load_settings(conn)
        return max(1, int(settings.get(settings_key, default)))
    except Exception:
        pass
    return default


def get_task_timeout_seconds(
    conn_or_cursor: Any = None, db_path: Path | None = None
) -> int:
    """Return maximum allowed running duration before an LLM worker or cron is considered stuck."""
    return _resolve_timeout_seconds(
        "ZEROFACTORY_TASK_TIMEOUT_SECONDS",
        "task_timeout_seconds",
        DEFAULT_TASK_TIMEOUT_SECONDS,
        conn_or_cursor,
        db_path=db_path,
    )


def get_inactivity_timeout_seconds(
    conn_or_cursor: Any = None, db_path: Path | None = None
) -> int:
    """Return maximum allowed inactivity before an LLM worker or cron is considered hung."""
    return _resolve_timeout_seconds(
        "ZEROFACTORY_INACTIVITY_TIMEOUT_SECONDS",
        "inactivity_timeout_seconds",
        DEFAULT_INACTIVITY_TIMEOUT_SECONDS,
        conn_or_cursor,
        db_path=db_path,
    )


def get_precommit_timeout_seconds(
    conn_or_cursor: Any = None, db_path: Path | None = None
) -> int:
    """Return maximum allowed execution duration for .zerofactory/precommit.sh."""
    return _resolve_timeout_seconds(
        "ZEROFACTORY_PRECOMMIT_TIMEOUT_SECONDS",
        "precommit_timeout_seconds",
        DEFAULT_PRECOMMIT_TIMEOUT_SECONDS,
        conn_or_cursor,
        db_path=db_path,
    )


def evaluate_llm_timeout(
    *,
    now: int,
    started_at: int,
    log_path: Path | None,
    task_timeout: int,
    inactivity_timeout: int,
    label: str = "Worker",
) -> tuple[bool, str | None, int]:
    """Evaluate wall-clock + log-inactivity timeout for any LLM worker or cron run.

    Returns ``(timed_out, reason, reported_idle_seconds)``.
    Logs whose mtime predates ``started_at`` are treated as stale (no inactivity
    evidence), so only logs created or touched at/after ``started_at`` can trigger
    inactivity reaping.
    """
    running_seconds = max(0, int(now) - int(started_at))

    idle_seconds: int | None = None
    if log_path is not None and log_path.exists():
        try:
            mtime = int(log_path.stat().st_mtime)
            if mtime >= int(started_at):
                idle_seconds = max(0, int(now) - mtime)
        except Exception:
            idle_seconds = None

    reported_idle = running_seconds if idle_seconds is None else idle_seconds

    if running_seconds > task_timeout:
        reason = (
            f"Exceeded running timeout ({running_seconds}s > {task_timeout}s)"
            if label == "Worker"
            else f"{label} exceeded running timeout ({running_seconds}s > {task_timeout}s)"
        )
        return True, reason, reported_idle

    if (
        running_seconds > inactivity_timeout
        and idle_seconds is not None
        and idle_seconds > inactivity_timeout
    ):
        reason = (
            f"{label} inactive with no updates for {idle_seconds}s "
            f"(limit {inactivity_timeout}s)"
        )
        return True, reason, idle_seconds

    return False, None, reported_idle


def get_db_path() -> Path:
    """Return path to the Zero Factory SQLite database."""
    from paths import get_zerofactory_db_path

    return get_zerofactory_db_path()


# --- Step logging: grep-able start/end markers for every pipeline step -------
# Every dispatcher step (spawn, precheck, precommit, commit, merge, push, PR,
# verdict routing, ...) logs a `STEP <name> start` / `STEP <name> end` pair so
# agent.log reconstructs exactly which step a task entered, finished, or stalled
# in — the gap that made task zf-hdz-4dc03cee's 3.5h silent stall undiagnosable.
# `log_step_state` records recurring gate decisions (e.g. "why the poller left
# the task alone this cycle") without flooding the log every 30s cycle.

_STEP_STATE_LOG_INTERVAL = 900  # seconds between repeat logs of the same state
_STEP_STATE_CACHE_MAX = 4096
_step_state_last: dict[str, tuple[str, float]] = {}


def log_step_start(
    step: str,
    task_id: str | None = None,
    detail: str = "",
    logger: logging.Logger | None = None,
) -> float:
    """Log a pipeline step start; returns the start timestamp for log_step_end."""
    t0 = time.monotonic()
    (logger or _log).info(
        "STEP %s start | task=%s | %s", step, task_id or "-", detail or "-"
    )
    return t0


def log_step_end(
    step: str,
    started_at: float,
    task_id: str | None = None,
    outcome: str = "ok",
    detail: str = "",
    logger: logging.Logger | None = None,
) -> None:
    """Log a pipeline step end with its outcome and duration (always paired)."""
    (logger or _log).info(
        "STEP %s end | task=%s | %s | %.1fs | %s",
        step,
        task_id or "-",
        outcome,
        time.monotonic() - started_at,
        detail or "-",
    )


class StepTracker:
    """Sequential pipeline steps with guaranteed paired start/end log lines.

    ``start()`` implicitly ends the previous step, so a multi-exit pipeline only
    needs one ``start()`` per phase plus ``end()`` where the pipeline actually
    stops (including the error exits). A step that never ends in the log means
    the process died mid-step — exactly the forensic trail needed to find where
    a task stalled::

        steps = StepTracker(task_id).start("package.precommit")
        ...
        steps.start("package.commit")      # ends package.precommit (ok)
        ...
        steps.end("fail", "merge conflict")  # pipeline stops here
    """

    __slots__ = ("task_id", "logger", "name", "t0")

    def __init__(
        self, task_id: str | None = None, logger: logging.Logger | None = None
    ) -> None:
        self.task_id = task_id
        self.logger = logger
        self.name = ""
        self.t0 = 0.0

    def start(self, step: str, detail: str = "") -> "StepTracker":
        """End the in-flight step (if any) and start ``step``."""
        self.end()
        self.name = step
        self.t0 = log_step_start(step, self.task_id, detail, logger=self.logger)
        return self

    def end(self, outcome: str = "ok", detail: str = "") -> None:
        """End the in-flight step; no-op when no step is active."""
        if not self.name:
            return
        log_step_end(
            self.name, self.t0, self.task_id, outcome, detail, logger=self.logger
        )
        self.name = ""


def log_step_state(
    step: str,
    task_id: str | None,
    state: str,
    detail: str = "",
    logger: logging.Logger | None = None,
) -> None:
    """Log a recurring gate decision, rate-limited per (step, task, state).

    The dispatch loop re-evaluates the same gates every cycle; this logs the
    first time a state is seen and then at most once per
    ``_STEP_STATE_LOG_INTERVAL`` while it persists, so a stuck task leaves a
    breadcrumb trail without flooding agent.log. Any state/detail *change*
    logs immediately.
    """
    key = f"{step}:{task_id or '-'}"
    signature = f"{state}|{detail}"
    now = time.monotonic()
    last_signature, last_at = _step_state_last.get(key, ("", 0.0))
    if signature == last_signature and (now - last_at) < _STEP_STATE_LOG_INTERVAL:
        return
    if len(_step_state_last) >= _STEP_STATE_CACHE_MAX:
        _step_state_last.clear()
    _step_state_last[key] = (signature, now)
    (logger or _log).info(
        "STEP %s | task=%s | %s | %s", step, task_id or "-", state, detail or "-"
    )

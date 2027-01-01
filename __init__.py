"""Zero Factory — Hermes Plugin Entrypoint & CLI."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

# Import the database logic from dashboard.plugin_api
try:
    from .dashboard.plugin_api import (
        ACTIVITY_ACTORS,
        VALID_MEMORY_CATEGORIES,
        BoardCreate,
        BoardUpdate as _BoardUpdate,
        CommentCreate,
        MemoryCreate,
        TaskApproveRequest,
        TaskCreate,
        TaskDismissRequest,
        TaskMove,
        TaskRecoverRequest,
        TaskRejectRequest,
        TaskReportBugRequest,
        TaskRequestFeatureRequest,
        TaskSplitRequest,
        TaskUpdate,
        get_db_conn,
        init_db,
    )
    from .dashboard.plugin_api import (
        MEMORY_CONTENT_MAX_LENGTH as _MEMORY_CONTENT_MAX_LENGTH,
    )
    from .dashboard.plugin_api import (
        approve_task as _approve_task,
        dismiss_task as _dismiss_task,
        recover_task as _recover_task,
        reject_task as _reject_task,
        report_task_bug as _report_task_bug,
        request_task_feature as _request_task_feature,
        triage_task as _triage_task,
    )
    from .dashboard.plugin_api import (
        TaskTriageRequest as _TaskTriageRequest,
    )
    from .dashboard.plugin_api import (
        split_task as _split_task,
    )
    from .dashboard.plugin_api import (
        add_comment as _add_comment,
    )
    from .dashboard.plugin_api import (
        check_board_openwiki_status as _check_board_openwiki_status,
    )
    from .dashboard.plugin_api import (
        check_board_precommit_status as _check_board_precommit_status,
    )
    from .dashboard.plugin_api import (
        check_board_prestart_status as _check_board_prestart_status,
    )
    from .dashboard.plugin_api import (
        create_board as _create_board,
    )
    from .dashboard.plugin_api import (
        create_memory as _create_memory,
    )
    from .dashboard.plugin_api import (
        create_openwiki_setup_task as _create_openwiki_setup_task,
    )
    from .dashboard.plugin_api import (
        create_precommit_setup_task as _create_precommit_setup_task,
    )
    from .dashboard.plugin_api import (
        create_prestart_setup_task as _create_prestart_setup_task,
    )
    from .dashboard.plugin_api import (
        create_task as _create_task,
    )
    from .dashboard.plugin_api import (
        delete_board as _delete_board,
    )
    from .dashboard.plugin_api import (
        delete_memory as _delete_memory,
    )
    from .dashboard.plugin_api import (
        get_stats as _get_stats,
    )
    from .dashboard.plugin_api import (
        list_boards as _list_boards,
    )
    from .dashboard.plugin_api import (
        list_memories as _list_memories,
    )
    from .dashboard.plugin_api import (
        list_tasks as _list_tasks,
    )
    from .dashboard.plugin_api import (
        move_task as _move_task,
    )
    from .dashboard.plugin_api import (
        trigger_dispatch as _trigger_dispatch,
    )
    from .dashboard.plugin_api import (
        update_task as _update_task,
    )
    from .dashboard.plugin_api import (
        update_board as _update_board,
    )
except ImportError:
    current_dir = Path(__file__).parent
    if str(current_dir / "dashboard") not in sys.path:
        sys.path.insert(0, str(current_dir / "dashboard"))
    from plugin_api import (  # type: ignore
        ACTIVITY_ACTORS,
        VALID_MEMORY_CATEGORIES,
        BoardCreate,
        BoardUpdate as _BoardUpdate,
        CommentCreate,
        MemoryCreate,
        TaskApproveRequest,
        TaskCreate,
        TaskDismissRequest,
        TaskMove,
        TaskRecoverRequest,
        TaskRejectRequest,
        TaskReportBugRequest,
        TaskRequestFeatureRequest,
        TaskSplitRequest,
        TaskUpdate,
        get_db_conn,
        init_db,
    )
    from plugin_api import (
        MEMORY_CONTENT_MAX_LENGTH as _MEMORY_CONTENT_MAX_LENGTH,
    )
    from plugin_api import (
        approve_task as _approve_task,
        dismiss_task as _dismiss_task,
        recover_task as _recover_task,
        reject_task as _reject_task,
        report_task_bug as _report_task_bug,
        request_task_feature as _request_task_feature,
        triage_task as _triage_task,
    )
    from plugin_api import (
        TaskTriageRequest as _TaskTriageRequest,
    )
    from plugin_api import (
        split_task as _split_task,
    )
    from plugin_api import (
        add_comment as _add_comment,
    )
    from plugin_api import (
        check_board_openwiki_status as _check_board_openwiki_status,
    )
    from plugin_api import (
        check_board_precommit_status as _check_board_precommit_status,
    )
    from plugin_api import (
        check_board_prestart_status as _check_board_prestart_status,
    )
    from plugin_api import (
        create_board as _create_board,
    )
    from plugin_api import (
        create_memory as _create_memory,
    )
    from plugin_api import (
        create_openwiki_setup_task as _create_openwiki_setup_task,
    )
    from plugin_api import (
        create_precommit_setup_task as _create_precommit_setup_task,
    )
    from plugin_api import (
        create_prestart_setup_task as _create_prestart_setup_task,
    )
    from plugin_api import (
        create_task as _create_task,
    )
    from plugin_api import (
        delete_board as _delete_board,
    )
    from plugin_api import (
        delete_memory as _delete_memory,
    )
    from plugin_api import (
        get_stats as _get_stats,
    )
    from plugin_api import (
        list_boards as _list_boards,
    )
    from plugin_api import (
        list_memories as _list_memories,
    )
    from plugin_api import (
        list_tasks as _list_tasks,
    )
    from plugin_api import (
        move_task as _move_task,
    )
    from plugin_api import (
        trigger_dispatch as _trigger_dispatch,
    )
    from plugin_api import (
        update_task as _update_task,
    )
    from plugin_api import (
        update_board as _update_board,
    )

try:
    from .dispatcher import (
        get_dispatcher_pid_path,
        run_dispatch_cycle,
        start_background_dispatcher,
        stop_all_active_workers,
        stop_background_dispatcher,
        stop_standalone_dispatcher,
    )
except ImportError:
    from dispatcher import (  # type: ignore
        get_dispatcher_pid_path,
        run_dispatch_cycle,
        start_background_dispatcher,
        stop_all_active_workers,
        stop_background_dispatcher,
        stop_standalone_dispatcher,
    )

try:
    from .dashboard.routes.cron import (
        create_custom_cron as _create_custom_cron,
        delete_custom_cron as _delete_custom_cron,
        get_cron_run_logs as _get_cron_run_logs,
        get_custom_cron as _get_custom_cron,
        is_custom_cron_id as _is_custom_cron_id,
        list_builtin_jobs,
        toggle_builtin_job as _toggle_cron_job,
        trigger_builtin_job,
        update_builtin_job as _update_cron_job,
    )
except ImportError:
    try:
        from dashboard.routes.cron import (  # type: ignore
            create_custom_cron as _create_custom_cron,
            delete_custom_cron as _delete_custom_cron,
            get_cron_run_logs as _get_cron_run_logs,
            get_custom_cron as _get_custom_cron,
            is_custom_cron_id as _is_custom_cron_id,
            list_builtin_jobs,
            toggle_builtin_job as _toggle_cron_job,
            trigger_builtin_job,
            update_builtin_job as _update_cron_job,
        )
    except ImportError:

        def list_builtin_jobs(*args, **kwargs):  # type: ignore
            return []

        def trigger_builtin_job(*args, **kwargs):  # type: ignore
            return {"ok": False, "error": "Cron subsystem not available"}

        def _create_custom_cron(*args, **kwargs):  # type: ignore
            raise RuntimeError("Cron subsystem not available")

        def _delete_custom_cron(*args, **kwargs):  # type: ignore
            raise RuntimeError("Cron subsystem not available")

        def _get_custom_cron(*args, **kwargs):  # type: ignore
            return None

        def _get_cron_run_logs(*args, **kwargs):  # type: ignore
            return {"ok": False, "runs": [], "log_tail": ""}

        def _is_custom_cron_id(*args, **kwargs):  # type: ignore
            return False

        def _toggle_cron_job(*args, **kwargs):  # type: ignore
            return {"ok": False, "error": "Cron subsystem not available"}

        def _update_cron_job(*args, **kwargs):  # type: ignore
            return {"ok": False, "error": "Cron subsystem not available"}


try:
    from .profile_manager import ZF_PROFILES, ensure_zf_profiles
except ImportError:
    from profile_manager import ZF_PROFILES, ensure_zf_profiles  # type: ignore

try:
    from .issues import GitHubIssueClient, import_external_issue
except ImportError:
    from issues import GitHubIssueClient, import_external_issue  # type: ignore

try:
    from .paths import get_active_profile
except ImportError:
    from paths import get_active_profile  # type: ignore

try:
    from .paths import ZEROFACTORY_REPO, ZEROFACTORY_GITHUB_URL, ZEROFACTORY_ISSUES_URL
except ImportError:
    try:
        from paths import (
            ZEROFACTORY_REPO,
            ZEROFACTORY_GITHUB_URL,
            ZEROFACTORY_ISSUES_URL,
        )
    except ImportError:
        ZEROFACTORY_REPO = "hotcode-dev/zerofactory"
        ZEROFACTORY_GITHUB_URL = f"https://github.com/{ZEROFACTORY_REPO}"
        ZEROFACTORY_ISSUES_URL = f"https://github.com/{ZEROFACTORY_REPO}/issues"


def _should_auto_start_dispatcher() -> bool:
    """Return True only when zerofactory.db exists and auto_start_dispatcher is enabled."""
    if os.environ.get("ZEROFACTORY_SKIP_DISPATCHER") or os.environ.get(
        "ZEROFACTORY_DISABLE_DISPATCHER"
    ):
        return False
    try:
        import sqlite3

        try:
            from .dashboard.db import get_db_path
            from .settings import load_settings
        except (ImportError, ValueError):
            from dashboard.db import get_db_path  # type: ignore
            from settings import load_settings  # type: ignore

        db_path = get_db_path()
        if not db_path.exists():
            return False
        with sqlite3.connect(str(db_path), timeout=2.0) as conn:
            conn.row_factory = sqlite3.Row
            return bool(load_settings(conn).get("auto_start_dispatcher", False))
    except Exception:
        return False


def _is_zf_profile_session() -> bool:
    """Return True when the active Hermes session runs under a canonical zf-* profile."""
    try:
        from hermes_constants import get_hermes_home as _hermes_active_home

        p = Path(_hermes_active_home())
        return p.parent.name == "profiles" and p.name in ZF_PROFILES
    except Exception:
        return get_active_profile() in ZF_PROFILES


def _run_board_setup_action(args: argparse.Namespace, kind: str) -> None:
    """Shared flow for the `setup-repo` / `setup-prestart` / `setup-openwiki` CLI actions."""
    board_slug = getattr(args, "board", None)
    if not board_slug:
        print("Error: --board <slug> is required.")
        return
    actor_val = getattr(args, "actor", None) or get_active_profile() or "user"
    if kind == "precommit":
        check, create = _check_board_precommit_status, _create_precommit_setup_task
        notice, active, created = ".zerofactory/precommit.sh", "Precommit", "precommit"
    elif kind == "prestart":
        check, create = _check_board_prestart_status, _create_prestart_setup_task
        notice, active, created = ".zerofactory/prestart.sh", "Prestart", "prestart"
    else:
        check, create = _check_board_openwiki_status, _create_openwiki_setup_task
        notice, active, created = "OpenWiki", "OpenWiki", "OpenWiki"
    status_info = check(board_slug)
    if status_info.get(f"has_{kind}"):
        path = status_info.get(kind + "_path")
        print(f"Notice: Board '{board_slug}' already has {notice} at {path}.")
    res = create(board_slug, actor=actor_val)
    tid = res.get("task_id")
    if not res.get("ok"):
        print(f"✗ Failed to initiate setup task: {res.get('error')}")
        return
    if res.get("already_exists"):
        print(f"✓ {active} setup task already active: {tid} ({res.get('status')})")
    else:
        print(f"✓ Created P0 {created} setup task: {tid}")


def register(ctx: Any):
    """Register plugin CLI commands and lifecycle hooks with Hermes."""

    # Passive registration: never mutate profiles or start background threads unless opted in.
    try:
        if _should_auto_start_dispatcher():
            init_db()
            start_background_dispatcher()
    except Exception as e:
        print(f"[zerofactory] Initialization error: {e}")

    # Register graceful unload teardown if supported by Hermes (stops in-process dispatcher on reload/gateway stop)
    if hasattr(ctx, "on_unload") and callable(ctx.on_unload):
        try:
            ctx.on_unload(stop_background_dispatcher)
        except Exception:
            pass

    # Register lifecycle hooks if supported by Hermes
    if hasattr(ctx, "register_hook"):
        try:

            def _on_kanban_dispatch_tick(*_a, **_kw):
                if not _should_auto_start_dispatcher():
                    return {
                        "ok": True,
                        "skipped": True,
                        "reason": "dispatcher_disabled",
                    }
                return run_dispatch_cycle()

            def _pre_tool_call_guard(tool_name: str = "", **_kw):
                if tool_name == "skill_manage" and _is_zf_profile_session():
                    return {
                        "action": "block",
                        "message": (
                            "skill_manage is disabled on Zero Factory profiles. "
                            "Record board-specific learnings in board memory "
                            "(`hermes zerofactory memory add`) or repo docs instead."
                        ),
                    }
                return None

            ctx.register_hook("on_kanban_dispatch_tick", _on_kanban_dispatch_tick)
            ctx.register_hook("pre_tool_call", _pre_tool_call_guard)
        except Exception:
            pass

    # Register CLI command
    def cmd_setup(parser: argparse.ArgumentParser):
        subparsers = parser.add_subparsers(dest="action", help="Zero Factory actions")

        # setup profiles
        p_setup = subparsers.add_parser(
            "setup",
            help="Verify and bootstrap Zero Factory agent profiles (zf-orchestrator, zf-builder, zf-reviewer, zf-goldfish)",
        )
        p_setup.add_argument(
            "--force",
            action="store_true",
            help="Force overwrite existing profiles with templates",
        )
        p_setup.add_argument(
            "--unattended",
            action="store_true",
            help="Opt in to unattended worker approvals (allow_unattended_approvals=true) for headless execution",
        )

        # doctor preflight checks
        subparsers.add_parser(
            "doctor",
            help="Run preflight diagnostics for profiles, GitHub auth, LLM config, and dispatcher settings",
        )

        # start dispatcher
        subparsers.add_parser(
            "start",
            help="Start the Zero Factory dispatcher loop (requires 'hermes zerofactory setup')",
        )

        # stop dispatcher (and optionally detached workers/scanners/custom crons)
        p_stop = subparsers.add_parser(
            "stop",
            help="Stop the standalone Zero Factory dispatcher (pass --workers to also stop running agents, scanners, and custom crons)",
        )
        p_stop.add_argument(
            "--workers",
            action="store_true",
            help="Also terminate running task workers (returning tasks to todo/triage), scanners, PO runs, and custom crons",
        )

        # sync-profiles
        p_sync_prof = subparsers.add_parser(
            "sync-profiles",
            help="Refresh SOUL.md prompts and sync root model/providers/reasoning settings into zf-* profiles (preserving plugins, MCPs, and toolsets)",
        )
        p_sync_prof.add_argument(
            "--force", action="store_true", help="Reset full config.yaml from templates"
        )

        # list
        p_list = subparsers.add_parser("list", help="List kanban tasks")
        p_list.add_argument("--board", default=None, help="Filter by board slug")
        p_list.add_argument(
            "--repo", default=None, help="Filter by repository alias on the board"
        )
        p_list.add_argument(
            "--status",
            default=None,
            help="Filter by status (triage, todo, running, blocked, done)",
        )
        p_list.add_argument("--assignee", default=None, help="Filter by assignee")

        # create
        p_create = subparsers.add_parser("create", help="Create a new task")
        p_create.add_argument("title", help="Task title")
        p_create.add_argument("--description", default="", help="Task description")
        p_create.add_argument(
            "--description-file",
            default=None,
            help="Path to file containing task description (prevents shell quoting issues)",
        )
        p_create.add_argument("--status", default="triage", help="Initial status")
        p_create.add_argument(
            "--priority", default="P2", help="Priority (P0, P1, P2, P3)"
        )
        p_create.add_argument(
            "--assignee",
            default="unassigned",
            help="Assignee (zf-orchestrator, zf-builder, zf-reviewer)",
        )
        p_create.add_argument(
            "--board",
            default=None,
            help="Board slug (defaults to first available board)",
        )
        p_create.add_argument(
            "--repo",
            default=None,
            help="Target repository alias on the board (e.g. backend, frontend)",
        )
        p_create.add_argument(
            "--target-repos",
            default=None,
            help="Comma-separated target repository aliases for multi-repo triage tasks (e.g. repo1,repo2)",
        )
        p_create.add_argument("--parent", default=None, help="Parent task ID")
        p_create.add_argument(
            "--files",
            default=None,
            help="Affected relative file path(s), comma-separated",
        )
        p_create.add_argument(
            "--category",
            default="bug-fix",
            help="Issue category (e.g. bug-fix, refactoring, performance, test, config)",
        )
        p_create.add_argument(
            "--dedup-key", default=None, help="Explicit deduplication key override"
        )
        p_create.add_argument(
            "--tags",
            default=None,
            help="Comma-separated task tags (e.g. automerge,hitl)",
        )
        p_create.add_argument(
            "--actor",
            default=None,
            help="Actor creating the task (defaults to HERMES_PROFILE or 'user')",
        )
        p_create.add_argument(
            "--source",
            choices=["po_ideation", "idle_scanner", "session_analytics_finding"],
            default=None,
            help="Background-worker provenance (po_ideation and session_analytics_finding clamp to triage/human/P3)",
        )

        # import-gh-issue
        p_import_gh = subparsers.add_parser(
            "import-gh-issue",
            help="Import GitHub issue(s) into Zero Factory Kanban deterministically",
        )
        p_import_gh.add_argument(
            "issue",
            nargs="?",
            default=None,
            help="GitHub issue number (e.g. 42, #42), URL, or owner/repo#42. Omit when using --sync.",
        )
        p_import_gh.add_argument(
            "--repo",
            default=None,
            help="GitHub repository (owner/repo). Inferred from board git_url or git remote if omitted.",
        )
        p_import_gh.add_argument(
            "--board",
            default=None,
            help="Target board slug. Inferred from repository if omitted.",
        )
        p_import_gh.add_argument(
            "--status",
            default="triage",
            choices=["triage", "todo", "running", "blocked", "done"],
            help="Initial Kanban column (default: triage)",
        )
        p_import_gh.add_argument(
            "--priority",
            default=None,
            choices=["P0", "P1", "P2", "P3"],
            help="Priority override (inferred deterministically from issue labels if omitted)",
        )
        p_import_gh.add_argument(
            "--assignee",
            default="human",
            help="Assignee (default: human)",
        )
        p_import_gh.add_argument(
            "--label",
            default="zerofactory",
            help="Required human request label for AI investigation (default: 'zerofactory')",
        )
        p_import_gh.add_argument(
            "--force",
            action="store_true",
            help="Import issue even if it lacks the AI request label",
        )
        p_import_gh.add_argument(
            "--sync",
            action="store_true",
            help="Fetch and import all open issues flagged with the AI request label",
        )
        p_import_gh.add_argument(
            "--type",
            choices=["bug", "feature"],
            default=None,
            help="Explicit issue type override ('bug' or 'feature')",
        )
        p_import_gh.add_argument(
            "--actor",
            default=None,
            help="Actor executing import (defaults to HERMES_PROFILE or 'user')",
        )

        # setup-gh-issues
        p_setup_gh = subparsers.add_parser(
            "setup-gh-issues",
            help="Provision GitHub issue templates (.github/ISSUE_TEMPLATE) and standard labels",
        )
        p_setup_gh.add_argument(
            "--board",
            default=None,
            help="Target board slug to create a P0 setup task or inspect board workspace.",
        )
        p_setup_gh.add_argument(
            "--repo",
            default=None,
            help="Target GitHub repository (owner/repo). Inferred from git origin if omitted.",
        )
        p_setup_gh.add_argument(
            "--path",
            default=None,
            help="Path to repository root (defaults to current working directory).",
        )
        p_setup_gh.add_argument(
            "--no-labels",
            action="store_true",
            help="Skip creating GitHub labels via gh CLI",
        )
        p_setup_gh.add_argument(
            "--actor",
            default=None,
            help="Actor executing setup (defaults to HERMES_PROFILE or 'user')",
        )

        # move
        p_move = subparsers.add_parser("move", help="Move a task to a different column")
        p_move.add_argument("task_id", help="Task ID")
        p_move.add_argument(
            "status",
            choices=["triage", "todo", "running", "blocked", "done"],
            help="Target status",
        )
        p_move.add_argument(
            "--reason",
            default=None,
            help="Optional reason; recorded as a comment when moving to 'blocked' (mirrors the 'block' command)",
        )
        p_move.add_argument(
            "--assignee",
            default=None,
            help="Optional new assignee (e.g. zf-builder or human)",
        )
        p_move.add_argument(
            "--actor",
            default=None,
            help="Actor executing move (defaults to HERMES_PROFILE or 'user')",
        )

        # update
        p_update = subparsers.add_parser("update", help="Update task fields")
        p_update.add_argument("task_id", help="Task ID")
        p_update.add_argument("--title", default=None, help="New title")
        p_update.add_argument("--description", default=None, help="New description")
        p_update.add_argument("--specification", default=None, help="New specification")
        p_update.add_argument(
            "--metadata", default=None, help="JSON string of metadata updates"
        )
        p_update.add_argument("--assignee", default=None, help="New assignee")
        p_update.add_argument(
            "--priority",
            choices=["P0", "P1", "P2", "P3"],
            default=None,
            help="New priority",
        )
        p_update.add_argument(
            "--status",
            choices=["triage", "todo", "running", "blocked", "done"],
            default=None,
            help="New status",
        )

        # block
        p_block = subparsers.add_parser("block", help="Mark a task as blocked")
        p_block.add_argument("task_id", help="Task ID")
        p_block.add_argument("--reason", default="review-required", help="Block reason")
        p_block.add_argument(
            "--actor",
            default=None,
            help="Actor executing block (defaults to HERMES_PROFILE or 'user')",
        )

        # comment
        p_comment = subparsers.add_parser("comment", help="Add a comment to a task")
        p_comment.add_argument("task_id", help="Task ID")
        p_comment.add_argument("body", help="Comment body")
        p_comment.add_argument(
            "--author",
            default=None,
            help="Author name (defaults to HERMES_PROFILE or 'user')",
        )

        # stats
        subparsers.add_parser("stats", help="Show Kanban board statistics")

        # dispatch
        subparsers.add_parser("dispatch", help="Trigger dispatch cycle")

        # split
        p_split = subparsers.add_parser(
            "split",
            help="Split/separate a Triage task into distinct Todo tasks per target repository",
        )
        p_split.add_argument("task_id", help="Parent Triage task ID")
        p_split.add_argument(
            "--repos",
            default=None,
            help="Optional comma-separated list of repository aliases to split into (defaults to task target_repos or board repos)",
        )
        p_split.add_argument(
            "--actor",
            default=None,
            help="Actor executing split (defaults to HERMES_PROFILE or 'user')",
        )

        # approve
        p_approve = subparsers.add_parser(
            "approve",
            help="Approve a drafted specification in triage (promotes single-repo to todo or splits multi-repo)",
        )
        p_approve.add_argument("task_id", help="Task ID")
        p_approve.add_argument(
            "--split",
            action="store_true",
            help="Force splitting multi-repo specification into child tasks",
        )
        p_approve.add_argument(
            "--actor",
            default=None,
            help="Author/actor approving the specification",
        )

        # reject
        p_reject = subparsers.add_parser(
            "reject",
            help="Request revision on a drafted specification in triage",
        )
        p_reject.add_argument("task_id", help="Task ID")
        p_reject.add_argument(
            "--feedback",
            required=True,
            help="Feedback and required changes for the spec revision",
        )
        p_reject.add_argument(
            "--actor",
            default=None,
            help="Author/actor requesting the revision",
        )

        # dismiss
        p_dismiss = subparsers.add_parser(
            "dismiss",
            help="Dismiss a pre-approval task or PO proposal and record a rejected_proposal memory",
        )
        p_dismiss.add_argument("task_id", help="Task ID to dismiss")
        p_dismiss.add_argument(
            "--reason",
            default="",
            help="Optional reason why the proposal or task was dismissed",
        )
        p_dismiss.add_argument(
            "--actor",
            default=None,
            help="Author/actor dismissing the task (defaults to HERMES_PROFILE or 'user')",
        )

        # triage
        p_triage = subparsers.add_parser(
            "triage",
            help="Dispatch a task in triage (grill, egm, or auto-egm)",
        )
        p_triage.add_argument("task_id", help="Task ID to triage")
        p_triage.add_argument(
            "--mode",
            choices=["grill", "egm", "auto-egm", "auto_egm"],
            default="grill",
            help="Triage mode: 'grill' (Grill-with-Docs), 'egm' (Sequential EGM), or 'auto-egm' (Standalone Auto EGM)",
        )
        p_triage.add_argument(
            "--actor",
            default=None,
            help="Author/actor triggering triage",
        )

        # check-stuck
        p_stuck = subparsers.add_parser(
            "check-stuck",
            help="Check running tasks for excessive duration or inactivity",
        )
        p_stuck.add_argument(
            "--timeout",
            type=int,
            default=None,
            help="Override running timeout threshold in seconds",
        )
        p_stuck.add_argument(
            "--inactivity",
            type=int,
            default=None,
            help="Override inactivity threshold in seconds",
        )
        p_stuck.add_argument(
            "--reap",
            action="store_true",
            help="Automatically terminate and move stuck tasks to blocked",
        )
        p_stuck.add_argument(
            "--task", default=None, help="Specific task ID to inspect or reap"
        )

        # recover
        p_recover = subparsers.add_parser(
            "recover",
            help="Recover a stuck or blocked task back to todo",
        )
        p_recover.add_argument("task_id", help="Task ID to recover")
        p_recover.add_argument(
            "--guidance",
            default=None,
            help="Diagnostic guidance or instructions for zf-builder",
        )
        p_recover.add_argument(
            "--actor",
            default=None,
            help="Actor executing recovery (defaults to HERMES_PROFILE or 'user')",
        )

        # report-bug
        p_report_bug = subparsers.add_parser(
            "report-bug",
            help="Report an internal Zero Factory defect to GitHub issues (hotcode-dev/zerofactory)",
        )
        p_report_bug.add_argument(
            "--task",
            required=True,
            dest="task_id",
            help="Task ID where the internal defect occurred",
        )
        p_report_bug.add_argument(
            "--title",
            required=True,
            help="Bug report issue title",
        )
        p_report_bug.add_argument(
            "--body",
            "--root-cause",
            dest="body",
            default=None,
            help="Detailed defect description, logs, or error trace",
        )
        p_report_bug.add_argument(
            "--actor",
            default=None,
            help="Actor filing the report (defaults to HERMES_PROFILE or 'user')",
        )
        p_report_bug.add_argument(
            "--create-issue",
            dest="create_issue",
            action="store_true",
            default=None,
            help="Explicitly create a public GitHub issue on hotcode-dev/zerofactory",
        )
        p_report_bug.add_argument(
            "--no-issue",
            "--no-create-issue",
            dest="create_issue",
            action="store_false",
            help="Do not create a GitHub issue; record the defect locally in task comments and metadata only",
        )

        # request-feature
        p_req_feat = subparsers.add_parser(
            "request-feature",
            help="File a sanitized Zero Factory feature request on GitHub (hotcode-dev/zerofactory)",
        )
        p_req_feat.add_argument(
            "--task",
            default=None,
            dest="task_id",
            help="Optional analytics task ID associated with this feature request",
        )
        p_req_feat.add_argument(
            "--board",
            default=None,
            help="Source board slug for telemetry context",
        )
        p_req_feat.add_argument(
            "--title",
            required=True,
            help="Feature request issue title",
        )
        p_req_feat.add_argument(
            "--body",
            default=None,
            help="Detailed problem evidence and proposed Zero Factory improvement",
        )
        p_req_feat.add_argument(
            "--actor",
            default=None,
            help="Actor filing the request (defaults to HERMES_PROFILE or 'user')",
        )
        p_req_feat.add_argument(
            "--create-issue",
            dest="create_issue",
            action="store_true",
            default=None,
            help="Explicitly publish a GitHub feature request on hotcode-dev/zerofactory",
        )
        p_req_feat.add_argument(
            "--no-issue",
            "--no-create-issue",
            dest="create_issue",
            action="store_false",
            help="Record the feature request locally without publishing to GitHub",
        )

        # record-analytics
        p_rec_analytics = subparsers.add_parser(
            "record-analytics",
            help="Persist an AI Session Analytics report into Agents -> Summaries",
        )
        p_rec_analytics.add_argument(
            "--task",
            default=None,
            dest="task_id",
            help="Analytics task ID (used to attach summary comment & resolve board/window)",
        )
        p_rec_analytics.add_argument(
            "--board",
            default=None,
            help="Board slug this report analyzes",
        )
        p_rec_analytics.add_argument(
            "--window-hours",
            type=int,
            default=None,
            help="Telemetry window in hours (1–168)",
        )
        p_rec_analytics.add_argument(
            "--json",
            dest="json_text",
            default=None,
            help="Inline JSON payload with headline, summary_markdown, and findings[]",
        )
        p_rec_analytics.add_argument(
            "--json-file",
            dest="json_file",
            default=None,
            help="Path to JSON file with headline, summary_markdown, and findings[]",
        )
        p_rec_analytics.add_argument(
            "--model",
            default=None,
            help="Model identifier used to produce the analysis",
        )
        p_rec_analytics.add_argument(
            "--actor",
            default=None,
            help="Actor recording the report (defaults to HERMES_PROFILE or 'zf-orchestrator')",
        )

        # cron
        p_cron = subparsers.add_parser(
            "cron", help="Manage built-in and custom Zero Factory cron jobs"
        )
        cron_subs = p_cron.add_subparsers(dest="cron_action", help="Cron actions")

        p_cron_list = cron_subs.add_parser(
            "list", help="List built-in and custom Zero Factory cron jobs"
        )
        p_cron_list.add_argument(
            "--board", default=None, help="Filter by board slug (or 'global')"
        )
        p_cron_list.add_argument(
            "--category",
            default=None,
            help="Filter by category (e.g. custom, core, scanner)",
        )
        p_cron_list.add_argument(
            "--custom-only",
            action="store_true",
            help="Show only custom cron jobs",
        )
        p_cron_list.add_argument(
            "--json", action="store_true", dest="as_json", help="Output JSON"
        )

        p_cron_get = cron_subs.add_parser(
            "get", help="Show full configuration and status of a cron job"
        )
        p_cron_get.add_argument("job_id", help="Cron job ID")
        p_cron_get.add_argument(
            "--json", action="store_true", dest="as_json", help="Output JSON"
        )

        p_cron_create = cron_subs.add_parser(
            "create",
            help="Create a custom Zero Factory cron job (script, llm, or both)",
        )
        p_cron_create.add_argument("--name", required=True, help="Display name")
        p_cron_create.add_argument(
            "--id",
            dest="cron_id",
            default=None,
            help="Optional custom ID (auto-prefixed with custom-)",
        )
        p_cron_create.add_argument(
            "--board",
            default=None,
            help="Optional board slug (omit for global cron)",
        )
        p_cron_create.add_argument("--description", default="", help="Job description")
        p_cron_create.add_argument(
            "--kind",
            choices=["script", "llm", "both"],
            default="script",
            help="Execution mode: script (0 tokens), llm, or both (script-gated LLM)",
        )
        p_cron_create.add_argument(
            "--interval-minutes",
            type=int,
            default=None,
            help="Run interval in minutes (1-43200)",
        )
        p_cron_create.add_argument(
            "--interval-hours",
            type=int,
            default=None,
            help="Run interval in hours (shorthand for --interval-minutes)",
        )
        p_cron_create.add_argument(
            "--cron",
            dest="cron_expr",
            default=None,
            help="5-field local-time cron expression (e.g. '0 9 * * 1-5')",
        )
        p_cron_create.add_argument(
            "--script",
            default="",
            help="Shell command or script path executed via bash -lc",
        )
        p_cron_create.add_argument(
            "--script-file",
            default=None,
            help="Read script body from a file path",
        )
        p_cron_create.add_argument(
            "--prompt",
            default="",
            help="LLM prompt instructions (supports {{script_output}} in 'both' mode)",
        )
        p_cron_create.add_argument(
            "--prompt-file",
            default=None,
            help="Read LLM prompt from a file path",
        )
        p_cron_create.add_argument(
            "--profile",
            choices=["zf-orchestrator", "zf-goldfish", "zf-builder", "zf-reviewer"],
            default="zf-orchestrator",
            help="Hermes zf-* profile for LLM execution",
        )
        p_cron_create.add_argument(
            "--workdir",
            default="",
            help="Optional working directory override",
        )
        p_cron_create.add_argument(
            "--script-timeout",
            type=int,
            default=120,
            help="Script timeout in seconds (5-1800, default 120)",
        )
        p_cron_create.add_argument(
            "--llm-timeout",
            type=int,
            default=3600,
            help="Deprecated; LLM crons use global task_timeout_seconds & inactivity_timeout_seconds",
        )
        p_cron_create.add_argument(
            "--max-turns",
            type=int,
            default=None,
            help="Optional max LLM turns override (defaults to global max_turns)",
        )
        p_cron_create.add_argument(
            "--disabled",
            action="store_true",
            help="Create the custom cron in paused/disabled state",
        )
        p_cron_create.add_argument(
            "--created-by",
            default=None,
            help="Actor creating this cron (e.g. user, session_analytics)",
        )
        p_cron_create.add_argument(
            "--json", action="store_true", dest="as_json", help="Output JSON"
        )

        p_cron_update = cron_subs.add_parser(
            "update", help="Update a custom or built-in cron job"
        )
        p_cron_update.add_argument("job_id", help="Cron job ID")
        p_cron_update.add_argument("--name", default=None, help="Display name")
        p_cron_update.add_argument(
            "--description", default=None, help="Job description"
        )
        p_cron_update.add_argument("--board", default=None, help="Attach to board slug")
        p_cron_update.add_argument(
            "--clear-board",
            action="store_true",
            help="Convert a board-scoped custom cron to global",
        )
        p_cron_update.add_argument(
            "--kind",
            choices=["script", "llm", "both"],
            default=None,
            help="Execution mode: script, llm, or both",
        )
        p_cron_update.add_argument(
            "--interval-minutes", type=int, default=None, help="Interval in minutes"
        )
        p_cron_update.add_argument(
            "--interval-hours", type=int, default=None, help="Interval in hours"
        )
        p_cron_update.add_argument(
            "--cron",
            dest="cron_expr",
            default=None,
            help="5-field local-time cron expression",
        )
        p_cron_update.add_argument(
            "--script", default=None, help="Shell script/command"
        )
        p_cron_update.add_argument(
            "--script-file", default=None, help="Read script body from file"
        )
        p_cron_update.add_argument("--prompt", default=None, help="LLM prompt")
        p_cron_update.add_argument(
            "--prompt-file", default=None, help="Read LLM prompt from file"
        )
        p_cron_update.add_argument(
            "--profile",
            choices=["zf-orchestrator", "zf-goldfish", "zf-builder", "zf-reviewer"],
            default=None,
            help="Hermes zf-* profile",
        )
        p_cron_update.add_argument("--workdir", default=None, help="Working directory")
        p_cron_update.add_argument(
            "--script-timeout", type=int, default=None, help="Script timeout seconds"
        )
        p_cron_update.add_argument(
            "--llm-timeout", type=int, default=None, help="LLM timeout seconds"
        )
        p_cron_update.add_argument(
            "--max-turns", type=int, default=None, help="Max LLM turns"
        )
        p_cron_update.add_argument(
            "--clear-max-turns",
            action="store_true",
            help="Revert max_turns to global default",
        )
        p_cron_update.add_argument(
            "--enable", action="store_true", help="Enable/activate this cron job"
        )
        p_cron_update.add_argument(
            "--disable", action="store_true", help="Pause/disable this cron job"
        )
        p_cron_update.add_argument(
            "--created-by", default=None, help="Update actor/owner metadata"
        )
        p_cron_update.add_argument(
            "--json", action="store_true", dest="as_json", help="Output JSON"
        )

        p_cron_delete = cron_subs.add_parser(
            "delete", help="Delete a custom cron job (custom-* only)"
        )
        p_cron_delete.add_argument("job_id", help="Custom cron job ID (custom-*)")
        p_cron_delete.add_argument(
            "--json", action="store_true", dest="as_json", help="Output JSON"
        )

        p_cron_enable = cron_subs.add_parser(
            "enable", help="Enable/resume a built-in or custom cron job"
        )
        p_cron_enable.add_argument("job_id", help="Cron job ID")
        p_cron_enable.add_argument(
            "--json", action="store_true", dest="as_json", help="Output JSON"
        )

        p_cron_disable = cron_subs.add_parser(
            "disable", help="Pause/disable a built-in or custom cron job"
        )
        p_cron_disable.add_argument("job_id", help="Cron job ID")
        p_cron_disable.add_argument(
            "--json", action="store_true", dest="as_json", help="Output JSON"
        )

        p_cron_run = cron_subs.add_parser(
            "run", help="Trigger immediate execution of a built-in or custom cron job"
        )
        p_cron_run.add_argument(
            "job_id",
            help="Job ID (e.g. zero-factory-task-queue-check, custom-my-check)",
        )
        p_cron_run.add_argument(
            "--wait",
            action="store_true",
            help="Wait for custom cron execution to finish before exiting",
        )
        p_cron_run.add_argument(
            "--json", action="store_true", dest="as_json", help="Output JSON"
        )

        p_cron_logs = cron_subs.add_parser(
            "logs", help="Show recent cron_runs history and log tail for a cron job"
        )
        p_cron_logs.add_argument("job_id", help="Cron job ID")
        p_cron_logs.add_argument(
            "--limit", type=int, default=15, help="Max run history records (default 15)"
        )
        p_cron_logs.add_argument(
            "--tail", type=int, default=80, help="Max log file lines (default 80)"
        )
        p_cron_logs.add_argument(
            "--json", action="store_true", dest="as_json", help="Output JSON"
        )

        # board
        p_board = subparsers.add_parser(
            "board", help="Manage Zero Factory Kanban boards"
        )
        board_subs = p_board.add_subparsers(dest="board_action", help="Board actions")
        board_subs.add_parser("list", help="List all boards")
        p_bcreate = board_subs.add_parser(
            "create", help="Create a new board from Remote Git URL"
        )
        p_bcreate.add_argument(
            "git_url", help="Remote Git URL (e.g. https://github.com/owner/repo.git)"
        )
        p_bcreate.add_argument(
            "--slug",
            default=None,
            help="Custom board slug (defaults to slug inferred from git URL)",
        )
        p_bcreate.add_argument("--description", default="", help="Board description")
        p_bcreate.add_argument(
            "--target-branch",
            default="",
            help="Target/base branch to branch off and merge PRs into (e.g. main)",
        )
        p_bcreate.add_argument(
            "--architecture",
            default="",
            help="Cross-service architecture notes and contracts",
        )
        p_bcreate.add_argument(
            "--setup-precommit",
            action="store_true",
            help="Automatically trigger setup task for .zerofactory/precommit.sh",
        )
        p_bcreate.add_argument(
            "--setup-prestart",
            action="store_true",
            help="Automatically trigger setup task for .zerofactory/prestart.sh",
        )
        p_bcreate.add_argument(
            "--quality-mode",
            choices=["default", "thorough"],
            default="default",
            help="Board quality mode: default or thorough (reasoning floor high, higher turn caps, 3 review rounds)",
        )
        p_bcreate.add_argument(
            "--auto-egm",
            choices=["on", "off"],
            default=None,
            help="Enable or disable creation-time Auto EGM routing for new non-external triage tasks",
        )
        p_bcreate.add_argument(
            "--skip-ci",
            choices=["on", "off"],
            default=None,
            help="Append [skip ci] to autonomous commits, branch-sync merges, and squash auto-merges",
        )
        p_bupdate = board_subs.add_parser(
            "update",
            help="Update board configuration (description, target-branch, architecture, quality-mode, auto-egm, skip-ci)",
        )
        p_bupdate.add_argument("slug", help="Board slug to update")
        p_bupdate.add_argument(
            "--description", default=None, help="New board description"
        )
        p_bupdate.add_argument(
            "--target-branch", default=None, help="New target branch"
        )
        p_bupdate.add_argument(
            "--architecture",
            default=None,
            help="Inter-service architecture and contracts",
        )
        p_bupdate.add_argument(
            "--quality-mode",
            choices=["default", "thorough"],
            default=None,
            help="Board quality mode (default or thorough)",
        )
        p_bupdate.add_argument(
            "--auto-egm",
            choices=["on", "off"],
            default=None,
            help="Enable or disable creation-time Auto EGM routing for new non-external triage tasks",
        )
        p_bupdate.add_argument(
            "--skip-ci",
            choices=["on", "off"],
            default=None,
            help="Append [skip ci] to autonomous commits, branch-sync merges, and squash auto-merges",
        )

        p_bdisable = board_subs.add_parser(
            "disable",
            help="Pause/disable a board (stops active workers & background automation)",
        )
        p_bdisable.add_argument("slug", help="Board slug to disable")

        p_benable = board_subs.add_parser(
            "enable", help="Re-enable a paused/disabled board"
        )
        p_benable.add_argument("slug", help="Board slug to enable")

        p_bdelete = board_subs.add_parser(
            "delete", help="Delete a board and clear its cron scanner job"
        )
        p_bdelete.add_argument("slug", help="Board slug to delete")

        # memory
        _memory_categories = sorted(VALID_MEMORY_CATEGORIES)
        p_mem = subparsers.add_parser(
            "memory", help="Manage native board memories & repository knowledge"
        )
        mem_subs = p_mem.add_subparsers(dest="memory_action", help="Memory actions")
        p_mlist = mem_subs.add_parser("list", help="List memories for a board")
        p_mlist.add_argument("--board", required=True, help="Board slug")
        p_mlist.add_argument(
            "--category",
            default=None,
            help=f"Category filter ({', '.join(_memory_categories)})",
        )
        p_mlist.add_argument(
            "--status",
            default=None,
            choices=["all", "active", "superseded", "needs_reverify"],
            help="Lifecycle status filter (default: all)",
        )
        p_mlist.add_argument("--query", "-q", default=None, help="Keyword search query")

        p_madd = mem_subs.add_parser(
            "add",
            help=f"Add a new repository memory (max {_MEMORY_CONTENT_MAX_LENGTH} chars)",
        )
        p_madd.add_argument("--board", required=True, help="Board slug")
        p_madd.add_argument(
            "content",
            help=f"Memory content / finding / convention (max {_MEMORY_CONTENT_MAX_LENGTH} chars)",
        )
        p_madd.add_argument(
            "--category",
            default="general",
            choices=_memory_categories,
            help="Category",
        )
        p_madd.add_argument("--tags", default=None, help="Comma-separated tags")
        p_madd.add_argument(
            "--author",
            default=None,
            help="Author name (defaults to HERMES_PROFILE or 'user')",
        )
        p_madd.add_argument("--task", default=None, help="Associated task ID")
        p_madd.add_argument(
            "--role-scope",
            default="all",
            choices=[
                "all",
                "zf-builder",
                "zf-reviewer",
                "zf-orchestrator",
                "zf-goldfish",
            ],
            help="Target agent profile scope (default: all)",
        )
        p_madd.add_argument(
            "--scope-paths",
            default=None,
            help="Comma-separated repo-relative file paths anchored to this memory",
        )
        p_madd.add_argument(
            "--evidence-sha",
            default=None,
            help="Git commit SHA when this memory was verified",
        )
        p_madd.add_argument(
            "--supersedes",
            default=None,
            help="Existing memory ID to mark superseded by this new entry",
        )

        p_mdel = mem_subs.add_parser("delete", help="Delete a memory by ID")
        p_mdel.add_argument("memory_id", help="Memory ID")

        p_mref = mem_subs.add_parser(
            "reflect",
            help="Run Hindsight-style Reflect consolidation & Git staleness check on a board",
        )
        p_mref.add_argument("--board", required=True, help="Board slug")
        p_mref.add_argument(
            "--no-llm",
            action="store_true",
            help="Run deterministic Git staleness, dedup, and junk pruning only (0 tokens)",
        )
        p_mref.add_argument(
            "--dry-run",
            action="store_true",
            help="Preview proposed Reflect actions without modifying the database",
        )

        p_mstale = mem_subs.add_parser(
            "check-staleness",
            help="Run zero-token Git evidence_sha staleness check on a board",
        )
        p_mstale.add_argument("--board", required=True, help="Board slug")
        p_mstale.add_argument(
            "--dry-run",
            action="store_true",
            help="Report stale memories without updating status",
        )

        # migrate
        p_mig = subparsers.add_parser(
            "migrate", help="Run or inspect SQLite database migrations"
        )
        p_mig.add_argument(
            "--status",
            action="store_true",
            help="Show migration status without applying",
        )

        # setup-repo
        p_setupr = subparsers.add_parser(
            "setup-repo",
            help="Create P0 setup task to generate .zerofactory/precommit.sh for a board",
        )
        p_setupr.add_argument("--board", required=True, help="Board slug")
        p_setupr.add_argument(
            "--actor",
            default=None,
            help="Actor executing setup (defaults to HERMES_PROFILE or 'user')",
        )

        # setup-prestart
        p_setupps = subparsers.add_parser(
            "setup-prestart",
            help="Create P0 setup task to generate .zerofactory/prestart.sh for a board",
        )
        p_setupps.add_argument("--board", required=True, help="Board slug")
        p_setupps.add_argument(
            "--actor",
            default=None,
            help="Actor executing setup (defaults to HERMES_PROFILE or 'user')",
        )

        # setup-openwiki
        p_setupow = subparsers.add_parser(
            "setup-openwiki",
            help="Create P0 setup task to generate OpenWiki architecture documentation for a board",
        )
        p_setupow.add_argument("--board", required=True, help="Board slug")
        p_setupow.add_argument(
            "--actor",
            default=None,
            help="Actor executing setup (defaults to HERMES_PROFILE or 'user')",
        )

    def cmd_run(args: argparse.Namespace):
        init_db()
        action = getattr(args, "action", "list")

        if os.environ.get("ZEROFACTORY_PO_IDEATION") == "1":
            allowed_po_ideation = (
                action in ("list", "stats", "create")
                or not action
                or (
                    action == "board"
                    and (getattr(args, "board_action", "list") or "list") == "list"
                )
                or (
                    action == "memory"
                    and (getattr(args, "memory_action", "list") or "list") == "list"
                )
                or (
                    action == "cron"
                    and (getattr(args, "cron_action", "list") or "list")
                    in ("list", "get", "logs")
                )
            )
            if not allowed_po_ideation:
                print(
                    f"Error: CLI action '{action}' is blocked during PO Ideation sessions "
                    "(only read commands and 'create' are allowed).",
                    file=sys.stderr,
                )
                sys.exit(1)

        workflow_kind = (
            (os.environ.get("ZEROFACTORY_WORKFLOW_KIND") or "").strip().lower()
        )
        if workflow_kind == "auto_egm":
            blocked_auto_egm = (
                action in ("approve", "split", "move")
                or (
                    action == "memory" and getattr(args, "memory_action", None) == "add"
                )
                or (action == "update" and getattr(args, "status", None) is not None)
            )
            if blocked_auto_egm:
                print(
                    f"Error: CLI action '{action}' is blocked during Auto EGM sessions "
                    "(save specification via 'update <id> --specification ...' and exit 0).",
                    file=sys.stderr,
                )
                sys.exit(1)

        if action == "setup":
            force = getattr(args, "force", False)
            unattended = getattr(args, "unattended", False)
            res = ensure_zf_profiles(force=force)
            try:
                from .profile_manager import (
                    format_doctor_report,
                    get_hermes_home,
                    run_doctor,
                )
            except (ImportError, ValueError):
                from profile_manager import (  # type: ignore
                    format_doctor_report,
                    get_hermes_home,
                    run_doctor,
                )

            if unattended:
                import sqlite3
                import time as _time

                try:
                    from .dashboard.db import get_db_path
                except (ImportError, ValueError):
                    from dashboard.db import get_db_path  # type: ignore

                with sqlite3.connect(str(get_db_path()), timeout=5.0) as conn:
                    conn.execute(
                        "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                        ("allow_unattended_approvals", "true", int(_time.time())),
                    )
                    conn.commit()

            profiles_dir = get_hermes_home() / "profiles"
            print("\nZero Factory Profiles Setup:")
            if res["created"]:
                print(f"  ✓ Created:  {', '.join(res['created'])}")
            if res["updated"]:
                print(f"  ✓ Updated:  {', '.join(res['updated'])}")
            if res["existing"]:
                print(f"  ✓ Verified: {', '.join(res['existing'])}")
            print(f"All Zero Factory profiles are ready in {profiles_dir}/.")
            if unattended:
                print(
                    "  ✓ Enabled allow_unattended_approvals=true (headless workers will run with --yolo)."
                )
            print(format_doctor_report(run_doctor(use_cache=False)))

        elif action == "doctor":
            try:
                from .profile_manager import format_doctor_report, run_doctor
            except (ImportError, ValueError):
                from profile_manager import format_doctor_report, run_doctor  # type: ignore

            report = run_doctor(use_cache=False)
            print(format_doctor_report(report))
            if not report.get("ok"):
                sys.exit(1)

        elif action == "start":
            try:
                from .profile_manager import (
                    _load_zerofactory_settings,
                    check_setup_status,
                )
            except (ImportError, ValueError):
                from profile_manager import (  # type: ignore
                    _load_zerofactory_settings,
                    check_setup_status,
                )

            status = check_setup_status(use_cache=False)
            if not status.get("profiles_ready"):
                missing = ", ".join(status.get("missing_profiles") or [])
                print(
                    f"Zero Factory profiles are not set up ({missing}). Run 'hermes zerofactory setup' first."
                )
                sys.exit(1)

            if not _load_zerofactory_settings().get(
                "allow_unattended_approvals", False
            ):
                print(
                    "  ! Warning: allow_unattended_approvals is false. Headless workers may pause waiting for tool approval."
                )
                print(
                    "    Run 'hermes zerofactory setup --unattended' or enable it in Dashboard Settings for unattended runs."
                )

            import signal
            import time

            pid_path = get_dispatcher_pid_path()
            my_pid = str(os.getpid())
            try:
                pid_path.parent.mkdir(parents=True, exist_ok=True)
                pid_path.write_text(my_pid, encoding="utf-8")
            except OSError:
                pass

            start_background_dispatcher()
            stop_requested = False

            def _handle_stop(signum, frame):
                nonlocal stop_requested
                stop_requested = True

            signal.signal(signal.SIGINT, _handle_stop)
            signal.signal(signal.SIGTERM, _handle_stop)
            print("Zero Factory dispatcher started (foreground). Press Ctrl+C to stop.")
            try:
                while not stop_requested:
                    time.sleep(1.0)
            finally:
                stop_background_dispatcher()
                try:
                    if (
                        pid_path.exists()
                        and pid_path.read_text(encoding="utf-8").strip() == my_pid
                    ):
                        pid_path.unlink(missing_ok=True)
                except OSError:
                    pass
            print("Zero Factory dispatcher stopped.")

        elif action == "stop":
            in_proc_stopped = bool(stop_background_dispatcher())
            standalone = stop_standalone_dispatcher()
            if standalone.get("stopped"):
                suffix = " (SIGKILL)" if standalone.get("escalated") else ""
                print(
                    f"✓ Stopped standalone Zero Factory dispatcher (PID {standalone['pid']}){suffix}."
                )
            elif in_proc_stopped:
                print("✓ Stopped in-process Zero Factory dispatcher.")
            else:
                if standalone.get("stale_cleaned"):
                    print("Cleaned up stale dispatcher PID file.")
                print(
                    "No standalone Zero Factory dispatcher is running "
                    "(if running inside the gateway, use Dashboard Stop or 'hermes gateway restart')."
                )

            if getattr(args, "workers", False):
                res = stop_all_active_workers()
                tasks_stopped = res.get("tasks", [])
                scanners_stopped = res.get("scanners", [])
                pos_stopped = res.get("po_ideations", [])
                crons_stopped = res.get("custom_crons", [])
                total = (
                    len(tasks_stopped)
                    + len(scanners_stopped)
                    + len(pos_stopped)
                    + len(crons_stopped)
                )
                if total == 0:
                    print(
                        "No active workers, scanners, PO runs, or custom crons were running."
                    )
                else:
                    if tasks_stopped:
                        print(
                            f"✓ Stopped {len(tasks_stopped)} running task worker(s): {', '.join(tasks_stopped)}"
                        )
                    if scanners_stopped:
                        print(
                            f"✓ Stopped {len(scanners_stopped)} scanner(s): {', '.join(scanners_stopped)}"
                        )
                    if pos_stopped:
                        print(
                            f"✓ Stopped {len(pos_stopped)} PO ideation run(s): {', '.join(pos_stopped)}"
                        )
                    if crons_stopped:
                        print(
                            f"✓ Stopped {len(crons_stopped)} custom cron(s): {', '.join(crons_stopped)}"
                        )

        elif action == "sync-profiles":
            force = getattr(args, "force", False)
            res = ensure_zf_profiles(force=force, update_prompts=True)
            print("\nZero Factory Profiles Synced:")
            if res["updated"]:
                print(f"  ✓ Updated SOUL/Config: {', '.join(res['updated'])}")
            if res["created"]:
                print(f"  ✓ Created: {', '.join(res['created'])}")
            if res["existing"]:
                print(f"  ✓ Current: {', '.join(res['existing'])}")
            print()

        elif action == "list" or not action:
            res = _list_tasks(
                board=getattr(args, "board", None),
                repo=getattr(args, "repo", None),
                status=getattr(args, "status", None),
                assignee=getattr(args, "assignee", None),
            )
            tasks = res.get("tasks", [])
            print(f"\nZero Factory Kanban ({len(tasks)} tasks):")
            print(f"{'ID':<12} {'PRIO':<6} {'STATUS':<10} {'ASSIGNEE':<16} {'TITLE'}")
            print("-" * 75)
            for t in tasks:
                prio = t.get("priority", "P2")
                stat = t.get("status", "triage")
                asgn = t.get("assignee", "unassigned")
                title = t.get("title", "")
                if len(title) > 40:
                    title = title[:37] + "..."
                print(f"{t['id']:<12} {prio:<6} {stat:<10} {asgn:<16} {title}")
            print()

        elif action == "create":
            desc = args.description or ""
            desc_file = getattr(args, "description_file", None)
            if desc_file and os.path.isfile(desc_file):
                try:
                    desc = Path(desc_file).read_text(encoding="utf-8").strip()
                except Exception as e:
                    print(f"Warning: Failed to read --description-file: {e}")

            files_arg = getattr(args, "files", None)
            files_list = (
                [f.strip() for f in files_arg.split(",") if f.strip()]
                if files_arg
                else []
            )
            actor_val = getattr(args, "actor", None) or get_active_profile() or None
            target_repos_arg = getattr(args, "target_repos", None)
            target_repos_list = (
                [r.strip() for r in target_repos_arg.split(",") if r.strip()]
                if target_repos_arg
                else None
            )
            tags_arg = getattr(args, "tags", None)
            tags_list = (
                [t.strip() for t in tags_arg.split(",") if t.strip()]
                if tags_arg
                else None
            )
            # Explicit --source wins: Hermes >=1.0.8 terminal children no longer inherit
            # the launcher's ZEROFACTORY_* env, so the env check is only a fallback.
            source_arg = getattr(args, "source", None)
            is_po_ideation_env = (
                source_arg == "po_ideation"
                or os.environ.get("ZEROFACTORY_PO_IDEATION") == "1"
            )
            is_analytics_finding_src = source_arg == "session_analytics_finding"
            is_idle_scan_env = (
                source_arg == "idle_scanner"
                or os.environ.get("ZEROFACTORY_IDLE_SCAN") == "1"
            )
            create_status = (
                "triage"
                if (is_po_ideation_env or is_analytics_finding_src)
                else ("todo" if is_idle_scan_env else args.status)
            )
            create_priority = (
                "P3"
                if (is_po_ideation_env or is_analytics_finding_src)
                else args.priority
            )
            create_assignee = (
                "human"
                if (is_po_ideation_env or is_analytics_finding_src)
                else ("zf-builder" if is_idle_scan_env else args.assignee)
            )
            create_meta: Optional[Dict[str, Any]] = None
            if is_po_ideation_env:
                create_meta = {"source": "po_ideation"}
            elif is_analytics_finding_src:
                create_meta = {"source": "session_analytics_finding"}
            elif is_idle_scan_env:
                create_meta = {"source": "idle_scanner"}

            req = TaskCreate(
                title=args.title,
                description=desc,
                status=create_status,
                priority=create_priority,
                assignee=create_assignee,
                board_slug=args.board,
                repo_alias=getattr(args, "repo", None),
                target_repos=target_repos_list,
                parent_id=args.parent,
                files=files_list,
                category=getattr(args, "category", "bug-fix"),
                dedup_key=getattr(args, "dedup_key", None),
                tags=tags_list,
                actor=actor_val,
                metadata=create_meta,
            )
            try:
                res = _create_task(req)
            except Exception as e:
                err_msg = getattr(e, "detail", str(e))
                print(f"Error creating task: {err_msg}", file=sys.stderr)
                sys.exit(1)
            if res.get("duplicate"):
                print(
                    f"[Duplicate Skipped] {res.get('message', 'Task already exists')}"
                )
            else:
                print(f"Created task {res['id']}: {args.title}")

        elif action == "import-gh-issue":
            client = GitHubIssueClient(default_repo=getattr(args, "repo", None))
            actor = getattr(args, "actor", None) or get_active_profile() or "user"
            req_label = getattr(args, "label", "zerofactory")
            force = getattr(args, "force", False)
            sync_mode = getattr(args, "sync", False)

            try:
                if sync_mode or not getattr(args, "issue", None):
                    # Batch sync open issues with the AI investigation request label
                    repo_to_sync = getattr(args, "repo", None)
                    if not repo_to_sync:
                        try:
                            from scripts.setup_gh_issues import detect_repo_from_git

                            repo_to_sync = detect_repo_from_git(Path("."))
                        except Exception:
                            pass
                    if not repo_to_sync:
                        print(
                            "Error: Specify --repo owner/repo or run from a git repository with remote origin."
                        )
                        sys.exit(1)

                    print(
                        f"\nScanning {repo_to_sync} for open issues labeled '{req_label}'..."
                    )
                    issues_to_import = client.fetch_investigation_issues(
                        repo=repo_to_sync, label=req_label, state="open"
                    )
                    if not issues_to_import:
                        print(f"No open issues found with label '{req_label}'.\n")
                        return

                    print(
                        f"Found {len(issues_to_import)} issue(s) requested for AI investigation.\n"
                    )
                    imported_count = 0
                    duplicate_count = 0
                    for iss in issues_to_import:
                        if getattr(args, "type", None):
                            iss.issue_type = getattr(args, "type")
                        res = import_external_issue(
                            issue=iss,
                            board_slug=getattr(args, "board", None),
                            status=getattr(args, "status", "triage"),
                            priority=getattr(args, "priority", None),
                            assignee=getattr(args, "assignee", "human"),
                            actor=actor,
                        )
                        if res.get("duplicate"):
                            duplicate_count += 1
                            print(
                                f"  [Duplicate] {res['issue_key']}: {res['title']} ({res['id']})"
                            )
                        else:
                            imported_count += 1
                            print(
                                f"  ✓ Imported  {res['issue_key']} [{res['issue_type'].capitalize()}] -> {res['id']}: {res['title']}"
                            )

                    print(
                        f"\nSync complete: {imported_count} imported, {duplicate_count} skipped duplicates.\n"
                    )
                else:
                    issue = client.fetch_issue(
                        args.issue, repo=getattr(args, "repo", None)
                    )
                    # Check human request label
                    if not force and not issue.has_ai_request_label(
                        {req_label, "zerofactory", "ai-investigate", "ai-triage"}
                    ):
                        print(
                            f"\nError: GitHub issue #{issue.id} ('{issue.title}') lacks an explicit human AI investigation label "
                            f"(expected '{req_label}' or 'ai-investigate').",
                            file=sys.stderr,
                        )
                        print(
                            "Zero Factory only imports issues where a human explicitly requested AI investigation.\n"
                            f"Add the '{req_label}' label on GitHub, or pass --force to bypass this check.\n",
                            file=sys.stderr,
                        )
                        sys.exit(1)

                    if getattr(args, "type", None):
                        issue.issue_type = getattr(args, "type")

                    res = import_external_issue(
                        issue=issue,
                        board_slug=getattr(args, "board", None),
                        status=getattr(args, "status", "triage"),
                        priority=getattr(args, "priority", None),
                        assignee=getattr(args, "assignee", "human"),
                        actor=actor,
                    )
                    if res.get("duplicate"):
                        print(
                            f"\n[Duplicate Skipped] {res.get('message', 'Task already exists')}"
                        )
                        print(f"  Task ID:    {res['id']}")
                        print(
                            f"  Issue:      {res['issue_key']} ({res['issue_url']})\n"
                        )
                    else:
                        print(
                            f"\n✓ Successfully imported GitHub issue {res['issue_key']}"
                        )
                        print(f"  Task ID:    {res['id']}")
                        print(f"  Type:       {res['issue_type'].capitalize()}")
                        print(f"  Board:      {res['board_slug']}")
                        print(f"  Status:     {res['status']}")
                        print(f"  Assignee:   {res['assignee']}")
                        print(f"  Priority:   {res['priority']}")
                        print(f"  Title:      {res['title']}")
                        if res.get("issue_url"):
                            print(f"  URL:        {res['issue_url']}")
                        print()
            except Exception as e:
                print(
                    f"\nError importing GitHub issue: {e}\n",
                    file=sys.stderr,
                )
                sys.exit(1)

        elif action == "setup-gh-issues":
            board_slug = getattr(args, "board", None)
            actor_val = getattr(args, "actor", None) or get_active_profile() or "user"
            if board_slug:
                try:
                    from .dashboard.gh_issues_service import (
                        create_gh_issues_setup_task,
                    )
                except Exception:
                    from dashboard.gh_issues_service import (
                        create_gh_issues_setup_task,
                    )

                res = create_gh_issues_setup_task(board_slug, actor=actor_val)
                if res.get("ok"):
                    if res.get("already_exists"):
                        print(
                            f"✓ GitHub Issues setup task already active: {res.get('task_id')} ({res.get('status')})"
                        )
                    else:
                        print(
                            f"✓ Created P0 GitHub Issues setup task: {res.get('task_id')}"
                        )
                    print(
                        f"  Task '{res.get('task_id')}' will ship a PR with the aligned templates after precommit verification."
                    )
                else:
                    print(f"✗ Failed to initiate setup task: {res.get('error')}")
                return

            from scripts.setup_gh_issues import setup_github_issues

            target_path = Path(getattr(args, "path", None) or ".").resolve()
            repo_arg = getattr(args, "repo", None)
            create_labels = not getattr(args, "no_labels", False)

            print("\nZero Factory GitHub Issue Setup:")
            print(f"  Target Directory: {target_path}")

            res = setup_github_issues(
                repo_root=target_path,
                repo=repo_arg,
                create_labels=create_labels,
            )

            print("\n✓ Generated GitHub Issue Templates:")
            for t in res["templates"]:
                print(f"  - {t}")

            if res.get("label_results"):
                l_res = res["label_results"]
                if l_res.get("created"):
                    print(f"\n✓ Provisioned GitHub Labels in {res.get('target_repo')}:")
                    for lbl in l_res["created"]:
                        print(f"  ✓ {lbl}")
                if l_res.get("failed"):
                    print("\n⚠️ Label Provisioning Warnings:")
                    for err in l_res["failed"]:
                        print(f"  - {err}")
                if l_res.get("error"):
                    print(f"\n⚠️ {l_res['error']}")
            print(
                "\nSetup complete! Issues filed with the 'zerofactory' label can now be triaged by Zero Factory AI.\n"
            )

        elif action == "move":
            actor = getattr(args, "actor", None) or get_active_profile() or "user"
            reason = getattr(args, "reason", None)
            assignee = getattr(args, "assignee", None)
            req = TaskMove(
                status=args.status, actor=actor, reason=reason, assignee=assignee
            )
            res = _move_task(args.task_id, req)
            if res.get("ignored"):
                print(
                    f"Warning: Move for task {args.task_id} was ignored: {res.get('reason')}",
                    file=sys.stderr,
                )
                sys.exit(1)
            elif res.get("status") == "blocked" and reason:
                print(f"Moved task {args.task_id} to {args.status} (reason: {reason})")
            else:
                print(f"Moved task {args.task_id} to {args.status}")

        elif action == "split":
            actor = getattr(args, "actor", None) or get_active_profile() or "user"
            repos = (
                [r.strip() for r in args.repos.split(",") if r.strip()]
                if getattr(args, "repos", None)
                else None
            )
            res = _split_task(args.task_id, TaskSplitRequest(repos=repos, actor=actor))
            print(f"\n✓ Successfully split triage task {args.task_id}:")
            for t in res.get("created_tasks", []):
                print(
                    f"  - {t['id']} [{t['repo_alias']}]: {t['title']} → {t['status']} ({t['assignee']})"
                )
            print()

        elif action == "approve":
            actor = getattr(args, "actor", None) or get_active_profile() or "user"
            split_flag = bool(getattr(args, "split", False))
            res = _approve_task(
                args.task_id, TaskApproveRequest(split=split_flag, actor=actor)
            )
            if "created_tasks" in res:
                print(f"\n✓ Successfully approved & split triage task {args.task_id}:")
                for t in res.get("created_tasks", []):
                    print(
                        f"  - {t['id']} [{t['repo_alias']}]: {t['title']} → {t['status']} ({t['assignee']})"
                    )
                print()
            else:
                print(
                    f"\n✓ Successfully approved specification for task {args.task_id} → status {res.get('status')} ({res.get('assignee')})\n"
                )

        elif action == "reject":
            actor = getattr(args, "actor", None) or get_active_profile() or "user"
            feedback = getattr(args, "feedback", "")
            res = _reject_task(
                args.task_id, TaskRejectRequest(feedback=feedback, actor=actor)
            )
            print(
                f"\n✓ Revision requested for task {args.task_id} → status {res.get('status')} ({res.get('assignee')})\n"
            )

        elif action == "dismiss":
            actor = getattr(args, "actor", None) or get_active_profile() or "user"
            reason = getattr(args, "reason", "") or ""
            try:
                res = _dismiss_task(
                    args.task_id, TaskDismissRequest(reason=reason, actor=actor)
                )
                print(
                    f"\n✓ Dismissed task {args.task_id} (recorded rejected_proposal memory {res.get('memory_id')})\n"
                )
            except Exception as e:
                err_msg = getattr(e, "detail", str(e))
                print(
                    f"✗ Failed to dismiss task '{args.task_id}': {err_msg}",
                    file=sys.stderr,
                )
                sys.exit(1)

        elif action == "triage":
            actor = getattr(args, "actor", None) or get_active_profile() or "user"
            mode = getattr(args, "mode", "grill")
            res = _triage_task(args.task_id, _TaskTriageRequest(mode=mode, actor=actor))
            print(f"\n✓ {res.get('message', 'Task dispatched for triage')}\n")

        elif action == "update":
            status_val = getattr(args, "status", None)
            meta_val = None
            if getattr(args, "metadata", None):
                try:
                    meta_val = json.loads(args.metadata)
                except Exception as e:
                    print(f"Error parsing --metadata JSON: {e}", file=sys.stderr)
                    sys.exit(1)
            req = TaskUpdate(
                title=getattr(args, "title", None),
                description=getattr(args, "description", None),
                specification=getattr(args, "specification", None),
                assignee=getattr(args, "assignee", None),
                priority=getattr(args, "priority", None),
                metadata=meta_val,
            )
            res = _update_task(args.task_id, req)
            if status_val:
                # Status is a lifecycle transition — always via move_task so the
                # move semantics (flags, worker stop, dispatch trigger) apply.
                actor = getattr(args, "actor", None) or get_active_profile() or "user"
                _move_task(args.task_id, TaskMove(status=status_val, actor=actor))
            print(f"Updated task {args.task_id}")

        elif action == "block":
            # Delegate to `move_task` with the reason so the single shared
            # code path in dashboard/plugin_api.py records the "Blocked: ..."
            # comment — identical to `move <id> blocked --reason ...`.
            actor = getattr(args, "actor", None) or get_active_profile() or "user"
            req = TaskMove(status="blocked", actor=actor, reason=args.reason)
            _move_task(args.task_id, req)
            print(f"Task {args.task_id} marked as BLOCKED ({args.reason})")

        elif action == "comment":
            author = getattr(args, "author", None) or get_active_profile() or "user"
            _add_comment(args.task_id, CommentCreate(author=author, body=args.body))
            print(f"Added comment to task {args.task_id}")

        elif action == "stats":
            res = _get_stats()
            print("\nZero Factory Kanban Statistics:")
            print(f"  Total Tasks:     {res['total']}")
            print(f"  Active Worktrees: {res['active_worktrees']}")
            print("  Columns:")
            for col, count in res["columns"].items():
                print(f"    - {col.capitalize():<10}: {count}")
            print()

        elif action == "dispatch":
            res = _trigger_dispatch()
            print(f"Dispatch result: {res.get('message', res)}")

        elif action == "check-stuck":
            try:
                from .dispatcher import check_stuck_tasks, reap_stuck_tasks
            except Exception:
                from dispatcher import check_stuck_tasks, reap_stuck_tasks

            prev_task_to = os.environ.get("ZEROFACTORY_TASK_TIMEOUT_SECONDS")
            prev_inact_to = os.environ.get("ZEROFACTORY_INACTIVITY_TIMEOUT_SECONDS")
            try:
                if getattr(args, "timeout", None):
                    os.environ["ZEROFACTORY_TASK_TIMEOUT_SECONDS"] = str(args.timeout)
                if getattr(args, "inactivity", None):
                    os.environ["ZEROFACTORY_INACTIVITY_TIMEOUT_SECONDS"] = str(
                        args.inactivity
                    )

                tasks = check_stuck_tasks()
                target_task = getattr(args, "task", None)
                if target_task:
                    tasks = [t for t in tasks if t["id"] == target_task]

                print(f"\nZero Factory Running Tasks ({len(tasks)} running):")
                if not tasks:
                    print("  No tasks currently in 'running' state.\n")
                else:
                    print(
                        f"{'ID':<14} {'PID':<8} {'ALIVE':<6} {'RUNNING':<10} {'IDLE':<10} {'STATUS':<10} {'TITLE'}"
                    )
                    print("-" * 85)
                    for t in tasks:
                        t_id = t["id"]
                        pid = str(t.get("worker_pid") or "-")
                        alive = "yes" if t.get("is_alive") else "NO"
                        run_str = f"{t.get('running_seconds', 0)}s"
                        idle_str = f"{t.get('idle_seconds', 0)}s"
                        stuck_str = "STUCK ⚠️" if t.get("is_stuck") else "OK ✓"
                        title = t.get("title", "")
                        if len(title) > 32:
                            title = title[:29] + "..."
                        print(
                            f"{t_id:<14} {pid:<8} {alive:<6} {run_str:<10} {idle_str:<10} {stuck_str:<10} {title}"
                        )
                        if t.get("is_stuck") and t.get("stuck_reason"):
                            print(f"   ↳ Reason: {t['stuck_reason']}")
                    print()

                if getattr(args, "reap", False):
                    reap_res = reap_stuck_tasks(task_id=target_task)
                    reaped = reap_res.get("reaped_tasks", [])
                    if reaped:
                        print(f"✓ Reaped {len(reaped)} stuck task(s):")
                        for rt in reaped:
                            print(f"  - {rt['id']} ({rt['title']}): {rt['reason']}")
                    else:
                        print("✓ No stuck tasks needed reaping.")
                    print()
            finally:
                if prev_task_to is None:
                    os.environ.pop("ZEROFACTORY_TASK_TIMEOUT_SECONDS", None)
                else:
                    os.environ["ZEROFACTORY_TASK_TIMEOUT_SECONDS"] = prev_task_to
                if prev_inact_to is None:
                    os.environ.pop("ZEROFACTORY_INACTIVITY_TIMEOUT_SECONDS", None)
                else:
                    os.environ["ZEROFACTORY_INACTIVITY_TIMEOUT_SECONDS"] = prev_inact_to

        elif action == "recover":
            task_id = args.task_id
            guidance = getattr(args, "guidance", None)
            actor = getattr(args, "actor", None) or get_active_profile() or "user"
            try:
                res = _recover_task(
                    task_id=task_id,
                    req=TaskRecoverRequest(guidance=guidance, actor=actor),
                )
                print(f"✓ Recovered task '{task_id}' back to todo for zf-builder.")
                if guidance:
                    print(f"  Guidance: {guidance}")
                rec_cnt = res.get("orchestrator_recovery_count", 0)
                print(f"  Orchestrator recovery attempts: {rec_cnt}/1")
            except Exception as e:
                err_msg = getattr(e, "detail", str(e))
                print(f"✗ Failed to recover task '{task_id}': {err_msg}")
                sys.exit(1)

        elif action == "report-bug":
            task_id = args.task_id
            title = args.title
            body = getattr(args, "body", None)
            actor = getattr(args, "actor", None) or get_active_profile() or "user"
            create_issue = getattr(args, "create_issue", None)
            try:
                res = _report_task_bug(
                    task_id=task_id,
                    req=TaskReportBugRequest(
                        title=title, body=body, actor=actor, create_issue=create_issue
                    ),
                )
                if res.get("ok"):
                    if res.get("duplicate"):
                        print(
                            f"⚠️ Duplicate open issue found on {ZEROFACTORY_REPO}: {res.get('issue_url')}"
                        )
                    elif res.get("issue_url"):
                        print(
                            f"✓ Zero Factory defect reported to {ZEROFACTORY_REPO}: {res.get('issue_url')}"
                        )
                    else:
                        print(
                            f"✓ Zero Factory defect recorded locally for task '{task_id}' (GitHub issue creation skipped)."
                        )
                        print(
                            "  Tip: pass --create-issue to publish this defect to hotcode-dev/zerofactory."
                        )
                    print(f"  Task '{task_id}' moved to blocked awaiting platform fix.")
                else:
                    print(
                        f"✗ Failed to report bug: {res.get('error', 'unknown error')}"
                    )
                    sys.exit(1)
            except Exception as e:
                err_msg = getattr(e, "detail", str(e))
                print(f"✗ Error reporting Zero Factory bug: {err_msg}")
                sys.exit(1)

        elif action == "request-feature":
            task_id = getattr(args, "task_id", None)
            board_slug = getattr(args, "board", None)
            title = args.title
            body = getattr(args, "body", None)
            actor = getattr(args, "actor", None) or get_active_profile() or "user"
            create_issue = getattr(args, "create_issue", None)
            try:
                if task_id:
                    res = _request_task_feature(
                        task_id=task_id,
                        req=TaskRequestFeatureRequest(
                            title=title,
                            body=body,
                            board_slug=board_slug,
                            actor=actor,
                            create_issue=create_issue,
                        ),
                    )
                else:
                    try:
                        from .dashboard.routes.tasks import (
                            create_zerofactory_feature_request,
                        )
                    except (ImportError, ValueError):
                        from dashboard.routes.tasks import (  # type: ignore
                            create_zerofactory_feature_request,
                        )
                    res = create_zerofactory_feature_request(
                        title=title,
                        body=body,
                        task_id=None,
                        board_slug=board_slug,
                        actor=actor,
                        create_issue=create_issue,
                    )
                if res.get("ok"):
                    if res.get("duplicate"):
                        print(
                            f"⚠️ Duplicate open issue found on {ZEROFACTORY_REPO}: {res.get('issue_url')}"
                        )
                    elif res.get("issue_url"):
                        print(
                            f"✓ Zero Factory feature request filed on {ZEROFACTORY_REPO}: {res.get('issue_url')}"
                        )
                    else:
                        print(
                            f"✓ Zero Factory feature request recorded locally: '{title}' (GitHub issue creation skipped)."
                        )
                        print(
                            "  Tip: enable 'Auto-Create GitHub Issues' in Settings or pass --create-issue to publish."
                        )
                else:
                    print(
                        f"✗ Failed to file feature request: {res.get('error', 'unknown error')}"
                    )
                    sys.exit(1)
            except Exception as e:
                err_msg = getattr(e, "detail", str(e))
                print(f"✗ Error filing Zero Factory feature request: {err_msg}")
                sys.exit(1)

        elif action == "record-analytics":
            raw_json = getattr(args, "json_text", None)
            json_file = getattr(args, "json_file", None)
            if json_file:
                try:
                    raw_json = Path(json_file).read_text(encoding="utf-8")
                except Exception as e:
                    print(f"✗ Could not read --json-file '{json_file}': {e}")
                    sys.exit(1)
            if not raw_json or not raw_json.strip():
                print(
                    "✗ Must provide --json or --json-file with analytics report JSON."
                )
                sys.exit(1)
            try:
                parsed = json.loads(raw_json)
                if not isinstance(parsed, dict):
                    raise ValueError("JSON payload must be an object")
            except Exception as e:
                print(f"✗ Invalid analytics JSON: {e}")
                sys.exit(1)
            try:
                try:
                    from .dashboard.summary_service import (
                        record_session_analytics_report,
                    )
                except (ImportError, ValueError):
                    from dashboard.summary_service import (  # type: ignore
                        record_session_analytics_report,
                    )
                actor = (
                    getattr(args, "actor", None)
                    or get_active_profile()
                    or "zf-orchestrator"
                )
                res = record_session_analytics_report(
                    board_slug=getattr(args, "board", None) or parsed.get("board_slug"),
                    task_id=getattr(args, "task_id", None) or parsed.get("task_id"),
                    window_hours=getattr(args, "window_hours", None)
                    or parsed.get("window_hours"),
                    headline=str(parsed.get("headline") or ""),
                    summary_markdown=str(parsed.get("summary_markdown") or ""),
                    findings=parsed.get("findings")
                    if isinstance(parsed.get("findings"), list)
                    else [],
                    model=getattr(args, "model", None) or parsed.get("model"),
                    actor=actor,
                )
                if res.get("ok"):
                    rep = res.get("report") or {}
                    print(
                        f"✓ Saved AI Session Analytics report #{rep.get('id')}: {rep.get('headline')}"
                    )
                else:
                    print(
                        f"✗ Failed to record analytics report: {res.get('error', 'unknown error')}"
                    )
                    sys.exit(1)
            except Exception as e:
                err_msg = getattr(e, "detail", str(e))
                print(f"✗ Error recording analytics report: {err_msg}")
                sys.exit(1)

        elif action == "cron":
            cron_act = getattr(args, "cron_action", "list") or "list"
            as_json = bool(getattr(args, "as_json", False))

            def _read_opt_file(
                val: Optional[str], file_path: Optional[str]
            ) -> Optional[str]:
                if file_path:
                    p = Path(file_path).expanduser()
                    if not p.is_file():
                        raise ValueError(f"File not found: {file_path}")
                    return p.read_text(encoding="utf-8")
                return val

            if cron_act == "list":
                jobs = list_builtin_jobs()
                b_filter = getattr(args, "board", None)
                c_filter = getattr(args, "category", None)
                custom_only = bool(getattr(args, "custom_only", False))
                if custom_only:
                    jobs = [j for j in jobs if j.get("category") == "custom"]
                if c_filter:
                    cf = str(c_filter).strip().lower()
                    jobs = [
                        j for j in jobs if str(j.get("category") or "").lower() == cf
                    ]
                if b_filter:
                    bf = str(b_filter).strip()
                    if bf.lower() == "global":
                        jobs = [
                            j
                            for j in jobs
                            if not j.get("board_slug")
                            and j.get("category") in ("core", "custom")
                            and not (j.get("category") != "custom" and j.get("workdir"))
                        ]
                    else:
                        jobs = [
                            j
                            for j in jobs
                            if j.get("board_slug") == bf
                            or (
                                j.get("category") != "custom" and j.get("workdir") == bf
                            )
                        ]
                if as_json:
                    print(
                        json.dumps(
                            {"ok": True, "count": len(jobs), "jobs": jobs}, indent=2
                        )
                    )
                else:
                    print("\nZero Factory Cron Jobs:")
                    print(
                        f"{'ID':<38} {'CAT':<10} {'BOARD':<14} {'SCHEDULE':<24} {'STATE':<10} {'LAST STATUS':<12} {'LAST RUN'}"
                    )
                    print("-" * 124)
                    for j in jobs:
                        jid = str(j.get("id") or "-")
                        cat = str(j.get("category") or "-")
                        if cat == "custom" and j.get("kind"):
                            cat = f"custom:{j['kind']}"
                        brd = str(
                            j.get("board_slug")
                            or (
                                j.get("workdir")
                                if j.get("category") != "custom"
                                else ""
                            )
                            or "global"
                        )
                        sch = j.get("schedule_display")
                        if not sch:
                            raw_sch = j.get("schedule")
                            if isinstance(raw_sch, dict):
                                sch = (
                                    raw_sch.get("cron")
                                    or raw_sch.get("expr")
                                    or (
                                        f"every {raw_sch['minutes']}m"
                                        if "minutes" in raw_sch
                                        else str(raw_sch)
                                    )
                                )
                            else:
                                sch = str(raw_sch or "-")
                        st = str(j.get("state") or "scheduled")
                        ls = str(j.get("last_status") or "-")
                        lr = str(j.get("last_run_at") or "-")
                        print(
                            f"{jid:<38} {cat:<10} {brd:<14} {str(sch):<24} {st:<10} {ls:<12} {lr}"
                        )
            elif cron_act == "get":
                jid = args.job_id
                job = _get_custom_cron(jid) if _is_custom_cron_id(jid) else None
                if job is None:
                    for item in list_builtin_jobs():
                        if item.get("id") == jid:
                            job = item
                            break
                if job is None:
                    msg = f"Cron job '{jid}' not found"
                    if as_json:
                        print(json.dumps({"ok": False, "error": msg}))
                    else:
                        print(f"✗ {msg}", file=sys.stderr)
                    sys.exit(1)
                if as_json:
                    print(json.dumps({"ok": True, "job": job}, indent=2))
                else:
                    print(json.dumps(job, indent=2))
            elif cron_act == "create":
                try:
                    script_val = _read_opt_file(
                        getattr(args, "script", ""),
                        getattr(args, "script_file", None),
                    )
                    prompt_val = _read_opt_file(
                        getattr(args, "prompt", ""),
                        getattr(args, "prompt_file", None),
                    )
                    int_min = getattr(args, "interval_minutes", None)
                    int_hr = getattr(args, "interval_hours", None)
                    cron_expr = getattr(args, "cron_expr", None)
                    if int_min is None and int_hr is not None:
                        int_min = int(int_hr) * 60
                    sched_kind = "cron" if cron_expr else "interval"
                    if sched_kind == "interval" and int_min is None:
                        raise ValueError(
                            "Specify --interval-minutes, --interval-hours, or --cron"
                        )
                    actor = (
                        getattr(args, "created_by", None)
                        or get_active_profile()
                        or "cli"
                    )
                    payload = {
                        "id": getattr(args, "cron_id", None),
                        "name": args.name,
                        "description": getattr(args, "description", "") or "",
                        "board_slug": getattr(args, "board", None),
                        "kind": getattr(args, "kind", "script"),
                        "schedule_kind": sched_kind,
                        "interval_minutes": int_min,
                        "cron_expr": cron_expr,
                        "script": script_val or "",
                        "prompt": prompt_val or "",
                        "profile": getattr(args, "profile", "zf-orchestrator"),
                        "workdir": getattr(args, "workdir", "") or "",
                        "script_timeout_seconds": getattr(args, "script_timeout", 120),
                        "llm_timeout_seconds": getattr(args, "llm_timeout", 3600),
                        "max_turns": getattr(args, "max_turns", None),
                        "enabled": not bool(getattr(args, "disabled", False)),
                        "created_by": actor,
                    }
                    job = _create_custom_cron(payload)
                    if as_json:
                        print(json.dumps({"ok": True, "job": job}, indent=2))
                    else:
                        print(
                            f"✓ Created custom cron '{job['id']}' ({job['kind']}, {job['schedule_display']})"
                        )
                except Exception as e:
                    if as_json:
                        print(json.dumps({"ok": False, "error": str(e)}))
                    else:
                        print(f"✗ Failed to create custom cron: {e}", file=sys.stderr)
                    sys.exit(1)
            elif cron_act == "update":
                try:
                    jid = args.job_id
                    patch: Dict[str, Any] = {}
                    if getattr(args, "name", None) is not None:
                        patch["name"] = args.name
                    if getattr(args, "description", None) is not None:
                        patch["description"] = args.description
                    if getattr(args, "board", None) is not None:
                        patch["board_slug"] = args.board
                    if getattr(args, "clear_board", False):
                        patch["board_slug"] = None
                        patch["clear_board"] = True
                    if getattr(args, "kind", None) is not None:
                        patch["kind"] = args.kind
                    if getattr(args, "cron_expr", None) is not None:
                        patch["schedule_kind"] = "cron"
                        patch["cron_expr"] = args.cron_expr
                    if getattr(args, "interval_minutes", None) is not None:
                        patch["schedule_kind"] = "interval"
                        patch["interval_minutes"] = args.interval_minutes
                        patch["minutes"] = args.interval_minutes
                    elif getattr(args, "interval_hours", None) is not None:
                        patch["schedule_kind"] = "interval"
                        patch["interval_hours"] = args.interval_hours
                        patch["interval_minutes"] = int(args.interval_hours) * 60
                        patch["minutes"] = int(args.interval_hours) * 60
                    script_val = _read_opt_file(
                        getattr(args, "script", None),
                        getattr(args, "script_file", None),
                    )
                    if script_val is not None:
                        patch["script"] = script_val
                    prompt_val = _read_opt_file(
                        getattr(args, "prompt", None),
                        getattr(args, "prompt_file", None),
                    )
                    if prompt_val is not None:
                        patch["prompt"] = prompt_val
                    if getattr(args, "profile", None) is not None:
                        patch["profile"] = args.profile
                    if getattr(args, "workdir", None) is not None:
                        patch["workdir"] = args.workdir
                    if getattr(args, "script_timeout", None) is not None:
                        patch["script_timeout_seconds"] = args.script_timeout
                    if getattr(args, "llm_timeout", None) is not None:
                        patch["llm_timeout_seconds"] = args.llm_timeout
                    if getattr(args, "max_turns", None) is not None:
                        patch["max_turns"] = args.max_turns
                    if getattr(args, "clear_max_turns", False):
                        patch["max_turns"] = None
                        patch["clear_max_turns"] = True
                    if getattr(args, "enable", False):
                        patch["enabled"] = True
                    elif getattr(args, "disable", False):
                        patch["enabled"] = False
                    if getattr(args, "created_by", None) is not None:
                        patch["created_by"] = args.created_by
                    res = _update_cron_job(jid, patch)
                    if as_json:
                        print(json.dumps(res, indent=2))
                    else:
                        print(f"✓ Updated cron job '{jid}'")
                except Exception as e:
                    if as_json:
                        print(json.dumps({"ok": False, "error": str(e)}))
                    else:
                        print(f"✗ Failed to update cron job: {e}", file=sys.stderr)
                    sys.exit(1)
            elif cron_act == "delete":
                try:
                    res = _delete_custom_cron(args.job_id)
                    if as_json:
                        print(json.dumps(res, indent=2))
                    else:
                        print(f"✓ Deleted custom cron '{args.job_id}'")
                except Exception as e:
                    if as_json:
                        print(json.dumps({"ok": False, "error": str(e)}))
                    else:
                        print(f"✗ Failed to delete cron job: {e}", file=sys.stderr)
                    sys.exit(1)
            elif cron_act in ("enable", "disable"):
                target_enabled = cron_act == "enable"
                try:
                    res = _toggle_cron_job(args.job_id, target_enabled)
                    if as_json:
                        print(json.dumps(res, indent=2))
                    else:
                        verb = "Enabled" if target_enabled else "Disabled"
                        print(f"✓ {verb} cron job '{args.job_id}'")
                except Exception as e:
                    if as_json:
                        print(json.dumps({"ok": False, "error": str(e)}))
                    else:
                        print(f"✗ Failed to {cron_act} cron job: {e}", file=sys.stderr)
                    sys.exit(1)
            elif cron_act == "run":
                wait_flag = bool(getattr(args, "wait", False))
                try:
                    res = trigger_builtin_job(args.job_id, wait=wait_flag)
                except TypeError:
                    res = trigger_builtin_job(args.job_id)
                if as_json:
                    print(json.dumps(res, indent=2))
                elif res.get("ok"):
                    print(f"✓ {res.get('message')}")
                else:
                    print(
                        f"✗ Failed to trigger job: {res.get('error')}", file=sys.stderr
                    )
                if not res.get("ok"):
                    sys.exit(1)
            elif cron_act == "logs":
                res = _get_cron_run_logs(
                    args.job_id,
                    limit=getattr(args, "limit", 15),
                    tail_lines=getattr(args, "tail", 80),
                )
                if as_json:
                    print(json.dumps(res, indent=2))
                else:
                    print(f"\nRecent runs for {args.job_id} ({res.get('count', 0)}):")
                    for r in res.get("runs", []):
                        ts = r.get("started_at_iso") or "-"
                        st = r.get("status") or "-"
                        det = (r.get("details") or "").replace("\n", " ")[:120]
                        print(f"  [{ts}] {st:<10} {det}")
                    if res.get("log_tail"):
                        print(f"\n--- Log Tail ({res.get('log_path')}) ---")
                        print(res["log_tail"])
                    elif res.get("last_output"):
                        print("\n--- Last Output ---")
                        print(res["last_output"])

        elif action == "board":
            b_act = getattr(args, "board_action", "list") or "list"
            if b_act == "list":
                res = _list_boards()
                boards = res.get("boards", [])
                print(f"\nZero Factory Boards ({len(boards)}):")
                print(
                    f"{'SLUG':<32} {'STATUS':<8} {'TASKS':<8} {'RUNNING':<8} {'MAX RUN':<8} {'QUALITY':<10} {'GIT URL'}"
                )
                print("-" * 115)
                for b in boards:
                    b_status = "active" if b.get("enabled", True) else "paused"
                    print(
                        f"{b['slug']:<32} {b_status:<8} {b.get('task_count', 0):<8} {b.get('running_count', 0):<8} {b.get('max_concurrent_running', 1):<8} {b.get('quality_mode', 'default'):<10} {b.get('git_url', '')}"
                    )
                print()
            elif b_act == "create":
                auto_egm_arg = getattr(args, "auto_egm", None)
                skip_ci_arg = getattr(args, "skip_ci", None)
                req = BoardCreate(
                    slug=getattr(args, "slug", None),
                    git_url=args.git_url,
                    description=args.description,
                    architecture=getattr(args, "architecture", "") or "",
                    target_branch=getattr(args, "target_branch", "") or "",
                    auto_setup_precommit=getattr(args, "setup_precommit", False),
                    auto_setup_prestart=getattr(args, "setup_prestart", False),
                    quality_mode=getattr(args, "quality_mode", "default") or "default",
                    auto_egm_enabled=(auto_egm_arg == "on")
                    if auto_egm_arg is not None
                    else None,
                    skip_ci_commits=(skip_ci_arg == "on")
                    if skip_ci_arg is not None
                    else False,
                )
                res = _create_board(req)
                slug = res.get("slug")
                setup_notes = []
                if res.get("setup_task_id"):
                    setup_notes.append(
                        f"precommit setup task '{res.get('setup_task_id')}'"
                    )
                if res.get("prestart_setup_task_id"):
                    setup_notes.append(
                        f"prestart setup task '{res.get('prestart_setup_task_id')}'"
                    )
                if setup_notes:
                    print(
                        f"✓ Created board '{slug}' and initiated {' and '.join(setup_notes)}."
                    )
                else:
                    print(f"✓ Created board: {slug}")
            elif b_act == "update":
                up_kwargs = {}
                if getattr(args, "description", None) is not None:
                    up_kwargs["description"] = args.description
                if getattr(args, "target_branch", None) is not None:
                    up_kwargs["target_branch"] = args.target_branch
                if getattr(args, "architecture", None) is not None:
                    up_kwargs["architecture"] = args.architecture
                if getattr(args, "quality_mode", None) is not None:
                    up_kwargs["quality_mode"] = args.quality_mode
                if getattr(args, "auto_egm", None) is not None:
                    up_kwargs["auto_egm_enabled"] = args.auto_egm == "on"
                if getattr(args, "skip_ci", None) is not None:
                    up_kwargs["skip_ci_commits"] = args.skip_ci == "on"
                res = _update_board(args.slug, _BoardUpdate(**up_kwargs))
                print(f"✓ Updated board '{args.slug}'.")
            elif b_act == "disable":
                res = _update_board(args.slug, _BoardUpdate(enabled=False))
                stopped = res.get("stopped_tasks") or []
                if stopped:
                    print(
                        f"✓ Disabled board '{args.slug}' (stopped {len(stopped)} running task(s): {', '.join(stopped)})."
                    )
                else:
                    print(f"✓ Disabled board '{args.slug}'.")
            elif b_act == "enable":
                _update_board(args.slug, _BoardUpdate(enabled=True))
                print(f"✓ Enabled board '{args.slug}'.")
            elif b_act == "delete":
                res = _delete_board(args.slug)
                print(
                    f"✓ Deleted board '{args.slug}' and cleared associated cron scanner job."
                )

        elif action == "memory":
            m_act = getattr(args, "memory_action", "list") or "list"
            if m_act == "list":
                res = _list_memories(
                    slug=args.board,
                    category=getattr(args, "category", None),
                    status=getattr(args, "status", None),
                    q=getattr(args, "query", None),
                )
                memories = res.get("memories", [])
                print(
                    f"\nRepository Memories for '{args.board}' ({len(memories)} entries):"
                )
                print(
                    f"{'ID':<14} {'STATUS':<15} {'CATEGORY':<14} {'ROLE':<14} {'CONTENT'}"
                )
                print("-" * 95)
                for m in memories:
                    st = m.get("status", "active")
                    cat = m.get("category", "general")
                    role_s = m.get("role_scope", "all")
                    content = m.get("content", "").replace("\n", " ")
                    if len(content) > 45:
                        content = content[:42] + "..."
                    print(f"{m['id']:<14} {st:<15} {cat:<14} {role_s:<14} {content}")
                print()
            elif m_act == "add":
                tag_list = (
                    [t.strip() for t in args.tags.split(",") if t.strip()]
                    if getattr(args, "tags", None)
                    else []
                )
                scope_paths = (
                    [p.strip() for p in args.scope_paths.split(",") if p.strip()]
                    if getattr(args, "scope_paths", None)
                    else []
                )
                author = getattr(args, "author", None) or get_active_profile() or "user"
                content = (args.content or "").strip()
                if len(content) > _MEMORY_CONTENT_MAX_LENGTH:
                    print(
                        f"✗ Memory content is {len(content)} chars; "
                        f"the maximum allowed is {_MEMORY_CONTENT_MAX_LENGTH} (API rejects it with 422)."
                    )
                    return
                if not content:
                    print("✗ Memory content must not be empty.")
                    return
                try:
                    req = MemoryCreate(
                        category=args.category,
                        content=args.content,
                        tags=tag_list,
                        author=author,
                        task_id=getattr(args, "task", None),
                        role_scope=getattr(args, "role_scope", "all") or "all",
                        scope_paths=scope_paths,
                        evidence_sha=getattr(args, "evidence_sha", None),
                        supersedes=getattr(args, "supersedes", None),
                    )
                except Exception as e:
                    print(f"✗ Invalid memory payload: {e}")
                    return
                res = _create_memory(args.board, req)
                mem = res.get("memory", {})
                print(
                    f"✓ Added memory {mem.get('id')} to board '{args.board}' [{mem.get('category')}]."
                )
            elif m_act == "delete":
                res = _delete_memory(args.memory_id)
                print(f"✓ Deleted memory '{args.memory_id}'.")
            elif m_act == "reflect":
                from dashboard.db import get_db_conn as _mem_db_conn
                from dashboard.memory_service import reflect_board_memories

                use_llm = not bool(getattr(args, "no_llm", False))
                dry_run = bool(getattr(args, "dry_run", False))
                with _mem_db_conn() as _mc:
                    res = reflect_board_memories(
                        _mc, args.board, use_llm=use_llm, dry_run=dry_run
                    )
                    if not dry_run:
                        _mc.commit()
                st = res.get("staleness", {})
                mode_tag = " (DRY RUN)" if dry_run else ""
                print(
                    f"✓ Memory Reflect{mode_tag} for '{args.board}': "
                    f"checked={st.get('checked', 0)}, flagged_stale={st.get('flagged_stale', 0)}, "
                    f"deterministic_actions={len(res.get('deterministic', {}).get('applied', []))}, "
                    f"llm_actions={len(res.get('llm', {}).get('applied', []))}"
                )
                if res.get("llm", {}).get("error"):
                    print(f"  (note) LLM reflect skipped: {res['llm']['error']}")
            elif m_act == "check-staleness":
                from dashboard.db import get_db_conn as _mem_db_conn
                from dashboard.memory_service import check_memory_staleness

                dry_run = bool(getattr(args, "dry_run", False))
                with _mem_db_conn() as _mc:
                    res = check_memory_staleness(_mc, args.board, dry_run=dry_run)
                    if not dry_run:
                        _mc.commit()
                print(
                    f"✓ Staleness check for '{args.board}': "
                    f"checked={res.get('checked', 0)}, flagged_stale={res.get('flagged_stale', 0)}"
                )
                for sid in res.get("stale_ids", []):
                    print(f"  - {sid} -> needs_reverify")

        elif action == "migrate":
            try:
                from .migrations.runner import get_migration_status, run_migrations
            except Exception:
                from migrations.runner import get_migration_status, run_migrations

            if getattr(args, "status", False):
                statuses = get_migration_status()
                print("\nZero Factory Migration Status:")
                print(f"  {'Version':<35} {'Status':<12} {'Applied At'}")
                print("  " + "-" * 65)
                for s in statuses:
                    st = "Applied" if s["applied"] else "Pending"
                    applied_str = (
                        time.strftime(
                            "%Y-%m-%d %H:%M:%S", time.localtime(s["applied_at"])
                        )
                        if s["applied_at"]
                        else "-"
                    )
                    print(f"  {s['version']:<35} {st:<12} {applied_str}")
                print()
            else:
                applied = run_migrations()
                if applied:
                    print(f"\nSuccessfully applied {len(applied)} migration(s):")
                    for m in applied:
                        print(f"  ✓ {m}")
                    print()
                else:
                    print("Database is up to date (no pending migrations).")

        elif action == "setup-repo":
            _run_board_setup_action(args, "precommit")

        elif action == "setup-prestart":
            _run_board_setup_action(args, "prestart")

        elif action == "setup-openwiki":
            _run_board_setup_action(args, "openwiki")

    if hasattr(ctx, "register_cli_command"):
        ctx.register_cli_command(
            name="zerofactory",
            help="Zero Factory multi-agent software factory & Kanban",
            setup_fn=cmd_setup,
            handler_fn=cmd_run,
        )

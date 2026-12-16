"""Guard tests for the verified-dead parameter removal (zf-hdz-89f8c38d).

Each parameter below was declared in a signature but NEVER read in the
function body, so callers' values were silently discarded. The removal is
behavior-neutral; these guards pin the live signatures via ``inspect`` so
the dead interface cannot silently reappear, and assert the kept adjacent
structure (resolve_task_session_progress' own backfill logic, the sync
endpoint's real query params, and the separately-named dispatcher/worktree.py
resolver) survived the deletion.
"""

import inspect

from dashboard import memory_service, session_service
from dashboard.routes.boards import (
    import_board_gh_issue_endpoint,
    sync_board_gh_issues_endpoint,
)
from dispatcher import worktree as dispatcher_worktree
from dispatcher.scheduler import _package_and_open_pr, _poll_pr_and_route_review


def _params(fn) -> list[str]:
    return list(inspect.signature(fn).parameters)


# --- 1. session_service._compute_stuck_status: dead `started_at` param ------


def test_compute_stuck_status_has_no_started_at_param():
    params = _params(session_service._compute_stuck_status)
    assert "started_at" not in params
    assert params == ["task", "is_alive", "worker_pid", "last_active", "log_path"]


# --- 2. session_service.resolve_task_all_sessions: dead `backfill` param ----


def test_resolve_task_all_sessions_has_no_backfill_param():
    assert _params(session_service.resolve_task_all_sessions) == ["task"]


def test_resolve_task_session_progress_keeps_own_backfill():
    # The forwarded value was dead, but resolve_task_session_progress uses its
    # OWN backfill for session synthesis — that logic must survive untouched.
    assert "backfill" in _params(session_service.resolve_task_session_progress)


# --- 3. memory_service.resolve_board_repo_path: dead `conn` param -----------


def test_memory_resolve_board_repo_path_has_no_conn_param():
    assert _params(memory_service.resolve_board_repo_path) == ["board_slug"]


def test_dispatcher_worktree_resolver_is_untouched():
    # Same-named but DIFFERENT function (documented collision): takes a board
    # dict and is explicitly out of scope for this removal.
    assert _params(dispatcher_worktree.resolve_board_repo_path)[0] == "board"
    assert (
        dispatcher_worktree.resolve_board_repo_path
        is not memory_service.resolve_board_repo_path
    )


# --- 4. boards.sync_board_gh_issues_endpoint: no-op `force` query param -----


def test_sync_gh_issues_endpoint_has_no_force_param():
    # FastAPI derives the query-param schema from this signature, so removing
    # `force` here also removes the misleading `?force=` from the OpenAPI spec.
    params = _params(sync_board_gh_issues_endpoint)
    assert "force" not in params
    assert params == ["slug", "repo_alias", "label"]


def test_import_gh_issue_endpoint_still_reads_body_force():
    # Out-of-scope carve-out: the import endpoint's `force` comes from the
    # request BODY (req.get("force")), not a query param — it must remain.
    assert 'req.get("force"' in inspect.getsource(import_board_gh_issue_endpoint)


# --- 5. scripts.zf_openwiki_gate.create_openwiki_task: dead `repo_dir` ------


def test_create_openwiki_task_has_no_repo_dir_param():
    # Load by file path (tests/unit/scripts/test_zf_openwiki_gate.py pattern):
    # a bare ``import scripts.zf_openwiki_gate`` resolves via sys.path, and
    # earlier tests' gate bootstrap leaves stale zerofactory checkout roots in
    # front of this worktree — which would pin the OLD signature.
    import importlib.util
    from pathlib import Path

    gate_path = (
        Path(__file__).resolve().parent.parent.parent
        / "scripts"
        / "zf_openwiki_gate.py"
    )
    spec = importlib.util.spec_from_file_location(
        "zf_openwiki_gate_deadparam_guard", gate_path
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    params = _params(mod.create_openwiki_task)
    assert "repo_dir" not in params
    assert params == ["board_slug", "diff_log", "repo_alias"]


# --- 6. scheduler._package_and_open_pr: cascade-orphaned `db_path` ----------


def test_package_and_open_pr_has_no_db_path_param():
    # Orphaned by the setup_worktree dead-param cleanup: the param's only body
    # read was the db_path argument of that call. Callers pass positionally, so
    # pin the full ordered list to also guard against positional shifts.
    params = _params(_package_and_open_pr)
    assert "db_path" not in params
    assert params == [
        "conn",
        "cursor",
        "row",
        "meta",
        "workspace_path",
        "repo_path",
        "board_slug",
        "tenant",
        "now",
    ]


# --- 7. worktree._handle_pr_conflict_from_github: `title`/`db_path` ---------


def test_handle_pr_conflict_from_github_has_no_title_or_db_path_params():
    # Same cascade: the setup_worktree call inside this function no longer
    # receives title/db_path, orphaning both params (titles carry no state
    # here — the PR author lives in metadata).
    params = _params(dispatcher_worktree._handle_pr_conflict_from_github)
    assert "title" not in params
    assert "db_path" not in params
    assert params == [
        "cursor",
        "task_id",
        "workspace_path",
        "repo_path",
        "tenant",
        "board_slug",
        "now",
    ]


# --- 8. scheduler._poll_pr_and_route_review: cascade-orphaned `db_path` -----


def test_poll_pr_and_route_review_has_no_db_path_param():
    # Orphaned by PR #141 + #143: the param's only body reads were the
    # db_path arguments of the setup_worktree and
    # _handle_pr_conflict_from_github calls inside this function. The prod
    # caller passes positionally, so pin the full ordered list to also guard
    # against positional shifts (a dropped/added arg would land `now` in the
    # wrong slot).
    params = _params(_poll_pr_and_route_review)
    assert "db_path" not in params
    assert params == [
        "conn",
        "cursor",
        "row",
        "meta",
        "workspace_path",
        "repo_path",
        "board_slug",
        "tenant",
        "now",
    ]

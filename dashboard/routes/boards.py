"""Zero Factory Dashboard — Board routes (/boards)."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

_PLUGIN_ROOT = str(Path(__file__).resolve().parent.parent.parent)
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)
_DASHBOARD_ROOT = str(Path(__file__).resolve().parent.parent)
if _DASHBOARD_ROOT not in sys.path:
    sys.path.insert(0, _DASHBOARD_ROOT)

from fastapi import APIRouter, HTTPException

try:
    from ..db import get_db_conn, init_db, parse_git_url
    from ..models import (
        BoardCreate,
        BoardRepoCreate,
        BoardRepoUpdate,
        BoardTestClone,
        BoardArchitectureUpdate,
        BoardUpdate,
    )
    from ..setup_common import get_repo_resolver
except (ImportError, ValueError):
    from db import get_db_conn, init_db, parse_git_url  # type: ignore
    from models import (  # type: ignore
        BoardCreate,
        BoardRepoCreate,
        BoardRepoUpdate,
        BoardTestClone,
        BoardArchitectureUpdate,
        BoardUpdate,
    )
    from setup_common import get_repo_resolver  # type: ignore

try:
    from ...paths import normalize_quality_mode  # type: ignore
except (ImportError, ValueError):
    from paths import normalize_quality_mode  # type: ignore

_log = logging.getLogger(__name__)

router = APIRouter()


def _get_repo_cloner():
    """Import ensure_board_repo_cloned safely."""
    try:
        from ...dispatcher.worktree import ensure_board_repo_cloned

        return ensure_board_repo_cloned
    except Exception:
        pass
    try:
        from dispatcher.worktree import ensure_board_repo_cloned  # type: ignore

        return ensure_board_repo_cloned
    except Exception:
        pass
    try:
        from dispatcher import ensure_board_repo_cloned  # type: ignore

        return ensure_board_repo_cloned
    except Exception:
        return None


def _attach_repo_clone_status(
    slug: str, repo_dict: dict[str, Any], resolver: Any
) -> dict[str, Any]:
    """Attach read-only local clone status (`is_cloned`, `local_path`) to a repo dict."""
    local_path: str | None = None
    git_url = (repo_dict.get("git_url") or "").strip()
    if resolver and git_url:
        try:
            p = resolver(
                {
                    "slug": slug,
                    "repo_alias": (repo_dict.get("repo_alias") or "").strip(),
                    "git_url": git_url,
                }
            )
            if p and p.is_dir() and (p / ".git").exists():
                local_path = str(p)
        except Exception:
            pass
    repo_dict["is_cloned"] = bool(local_path)
    repo_dict["local_path"] = local_path
    return repo_dict


def _auto_clone_board_repos(
    slug: str, repos: list[dict[str, Any]], description: str = ""
) -> list[dict[str, str]]:
    """Best-effort auto-clone for newly registered/updated board repos.

    Returns a list of ``{"repo_alias": ..., "error": ...}`` warnings for any
    repository that could not be cloned locally.
    """
    warnings: list[dict[str, str]] = []
    cloner = _get_repo_cloner()
    resolver = get_repo_resolver()
    for r in repos:
        alias = (r.get("repo_alias") or "").strip()
        git_url = (r.get("git_url") or "").strip()
        if not git_url:
            continue
        payload = {
            "slug": slug,
            "repo_alias": alias,
            "git_url": git_url,
            "description": description,
        }
        try:
            if cloner is not None:
                _path, err = cloner(payload)
                if err:
                    warnings.append({"repo_alias": alias or slug, "error": err})
            elif resolver is not None:
                try:
                    resolver(payload, auto_clone=True)
                except TypeError:
                    resolver(payload)
        except Exception as e:
            _log.warning(
                "Failed to auto-clone repo %s for board %s: %s",
                alias,
                slug,
                e,
            )
            warnings.append({"repo_alias": alias or slug, "error": str(e)[:500]})
    return warnings


def _serialize_board_row(
    cursor: Any,
    row_dict: dict[str, Any],
    *,
    include_counts: bool = True,
) -> dict[str, Any]:
    """Normalize a boards row and attach linked repositories (and optional task counts)."""
    b = dict(row_dict)
    slug = b["slug"]
    b["architecture"] = (b.get("architecture") or "").strip()
    b["auto_record_memory"] = bool(b.get("auto_record_memory", 1))
    b["automerge"] = bool(b.get("automerge", 0))
    b["quality_mode"] = normalize_quality_mode(b.get("quality_mode"))
    b["auto_egm_enabled"] = bool(b.get("auto_egm_enabled", 0))
    b["skip_ci_commits"] = bool(b.get("skip_ci_commits", 0))
    b["enabled"] = bool(b.get("enabled", 1))

    cursor.execute(
        "SELECT id, board_slug, repo_alias, git_url, target_branch, additional_reviewer_usernames, created_at, updated_at "
        "FROM board_repositories WHERE board_slug = ? ORDER BY id ASC",
        (slug,),
    )
    repos = [dict(r) for r in cursor.fetchall()]
    resolver = get_repo_resolver()
    for r in repos:
        try:
            r["additional_reviewer_usernames"] = json.loads(
                r.get("additional_reviewer_usernames") or "[]"
            )
        except Exception:
            r["additional_reviewer_usernames"] = []
        _attach_repo_clone_status(slug, r, resolver)
    b["repositories"] = repos
    b["uncloned_repositories"] = [
        r["repo_alias"]
        for r in repos
        if (r.get("git_url") or "").strip() and not r.get("is_cloned")
    ]
    if repos:
        b["git_url"] = repos[0]["git_url"]
        b["target_branch"] = repos[0]["target_branch"]
        b["additional_reviewer_usernames"] = repos[0]["additional_reviewer_usernames"]
    else:
        b["git_url"] = ""
        b["target_branch"] = "main"
        b["additional_reviewer_usernames"] = []

    if include_counts:
        cursor.execute(
            "SELECT COUNT(*) as count FROM tasks WHERE board_slug = ?", (slug,)
        )
        b["task_count"] = cursor.fetchone()["count"]
        cursor.execute(
            "SELECT COUNT(*) as count FROM tasks WHERE board_slug = ? AND status = 'running'",
            (slug,),
        )
        b["running_count"] = cursor.fetchone()["count"]
    return b


@router.get("/boards")
def list_boards():
    """List all Kanban boards with their linked repositories."""
    init_db()
    with get_db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM boards ORDER BY created_at ASC")
        boards = [
            _serialize_board_row(cursor, dict(row), include_counts=True)
            for row in cursor.fetchall()
        ]
        return {"ok": True, "boards": boards}


@router.get("/boards/{slug}")
def get_board(slug: str):
    """Get a single board with its linked repositories and architecture notes."""
    init_db()
    with get_db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM boards WHERE slug = ?", (slug,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Board '{slug}' not found")
        b = _serialize_board_row(cursor, dict(row), include_counts=True)
        return {"ok": True, "board": b}


@router.post("/boards")
def create_board(req: BoardCreate):
    """Create a new board / project with linked repositories."""
    init_db()
    now = int(time.time())

    # Build repo list
    repos_to_add: list[dict[str, Any]] = []

    top_git_url = (req.git_url or "").strip()
    if top_git_url:
        _, repo, auto_slug = parse_git_url(top_git_url)
        top_alias = repo or auto_slug or "main"
        top_branch = (req.target_branch or "main").strip()
        top_reviewers = sorted(
            {
                u.strip().lstrip("@").lower()
                for u in (req.additional_reviewer_usernames or [])
                if u and u.strip()
            }
        )
        repos_to_add.append(
            {
                "repo_alias": top_alias,
                "git_url": top_git_url,
                "target_branch": top_branch,
                "additional_reviewer_usernames": top_reviewers,
            }
        )

    if req.repositories:
        for r in req.repositories:
            alias = (r.repo_alias or "").strip()
            url = (r.git_url or "").strip()
            if not alias or not url:
                continue
            if any(existing["repo_alias"] == alias for existing in repos_to_add):
                continue
            branch = (r.target_branch or "main").strip()
            reviewers = sorted(
                {
                    u.strip().lstrip("@").lower()
                    for u in (r.additional_reviewer_usernames or [])
                    if u and u.strip()
                }
            )
            repos_to_add.append(
                {
                    "repo_alias": alias,
                    "git_url": url,
                    "target_branch": branch,
                    "additional_reviewer_usernames": reviewers,
                }
            )

    if not repos_to_add:
        raise HTTPException(
            status_code=400,
            detail="At least one repository or remote Git URL is required",
        )

    slug = (req.slug or "").strip()
    if not slug:
        if top_git_url:
            _, _, auto_slug = parse_git_url(top_git_url)
            slug = auto_slug
        if not slug:
            first_url = repos_to_add[0]["git_url"]
            _, _, auto_slug = parse_git_url(first_url)
            slug = auto_slug or repos_to_add[0]["repo_alias"]

    if not slug:
        raise HTTPException(status_code=400, detail="Invalid board slug")

    desc = (req.description or "").strip()
    architecture = (req.architecture or "").strip()
    mcr = max(1, req.max_concurrent_running or 1)
    arm = 1 if (req.auto_record_memory is None or req.auto_record_memory) else 0
    am = 1 if req.automerge else 0
    qm = normalize_quality_mode(req.quality_mode)
    aegm = 1 if req.auto_egm_enabled else 0
    sci = 1 if req.skip_ci_commits else 0

    with get_db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT slug FROM boards WHERE slug = ?", (slug,))
        if cursor.fetchone():
            raise HTTPException(
                status_code=409, detail=f"Board '{slug}' already exists"
            )

        try:
            cursor.execute(
                """INSERT INTO boards (
                    slug, description, max_concurrent_running,
                    auto_record_memory, automerge, quality_mode, auto_egm_enabled, skip_ci_commits, architecture, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (slug, desc, mcr, arm, am, qm, aegm, sci, architecture, now, now),
            )
        except Exception:
            try:
                cursor.execute(
                    """INSERT INTO boards (
                        slug, description, max_concurrent_running,
                        auto_record_memory, automerge, quality_mode, auto_egm_enabled, architecture, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (slug, desc, mcr, arm, am, qm, aegm, architecture, now, now),
                )
            except Exception:
                cursor.execute(
                    """INSERT INTO boards (
                        slug, description, max_concurrent_running,
                        auto_record_memory, automerge, quality_mode, architecture, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (slug, desc, mcr, arm, am, qm, architecture, now, now),
                )

        for r in repos_to_add:
            cursor.execute(
                """INSERT INTO board_repositories
                   (board_slug, repo_alias, git_url, target_branch, additional_reviewer_usernames, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(board_slug, repo_alias) DO UPDATE SET
                       git_url = excluded.git_url,
                       target_branch = excluded.target_branch,
                       additional_reviewer_usernames = excluded.additional_reviewer_usernames,
                       updated_at = excluded.updated_at""",
                (
                    slug,
                    r["repo_alias"],
                    r["git_url"],
                    r["target_branch"],
                    json.dumps(r["additional_reviewer_usernames"]),
                    now,
                    now,
                ),
            )
        conn.commit()

    # Attempt repository auto-clone / resolution for each repo
    clone_warnings = _auto_clone_board_repos(slug, repos_to_add, description=desc)

    try:
        try:
            from ..openwiki_service import sync_board_openwiki_workspace
        except (ImportError, ValueError):
            from openwiki_service import sync_board_openwiki_workspace  # type: ignore
        sync_board_openwiki_workspace(slug)
    except Exception as e:
        _log.debug("Failed to sync OpenWiki workspace for board %s: %s", slug, e)

    setup_task_id = None
    if getattr(req, "auto_setup_precommit", False) and not os.environ.get(
        "ZEROFACTORY_SKIP_PRECOMMIT_SETUP"
    ):
        try:
            try:
                from ..precommit_service import (
                    check_board_precommit_status,
                    create_precommit_setup_task,
                )
            except (ImportError, ValueError):
                from precommit_service import (
                    check_board_precommit_status,
                    create_precommit_setup_task,
                )  # type: ignore
            status_info = check_board_precommit_status(
                slug, repo_alias=repos_to_add[0]["repo_alias"]
            )
            if not status_info.get("has_precommit"):
                res = create_precommit_setup_task(
                    slug, repo_alias=repos_to_add[0]["repo_alias"]
                )
                if res.get("ok"):
                    setup_task_id = res.get("task_id")
        except Exception as e:
            _log.warning(
                "Failed to auto-trigger precommit setup for board %s: %s", slug, e
            )

    prestart_setup_task_id = None
    if getattr(req, "auto_setup_prestart", False) and not os.environ.get(
        "ZEROFACTORY_SKIP_PRESTART_SETUP"
    ):
        try:
            try:
                from ..prestart_service import (
                    check_board_prestart_status,
                    create_prestart_setup_task,
                )
            except (ImportError, ValueError):
                from prestart_service import (
                    check_board_prestart_status,
                    create_prestart_setup_task,
                )  # type: ignore
            ps_info = check_board_prestart_status(
                slug, repo_alias=repos_to_add[0]["repo_alias"]
            )
            if not ps_info.get("has_prestart"):
                ps_res = create_prestart_setup_task(
                    slug, repo_alias=repos_to_add[0]["repo_alias"]
                )
                if ps_res.get("ok"):
                    prestart_setup_task_id = ps_res.get("task_id")
        except Exception as e:
            _log.warning(
                "Failed to auto-trigger prestart setup for board %s: %s", slug, e
            )

    resp: dict[str, Any] = {
        "ok": True,
        "slug": slug,
        "quality_mode": qm,
        "auto_egm_enabled": bool(aegm),
        "skip_ci_commits": bool(sci),
    }
    if clone_warnings:
        resp["clone_warnings"] = clone_warnings
    if setup_task_id:
        resp["setup_task_id"] = setup_task_id
    if prestart_setup_task_id:
        resp["prestart_setup_task_id"] = prestart_setup_task_id
    return resp


@router.post("/boards/test-clone")
def test_clone_board(req: BoardTestClone):
    """Test Git connectivity and clone the repository for a board."""
    git_url = (req.git_url or "").strip()
    if not git_url:
        raise HTTPException(status_code=400, detail="Remote Git URL is required")

    owner, repo, auto_slug = parse_git_url(git_url)
    slug = (req.slug or "").strip() or auto_slug or "repo"
    repo_alias = (getattr(req, "repo_alias", None) or "").strip() or repo or slug

    # If git operations disabled in test environment
    if os.environ.get("ZEROFACTORY_SKIP_GIT"):
        return {
            "ok": True,
            "message": "Git operations disabled via ZEROFACTORY_SKIP_GIT",
            "cloned": False,
            "path": None,
        }

    try:
        from paths import get_board_repos_dir  # type: ignore
    except Exception:
        try:
            from ..paths import get_board_repos_dir  # type: ignore
        except Exception:
            get_board_repos_dir = lambda b: (
                Path.home() / ".zerofactory" / "workspaces" / b / "repos"
            )  # type: ignore

    try:
        resolve_board_repo_path = get_repo_resolver()
        if resolve_board_repo_path is None:
            raise RuntimeError("resolve_board_repo_path could not be imported")

        # 1. First check if it's already resolved / cloned locally without triggering auto-clone
        orig_auto_clone = os.environ.get("ZEROFACTORY_AUTO_CLONE")
        os.environ["ZEROFACTORY_AUTO_CLONE"] = "0"
        try:
            existing_path = resolve_board_repo_path(
                {"slug": slug, "repo_alias": repo_alias, "git_url": git_url}
            )
        finally:
            if orig_auto_clone is None:
                os.environ.pop("ZEROFACTORY_AUTO_CLONE", None)
            else:
                os.environ["ZEROFACTORY_AUTO_CLONE"] = orig_auto_clone

        if (
            existing_path
            and existing_path.is_dir()
            and (existing_path / ".git").exists()
        ):
            return {
                "ok": True,
                "message": f"Git repository verified! Already cloned at {existing_path}",
                "cloned": True,
                "path": str(existing_path),
            }

        # 2. Check remote connectivity first via git ls-remote
        ls_res = subprocess.run(
            ["git", "ls-remote", "--heads", git_url],
            capture_output=True,
            text=True,
            timeout=15,
            stdin=subprocess.DEVNULL,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
        if ls_res.returncode != 0:
            err_msg = (
                ls_res.stderr.strip() or "Could not connect to remote Git repository"
            )
            raise HTTPException(
                status_code=400, detail=f"Git remote check failed: {err_msg}"
            )

        # 3. Attempt clone directly with proper cleanup and descriptive error reporting
        target_clone = get_board_repos_dir(slug) / (repo_alias or repo or slug)
        if target_clone.exists() and not (target_clone / ".git").exists():
            shutil.rmtree(target_clone, ignore_errors=True)

        target_clone.parent.mkdir(parents=True, exist_ok=True)
        clone_res = subprocess.run(
            ["git", "clone", git_url, str(target_clone)],
            capture_output=True,
            text=True,
            timeout=120,
            stdin=subprocess.DEVNULL,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )

        if (
            clone_res.returncode == 0
            and target_clone.is_dir()
            and (target_clone / ".git").exists()
        ):
            return {
                "ok": True,
                "message": f"Successfully cloned repository to {target_clone}!",
                "cloned": True,
                "path": str(target_clone.resolve()),
            }
        else:
            if target_clone.exists() and not (target_clone / ".git").exists():
                shutil.rmtree(target_clone, ignore_errors=True)
            err_msg = (
                clone_res.stderr.strip() or "Git clone returned non-zero exit code"
            )
            raise HTTPException(
                status_code=500,
                detail=f"Git clone failed: {err_msg}",
            )

    except HTTPException:
        raise
    except Exception as e:
        _log.warning("Test clone failed for %s: %s", git_url, e)
        raise HTTPException(status_code=500, detail=str(e))


@router.patch("/boards/{slug}")
@router.put("/boards/{slug}")
def update_board(slug: str, req: BoardUpdate):
    """Update board metadata and repositories."""
    init_db()
    now = int(time.time())
    was_enabled = True
    running_to_stop: list[tuple[str, str]] = []
    with get_db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM boards WHERE slug = ?", (slug,))
        existing_row = cursor.fetchone()
        if not existing_row:
            raise HTTPException(status_code=404, detail=f"Board '{slug}' not found")
        was_enabled = bool(dict(existing_row).get("enabled", 1))

        updates = []
        params = []
        if req.description is not None:
            updates.append("description = ?")
            params.append(req.description.strip())
        if req.max_concurrent_running is not None:
            mcr = max(1, int(req.max_concurrent_running))
            updates.append("max_concurrent_running = ?")
            params.append(mcr)
        if req.auto_record_memory is not None:
            arm = 1 if req.auto_record_memory else 0
            updates.append("auto_record_memory = ?")
            params.append(arm)
        if req.automerge is not None:
            am = 1 if req.automerge else 0
            updates.append("automerge = ?")
            params.append(am)
        if req.quality_mode is not None:
            qm = normalize_quality_mode(req.quality_mode)
            updates.append("quality_mode = ?")
            params.append(qm)
        if req.auto_egm_enabled is not None:
            updates.append("auto_egm_enabled = ?")
            params.append(1 if req.auto_egm_enabled else 0)
        if req.skip_ci_commits is not None:
            updates.append("skip_ci_commits = ?")
            params.append(1 if req.skip_ci_commits else 0)
        if req.enabled is not None:
            updates.append("enabled = ?")
            params.append(1 if req.enabled else 0)
        if req.architecture is not None:
            updates.append("architecture = ?")
            params.append(req.architecture.strip())
        if updates:
            updates.append("updated_at = ?")
            params.append(now)
            params.append(slug)
            cursor.execute(
                f"UPDATE boards SET {', '.join(updates)} WHERE slug = ?", params
            )

        if req.repositories is not None:
            for r in req.repositories:
                r_alias = r.repo_alias.strip()
                if not r_alias:
                    continue
                r_url = r.git_url.strip()
                r_branch = (r.target_branch or "main").strip()
                reviewers = sorted(
                    {
                        u.strip().lstrip("@").lower()
                        for u in (r.additional_reviewer_usernames or [])
                        if u and u.strip()
                    }
                )
                cursor.execute(
                    """INSERT INTO board_repositories 
                       (board_slug, repo_alias, git_url, target_branch, additional_reviewer_usernames, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(board_slug, repo_alias) DO UPDATE SET
                           git_url = excluded.git_url,
                           target_branch = excluded.target_branch,
                           additional_reviewer_usernames = excluded.additional_reviewer_usernames,
                           updated_at = excluded.updated_at""",
                    (slug, r_alias, r_url, r_branch, json.dumps(reviewers), now, now),
                )
        elif (
            req.target_branch is not None
            or req.additional_reviewer_usernames is not None
            or req.git_url is not None
        ):
            first_repo = cursor.execute(
                "SELECT id, repo_alias FROM board_repositories WHERE board_slug = ? ORDER BY id ASC LIMIT 1",
                (slug,),
            ).fetchone()
            if first_repo:
                r_id = first_repo[0]
                r_updates = []
                r_params = []
                if req.git_url is not None:
                    r_updates.append("git_url = ?")
                    r_params.append(req.git_url.strip())
                if req.target_branch is not None:
                    r_updates.append("target_branch = ?")
                    r_params.append(req.target_branch.strip())
                if req.additional_reviewer_usernames is not None:
                    reviewers = sorted(
                        {
                            u.strip().lstrip("@").lower()
                            for u in req.additional_reviewer_usernames
                            if u and u.strip()
                        }
                    )
                    r_updates.append("additional_reviewer_usernames = ?")
                    r_params.append(json.dumps(reviewers))
                if r_updates:
                    r_updates.append("updated_at = ?")
                    r_params.append(now)
                    r_params.append(r_id)
                    cursor.execute(
                        f"UPDATE board_repositories SET {', '.join(r_updates)} WHERE id = ?",
                        r_params,
                    )

        conn.commit()

        if req.enabled is False:
            cursor.execute(
                "SELECT id, assignee, metadata FROM tasks WHERE board_slug = ? AND status = 'running'",
                (slug,),
            )
            for _rt in cursor.fetchall():
                _asgn = (_rt["assignee"] or "").strip()
                try:
                    _rmeta = json.loads(_rt["metadata"] or "{}")
                    if not isinstance(_rmeta, dict):
                        _rmeta = {}
                except Exception:
                    _rmeta = {}
                _target_st = (
                    "triage"
                    if _asgn == "zf-orchestrator"
                    and _rmeta.get("triage_phase") != "recovery"
                    else "todo"
                )
                running_to_stop.append((_rt["id"], _target_st))

        cursor.execute("SELECT * FROM boards WHERE slug = ?", (slug,))
        row = cursor.fetchone()
        board_data = _serialize_board_row(
            cursor, dict(row) if row else {"slug": slug}, include_counts=False
        )

    stopped_tasks: list[str] = []
    if req.enabled is False:
        try:
            try:
                from ...dispatcher import kill_board_background_jobs
            except (ImportError, ValueError):
                from dispatcher import kill_board_background_jobs  # type: ignore
            kill_board_background_jobs(slug)
        except Exception as e:
            _log.warning(
                "Failed terminating background jobs when disabling board %s: %s",
                slug,
                e,
            )

        if running_to_stop:
            try:
                from .tasks import stop_task_session
            except (ImportError, ValueError):
                from routes.tasks import stop_task_session  # type: ignore
            for _tid, _target_st in running_to_stop:
                try:
                    stop_task_session(
                        _tid,
                        to_status=_target_st,
                        trigger_dispatch=False,
                        comment="⏸ Board paused; worker stopped.",
                    )
                    stopped_tasks.append(_tid)
                except Exception as e:
                    _log.warning(
                        "Failed stopping running task %s when disabling board %s: %s",
                        _tid,
                        slug,
                        e,
                    )
    elif req.enabled is True and not was_enabled:
        if not os.environ.get("ZEROFACTORY_SKIP_DISPATCHER") and not os.environ.get(
            "ZEROFACTORY_DISABLE_DISPATCHER"
        ):
            try:
                from .tasks import _trigger_async_dispatch
            except (ImportError, ValueError):
                from routes.tasks import _trigger_async_dispatch  # type: ignore
            try:
                _trigger_async_dispatch("board_enabled")
            except Exception as e:
                _log.debug("Failed triggering dispatch on board enable %s: %s", slug, e)

    try:
        try:
            from ..openwiki_service import sync_board_openwiki_workspace
        except (ImportError, ValueError):
            from openwiki_service import sync_board_openwiki_workspace  # type: ignore
        sync_board_openwiki_workspace(slug)
    except Exception as e:
        _log.debug("Failed to sync OpenWiki workspace for board %s: %s", slug, e)

    # Auto-clone any newly added or uncloned repositories after DB commit
    clone_warnings: list[dict[str, str]] = []
    if req.repositories is not None or req.git_url is not None:
        clone_warnings = _auto_clone_board_repos(
            slug,
            board_data.get("repositories") or [],
            description=board_data.get("description") or "",
        )
        if board_data.get("repositories"):
            resolver = get_repo_resolver()
            for r in board_data["repositories"]:
                _attach_repo_clone_status(slug, r, resolver)
            board_data["uncloned_repositories"] = [
                r["repo_alias"]
                for r in board_data["repositories"]
                if (r.get("git_url") or "").strip() and not r.get("is_cloned")
            ]

    resp: dict[str, Any] = {"ok": True, "slug": slug, "board": board_data}
    if clone_warnings:
        resp["clone_warnings"] = clone_warnings
    if req.enabled is False:
        resp["stopped_tasks"] = stopped_tasks
    return resp


@router.get("/boards/{slug}/repositories")
def get_board_repositories(slug: str):
    """List all repositories linked to a board."""
    init_db()
    with get_db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT slug FROM boards WHERE slug = ?", (slug,))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail=f"Board '{slug}' not found")
        cursor.execute(
            """SELECT id, board_slug, repo_alias, git_url, target_branch, additional_reviewer_usernames, created_at, updated_at
               FROM board_repositories WHERE board_slug = ? ORDER BY id ASC""",
            (slug,),
        )
        repos = [dict(r) for r in cursor.fetchall()]
        resolver = get_repo_resolver()
        for r in repos:
            try:
                r["additional_reviewer_usernames"] = json.loads(
                    r.get("additional_reviewer_usernames") or "[]"
                )
            except Exception:
                r["additional_reviewer_usernames"] = []
            _attach_repo_clone_status(slug, r, resolver)
        return {"ok": True, "repositories": repos}


@router.post("/boards/{slug}/repositories")
def add_board_repository(slug: str, req: BoardRepoCreate):
    """Add a new repository to a board."""
    init_db()
    now = int(time.time())
    with get_db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT slug FROM boards WHERE slug = ?", (slug,))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail=f"Board '{slug}' not found")

        r_alias = req.repo_alias.strip()
        r_url = req.git_url.strip()
        r_branch = (req.target_branch or "main").strip()
        reviewers = sorted(
            {
                u.strip().lstrip("@").lower()
                for u in (req.additional_reviewer_usernames or [])
                if u and u.strip()
            }
        )

        cursor.execute(
            "SELECT id FROM board_repositories WHERE board_slug = ? AND repo_alias = ?",
            (slug, r_alias),
        )
        if cursor.fetchone():
            raise HTTPException(
                status_code=409,
                detail=f"Repository '{r_alias}' already exists on board '{slug}'",
            )

        cursor.execute(
            """INSERT INTO board_repositories
               (board_slug, repo_alias, git_url, target_branch, additional_reviewer_usernames, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (slug, r_alias, r_url, r_branch, json.dumps(reviewers), now, now),
        )
        conn.commit()

        cursor.execute(
            "SELECT id, board_slug, repo_alias, git_url, target_branch, additional_reviewer_usernames, created_at, updated_at FROM board_repositories WHERE board_slug = ? AND repo_alias = ?",
            (slug, r_alias),
        )
        row = dict(cursor.fetchone())
        try:
            row["additional_reviewer_usernames"] = json.loads(
                row.get("additional_reviewer_usernames") or "[]"
            )
        except Exception:
            row["additional_reviewer_usernames"] = []

    clone_warnings = _auto_clone_board_repos(slug, [row])
    _attach_repo_clone_status(slug, row, get_repo_resolver())
    resp: dict[str, Any] = {"ok": True, "repository": row}
    if clone_warnings:
        resp["clone_warnings"] = clone_warnings
    return resp


@router.put("/boards/{slug}/repositories/{repo_alias}")
@router.patch("/boards/{slug}/repositories/{repo_alias}")
def update_board_repository(slug: str, repo_alias: str, req: BoardRepoUpdate):
    """Update properties of a linked repository."""
    init_db()
    now = int(time.time())
    with get_db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id FROM board_repositories WHERE board_slug = ? AND repo_alias = ?",
            (slug, repo_alias),
        )
        if not cursor.fetchone():
            raise HTTPException(
                status_code=404,
                detail=f"Repository '{repo_alias}' not found on board '{slug}'",
            )

        updates = []
        params = []
        if req.git_url is not None:
            updates.append("git_url = ?")
            params.append(req.git_url.strip())
        if req.target_branch is not None:
            updates.append("target_branch = ?")
            params.append(req.target_branch.strip())
        if req.additional_reviewer_usernames is not None:
            reviewers = sorted(
                {
                    u.strip().lstrip("@").lower()
                    for u in req.additional_reviewer_usernames
                    if u and u.strip()
                }
            )
            updates.append("additional_reviewer_usernames = ?")
            params.append(json.dumps(reviewers))

        if updates:
            updates.append("updated_at = ?")
            params.append(now)
            params.append(slug)
            params.append(repo_alias)
            cursor.execute(
                f"UPDATE board_repositories SET {', '.join(updates)} WHERE board_slug = ? AND repo_alias = ?",
                params,
            )
            conn.commit()

        cursor.execute(
            "SELECT id, board_slug, repo_alias, git_url, target_branch, additional_reviewer_usernames, created_at, updated_at FROM board_repositories WHERE board_slug = ? AND repo_alias = ?",
            (slug, repo_alias),
        )
        row = dict(cursor.fetchone())
        try:
            row["additional_reviewer_usernames"] = json.loads(
                row.get("additional_reviewer_usernames") or "[]"
            )
        except Exception:
            row["additional_reviewer_usernames"] = []

    clone_warnings: list[dict[str, str]] = []
    if req.git_url is not None:
        clone_warnings = _auto_clone_board_repos(slug, [row])
    _attach_repo_clone_status(slug, row, get_repo_resolver())
    resp: dict[str, Any] = {"ok": True, "repository": row}
    if clone_warnings:
        resp["clone_warnings"] = clone_warnings
    return resp


@router.delete("/boards/{slug}/repositories/{repo_alias}")
def delete_board_repository(slug: str, repo_alias: str):
    """Remove a repository from a board."""
    init_db()
    with get_db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM board_repositories WHERE board_slug = ? AND repo_alias = ?",
            (slug, repo_alias),
        )
        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=404,
                detail=f"Repository '{repo_alias}' not found on board '{slug}'",
            )
        conn.commit()
        return {"ok": True, "repo_alias": repo_alias}


@router.get("/boards/{slug}/architecture")
def get_board_architecture(slug: str):
    """Get system architecture notes for a board."""
    init_db()
    with get_db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT architecture FROM boards WHERE slug = ?", (slug,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Board '{slug}' not found")
        return {"ok": True, "architecture": row[0] or ""}


@router.put("/boards/{slug}/architecture")
def update_board_architecture(slug: str, req: BoardArchitectureUpdate):
    """Update system architecture notes for a board."""
    init_db()
    now = int(time.time())
    with get_db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT slug FROM boards WHERE slug = ?", (slug,))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail=f"Board '{slug}' not found")
        cursor.execute(
            "UPDATE boards SET architecture = ?, updated_at = ? WHERE slug = ?",
            (req.architecture, now, slug),
        )
        conn.commit()
        return {"ok": True, "architecture": req.architecture}


@router.delete("/boards/{slug}")
def delete_board(slug: str):
    """Delete a board, terminate active background jobs, and remove associated tasks and PO settings."""
    init_db()
    try:
        try:
            from ...dispatcher import kill_board_background_jobs
        except Exception:
            from dispatcher import kill_board_background_jobs  # type: ignore

        kill_board_background_jobs(slug)
    except Exception as e:
        _log.debug("Failed terminating background jobs for board %s: %s", slug, e)

    po_setting_keys = (
        f"cron_enabled_zero-factory-po-ideation-{slug}",
        f"po_ideation_interval_hours_{slug}",
        f"po_ideation_last_run_at_{slug}",
        f"po_ideation_last_status_{slug}",
        f"po_ideation_last_error_{slug}",
        f"cron_enabled_zero-factory-improvement-scanner-{slug}",
        f"scan_on_idle_{slug}",
        f"idle_scan_last_run_at_{slug}",
        f"idle_scan_last_sha_{slug}",
        f"idle_scan_noop_streak_{slug}",
        f"idle_scan_last_status_{slug}",
        f"idle_scan_last_error_{slug}",
        f"cron_enabled_zero-factory-openwiki-update-{slug}",
        f"openwiki_cooldown_hours_{slug}",
        f"openwiki_last_run_at_{slug}",
        f"openwiki_last_status_{slug}",
        f"openwiki_last_error_{slug}",
        f"cron_enabled_zero-factory-memory-reflect-{slug}",
        f"memory_reflect_cooldown_hours_{slug}",
        f"memory_reflect_last_run_at_{slug}",
        f"memory_reflect_last_status_{slug}",
        f"memory_reflect_last_error_{slug}",
        f"memory_reflect_last_applied_{slug}",
        f"cron_enabled_zero-factory-session-analytics-{slug}",
        f"session_analytics_interval_hours_{slug}",
        f"session_analytics_last_run_at_{slug}",
        f"session_analytics_last_status_{slug}",
        f"session_analytics_last_error_{slug}",
    )
    with get_db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM board_memories WHERE board_slug = ?", (slug,))
        try:
            cursor.execute("DELETE FROM custom_crons WHERE board_slug = ?", (slug,))
        except Exception:
            pass
        cursor.execute("DELETE FROM tasks WHERE board_slug = ?", (slug,))
        cursor.execute("DELETE FROM boards WHERE slug = ?", (slug,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail=f"Board '{slug}' not found")
        cursor.executemany(
            "DELETE FROM settings WHERE key = ?",
            [(k,) for k in po_setting_keys],
        )
        conn.commit()

    return {"ok": True, "deleted": slug}


@router.get("/boards/{slug}/precommit-status")
@router.get("/boards/{slug}/repositories/{repo_alias}/precommit-status")
def get_board_precommit_status_endpoint(slug: str, repo_alias: str | None = None):
    """Get the precommit script and active setup task status for a board repository."""
    try:
        from ..precommit_service import check_board_precommit_status
    except (ImportError, ValueError):
        from precommit_service import check_board_precommit_status  # type: ignore

    res = check_board_precommit_status(slug, repo_alias=repo_alias)
    if not res.get("ok"):
        raise HTTPException(
            status_code=404, detail=res.get("error", f"Board '{slug}' not found")
        )
    return res


@router.post("/boards/{slug}/setup-precommit")
@router.post("/boards/{slug}/repositories/{repo_alias}/setup-precommit")
def setup_board_precommit_endpoint(slug: str, repo_alias: str | None = None):
    """Trigger creation of a P0 setup task to generate .zerofactory/precommit.sh."""
    try:
        from ..precommit_service import create_precommit_setup_task
    except (ImportError, ValueError):
        from precommit_service import create_precommit_setup_task  # type: ignore

    res = create_precommit_setup_task(slug, repo_alias=repo_alias)
    if not res.get("ok"):
        raise HTTPException(
            status_code=400,
            detail=res.get("error", "Failed to initiate precommit setup task"),
        )
    return res


@router.get("/boards/{slug}/prestart-status")
@router.get("/boards/{slug}/repositories/{repo_alias}/prestart-status")
def get_board_prestart_status_endpoint(slug: str, repo_alias: str | None = None):
    """Get the pre-start script and active setup task status for a board repository."""
    try:
        from ..prestart_service import check_board_prestart_status
    except (ImportError, ValueError):
        from prestart_service import check_board_prestart_status  # type: ignore

    res = check_board_prestart_status(slug, repo_alias=repo_alias)
    if not res.get("ok"):
        raise HTTPException(
            status_code=404, detail=res.get("error", f"Board '{slug}' not found")
        )
    return res


@router.post("/boards/{slug}/setup-prestart")
@router.post("/boards/{slug}/repositories/{repo_alias}/setup-prestart")
def setup_board_prestart_endpoint(slug: str, repo_alias: str | None = None):
    """Trigger creation of a P0 setup task to generate .zerofactory/prestart.sh."""
    try:
        from ..prestart_service import create_prestart_setup_task
    except (ImportError, ValueError):
        from prestart_service import create_prestart_setup_task  # type: ignore

    res = create_prestart_setup_task(slug, repo_alias=repo_alias)
    if not res.get("ok"):
        raise HTTPException(
            status_code=400,
            detail=res.get("error", "Failed to initiate prestart setup task"),
        )
    return res


@router.get("/boards/{slug}/openwiki-status")
@router.get("/boards/{slug}/repositories/{repo_alias}/openwiki-status")
def get_board_openwiki_status_endpoint(slug: str, repo_alias: str | None = None):
    """Get the openwiki documentation and active setup task status for a board repository."""
    try:
        from ..openwiki_service import check_board_openwiki_status
    except (ImportError, ValueError):
        from openwiki_service import check_board_openwiki_status  # type: ignore

    res = check_board_openwiki_status(slug, repo_alias=repo_alias)
    if not res.get("ok"):
        raise HTTPException(
            status_code=404, detail=res.get("error", f"Board '{slug}' not found")
        )
    return res


@router.post("/boards/{slug}/setup-openwiki")
@router.post("/boards/{slug}/repositories/{repo_alias}/setup-openwiki")
def setup_board_openwiki_endpoint(slug: str, repo_alias: str | None = None):
    """Trigger creation of a P0 setup task to generate openwiki/ agent documentation."""
    try:
        from ..openwiki_service import create_openwiki_setup_task
    except (ImportError, ValueError):
        from openwiki_service import create_openwiki_setup_task  # type: ignore

    res = create_openwiki_setup_task(slug, repo_alias=repo_alias)
    if not res.get("ok"):
        raise HTTPException(
            status_code=400,
            detail=res.get("error", "Failed to initiate OpenWiki setup task"),
        )
    return res


@router.get("/boards/{slug}/gh-issues-status")
@router.get("/boards/{slug}/repositories/{repo_alias}/gh-issues-status")
def get_board_gh_issues_status_endpoint(slug: str, repo_alias: str | None = None):
    """Get the GitHub issue templates status and active setup task status for a board repository."""
    try:
        from ..gh_issues_service import check_board_gh_issues_status
    except (ImportError, ValueError):
        from gh_issues_service import check_board_gh_issues_status  # type: ignore

    res = check_board_gh_issues_status(slug, repo_alias=repo_alias)
    if not res.get("ok"):
        raise HTTPException(
            status_code=404, detail=res.get("error", f"Board '{slug}' not found")
        )
    return res


@router.post("/boards/{slug}/setup-gh-issues")
@router.post("/boards/{slug}/repositories/{repo_alias}/setup-gh-issues")
def setup_board_gh_issues_endpoint(slug: str, repo_alias: str | None = None):
    """Create (or deduplicate to) a P0 setup task that ships GitHub Issue templates and labels."""
    try:
        from ..gh_issues_service import create_gh_issues_setup_task
    except (ImportError, ValueError):
        from gh_issues_service import create_gh_issues_setup_task  # type: ignore

    res = create_gh_issues_setup_task(slug, repo_alias=repo_alias)

    if not res.get("ok"):
        raise HTTPException(
            status_code=400,
            detail=res.get("error", "Failed to setup GitHub issues"),
        )
    return res


@router.get("/boards/{slug}/sync-gh-issues")
@router.post("/boards/{slug}/sync-gh-issues")
@router.post("/boards/{slug}/repositories/{repo_alias}/sync-gh-issues")
def sync_board_gh_issues_endpoint(
    slug: str,
    repo_alias: str | None = None,
    label: str = "zerofactory",
):
    """Scan and import open GitHub issues requested for AI investigation into human-gated Triage tasks."""
    init_db()
    with get_db_conn() as conn:
        board = conn.execute("SELECT * FROM boards WHERE slug = ?", (slug,)).fetchone()
        if not board:
            raise HTTPException(status_code=404, detail=f"Board '{slug}' not found")

        if repo_alias:
            repo_row = conn.execute(
                "SELECT git_url, repo_alias FROM board_repositories WHERE board_slug = ? AND repo_alias = ?",
                (slug, repo_alias),
            ).fetchone()
        else:
            repo_row = conn.execute(
                "SELECT git_url, repo_alias FROM board_repositories WHERE board_slug = ? ORDER BY id ASC LIMIT 1",
                (slug,),
            ).fetchone()

        git_url = repo_row[0] if repo_row else ""

    owner, repo_name, _slug = parse_git_url(git_url)
    repo = f"{owner}/{repo_name}" if owner and repo_name else None

    if not repo:
        resolver = get_repo_resolver()
        repo_path = (
            resolver({"slug": repo_row[1], "git_url": git_url})
            if resolver and repo_row
            else None
        )
        if repo_path:
            try:
                from scripts.setup_gh_issues import detect_repo_from_git

                repo = detect_repo_from_git(repo_path)
            except Exception:
                pass

    if not repo:
        raise HTTPException(
            status_code=400,
            detail=f"Board '{slug}' does not have a recognizable GitHub repository.",
        )

    try:
        from issues.github import GitHubIssueClient
        from issues.importer import import_external_issue
    except ImportError:
        try:
            from ...issues.github import GitHubIssueClient
            from ...issues.importer import import_external_issue
        except ImportError:
            from zerofactory.issues.github import GitHubIssueClient  # type: ignore
            from zerofactory.issues.importer import import_external_issue  # type: ignore

    client = GitHubIssueClient(default_repo=repo)
    try:
        issues_to_import = client.fetch_investigation_issues(
            repo=repo, label=label, state="open"
        )
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to fetch GitHub issues from {repo}: {e}"
        )

    imported = []
    duplicates = []
    for iss in issues_to_import:
        res = import_external_issue(
            issue=iss,
            board_slug=slug,
            status="triage",
            assignee="human",
            actor="user",
        )
        if res.get("duplicate"):
            duplicates.append(res)
        else:
            imported.append(res)

    return {
        "ok": True,
        "repo": repo,
        "imported_count": len(imported),
        "duplicate_count": len(duplicates),
        "imported": imported,
        "duplicates": duplicates,
        "message": f"Synced {len(imported)} new issue(s) from {repo} ({len(duplicates)} duplicates skipped).",
    }


@router.post("/boards/{slug}/import-gh-issue")
def import_board_gh_issue_endpoint(slug: str, req: dict[str, Any]):
    """Import a specific GitHub issue into the board's triage column."""
    issue_ref = req.get("issue")
    if not issue_ref:
        raise HTTPException(
            status_code=400, detail="Missing 'issue' field in request body"
        )
    force = bool(req.get("force", False))
    label = str(req.get("label", "zerofactory"))

    init_db()
    with get_db_conn() as conn:
        board = conn.execute("SELECT * FROM boards WHERE slug = ?", (slug,)).fetchone()
        if not board:
            raise HTTPException(status_code=404, detail=f"Board '{slug}' not found")
        repo_row = conn.execute(
            "SELECT git_url FROM board_repositories WHERE board_slug = ? ORDER BY id ASC LIMIT 1",
            (slug,),
        ).fetchone()

    git_url = repo_row[0] if repo_row else ""

    owner, repo_name, _slug = parse_git_url(git_url)
    repo = f"{owner}/{repo_name}" if owner and repo_name else None

    try:
        from issues.github import GitHubIssueClient
        from issues.importer import import_external_issue
    except ImportError:
        try:
            from ...issues.github import GitHubIssueClient
            from ...issues.importer import import_external_issue
        except ImportError:
            from zerofactory.issues.github import GitHubIssueClient  # type: ignore
            from zerofactory.issues.importer import import_external_issue  # type: ignore

    client = GitHubIssueClient(default_repo=repo)
    try:
        issue = client.fetch_issue(str(issue_ref), repo=repo)
    except Exception as e:
        raise HTTPException(
            status_code=400, detail=f"Failed to fetch issue '{issue_ref}': {e}"
        )

    if not force and not issue.has_ai_request_label(
        {label, "zerofactory", "ai-investigate", "ai-triage"}
    ):
        raise HTTPException(
            status_code=400,
            detail=f"GitHub issue #{issue.id} lacks an AI investigation request label ('{label}'). Add the label or pass force=True.",
        )

    res = import_external_issue(
        issue=issue,
        board_slug=slug,
        status="triage",
        assignee="human",
        actor="user",
    )
    return res

"""Agent worker spawning, environment preparation, and session tracking."""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import time
from contextlib import closing
from pathlib import Path
from typing import Any

from .config import (
    _active_workers,
    _d,
    _log,
    StepTracker,
    get_board_quality_mode,
    get_db_path,
    load_settings,
    normalize_assignee,
    normalize_quality_mode,
    resolve_max_review_rounds,
    resolve_profile_state_db,
    resolve_thorough_worker_overrides,
)
from .process_manager import build_shell_wrapper, cleanup_process_artifacts


_RICH_CLOSING_TAG_RE = re.compile(r"(\\*)(\[/[^[]*?])")


def sanitize_hermes_query(prompt: str) -> str:
    """Escape unescaped Rich closing tags (``[/...]``) in ``hermes -q`` prompts.

    Upstream ``hermes_cli/cli_single_query.py`` prints ``_query_label`` through
    ``cli.console.print(...)`` with Rich markup parsing enabled, raising
    ``rich.errors.MarkupError`` before turn 1 whenever the prompt contains an
    unmatched closing tag (e.g. CSS ``oklch(L C H [/ a])`` or regex ``[/\\\\]``).
    """
    if "[/" not in prompt:
        return prompt

    def _escape(match: re.Match[str]) -> str:
        backslashes, tag = match.groups()
        return f"{backslashes}\\{tag}" if len(backslashes) % 2 == 0 else match.group(0)

    return _RICH_CLOSING_TAG_RE.sub(_escape, prompt)


def build_minimal_child_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Build a minimal whitelisted environment for spawned Hermes child processes."""
    from paths import get_hermes_home

    env: dict[str, str] = {}
    for key in (
        "PATH",
        "HOME",
        "LANG",
        "LC_ALL",
        "TMPDIR",
        "SSH_AUTH_SOCK",
        "XDG_CONFIG_HOME",
    ):
        val = os.environ.get(key)
        if val is not None:
            env[key] = val
    for key, val in os.environ.items():
        if key.startswith("ZEROFACTORY_"):
            env[key] = val
    env["HERMES_HOME"] = str(get_hermes_home())
    env["PYTHONUNBUFFERED"] = "1"
    try:
        db_path = Path(os.environ.get("ZEROFACTORY_DB") or get_db_path())
        if db_path.exists():
            env["ZEROFACTORY_DB"] = str(db_path)
    except Exception:
        pass
    if extra:
        env.update(extra)
    return env


def is_unattended_approvals_enabled() -> bool:
    """Return True only when allow_unattended_approvals is explicitly enabled in settings."""
    try:
        db_path = Path(os.environ.get("ZEROFACTORY_DB") or get_db_path())
        if db_path.exists():
            with sqlite3.connect(str(db_path), timeout=5.0) as conn:
                conn.row_factory = sqlite3.Row
                return bool(
                    load_settings(conn).get("allow_unattended_approvals", False)
                )
    except Exception:
        pass
    return False


DEFAULT_PRESTART_TIMEOUT_SECONDS = 300
PRESTART_OUTPUT_MAX_CHARS = 4000
PRESTART_HARD_BLOCK_EXIT_CODE = 78  # EX_CONFIG: hard environment block


def run_worktree_prestart(
    workdir: Path,
    *,
    task_id: str,
    board_slug: str | None = None,
    repo_alias: str | None = None,
    branch_name: str | None = None,
    assignee: str | None = None,
    timeout_seconds: int | None = None,
) -> dict[str, Any]:
    """Run opt-in deterministic ``.zerofactory/prestart.sh`` inside ``workdir`` before worktree workers start.

    Executed for worktree-backed workers (``zf-builder`` and ``zf-reviewer``).
    Returns a dict with ``ran`` (bool), ``ok`` (bool), ``exit_code`` (int | None),
    ``failure_class`` (``None`` | ``"nonzero_exit"`` | ``"hard_block"`` | ``"timeout"`` | ``"launch_error"``),
    ``hard_blocked`` (bool), ``output`` (str), and ``prompt_block`` (str).
    Zero-cost no-op when ``.zerofactory/prestart.sh`` does not exist or when
    ``ZEROFACTORY_SKIP_PRESTART`` / ``ZEROFACTORY_SKIP_GIT`` is set.
    """
    result: dict[str, Any] = {
        "ran": False,
        "ok": True,
        "exit_code": None,
        "failure_class": None,
        "hard_blocked": False,
        "output": "",
        "prompt_block": "",
    }
    if os.environ.get("ZEROFACTORY_SKIP_PRESTART") or os.environ.get(
        "ZEROFACTORY_SKIP_GIT"
    ):
        return result

    script_path = workdir / ".zerofactory" / "prestart.sh"
    if not script_path.is_file():
        return result

    try:
        eff_timeout = max(
            5,
            int(
                timeout_seconds
                if timeout_seconds is not None
                else os.environ.get(
                    "ZEROFACTORY_PRESTART_TIMEOUT_SECONDS",
                    str(DEFAULT_PRESTART_TIMEOUT_SECONDS),
                )
            ),
        )
    except (TypeError, ValueError):
        eff_timeout = DEFAULT_PRESTART_TIMEOUT_SECONDS

    cmd = (
        [str(script_path)]
        if os.access(script_path, os.X_OK)
        else ["bash", str(script_path)]
    )
    env = build_minimal_child_env(
        {
            "ZEROFACTORY_TASK_ID": str(task_id or ""),
            "ZEROFACTORY_BOARD_SLUG": str(board_slug or ""),
            "ZEROFACTORY_REPO_ALIAS": str(repo_alias or ""),
            "ZEROFACTORY_BRANCH": str(branch_name or ""),
            "ZEROFACTORY_WORKSPACE": str(workdir),
            "ZEROFACTORY_ASSIGNEE": str(assignee or ""),
        }
    )

    result["ran"] = True
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(workdir),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=eff_timeout,
        )
        raw_out = (proc.stdout or "").strip()
        if len(raw_out) > PRESTART_OUTPUT_MAX_CHARS:
            raw_out = "...[truncated]\n" + raw_out[-PRESTART_OUTPUT_MAX_CHARS:]
        result["exit_code"] = proc.returncode
        result["output"] = raw_out
        if proc.returncode == 0:
            result["ok"] = True
            if raw_out:
                result["prompt_block"] = (
                    "## Worktree Pre-Start Context (.zerofactory/prestart.sh)\n"
                    f"```\n{raw_out}\n```\n\n"
                )
        else:
            result["ok"] = False
            result["hard_blocked"] = proc.returncode == PRESTART_HARD_BLOCK_EXIT_CODE
            result["failure_class"] = (
                "hard_block" if result["hard_blocked"] else "nonzero_exit"
            )
            snippet = raw_out or "(no output)"
            result["prompt_block"] = (
                f"## ⚠️ Worktree Pre-Start Warning (.zerofactory/prestart.sh exited with code {proc.returncode})\n"
                f"The repository's deterministic pre-start script reported an environment or baseline issue before the worker started:\n"
                f"```\n{snippet}\n```\n\n"
            )
    except subprocess.TimeoutExpired as e:
        raw_out = ""
        if e.stdout:
            raw_out = (
                e.stdout.decode("utf-8", errors="replace")
                if isinstance(e.stdout, bytes)
                else str(e.stdout)
            ).strip()[-PRESTART_OUTPUT_MAX_CHARS:]
        result["ok"] = False
        result["exit_code"] = 124
        result["failure_class"] = "timeout"
        result["output"] = raw_out or f"Timed out after {eff_timeout}s"
        result["prompt_block"] = (
            f"## ⚠️ Worktree Pre-Start Warning (.zerofactory/prestart.sh timed out after {eff_timeout}s)\n"
            f"```\n{result['output']}\n```\n\n"
        )
    except Exception:
        _log.exception(
            "Internal error launching .zerofactory/prestart.sh for task %s (board=%s)",
            task_id,
            board_slug or "",
        )
        result["ok"] = False
        result["exit_code"] = None
        result["failure_class"] = "launch_error"
        result["output"] = (
            "Internal dispatcher error launching .zerofactory/prestart.sh "
            "(see dispatcher logs for traceback)"
        )
        result["prompt_block"] = (
            "## ⚠️ Worktree Pre-Start Warning (.zerofactory/prestart.sh could not be launched)\n"
            "The dispatcher hit an internal error while starting `.zerofactory/prestart.sh` "
            "(details recorded in dispatcher logs; this is not a repository script exit error).\n\n"
        )

    return result


def spawn_agent_worker(
    task_id: str,
    title: str,
    description: str,
    priority: str,
    assignee: str,
    workspace_path: str | None,
    branch_name: str | None,
    board_slug: str | None = None,
    metadata: str | None = None,
    repo_alias: str | None = None,
    *,
    quality_mode: str | None = None,
    reasoning_override: str | None = None,
    max_turns_override: int | None = None,
) -> tuple[int | None, str | None]:
    """Spawn an isolated hermes worker subprocess for the assigned specialist agent."""
    steps = StepTracker(task_id)
    steps.start("worker.spawn", f"agent={assignee}")
    if os.environ.get("ZEROFACTORY_SKIP_WORKER_SPAWN"):
        steps.end("skip", "ZEROFACTORY_SKIP_WORKER_SPAWN enabled")
        return None, None

    assignee = normalize_assignee(assignee)
    local_hermes = Path.home() / ".local" / "bin" / "hermes"
    hermes_bin = (
        os.environ.get("HERMES_BIN")
        or shutil.which("hermes")
        or (str(local_hermes) if local_hermes.exists() else "hermes")
    )

    if assignee in ("zf-builder", "zf-reviewer") and not os.environ.get(
        "ZEROFACTORY_SKIP_GIT"
    ):
        if not workspace_path or not Path(workspace_path).exists():
            steps.end(
                "fail",
                f"missing or nonexistent workspace_path for {assignee}: {workspace_path}",
            )
            _log.error(
                "Refusing to spawn %s for task %s without valid workspace worktree: %s",
                assignee,
                task_id,
                workspace_path,
            )
            return None, None
        workdir = Path(workspace_path)
    else:
        workdir = (
            Path(workspace_path)
            if (workspace_path and Path(workspace_path).exists())
            else Path.cwd()
        )

    if repo_alias is None:
        try:
            _db = Path(os.environ.get("ZEROFACTORY_DB") or get_db_path())
            if _db.exists():
                with sqlite3.connect(str(_db), timeout=2.0) as _c:
                    _c.row_factory = sqlite3.Row
                    _r = _c.execute(
                        "SELECT repo_alias FROM tasks WHERE id = ?", (task_id,)
                    ).fetchone()
                    if _r and _r["repo_alias"]:
                        repo_alias = str(_r["repo_alias"]).strip()
        except Exception:
            pass

    repo_header = f"Repository: {repo_alias}\n" if repo_alias else ""
    task_context = f"Task: {title}\nDescription: {description or ''}\nRepository: {repo_alias or ''}"
    memories_digest = _d().digest_board_memories_context(
        board_slug, task_context=task_context, role=assignee
    )
    memories_block = f"{memories_digest}\n\n" if memories_digest else ""

    arch_digest = _d().digest_board_architecture_context(
        board_slug, current_repo_alias=repo_alias
    )
    arch_block = f"{arch_digest}\n\n" if arch_digest else ""

    deps_digest = _d().digest_parent_and_peer_tasks_context(task_id)
    deps_block = f"{deps_digest}\n\n" if deps_digest else ""

    automerge_enabled = False
    db_task_metadata_raw: Any = None
    resolved_quality_mode: str | None = (
        normalize_quality_mode(quality_mode) if quality_mode is not None else None
    )
    resolved_reasoning_override = reasoning_override
    resolved_max_turns_override = max_turns_override
    _db: Path | None = None
    try:
        _db = Path(os.environ.get("ZEROFACTORY_DB") or get_db_path())
        if _db.exists():
            with sqlite3.connect(str(_db), timeout=2.0) as _c:
                _c.row_factory = sqlite3.Row
                _task_r = _c.execute(
                    "SELECT tags, metadata FROM tasks WHERE id = ?", (task_id,)
                ).fetchone()
                _board_r = (
                    _c.execute(
                        "SELECT automerge FROM boards WHERE slug = ?",
                        (board_slug or "",),
                    ).fetchone()
                    if board_slug
                    else None
                )
                if _task_r:
                    db_task_metadata_raw = _task_r["metadata"]
                    task_dict = {
                        "tags": _task_r["tags"],
                        "metadata": _task_r["metadata"],
                    }
                    board_dict = (
                        {"automerge": _board_r["automerge"]} if _board_r else {}
                    )
                    automerge_enabled = _d().is_task_automerge_enabled(
                        task_dict, board_dict
                    )
                if resolved_quality_mode is None:
                    resolved_quality_mode = get_board_quality_mode(_c, board_slug)
    except Exception:
        pass

    if resolved_quality_mode is None:
        resolved_quality_mode = "default"
    # Design doc (board_quality_mode_and_config_sync.md): only self-resolve
    # overrides when the caller did NOT pass an explicit quality_mode.
    if quality_mode is None:
        resolved_reasoning_override, resolved_max_turns_override = (
            resolve_thorough_worker_overrides(
                resolved_quality_mode,
                assignee,
                resolved_reasoning_override,
                resolved_max_turns_override,
                db_path=_db,
            )
        )

    task_meta: dict = {}
    eff_metadata = metadata if metadata is not None else db_task_metadata_raw
    try:
        task_meta = (
            json.loads(eff_metadata or "{}")
            if isinstance(eff_metadata, str)
            else dict(eff_metadata or {})
        )
    except Exception:
        task_meta = {}

    is_docs_only = bool(task_meta.get("docs_only"))
    has_precommit_script = (Path(workdir) / ".zerofactory" / "precommit.sh").is_file()

    prestart_block = ""
    if assignee in ("zf-builder", "zf-reviewer"):
        ps_res = run_worktree_prestart(
            workdir,
            task_id=task_id,
            board_slug=board_slug,
            repo_alias=repo_alias,
            branch_name=branch_name,
            assignee=assignee,
        )
        if ps_res["ran"]:
            prestart_block = ps_res["prompt_block"]
            try:
                _db = Path(os.environ.get("ZEROFACTORY_DB") or get_db_path())
                if _db.exists():
                    ps_failure_class = ps_res.get("failure_class")
                    if ps_res["ok"]:
                        ps_action = "prestart_ok"
                        ps_details = (
                            f".zerofactory/prestart.sh exited {ps_res['exit_code']}: "
                            + (ps_res["output"][:300] or "ok")
                        )
                    elif ps_failure_class == "launch_error":
                        ps_action = "prestart_internal_error"
                        ps_details = (
                            ".zerofactory/prestart.sh launch_error: "
                            + ps_res["output"][:300]
                        )
                    elif ps_failure_class == "timeout":
                        ps_action = "prestart_failed"
                        ps_details = (
                            ".zerofactory/prestart.sh timeout (exit 124): "
                            + ps_res["output"][:300]
                        )
                    else:
                        ps_action = "prestart_failed"
                        ps_details = (
                            f".zerofactory/prestart.sh exited {ps_res['exit_code']}: "
                            + (ps_res["output"][:300] or "failed")
                        )
                    with sqlite3.connect(str(_db), timeout=5.0) as _psc:
                        _psc.execute("PRAGMA foreign_keys=ON;")
                        _psc.execute(
                            "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, ?, ?, ?, ?)",
                            (
                                task_id,
                                "dispatcher",
                                ps_action,
                                ps_details,
                                int(time.time()),
                            ),
                        )
                        _psc.commit()
            except Exception:
                pass
            if ps_res["hard_blocked"]:
                steps.end(
                    "fail",
                    f"prestart hard-blocked (exit {PRESTART_HARD_BLOCK_EXIT_CODE})",
                )
                _log.warning(
                    "Task %s (%s) hard-blocked by .zerofactory/prestart.sh (exit %d): %s",
                    task_id,
                    assignee,
                    PRESTART_HARD_BLOCK_EXIT_CODE,
                    ps_res["output"][:240],
                )
                return None, None

    if assignee == "zf-reviewer":
        target_branch = ""
        if board_slug:
            try:
                try:
                    from ..dashboard.plugin_api import get_db_conn
                except (ImportError, ValueError):
                    from dashboard.plugin_api import get_db_conn
                with get_db_conn() as conn:
                    row = None
                    if repo_alias:
                        row = conn.execute(
                            "SELECT target_branch FROM board_repositories WHERE board_slug = ? AND repo_alias = ?",
                            (board_slug, repo_alias),
                        ).fetchone()
                    if not row or not row[0]:
                        row = conn.execute(
                            "SELECT target_branch FROM board_repositories WHERE board_slug = ? ORDER BY id ASC LIMIT 1",
                            (board_slug,),
                        ).fetchone()
                    if row and row[0]:
                        target_branch = str(row[0]).strip()
            except Exception:
                pass
        current_review_round = (
            int(task_meta.get("review_round", task_meta.get("commit_review_count", 0)))
            + 1
        )
        max_review_rounds = resolve_max_review_rounds(resolved_quality_mode)
        spec_text = str(task_meta.get("specification") or description or "")
        skip_untested = bool(
            task_meta.get("skip_untested_check") or task_meta.get("source") == "setup"
        )
        pre_digested_git = _d().digest_reviewer_git_context(
            Path(workdir),
            target_branch=target_branch or None,
            spec_text=spec_text,
            skip_untested_check=skip_untested,
        )
        pre_digested_block = f"\n{pre_digested_git}\n\n" if pre_digested_git else "\n"
        if automerge_enabled and is_docs_only:
            precommit_rev_line = (
                "- Verify `./.zerofactory/precommit.sh` passes cleanly.\n"
                if has_precommit_script
                else ""
            )
            automerge_reviewer_block = (
                "🚨 CRITICAL: AUTO-MERGE ACTIVE (DOCS-ONLY)\n"
                "This documentation PR will be automatically merged into the target branch immediately upon your approval without human review.\n"
                "- Verify Markdown frontmatter validity, link accuracy, and alignment with the referenced commits.\n"
                f"{precommit_rev_line}"
                "- Unit/integration tests are NOT required for docs-only updates; request changes only for factual inaccuracies, broken links, or malformed frontmatter.\n\n"
            )
        elif automerge_enabled:
            automerge_reviewer_block = (
                "🚨 CRITICAL: AUTO-MERGE ACTIVE\n"
                "This PR will be automatically merged into the target branch immediately upon your approval without human review.\n"
                "- Strictly scrutinize test coverage: Ensure comprehensive unit/integration tests are included in the diff.\n"
                "- Do NOT approve (`--reason 'approved'`) if test coverage is insufficient or if edge cases are untested.\n"
                "- If tests are inadequate or broken, issue `--reason 'changes-requested'` with specific testing requirements.\n\n"
            )
        else:
            automerge_reviewer_block = ""
        reviewer_approved_action = (
            f"run `hermes zerofactory block {task_id} --reason 'approved'` (Auto-Merge is ACTIVE: the dispatcher will automatically merge this PR into the target branch upon your approval; DO NOT mark done yourself)."
            if automerge_enabled
            else f"run `hermes zerofactory block {task_id} --reason 'approved'` (the task will be assigned to human for review/merge, and the dispatcher will automatically move the task to 'done' once merged on GitHub; DO NOT mark done yourself)."
        )
        prompt = (
            f"Task ID: {task_id}\n"
            f"Title: {title}\n"
            f"Priority: {priority}\n"
            f"Assigned Role: {assignee}\n"
            f"Review Round: Round {current_review_round} of {max_review_rounds}\n"
            f"{repo_header}"
            f"\n"
            f"Description:\n{description or 'No description provided.'}\n\n"
            f"Workspace: {workdir}\n"
            f"Git Branch: {branch_name or 'main'}\n\n"
            f"{memories_block}"
            f"{arch_block}"
            f"{deps_block}"
            f"{pre_digested_block}"
            f"{automerge_reviewer_block}"
            f"{prestart_block}"
            f"Your goal as Reviewer:\n"
            f"1. Examine the Pull Request branch changes ({branch_name or 'main'}) for correctness, edge cases, test coverage, and security (review the pre-digested diff above).\n"
            f"2. Apply Ponytail Anti-Overengineering Review (7-Rung Ladder of Laziness) & Diff Hygiene Scorecard:\n"
            f"   - Diff Scope & Hygiene (Rung 7): Check the Diff Hygiene Scorecard above; if the diff preview was truncated, inspect remaining files via `git diff` before approving. Reject drive-by reformatting, unrelated changes, or leftover debug code.\n"
            f"   - Dependency Veto (Rungs 3 & 5): Reject newly added packages if standard library or existing packages suffice.\n"
            f"   - Simplicity & YAGNI (Rungs 1 & 6): Reject premature abstractions, unnecessary wrappers, single-caller factories, tautological mock-only tests, and deep nesting.\n"
            f"3. Run automated test suites and linters in your workspace ({workdir}).\n"
            f'4. Submit your review feedback on GitHub as a comment (`gh pr review --comment -b "[AI:zf-reviewer] [Reviewer Feedback] ..."` or inline via `gh api`). Do not use `--approve` or `--request-changes` as GitHub prevents authors/tokens from approving their own PRs.\n'
            f'   - AI ATTRIBUTION: Every GitHub comment or review you post (review bodies, `gh pr comment`, inline `gh api` comments) MUST begin with `[AI:zf-reviewer]` (e.g. `"[AI:zf-reviewer] [Reviewer Feedback] Round {current_review_round}: ..."`) so humans can distinguish agent output. Do not strip the `[AI:zf-builder]` prefix from the auto-opened PR title or body.\n'
            f"5. Continuous Learning & Repository Knowledge:\n"
            f"   - If you catch a recurring mistake, testing gotcha, or project convention that future tasks should follow, record it!\n"
            f"   - In your review comment or summary, include a line: `GOTCHA: <rule>` or `CONVENTION: <rule>` (the system will auto-record it).\n"
            f'   - Or run: `hermes zerofactory memory add --board {board_slug or "default"} "<rule>" --category <gotcha|convention>`.\n'
            f"6. When finished:\n"
            f"   - If approved: {reviewer_approved_action}\n"
            f"   - If changes are requested (in ANY round, including Round {max_review_rounds}): run `hermes zerofactory block {task_id} --reason 'changes-requested'` (never use `--reason 'approved'` when defects remain; the dispatcher routes rounds prior to Round {max_review_rounds} back to the builder and escalates Round {max_review_rounds} to Human blocked).\n"
            f"7. Provide a clear review summary.\n"
        )
    elif assignee == "zf-orchestrator":
        # Extract task comments and human replies for orchestrator context
        task_comments_context = ""
        try:
            _db = Path(os.environ.get("ZEROFACTORY_DB") or get_db_path())
            if _db.exists():
                with sqlite3.connect(str(_db)) as _c:
                    _c.row_factory = sqlite3.Row
                    _cur = _c.cursor()
                    _cur.execute(
                        "SELECT author, body, created_at FROM task_comments WHERE task_id = ? ORDER BY created_at ASC",
                        (task_id,),
                    )
                    _cmt_rows = _cur.fetchall()
                    if _cmt_rows:
                        _cmt_blocks = []
                        for idx, r in enumerate(_cmt_rows, 1):
                            _cmt_blocks.append(
                                f"### Comment #{idx} (by @{r['author']}):\n{r['body']}"
                            )
                        task_comments_context = (
                            "### 💬 Previous Discussion & Human Responses:\n"
                            + "\n\n".join(_cmt_blocks)
                            + "\n\n"
                        )
        except Exception as e:
            _log.debug("Could not inspect task_comments for orchestrator prompt: %s", e)

        openwiki_info = ""
        wiki_dir = Path(workdir) / "openwiki"
        if wiki_dir.exists() and wiki_dir.is_dir():
            wiki_files = [f.name for f in wiki_dir.glob("*.md") if f.is_file()]
            if wiki_files:
                openwiki_info = f"Documentation substrate available in openwiki/: {', '.join(sorted(wiki_files))}\n\n"

        target_repos_val = task_meta.get("target_repos") or []
        is_recovery = task_meta.get("triage_phase") == "recovery"
        is_session_analytics = (
            str(task_meta.get("source") or "").strip().lower() == "session_analytics"
        )
        is_auto_egm = bool(task_meta.get("auto_egm"))
        is_egm = bool(
            task_meta.get("egm")
            or is_auto_egm
            or task_meta.get("triage_phase") == "elephant_drafting"
            or (isinstance(target_repos_val, list) and len(target_repos_val) > 1)
            or task_meta.get("category") == "epic"
        )
        revision_count = int(task_meta.get("revision_count") or 0)
        goldfish_revision_count = int(task_meta.get("goldfish_revision_count") or 0)
        total_revision_round = revision_count + goldfish_revision_count
        existing_spec = str(task_meta.get("specification") or "").strip()
        prior_spec_block = (
            f"### 📄 Previous Specification Draft (Revision Round {total_revision_round}):\n"
            f"```markdown\n{existing_spec}\n```\n\n"
            if (total_revision_round > 0 and existing_spec)
            else ""
        )

        if is_session_analytics:
            sa_board = str(
                task_meta.get("board_slug") or board_slug or "default"
            ).strip()
            sa_hours = int(task_meta.get("window_hours") or 24)
            sa_digest_json = "{}"
            auto_gh_issues = False
            try:
                from dashboard.summary_service import (
                    ANALYTICS_DIGEST_MAX_BYTES,
                    build_session_analytics_digest,
                )

                _db = Path(os.environ.get("ZEROFACTORY_DB") or get_db_path())
                if _db.exists():
                    with sqlite3.connect(str(_db), timeout=5.0) as _sc:
                        _sc.row_factory = sqlite3.Row
                        _now_ts = int(time.time())
                        _digest = build_session_analytics_digest(
                            _sc,
                            _now_ts - sa_hours * 3600,
                            _now_ts,
                            board_slug=sa_board,
                        )
                        sa_digest_json = json.dumps(_digest, ensure_ascii=False)
                        if (
                            len(sa_digest_json.encode("utf-8"))
                            > ANALYTICS_DIGEST_MAX_BYTES
                        ):
                            _trimmed = dict(_digest)
                            _trimmed["top_token_sessions"] = (
                                _digest.get("top_token_sessions") or []
                            )[:8]
                            _trimmed["friction_samples"] = (
                                _digest.get("friction_samples") or []
                            )[:8]
                            _trimmed["tool_error_samples"] = (
                                _digest.get("tool_error_samples") or []
                            )[:6]
                            sa_digest_json = json.dumps(_trimmed, ensure_ascii=False)[
                                :ANALYTICS_DIGEST_MAX_BYTES
                            ]
                        try:
                            from settings import load_settings as _load_zf_settings

                            auto_gh_issues = bool(
                                _load_zf_settings(_sc).get(
                                    "auto_create_github_issues", False
                                )
                            )
                        except Exception:
                            auto_gh_issues = False
            except Exception as _sa_e:
                _log.debug("Could not build analytics digest for prompt: %s", _sa_e)

            platform_step = (
                "4. OPTIONAL ZERO FACTORY PLATFORM FEATURE REQUEST (`auto_create_github_issues` IS ENABLED):\n"
                "   - If telemetry reveals a genuine, concrete Zero Factory platform improvement (dispatcher loop, prestart/precommit handling, prompt/turn budget, context efficiency — NOT board-specific code), file AT MOST 1 sanitized feature request on `hotcode-dev/zerofactory`:\n"
                f'     `hermes zerofactory request-feature --task {task_id} --board {sa_board} --title "<concise feature title>" --body "<grounded telemetry evidence + proposed improvement>"`\n'
                "   - Capture the returned GitHub issue URL (if created) and include it as `issue_url` on the corresponding platform finding in your analytics report.\n\n"
                if auto_gh_issues
                else (
                    "4. OPTIONAL ZERO FACTORY PLATFORM FINDINGS (`auto_create_github_issues` IS DISABLED):\n"
                    '   - You may still include concrete `scope: "platform"` findings inside your `record-analytics` JSON report so operators see them in **Agents -> Summaries** (do NOT file external GitHub issues unless the user enables `Auto-Create GitHub Issues`).\n\n'
                )
            )

            goal_instructions = (
                f"Your goal as Orchestrator (Per-Board AI Session Analytics & Workflow Advisor Protocol):\n"
                f"Analyze local Hermes AI session telemetry and repository workflow tooling for board `{sa_board}` (last {sa_hours}h).\n"
                f"This is a READ-ONLY analysis task — DO NOT edit source files, DO NOT create git branches/commits/PRs.\n\n"
                f"### Pre-Digested Telemetry for `{sa_board}` (last {sa_hours}h)\n"
                f"```json\n{sa_digest_json}\n```\n\n"
                f"### Required Steps (execute in order before exiting)\n"
                f"1. VERIFY HOTSPOTS IN REPOSITORY & LOGS:\n"
                f"   - Inspect `{workdir}` for `.zerofactory/prestart.sh`, `.zerofactory/precommit.sh`, `AGENTS.md`, `openwiki/`, and build/test tooling.\n"
                f"   - If the telemetry shows high-turn sessions, repeated tool errors, or worker failures, check `tool_error_samples` and inspect the relevant log tail in `~/.hermes/logs/worker_<task_id>.log` (or the per-profile SQLite DBs listed in `profile_state_dbs`) to confirm the exact root cause (never speculate).\n\n"
                f"2. AUTO-CREATE UP TO 3 HIGH-ROI BOARD WORKFLOW TASKS IN `Human: triage`:\n"
                f"   - Only for concrete, verified board/repo workflow improvements (e.g. adding `.zerofactory/prestart.sh`, fixing flaky `.zerofactory/precommit.sh`, fixing repeated test/env failures, updating repo instructions).\n"
                f"   - Create each task with `--source session_analytics_finding` (automatically parks as `P3` in `Human: triage` and dedupes against open tasks):\n"
                f'     `hermes zerofactory create "<actionable title>" --board {sa_board} --status triage --assignee human --priority P3 --source session_analytics_finding --description "<Problem + Evidence + Suggested Fix>"`\n'
                f"   - Record each created task ID in `created_task_id` on the corresponding finding.\n\n"
                f"3. OPTIONAL CUSTOM CRON TUNING & AUTOMATION (`hermes zerofactory cron`):\n"
                f"   - Review `boards[].custom_crons` in the pre-digest above (and run `hermes zerofactory cron list --board {sa_board} --json` if you need built-in cron states).\n"
                f"   - Only when telemetry reveals a concrete recurring hygiene/monitoring gap (or an existing custom cron for `{sa_board}` is repeatedly failing, noisy, or misconfigured), you may create, tune, or disable board-scoped custom crons:\n"
                f'     `hermes zerofactory cron create --name "<name>" --board {sa_board} --kind <script|both|llm> (--interval-minutes <N> | --cron "<expr>") --script "<cmd>" [--prompt "<instructions>"] --created-by session_analytics --json`\n'
                f'     `hermes zerofactory cron update <job_id> [--interval-minutes <N> | --cron "<expr>"] [--script "<cmd>"] [--prompt "<instructions>"] [--enable|--disable] --json`\n'
                f"     `hermes zerofactory cron disable <job_id>` / `hermes zerofactory cron delete <custom_id>`\n"
                f"   - Prefer `script` (0 tokens) or `both` (script-gated LLM: exit 0 + non-empty stdout wakes LLM with stdout context; exit 0 + empty stdout or exit 75 skips cleanly at 0 tokens) over unconditional `llm`.\n"
                f"   - Document every custom cron created, updated, or disabled in `summary_markdown` and `findings` below.\n\n"
                f"{platform_step}"
                f"5. SAVE STRUCTURED ANALYTICS REPORT TO AGENTS -> SUMMARIES:\n"
                f"   - Write a JSON file (e.g. `/tmp/zf_analytics_{task_id}.json`) with this exact schema:\n"
                f"     {{\n"
                f'       "headline": "1 concise operational sentence for {sa_board}",\n'
                f'       "summary_markdown": "Concise markdown bullets summarizing token efficiency, top hotspots, and improvements (link tasks as [task_id](task://task_id))",\n'
                f'       "findings": [\n'
                f"         {{\n"
                f'           "title": "Actionable title",\n'
                f'           "scope": "board" | "platform",\n'
                f'           "board_slug": "{sa_board}" or null if platform,\n'
                f'           "category": "repo_workflow" | "deterministic_script" | "prompt_tuning" | "token_efficiency" | "zerofactory_platform",\n'
                f'           "severity": "high" | "medium" | "low",\n'
                f'           "problem": "What is failing or wasting tokens",\n'
                f'           "evidence": "Specific metrics, task IDs, or session IDs",\n'
                f'           "suggested_fix": "Concrete engineering change",\n'
                f'           "task_ids": ["zf-..."],\n'
                f'           "session_ids": ["sess-..."],\n'
                f'           "created_task_id": "optional new triage task id",\n'
                f'           "issue_url": "optional GitHub feature request URL"\n'
                f"         }}\n"
                f"       ]\n"
                f"     }}\n"
                f"   - Persist it by running:\n"
                f"     `hermes zerofactory record-analytics --task {task_id} --board {sa_board} --window-hours {sa_hours} --json-file /tmp/zf_analytics_{task_id}.json`\n\n"
                f"6. COMPLETE & CLOSE THE ANALYTICS TASK:\n"
                f"   - Run: `hermes zerofactory move {task_id} done`\n"
            )
        elif is_recovery:
            failure_info = json.dumps(task_meta.get("last_worker_failure") or {})
            precommit_err = str(task_meta.get("last_precommit_error") or "None")
            blocked_rsn = str(task_meta.get("blocked_reason") or "Unknown failure")
            goal_instructions = (
                f"Your goal as Orchestrator (Autonomous Stuck-Task Recovery & Bug Reporting Protocol):\n"
                f"Task {task_id} failed repeatedly during execution and was routed to you for one autonomous recovery check.\n"
                f"- Failure Summary: {blocked_rsn}\n"
                f"- Last Worker Failure: {failure_info}\n"
                f"- Last Precommit Error:\n{precommit_err}\n"
                f"- Worker Log Path: ~/.hermes/logs/worker_{task_id}.log\n\n"
                f"IMPORTANT DIAGNOSTIC RULES:\n"
                f"- You are diagnosing why the previous worker (zf-builder / zf-reviewer) failed — you are NOT executing the task yourself.\n"
                f"- Profile Isolation: zf-orchestrator intentionally does NOT mount zf-builder-only MCP servers (e.g. `openwiki`, which runs via Node.js `npx` in `zf-builder/config.yaml`, not Python `pip`). Missing builder tools or MCP servers in your own zf-orchestrator tool list is EXPECTED and is NEVER a Zero Factory platform bug.\n"
                f'- Inspect `Last Worker Failure`, `Last Precommit Error`, `~/.hermes/logs/worker_{task_id}.log`, and workspace state before deciding. If a worker hit a running timeout (`Exceeded running timeout`) on a resumable workflow (e.g. `openwiki/.run.json` left in `phase: "generating"`), recover with guidance to resume (`openwiki_begin`) or block for human timeout/model tuning — NEVER file `report-bug` for a worker timeout.\n\n'
                f"Diagnose the root cause and execute EXACTLY ONE of the following CLI actions before exiting:\n"
                f"1. RECOVERABLE PROJECT CODE / TEST FAILURE OR RESUMABLE WORKFLOW:\n"
                f"   If zf-builder can fix or resume this with concrete diagnostic guidance:\n"
                f'   hermes zerofactory recover {task_id} --guidance "<exact root cause and fix/resume instructions>"\n'
                f"2. ZERO FACTORY INTERNAL PLATFORM BUG:\n"
                f"   ONLY if verified by concrete dispatcher/CLI/precommit error evidence in Zero Factory itself (never for worker timeouts or tools absent from zf-orchestrator):\n"
                f'   hermes zerofactory report-bug --task {task_id} --title "<bug summary>" --body "<diagnosis>"\n'
                f"3. EXTERNAL / INFRASTRUCTURE / TIMEOUT BLOCKER REQUIRING HUMAN:\n"
                f"   If the task requires credentials, external infrastructure, timeout tuning, or human intervention:\n"
                f'   hermes zerofactory block {task_id} --reason "<clear explanation for the human operator>"\n'
            )
        elif is_auto_egm:
            goal_instructions = (
                f"Your goal as Orchestrator (Standalone Auto EGM - Non-Interactive Elephant Drafting Protocol):\n"
                f"You are the Elephant architect in standalone Auto EGM mode.\n"
                f"Your job is to inspect the codebase, commit to minimal reversible defaults without pausing for human Q&A, and record a complete technical specification for zf-goldfish audit and human approval.\n\n"
                f"1. STRICT AUTO EGM BOUNDARIES:\n"
                f"   - DO NOT post Grill-with-Docs interview questions or pause for human replies.\n"
                f"   - DO NOT run `hermes zerofactory move {task_id} triage --assignee human` or any `move`, `approve`, or `split` command.\n"
                f"   - DO NOT run `hermes zerofactory memory add` before human approval.\n\n"
                f"2. GROUND IN DOCUMENTATION & REPOSITORY PATTERNS:\n"
                f"   - Inspect repository documentation (openwiki/, README.md, architecture docs) and code in {workdir}.\n"
                f"   - Follow existing conventions and the Ponytail Ladder of Laziness (reuse existing helpers, minimal diff).\n\n"
                f"3. DRAFT TECHNICAL SPECIFICATION & COMMIT TO SUBSTRATE:\n"
                f"   - If this is a revision round, address all human feedback above and revise the previous draft.\n"
                f"   - If the task defines an `## Increment N Scope` and `## Planned Follow-up Increments`, preserve that vertical-slice boundary strictly for this spec and place all follow-up increments under `## Do Not Touch / Non-Goals` (do not expand into the full multi-increment epic).\n"
                f"   - Include these required sections in your specification markdown:\n"
                f"     * `## Assumptions & Reversible Defaults` (explicit list of every assumption and default chosen without human Q&A)\n"
                f"     * `## Existing Code to Reuse` (exact file paths and symbols to call instead of reinventing utilities)\n"
                f"     * `## Do Not Touch / Non-Goals` (explicit negative scope to prevent drive-by refactors)\n"
                f"     * Architectural boundaries, file targets, and step-by-step implementation plan\n"
                f"     * Concrete, mechanically testable acceptance criteria and verification commands\n"
                f"   - Record the finalized specification:\n"
                f'     hermes zerofactory update {task_id} --specification "<full specification markdown>"\n'
                f"   - Finish your turn cleanly with exit code 0.\n"
                f"     Zero Factory will automatically dispatch zf-goldfish to audit your specification before parking for human approval.\n"
            )
        elif is_egm:
            goal_instructions = (
                f"Your goal as Orchestrator (Sequential EGM Triage - Elephant Drafting Protocol):\n"
                f"You are the Elephant architect in the Sequential Elephant-Goldfish Model (EGM) triage pipeline.\n"
                f"Your job is to deeply investigate the codebase, resolve ambiguities, and draft an airtight, minimal technical specification.\n"
                f"Zero Factory adheres to 'stateless workers, stateful substrate': all decisions must be recorded in durable documentation (openwiki/, memory, and task metadata) so downstream workers operate without ambiguity.\n\n"
                f"1. GROUND IN DOCUMENTATION & REPOSITORY PATTERNS:\n"
                f"   - Inspect repository documentation (openwiki/, README.md, architecture docs) and code in {workdir}.\n"
                f"   - Ensure proposed designs, APIs, and libraries conform to existing conventions and the Ponytail Ladder of Laziness.\n\n"
                f"2. EVALUATE HUMAN INPUT & AMBIGUITY (GRILL-WITH-DOCS GATE):\n"
                f"   - Check the discussion comments above for any prior questions and human responses.\n"
                f"   - If there are unresolved architectural choices, design trade-offs, scope ambiguities, or missing acceptance criteria:\n"
                f"     * Formulate a structured interview question with clear, mutually exclusive options (Option A, Option B, etc.).\n"
                f"     * Format your comment EXACTLY with this structure so the UI renders interactive selection buttons for the human:\n"
                f"       ### 🎯 Grill-with-Docs: Decision Required\n"
                f"       **Question:** <Clear, targeted question>\n"
                f"       - [ ] **Option A:** <Details, trade-offs, pros/cons>\n"
                f"       - [ ] **Option B:** <Details, trade-offs, pros/cons>\n"
                f"       - [ ] **Option C:** <Details, trade-offs, pros/cons>\n"
                f"       **Documentation Context:** <Citations to openwiki/ or codebase patterns>\n\n"
                f"     * Post the question to the task discussion:\n"
                f'       hermes zerofactory comment {task_id} "<formatted interview question>"\n'
                f"     * Keep the task in Triage awaiting human reply (assign to human so the dashboard displays the interview options and the dispatcher pauses re-dispatch until answered):\n"
                f"       hermes zerofactory move {task_id} triage --assignee human\n"
                f"     * Finish your turn cleanly (DO NOT proceed with spec drafting until answered).\n\n"
                f"3. DRAFT TECHNICAL SPECIFICATION & COMMIT TO SUBSTRATE:\n"
                f"   - If the task defines an `## Increment N Scope` and `## Planned Follow-up Increments`, preserve that vertical-slice boundary strictly for this spec and place all follow-up increments under `## Do Not Touch / Non-Goals` (do not expand into the full multi-increment epic).\n"
                f"   - If all requirements are clear, draft a comprehensive technical specification including:\n"
                f"     * Exact architectural boundaries, components, and contracts\n"
                f"     * Existing Code to Reuse (exact file paths and symbols to call instead of reinventing utilities)\n"
                f"     * Do Not Touch / Non-Goals (explicit negative scope to prevent drive-by refactors)\n"
                f"     * Step-by-step implementation plan\n"
                f"     * Concrete, testable acceptance criteria\n"
                f"     * YAGNI & Ponytail justification\n"
                f"   - Record the finalized specification:\n"
                f'     hermes zerofactory update {task_id} --specification "<full specification markdown>"\n'
                f"   - Record any new conventions or architectural decisions into board memory:\n"
                f'     hermes zerofactory memory add --board {board_slug or "default"} "<rule or decision>" --category decision\n'
                f"   - DO NOT split the task or move it to todo! Finish your turn cleanly with exit code 0.\n"
                f"     Zero Factory will automatically dispatch zf-goldfish to audit your specification before human approval.\n"
            )
        else:
            goal_instructions = (
                f"Your goal as Orchestrator (Grill-with-Docs Triage Protocol):\n"
                f"Execute the Grill-with-Docs triage protocol to break down this task, resolve architectural trade-offs, and ground all decisions in repository documentation.\n"
                f"Zero Factory adheres to 'stateless workers, stateful substrate': all decisions must be recorded in durable documentation (openwiki/, memory, and task description) so downstream workers (zf-builder) operate without ambiguity.\n\n"
                f"1. GROUND IN DOCUMENTATION & REPOSITORY PATTERNS:\n"
                f"   - Inspect repository documentation (openwiki/, README.md, architecture docs) and code in {workdir}.\n"
                f"   - Ensure proposed designs, APIs, and libraries conform to existing conventions.\n\n"
                f"2. EVALUATE HUMAN INPUT & AMBIGUITY (DECISION GATE):\n"
                f"   - Check the discussion comments above for any prior questions and human responses.\n"
                f"   - If there are unresolved architectural choices, design trade-offs, scope ambiguities, or missing acceptance criteria:\n"
                f"     * Formulate a structured interview question with clear, mutually exclusive options (Option A, Option B, etc.).\n"
                f"     * Format your comment EXACTLY with this structure so the UI renders interactive selection buttons for the human:\n"
                f"       ### 🎯 Grill-with-Docs: Decision Required\n"
                f"       **Question:** <Clear, targeted question>\n"
                f"       - [ ] **Option A:** <Details, trade-offs, pros/cons>\n"
                f"       - [ ] **Option B:** <Details, trade-offs, pros/cons>\n"
                f"       - [ ] **Option C:** <Details, trade-offs, pros/cons>\n"
                f"       **Documentation Context:** <Citations to openwiki/ or codebase patterns>\n\n"
                f"     * Post the question to the task discussion:\n"
                f'       hermes zerofactory comment {task_id} "<formatted interview question>"\n'
                f"     * Keep the task in Triage awaiting human reply (assign to human so the dashboard displays the interview options and the dispatcher pauses re-dispatch until answered):\n"
                f"       hermes zerofactory move {task_id} triage --assignee human\n"
                f"     * Finish your turn cleanly (DO NOT mark blocked, DO NOT write implementation code in worktree, DO NOT open PR).\n\n"
                f"   - If all decisions have been resolved (or the human has replied with their selection in the comments):\n"
                f"     * Record any new conventions or architectural decisions into board memory:\n"
                f'       hermes zerofactory memory add --board {board_slug or "default"} "<rule or decision>" --category decision\n'
                f"     * If needed, update openwiki/ documentation or ADRs in {workdir}.\n"
                f"     * Update the task description with the finalized specification, acceptance criteria, and test plan:\n"
                f'       hermes zerofactory update {task_id} --description "<comprehensive specification & acceptance criteria>"\n'
                f"     * MULTI-REPO DECOMPOSITION (IF TASK TARGETS MULTIPLE REPOSITORIES):\n"
                f"       If this task relates to 2 or more repositories (or target_repos contains multiple repositories), Zero Factory isolates each builder task to a single repo worktree.\n"
                f"       Decompose this triage task into separate Todo tasks per repository:\n"
                f"       hermes zerofactory split {task_id} --repos <repo1,repo2,...>\n"
                f"       This will automatically create linked Todo tasks for each repository, mark this triage task done, and dispatch zf-builder for each.\n"
                f"     * SINGLE-REPO PROMOTION:\n"
                f"       If the task targets only 1 repository:\n"
                f"       hermes zerofactory move {task_id} todo --assignee zf-builder\n"
                f"     * Provide a clear triage summary confirming the handoff to zf-builder.\n"
            )

        prompt = (
            f"Task ID: {task_id}\n"
            f"Title: {title}\n"
            f"Priority: {priority}\n"
            f"Assigned Role: {assignee}\n"
            f"{repo_header}"
            f"\n"
            f"Description / Initial Goal:\n{description or 'No description provided.'}\n\n"
            f"Workspace: {workdir}\n"
            f"Git Branch: {branch_name or 'main'}\n\n"
            f"{memories_block}"
            f"{arch_block}"
            f"{deps_block}"
            f"{openwiki_info}"
            f"{prior_spec_block}"
            f"{task_comments_context}"
            f"{goal_instructions}"
        )
    elif assignee == "zf-goldfish":
        draft_spec = (
            task_meta.get("specification")
            or description
            or "No specification recorded."
        )
        revision_count = int(task_meta.get("revision_count", 0)) + int(
            task_meta.get("goldfish_revision_count", 0)
        )

        goal_instructions = (
            f"Your role as Spec Auditor (zf-goldfish):\n"
            f"You are the Goldfish Auditor in the Sequential EGM Triage Pipeline (Revision Round {revision_count}).\n"
            f"You have ZERO memory of prior turns or prior comments. You evaluate the drafted specification with radical skepticism.\n"
            f"You are strictly read-only: do not modify files and do not run shell commands.\n\n"
            f"### Drafted Specification to Audit:\n"
            f"```markdown\n{draft_spec}\n```\n\n"
            f"### Audit Guidelines (Ponytail 7-Rung Ladder of Laziness & Acceptance Criteria):\n"
            f"1. Rung 1-3 (Do Nothing / Delete / Stdlib): Is this feature truly necessary? Does it re-invent existing standard library or repository utilities? Verify the spec lists **Existing Code to Reuse** with concrete file/symbol references.\n"
            f"2. Negative Scope & Over-engineering: Verify the spec declares **Do Not Touch / Non-Goals** to bound blast radius. Flag speculative abstractions, unnecessary wrapper classes, unused configuration parameters, or premature generalizations.\n"
            f"3. Acceptance Criteria Testability: Are acceptance criteria concrete and mechanically testable? Reject vague statements like 'should be fast' or 'handle errors gracefully'.\n"
            f"4. Interface Boundaries & Multi-Repo Contracts: Are cross-service APIs, endpoints, and schemas explicitly defined without ambiguity?\n"
            f"5. Edge Cases & Concurrency: Flag unhandled failure modes, race conditions, missing timeouts, or security risks.\n\n"
            f"### Required Output:\n"
            f"1. Output your full audit report directly in your final response (Zero Factory harvests your final assistant message automatically; do NOT attempt shell commands):\n"
            f"   - 🔴 **Blocker**: Critical flaws, missing contracts, or severe over-engineering that must be revised.\n"
            f"   - 🟡 **Major**: Notable design concerns or testing gaps that should be addressed.\n"
            f"   - 🟢 **Nit**: Minor suggestions or style preferences.\n"
            f"2. End your final response with one exact verdict line as the last non-empty line:\n"
            f"   - `### SPEC AUDIT: APPROVED` (if no Blockers exist)\n"
            f"   - `### SPEC AUDIT: REVISION REQUESTED` (if one or more Blockers exist)\n"
        )

        prompt = (
            f"Task ID: {task_id}\n"
            f"Title: {title}\n"
            f"Priority: {priority}\n"
            f"Assigned Role: {assignee}\n"
            f"{repo_header}\n"
            f"Original Goal / Description:\n{description or 'No description provided.'}\n\n"
            f"Workspace: {workdir}\n\n"
            f"{memories_block}"
            f"{arch_block}"
            f"{goal_instructions}"
        )
    else:
        # Fail-closed: if the worktree cannot be verified clean, treat it as a
        # potential conflict and route to the conflict-resolution prompt rather
        # than the generic implement prompt (an unverifiable worktree must not
        # be advanced as if it were clean).
        conflict_check_verified = True
        _files: list[str] = []
        _cc_err = ""
        try:
            conflict_check_verified, _files, _cc_err = (
                _d().check_unresolved_conflicts_safe(Path(workdir))
            )
        except Exception as e:  # defensive: safe wrapper should not raise
            conflict_check_verified, _cc_err = False, str(e)
        # Conflict state lives in metadata (conflict_retries set by the
        # conflict handlers); titles carry no state markers.
        has_conflict = (
            int(task_meta.get("conflict_retries") or 0) > 0
            or (not conflict_check_verified and Path(workdir).exists())
            or (conflict_check_verified and Path(workdir).exists() and bool(_files))
        )
        if automerge_enabled and is_docs_only:
            precommit_doc_line = (
                "- You MUST verify that `./.zerofactory/precommit.sh` executes and passes cleanly before completing the task.\n"
                if has_precommit_script
                else ""
            )
            automerge_builder_block = (
                "🚨 CRITICAL: AUTO-MERGE ACTIVE (DOCS-ONLY)\n"
                "This documentation task is operating in Auto-Merge mode. Upon approval by `zf-reviewer`, this PR will be merged directly into the base branch WITHOUT human review.\n"
                "- Verify Markdown frontmatter validity, accurate links, and factual alignment with the codebase.\n"
                f"{precommit_doc_line}"
                "- Unit/integration tests are NOT required for docs-only updates.\n\n"
            )
        elif automerge_enabled:
            automerge_builder_block = (
                "🚨 CRITICAL: AUTO-MERGE ACTIVE\n"
                "This task is operating in Auto-Merge mode. Upon approval by `zf-reviewer`, this PR will be merged directly into the base branch WITHOUT human review.\n"
                "- You MUST write comprehensive, robust automated tests covering all new logic and edge cases.\n"
                "- You MUST verify that `./.zerofactory/precommit.sh` executes and passes cleanly before completing the task.\n"
                "- Missing tests or unverified changes will be rejected by the reviewer.\n\n"
            )
        else:
            automerge_builder_block = ""

        # Load review comments, precommit failures, and recovery guidance for BOTH
        # normal and conflict-resolution dispatches so zf-builder never misses
        # orchestrator recovery guidance or precommit errors when a conflict is active.
        review_comments_prompt = ""
        is_precommit_fail = False
        try:
            _db = Path(os.environ.get("ZEROFACTORY_DB") or get_db_path())
            if _db.exists():
                with sqlite3.connect(str(_db)) as _c:
                    _c.row_factory = sqlite3.Row
                    _cur = _c.cursor()
                    _cur.execute(
                        "SELECT author, body, created_at FROM task_comments WHERE task_id = ? ORDER BY created_at ASC",
                        (task_id,),
                    )
                    _rows = _cur.fetchall()
                    _rev_rows = [
                        r
                        for r in _rows
                        if "[github review" in r["body"].lower()
                        or "[github pr" in r["body"].lower()
                        or r["author"] == "zf-reviewer"
                        or (
                            r["author"] != assignee
                            and not (
                                r["author"] == "dispatcher"
                                and r["body"].startswith(
                                    ("Retrying:", "Blocked:", "Recovered")
                                )
                            )
                        )
                    ]
                    if _rev_rows:
                        _cmt_blocks = []
                        for idx, r in enumerate(_rev_rows, 1):
                            _cmt_blocks.append(
                                f"### Review Comment #{idx} (by @{r['author']}):\n{r['body']}"
                            )
                        is_precommit_fail = any(
                            "deterministic precommit failed" in r["body"].lower()
                            for r in _rev_rows
                        )
                        if is_precommit_fail:
                            review_comments_prompt = (
                                "🚨 CRITICAL: DETERMINISTIC PRECOMMIT CHECKS FAILED\n"
                                "The automated precommit checks (.zerofactory/precommit.sh) failed during auto-commit.\n"
                                "You must fix the formatting, build/typecheck, or test failures before completing:\n\n"
                                + "\n\n".join(_cmt_blocks)
                                + "\n\n"
                            )
                        else:
                            review_comments_prompt = (
                                "🚨 CRITICAL: PULL REQUEST REVIEW COMMENTS TO ADDRESS\n"
                                "The reviewer / human has submitted the following review comments on your Pull Request.\n"
                                "You must address EVERY review comment in your implementation:\n\n"
                                + "\n\n".join(_cmt_blocks)
                                + "\n\n"
                            )
        except Exception as e:
            _log.debug("Could not inspect task_comments for worker prompt: %s", e)

        if has_conflict:
            if conflict_check_verified and Path(workdir).exists():
                conflicted_files = _files
            elif not conflict_check_verified:
                conflicted_files = []  # unverifiable -> fall back to marker scan / git status
            else:
                conflicted_files = []
            file_list_str = (
                "\n".join(f"- {f}" for f in conflicted_files)
                if conflicted_files
                else "- (Unverifiable or no unmerged files; check `git status` for unmerged files)"
            )
            prompt = (
                f"Task ID: {task_id}\n"
                f"Title: {title}\n"
                f"Priority: {priority}\n"
                f"Assigned Role: {assignee}\n"
                f"{repo_header}"
                f"\n"
                f"Description:\n{description or 'No description provided.'}\n\n"
                f"Workspace: {workdir}\n"
                f"Git Branch: {branch_name or 'main'}\n\n"
                f"{memories_block}"
                f"{arch_block}"
                f"{deps_block}"
                f"{automerge_builder_block}"
                f"{prestart_block}"
                f"{review_comments_prompt}"
                f"🚨 CRITICAL: MERGE CONFLICT DETECTED WITH MAIN BRANCH\n"
                f"The latest changes from the main branch conflict with this task branch.\n"
                f"Conflicted files:\n{file_list_str}\n\n"
                f"Your goal as Builder (Conflict Resolution):\n"
                f"1. Inspect each conflicted file in {workdir}.\n"
                f"2. Resolve all conflict markers (`<<<<<<<`, `=======`, `>>>>>>>`), reconciling incoming changes with your task implementation.\n"
                f"3. Ensure NO conflict markers remain in any files.\n"
                f"4. Apply targeted edits (search/replace or localized chunk edits) rather than rewriting entire files to conserve tokens.\n"
                f"5. Run the repository test suites and linters to verify everything compiles and passes cleanly.\n"
                f"6. Hand off for re-review (marks work finished; the dispatcher re-commits, pushes, and syncs the PR):\n"
                f"   hermes zerofactory move {task_id} done\n\n"
                f"NOTE: Do NOT run git commands (git add/commit/push). The factory dispatcher automatically verifies clean conflict resolution and commits with 'fix(merge): resolve merge conflicts with main' upon handoff.\n"
            )
        else:
            if review_comments_prompt and is_precommit_fail:
                goal_instructions = (
                    f"Your goal as Builder (Fix Precommit Failures):\n"
                    f"1. Inspect the precommit failure output above.\n"
                    f"2. Run `./.zerofactory/precommit.sh` in your workspace ({workdir}) to reproduce the failure.\n"
                    f"3. Fix all issues until `./.zerofactory/precommit.sh` exits cleanly with code 0.\n"
                    f"4. When verified clean, mark the task as complete using:\n"
                    f"   hermes zerofactory move {task_id} done\n\n"
                    f"NOTE: Do NOT run git commands (git add/commit/push). The factory dispatcher automatically verifies precommit and commits upon completion.\n"
                )
            elif review_comments_prompt:
                goal_instructions = (
                    f"Your goal as Builder (Fix Review Comments):\n"
                    f"1. Carefully address every review comment listed above in your workspace ({workdir}).\n"
                    f"2. Apply targeted, concise code edits rather than rewriting or bloating files.\n"
                    f"3. Run automated tests and linters in your workspace to verify correctness.\n"
                    f"4. When finished, hand off for re-review (marks work finished; the dispatcher re-commits, pushes, and syncs the PR):\n"
                    f"   hermes zerofactory move {task_id} done\n"
                    f"5. Provide a summary of how each review comment was resolved.\n"
                    f'   - You may also reply to each addressed review comment on GitHub so the discussion thread shows the resolution: for inline review comments use the replies endpoint `gh api repos/<owner>/<repo>/pulls/<pr>/comments/<comment_id>/replies -f body="[AI:zf-builder] <response>" -F commit_id=<head sha>` (the `<comment_id>` is the numeric \'GitHub review comment id\' in each comment\'s footer; the PR number/owner/repo come from `gh pr view <branch> --json number,url`); for plain conversation comments, post `gh pr comment <pr> --body "[AI:zf-builder] <response>"` instead.\n'
                    f"   - AI ATTRIBUTION: Any GitHub PR comment you post (e.g. `gh pr comment`) MUST begin with `[AI:zf-builder]` so humans can distinguish agent output.\n\n"
                    f"NOTE: Do NOT run git commands (git add/commit/push/checkout). The factory dispatcher automatically stages, commits, and pushes your fixes to the PR upon handoff.\n"
                )
            else:
                verify_step = (
                    "3. Run `./.zerofactory/precommit.sh` in your workspace and verify it exits with code 0 before handoff.\n"
                    if has_precommit_script
                    else "3. Verify your changes with tests, linters, or typechecks.\n"
                )
                goal_instructions = (
                    f"Your goal:\n"
                    f"1. Read the task requirements and explore the codebase in your workspace ({workdir}).\n"
                    f"2. Implement the required changes cleanly, adhering to repository patterns.\n"
                    f"   - TOKEN EFFICIENCY: Apply targeted search/replace or hunk edits instead of rewriting entire files.\n"
                    f"{verify_step}"
                    f"4. When finished, mark the task as complete using:\n"
                    f"   hermes zerofactory move {task_id} done\n"
                    f"   (or if you are genuinely blocked on human input or external dependencies, run:\n"
                    f'   hermes zerofactory move {task_id} blocked --reason "human-gate")\n'
                    f"5. Provide a summary of your changes.\n"
                    f"   - AI ATTRIBUTION: Any GitHub PR comment you post (e.g. `gh pr comment`) MUST begin with `[AI:zf-builder]` so humans can distinguish agent output.\n\n"
                    f"NOTE: Do NOT run git commands (git add/commit/push/checkout). Your worktree is already synced with latest main. The factory dispatcher automatically stages, commits, and opens PRs upon task completion.\n"
                )

            prompt = (
                f"Task ID: {task_id}\n"
                f"Title: {title}\n"
                f"Priority: {priority}\n"
                f"Assigned Role: {assignee}\n"
                f"{repo_header}"
                f"\n"
                f"Description:\n{description or 'No description provided.'}\n\n"
                f"Workspace: {workdir}\n"
                f"Git Branch: {branch_name or 'main'}\n\n"
                f"{memories_block}"
                f"{arch_block}"
                f"{deps_block}"
                f"{automerge_builder_block}"
                f"{prestart_block}"
                f"{review_comments_prompt}"
                f"{goal_instructions}"
            )

    from paths import get_hermes_home

    cmd = [hermes_bin, "-p", assignee]
    if is_unattended_approvals_enabled():
        cmd.extend(["--yolo", "--accept-hooks"])
    cmd.extend(["--cli", "chat"])
    if resolved_reasoning_override:
        cmd.extend(["--reasoning", resolved_reasoning_override])
    if resolved_max_turns_override is not None:
        cmd.extend(["--max-turns", str(resolved_max_turns_override)])
    cmd.extend(["-q", sanitize_hermes_query(prompt)])

    log_dir = get_hermes_home() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file_path = log_dir / f"worker_{task_id}.log"

    extra_env = {
        "HERMES_KANBAN_TASK": task_id,
        "HERMES_KANBAN_STOP_NUDGE": "0",
        "HERMES_KANBAN_WORKSPACE": str(workdir),
        "TERMINAL_CWD": str(workdir),
        "HERMES_PROFILE": assignee,
    }
    is_auto_egm_worker = (
        assignee == "zf-orchestrator"
        and bool(task_meta.get("auto_egm"))
        and task_meta.get("triage_phase") != "recovery"
    )
    if is_auto_egm_worker:
        extra_env["ZEROFACTORY_WORKFLOW_KIND"] = "auto_egm"
    env = build_minimal_child_env(extra_env)
    if not is_auto_egm_worker:
        env.pop("ZEROFACTORY_WORKFLOW_KIND", None)

    try:
        cleanup_process_artifacts(task_id)
        exit_prefix = log_dir / f"worker_{task_id}"
        wrapped_cmd = build_shell_wrapper(cmd, exit_prefix)

        log_f = open(log_file_path, "ab")
        try:
            os.utime(log_file_path, None)
        except Exception:
            pass
        spawn_time = time.time()
        proc = subprocess.Popen(
            wrapped_cmd,
            cwd=str(workdir),
            stdin=subprocess.DEVNULL,
            stdout=log_f,
            stderr=subprocess.STDOUT,
            env=env,
            start_new_session=True,
        )
        log_f.close()
        _active_workers[task_id] = proc
        _log.info(
            "Spawned %s worker for task %s (PID: %d, cwd: %s)",
            assignee,
            task_id,
            proc.pid,
            workdir,
        )

        # Detect session_id from profile's state.db (only if started around this spawn).
        # Resolution goes through the shared helper so the dispatcher and the
        # dashboard agree on which state.db a profile owns.
        session_id = None
        state_db_path = getattr(
            _d(), "resolve_profile_state_db", resolve_profile_state_db
        )(assignee)
        if state_db_path is not None and state_db_path.exists():
            resolved_state = state_db_path.resolve()
            uri = resolved_state.as_uri() + "?mode=ro"
            # Poll up to 3 seconds for Hermes to initialize and record its session
            poll_attempts = 1 if os.environ.get("ZEROFACTORY_SKIP_WORKER_SPAWN") else 6
            for _ in range(poll_attempts):
                try:
                    try:
                        s_conn = sqlite3.connect(uri, uri=True, timeout=2.0)
                    except Exception:
                        s_conn = sqlite3.connect(str(resolved_state), timeout=2.0)
                    with closing(s_conn) as s_conn:
                        s_cur = s_conn.cursor()
                        # Match sessions started around this spawn that explicitly reference this task_id
                        # in the session title (e.g. "Task ID: zf-...") or working directory to avoid
                        # cross-task contamination when multiple workers run under the same profile.
                        s_cur.execute(
                            """
                            SELECT id FROM sessions
                            WHERE started_at >= ?
                              AND (
                                  (title IS NOT NULL AND title LIKE ?)
                                  OR (cwd IS NOT NULL AND cwd LIKE ?)
                              )
                            ORDER BY started_at DESC LIMIT 1
                            """,
                            (spawn_time - 2.0, f"%{task_id}%", f"%{task_id}%"),
                        )
                        s_row = s_cur.fetchone()
                        if s_row:
                            session_id = s_row[0]
                            break
                except Exception:
                    pass
                if proc.poll() is not None:
                    break
                time.sleep(0.5)

        steps.end(
            "ok",
            f"pid={proc.pid} session={session_id or 'auto'} "
            f"quality_mode={resolved_quality_mode} "
            f"reasoning={resolved_reasoning_override or 'inherit'} "
            f"max_turns={resolved_max_turns_override or 'default'}",
        )
        return proc.pid, session_id
    except Exception as e:
        steps.end("error", f"{type(e).__name__}: {e}")
        _log.error("Failed to spawn %s worker for task %s: %s", assignee, task_id, e)
        return None, None

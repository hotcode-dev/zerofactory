"""Unit tests for dispatcher/worker_spawner.py: agent worker spawning, session isolation, and environment injection."""

import json
import os
import sqlite3
import tempfile
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import dispatcher
from dispatcher.worker_spawner import (
    run_worktree_prestart,
    spawn_agent_worker,
)


def test_langfuse_env_helper_removed():
    """Verify legacy Langfuse env injection has been removed."""
    assert not hasattr(dispatcher, "_inject_langfuse_env")
    assert callable(run_worktree_prestart)


def test_spawn_agent_worker_skip_env():
    """When ZEROFACTORY_SKIP_WORKER_SPAWN is set, spawn returns None immediately."""
    with patch.dict(os.environ, {"ZEROFACTORY_SKIP_WORKER_SPAWN": "1"}):
        pid, sess = spawn_agent_worker(
            "t1", "Title", "Desc", "P1", "zf-builder", "/tmp", "task/t1"
        )
        assert pid is None
        assert sess is None


def test_spawn_agent_worker_cmd_and_session_isolation():
    """Verify hermes command structure, start_new_session=True, and session matching."""
    with (
        tempfile.NamedTemporaryFile(suffix=".db") as tmp_db,
        tempfile.TemporaryDirectory() as tmp_ws,
    ):
        conn = sqlite3.connect(tmp_db.name)
        conn.execute(
            """
            CREATE TABLE sessions (
                id TEXT PRIMARY KEY,
                title TEXT,
                cwd TEXT,
                started_at REAL
            )
            """
        )
        now = time.time()
        # Concurrent session from other task
        conn.execute(
            "INSERT INTO sessions VALUES ('sess-other', 'Task ID: zf-other', '/ws/other', ?)",
            (now + 0.1,),
        )
        # Session for target task
        conn.execute(
            "INSERT INTO sessions VALUES ('sess-mine', 'Task ID: zf-mine', ?, ?)",
            (tmp_ws, now),
        )
        conn.commit()
        conn.close()

        import dispatcher

        with (
            patch.object(
                dispatcher, "resolve_profile_state_db", return_value=Path(tmp_db.name)
            ),
            patch(
                "dispatcher.worker_spawner.is_unattended_approvals_enabled",
                return_value=False,
            ),
            patch("subprocess.Popen") as mock_popen,
            patch.dict(os.environ, {}, clear=False),
        ):
            os.environ.pop("ZEROFACTORY_SKIP_WORKER_SPAWN", None)
            mock_proc = MagicMock()
            mock_proc.pid = 99999
            mock_proc.poll.return_value = None
            mock_popen.return_value = mock_proc

            pid, sess = spawn_agent_worker(
                task_id="zf-mine",
                title="My Task",
                assignee="zf-reviewer",
                priority="P0",
                description="Test isolation",
                workspace_path=tmp_ws,
                branch_name="task/zf-mine",
            )

            assert pid == 99999
            assert sess == "sess-mine"
            assert mock_popen.called
            args, kwargs = mock_popen.call_args
            cmd = args[0]
            env = kwargs.get("env", {})

            assert "--yolo" not in cmd
            assert "--accept-hooks" not in cmd
            assert cmd[0] == "sh"
            assert cmd[1] == "-c"
            assert "zf-runner" in cmd
            assert kwargs.get("start_new_session") is True
            assert env.get("HERMES_PROFILE") == "zf-reviewer"


def test_spawn_agent_worker_cleans_artifacts():
    """Verify spawn_agent_worker calls cleanup_process_artifacts and builds wrapper."""
    with (
        tempfile.TemporaryDirectory() as tmp_ws,
        patch("dispatcher.worker_spawner.cleanup_process_artifacts") as mock_cleanup,
        patch(
            "dispatcher.worker_spawner.build_shell_wrapper",
            wraps=lambda cmd, prefix: ["wrapped"] + cmd,
        ) as mock_wrap,
        patch("subprocess.Popen") as mock_popen,
        patch.dict(os.environ, {}, clear=False),
    ):
        os.environ.pop("ZEROFACTORY_SKIP_WORKER_SPAWN", None)
        mock_proc = MagicMock()
        mock_proc.pid = 1111
        mock_proc.poll.return_value = 0
        mock_popen.return_value = mock_proc

        spawn_agent_worker(
            task_id="t-clean",
            title="Clean test",
            assignee="zf-builder",
            priority="P1",
            description="desc",
            workspace_path=tmp_ws,
            branch_name="task/t-clean",
        )

        mock_cleanup.assert_called_once_with("t-clean")
        assert mock_wrap.called
        args, _ = mock_popen.call_args
        assert args[0][0] == "wrapped"


def _spawn_builder_with_comment(body: str, task_id: str) -> str:
    """Spawn zf-builder against a temp DB holding one task_comments row; return the prompt."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "kanban.db"
        conn = sqlite3.connect(db_path)
        conn.execute(
            """
            CREATE TABLE task_comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT,
                author TEXT,
                body TEXT,
                created_at INTEGER
            )
            """
        )
        conn.execute(
            "INSERT INTO task_comments (task_id, author, body, created_at) VALUES (?, 'zf-reviewer', ?, 1)",
            (task_id, body),
        )
        conn.commit()
        conn.close()

        import dispatcher

        with (
            patch.object(
                dispatcher,
                "check_unresolved_conflicts_safe",
                return_value=(True, [], ""),
            ),
            patch("subprocess.Popen") as mock_popen,
            patch.dict(os.environ, {"ZEROFACTORY_DB": str(db_path)}),
        ):
            os.environ.pop("ZEROFACTORY_SKIP_WORKER_SPAWN", None)
            mock_proc = MagicMock()
            mock_proc.pid = 42424
            mock_proc.poll.return_value = None
            mock_popen.return_value = mock_proc

            pid, _sess = spawn_agent_worker(
                task_id=task_id,
                title="Fix Task",
                description="desc",
                priority="P1",
                assignee="zf-builder",
                workspace_path=os.getcwd(),
                branch_name=f"task/{task_id}",
            )

        assert pid == 42424
        return mock_popen.call_args[0][0][-1]


def test_spawn_builder_precommit_failure_goal():
    """A precommit-failure comment routes the builder to 'Fix Precommit Failures'."""
    prompt = _spawn_builder_with_comment(
        "[github pr] deterministic precommit failed: test suite failed",
        "zf-prefail",
    )
    assert "Your goal as Builder (Fix Precommit Failures)" in prompt
    assert "./.zerofactory/precommit.sh" in prompt
    assert "Your goal as Builder (Fix Review Comments)" not in prompt


def test_spawn_builder_review_comments_goal():
    """A non-precommit review comment routes the builder to 'Fix Review Comments'."""
    prompt = _spawn_builder_with_comment(
        "[github pr] add type hints to the public API",
        "zf-review",
    )
    assert "Your goal as Builder (Fix Review Comments)" in prompt
    assert "Your goal as Builder (Fix Precommit Failures)" not in prompt


def test_spawn_agent_worker_orchestrator_grill_with_docs():
    """Verify zf-orchestrator spawns with Grill-with-Docs triage protocol prompt."""
    with (
        patch("subprocess.Popen") as mock_popen,
        patch.dict(os.environ, {}, clear=False),
    ):
        os.environ.pop("ZEROFACTORY_SKIP_WORKER_SPAWN", None)
        mock_proc = MagicMock()
        mock_proc.pid = 12345
        mock_proc.poll.return_value = None
        mock_popen.return_value = mock_proc

        pid, sess = spawn_agent_worker(
            task_id="zf-triage-1",
            title="[Triage] [Feature] Implement Webhook Support",
            assignee="zf-orchestrator",
            priority="P1",
            description="Add webhook dispatch on task complete",
            workspace_path="/tmp",
            branch_name="task/zf-triage-1",
        )

        assert pid == 12345
        assert mock_popen.called
        args, kwargs = mock_popen.call_args
        cmd = args[0]
        prompt = cmd[-1]

        assert "Grill-with-Docs Triage Protocol" in prompt
        assert "stateless workers, stateful substrate" in prompt
        assert "### 🎯 Grill-with-Docs: Decision Required" in prompt
        assert "Option A:" in prompt
        assert kwargs.get("env", {}).get("HERMES_PROFILE") == "zf-orchestrator"


def test_spawn_agent_worker_with_repo_alias_and_architecture():
    """Verify repo_alias, architecture context, and dependency context are injected into prompt."""
    import dispatcher

    with (
        patch("subprocess.Popen") as mock_popen,
        patch.object(
            dispatcher,
            "digest_board_architecture_context",
            return_value="🌐 SYSTEM ARCHITECTURE & MULTI-REPO TOPOLOGY:\n- Active Target Repository: `api-gw`",
        ),
        patch.object(
            dispatcher,
            "digest_parent_and_peer_tasks_context",
            return_value="🔗 TASK DEPENDENCIES & RELATED FEATURES:\n- Upstream Completed Dependencies:\n  * #t-1 [common-lib]: Done",
        ),
        patch.dict(os.environ, {}, clear=False),
    ):
        os.environ.pop("ZEROFACTORY_SKIP_WORKER_SPAWN", None)
        mock_proc = MagicMock()
        mock_proc.pid = 54321
        mock_proc.poll.return_value = None
        mock_popen.return_value = mock_proc

        pid, sess = spawn_agent_worker(
            task_id="t-99",
            title="Implement Gateway Route",
            assignee="zf-builder",
            priority="P1",
            description="Add new route",
            workspace_path="/tmp",
            branch_name="task/t-99",
            board_slug="my-board",
            repo_alias="api-gw",
        )

        assert pid == 54321
        assert mock_popen.called
        args, _ = mock_popen.call_args
        prompt = args[0][-1]

        assert "Repository: api-gw" in prompt
        assert "SYSTEM ARCHITECTURE & MULTI-REPO TOPOLOGY" in prompt
        assert "TASK DEPENDENCIES & RELATED FEATURES" in prompt


def test_spawn_agent_worker_refuses_without_valid_workspace_path():
    """Verify that zf-builder and zf-reviewer fail-closed if workspace_path is missing or nonexistent."""
    with (
        patch("subprocess.Popen") as mock_popen,
        patch.dict(os.environ, {"ZEROFACTORY_SKIP_GIT": ""}, clear=False),
    ):
        os.environ.pop("ZEROFACTORY_SKIP_WORKER_SPAWN", None)

        # 1. zf-builder with None workspace_path
        pid, sess = spawn_agent_worker(
            task_id="t-fail-1",
            title="Fail Task",
            assignee="zf-builder",
            priority="P1",
            description="No ws",
            workspace_path=None,
            branch_name="task/t-fail-1",
        )
        assert pid is None
        assert sess is None
        assert not mock_popen.called

        # 2. zf-builder with nonexistent workspace_path
        pid, sess = spawn_agent_worker(
            task_id="t-fail-2",
            title="Fail Task",
            assignee="zf-builder",
            priority="P1",
            description="Bad ws",
            workspace_path="/path/does/not/exist/ever/12345",
            branch_name="task/t-fail-2",
        )
        assert pid is None
        assert sess is None
        assert not mock_popen.called

        # 3. zf-reviewer with None workspace_path
        pid, sess = spawn_agent_worker(
            task_id="t-fail-3",
            title="Fail Review",
            assignee="zf-reviewer",
            priority="P1",
            description="No ws",
            workspace_path=None,
            branch_name="task/t-fail-3",
        )
        assert pid is None
        assert sess is None
        assert not mock_popen.called


def test_spawn_auto_egm_orchestrator_prompt_prior_spec_and_env(
    tmp_path: Path, monkeypatch
):
    """Auto EGM prompt forbids interviews/memory add, requires Assumptions section, injects prior spec on revision, and exports ZEROFACTORY_WORKFLOW_KIND=auto_egm."""
    monkeypatch.delenv("ZEROFACTORY_SKIP_WORKER_SPAWN", raising=False)
    mock_proc = MagicMock(pid=4242)
    mock_proc.poll.return_value = None

    meta = json.dumps(
        {
            "egm": True,
            "auto_egm": True,
            "triage_phase": "elephant_drafting",
            "revision_count": 1,
            "specification": "## Assumptions & Reversible Defaults\n- Prior draft content",
        }
    )

    with (
        patch("subprocess.Popen", return_value=mock_proc) as mock_popen,
        patch.object(dispatcher, "digest_board_memories_context", return_value=""),
        patch.object(dispatcher, "digest_board_architecture_context", return_value=""),
        patch.object(
            dispatcher, "digest_parent_and_peer_tasks_context", return_value=""
        ),
    ):
        pid, _ = spawn_agent_worker(
            task_id="t-aegm-sp",
            title="Auto EGM Spec Task",
            description="Build feature",
            priority="P2",
            assignee="zf-orchestrator",
            workspace_path=str(tmp_path),
            branch_name="task/t-aegm-sp",
            board_slug="demo",
            metadata=meta,
        )

    assert pid == 4242
    args, kwargs = mock_popen.call_args
    prompt = args[0][-1]
    assert "Standalone Auto EGM" in prompt
    assert "## Assumptions & Reversible Defaults" in prompt
    assert "DO NOT post Grill-with-Docs interview questions" in prompt
    assert "DO NOT run `hermes zerofactory memory add`" in prompt
    assert "## Increment N Scope" in prompt
    assert "## Planned Follow-up Increments" in prompt
    assert "Prior draft content" in prompt
    assert kwargs["env"].get("ZEROFACTORY_WORKFLOW_KIND") == "auto_egm"


def test_spawn_goldfish_prompt_strips_comments_and_cli_comment_instruction(
    tmp_path: Path, monkeypatch
):
    """zf-goldfish prompt enforces zero-context auditing: no prior task_comments, no CLI comment command, canonical SPEC AUDIT verdict format."""
    from dashboard.db import init_db

    db_file = tmp_path / "gf_prompt.db"
    monkeypatch.setenv("ZEROFACTORY_DB", str(db_file))
    monkeypatch.delenv("ZEROFACTORY_SKIP_WORKER_SPAWN", raising=False)
    init_db(force=True)

    with sqlite3.connect(str(db_file)) as conn:
        conn.execute(
            "INSERT INTO tasks (id, title, status, assignee, priority, created_at, updated_at) "
            "VALUES ('t-gf-ctx', 'Spec Audit', 'todo', 'zf-goldfish', 'P2', 1, 1)"
        )
        conn.execute(
            "INSERT INTO task_comments (task_id, author, body, created_at) "
            "VALUES ('t-gf-ctx', 'user', 'SECRET_PRIOR_THREAD_CONTEXT', 2)"
        )
        conn.commit()

    mock_proc = MagicMock(pid=4343)
    mock_proc.poll.return_value = None
    with (
        patch("subprocess.Popen", return_value=mock_proc) as mock_popen,
        patch.object(dispatcher, "digest_board_memories_context", return_value=""),
        patch.object(dispatcher, "digest_board_architecture_context", return_value=""),
        patch.object(
            dispatcher, "digest_parent_and_peer_tasks_context", return_value=""
        ),
    ):
        pid, _ = spawn_agent_worker(
            task_id="t-gf-ctx",
            title="Spec Audit",
            description="Goal",
            priority="P2",
            assignee="zf-goldfish",
            workspace_path=str(tmp_path),
            branch_name="task/t-gf-ctx",
            board_slug="demo",
            metadata=json.dumps({"specification": "### Draft Spec\nDetails"}),
        )

    assert pid == 4343
    args, kwargs = mock_popen.call_args
    prompt = args[0][-1]
    assert "SECRET_PRIOR_THREAD_CONTEXT" not in prompt
    assert "hermes zerofactory comment" not in prompt
    assert "### SPEC AUDIT: APPROVED" in prompt
    assert "### SPEC AUDIT: REVISION REQUESTED" in prompt
    assert "ZEROFACTORY_WORKFLOW_KIND" not in kwargs["env"]


def test_spawn_agent_worker_docs_only_automerge_and_conditional_precommit(
    tmp_path, monkeypatch
):
    """Docs-only automerge suppresses test-writing boilerplate; default builder conditionally requires precommit.sh."""
    import sqlite3

    import dispatcher

    monkeypatch.delenv("ZEROFACTORY_SKIP_WORKER_SPAWN", raising=False)
    db_file = tmp_path / "docs_only.db"
    monkeypatch.setenv("ZEROFACTORY_DB", str(db_file))
    with sqlite3.connect(str(db_file)) as conn:
        conn.execute(
            "CREATE TABLE boards (slug TEXT PRIMARY KEY, automerge INTEGER DEFAULT 1, quality_mode TEXT DEFAULT 'default')"
        )
        conn.execute(
            "CREATE TABLE tasks (id TEXT PRIMARY KEY, board_slug TEXT, title TEXT, status TEXT, assignee TEXT, priority TEXT, tags TEXT, metadata TEXT, created_at INTEGER, updated_at INTEGER)"
        )
        conn.execute(
            "CREATE TABLE task_comments (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, author TEXT, body TEXT, created_at INTEGER)"
        )
        conn.execute("INSERT INTO boards (slug, automerge) VALUES ('demo', 1)")
        conn.execute(
            "INSERT INTO tasks (id, board_slug, title, status, assignee, priority, tags, metadata, created_at, updated_at) "
            "VALUES ('t-doc', 'demo', 'docs(openwiki): sync', 'running', 'zf-builder', 'P2', '[\"automerge\"]', '{\"source\": \"openwiki_sync\", \"docs_only\": true}', 1, 1)"
        )
        conn.commit()

    ws_no_precommit = tmp_path / "ws_no_pc"
    ws_no_precommit.mkdir()
    ws_with_precommit = tmp_path / "ws_with_pc"
    (ws_with_precommit / ".zerofactory").mkdir(parents=True)
    (ws_with_precommit / ".zerofactory" / "precommit.sh").write_text(
        "#!/bin/sh\nexit 0\n"
    )

    mock_proc = MagicMock(pid=9191)
    mock_proc.poll.return_value = None

    with (
        patch("subprocess.Popen", return_value=mock_proc) as mock_popen,
        patch.object(dispatcher, "digest_board_memories_context", return_value=""),
        patch.object(dispatcher, "digest_board_architecture_context", return_value=""),
        patch.object(
            dispatcher, "digest_parent_and_peer_tasks_context", return_value=""
        ),
        patch.object(dispatcher, "digest_reviewer_git_context", return_value=""),
        patch.object(
            dispatcher,
            "check_unresolved_conflicts_safe",
            return_value=(True, [], ""),
        ),
    ):
        # 1. Docs-only builder with metadata=None falls back to DB metadata & omits test-writing requirement
        spawn_agent_worker(
            task_id="t-doc",
            title="docs(openwiki): sync",
            description="Sync docs",
            priority="P2",
            assignee="zf-builder",
            workspace_path=str(ws_no_precommit),
            branch_name="task/t-doc",
            board_slug="demo",
            metadata=None,
        )
        builder_doc_prompt = mock_popen.call_args[0][0][-1]
        assert builder_doc_prompt.startswith("Task ID: t-doc\n")
        assert "AUTO-MERGE ACTIVE (DOCS-ONLY)" in builder_doc_prompt
        assert "Unit/integration tests are NOT required" in builder_doc_prompt
        assert "./.zerofactory/precommit.sh" not in builder_doc_prompt

        # 2. Docs-only reviewer also suppresses test-coverage rejection rule
        spawn_agent_worker(
            task_id="t-doc",
            title="docs(openwiki): sync",
            description="Sync docs",
            priority="P2",
            assignee="zf-reviewer",
            workspace_path=str(ws_with_precommit),
            branch_name="task/t-doc",
            board_slug="demo",
            metadata=None,
        )
        reviewer_doc_prompt = mock_popen.call_args[0][0][-1]
        assert reviewer_doc_prompt.startswith("Task ID: t-doc\n")
        assert "AUTO-MERGE ACTIVE (DOCS-ONLY)" in reviewer_doc_prompt
        assert "Unit/integration tests are NOT required" in reviewer_doc_prompt
        assert "./.zerofactory/precommit.sh" in reviewer_doc_prompt

        # 3. Default non-automerge builder conditionally requires ./.zerofactory/precommit.sh only when present
        with sqlite3.connect(str(db_file)) as conn:
            conn.execute("UPDATE boards SET automerge = 0 WHERE slug = 'demo'")
            conn.commit()

        spawn_agent_worker(
            task_id="t-code-1",
            title="Fix bug",
            description="Fix",
            priority="P2",
            assignee="zf-builder",
            workspace_path=str(ws_with_precommit),
            branch_name="task/t-code-1",
            board_slug="demo",
            metadata="{}",
        )
        with_pc_prompt = mock_popen.call_args[0][0][-1]
        assert "Run `./.zerofactory/precommit.sh`" in with_pc_prompt

        spawn_agent_worker(
            task_id="t-code-2",
            title="Fix bug",
            description="Fix",
            priority="P2",
            assignee="zf-builder",
            workspace_path=str(ws_no_precommit),
            branch_name="task/t-code-2",
            board_slug="demo",
            metadata="{}",
        )
        no_pc_prompt = mock_popen.call_args[0][0][-1]
        assert "./.zerofactory/precommit.sh" not in no_pc_prompt
        assert "Verify your changes with tests, linters, or typechecks." in no_pc_prompt


def test_spawn_recovery_orchestrator_profile_isolation_and_setup_skip_untested(
    tmp_path, monkeypatch
):
    """Recovery prompt warns zf-orchestrator about builder-only MCP servers & resumable timeouts;
    source='setup' tasks pass skip_untested_check=True to reviewer context."""
    import json

    import dispatcher

    monkeypatch.delenv("ZEROFACTORY_SKIP_WORKER_SPAWN", raising=False)
    ws = tmp_path / "ws_rec"
    ws.mkdir()

    mock_proc = MagicMock(pid=9292)
    mock_proc.poll.return_value = None

    with (
        patch("subprocess.Popen", return_value=mock_proc) as mock_popen,
        patch.object(dispatcher, "digest_board_memories_context", return_value=""),
        patch.object(dispatcher, "digest_board_architecture_context", return_value=""),
        patch.object(
            dispatcher, "digest_parent_and_peer_tasks_context", return_value=""
        ),
        patch.object(
            dispatcher, "digest_reviewer_git_context", return_value=""
        ) as mock_rev_ctx,
    ):
        spawn_agent_worker(
            task_id="zf-rec-openwiki",
            title="chore(repo): setup OpenWiki machine-readable agent documentation",
            description="Setup OpenWiki via MCP",
            priority="P0",
            assignee="zf-orchestrator",
            workspace_path=str(ws),
            branch_name="task/zf-rec-openwiki",
            board_slug="demo",
            metadata=json.dumps(
                {
                    "source": "setup",
                    "triage_phase": "recovery",
                    "blocked_reason": "Worker timeout",
                    "last_worker_failure": {
                        "retcode": -9,
                        "reason": "Exceeded running timeout (3603s > 3600s)",
                    },
                }
            ),
        )
        rec_prompt = mock_popen.call_args[0][0][-1]
        assert "Profile Isolation" in rec_prompt
        assert "zf-builder-only MCP servers" in rec_prompt
        assert "worker_zf-rec-openwiki.log" in rec_prompt
        assert "NEVER file `report-bug` for a worker timeout" in rec_prompt

        spawn_agent_worker(
            task_id="zf-setup-rev",
            title="chore(repo): setup Zero Factory precommit script",
            description="Setup precommit",
            priority="P0",
            assignee="zf-reviewer",
            workspace_path=str(ws),
            branch_name="task/zf-setup-rev",
            board_slug="demo",
            metadata=json.dumps({"source": "setup"}),
        )
        assert mock_rev_ctx.call_args.kwargs["skip_untested_check"] is True


def test_sanitize_hermes_query_escapes_rich_closing_tags():
    """Unescaped Rich closing tags (e.g. oklch(L C H [/ a]) or regex [/\\\\]) must be escaped."""
    from dispatcher.worker_spawner import sanitize_hermes_query

    assert sanitize_hermes_query("oklch(L C H [/ a])") == r"oklch(L C H \[/ a])"
    assert sanitize_hermes_query("[/]") == r"\[/]"
    assert sanitize_hermes_query("[/bold]") == r"\[/bold]"
    assert sanitize_hermes_query("[/a\nb]") == "\\[/a\nb]"
    assert sanitize_hermes_query("const re = /[/\\\\]/g;") == "const re = /\\[/\\\\]/g;"
    # Already-escaped odd backslash runs stay untouched; even backslash runs get escaped.
    assert sanitize_hermes_query(r"\[/ a]") == r"\[/ a]"
    assert sanitize_hermes_query(r"\\[/ a]") == r"\\\[/ a]"
    # Normal brackets, AI attribution tags, and markdown links are untouched.
    plain = "[AI:zf-reviewer] see [docs](https://example.com) and [1, 2]"
    assert sanitize_hermes_query(plain) == plain


def test_spawn_agent_worker_sanitizes_rich_closing_tags_in_reviewer_diff(
    tmp_path, monkeypatch
):
    """Reviewer prompts embedding diffs with [/ a] pass escaped -q prompt to hermes CLI."""
    import dispatcher

    monkeypatch.delenv("ZEROFACTORY_SKIP_WORKER_SPAWN", raising=False)
    ws = tmp_path / "ws_rich_tag"
    ws.mkdir()

    mock_proc = MagicMock(pid=9393)
    mock_proc.poll.return_value = None

    diff_with_oklch = (
        "+// oklch(...) format: oklch(L C H [/ a])\n+const re = /[/\\\\]/;"
    )
    with (
        patch("subprocess.Popen", return_value=mock_proc) as mock_popen,
        patch.object(dispatcher, "digest_board_memories_context", return_value=""),
        patch.object(dispatcher, "digest_board_architecture_context", return_value=""),
        patch.object(
            dispatcher, "digest_parent_and_peer_tasks_context", return_value=""
        ),
        patch.object(
            dispatcher, "digest_reviewer_git_context", return_value=diff_with_oklch
        ),
    ):
        spawn_agent_worker(
            task_id="zf-rich-01",
            title="fix(core): oklch parser",
            description="Handle oklch(L C H [/ a])",
            priority="P2",
            assignee="zf-reviewer",
            workspace_path=str(ws),
            branch_name="task/zf-rich-01",
            board_slug="demo",
        )
        wrapped_cmd = mock_popen.call_args[0][0]
        # Wrapped command is ["bash", "-c", "<shlex joined cmd>", ...]; inspect the shell command string.
        joined = " ".join(wrapped_cmd)
        assert r"\[/ a]" in joined
        assert "oklch(L C H [/ a])" not in joined


def test_spawn_agent_worker_includes_recovery_guidance_during_conflict(
    tmp_path, monkeypatch
):
    """Conflict-resolution builder prompts must still surface task_comments (recovery guidance & precommit errors)."""
    import json
    import sqlite3

    import dispatcher

    db_path = tmp_path / "zf.db"
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "CREATE TABLE task_comments (id INTEGER PRIMARY KEY, task_id TEXT, author TEXT, body TEXT, created_at INTEGER)"
        )
        conn.execute(
            "INSERT INTO task_comments (task_id, author, body, created_at) VALUES (?, ?, ?, ?)",
            (
                "zf-conf-guid",
                "zf-orchestrator",
                "🔄 **[Task Recovery]** Guidance: split expect line so slop gate passes.",
                1000,
            ),
        )
        conn.commit()

    monkeypatch.setenv("ZEROFACTORY_DB", str(db_path))
    monkeypatch.delenv("ZEROFACTORY_SKIP_WORKER_SPAWN", raising=False)
    ws = tmp_path / "ws_conf_guid"
    ws.mkdir()

    mock_proc = MagicMock(pid=9494)
    mock_proc.poll.return_value = None

    with (
        patch("subprocess.Popen", return_value=mock_proc) as mock_popen,
        patch.object(dispatcher, "digest_board_memories_context", return_value=""),
        patch.object(dispatcher, "digest_board_architecture_context", return_value=""),
        patch.object(
            dispatcher, "digest_parent_and_peer_tasks_context", return_value=""
        ),
        patch.object(
            dispatcher,
            "check_unresolved_conflicts_safe",
            return_value=(True, [], ""),
        ),
    ):
        spawn_agent_worker(
            task_id="zf-conf-guid",
            title="fix(core): conflict plus recovery",
            description="Fix bug",
            priority="P2",
            assignee="zf-builder",
            workspace_path=str(ws),
            branch_name="task/zf-conf-guid",
            board_slug="demo",
            metadata=json.dumps({"conflict_retries": 1}),
        )
        joined = " ".join(mock_popen.call_args[0][0])
        assert "MERGE CONFLICT DETECTED WITH MAIN BRANCH" in joined
        assert "split expect line so slop gate passes" in joined

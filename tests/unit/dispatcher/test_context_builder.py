"""Unit tests for dispatcher/context_builder.py: conventional commit formatting, memory injection, reviewer git context."""

import sqlite3
import subprocess
from pathlib import Path

from dispatcher.context_builder import (
    build_po_ideation_digest,
    digest_board_architecture_context,
    digest_board_memories_context,
    digest_parent_and_peer_tasks_context,
    digest_reviewer_git_context,
    format_conventional_message,
)


def test_conventional_commit_formatting():
    """Verify title parsing, badge stripping, and scope extraction."""
    cases = [
        (
            "REFACTOR: Extract shared reverseMap + regex encode/decode helpers (9x duplicated reverse-map construction, 3x duplicated global-regex substitution pairs) in src/dict.ts",
            "zf-fb4215f1",
            "refactor(dict): extract shared reverseMap + regex encode/decode helpers",
        ),
        (
            "BUG FIX [P0] dispatcher promote/spawn ignore parent dependencies: task dispatched before its prerequisites are done",
            "zf-86d5c7f5",
            "fix(dispatcher): promote/spawn ignore parent dependencies: task dispatched before its prerequisites are done",
        ),
        (
            "SECURITY: Remove committed API gateway secrets (.env) from git history",
            "zf-9493d068",
            "fix(security): remove committed API gateway secrets from git history",
        ),
        (
            "feat: implement base92 encoding",
            "zf-123",
            "feat: implement base92 encoding",
        ),
        (
            "Add unit tests for stuck task reaper in test_plugin.py",
            "zf-456",
            "test(test_plugin): add unit tests for stuck task reaper",
        ),
    ]

    for title, task_id, expected_subj in cases:
        subj, body = format_conventional_message(title, task_id)
        assert subj == expected_subj
        assert f"Task: {task_id}" in body


def test_digest_board_memories_context(tmp_path: Path):
    """Verify board memories retrieval, tag formatting, and limit enforcement."""
    db_file = tmp_path / "test.db"
    with sqlite3.connect(str(db_file)) as conn:
        conn.execute(
            """
            CREATE TABLE board_memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                board_slug TEXT,
                category TEXT,
                content TEXT,
                tags TEXT,
                author TEXT,
                created_at INTEGER
            )
            """
        )
        conn.execute(
            """
            INSERT INTO board_memories (board_slug, category, content, tags, author, created_at)
            VALUES ('repo-a', 'gotcha', 'Always run lint before commit', '["lint", "ci"]', 'zf-reviewer', 1000)
            """
        )
        conn.commit()

    # Board with memories
    context = digest_board_memories_context("repo-a", db_path=str(db_file))
    assert "REPOSITORY KNOWLEDGE & CONVENTIONS" in context
    assert "[gotcha] Always run lint before commit [tags: lint, ci]" in context

    # Board with no memories
    empty_context = digest_board_memories_context("repo-empty", db_path=str(db_file))
    assert empty_context == ""

    # None board slug
    assert digest_board_memories_context(None) == ""


def test_digest_reviewer_git_context_non_git(tmp_path: Path):
    """Non-git workspace returns empty string."""
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    assert digest_reviewer_git_context(empty_dir) == ""


def test_digest_reviewer_git_context_with_commits(tmp_path: Path):
    """Git workspace produces pre-digested commits, diffstat, and diff."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(
        ["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"], cwd=str(repo), check=True
    )
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"], cwd=str(repo), check=True
    )

    (repo / "base.txt").write_text("line 1\n")
    subprocess.run(["git", "add", "."], cwd=str(repo), check=True)
    subprocess.run(
        ["git", "commit", "-m", "initial commit"],
        cwd=str(repo),
        check=True,
        capture_output=True,
    )

    # Branch to task/feature
    subprocess.run(
        ["git", "checkout", "-b", "task/feature"],
        cwd=str(repo),
        check=True,
        capture_output=True,
    )
    (repo / "feature.py").write_text("def hello():\n    return 'world'\n")
    subprocess.run(["git", "add", "."], cwd=str(repo), check=True)
    subprocess.run(
        ["git", "commit", "-m", "feat: add hello function"],
        cwd=str(repo),
        check=True,
        capture_output=True,
    )

    ctx = digest_reviewer_git_context(repo, target_branch="main")
    assert "Pre-Digested PR Changes" in ctx
    assert "feature.py" in ctx
    assert "feat: add hello function" in ctx


def test_digest_reviewer_git_context_diff_limits(tmp_path: Path):
    """Medium diffs (<=400 lines) are not truncated; oversized diffs are truncated with warning."""
    repo = tmp_path / "repo_limits"
    repo.mkdir()
    subprocess.run(
        ["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"], cwd=str(repo), check=True
    )
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"], cwd=str(repo), check=True
    )
    (repo / "base.txt").write_text("init\n")
    subprocess.run(["git", "add", "."], cwd=str(repo), check=True)
    subprocess.run(
        ["git", "commit", "-m", "initial"],
        cwd=str(repo),
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "checkout", "-b", "task/medium"],
        cwd=str(repo),
        check=True,
        capture_output=True,
    )

    # 200-line change fits within the 400-line / 24,000-char default cap
    medium_lines = "\n".join(f"x_{i} = {i}" for i in range(200)) + "\n"
    (repo / "medium.py").write_text(medium_lines)
    subprocess.run(["git", "add", "."], cwd=str(repo), check=True)
    subprocess.run(
        ["git", "commit", "-m", "feat: add medium module"],
        cwd=str(repo),
        check=True,
        capture_output=True,
    )

    ctx_medium = digest_reviewer_git_context(repo, target_branch="main")
    assert "x_199 = 199" in ctx_medium
    assert "Truncated Preview" not in ctx_medium

    # Explicit smaller cap triggers truncation + scorecard warning
    ctx_truncated = digest_reviewer_git_context(
        repo, target_branch="main", max_diff_lines=50, max_diff_chars=24000
    )
    assert "diff truncated for token efficiency" in ctx_truncated
    assert "Truncated Preview" in ctx_truncated

    # Forwarding spec_text and skip_untested_check works cleanly
    spec = "## Do Not Touch\n- Do not touch `medium.py`\n"
    ctx_dnt = digest_reviewer_git_context(
        repo, target_branch="main", spec_text=spec, skip_untested_check=True
    )
    assert "[do_not_touch_violation]" in ctx_dnt
    assert "[untested_production_diff]" not in ctx_dnt


def test_digest_board_architecture_context(tmp_path: Path):
    """Verify system architecture notes and multi-repo topology extraction."""
    db_file = tmp_path / "test.db"
    with sqlite3.connect(str(db_file)) as conn:
        conn.execute(
            """
            CREATE TABLE boards (
                slug TEXT PRIMARY KEY,
                name TEXT,
                architecture TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE board_repositories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                board_slug TEXT,
                repo_alias TEXT,
                git_url TEXT,
                target_branch TEXT,
                additional_reviewer_usernames TEXT DEFAULT '[]'
            )
            """
        )
        conn.execute(
            "INSERT INTO boards (slug, name, architecture) VALUES ('b-multi', 'Multi-Repo', 'Services communicate via Kafka events.')"
        )
        conn.execute(
            "INSERT INTO board_repositories (board_slug, repo_alias, git_url, target_branch) VALUES ('b-multi', 'gateway', 'git@github.com:org/gateway.git', 'main')"
        )
        conn.execute(
            "INSERT INTO board_repositories (board_slug, repo_alias, git_url, target_branch) VALUES ('b-multi', 'auth-service', 'git@github.com:org/auth.git', 'main')"
        )
        conn.commit()

    ctx = digest_board_architecture_context(
        "b-multi", current_repo_alias="gateway", db_path=str(db_file)
    )
    assert "SYSTEM ARCHITECTURE & MULTI-REPO TOPOLOGY" in ctx
    assert "Active Target Repository: `gateway`" in ctx
    assert "auth-service" in ctx
    assert "../auth-service/" in ctx
    assert "Services communicate via Kafka events." in ctx


def test_digest_parent_and_peer_tasks_context(tmp_path: Path):
    """Verify parent blocker and peer relation extraction."""
    db_file = tmp_path / "test.db"
    with sqlite3.connect(str(db_file)) as conn:
        conn.execute(
            """
            CREATE TABLE tasks (
                id TEXT PRIMARY KEY,
                title TEXT,
                status TEXT,
                repo_alias TEXT,
                pr_url TEXT,
                metadata TEXT,
                created_at INTEGER
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE task_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                parent_id TEXT,
                child_id TEXT,
                link_type TEXT
            )
            """
        )
        conn.execute(
            "INSERT INTO tasks (id, title, status, repo_alias, pr_url, created_at) VALUES ('t-1', 'Update common lib', 'done', 'common-lib', 'https://github.com/org/common/pull/1', 100)"
        )
        conn.execute(
            "INSERT INTO tasks (id, title, status, repo_alias, pr_url, created_at) VALUES ('t-2', 'Update auth service', 'running', 'auth-service', '', 200)"
        )
        conn.execute(
            "INSERT INTO tasks (id, title, status, repo_alias, pr_url, created_at) VALUES ('t-3', 'Update gateway', 'todo', 'gateway', '', 300)"
        )

        # t-2 is blocked by t-1 (blocks) and relates to t-3 (relates_to)
        conn.execute(
            "INSERT INTO task_links (parent_id, child_id, link_type) VALUES ('t-1', 't-2', 'blocks')"
        )
        conn.execute(
            "INSERT INTO task_links (parent_id, child_id, link_type) VALUES ('t-2', 't-3', 'relates_to')"
        )
        conn.commit()

    ctx = digest_parent_and_peer_tasks_context("t-2", db_path=str(db_file))
    assert "TASK DEPENDENCIES & RELATED FEATURES" in ctx
    assert "Upstream Completed Dependencies:" in ctx
    assert "#t-1 [common-lib]: Update common lib" in ctx
    assert "(PR: https://github.com/org/common/pull/1)" in ctx
    assert "Related Peer Tasks in this Feature:" in ctx
    assert "#t-3 [gateway]: Update gateway" in ctx


def test_digest_board_memories_excludes_rejected_proposal(tmp_path: Path):
    """digest_board_memories_context excludes rejected_proposal memories from worker prompts."""
    db_file = tmp_path / "test_rej.db"
    with sqlite3.connect(str(db_file)) as conn:
        conn.execute(
            """
            CREATE TABLE board_memories (
                id TEXT PRIMARY KEY,
                board_slug TEXT,
                category TEXT,
                content TEXT,
                tags TEXT,
                author TEXT,
                created_at INTEGER
            )
            """
        )
        conn.execute(
            "INSERT INTO board_memories VALUES ('m1', 'b1', 'gotcha', 'Keep WAL mode on', '[]', 'user', 100)"
        )
        conn.execute(
            "INSERT INTO board_memories VALUES ('m2', 'b1', 'rejected_proposal', 'Dismissed proposal: Dark mode', '[\"proposal:dark mode\"]', 'user', 200)"
        )
        conn.commit()

    ctx = digest_board_memories_context("b1", db_path=str(db_file))
    assert "Keep WAL mode on" in ctx
    assert "Dismissed proposal: Dark mode" not in ctx
    assert "rejected_proposal" not in ctx


def test_build_po_ideation_digest_bounds_size_and_enforces_symlink_confinement(
    tmp_path: Path,
):
    """build_po_ideation_digest preserves dedup lists first under truncation, reads quickstart.md, and blocks symlink escapes."""
    db_file = tmp_path / "po_digest.db"
    repo_root = tmp_path / "repo-a"
    repo_root.mkdir()
    (repo_root / "openwiki").mkdir()
    (repo_root / "openwiki" / "quickstart.md").write_text(
        "# Quickstart\nCore modules overview.\n", encoding="utf-8"
    )
    (repo_root / "openwiki" / ".page-manifest.json").write_text(
        '{"pages": {"arch": {"title": "Architecture"}, "api": {"title": "API Routes"}}}',
        encoding="utf-8",
    )

    # Create a secret file outside repo_root and symlink ROADMAP.md to it
    outside_secret = tmp_path / "outside_secret.txt"
    outside_secret.write_text("TOP_SECRET_OUTSIDE_REPO_DATA", encoding="utf-8")
    (repo_root / "ROADMAP.md").symlink_to(outside_secret)

    # Second repo with huge legitimate docs/ROADMAP.md to test size truncation
    repo_b = tmp_path / "repo-b"
    (repo_b / "docs").mkdir(parents=True)
    (repo_b / "docs" / "ROADMAP.md").write_text(
        "ROADMAP_CHUNK " * 2000, encoding="utf-8"
    )

    with sqlite3.connect(str(db_file)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE boards (slug TEXT PRIMARY KEY, description TEXT, architecture TEXT)"
        )
        conn.execute(
            "CREATE TABLE board_repositories (id INTEGER PRIMARY KEY AUTOINCREMENT, board_slug TEXT, repo_alias TEXT, git_url TEXT, target_branch TEXT, additional_reviewer_usernames TEXT DEFAULT '[]')"
        )
        conn.execute(
            "CREATE TABLE tasks (id TEXT PRIMARY KEY, board_slug TEXT, title TEXT, status TEXT, priority TEXT, updated_at INTEGER, created_at INTEGER)"
        )
        conn.execute(
            "CREATE TABLE board_memories (id TEXT PRIMARY KEY, board_slug TEXT, task_id TEXT, category TEXT, content TEXT, tags TEXT, author TEXT, created_at INTEGER, updated_at INTEGER)"
        )
        conn.execute(
            "INSERT INTO boards VALUES ('b-po', ?, ?)",
            ("Goal prose " * 400, "Architecture notes " * 300),
        )
        conn.execute(
            "INSERT INTO tasks VALUES ('t-open', 'b-po', 'Active Billing Work', 'todo', 'P1', 500, 500)"
        )
        conn.execute(
            "INSERT INTO tasks VALUES ('t-done', 'b-po', 'Shipped Auth Flow', 'done', 'P2', 400, 400)"
        )
        conn.execute(
            "INSERT INTO board_memories VALUES ('m-rej', 'b-po', NULL, 'rejected_proposal', 'Dismissed proposal: Crypto Payments — Reason: out of scope', '[\"proposal:crypto payments\"]', 'user', 600, 600)"
        )
        conn.commit()

        digest = build_po_ideation_digest(
            conn,
            "b-po",
            max_bytes=2048,
            db_path=str(db_file),
            linked_repos=[
                {"repo_alias": "repo-a", "path": str(repo_root)},
                {"repo_alias": "repo-b", "path": str(repo_b)},
            ],
        )

    assert len(digest.encode("utf-8")) <= 2048
    # Dedup lists are preserved first even under aggressive truncation
    assert "Dismissed proposal: Crypto Payments" in digest
    assert "Active Billing Work" in digest
    assert "Shipped Auth Flow" in digest
    # Symlink outside repo_root MUST NOT leak
    assert "TOP_SECRET_OUTSIDE_REPO_DATA" not in digest

    # With standard 32 KB budget, quickstart.md, manifest, and docs/ROADMAP.md are included
    with sqlite3.connect(str(db_file)) as conn:
        conn.row_factory = sqlite3.Row
        full_digest = build_po_ideation_digest(
            conn,
            "b-po",
            max_bytes=32768,
            db_path=str(db_file),
            linked_repos=[
                {"repo_alias": "repo-a", "path": str(repo_root)},
                {"repo_alias": "repo-b", "path": str(repo_b)},
            ],
        )
    assert len(full_digest.encode("utf-8")) <= 32768
    assert "Core modules overview." in full_digest
    assert "Architecture" in full_digest
    assert "ROADMAP_CHUNK" in full_digest
    assert "TOP_SECRET_OUTSIDE_REPO_DATA" not in full_digest


def test_build_po_ideation_digest_includes_po_follow_up_increment_continuity(
    tmp_path: Path,
):
    """build_po_ideation_digest surfaces Planned Follow-up Increments from recent po_ideation tasks only and skips terminal 'None' entries."""
    db_file = tmp_path / "po_continuity.db"
    with sqlite3.connect(str(db_file)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE boards (slug TEXT PRIMARY KEY, description TEXT, architecture TEXT)"
        )
        conn.execute(
            "CREATE TABLE tasks (id TEXT PRIMARY KEY, board_slug TEXT, title TEXT, description TEXT, status TEXT, priority TEXT, metadata TEXT, updated_at INTEGER, created_at INTEGER)"
        )
        conn.execute(
            "CREATE TABLE board_memories (id TEXT PRIMARY KEY, board_slug TEXT, task_id TEXT, category TEXT, content TEXT, tags TEXT, author TEXT, created_at INTEGER, updated_at INTEGER)"
        )
        conn.execute("INSERT INTO boards VALUES ('b-inc', 'Build great features', '')")
        conn.execute(
            "INSERT INTO tasks VALUES (?, 'b-inc', ?, ?, 'done', 'P3', ?, 900, 800)",
            (
                "t-po-1",
                "Analytics Dashboard (Increment 1: Core Metrics)",
                "## Grounding Provenance\nTier 1\n\n## Big Feature Vision\nFull analytics\n\n"
                "## Planned Follow-up Increments\n- Increment 2: CSV export and saved filters\n- Increment 3: Alerting\n\n"
                "## Acceptance Criteria\n- Renders metrics",
                '{"source": "po_ideation"}',
            ),
        )
        conn.execute(
            "INSERT INTO tasks VALUES (?, 'b-inc', ?, ?, 'done', 'P3', ?, 850, 750)",
            (
                "t-po-final",
                "Webhooks (Increment 2: Retry Policy)",
                "## Planned Follow-up Increments\nNone — completes the feature.\n",
                '{"source": "po_ideation"}',
            ),
        )
        conn.execute(
            "INSERT INTO tasks VALUES (?, 'b-inc', ?, ?, 'done', 'P2', ?, 950, 850)",
            (
                "t-scanner",
                "Remove dead helper",
                "## Planned Follow-up Increments\n- Should not appear because source is idle_scanner\n",
                '{"source": "idle_scanner"}',
            ),
        )
        conn.commit()

        digest = build_po_ideation_digest(
            conn, "b-inc", max_bytes=32768, db_path=str(db_file), linked_repos=[]
        )

    assert "### Recent Big-Feature Increment Plans (PO Continuity)" in digest
    assert "Analytics Dashboard (Increment 1: Core Metrics)" in digest
    assert "Increment 2: CSV export and saved filters" in digest
    assert "Webhooks (Increment 2: Retry Policy) — Follow-up:" not in digest
    assert "Should not appear because source is idle_scanner" not in digest


def test_digest_reviewer_git_context_signature_has_no_dead_branch_param():
    """Regression guard: ``branch_name`` was never read by the body (Ponytail
    Rung 1 dead-param removal). The second positional must stay max_diff_lines
    (int) so a str cannot shift into it from stale call sites."""
    import inspect

    params = inspect.signature(digest_reviewer_git_context).parameters
    assert "branch_name" not in params
    assert list(params)[1] == "max_diff_lines"

"""Unit tests for dashboard/memory_service.py: FTS5 recall, Git staleness, Reflect, and extraction."""

from __future__ import annotations

import json
import sqlite3
import subprocess
from pathlib import Path

from dashboard.memory_service import (
    apply_reflect_actions,
    check_memory_staleness,
    compute_dedup_key,
    extract_and_record_memory,
    get_repo_head_sha,
    is_junk_memory_fragment,
    list_rejected_proposals,
    normalize_file_path,
    normalize_memory_content,
    record_rejected_proposal_memory,
    reflect_board_memories,
    search_board_memories,
)
from migrations.runner import run_migrations


def _init_migrated_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    run_migrations(conn)
    return conn


def test_normalize_memory_content_and_file_path():
    """Verify stripping of quotes, backticks, casefolding, and path normalizing."""
    assert normalize_memory_content("  `*Important Rule*`  ") == "important rule"
    assert normalize_file_path("./src/utils/file.ts") == "src/utils/file.ts"
    assert normalize_file_path("src\\utils\\file.ts") == "src/utils/file.ts"


def test_compute_dedup_key():
    """Deterministic fingerprint from file list and category."""
    files = ["src/b.py", "src/a.py", "./src/b.py"]
    key = compute_dedup_key(files, category="bug-fix")
    assert key == "src/a.py,src/b.py:bug-fix"
    assert compute_dedup_key([]) is None
    assert compute_dedup_key(None) is None


def test_junk_fragment_rejection_and_regex_hardening():
    """Code signatures, CSS blocks, and truncated fragments are rejected by extraction."""
    assert is_junk_memory_fragment("HeuristicRule, recommendation: string) =>")
    assert is_junk_memory_fragment(".filter-btn, .img-view-tab { color: red }")
    assert is_junk_memory_fragment("root entry = published API, do not break it).")
    assert is_junk_memory_fragment(
        'An "openwiki docs sync" task that ships with zero openwiki/ changes and a'
    )
    assert not is_junk_memory_fragment(
        "Always run db migrations before starting the worker."
    )

    conn = _init_migrated_db()
    conn.execute(
        "INSERT INTO boards (slug, description, created_at, updated_at, auto_record_memory) VALUES ('b1', '', 1, 1, 1)"
    )
    conn.commit()

    noisy_code = (
        "const fn = (rule: HeuristicRule, recommendation: string) => null;\n"
        "const css = 'rule: .filter-btn, .tab { display: flex }';\n"
    )
    assert extract_and_record_memory(conn, "b1", noisy_code) == []


def test_extract_and_record_memory_basic_and_dedup():
    """Reviewer feedback containing GOTCHA: is extracted, stored, and deduplicated."""
    conn = _init_migrated_db()
    conn.execute(
        "INSERT INTO boards (slug, description, created_at, updated_at, auto_record_memory) VALUES ('test-board', '', 1, 1, 1)"
    )
    conn.commit()

    feedback = "LGTM! One note for future: **GOTCHA**: Always run db migrations before starting worker."
    recorded = extract_and_record_memory(
        conn, "test-board", feedback, task_id=None, author="zf-reviewer"
    )

    assert len(recorded) == 1
    assert recorded[0]["category"] == "gotcha"
    assert "Always run db migrations before starting worker" in recorded[0]["content"]
    assert recorded[0]["status"] == "active"

    # Second run with same feedback deduplicates
    assert extract_and_record_memory(conn, "test-board", feedback) == []


def test_extract_and_record_memory_board_disabled():
    """When board has auto_record_memory disabled, nothing is extracted."""
    conn = _init_migrated_db()
    conn.execute(
        "INSERT INTO boards (slug, description, created_at, updated_at, auto_record_memory) VALUES ('disabled-board', '', 1, 1, 0)"
    )
    conn.commit()

    assert (
        extract_and_record_memory(
            conn, "disabled-board", "GOTCHA: Should not be saved at all."
        )
        == []
    )


def test_search_board_memories_fts5_role_scope_and_path_boost():
    """search_board_memories filters by active status + role_scope and ranks by path overlap + FTS5 BM25."""
    conn = _init_migrated_db()
    conn.execute(
        "INSERT INTO boards (slug, description, created_at, updated_at) VALUES ('b1', '', 1, 1)"
    )
    rows = [
        (
            "m-reaper",
            "b1",
            None,
            "gotcha",
            "Always set busy_timeout in dispatcher/reaper.py before writes.",
            '["sqlite"]',
            "zf-reviewer",
            100,
            100,
            "active",
            "zf-builder",
            '["dispatcher/reaper.py"]',
            None,
            None,
            None,
        ),
        (
            "m-rev-only",
            "b1",
            None,
            "convention",
            "Reviewer-only checklist: check net_test_deletion on fixture PRs.",
            '["review"]',
            "zf-reviewer",
            110,
            110,
            "active",
            "zf-reviewer",
            "[]",
            None,
            None,
            None,
        ),
        (
            "m-superseded",
            "b1",
            None,
            "gotcha",
            "Old superseded rule about busy_timeout in reaper.py.",
            "[]",
            "zf-reviewer",
            120,
            120,
            "superseded",
            "all",
            '["dispatcher/reaper.py"]',
            None,
            "m-reaper",
            None,
        ),
        (
            "m-rej-prop",
            "b1",
            None,
            "rejected_proposal",
            "Dismissed proposal: Native mobile app for reaper.py",
            '["proposal:native mobile app"]',
            "user",
            130,
            130,
            "active",
            "all",
            "[]",
            None,
            None,
            None,
        ),
    ]
    conn.executemany(
        """
        INSERT INTO board_memories (
            id, board_slug, task_id, category, content, tags, author,
            created_at, updated_at, status, role_scope, scope_paths,
            evidence_sha, superseded_by, last_verified_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    conn.commit()

    # Builder role excludes reviewer-only, superseded, and rejected_proposal
    builder_res = search_board_memories(
        "b1",
        query="busy_timeout reaper",
        conn=conn,
        role="zf-builder",
        task_paths=["dispatcher/reaper.py"],
    )
    assert [m["id"] for m in builder_res] == ["m-reaper"]

    # Reviewer role sees reviewer-only (and excludes builder-only)
    rev_res = search_board_memories(
        "b1", query="net_test_deletion", conn=conn, role="zf-reviewer"
    )
    assert [m["id"] for m in rev_res] == ["m-rev-only"]


def test_check_memory_staleness_git_evidence_sha(tmp_path: Path):
    """Zero-token Git staleness check flags memories whose scope_paths changed since evidence_sha."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"], cwd=repo, check=True
    )
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)

    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "b.py").write_text("y = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)
    sha1 = get_repo_head_sha(repo)
    assert sha1

    # Modify only a.py in a second commit
    (repo / "a.py").write_text("x = 2\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.py"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "update a"], cwd=repo, check=True)

    conn = _init_migrated_db()
    conn.execute(
        "INSERT INTO boards (slug, description, created_at, updated_at) VALUES ('b1', '', 1, 1)"
    )
    conn.execute(
        """
        INSERT INTO board_memories (
            id, board_slug, category, content, tags, author, created_at, updated_at,
            status, role_scope, scope_paths, evidence_sha
        ) VALUES
        ('m-stale', 'b1', 'gotcha', 'Rule about a.py behavior', '[]', 'user', 1, 1, 'active', 'all', '["a.py"]', ?),
        ('m-fresh', 'b1', 'gotcha', 'Rule about b.py behavior', '[]', 'user', 2, 2, 'active', 'all', '["b.py"]', ?)
        """,
        (sha1, sha1),
    )
    conn.commit()

    res = check_memory_staleness(conn, "b1", repo_path=repo)
    assert res["checked"] == 2
    assert res["flagged_stale"] == 1
    assert res["stale_ids"] == ["m-stale"]

    statuses = {
        r["id"]: r["status"]
        for r in conn.execute("SELECT id, status FROM board_memories").fetchall()
    }
    assert statuses == {"m-stale": "needs_reverify", "m-fresh": "active"}


def test_reflect_board_memories_deterministic_and_apply_actions():
    """Reflect archives junk, supersedes exact duplicates, and applies merge/verify actions cleanly."""
    conn = _init_migrated_db()
    conn.execute(
        "INSERT INTO boards (slug, description, created_at, updated_at) VALUES ('b1', '', 1, 1)"
    )
    conn.execute(
        """
        INSERT INTO board_memories (
            id, board_slug, category, content, tags, author, created_at, updated_at, status
        ) VALUES
        ('m-junk', 'b1', 'gotcha', 'HeuristicRule, recommendation: string) =>', '[]', 'task-done', 10, 10, 'active'),
        ('m-dup-old', 'b1', 'convention', 'Run npm install in worktrees first.', '[]', 'zf-reviewer', 20, 20, 'active'),
        ('m-dup-new', 'b1', 'convention', '  Run   npm install in worktrees first. ', '[]', 'zf-reviewer', 30, 30, 'active'),
        ('m-a', 'b1', 'gotcha', 'First note about OpenWiki sync headers.', '[]', 'zf-reviewer', 40, 40, 'active'),
        ('m-b', 'b1', 'gotcha', 'Second note about OpenWiki sync headers.', '[]', 'zf-reviewer', 50, 50, 'active')
        """
    )
    conn.commit()

    res = reflect_board_memories(conn, "b1", use_llm=False)
    assert res["ok"] is True
    assert len(res["deterministic"]["applied"]) == 2

    # Apply a merge action over m-a and m-b
    merged = apply_reflect_actions(
        conn,
        "b1",
        [
            {
                "action": "merge",
                "source_ids": ["m-a", "m-b"],
                "content": "OpenWiki sync PRs: verify manifest pageVersion and gitHead.",
                "category": "convention",
                "role_scope": "zf-reviewer",
                "scope_paths": ["openwiki/"],
            }
        ],
        head_sha="abc1234",
    )
    assert len(merged["applied"]) == 1
    new_id = merged["applied"][0]["new_id"]

    active_ids = {
        r["id"]
        for r in conn.execute(
            "SELECT id FROM board_memories WHERE status = 'active'"
        ).fetchall()
    }
    assert active_ids == {"m-dup-new", new_id}


def test_record_rejected_proposal_memory_unconditional_and_ordered():
    """record_rejected_proposal_memory writes even when auto_record_memory=0, deduplicates, and lists newest-first."""
    conn = _init_migrated_db()
    conn.execute(
        "INSERT INTO boards (slug, description, created_at, updated_at, auto_record_memory) VALUES ('b-disabled', '', 1, 1, 0)"
    )
    conn.commit()

    first = record_rejected_proposal_memory(
        conn,
        "b-disabled",
        title="Add Dark Mode Toggle",
        reason="Not aligned with Q2 roadmap " + ("x" * 600),
        author="user",
        is_po_proposal=True,
    )
    assert first is not None
    assert first["category"] == "rejected_proposal"
    assert len(first["content"]) <= 500
    assert "proposal:add dark mode toggle" in first["tags"]
    assert "po_ideation" in first["tags"]

    dup = record_rejected_proposal_memory(
        conn,
        "b-disabled",
        title="  `Add Dark Mode Toggle` ",
        reason="Duplicate dismissal",
        is_po_proposal=True,
    )
    assert dup is not None and dup["id"] == first["id"]

    conn.execute(
        "UPDATE board_memories SET created_at = 1000 WHERE id = ?", (first["id"],)
    )
    second = record_rejected_proposal_memory(
        conn,
        "b-disabled",
        title="Add GraphQL Endpoint",
        reason="REST is enough",
        is_po_proposal=False,
    )
    assert second is not None
    conn.execute(
        "UPDATE board_memories SET created_at = 2000 WHERE id = ?", (second["id"],)
    )
    conn.commit()

    listed = list_rejected_proposals(conn, "b-disabled", limit=25)
    assert [m["id"] for m in listed] == [second["id"], first["id"]]
    raw_tags = json.loads(
        conn.execute(
            "SELECT tags FROM board_memories WHERE id = ?", (first["id"],)
        ).fetchone()["tags"]
    )
    assert "proposal:add dark mode toggle" in raw_tags

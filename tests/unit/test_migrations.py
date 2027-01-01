"""Unit tests for the migration runner."""

import sqlite3
from pathlib import Path

from migrations.runner import get_applied_migrations, run_migrations


def test_run_migrations_applies_pending_in_order_and_once(tmp_path: Path):
    """Pending migrations apply oldest-first and are recorded for idempotency."""
    mdir = tmp_path / "migrations"
    mdir.mkdir()
    (mdir / "0001_first.sql").write_text("CREATE TABLE t (id INTEGER PRIMARY KEY);")
    (mdir / "0002_second.sql").write_text("INSERT INTO t (id) VALUES (1);")

    conn = sqlite3.connect(tmp_path / "m.db")
    try:
        applied = run_migrations(conn, migrations_dir=mdir)
        assert applied == ["0001_first", "0002_second"]

        # Recorded in schema_migrations and idempotent on re-run.
        assert set(get_applied_migrations(conn)) == {"0001_first", "0002_second"}
        assert run_migrations(conn, migrations_dir=mdir) == []
        assert conn.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 1
    finally:
        conn.close()


def test_migration_0001_initial_schema(tmp_path: Path):
    """Verify 0001 initial schema creates boards, board_repositories, tasks, and task_links with unified multi-repo structure."""
    from migrations import run_migrations

    conn = sqlite3.connect(tmp_path / "actual.db")
    try:
        applied = run_migrations(conn)
        assert "0001_initial_schema" in applied

        cur = conn.cursor()
        cur.execute("PRAGMA table_info(boards)")
        board_cols = {row[1] for row in cur.fetchall()}
        assert {
            "slug",
            "description",
            "architecture",
            "max_concurrent_running",
            "auto_record_memory",
            "automerge",
        }.issubset(board_cols)

        cur.execute("PRAGMA table_info(board_repositories)")
        repo_cols = {row[1] for row in cur.fetchall()}
        assert {
            "id",
            "board_slug",
            "repo_alias",
            "git_url",
            "target_branch",
            "additional_reviewer_usernames",
        }.issubset(repo_cols)

        cur.execute("PRAGMA table_info(tasks)")
        task_cols = {row[1] for row in cur.fetchall()}
        assert {
            "repo_alias",
            "worker_pid",
            "started_at",
            "blocked_reason",
        }.issubset(task_cols)

        cur.execute("PRAGMA table_info(task_links)")
        link_cols = {row[1] for row in cur.fetchall()}
        assert "link_type" in link_cols
        assert "quality_mode" in board_cols
        assert "0002_board_quality_mode" in applied
    finally:
        conn.close()


def test_init_db_applies_pending_0002_migration_on_existing_0001_db(
    tmp_path: Path, monkeypatch
):
    """Existing DBs with 0001_initial_schema applied automatically receive 0002_board_quality_mode on init_db()."""
    import dashboard.db as db_mod
    from migrations.runner import has_pending_migrations, _execute_sql_file

    db_file = tmp_path / "existing.db"
    # Build an existing DB that only has 0001_initial_schema applied
    with sqlite3.connect(str(db_file)) as conn:
        _execute_sql_file(
            conn,
            Path(__file__).resolve().parents[2]
            / "migrations"
            / "0001_initial_schema.sql",
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at INTEGER NOT NULL)"
        )
        conn.execute(
            "INSERT INTO schema_migrations (version, applied_at) VALUES ('0001_initial_schema', 1000)"
        )
        conn.commit()
        assert has_pending_migrations(conn) is True

    monkeypatch.setenv("ZEROFACTORY_DB", str(db_file))
    db_mod._DB_INITIALIZED_PATHS.discard(db_file)
    db_mod.init_db(force=False)

    with sqlite3.connect(str(db_file)) as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(boards)").fetchall()}
        assert "quality_mode" in cols
        assert has_pending_migrations(conn) is False

        # Re-running run_migrations is idempotent (no IntegrityError)
        assert run_migrations(conn) == []


def test_0003_auto_egm_migration_and_minimal_db_fallback(tmp_path: Path):
    """0003_po_ideation_and_auto_egm adds boards.auto_egm_enabled DEFAULT 0; minimal DBs fall back to False."""
    from dispatcher.config import get_board_auto_egm_enabled

    db_file = tmp_path / "m0003.db"
    with sqlite3.connect(str(db_file)) as conn:
        applied = run_migrations(conn)
        assert "0003_po_ideation_and_auto_egm" in applied
        cols = {row[1] for row in conn.execute("PRAGMA table_info(boards)").fetchall()}
        assert "auto_egm_enabled" in cols
        conn.execute(
            "INSERT INTO boards (slug, description, created_at, updated_at) VALUES ('b1', '', 1, 1)"
        )
        conn.commit()
        val = conn.execute(
            "SELECT auto_egm_enabled FROM boards WHERE slug = 'b1'"
        ).fetchone()[0]
        assert val == 0
        assert get_board_auto_egm_enabled(conn, "b1") is False
        conn.execute("UPDATE boards SET auto_egm_enabled = 1 WHERE slug = 'b1'")
        conn.commit()
        assert get_board_auto_egm_enabled(conn, "b1") is True
        assert run_migrations(conn) == []

    minimal_db = tmp_path / "minimal.db"
    with sqlite3.connect(str(minimal_db)) as conn:
        conn.execute("CREATE TABLE boards (slug TEXT PRIMARY KEY)")
        conn.execute("INSERT INTO boards (slug) VALUES ('legacy')")
        conn.commit()
        assert get_board_auto_egm_enabled(conn, "legacy") is False


def test_0010_skip_ci_commits_migration_and_minimal_db_fallback(tmp_path: Path):
    """0010_board_skip_ci_commits adds boards.skip_ci_commits DEFAULT 0; minimal DBs fall back to False."""
    from dispatcher.config import get_board_skip_ci_commits

    db_file = tmp_path / "m0010.db"
    with sqlite3.connect(str(db_file)) as conn:
        applied = run_migrations(conn)
        assert "0010_board_skip_ci_commits" in applied
        cols = {row[1] for row in conn.execute("PRAGMA table_info(boards)").fetchall()}
        assert "skip_ci_commits" in cols
        conn.execute(
            "INSERT INTO boards (slug, description, created_at, updated_at) VALUES ('b1', '', 1, 1)"
        )
        conn.commit()
        val = conn.execute(
            "SELECT skip_ci_commits FROM boards WHERE slug = 'b1'"
        ).fetchone()[0]
        assert val == 0
        assert get_board_skip_ci_commits(conn, "b1") is False
        conn.execute("UPDATE boards SET skip_ci_commits = 1 WHERE slug = 'b1'")
        conn.commit()
        assert get_board_skip_ci_commits(conn, "b1") is True
        assert run_migrations(conn) == []

    minimal_db = tmp_path / "minimal_skip_ci.db"
    with sqlite3.connect(str(minimal_db)) as conn:
        conn.execute("CREATE TABLE boards (slug TEXT PRIMARY KEY)")
        conn.execute("INSERT INTO boards (slug) VALUES ('legacy')")
        conn.commit()
        assert get_board_skip_ci_commits(conn, "legacy") is False


def test_0004_memory_fts5_and_reflect_migration(tmp_path: Path):
    """0004 adds lifecycle/scope/evidence columns, FTS5 virtual table + triggers, and removes mem0_* settings."""
    db_file = tmp_path / "m0004.db"
    with sqlite3.connect(str(db_file)) as conn:
        applied = run_migrations(conn)
        assert "0004_memory_fts5_and_reflect" in applied
        cols = {
            row[1]
            for row in conn.execute("PRAGMA table_info(board_memories)").fetchall()
        }
        assert {
            "status",
            "role_scope",
            "scope_paths",
            "evidence_sha",
            "superseded_by",
            "last_verified_at",
        }.issubset(cols)
        fts = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='board_memories_fts'"
        ).fetchone()
        assert fts is not None
        assert run_migrations(conn) == []

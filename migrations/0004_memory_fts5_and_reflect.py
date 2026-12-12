"""Migration 0004: SQLite FTS5 index, Git evidence metadata, and Reflect status for board_memories.

Replaces the legacy Mem0/Qdrant/FastEmbed vector store with:
- Structured lifecycle & scoping columns on ``board_memories``:
  ``status`` ('active' | 'superseded' | 'needs_reverify'),
  ``role_scope`` ('all' | 'zf-builder' | 'zf-reviewer' | 'zf-orchestrator' | 'zf-goldfish'),
  ``scope_paths`` (JSON array of repo-relative paths),
  ``evidence_sha`` (Git commit SHA when recorded/verified),
  ``superseded_by`` (replacement memory ID),
  ``last_verified_at`` (Unix timestamp).
- External-content SQLite FTS5 virtual table ``board_memories_fts`` with sync triggers.
- Cleanup of removed ``mem0_*`` rows from ``settings``.
"""

from __future__ import annotations

import sqlite3


def up(conn: sqlite3.Connection) -> None:
    """Apply migration 0004 idempotently."""
    cols = {
        row[1] for row in conn.execute("PRAGMA table_info(board_memories)").fetchall()
    }
    if not cols:
        return

    new_columns = [
        ("status", "TEXT NOT NULL DEFAULT 'active'"),
        ("role_scope", "TEXT NOT NULL DEFAULT 'all'"),
        ("scope_paths", "TEXT NOT NULL DEFAULT '[]'"),
        ("evidence_sha", "TEXT"),
        ("superseded_by", "TEXT"),
        ("last_verified_at", "INTEGER"),
    ]
    for col_name, col_def in new_columns:
        if col_name not in cols:
            conn.execute(f"ALTER TABLE board_memories ADD COLUMN {col_name} {col_def}")

    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_memories_board_status "
        "ON board_memories(board_slug, status, created_at)"
    )

    # Create external-content FTS5 virtual table + sync triggers.
    conn.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS board_memories_fts USING fts5(
            content,
            tags,
            scope_paths,
            content='board_memories',
            content_rowid='rowid'
        )
        """
    )
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS board_memories_ai AFTER INSERT ON board_memories BEGIN
            INSERT INTO board_memories_fts(rowid, content, tags, scope_paths)
            VALUES (new.rowid, new.content, COALESCE(new.tags, '[]'), COALESCE(new.scope_paths, '[]'));
        END
        """
    )
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS board_memories_ad AFTER DELETE ON board_memories BEGIN
            INSERT INTO board_memories_fts(board_memories_fts, rowid, content, tags, scope_paths)
            VALUES ('delete', old.rowid, old.content, COALESCE(old.tags, '[]'), COALESCE(old.scope_paths, '[]'));
        END
        """
    )
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS board_memories_au AFTER UPDATE OF content, tags, scope_paths ON board_memories BEGIN
            INSERT INTO board_memories_fts(board_memories_fts, rowid, content, tags, scope_paths)
            VALUES ('delete', old.rowid, old.content, COALESCE(old.tags, '[]'), COALESCE(old.scope_paths, '[]'));
            INSERT INTO board_memories_fts(rowid, content, tags, scope_paths)
            VALUES (new.rowid, new.content, COALESCE(new.tags, '[]'), COALESCE(new.scope_paths, '[]'));
        END
        """
    )

    # Backfill existing board_memories rows into FTS5 index.
    conn.execute("INSERT INTO board_memories_fts(board_memories_fts) VALUES('rebuild')")

    # Remove deprecated mem0_* settings rows if settings table exists.
    has_settings = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='settings'"
    ).fetchone()
    if has_settings:
        conn.execute("DELETE FROM settings WHERE key LIKE 'mem0_%'")

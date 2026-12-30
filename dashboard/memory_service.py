"""Zero Factory Dashboard — SQLite FTS5, Git-anchored staleness, and Hindsight-style Reflect memory service.

Replaces the legacy Mem0/Qdrant/FastEmbed stack with zero-dependency local storage:
- SQLite ``board_memories`` + FTS5 full-text index (``board_memories_fts``)
- File-path (``scope_paths``) + role (``role_scope``) + BM25 hybrid retrieval
- Zero-token Git ``evidence_sha`` staleness detection
- Hindsight-style ``reflect_board_memories`` consolidation (merge duplicates,
  supersede contradictions, verify or archive stale entries)
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import logging
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

_PLUGIN_ROOT = str(Path(__file__).resolve().parent.parent)
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)
_DASHBOARD_ROOT = str(Path(__file__).resolve().parent)
if _DASHBOARD_ROOT not in sys.path:
    sys.path.insert(0, _DASHBOARD_ROOT)

try:
    from ..settings import load_settings  # type: ignore
except (ImportError, ValueError):
    from settings import load_settings  # type: ignore

try:
    from .db import get_db_conn, insert_board_memory, log_activity
except (ImportError, ValueError):
    from db import get_db_conn, insert_board_memory, log_activity  # type: ignore

_log = logging.getLogger(__name__)

VALID_MEMORY_STATUSES = {"active", "superseded", "needs_reverify"}

_MEMORY_KEYWORDS = (
    "GOTCHA|RULE|CONVENTION|GUIDELINE|DECISION|ARCH|"
    "REJECTED_PATH|REJECTED PATH|REJECTED|LESSON|LEARNING|TIP"
)

# Match either:
# 1. Start-of-line (with optional markdown bullet/quote/heading/bold) + keyword (case-insensitive)
# 2. Mid-line explicit ALL-CAPS keyword (with optional bold), avoiding false positives on
#    TypeScript/CSS code snippets like `rule: HeuristicRule` or `tip: string`.
AUTO_MEMORY_LINE_REGEX = re.compile(
    rf"^(?:\s*(?:[-*+>]|#{{1,6}})\s+)?(?:\*{{1,2}})?({_MEMORY_KEYWORDS})(?:\*{{1,2}})?:\s*(?:\*{{1,2}})?([^\n\r]+)",
    re.IGNORECASE | re.MULTILINE,
)
AUTO_MEMORY_PREFIX_REGEX = AUTO_MEMORY_LINE_REGEX
AUTO_MEMORY_INLINE_REGEX = re.compile(
    rf"(?:[\s\.\;\,\:\-\(\)\[\]])(?:\*{{1,2}})?({_MEMORY_KEYWORDS})(?:\*{{1,2}})?:\s*(?:\*{{1,2}})?([^\n\r]+)",
)

_FTS5_TOKEN_RE = re.compile(r"[A-Za-z0-9_./-]{2,}")
_CODE_FRAGMENT_RE = re.compile(
    r"(?:=>\s*$|^\s*[.#][\w-]+\s*,.*\{[^}]*\}\s*$|^\s*[A-Z]\w+\s*,\s*\w+\s*:\s*\w+)"
)


def normalize_memory_content(content: str) -> str:
    """Normalize memory content for deduplication comparisons."""
    text = str(content).strip().strip("`*\"'")
    text = re.sub(r"\s+", " ", text).strip()
    return text.casefold()


def normalize_file_path(path_str: str) -> str:
    """Normalize file path for consistent deduplication and scope comparisons."""
    p = str(path_str).strip().replace("\\", "/")
    p = re.sub(r"^\./+", "", p)
    return p.lstrip("/").lower()


def normalize_scope_paths(paths: list[str] | str | None) -> list[str]:
    """Normalize a list (or JSON string) of repo-relative scope paths."""
    if not paths:
        return []
    raw_list: list[Any]
    if isinstance(paths, str):
        try:
            parsed = json.loads(paths)
            raw_list = parsed if isinstance(parsed, list) else [paths]
        except Exception:
            raw_list = [p.strip() for p in paths.split(",") if p.strip()]
    elif isinstance(paths, list):
        raw_list = paths
    else:
        return []

    out: list[str] = []
    seen: set[str] = set()
    for item in raw_list:
        if not isinstance(item, str):
            continue
        cleaned = item.strip().replace("\\", "/")
        cleaned = re.sub(r"^\./+", "", cleaned).lstrip("/")
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            out.append(cleaned)
    return out


def normalize_role_scope(role: str | None) -> str:
    """Normalize role_scope to a canonical profile or 'all'."""
    if not role:
        return "all"
    cleaned = str(role).strip().lower()
    alias_map = {
        "all": "all",
        "any": "all",
        "builder": "zf-builder",
        "zf-builder": "zf-builder",
        "reviewer": "zf-reviewer",
        "zf-reviewer": "zf-reviewer",
        "orchestrator": "zf-orchestrator",
        "zf-orchestrator": "zf-orchestrator",
        "goldfish": "zf-goldfish",
        "zf-goldfish": "zf-goldfish",
    }
    return alias_map.get(cleaned, "all")


def normalize_memory_status(status: str | None) -> str:
    """Normalize memory status to active, superseded, or needs_reverify."""
    cleaned = str(status or "active").strip().lower()
    return cleaned if cleaned in VALID_MEMORY_STATUSES else "active"


def compute_dedup_key(
    files: list[str] | None, category: str | None = None
) -> str | None:
    """Generate a deterministic fingerprint from a sorted list of affected files and category."""
    if not files:
        return None
    cleaned = []
    for f in files:
        if isinstance(f, str):
            for part in f.split(","):
                norm = normalize_file_path(part)
                if norm:
                    cleaned.append(norm)
    if not cleaned:
        return None
    sorted_files = sorted(set(cleaned))
    cat = (category or "bug-fix").strip().lower()
    return f"{','.join(sorted_files)}:{cat}"


def is_junk_memory_fragment(content: str) -> bool:
    """Return True if extracted text looks like a code fragment or broken/truncated prose."""
    text = (content or "").strip()
    if len(text) < 12:
        return True
    if _CODE_FRAGMENT_RE.search(text):
        return True
    # Unbalanced closing parenthesis with no opening parenthesis (mid-parenthetical capture)
    if text.rstrip(".;,").endswith(")") and "(" not in text:
        return True
    # Truncated mid-clause ending on a dangling article/conjunction
    if re.search(r"\b(?:and|or|the|a|an|of|to|with|for|in)\s*$", text, re.IGNORECASE):
        return True
    return False


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    try:
        return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    except Exception:
        return set()


def _has_fts5_table(conn: sqlite3.Connection) -> bool:
    try:
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='board_memories_fts'"
        ).fetchone()
        return row is not None
    except Exception:
        return False


def _build_fts5_query(query: str) -> str:
    """Convert arbitrary task text into a safe FTS5 OR-query over informative tokens."""
    stop = {
        "the",
        "and",
        "for",
        "with",
        "from",
        "that",
        "this",
        "into",
        "when",
        "task",
        "description",
        "repository",
        "fix",
        "add",
        "update",
    }
    raw_tokens = _FTS5_TOKEN_RE.findall(query or "")
    tokens: list[str] = []
    seen: set[str] = set()
    for tok in raw_tokens:
        low = tok.lower()
        if low in stop or low in seen:
            continue
        seen.add(low)
        # Escape double quotes for FTS5 phrase quoting
        safe = tok.replace('"', '""')
        tokens.append(f'"{safe}"')
        if len(tokens) >= 16:
            break
    return " OR ".join(tokens)


def _path_overlap_score(scope_paths: list[str], task_paths: list[str]) -> float:
    """Compute overlap boost between a memory's scope_paths and a task's touched paths."""
    if not scope_paths or not task_paths:
        return 0.0
    norm_task = [normalize_file_path(p) for p in task_paths if p]
    score = 0.0
    for sp in scope_paths:
        nsp = normalize_file_path(sp)
        if not nsp:
            continue
        for tp in norm_task:
            if not tp:
                continue
            if nsp == tp:
                score += 6.0
            elif tp.startswith(nsp.rstrip("/") + "/") or nsp.startswith(
                tp.rstrip("/") + "/"
            ):
                score += 3.0
    return score


def _row_to_memory_dict(row: Any, score: float = 1.0) -> dict[str, Any]:
    keys = set(row.keys()) if hasattr(row, "keys") else set()

    def _get(k: str, default: Any = None) -> Any:
        return row[k] if k in keys else default

    tags: list[str] = []
    try:
        tags = json.loads(_get("tags") or "[]")
    except Exception:
        tags = []

    scope_paths = normalize_scope_paths(_get("scope_paths"))

    return {
        "id": _get("id"),
        "board_slug": _get("board_slug"),
        "task_id": _get("task_id"),
        "category": _get("category") or "general",
        "content": _get("content") or "",
        "tags": tags,
        "author": _get("author") or "user",
        "status": _get("status") or "active",
        "role_scope": _get("role_scope") or "all",
        "scope_paths": scope_paths,
        "evidence_sha": _get("evidence_sha"),
        "superseded_by": _get("superseded_by"),
        "last_verified_at": _get("last_verified_at"),
        "created_at": _get("created_at"),
        "updated_at": _get("updated_at"),
        "score": score,
    }


def search_board_memories(
    board_slug: str,
    query: str | None = None,
    limit: int = 10,
    db_path: str | None = None,
    conn: sqlite3.Connection | None = None,
    role: str | None = None,
    task_paths: list[str] | None = None,
    include_inactive: bool = False,
) -> list[dict[str, Any]]:
    """Retrieve board memories using SQLite FTS5 BM25 + file-path overlap + role scoping.

    - Excludes ``rejected_proposal`` and (by default) non-active memories.
    - Filters by ``role_scope IN ('all', role)`` when ``role`` is provided.
    - When a board has ``<= limit`` eligible memories, returns all of them (100% recall).
    - Otherwise ranks by file-path overlap + FTS5 BM25 + recency.
    """
    if not board_slug:
        return []

    max_results = max(1, int(limit))
    norm_role = normalize_role_scope(role) if role else None
    norm_task_paths = normalize_scope_paths(task_paths)

    def _run(active_conn: sqlite3.Connection) -> list[dict[str, Any]]:
        cols = _table_columns(active_conn, "board_memories")
        if not cols:
            return []
        has_lifecycle = "status" in cols
        has_role = "role_scope" in cols
        has_scope = "scope_paths" in cols

        select_cols = [
            "id",
            "board_slug",
            "task_id",
            "category",
            "content",
            "tags",
            "author",
            "created_at",
            "updated_at",
        ]
        for extra in (
            "status",
            "role_scope",
            "scope_paths",
            "evidence_sha",
            "superseded_by",
            "last_verified_at",
        ):
            if extra in cols:
                select_cols.append(extra)

        where_parts = ["board_slug = ?", "category != 'rejected_proposal'"]
        params: list[Any] = [board_slug]
        if has_lifecycle and not include_inactive:
            where_parts.append("status = 'active'")
        if has_role and norm_role and norm_role != "all":
            where_parts.append("(role_scope = 'all' OR role_scope = ?)")
            params.append(norm_role)

        where_sql = " AND ".join(where_parts)
        rows = active_conn.execute(
            f"SELECT {', '.join(select_cols)} FROM board_memories WHERE {where_sql} ORDER BY created_at DESC",
            params,
        ).fetchall()

        if not rows:
            return []

        # Compute FTS5 BM25 scores when query is provided and FTS5 table exists
        fts_scores: dict[str, float] = {}
        if query and query.strip() and _has_fts5_table(active_conn):
            fts_q = _build_fts5_query(query)
            if fts_q:
                try:
                    fts_rows = active_conn.execute(
                        """
                        SELECT m.id, bm25(board_memories_fts) AS rank
                        FROM board_memories_fts
                        JOIN board_memories m ON m.rowid = board_memories_fts.rowid
                        WHERE board_memories_fts MATCH ?
                          AND m.board_slug = ?
                          AND m.category != 'rejected_proposal'
                        ORDER BY rank ASC
                        LIMIT 100
                        """,
                        (fts_q, board_slug),
                    ).fetchall()
                    for fr in fts_rows:
                        # SQLite bm25() returns negative numbers where more-negative = better match
                        raw_rank = float(fr["rank"] if hasattr(fr, "keys") else fr[1])
                        mid = str(fr["id"] if hasattr(fr, "keys") else fr[0])
                        fts_scores[mid] = max(0.1, -raw_rank)
                except Exception as e:
                    _log.debug("FTS5 query failed for board '%s': %s", board_slug, e)

        scored: list[tuple[float, int, dict[str, Any]]] = []
        for idx, r in enumerate(rows):
            mem = _row_to_memory_dict(r, score=1.0)
            mid = str(mem["id"])
            path_boost = (
                _path_overlap_score(mem["scope_paths"], norm_task_paths)
                if has_scope and norm_task_paths
                else 0.0
            )
            bm25_boost = fts_scores.get(mid, 0.0)
            # Small recency decay so newer memories win ties
            recency_tie = max(0.0, 1.0 - (idx * 0.01))
            total_score = path_boost + bm25_boost + recency_tie
            mem["score"] = round(total_score, 4)
            scored.append((total_score, int(mem.get("created_at") or 0), mem))

        # If total eligible memories fit within limit, return all (100% recall), sorted by relevance
        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [item[2] for item in scored[:max_results]]

    try:
        if conn is not None:
            return _run(conn)
        if db_path:
            direct_conn = sqlite3.connect(str(db_path), timeout=2.0)
            direct_conn.row_factory = sqlite3.Row
            try:
                return _run(direct_conn)
            finally:
                direct_conn.close()
        with get_db_conn() as fallback_conn:
            return _run(fallback_conn)
    except Exception as e:
        _log.debug("SQLite memory search failed for board '%s': %s", board_slug, e)
        return []


def _extract_matches(text: str) -> list[tuple[str, str]]:
    """Extract (keyword, raw_content) pairs using line-anchored + ALL-CAPS inline patterns."""
    seen_spans: set[tuple[int, int]] = set()
    matches: list[tuple[int, str, str]] = []

    for m in AUTO_MEMORY_LINE_REGEX.finditer(text):
        seen_spans.add(m.span())
        matches.append((m.start(), m.group(1), m.group(2)))

    for m in AUTO_MEMORY_INLINE_REGEX.finditer(text):
        # Skip if overlapping with a line-anchored match
        if any(s <= m.start() < e for s, e in seen_spans):
            continue
        kw = m.group(1)
        # Mid-line matches MUST be ALL-CAPS to avoid matching code like `rule: HeuristicRule`
        if kw != kw.upper():
            continue
        matches.append((m.start(), kw, m.group(2)))

    matches.sort(key=lambda x: x[0])
    return [(kw, content) for _, kw, content in matches]


def extract_and_record_memory(
    conn: sqlite3.Connection,
    board_slug: str,
    text: str,
    task_id: str | None = None,
    author: str = "zf-reviewer",
    role_scope: str = "all",
    scope_paths: list[str] | None = None,
    evidence_sha: str | None = None,
) -> list[dict[str, Any]]:
    """Extract structured rules/gotchas and record to SQLite ``board_memories``."""
    if not text or not board_slug:
        return []

    settings = load_settings(conn)
    if not settings.get("auto_record_memory", True):
        return []

    try:
        b_row = conn.execute(
            "SELECT auto_record_memory FROM boards WHERE slug = ?", (board_slug,)
        ).fetchone()
        if b_row:
            arm_val = (
                b_row["auto_record_memory"]
                if "auto_record_memory" in b_row.keys()
                else b_row[0]
            )
            if arm_val is not None and not bool(arm_val):
                return []
    except Exception:
        pass

    category_map = {
        "gotcha": "gotcha",
        "rule": "gotcha",
        "lesson": "gotcha",
        "learning": "gotcha",
        "tip": "convention",
        "convention": "convention",
        "guideline": "convention",
        "decision": "decision",
        "arch": "decision",
        "rejected_path": "rejected_path",
        "rejected path": "rejected_path",
        "rejected": "rejected_path",
    }

    norm_role = normalize_role_scope(role_scope)
    norm_paths = normalize_scope_paths(scope_paths)
    scope_paths_json = json.dumps(norm_paths)

    recorded = []
    now = int(time.time())
    cols = _table_columns(conn, "board_memories")
    active_filter = " AND status = 'active'" if "status" in cols else ""

    for raw_kw, raw_content in _extract_matches(text):
        raw_prefix = raw_kw.lower().strip()
        clean_content = raw_content.strip().strip("`*\"' ")
        if len(clean_content) > 500:
            clean_content = clean_content[:497].rstrip() + "..."
        if is_junk_memory_fragment(clean_content):
            continue

        cat = category_map.get(raw_prefix, "gotcha")

        dedup_key = normalize_memory_content(clean_content)
        exact_row = conn.execute(
            f"SELECT id FROM board_memories WHERE board_slug = ? AND content = ?{active_filter}",
            (board_slug, clean_content),
        ).fetchone()
        if exact_row:
            continue
        rows = conn.execute(
            f"SELECT content FROM board_memories WHERE board_slug = ?{active_filter}",
            (board_slug,),
        ).fetchall()
        if any(normalize_memory_content(r["content"]) == dedup_key for r in rows):
            continue

        mem_id = f"mem-{secrets.token_hex(4)}"
        tags = ["auto-recorded", f"from-{author}"]
        tags_json = json.dumps(tags)

        insert_board_memory(
            conn,
            mem_id,
            board_slug,
            task_id,
            cat,
            clean_content,
            tags_json,
            author,
            now,
            status="active",
            role_scope=norm_role,
            scope_paths_json=scope_paths_json,
            evidence_sha=evidence_sha,
            last_verified_at=now if evidence_sha else None,
        )

        if task_id:
            try:
                log_activity(
                    conn,
                    task_id,
                    author,
                    "auto_memory_recorded",
                    f"Auto-recorded {cat}: {clean_content[:80]}",
                )
            except Exception:
                pass

        recorded.append(
            {
                "id": mem_id,
                "board_slug": board_slug,
                "task_id": task_id,
                "category": cat,
                "content": clean_content,
                "tags": tags,
                "author": author,
                "status": "active",
                "role_scope": norm_role,
                "scope_paths": norm_paths,
                "evidence_sha": evidence_sha,
                "superseded_by": None,
                "last_verified_at": now if evidence_sha else None,
                "created_at": now,
                "updated_at": now,
            }
        )

    return recorded


def record_rejection_memory(
    conn: sqlite3.Connection,
    board_slug: str | None,
    feedback: str,
    task_id: str | None = None,
    task_title: str | None = None,
    author: str = "user",
) -> list[dict]:
    """Record human spec/PR rejection feedback as a `rejected_path` anti-pattern memory."""
    if not board_slug or not feedback or not feedback.strip():
        return []

    explicit = extract_and_record_memory(
        conn,
        board_slug=board_slug,
        text=feedback,
        task_id=task_id,
        author=author,
    )
    if explicit:
        return explicit

    settings = load_settings(conn)
    if not settings.get("auto_record_memory", True):
        return []
    try:
        b_row = conn.execute(
            "SELECT auto_record_memory FROM boards WHERE slug = ?", (board_slug,)
        ).fetchone()
        if b_row:
            arm_val = (
                b_row["auto_record_memory"]
                if "auto_record_memory" in b_row.keys()
                else b_row[0]
            )
            if arm_val is not None and not bool(arm_val):
                return []
    except Exception:
        pass

    collapsed = " ".join(feedback.strip().split())
    if len(collapsed) < 10:
        return []

    prefix = (
        f"Rejected on '{task_title.strip()[:80]}': " if task_title else "Rejected: "
    )
    clean_content = f"{prefix}{collapsed}"[:500].strip()

    cols = _table_columns(conn, "board_memories")
    active_filter = " AND status = 'active'" if "status" in cols else ""

    dedup_key = normalize_memory_content(clean_content)
    exact_row = conn.execute(
        f"SELECT id FROM board_memories WHERE board_slug = ? AND content = ?{active_filter}",
        (board_slug, clean_content),
    ).fetchone()
    if exact_row:
        return []
    rows = conn.execute(
        f"SELECT content FROM board_memories WHERE board_slug = ?{active_filter}",
        (board_slug,),
    ).fetchall()
    if any(normalize_memory_content(r["content"]) == dedup_key for r in rows):
        return []

    now = int(time.time())
    mem_id = f"mem-{secrets.token_hex(4)}"
    tags = ["auto-recorded", "human-rejection", f"from-{author}"]
    tags_json = json.dumps(tags)

    insert_board_memory(
        conn,
        mem_id,
        board_slug,
        task_id,
        "rejected_path",
        clean_content,
        tags_json,
        author,
        now,
    )

    if task_id:
        try:
            log_activity(
                conn,
                task_id,
                author,
                "auto_memory_recorded",
                f"Auto-recorded rejected_path: {clean_content[:80]}",
            )
        except Exception:
            pass

    return [
        {
            "id": mem_id,
            "board_slug": board_slug,
            "task_id": task_id,
            "category": "rejected_path",
            "content": clean_content,
            "tags": tags,
            "author": author,
            "status": "active",
            "role_scope": "all",
            "scope_paths": [],
            "evidence_sha": None,
            "superseded_by": None,
            "last_verified_at": None,
            "created_at": now,
            "updated_at": now,
        }
    ]


def record_rejected_proposal_memory(
    conn: sqlite3.Connection,
    board_slug: str,
    title: str,
    reason: str = "",
    summary: str = "",
    author: str = "user",
    is_po_proposal: bool = True,
) -> dict[str, Any] | None:
    """Unconditionally record a dismissed/deleted proposal into board_memories."""
    clean_title = " ".join(str(title or "").strip().split())
    if not board_slug or not clean_title:
        return None

    clean_reason = " ".join(str(reason or "").strip().split())
    clean_summary = " ".join(str(summary or "").strip().split())
    parts = [clean_title[:200]]
    if clean_reason:
        parts.append(clean_reason[:220])
    if clean_summary:
        parts.append(clean_summary[:140])
    content = " — ".join(parts)[:500].strip()

    proposal_tag = f"proposal:{normalize_memory_content(clean_title)}"
    tags = [proposal_tag]
    if is_po_proposal:
        tags.append("po_ideation")
    tags_json = json.dumps(tags)
    now = int(time.time())

    existing_rows = conn.execute(
        "SELECT id, tags, created_at FROM board_memories WHERE board_slug = ? AND category = 'rejected_proposal'",
        (board_slug,),
    ).fetchall()
    for er in existing_rows:
        try:
            e_tags = json.loads(er["tags"] or "[]")
        except Exception:
            e_tags = []
        if proposal_tag in e_tags:
            merged_tags = list(dict.fromkeys([*e_tags, *tags]))
            conn.execute(
                "UPDATE board_memories SET content = ?, tags = ?, author = ?, updated_at = ? WHERE id = ?",
                (content, json.dumps(merged_tags), author or "user", now, er["id"]),
            )
            return {
                "id": er["id"],
                "board_slug": board_slug,
                "task_id": None,
                "category": "rejected_proposal",
                "content": content,
                "tags": merged_tags,
                "author": author or "user",
                "created_at": er["created_at"],
                "updated_at": now,
            }

    mem_id = f"mem-{secrets.token_hex(4)}"
    insert_board_memory(
        conn,
        mem_id,
        board_slug,
        None,
        "rejected_proposal",
        content,
        tags_json,
        author or "user",
        now,
    )
    return {
        "id": mem_id,
        "board_slug": board_slug,
        "task_id": None,
        "category": "rejected_proposal",
        "content": content,
        "tags": tags,
        "author": author or "user",
        "created_at": now,
        "updated_at": now,
    }


def list_rejected_proposals(
    conn: sqlite3.Connection,
    board_slug: str,
    limit: int = 25,
) -> list[dict[str, Any]]:
    """List dismissed/deleted proposal history for a board ordered newest-first."""
    if not board_slug:
        return []
    rows = conn.execute(
        """
        SELECT id, board_slug, task_id, category, content, tags, author, created_at, updated_at
        FROM board_memories
        WHERE board_slug = ? AND category = 'rejected_proposal'
        ORDER BY created_at DESC, id DESC
        LIMIT ?
        """,
        (board_slug, max(1, int(limit))),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        try:
            tags = json.loads(r["tags"] or "[]")
        except Exception:
            tags = []
        out.append(
            {
                "id": r["id"],
                "board_slug": r["board_slug"],
                "task_id": r["task_id"],
                "category": r["category"] or "rejected_proposal",
                "content": r["content"] or "",
                "tags": tags,
                "author": r["author"] or "user",
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
        )
    return out


# ---------------------------------------------------------------------------
# Git evidence_sha staleness detection (zero-token)
# ---------------------------------------------------------------------------


def get_repo_head_sha(repo_path: str | Path | None) -> str | None:
    """Return the current Git HEAD commit SHA for ``repo_path``, or None."""
    if not repo_path:
        return None
    rp = Path(repo_path)
    if not rp.exists():
        return None
    try:
        res = subprocess.run(
            ["git", "-C", str(rp), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if res.returncode == 0:
            sha = res.stdout.strip()
            return sha or None
    except Exception:
        pass
    return None


def resolve_board_repo_path(board_slug: str) -> Path | None:
    """Best-effort resolution of a board's primary local Git checkout directory."""
    try:
        base = Path(os.environ.get("ZEROFACTORY_DIR") or (Path.home() / ".zerofactory"))
        repos_dir = base / "workspaces" / board_slug / "repos"
        if repos_dir.exists() and repos_dir.is_dir():
            for child in sorted(repos_dir.iterdir()):
                if child.is_dir() and (child / ".git").exists():
                    return child
    except Exception:
        pass
    return None


def check_memory_staleness(
    conn: sqlite3.Connection,
    board_slug: str,
    repo_path: str | Path | None = None,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Zero-token Git staleness sweep for active memories anchored with ``evidence_sha``.

    For each active memory on ``board_slug`` that has both ``evidence_sha`` and
    non-empty ``scope_paths``, runs ``git diff --name-only <evidence_sha>..HEAD -- <paths>``.
    If any referenced file changed (or ``evidence_sha`` is no longer reachable), marks
    the memory ``status = 'needs_reverify'`` (unless ``dry_run=True``).
    """
    cols = _table_columns(conn, "board_memories")
    if "evidence_sha" not in cols or "scope_paths" not in cols or "status" not in cols:
        return {
            "ok": True,
            "board_slug": board_slug,
            "checked": 0,
            "flagged_stale": 0,
            "stale_ids": [],
            "head_sha": None,
        }

    rp = Path(repo_path) if repo_path else resolve_board_repo_path(board_slug)
    head_sha = get_repo_head_sha(rp)
    if not rp or not head_sha:
        return {
            "ok": True,
            "board_slug": board_slug,
            "checked": 0,
            "flagged_stale": 0,
            "stale_ids": [],
            "head_sha": None,
        }

    rows = conn.execute(
        """
        SELECT id, scope_paths, evidence_sha
        FROM board_memories
        WHERE board_slug = ?
          AND status = 'active'
          AND category != 'rejected_proposal'
          AND evidence_sha IS NOT NULL
          AND evidence_sha != ''
        """,
        (board_slug,),
    ).fetchall()

    checked = 0
    stale_ids: list[str] = []
    stale_details: dict[str, list[str]] = {}
    now = int(time.time())

    for r in rows:
        mid = str(r["id"])
        ev_sha = str(r["evidence_sha"]).strip()
        paths = normalize_scope_paths(r["scope_paths"])
        if not paths or not ev_sha:
            continue
        checked += 1
        if ev_sha == head_sha:
            continue

        try:
            res = subprocess.run(
                [
                    "git",
                    "-C",
                    str(rp),
                    "diff",
                    "--name-only",
                    f"{ev_sha}..HEAD",
                    "--",
                    *paths,
                ],
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
            if res.returncode != 0:
                # Unknown/rebased commit -> flag for re-verification
                stale_ids.append(mid)
                stale_details[mid] = ["<unresolvable evidence_sha>"]
            else:
                changed = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
                if changed:
                    stale_ids.append(mid)
                    stale_details[mid] = changed
        except Exception as e:
            _log.debug("Git staleness check failed for %s: %s", mid, e)

    if stale_ids and not dry_run:
        for mid in stale_ids:
            conn.execute(
                "UPDATE board_memories SET status = 'needs_reverify', updated_at = ? WHERE id = ?",
                (now, mid),
            )

    return {
        "ok": True,
        "board_slug": board_slug,
        "checked": checked,
        "flagged_stale": len(stale_ids),
        "stale_ids": stale_ids,
        "stale_details": stale_details,
        "head_sha": head_sha,
    }


# ---------------------------------------------------------------------------
# Hindsight-style Reflect consolidation
# ---------------------------------------------------------------------------


def _is_openai_official_url(base_url: str) -> bool:
    cleaned = (base_url or "").strip()
    if not cleaned:
        return True
    parsed = urlparse(cleaned)
    return (
        parsed.scheme.lower() == "https"
        and (parsed.hostname or "").lower() == "api.openai.com"
        and parsed.port in (None, 443)
    )


def _url_origin(url: str) -> tuple[str, str, int]:
    parsed = urlparse(url)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    port = parsed.port
    if port is None:
        port = 443 if scheme == "https" else (80 if scheme == "http" else -1)
    return (scheme, host, port)


class _SameOriginRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block cross-origin redirects so credentials are never forwarded to another origin."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target_url = urljoin(req.full_url, newurl)
        if _url_origin(req.full_url) != _url_origin(target_url):
            raise urllib.error.HTTPError(
                target_url,
                code,
                f"Blocked cross-origin redirect from {req.full_url} to {target_url}",
                headers,
                fp,
            )
        return super().redirect_request(req, fp, code, msg, headers, target_url)


def _normalize_endpoint_url(url: str) -> str:
    """Normalize an API endpoint URL for exact endpoint matching (scheme, host, port, path)."""
    cleaned = (url or "").strip()
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if not scheme or not host:
        return cleaned.rstrip("/").lower()
    port = parsed.port
    default_port = (scheme == "https" and port == 443) or (
        scheme == "http" and port == 80
    )
    netloc = host if (port is None or default_port) else f"{host}:{port}"
    path = (parsed.path or "").rstrip("/")
    return f"{scheme}://{netloc}{path}"


def _provider_entry_base_url(entry: dict[str, Any]) -> str:
    for key in ("base_url", "api", "url", "baseUrl"):
        val = entry.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _iter_provider_entries(data: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Return ``(normalized_name, entry)`` pairs from ``providers`` and ``custom_providers``."""
    entries: list[tuple[str, dict[str, Any]]] = []
    providers = data.get("providers")
    if isinstance(providers, dict):
        for k, v in providers.items():
            if isinstance(v, dict):
                entries.append((str(k).strip().lower(), v))
    custom_providers = data.get("custom_providers")
    if isinstance(custom_providers, list):
        for v in custom_providers:
            if isinstance(v, dict):
                entries.append((str(v.get("name") or "").strip().lower(), v))
    return entries


def _find_provider_by_name(
    data: dict[str, Any], provider_name: str
) -> dict[str, Any] | None:
    """Look up a provider entry by name (used only to resolve an unset ``base_url``/``model``)."""
    want = provider_name.strip().lower()
    if not want:
        return None
    for name, entry in _iter_provider_entries(data):
        if name == want:
            return entry
    return None


def _match_provider_by_endpoint(
    data: dict[str, Any], base_url: str, preferred_provider: str = ""
) -> dict[str, Any] | None:
    """Bind provider lookup strictly to the actual configured endpoint URL.

    Matches by normalized endpoint URL first and only uses ``preferred_provider``
    to disambiguate when multiple entries declare the exact same endpoint.
    """
    want_url = _normalize_endpoint_url(base_url)
    want_provider = preferred_provider.strip().lower()
    matches: list[tuple[str, dict[str, Any]]] = []

    for name, entry in _iter_provider_entries(data):
        raw_entry_url = _provider_entry_base_url(entry)
        entry_url = _normalize_endpoint_url(raw_entry_url)
        if want_url:
            if entry_url and entry_url == want_url:
                matches.append((name, entry))
        else:
            # Effective endpoint is official OpenAI; only match official OpenAI entries.
            if (entry_url and _is_openai_official_url(raw_entry_url)) or (
                not entry_url and name == "openai"
            ):
                matches.append((name, entry))

    if not matches:
        return None
    if want_provider:
        for name, entry in matches:
            if name == want_provider:
                return entry
    return matches[0][1]


def _resolve_active_hermes_home() -> Path:
    """Resolve the active Hermes home, honoring Hermes's context-local profile override."""
    try:
        from hermes_constants import get_hermes_home_override

        override = get_hermes_home_override()
        if override:
            return Path(override)
    except Exception:
        pass
    try:
        from ..paths import get_hermes_home  # type: ignore
    except (ImportError, ValueError):
        from paths import get_hermes_home  # type: ignore
    return Path(get_hermes_home())


@contextlib.contextmanager
def _ensure_profile_secret_scope():
    """Bind the active profile's secret scope when running unscoped under multiplexing.

    Background threads (such as Zero Factory's dispatcher Step 4c auto-reflect) do not
    inherit a per-request FastAPI scope, so ``agent.secret_scope.get_secret`` fails
    closed with ``UnscopedSecretError`` when ``gateway.multiplex_profiles`` is enabled.
    When a scope is already active (e.g. from ``_plugin_route_secret_scope`` or copied
    via ``contextvars.copy_context()``), this leaves it untouched.
    """
    try:
        from agent.secret_scope import (
            build_profile_secret_scope,
            current_secret_scope,
            is_multiplex_active,
            reset_secret_scope,
            set_secret_scope,
        )
    except ImportError:
        yield
        return

    if current_secret_scope() is not None or not is_multiplex_active():
        yield
        return

    hermes_home = _resolve_active_hermes_home()
    secrets_map = build_profile_secret_scope(hermes_home)
    token = set_secret_scope(secrets_map, profile_home=str(hermes_home))
    try:
        yield
    finally:
        reset_secret_scope(token)


def _lookup_scoped_secret(var_name: str) -> str:
    """Resolve a secret strictly via Hermes's ``agent.secret_scope.get_secret``.

    Never reads profile ``.env`` files directly and never falls back to ``os.environ``.
    Fails closed (returns ``""``) if ``agent.secret_scope`` is unavailable outside Hermes,
    and propagates ``UnscopedSecretError`` under multiplexing.
    """
    name = var_name.strip()
    if not name:
        return ""
    try:
        from agent.secret_scope import get_secret
    except ImportError:
        return ""
    val = get_secret(name)
    return val.strip() if isinstance(val, str) else ""


def get_hermes_model_defaults() -> tuple[str, str, str]:
    """Retrieve profile-scoped (model, base_url, api_key) for the active Hermes home.

    Uses Hermes's scoped secret lookup exclusively (never reading ``.env`` files or
    falling back to ``os.environ``), binds credential selection to the actual
    configured endpoint URL, and never selects ``OPENAI_API_KEY`` for non-OpenAI
    endpoints.
    """
    hermes_model = ""
    hermes_base_url = ""
    provider_name = ""
    model_api_key = ""
    model_key_env = ""
    config_data: dict[str, Any] = {}

    try:
        import yaml

        hermes_home = _resolve_active_hermes_home()
        hermes_cfg_file = hermes_home / "config.yaml"
        if hermes_cfg_file.exists():
            loaded = yaml.safe_load(hermes_cfg_file.read_text(encoding="utf-8")) or {}
            if isinstance(loaded, dict):
                config_data = loaded
                m = config_data.get("model")
                if isinstance(m, dict):
                    hermes_model = str(m.get("default") or "").strip()
                    provider_name = str(m.get("provider") or "").strip()
                    hermes_base_url = str(m.get("base_url") or "").strip()
                    model_api_key = str(m.get("api_key") or "").strip()
                    model_key_env = str(
                        m.get("key_env") or m.get("api_key_env") or ""
                    ).strip()
                elif isinstance(m, str):
                    hermes_model = m.strip()

                # Only consult the named provider to supply an unset base_url/default_model.
                if not hermes_base_url and provider_name:
                    named_provider = _find_provider_by_name(config_data, provider_name)
                    if isinstance(named_provider, dict):
                        hermes_base_url = _provider_entry_base_url(named_provider)
    except Exception as e:
        _log.debug("Could not inspect Hermes model config: %s", e)

    base_url = hermes_base_url or _lookup_scoped_secret("OPENAI_BASE_URL")
    matched_provider = _match_provider_by_endpoint(
        config_data, base_url, preferred_provider=provider_name
    )

    if not hermes_model and isinstance(matched_provider, dict):
        hermes_model = str(
            matched_provider.get("default_model") or matched_provider.get("model") or ""
        ).strip()
    model = hermes_model or _lookup_scoped_secret("OPENAI_MODEL")

    is_openai_official = _is_openai_official_url(base_url)

    def _allow_env_var(env_name: str) -> bool:
        cleaned = env_name.strip().upper()
        if not cleaned:
            return False
        if cleaned == "OPENAI_API_KEY" and not is_openai_official:
            return False
        return True

    api_key = _lookup_scoped_secret("ZEROFACTORY_REFLECT_API_KEY")

    if not api_key and isinstance(matched_provider, dict):
        inline_key = str(matched_provider.get("api_key") or "").strip()
        if inline_key:
            api_key = inline_key
        else:
            prov_key_env = str(
                matched_provider.get("key_env")
                or matched_provider.get("api_key_env")
                or ""
            ).strip()
            if _allow_env_var(prov_key_env):
                api_key = _lookup_scoped_secret(prov_key_env)

    # Model-level credentials apply only when bound to the active endpoint (explicit
    # model.base_url or official OpenAI when no custom base_url overrides it).
    if not api_key and (bool(hermes_base_url) or is_openai_official):
        if model_api_key:
            api_key = model_api_key
        elif _allow_env_var(model_key_env):
            api_key = _lookup_scoped_secret(model_key_env)

    if not api_key and is_openai_official:
        api_key = _lookup_scoped_secret("OPENAI_API_KEY")

    return model, base_url, api_key


def _call_reflect_llm(
    board_slug: str,
    memories: list[dict[str, Any]],
    head_sha: str | None = None,
) -> list[dict[str, Any]]:
    """Ask the configured Hermes LLM to propose Reflect consolidation actions as JSON."""
    model, base_url, api_key = get_hermes_model_defaults()
    if not model:
        raise RuntimeError(
            "No Hermes model configured for Reflect LLM pass (check ~/.hermes/config.yaml)"
        )
    endpoint = (base_url or "https://api.openai.com/v1").rstrip(
        "/"
    ) + "/chat/completions"

    compact = [
        {
            "id": m["id"],
            "category": m["category"],
            "status": m["status"],
            "role_scope": m["role_scope"],
            "scope_paths": m["scope_paths"],
            "content": m["content"],
        }
        for m in memories
    ]
    prompt = (
        f"You are performing a Hindsight-style Reflect consolidation on repository memories "
        f"for board '{board_slug}' (HEAD={head_sha or 'unknown'}).\n"
        'Return ONLY a JSON object: {"actions": [...]}.\n'
        "Allowed actions:\n"
        '- {"action": "merge", "source_ids": ["mem-...", ...], "content": "<=280 char merged rule", '
        '"category": "gotcha|convention|decision|rejected_path|general", "role_scope": "all|zf-builder|zf-reviewer|zf-orchestrator", "scope_paths": [...]}\n'
        '- {"action": "supersede", "old_id": "mem-...", "new_id": "mem-..."}\n'
        '- {"action": "archive", "id": "mem-...", "reason": "why stale/broken"}\n'
        '- {"action": "verify", "id": "mem-..."}\n'
        "Rules: Merge near-duplicates into one crisp rule (<=280 chars). Supersede contradicted older memories. "
        "Archive truncated fragments or one-off past task specs. Keep accurate, unique rules untouched.\n\n"
        f"Memories:\n{json.dumps(compact, ensure_ascii=False)}"
    )
    payload = json.dumps(
        {
            "model": model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": "You consolidate software repository memories into concise, accurate JSON actions.",
                },
                {"role": "user", "content": prompt},
            ],
        }
    ).encode("utf-8")

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if api_key:
        if _is_openai_official_url(endpoint):
            headers["Authorization"] = f"Bearer {api_key}"
        else:
            scoped_openai_key = _lookup_scoped_secret("OPENAI_API_KEY")
            if not scoped_openai_key or api_key != scoped_openai_key:
                headers["Authorization"] = f"Bearer {api_key}"

    env_timeout = os.environ.get("ZEROFACTORY_REFLECT_TIMEOUT_SECONDS")
    if env_timeout is not None:
        timeout = float(env_timeout)
    else:
        try:
            from dispatcher.config import get_inactivity_timeout_seconds

            timeout = float(get_inactivity_timeout_seconds())
        except Exception:
            timeout = 900.0
    req = urllib.request.Request(endpoint, data=payload, headers=headers, method="POST")
    opener = urllib.request.build_opener(_SameOriginRedirectHandler())
    with opener.open(req, timeout=timeout) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    raw_content = (
        body.get("choices", [{}])[0].get("message", {}).get("content", "") or ""
    ).strip()
    if raw_content.startswith("```"):
        raw_content = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_content, flags=re.S)
    parsed = json.loads(raw_content)
    actions = parsed.get("actions", [])
    return actions if isinstance(actions, list) else []


def apply_reflect_actions(
    conn: sqlite3.Connection,
    board_slug: str,
    actions: list[dict[str, Any]],
    *,
    head_sha: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Deterministically apply validated Reflect actions to ``board_memories``."""
    now = int(time.time())
    existing = {
        str(r["id"]): dict(r)
        for r in conn.execute(
            "SELECT * FROM board_memories WHERE board_slug = ? AND category != 'rejected_proposal'",
            (board_slug,),
        ).fetchall()
    }
    applied: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for act in actions:
        if not isinstance(act, dict):
            continue
        kind = str(act.get("action") or "").strip().lower()

        if kind == "merge":
            source_ids = [
                str(sid)
                for sid in (act.get("source_ids") or [])
                if str(sid) in existing
            ]
            content = str(act.get("content") or "").strip()[:500]
            if len(source_ids) < 2 or is_junk_memory_fragment(content):
                skipped.append({"action": act, "reason": "invalid merge"})
                continue
            cat = str(act.get("category") or "convention").strip().lower()
            if cat not in (
                "decision",
                "gotcha",
                "convention",
                "rejected_path",
                "general",
            ):
                cat = "convention"
            role_scope = normalize_role_scope(act.get("role_scope"))
            scope_paths = normalize_scope_paths(act.get("scope_paths"))
            new_id = f"mem-{secrets.token_hex(4)}"
            if not dry_run:
                insert_board_memory(
                    conn,
                    new_id,
                    board_slug,
                    None,
                    cat,
                    content,
                    json.dumps(["reflected"]),
                    "reflect",
                    now,
                    status="active",
                    role_scope=role_scope,
                    scope_paths_json=json.dumps(scope_paths),
                    evidence_sha=head_sha,
                    last_verified_at=now,
                )
                for sid in source_ids:
                    conn.execute(
                        "UPDATE board_memories SET status = 'superseded', superseded_by = ?, updated_at = ? WHERE id = ?",
                        (new_id, now, sid),
                    )
            applied.append(
                {
                    "action": "merge",
                    "source_ids": source_ids,
                    "new_id": new_id,
                    "content": content,
                }
            )

        elif kind == "supersede":
            old_id = str(act.get("old_id") or "")
            new_id = str(act.get("new_id") or "")
            if old_id not in existing or new_id not in existing or old_id == new_id:
                skipped.append({"action": act, "reason": "invalid supersede ids"})
                continue
            if not dry_run:
                conn.execute(
                    "UPDATE board_memories SET status = 'superseded', superseded_by = ?, updated_at = ? WHERE id = ?",
                    (new_id, now, old_id),
                )
            applied.append({"action": "supersede", "old_id": old_id, "new_id": new_id})

        elif kind == "archive":
            mid = str(act.get("id") or "")
            if mid not in existing:
                skipped.append({"action": act, "reason": "unknown id"})
                continue
            if not dry_run:
                conn.execute(
                    "UPDATE board_memories SET status = 'superseded', updated_at = ? WHERE id = ?",
                    (now, mid),
                )
            applied.append(
                {
                    "action": "archive",
                    "id": mid,
                    "reason": str(act.get("reason") or ""),
                }
            )

        elif kind == "verify":
            mid = str(act.get("id") or "")
            if mid not in existing:
                skipped.append({"action": act, "reason": "unknown id"})
                continue
            if not dry_run:
                conn.execute(
                    "UPDATE board_memories SET status = 'active', evidence_sha = COALESCE(?, evidence_sha), last_verified_at = ?, updated_at = ? WHERE id = ?",
                    (head_sha, now, now, mid),
                )
            applied.append({"action": "verify", "id": mid})

    return {"applied": applied, "skipped": skipped}


def reflect_board_memories(
    conn: sqlite3.Connection,
    board_slug: str,
    *,
    repo_path: str | Path | None = None,
    use_llm: bool = True,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Run a Hindsight-style Reflect consolidation pass on a board's memories.

    Phase 1 (deterministic, 0 tokens):
      - Run Git ``evidence_sha`` staleness check.
      - Supersede exact normalized duplicates (keeping the newest).
      - Archive broken/truncated junk fragments.
    Phase 2 (optional LLM pass when ``use_llm=True``):
      - Ask the configured Hermes LLM to merge near-duplicates, reconcile
        contradictions, and archive stale one-off task specs.
    """
    staleness = check_memory_staleness(
        conn, board_slug, repo_path=repo_path, dry_run=dry_run
    )
    head_sha = staleness.get("head_sha")

    rows = conn.execute(
        """
        SELECT * FROM board_memories
        WHERE board_slug = ?
          AND category != 'rejected_proposal'
          AND status IN ('active', 'needs_reverify')
        ORDER BY created_at DESC, id DESC
        """,
        (board_slug,),
    ).fetchall()

    deterministic_actions: list[dict[str, Any]] = []
    seen_norm: dict[str, str] = {}
    for r in rows:
        mid = str(r["id"])
        content = str(r["content"] or "")
        if is_junk_memory_fragment(content):
            deterministic_actions.append(
                {"action": "archive", "id": mid, "reason": "junk_or_truncated_fragment"}
            )
            continue
        norm = normalize_memory_content(content)
        if norm in seen_norm:
            deterministic_actions.append(
                {"action": "supersede", "old_id": mid, "new_id": seen_norm[norm]}
            )
        else:
            seen_norm[norm] = mid

    det_res = apply_reflect_actions(
        conn, board_slug, deterministic_actions, head_sha=head_sha, dry_run=dry_run
    )

    llm_res: dict[str, Any] = {"applied": [], "skipped": [], "error": None}
    if use_llm:
        remaining = [
            _row_to_memory_dict(r)
            for r in conn.execute(
                """
                SELECT * FROM board_memories
                WHERE board_slug = ?
                  AND category != 'rejected_proposal'
                  AND status IN ('active', 'needs_reverify')
                ORDER BY created_at DESC
                """,
                (board_slug,),
            ).fetchall()
        ]
        if len(remaining) >= 2:
            try:
                with _ensure_profile_secret_scope():
                    proposed = _call_reflect_llm(
                        board_slug, remaining, head_sha=head_sha
                    )
                llm_out = apply_reflect_actions(
                    conn, board_slug, proposed, head_sha=head_sha, dry_run=dry_run
                )
                llm_res["applied"] = llm_out["applied"]
                llm_res["skipped"] = llm_out["skipped"]
            except Exception as e:
                _log.debug(
                    "Reflect LLM pass skipped/failed for '%s': %s", board_slug, e
                )
                llm_res["error"] = str(e)

    return {
        "ok": True,
        "board_slug": board_slug,
        "dry_run": dry_run,
        "head_sha": head_sha,
        "staleness": staleness,
        "deterministic": det_res,
        "llm": llm_res,
        "total_applied": len(det_res["applied"]) + len(llm_res["applied"]),
    }


# ---------------------------------------------------------------------------
# Auto-Reflect Wake-Gate & Background Runner (0 tokens when suppressed)
# ---------------------------------------------------------------------------

AUTO_REFLECT_DEFAULT_COOLDOWN_HOURS = 24
AUTO_REFLECT_MIN_ACTIVE_MEMORIES = 40
AUTO_REFLECT_MIN_NEW_MEMORIES = 10

_active_reflect_lock = threading.Lock()
_active_reflect_boards: set[str] = set()


def get_active_reflect_boards() -> set[str]:
    """Return a snapshot of board slugs currently running background auto-reflect."""
    with _active_reflect_lock:
        return set(_active_reflect_boards)


def get_auto_reflect_config(
    board_slug: str,
    *,
    cursor: sqlite3.Cursor | None = None,
) -> dict[str, Any]:
    """Read durable per-board auto-reflect settings and last-run metadata from SQLite."""
    enabled = True
    cooldown_hours = AUTO_REFLECT_DEFAULT_COOLDOWN_HOURS
    last_run_at = 0
    last_status = ""
    last_error = ""
    last_applied = 0

    def _read(cur: sqlite3.Cursor) -> None:
        nonlocal \
            enabled, \
            cooldown_hours, \
            last_run_at, \
            last_status, \
            last_error, \
            last_applied
        keys = (
            f"cron_enabled_zero-factory-memory-reflect-{board_slug}",
            f"memory_reflect_cooldown_hours_{board_slug}",
            f"memory_reflect_last_run_at_{board_slug}",
            f"memory_reflect_last_status_{board_slug}",
            f"memory_reflect_last_error_{board_slug}",
            f"memory_reflect_last_applied_{board_slug}",
        )
        placeholders = ",".join("?" for _ in keys)
        try:
            rows = cur.execute(
                f"SELECT key, value FROM settings WHERE key IN ({placeholders})",
                keys,
            ).fetchall()
        except Exception:
            rows = []
        kv = {str(r[0]): str(r[1]) for r in rows}

        raw_en = kv.get(f"cron_enabled_zero-factory-memory-reflect-{board_slug}")
        if raw_en is not None:
            enabled = raw_en.strip().lower() in ("1", "true", "yes")
        raw_cd = kv.get(f"memory_reflect_cooldown_hours_{board_slug}")
        if raw_cd is not None:
            try:
                cooldown_hours = max(1, min(168, int(raw_cd)))
            except ValueError:
                pass
        raw_lr = kv.get(f"memory_reflect_last_run_at_{board_slug}")
        if raw_lr is not None:
            try:
                last_run_at = max(0, int(raw_lr))
            except ValueError:
                pass
        last_status = kv.get(f"memory_reflect_last_status_{board_slug}", "")
        last_error = kv.get(f"memory_reflect_last_error_{board_slug}", "")
        raw_ap = kv.get(f"memory_reflect_last_applied_{board_slug}")
        if raw_ap is not None:
            try:
                last_applied = max(0, int(raw_ap))
            except ValueError:
                pass

    if cursor is not None:
        _read(cursor)
    else:
        try:
            with get_db_conn() as conn:
                _read(conn.cursor())
        except Exception:
            pass

    return {
        "enabled": enabled,
        "cooldown_hours": cooldown_hours,
        "last_run_at": last_run_at,
        "last_status": last_status,
        "last_error": last_error,
        "last_applied": last_applied,
    }


def record_reflect_run_status(
    conn: sqlite3.Connection,
    board_slug: str,
    res: dict[str, Any],
    *,
    now: int | None = None,
) -> None:
    """Persist durable auto-reflect run metadata into SQLite ``settings`` KV."""
    ts = int(time.time()) if now is None else int(now)
    llm_err = str((res.get("llm") or {}).get("error") or "")
    total_applied = int(res.get("total_applied") or 0)
    status = "error" if llm_err else "ok"
    rows = [
        (f"memory_reflect_last_run_at_{board_slug}", str(ts), ts),
        (f"memory_reflect_last_status_{board_slug}", status, ts),
        (f"memory_reflect_last_error_{board_slug}", llm_err[:500], ts),
        (f"memory_reflect_last_applied_{board_slug}", str(total_applied), ts),
    ]
    conn.executemany(
        "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
        rows,
    )
    try:
        from .summary_service import record_cron_run
    except (ImportError, ValueError):
        try:
            from summary_service import record_cron_run  # type: ignore
        except ImportError:
            record_cron_run = None  # type: ignore
    if callable(record_cron_run):
        record_cron_run(
            conn,
            f"zero-factory-memory-reflect-{board_slug}",
            "memory",
            board_slug=board_slug,
            status=status,
            details=llm_err[:200] if llm_err else f"applied={total_applied}",
            started_at=ts,
            finished_at=ts,
            now=ts,
        )


def evaluate_auto_reflect_wake_gate(
    cursor: sqlite3.Cursor,
    board_slug: str,
    now: int,
    *,
    min_active: int = AUTO_REFLECT_MIN_ACTIVE_MEMORIES,
    min_new: int = AUTO_REFLECT_MIN_NEW_MEMORIES,
) -> tuple[bool, str]:
    """Zero-token wake-gate deciding whether ``board_slug`` should run Auto-Reflect."""
    try:
        b_row = cursor.execute(
            "SELECT COALESCE(enabled, 1) FROM boards WHERE slug = ?",
            (board_slug,),
        ).fetchone()
        if b_row is not None and not bool(b_row[0]):
            return False, "board_disabled"
    except Exception:
        pass

    try:
        sched_row = cursor.execute(
            "SELECT value FROM settings WHERE key = 'enable_cron_scheduler'"
        ).fetchone()
        if sched_row is not None and str(sched_row[0]).strip().lower() not in (
            "1",
            "true",
            "yes",
        ):
            return False, "global_cron_paused"
    except Exception:
        pass

    cfg = get_auto_reflect_config(board_slug, cursor=cursor)
    if not cfg["enabled"]:
        return False, "disabled"

    with _active_reflect_lock:
        if board_slug in _active_reflect_boards:
            return False, "reflect_active"

    last_run_at = int(cfg["last_run_at"] or 0)
    cooldown_sec = int(cfg["cooldown_hours"]) * 3600
    if last_run_at > 0 and (now - last_run_at) < cooldown_sec:
        return False, "cooldown"

    try:
        row = cursor.execute(
            """
            SELECT
                COUNT(*) AS total_eligible,
                SUM(CASE WHEN created_at > ? THEN 1 ELSE 0 END) AS new_since_last
            FROM board_memories
            WHERE board_slug = ?
              AND category != 'rejected_proposal'
              AND status IN ('active', 'needs_reverify')
            """,
            (last_run_at, board_slug),
        ).fetchone()
        eligible_count = int(row[0] or 0) if row else 0
        new_since_last = int(row[1] or 0) if row else 0
    except Exception:
        return False, "query_error"

    if eligible_count < 2:
        return False, "too_few_memories"

    if eligible_count >= min_active:
        return True, ""
    if last_run_at > 0 and new_since_last >= min_new:
        return True, ""

    return False, "below_threshold"


def run_auto_reflect_for_board(
    board_slug: str,
    *,
    db_path: str | Path | None = None,
    repo_path: str | Path | None = None,
    use_llm: bool = True,
) -> dict[str, Any]:
    """Run Reflect for a board using its own SQLite connection and record durable status."""
    with _active_reflect_lock:
        if board_slug in _active_reflect_boards:
            return {"ok": False, "skipped": True, "reason": "reflect_active"}
        _active_reflect_boards.add(board_slug)

    try:
        if db_path is not None:
            conn = sqlite3.connect(str(db_path), timeout=30.0)
            conn.row_factory = sqlite3.Row
            try:
                res = reflect_board_memories(
                    conn, board_slug, repo_path=repo_path, use_llm=use_llm
                )
                record_reflect_run_status(conn, board_slug, res)
                conn.commit()
                return res
            finally:
                conn.close()
        else:
            with get_db_conn() as conn:
                res = reflect_board_memories(
                    conn, board_slug, repo_path=repo_path, use_llm=use_llm
                )
                record_reflect_run_status(conn, board_slug, res)
                conn.commit()
                return res
    except Exception as e:
        _log.warning("Auto-reflect failed for board '%s': %s", board_slug, e)
        err_ts = int(time.time())
        try:
            err_res = {"total_applied": 0, "llm": {"error": str(e)}}
            if db_path is not None:
                err_conn = sqlite3.connect(str(db_path), timeout=5.0)
                try:
                    record_reflect_run_status(err_conn, board_slug, err_res, now=err_ts)
                    err_conn.commit()
                finally:
                    err_conn.close()
            else:
                with get_db_conn() as err_conn:
                    record_reflect_run_status(err_conn, board_slug, err_res, now=err_ts)
                    err_conn.commit()
        except Exception:
            pass
        return {"ok": False, "error": str(e)}
    finally:
        with _active_reflect_lock:
            _active_reflect_boards.discard(board_slug)


def spawn_board_auto_reflect(
    board_slug: str,
    *,
    db_path: str | Path | None = None,
    repo_path: str | Path | None = None,
    use_llm: bool = True,
) -> bool:
    """Launch ``run_auto_reflect_for_board`` in a non-blocking daemon thread."""
    with _active_reflect_lock:
        if board_slug in _active_reflect_boards:
            return False

    def _worker() -> None:
        res = run_auto_reflect_for_board(
            board_slug, db_path=db_path, repo_path=repo_path, use_llm=use_llm
        )
        if res.get("ok"):
            _log.info(
                "Auto-reflect completed for board '%s' (applied=%d, stale=%d, llm_err=%s)",
                board_slug,
                int(res.get("total_applied") or 0),
                int((res.get("staleness") or {}).get("flagged_stale") or 0),
                (res.get("llm") or {}).get("error") or "none",
            )

    ctx = contextvars.copy_context()
    t = threading.Thread(
        target=ctx.run,
        args=(_worker,),
        name=f"zf-auto-reflect-{board_slug}",
        daemon=True,
    )
    t.start()
    return True

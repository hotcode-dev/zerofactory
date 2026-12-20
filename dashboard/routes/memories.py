"""Zero Factory Dashboard — Board Memories routes (/boards/{slug}/memories, /memories/{id})."""

from __future__ import annotations

import json
import logging
import secrets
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
    from ..db import get_db_conn, init_db, insert_board_memory
    from ..memory_service import (
        check_memory_staleness,
        normalize_memory_status,
        normalize_role_scope,
        normalize_scope_paths,
        record_reflect_run_status,
        reflect_board_memories,
    )
    from ..models import (
        VALID_MEMORY_CATEGORIES,
        MemoryCreate,
        MemoryReflectRequest,
        MemoryUpdate,
    )
except (ImportError, ValueError):
    from db import get_db_conn, init_db, insert_board_memory  # type: ignore
    from memory_service import (  # type: ignore
        check_memory_staleness,
        normalize_memory_status,
        normalize_role_scope,
        normalize_scope_paths,
        record_reflect_run_status,
        reflect_board_memories,
    )
    from models import (  # type: ignore
        VALID_MEMORY_CATEGORIES,
        MemoryCreate,
        MemoryReflectRequest,
        MemoryUpdate,
    )

_log = logging.getLogger(__name__)

router = APIRouter()

_MEMORY_SELECT_COLS = (
    "id, board_slug, task_id, category, content, tags, author, created_at, updated_at, "
    "status, role_scope, scope_paths, evidence_sha, superseded_by, last_verified_at"
)


def _serialize_memory_row(r: Any) -> dict[str, Any]:
    tags: list[str] = []
    try:
        tags = json.loads(r["tags"] or "[]")
    except Exception:
        pass
    scope_paths = normalize_scope_paths(
        r["scope_paths"] if "scope_paths" in r.keys() else "[]"
    )
    return {
        "id": r["id"],
        "board_slug": r["board_slug"],
        "task_id": r["task_id"],
        "category": r["category"],
        "content": r["content"],
        "tags": tags,
        "author": r["author"],
        "status": r["status"] if "status" in r.keys() else "active",
        "role_scope": r["role_scope"] if "role_scope" in r.keys() else "all",
        "scope_paths": scope_paths,
        "evidence_sha": r["evidence_sha"] if "evidence_sha" in r.keys() else None,
        "superseded_by": r["superseded_by"] if "superseded_by" in r.keys() else None,
        "last_verified_at": r["last_verified_at"]
        if "last_verified_at" in r.keys()
        else None,
        "created_at": r["created_at"],
        "updated_at": r["updated_at"],
    }


@router.get("/memories")
@router.get("/boards/{slug}/memories")
def list_board_memories(
    slug: str = "all",
    category: str | None = None,
    status: str | None = None,
    role_scope: str | None = None,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
):
    """List repository memories, conventions, and gotchas for a board."""
    init_db()
    with get_db_conn() as conn:
        cursor = conn.cursor()
        if slug != "all":
            cursor.execute("SELECT slug FROM boards WHERE slug = ?", (slug,))
            if not cursor.fetchone():
                raise HTTPException(status_code=404, detail=f"Board '{slug}' not found")

        if slug == "all":
            scope_where = "WHERE 1=1"
            scope_params: list[Any] = []
        else:
            scope_where = "WHERE board_slug = ?"
            scope_params = [slug]

        if role_scope and role_scope != "all":
            scope_where += " AND role_scope = ?"
            scope_params.append(normalize_role_scope(role_scope))

        if q and q.strip():
            scope_where += (
                " AND (content LIKE ? OR tags LIKE ? OR scope_paths LIKE ?"
                " OR author LIKE ? OR task_id LIKE ?)"
            )
            pat = f"%{q.strip()}%"
            scope_params.extend([pat, pat, pat, pat, pat])

        cursor.execute(
            f"SELECT COALESCE(status, 'active'), COUNT(*) FROM board_memories {scope_where} GROUP BY COALESCE(status, 'active')",
            scope_params,
        )
        status_counts: dict[str, int] = {
            "active": 0,
            "needs_reverify": 0,
            "superseded": 0,
        }
        for r in cursor.fetchall():
            st_key = normalize_memory_status(str(r[0] or "active"))
            status_counts[st_key] = status_counts.get(st_key, 0) + int(r[1])

        base_where = scope_where
        base_params = list(scope_params)
        if status and status != "all":
            base_where += " AND status = ?"
            base_params.append(normalize_memory_status(status))

        cursor.execute(
            f"SELECT category, COUNT(*) FROM board_memories {base_where} GROUP BY category",
            base_params,
        )
        category_counts: dict[str, int] = {
            str(r[0] or "general"): int(r[1]) for r in cursor.fetchall()
        }

        where_clause = base_where
        params = list(base_params)
        if category and category != "all":
            where_clause += " AND category = ?"
            params.append(category)

        cursor.execute(f"SELECT COUNT(*) FROM board_memories {where_clause}", params)
        total = cursor.fetchone()[0]

        query = (
            f"SELECT {_MEMORY_SELECT_COLS} FROM board_memories {where_clause}"
            " ORDER BY created_at DESC LIMIT ? OFFSET ?"
        )
        params.extend([max(1, min(limit, 200)), max(0, offset)])
        cursor.execute(query, params)
        rows = cursor.fetchall()

        memories = [_serialize_memory_row(r) for r in rows]
        return {
            "ok": True,
            "board_slug": slug,
            "total": total,
            "status_counts": status_counts,
            "category_counts": category_counts,
            "memories": memories,
        }


@router.post("/boards/{slug}/memories")
def create_board_memory(slug: str, req: MemoryCreate):
    """Record a new memory, decision, convention, or gotcha for a board."""
    init_db()
    cat = (req.category or "general").strip().lower()
    if cat not in VALID_MEMORY_CATEGORIES:
        cat = "general"

    stripped_content = req.content.strip()
    if not stripped_content:
        raise HTTPException(status_code=400, detail="Memory content must not be blank")

    now = int(time.time())
    mem_id = f"mem-{secrets.token_hex(4)}"
    tags_json = json.dumps(req.tags or [])
    author = req.author or "user"
    role_scope = normalize_role_scope(req.role_scope)
    scope_paths = normalize_scope_paths(req.scope_paths)
    scope_paths_json = json.dumps(scope_paths)
    evidence_sha = (req.evidence_sha or "").strip() or None

    with get_db_conn() as conn:
        cursor = conn.cursor()
        if slug == "all":
            cursor.execute("SELECT slug FROM boards ORDER BY created_at ASC LIMIT 1")
            row = cursor.fetchone()
            if not row:
                raise HTTPException(
                    status_code=400, detail="No board available to associate memory"
                )
            slug = row[0]
        else:
            cursor.execute("SELECT slug FROM boards WHERE slug = ?", (slug,))
            if not cursor.fetchone():
                raise HTTPException(status_code=404, detail=f"Board '{slug}' not found")

        insert_board_memory(
            conn,
            mem_id,
            slug,
            req.task_id,
            cat,
            stripped_content,
            tags_json,
            author,
            now,
            status="active",
            role_scope=role_scope,
            scope_paths_json=scope_paths_json,
            evidence_sha=evidence_sha,
            last_verified_at=now if evidence_sha else None,
        )

        if req.supersedes and req.supersedes.strip():
            cursor.execute(
                "UPDATE board_memories SET status = 'superseded', superseded_by = ?, updated_at = ? WHERE id = ? AND board_slug = ?",
                (mem_id, now, req.supersedes.strip(), slug),
            )

        conn.commit()

    return {
        "ok": True,
        "memory": {
            "id": mem_id,
            "board_slug": slug,
            "task_id": req.task_id,
            "category": cat,
            "content": stripped_content,
            "tags": req.tags or [],
            "author": author,
            "status": "active",
            "role_scope": role_scope,
            "scope_paths": scope_paths,
            "evidence_sha": evidence_sha,
            "superseded_by": None,
            "last_verified_at": now if evidence_sha else None,
            "created_at": now,
            "updated_at": now,
        },
    }


@router.put("/memories/{memory_id}")
def update_board_memory(memory_id: str, req: MemoryUpdate):
    """Update an existing board memory."""
    init_db()
    now = int(time.time())
    with get_db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"SELECT {_MEMORY_SELECT_COLS} FROM board_memories WHERE id = ?",
            (memory_id,),
        )
        row = cursor.fetchone()
        if not row:
            raise HTTPException(
                status_code=404, detail=f"Memory '{memory_id}' not found"
            )

        updates: list[str] = []
        params: list[Any] = []
        if req.category is not None:
            cat = req.category.strip().lower()
            if cat in VALID_MEMORY_CATEGORIES:
                updates.append("category = ?")
                params.append(cat)
        if req.content is not None:
            stripped_content = req.content.strip()
            if not stripped_content:
                raise HTTPException(
                    status_code=400, detail="Memory content must not be blank"
                )
            updates.append("content = ?")
            params.append(stripped_content)
        if req.tags is not None:
            updates.append("tags = ?")
            params.append(json.dumps(req.tags))
        if req.author is not None:
            updates.append("author = ?")
            params.append(req.author)
        if req.task_id is not None:
            updates.append("task_id = ?")
            params.append(req.task_id or None)
        if req.status is not None:
            updates.append("status = ?")
            params.append(normalize_memory_status(req.status))
        if req.role_scope is not None:
            updates.append("role_scope = ?")
            params.append(normalize_role_scope(req.role_scope))
        if req.scope_paths is not None:
            updates.append("scope_paths = ?")
            params.append(json.dumps(normalize_scope_paths(req.scope_paths)))
        if req.evidence_sha is not None:
            sha = req.evidence_sha.strip() or None
            updates.append("evidence_sha = ?")
            params.append(sha)
            if sha:
                updates.append("last_verified_at = ?")
                params.append(now)
        if req.superseded_by is not None:
            updates.append("superseded_by = ?")
            params.append(req.superseded_by.strip() or None)

        if updates:
            updates.append("updated_at = ?")
            params.append(now)
            params.append(memory_id)
            cursor.execute(
                f"UPDATE board_memories SET {', '.join(updates)} WHERE id = ?", params
            )
            conn.commit()

        cursor.execute(
            f"SELECT {_MEMORY_SELECT_COLS} FROM board_memories WHERE id = ?",
            (memory_id,),
        )
        r = cursor.fetchone()
        return {"ok": True, "memory": _serialize_memory_row(r)}


@router.delete("/boards/{slug}/memories/superseded")
def purge_superseded_memories(slug: str):
    """Permanently delete all superseded memories for a board (or across all boards)."""
    init_db()
    with get_db_conn() as conn:
        cursor = conn.cursor()
        if slug != "all":
            cursor.execute("SELECT slug FROM boards WHERE slug = ?", (slug,))
            if not cursor.fetchone():
                raise HTTPException(status_code=404, detail=f"Board '{slug}' not found")
            cursor.execute(
                "DELETE FROM board_memories WHERE board_slug = ? AND status = 'superseded'",
                (slug,),
            )
        else:
            cursor.execute("DELETE FROM board_memories WHERE status = 'superseded'")
        deleted_count = cursor.rowcount
        conn.commit()
    return {"ok": True, "board_slug": slug, "deleted_count": deleted_count}


@router.delete("/memories/{memory_id}")
def delete_board_memory(memory_id: str):
    """Delete a memory entry."""
    init_db()
    with get_db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM board_memories WHERE id = ?", (memory_id,))
        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=404, detail=f"Memory '{memory_id}' not found"
            )
        conn.commit()

    return {"ok": True, "deleted": memory_id}


@router.post("/boards/{slug}/memories/check-staleness")
def check_board_memory_staleness(slug: str, dry_run: bool = False):
    """Run a zero-token Git evidence_sha staleness check on a board's active memories."""
    init_db()
    with get_db_conn() as conn:
        row = conn.execute("SELECT slug FROM boards WHERE slug = ?", (slug,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Board '{slug}' not found")
        res = check_memory_staleness(conn, slug, dry_run=dry_run)
        if not dry_run:
            conn.commit()
    return res


@router.post("/boards/{slug}/memories/reflect")
def reflect_board_memories_route(slug: str, req: MemoryReflectRequest | None = None):
    """Run a Hindsight-style Reflect consolidation pass on a board's memories."""
    init_db()
    payload = req or MemoryReflectRequest()
    with get_db_conn() as conn:
        row = conn.execute("SELECT slug FROM boards WHERE slug = ?", (slug,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Board '{slug}' not found")
        res = reflect_board_memories(
            conn,
            slug,
            use_llm=payload.use_llm,
            dry_run=payload.dry_run,
        )
        if not payload.dry_run:
            record_reflect_run_status(conn, slug, res)
            conn.commit()
    return res


list_memories = list_board_memories
create_memory = create_board_memory
update_memory = update_board_memory
delete_memory = delete_board_memory

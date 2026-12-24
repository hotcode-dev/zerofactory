#!/usr/bin/env python3
"""ZeroFactory Daily Metrics & Aggregation Pre-Run Script.

Pre-computes ZeroFactory analytics and Kanban metrics deterministically:
1. Queries `zerofactory.db` for completed tasks in the last 24h.
2. Formats cycle time, column distributions, throughput, and blocked bottlenecks.
3. Produces clean markdown tables to inject directly into the LLM prompt.
4. Eliminates the need for the LLM agent to execute multiple sqlite/cli tool loops.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

# Ensure the ZeroFactory root (which owns paths.py) is importable from every
# deployment location. The Hermes cron script runner only puts the script's own
# directory and the hermes-agent repo root on sys.path, so from the deployed
# location (profiles/zf-*/scripts/) a naive parent.parent bootstrap resolves to
# the profile home — which has no paths.py. Use the same candidate-roots
# bootstrap as zf_openwiki_gate.py: ZEROFACTORY_ROOT env override, the plugin
# symlink under HERMES_HOME/plugins/zerofactory, and the repo checkout fallback.
SCRIPT_DIR = Path(__file__).resolve().parent
_hermes_home_env = os.environ.get("HERMES_HOME")
_hermes_home_path = (
    Path(_hermes_home_env).expanduser().resolve()
    if _hermes_home_env
    else Path.home() / ".hermes"
)

candidate_roots = [
    SCRIPT_DIR.parent,
    _hermes_home_path / "plugins" / "zerofactory",
    Path.home() / "git" / "hotcode-dev" / "zerofactory",
]
if os.environ.get("ZEROFACTORY_ROOT"):
    candidate_roots.insert(0, Path(os.environ["ZEROFACTORY_ROOT"]))

for candidate in candidate_roots:
    try:
        resolved = candidate.resolve()
        if resolved.is_dir() and str(resolved) not in sys.path:
            sys.path.insert(0, str(resolved))
    except Exception:
        pass

from paths import get_zerofactory_db_path  # noqa: E402


def _resolve_running_since(rt: dict[str, Any], now: int) -> int:
    """Return the epoch second a running task started, for in-flight duration.

    ``tasks.updated_at`` is written exactly once — at claim/spawn time — and is
    never refreshed while a worker runs, so deriving duration from
    ``now - updated_at`` permanently reports ~0-1m for the whole lifetime of a
    build (the exact metric needed to spot hung/stuck workers is wrong).

    The dispatcher records the authoritative dispatch time in task metadata at
    spawn (``meta["started_at"]``) — the same field the stuck-detection path
    relies on (``meta.get("started_at") or updated_at or created_at``) — so we
    prefer that and fall back to ``updated_at`` then ``created_at``.
    """
    started_at = None
    meta = rt.get("metadata")
    if isinstance(meta, dict):
        started_at = meta.get("started_at")
    elif meta:
        try:
            parsed = json.loads(meta)
            if isinstance(parsed, dict):
                started_at = parsed.get("started_at")
        except Exception:
            started_at = None
    since = started_at or rt.get("updated_at") or rt.get("created_at") or now
    try:
        return int(since)
    except (TypeError, ValueError):
        return now


def collect_daily_stats(
    db_path: Path | None = None, now: int | None = None
) -> dict[str, Any]:
    """Query ZeroFactory SQLite for deterministic 24-hour activity metrics."""
    eff_db = Path(db_path) if db_path is not None else get_zerofactory_db_path()
    eff_now = int(now if now is not None else time.time())
    if not eff_db.exists():
        return {"ok": False, "error": f"ZeroFactory database not found at {eff_db}"}

    one_day_ago = eff_now - 86400
    with sqlite3.connect(str(eff_db), timeout=5.0) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("SELECT status, count(*) FROM tasks GROUP BY status")
        columns = dict(cursor.fetchall())

        cursor.execute("SELECT count(*) FROM tasks")
        total = int(cursor.fetchone()[0] or 0)

        cursor.execute(
            "SELECT id, title, assignee, board_slug, updated_at FROM tasks WHERE status = 'done' AND updated_at >= ? ORDER BY updated_at DESC",
            (one_day_ago,),
        )
        completed_24h = [dict(r) for r in cursor.fetchall()]

        cursor.execute(
            "SELECT id, title, assignee, description, metadata, board_slug FROM tasks WHERE status = 'blocked' ORDER BY priority ASC, updated_at DESC"
        )
        blocked_tasks = [dict(r) for r in cursor.fetchall()]

        cursor.execute(
            "SELECT id, title, assignee, board_slug, updated_at, created_at, metadata FROM tasks WHERE status = 'running'"
        )
        running_tasks = [dict(r) for r in cursor.fetchall()]

        try:
            cursor.execute(
                """
                SELECT b.slug, COALESCE(GROUP_CONCAT(br.git_url, ', '), '') AS git_url
                FROM boards b
                LEFT JOIN board_repositories br ON b.slug = br.board_slug
                WHERE COALESCE(b.enabled, 1) != 0
                GROUP BY b.slug
                ORDER BY b.created_at ASC
                """
            )
            boards = [dict(r) for r in cursor.fetchall()]
        except Exception:
            try:
                cursor.execute(
                    "SELECT slug, git_url FROM boards ORDER BY created_at ASC"
                )
                boards = [dict(r) for r in cursor.fetchall()]
            except Exception:
                cursor.execute("SELECT slug FROM boards ORDER BY created_at ASC")
                boards = [{"slug": r["slug"], "git_url": ""} for r in cursor.fetchall()]

    return {
        "ok": True,
        "now": eff_now,
        "columns": columns,
        "total": total,
        "completed_24h": completed_24h,
        "blocked_tasks": blocked_tasks,
        "running_tasks": running_tasks,
        "boards": boards,
    }


def run_daily_stats() -> int:
    db_path = get_zerofactory_db_path()
    if not db_path.exists():
        print("ZeroFactory database not found at", db_path)
        return 0

    try:
        snapshot = collect_daily_stats(db_path=db_path)
    except Exception as e:
        print(f"Failed to query database metrics: {e}")
        return 0

    if not snapshot.get("ok"):
        print(snapshot.get("error") or "Failed to collect daily stats")
        return 0

    now = int(snapshot["now"])
    columns = snapshot["columns"]
    total = snapshot["total"]
    completed_24h = snapshot["completed_24h"]
    blocked_tasks = snapshot["blocked_tasks"]
    running_tasks = snapshot["running_tasks"]
    boards = snapshot["boards"]

    print(
        "### 📊 Pre-Calculated ZeroFactory Daily Metrics (Deterministic 0-Token Ingestion)"
    )
    print(
        f"**Report Generated:** {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime(now))}"
    )
    print()
    print("#### Column Distribution:")
    print("| Column | Task Count | Status |")
    print("|---|---|---|")
    for col in ("triage", "todo", "running", "blocked", "done"):
        cnt = columns.get(col, 0)
        indicator = (
            "🟢" if col == "done" else ("🔴" if col == "blocked" and cnt > 0 else "⚪")
        )
        print(f"| `{col}` | {cnt} | {indicator} |")
    print(f"| **Total** | **{total}** | |")
    print()

    print("#### 24-Hour Velocity:")
    print(f"- **Tasks Completed in Last 24h:** {len(completed_24h)}")
    if completed_24h:
        for ct in completed_24h[:8]:
            print(
                f"  - `{ct['id']}`: {ct['title']} ({ct.get('board_slug', 'default')})"
            )
    print()

    if blocked_tasks:
        print(f"#### ⚠ Active Blockers ({len(blocked_tasks)} tasks):")
        for bt in blocked_tasks[:5]:
            meta = {}
            if bt.get("metadata"):
                try:
                    meta = json.loads(bt["metadata"])
                except Exception:
                    pass
            reason = (
                meta.get("blocked_reason")
                or meta.get("reason")
                or bt.get("description")
                or "unspecified"
            )
            print(
                f"- `{bt['id']}` ({bt['assignee']}): {bt['title']} — *Reason: {reason}*"
            )
        print()

    if running_tasks:
        print(f"#### ⚡ Currently In-Flight ({len(running_tasks)} tasks):")
        for rt in running_tasks:
            elapsed = max(0, (now - _resolve_running_since(rt, now)) // 60)
            print(
                f"- `{rt['id']}` ({rt['assignee']}): {rt['title']} (active for {elapsed}m)"
            )
        print()

    print(f"#### Active Boards: {len(boards)}")
    for b in boards:
        print(f"- `{b['slug']}` ({b.get('git_url', '') or 'local'})")
    print()
    print("---")
    print(
        'Instructions for Agent: Synthesize the above metrics into a concise, professional executive briefing. Highlight velocity, blocker resolution, and recommended focus areas. Create the task using `hermes zerofactory create "[Report] Daily Report" --status done`.'
    )
    return 0


if __name__ == "__main__":
    sys.exit(run_daily_stats())

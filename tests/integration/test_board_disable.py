"""Integration tests for pausing/disabling Zero Factory boards (boards.enabled)."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient


def _create_board(api_client: TestClient, slug: str, **extra) -> str:
    payload = {
        "slug": slug,
        "git_url": f"https://github.com/test-org/{slug}.git",
        **extra,
    }
    res = api_client.post("/api/plugins/zerofactory/boards", json=payload)
    assert res.status_code == 200, res.text
    return res.json()["slug"]


def _insert_task(
    db_path: Path,
    task_id: str,
    board_slug: str,
    status: str,
    assignee: str,
    priority: str = "P1",
    metadata: dict | None = None,
) -> None:
    now = int(time.time())
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """INSERT INTO tasks
               (id, title, description, board_slug, status, assignee, priority, metadata, created_at, updated_at)
               VALUES (?, ?, '', ?, ?, ?, ?, ?, ?, ?)""",
            (
                task_id,
                f"Task {task_id}",
                board_slug,
                status,
                assignee,
                priority,
                json.dumps(metadata or {}),
                now,
                now,
            ),
        )
        conn.commit()


def test_board_enabled_default_and_minimal_db_fallback(tmp_path: Path):
    """0005_board_enabled sets DEFAULT 1; minimal DBs without enabled column fall back to True."""
    from dispatcher.config import is_board_enabled
    from migrations import run_migrations

    full_db = tmp_path / "full.db"
    with sqlite3.connect(str(full_db)) as conn:
        applied = run_migrations(conn)
        assert "0005_board_enabled" in applied
        cols = {r[1] for r in conn.execute("PRAGMA table_info(boards)").fetchall()}
        assert "enabled" in cols
        conn.execute(
            "INSERT INTO boards (slug, created_at, updated_at) VALUES ('b1', 1, 1)"
        )
        assert is_board_enabled(conn, "b1") is True
        conn.execute("UPDATE boards SET enabled = 0 WHERE slug = 'b1'")
        assert is_board_enabled(conn, "b1") is False

    # Minimal DB without enabled column
    minimal_db = tmp_path / "minimal.db"
    with sqlite3.connect(str(minimal_db)) as conn:
        conn.execute("CREATE TABLE boards (slug TEXT PRIMARY KEY)")
        conn.execute("INSERT INTO boards (slug) VALUES ('legacy')")
        assert is_board_enabled(conn, "legacy") is True


def test_disable_board_hard_stops_running_tasks_preserving_roles_and_phases(
    api_client: TestClient, test_db_path: Path
):
    """Disabling a board kills background jobs and stops all running tasks into safe queue states."""
    slug = _create_board(api_client, "pause-board")
    _insert_task(test_db_path, "t-build", slug, "running", "zf-builder")
    _insert_task(test_db_path, "t-rev", slug, "running", "zf-reviewer")
    _insert_task(
        test_db_path,
        "t-gf",
        slug,
        "running",
        "zf-goldfish",
        metadata={"egm": True, "triage_phase": "goldfish_auditing"},
    )
    _insert_task(
        test_db_path,
        "t-orch-egm",
        slug,
        "running",
        "zf-orchestrator",
        metadata={"egm": True, "auto_egm": True, "triage_phase": "elephant_drafting"},
    )
    _insert_task(
        test_db_path,
        "t-orch-rec",
        slug,
        "running",
        "zf-orchestrator",
        metadata={"triage_phase": "recovery"},
    )

    with (
        patch("dispatcher.kill_board_background_jobs") as mock_kill_bg,
        patch("dispatcher.stop_task_worker") as mock_stop_worker,
    ):
        res = api_client.patch(
            f"/api/plugins/zerofactory/boards/{slug}",
            json={"enabled": False},
        )
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["ok"] is True
        assert data["board"]["enabled"] is False
        assert set(data["stopped_tasks"]) == {
            "t-build",
            "t-rev",
            "t-gf",
            "t-orch-egm",
            "t-orch-rec",
        }
        mock_kill_bg.assert_called_once_with(slug)
        assert mock_stop_worker.call_count == 5

    with sqlite3.connect(str(test_db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = {
            r["id"]: (r["status"], r["assignee"], json.loads(r["metadata"] or "{}"))
            for r in conn.execute(
                "SELECT id, status, assignee, metadata FROM tasks WHERE board_slug = ?",
                (slug,),
            ).fetchall()
        }

    assert rows["t-build"][:2] == ("todo", "zf-builder")
    assert rows["t-rev"][:2] == ("todo", "zf-reviewer")
    assert rows["t-gf"][:2] == ("todo", "zf-goldfish")
    assert rows["t-gf"][2].get("triage_phase") == "goldfish_auditing"
    assert rows["t-orch-egm"][:2] == ("triage", "zf-orchestrator")
    assert rows["t-orch-egm"][2].get("triage_phase") == "elephant_drafting"
    assert rows["t-orch-egm"][2].get("auto_egm") is True
    assert rows["t-orch-rec"][:2] == ("todo", "zf-orchestrator")
    assert rows["t-orch-rec"][2].get("triage_phase") == "recovery"

    # Re-enable restores enabled=True
    re_res = api_client.patch(
        f"/api/plugins/zerofactory/boards/{slug}",
        json={"enabled": True},
    )
    assert re_res.status_code == 200
    assert re_res.json()["board"]["enabled"] is True


def test_all_boards_tasks_and_stats_hide_disabled_board(
    api_client: TestClient, test_db_path: Path
):
    """GET /tasks and GET /stats omit disabled boards in All Boards view, but show them when selected explicitly."""
    active_slug = _create_board(api_client, "active-proj")
    paused_slug = _create_board(api_client, "paused-proj", auto_egm_enabled=True)

    _insert_task(test_db_path, "t-act-1", active_slug, "todo", "zf-builder")
    _insert_task(test_db_path, "t-pau-1", paused_slug, "todo", "zf-builder")

    api_client.patch(
        f"/api/plugins/zerofactory/boards/{paused_slug}",
        json={"enabled": False},
    )

    # All Boards hides paused board
    all_tasks = api_client.get("/api/plugins/zerofactory/tasks?board=all").json()[
        "tasks"
    ]
    assert {t["id"] for t in all_tasks} == {"t-act-1"}

    all_stats = api_client.get("/api/plugins/zerofactory/stats?board=all").json()
    assert all_stats["total"] == 1

    # Selecting paused board explicitly still shows its tasks & stats
    paused_tasks = api_client.get(
        f"/api/plugins/zerofactory/tasks?board={paused_slug}"
    ).json()["tasks"]
    assert {t["id"] for t in paused_tasks} == {"t-pau-1"}

    paused_stats = api_client.get(
        f"/api/plugins/zerofactory/stats?board={paused_slug}"
    ).json()
    assert paused_stats["total"] == 1

    # Creating a task on a disabled auto_egm board stays parked in human/triage
    c_res = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={"title": "Manual note while paused", "board_slug": paused_slug},
    )
    assert c_res.status_code == 200
    created_id = c_res.json()["id"]
    task_res = api_client.get(f"/api/plugins/zerofactory/tasks/{created_id}").json()[
        "task"
    ]
    assert task_res["status"] == "triage"
    assert task_res["assignee"] == "human"


def test_dispatcher_and_po_wake_gate_skip_disabled_board(
    api_client: TestClient, test_db_path: Path, monkeypatch
):
    """Dispatcher skips disabled boards in unblock & dispatch; PO wake-gate rejects disabled board and ignores its queued triage."""
    # Isolate the cross-process dispatch lock (same pattern as
    # tests/unit/dispatcher/test_egm_triage.py): a live dispatcher cycle
    # holding the real ~/.hermes lock would make run_dispatch_cycle return
    # {"skipped": True} — a dict without the "unblocked" key — mid-suite.
    monkeypatch.setenv(
        "ZEROFACTORY_LOCK_PATH", str(test_db_path.parent / "dispatcher.lock")
    )
    import dispatcher

    active_slug = _create_board(api_client, "disp-active")
    paused_slug = _create_board(api_client, "disp-paused")

    _insert_task(test_db_path, "t-done-parent", paused_slug, "done", "zf-builder")
    _insert_task(test_db_path, "t-blocked-child", paused_slug, "blocked", "zf-builder")
    _insert_task(test_db_path, "t-todo-paused", paused_slug, "todo", "zf-builder")
    _insert_task(
        test_db_path,
        "t-triage-paused",
        paused_slug,
        "triage",
        "zf-orchestrator",
        priority="P1",
    )
    with sqlite3.connect(str(test_db_path)) as conn:
        conn.execute(
            "INSERT INTO task_links (parent_id, child_id, link_type, created_at) VALUES ('t-done-parent', 't-blocked-child', 'blocks', ?)",
            (int(time.time()),),
        )
        conn.commit()

    api_client.patch(
        f"/api/plugins/zerofactory/boards/{paused_slug}",
        json={"enabled": False},
    )

    with (
        patch.object(dispatcher, "spawn_agent_worker") as mock_spawn,
        patch.object(dispatcher, "spawn_board_scanner") as mock_scan,
        patch.object(dispatcher, "spawn_board_po_ideation") as mock_po,
    ):
        cycle = dispatcher.run_dispatch_cycle(db_path=test_db_path)
        assert cycle["ok"] is True
        assert cycle["unblocked"] == 0
        assert cycle["dispatched"] == 0
        mock_spawn.assert_not_called()
        mock_scan.assert_not_called()
        mock_po.assert_not_called()

    # PO wake-gate checks
    from dispatcher.scanner import evaluate_po_wake_gate

    now = int(time.time())
    with sqlite3.connect(str(test_db_path)) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        # Enable PO ideation for active board
        cur.execute(
            "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, 'true', ?)",
            (f"cron_enabled_zero-factory-po-ideation-{active_slug}", now),
        )
        conn.commit()

        ok_paused, reason_paused = evaluate_po_wake_gate(
            cur, paused_slug, now, manual=True
        )
        assert ok_paused is False
        assert reason_paused == "board_disabled"

        # Queued P1 triage on paused_slug must NOT starve active_slug
        ok_active, reason_active = evaluate_po_wake_gate(
            cur, active_slug, now, manual=False
        )
        assert ok_active is True, f"Unexpected suppression: {reason_active}"


def test_cron_and_openwiki_gate_reject_disabled_board(
    api_client: TestClient, tmp_path: Path
):
    """Cron jobs hide disabled boards and return HTTP 409 on manual trigger; OpenWiki gate skips disabled boards."""
    slug = _create_board(api_client, "cron-paused")
    api_client.patch(
        f"/api/plugins/zerofactory/boards/{slug}",
        json={"enabled": False},
    )

    jobs = api_client.get("/api/plugins/zerofactory/cron").json()["jobs"]
    board_jobs = [j for j in jobs if j.get("workdir") == slug]
    assert board_jobs == []

    for job_id in (
        f"zero-factory-improvement-scanner-{slug}",
        f"zero-factory-po-ideation-{slug}",
        f"zero-factory-openwiki-update-{slug}",
        f"zero-factory-memory-reflect-{slug}",
        f"zero-factory-session-analytics-{slug}",
    ):
        r = api_client.post(f"/api/plugins/zerofactory/cron/{job_id}/run")
        assert r.status_code == 409, f"{job_id}: {r.status_code} {r.text}"

    # OpenWiki gate skips immediately
    from scripts.zf_openwiki_gate import check_openwiki_gate

    wake, reason = check_openwiki_gate(
        tmp_path, board_slug=slug, auto_create_task=False
    )
    assert wake is False
    assert "disabled" in reason.lower()

    # Re-enabling the board restores its cron jobs in GET /cron
    api_client.patch(
        f"/api/plugins/zerofactory/boards/{slug}",
        json={"enabled": True},
    )
    restored_jobs = api_client.get("/api/plugins/zerofactory/cron").json()["jobs"]
    assert len([j for j in restored_jobs if j.get("workdir") == slug]) == 5


def test_cli_board_disable_enable_and_list(api_client: TestClient, capsys):
    """CLI `board disable`, `board enable`, and `board list` work end-to-end."""
    import argparse
    import importlib.util

    init_path = Path(__file__).resolve().parents[2] / "__init__.py"
    spec = importlib.util.spec_from_file_location("zf_cli_mod", str(init_path))
    assert spec and spec.loader
    zf_cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(zf_cli)

    parser = argparse.ArgumentParser()
    handler_ref: list = []

    class _MockCtx:
        def register_cli_command(self, name, help, setup_fn, handler_fn):
            setup_fn(parser)
            handler_ref.append(handler_fn)

    zf_cli.register(_MockCtx())
    assert handler_ref, "CLI handler must be registered"
    cli_handler = handler_ref[0]

    slug = _create_board(api_client, "cli-pause")

    cli_handler(parser.parse_args(["board", "disable", slug]))
    out = capsys.readouterr().out
    assert f"Disabled board '{slug}'" in out

    cli_handler(parser.parse_args(["board", "list"]))
    list_out = capsys.readouterr().out
    assert slug in list_out
    assert "paused" in list_out

    cli_handler(parser.parse_args(["board", "enable", slug]))
    en_out = capsys.readouterr().out
    assert f"Enabled board '{slug}'" in en_out

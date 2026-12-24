"""Unit tests for dashboard/routes/cron.py endpoints."""

import pytest
from fastapi.testclient import TestClient

import dashboard.routes.cron as cron_mod


class _FakeProc:
    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = ""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


@pytest.fixture(autouse=True)
def _hermes_cron_cli(monkeypatch):
    """Module-wide hermetic fake for the Hermes cron subprocess boundary.

    N10: the default probe returns a well-formed EMPTY-STORE success (the
    literal 'No scheduled jobs in profile' marker), so test_cron_sync's
    `ok is True` / `synced >= 1` assertions hold against the real sync engine.
    R3-Major3: ensure_script_files is patched too, so no test can copy repo
    scripts into the real ~/.hermes profile dirs.
    """
    state = {"creates": []}

    def fake_run(args, timeout=30):
        if args[:2] == ["cron", "list"]:
            return _FakeProc(
                0,
                "No scheduled jobs in profile 'zf-orchestrator'.\n"
                "Create one with 'hermes cron create ...' or the /cron command in chat.\n",
            )
        if args[:2] == ["cron", "create"]:
            state["creates"].append(args)
            jid = f"fakejob{len(state['creates']):04d}"
            return _FakeProc(
                0,
                f"Created job: {jid}\n  Name: {args[args.index('--name') + 1]}\n",
            )
        return _FakeProc(0, "ok")

    monkeypatch.setattr(cron_mod, "_run_hermes_cron", fake_run)
    monkeypatch.setattr(cron_mod, "ensure_script_files", lambda *a, **k: {"copied": []})
    return state


def test_get_cron_jobs(api_client: TestClient, default_board: str):
    """Verify listing cron jobs returns core watchdog and board scanners."""
    res = api_client.get("/api/plugins/zerofactory/cron")
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["scheduler_enabled"] is True
    jobs = data["jobs"]
    assert len(jobs) >= 2

    # Check for core watchdog
    watchdog = next(
        (j for j in jobs if j["id"] == "zero-factory-task-queue-check"), None
    )
    assert watchdog is not None
    assert watchdog["category"] == "core"

    # Check for board scanner
    scanner = next(
        (
            j
            for j in jobs
            if j["id"] == f"zero-factory-improvement-scanner-{default_board}"
        ),
        None,
    )
    assert scanner is not None
    assert scanner["name"] == f"{default_board}: Improvement Scanner"
    assert scanner["category"] == "scanner"
    assert scanner["scan_on_idle"] is False
    assert scanner["enabled"] is False

    # Check for board OpenWiki sync
    openwiki = next(
        (j for j in jobs if j["id"] == f"zero-factory-openwiki-update-{default_board}"),
        None,
    )
    assert openwiki is not None
    assert openwiki["name"] == f"{default_board}: OpenWiki Sync"
    assert openwiki["category"] == "openwiki"


def test_toggle_scheduler(api_client: TestClient):
    """Verify toggling scheduler."""
    res = api_client.post(
        "/api/plugins/zerofactory/cron/scheduler/toggle",
        json={"enabled": False},
    )
    assert res.status_code == 200
    assert res.json()["scheduler_enabled"] is False

    res2 = api_client.post(
        "/api/plugins/zerofactory/cron/scheduler/toggle",
        json={"enabled": True},
    )
    assert res2.status_code == 200
    assert res2.json()["scheduler_enabled"] is True


def test_cron_sync(api_client: TestClient):
    """Verify syncing cron jobs."""
    res = api_client.post("/api/plugins/zerofactory/cron/sync")
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["synced"] >= 1


def test_cron_job_update_and_reset(api_client: TestClient, default_board: str):
    """Verify updating and resetting a board scanner job."""
    job_id = f"zero-factory-improvement-scanner-{default_board}"

    # Update cooldown and max todo
    res = api_client.put(
        f"/api/plugins/zerofactory/cron/{job_id}",
        json={
            "idle_scan_cooldown_minutes": 30,
            "idle_scan_max_todo": 5,
            "scan_on_idle": False,
        },
    )
    assert res.status_code == 200
    assert res.json()["ok"] is True

    # Toggle job
    res_toggle = api_client.post(
        f"/api/plugins/zerofactory/cron/{job_id}/toggle",
        json={"enabled": True},
    )
    assert res_toggle.status_code == 200
    assert res_toggle.json()["enabled"] is True

    # Reset job
    res_reset = api_client.post(f"/api/plugins/zerofactory/cron/{job_id}/reset")
    assert res_reset.status_code == 200
    assert res_reset.json()["ok"] is True


def test_cron_run_job(api_client: TestClient, default_board: str):
    """Verify triggering an immediate run of a cron job."""
    res = api_client.post(
        "/api/plugins/zerofactory/cron/zero-factory-task-queue-check/run"
    )
    assert res.status_code == 200
    assert res.json()["ok"] is True

    # Unknown job
    res_unknown = api_client.post("/api/plugins/zerofactory/cron/unknown-job-id/run")
    assert res_unknown.status_code == 400


def test_cron_job_pause_persists_status(api_client: TestClient, default_board: str):
    """Verify pausing a job updates its enabled flag and paused state in GET /cron."""
    job_id = f"zero-factory-improvement-scanner-{default_board}"

    # Pause job
    res_pause = api_client.post(
        f"/api/plugins/zerofactory/cron/{job_id}/toggle",
        json={"enabled": False},
    )
    assert res_pause.status_code == 200
    assert res_pause.json()["enabled"] is False

    # Check GET /cron reflects paused state
    res = api_client.get("/api/plugins/zerofactory/cron")
    assert res.status_code == 200
    jobs = res.json()["jobs"]
    scanner = next((j for j in jobs if j["id"] == job_id), None)
    assert scanner is not None
    assert scanner["enabled"] is False
    assert scanner["state"] == "paused"

    # Resume job
    res_resume = api_client.post(
        f"/api/plugins/zerofactory/cron/{job_id}/toggle",
        json={"enabled": True},
    )
    assert res_resume.status_code == 200
    assert res_resume.json()["enabled"] is True

    # Check GET /cron reflects active state
    res2 = api_client.get("/api/plugins/zerofactory/cron")
    scanner2 = next((j for j in res2.json()["jobs"] if j["id"] == job_id), None)
    assert scanner2 is not None
    assert scanner2["enabled"] is True
    assert scanner2["state"] == "active"


def test_po_ideation_cron_list_update_run_toggle_and_reset(
    api_client: TestClient, default_board: str, monkeypatch
):
    """PO ideation cron job supports list with ISO last_run_at & suppression_reason, update (6-168h), manual run, toggle-off kill, and reset."""
    import sqlite3
    from unittest.mock import MagicMock
    from dashboard.db import get_db_path
    import dashboard.routes.cron as cron_mod

    job_id = f"zero-factory-po-ideation-{default_board}"

    # 1. Listed by default as disabled with category po_ideation and live suppression_reason
    res = api_client.get("/api/plugins/zerofactory/cron")
    assert res.status_code == 200
    po_job = next((j for j in res.json()["jobs"] if j["id"] == job_id), None)
    assert po_job is not None
    assert po_job["category"] == "po_ideation"
    assert po_job["enabled"] is False
    assert po_job["po_ideation_interval_hours"] == 24
    assert po_job["suppression_reason"] == "disabled"

    # 2. Update interval validates 6-168h and persists
    bad_low = api_client.put(
        f"/api/plugins/zerofactory/cron/{job_id}",
        json={"po_ideation_interval_hours": 2},
    )
    assert bad_low.status_code == 422

    ok_upd = api_client.put(
        f"/api/plugins/zerofactory/cron/{job_id}",
        json={"po_ideation_interval_hours": 12, "enabled": True},
    )
    assert ok_upd.status_code == 200

    # Persist a Unix timestamp in settings KV and verify GET /cron serializes ISO-8601 UTC
    with sqlite3.connect(str(get_db_path())) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO settings VALUES (?, ?, ?)",
            (f"po_ideation_last_run_at_{default_board}", "1700000000", 1700000000),
        )
        conn.execute(
            "INSERT OR REPLACE INTO settings VALUES (?, ?, ?)",
            (f"po_ideation_last_status_{default_board}", "no_proposal", 1700000000),
        )
        conn.commit()

    res_after = api_client.get("/api/plugins/zerofactory/cron")
    po_after = next((j for j in res_after.json()["jobs"] if j["id"] == job_id), None)
    assert po_after["enabled"] is True
    assert po_after["po_ideation_interval_hours"] == 12
    assert po_after["last_status"] == "no_proposal"
    assert po_after["last_run_at"].startswith("2023-11-14T") and po_after[
        "last_run_at"
    ].endswith(("Z", "+00:00"))

    # 3. Manual run invokes spawn_board_po_ideation(manual=True) when eligible
    spawn_mock = MagicMock(return_value=77111)
    monkeypatch.setattr(cron_mod, "spawn_board_po_ideation", spawn_mock)
    run_ok = api_client.post(f"/api/plugins/zerofactory/cron/{job_id}/run")
    assert run_ok.status_code == 200
    assert run_ok.json()["ok"] is True
    assert run_ok.json()["pid"] == 77111
    spawn_mock.assert_called_once_with(default_board, manual=True)

    # 4. Manual run returns exact skip reason when an unapproved PO proposal exists
    t_res = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "title": "Existing PO Proposal",
            "board_slug": default_board,
            "status": "triage",
            "assignee": "human",
            "metadata": {"source": "po_ideation"},
        },
    )
    assert t_res.status_code == 200
    po_tid = t_res.json()["id"]
    run_suppressed = api_client.post(f"/api/plugins/zerofactory/cron/{job_id}/run")
    assert run_suppressed.status_code == 200
    assert run_suppressed.json()["skipped"] is True
    assert f"pending_proposal_exists:{po_tid}" in run_suppressed.json()["message"]

    # 5. Toggle off kills active PO worker for board
    kill_mock = MagicMock(return_value=True)
    monkeypatch.setattr(cron_mod, "kill_board_po_ideation", kill_mock)
    tog_off = api_client.post(
        f"/api/plugins/zerofactory/cron/{job_id}/toggle",
        json={"enabled": False},
    )
    assert tog_off.status_code == 200
    assert tog_off.json()["enabled"] is False
    kill_mock.assert_called_once_with(default_board)

    # 6. Reset restores default interval (24h), disabled state, and clears status/error
    rst = api_client.post(f"/api/plugins/zerofactory/cron/{job_id}/reset")
    assert rst.status_code == 200
    po_reset = next(
        (
            j
            for j in api_client.get("/api/plugins/zerofactory/cron").json()["jobs"]
            if j["id"] == job_id
        ),
        None,
    )
    assert po_reset["enabled"] is False
    assert po_reset["po_ideation_interval_hours"] == 24
    assert po_reset["last_status"] == "idle"


def test_cron_list_exposes_openwiki_and_scanner_status(api_client, test_db_path):
    """GET /cron surfaces live OpenWiki task status (idle/queued/running/synced/failed) and scanner status fields."""
    import json
    import sqlite3

    # Seed a board directly in SQLite
    with sqlite3.connect(str(test_db_path)) as conn:
        conn.execute(
            "INSERT INTO boards (slug, description, created_at, updated_at) VALUES ('ow-status-board', 'OpenWiki status board', 1700000000, 1700000000)"
        )
        conn.commit()

    def _get_job(job_id: str):
        jobs = api_client.get("/api/plugins/zerofactory/cron").json()["jobs"]
        return next((j for j in jobs if j["id"] == job_id), None)

    ow_id = "zero-factory-openwiki-update-ow-status-board"
    sc_id = "zero-factory-improvement-scanner-ow-status-board"

    # 1. No OpenWiki task yet -> idle
    ow_idle = _get_job(ow_id)
    assert ow_idle is not None
    assert ow_idle["last_status"] == "idle"
    assert ow_idle["last_run_at"] is None

    # 2. Queued OpenWiki task -> queued + active_task suppression_reason
    with sqlite3.connect(str(test_db_path)) as conn:
        conn.execute(
            "INSERT INTO tasks (id, board_slug, title, status, assignee, priority, metadata, created_at, updated_at) "
            "VALUES ('ow-t1', 'ow-status-board', 'docs(openwiki): sync architecture docs', 'todo', 'zf-builder', 'P2', ?, 1700000100, 1700000100)",
            (json.dumps({"source": "openwiki_sync", "docs_only": True}),),
        )
        conn.commit()
    ow_queued = _get_job(ow_id)
    assert ow_queued["last_status"] == "queued"
    assert ow_queued["status"] == "queued"
    assert ow_queued["suppression_reason"] == "active_task:ow-t1:todo"
    assert ow_queued["last_run_at"] is not None

    # 3. Running -> running
    with sqlite3.connect(str(test_db_path)) as conn:
        conn.execute(
            "UPDATE tasks SET status = 'running', updated_at = 1700000200 WHERE id = 'ow-t1'"
        )
        conn.commit()
    ow_running = _get_job(ow_id)
    assert ow_running["last_status"] == "running"
    assert ow_running["state"] == "running"

    # 4. Blocked -> failed + blocked_reason in last_error
    with sqlite3.connect(str(test_db_path)) as conn:
        conn.execute(
            "UPDATE tasks SET status = 'blocked', metadata = ?, updated_at = 1700000300 WHERE id = 'ow-t1'",
            (
                json.dumps(
                    {"source": "openwiki_sync", "blocked_reason": "precommit-failed"}
                ),
            ),
        )
        conn.commit()
    ow_failed = _get_job(ow_id)
    assert ow_failed["last_status"] == "failed"
    assert ow_failed["last_error"] == "precommit-failed"

    # 5. Done -> synced
    with sqlite3.connect(str(test_db_path)) as conn:
        conn.execute(
            "UPDATE tasks SET status = 'done', updated_at = 1700000400 WHERE id = 'ow-t1'"
        )
        conn.commit()
    ow_synced = _get_job(ow_id)
    assert ow_synced["last_status"] == "synced"
    assert ow_synced["last_error"] is None

    # 6. Scanner exposes durable last_status, last_error, noop_streak, and suppression_reason
    with sqlite3.connect(str(test_db_path)) as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, 1700000500)",
            [
                ("idle_scan_last_status_ow-status-board", "no_finding"),
                ("idle_scan_noop_streak_ow-status-board", "2"),
            ],
        )
        conn.commit()
    sc_job = _get_job(sc_id)
    assert sc_job["last_status"] == "no_finding"
    assert sc_job["noop_streak"] == 2
    assert sc_job["suppression_reason"] == "disabled"


def test_cron_list_and_sync_exclude_disabled_boards(api_client, test_db_path):
    """GET /cron and POST /cron/sync omit per-board jobs for disabled boards."""
    import sqlite3

    with sqlite3.connect(str(test_db_path)) as conn:
        conn.execute(
            "INSERT INTO boards (slug, description, enabled, created_at, updated_at) "
            "VALUES ('active-cron-board', 'Active board', 1, 1700000000, 1700000000)"
        )
        conn.execute(
            "INSERT INTO boards (slug, description, enabled, created_at, updated_at) "
            "VALUES ('disabled-cron-board', 'Disabled board', 0, 1700000000, 1700000000)"
        )
        conn.commit()

    res = api_client.get("/api/plugins/zerofactory/cron")
    assert res.status_code == 200
    jobs = res.json()["jobs"]
    workdirs = {j.get("workdir") for j in jobs}
    assert "active-cron-board" in workdirs
    assert "disabled-cron-board" not in workdirs

    sync_res = api_client.post("/api/plugins/zerofactory/cron/sync")
    assert sync_res.status_code == 200
    body = sync_res.json()
    # POST /cron/sync registers executor-less cron FAMILIES (daily-stats) into
    # the Hermes cron store; per-board families (scanner, po-ideation,
    # auto-reflect, openwiki-update) run in-process in the dispatcher loop.
    assert body["ok"] is True
    assert {
        "created",
        "skipped",
        "failed",
        "stale",
        "adopted",
        "removed",
        "abandoned",
        "synced",
        "profile",
    } <= set(body)
    blob = str(body)
    assert "zero-factory-daily-stats" in blob
    assert "disabled-cron-board" not in blob


def test_scanner_last_run_at_is_iso_string(api_client, test_db_path, default_board):
    """Scanner last_run_at is serialized as ISO-8601 UTC (not raw epoch seconds)."""
    import sqlite3

    with sqlite3.connect(str(test_db_path)) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
            (f"idle_scan_last_run_at_{default_board}", "1700000000", 1700000000),
        )
        conn.commit()

    res = api_client.get("/api/plugins/zerofactory/cron")
    assert res.status_code == 200
    jobs = res.json()["jobs"]
    scanner = next(
        j
        for j in jobs
        if j["id"] == f"zero-factory-improvement-scanner-{default_board}"
    )
    assert isinstance(scanner["last_run_at"], str)
    assert scanner["last_run_at"].startswith("2023-11-14T")
    assert scanner["last_run_at"].endswith("+00:00")


@pytest.mark.parametrize("source", ["idle_scanner", "openwiki_sync"])
def test_openwiki_and_scanner_tasks_bypass_triage_and_spec_approval(
    api_client, test_db_path, default_board, source
):
    """OpenWiki sync and improvement scanner tasks go straight to Todo (zf-builder), even with Auto EGM enabled."""
    import json
    import sqlite3

    with sqlite3.connect(str(test_db_path)) as conn:
        conn.execute(
            "UPDATE boards SET auto_egm_enabled = 1 WHERE slug = ?", (default_board,)
        )
        conn.commit()

    res = api_client.post(
        "/api/plugins/zerofactory/tasks",
        json={
            "board_slug": default_board,
            "title": f"Automated {source} task",
            "status": "triage",
            "assignee": "human",
            "metadata": {"source": source},
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert not body.get("auto_egm_routed")

    task_id = body["id"]
    with sqlite3.connect(str(test_db_path)) as conn:
        row = conn.execute(
            "SELECT status, assignee, metadata FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
    assert row is not None
    assert row[0] == "todo"
    assert row[1] == "zf-builder"
    meta = json.loads(row[2] or "{}")
    assert not meta.get("auto_egm")
    assert not meta.get("egm")


def test_core_watchdog_and_daily_stats_durable_status_and_manual_run(
    api_client: TestClient, default_board: str
):
    """Core watchdog & daily-stats jobs report real schedules, execute on Run Now, persist ISO last_run_at, and reset cleanly."""
    # Watchdog reports actual 30s cadence and persists durable last_run_at after Run Now
    run_wq = api_client.post(
        "/api/plugins/zerofactory/cron/zero-factory-task-queue-check/run"
    )
    assert run_wq.status_code == 200
    assert run_wq.json()["ok"] is True
    assert "Dispatch cycle complete" in run_wq.json()["message"]

    jobs = api_client.get("/api/plugins/zerofactory/cron").json()["jobs"]
    wq = next(j for j in jobs if j["id"] == "zero-factory-task-queue-check")
    assert wq["schedule_display"] == "Every 30s"
    assert wq["last_status"] == "ok"
    assert isinstance(wq["last_run_at"], str) and wq["last_run_at"].endswith("+00:00")
    assert wq["suppression_reason"] is None

    # Pausing watchdog surfaces disabled suppression reason; reset restores defaults
    api_client.post(
        "/api/plugins/zerofactory/cron/zero-factory-task-queue-check/toggle",
        json={"enabled": False},
    )
    wq_paused = next(
        j
        for j in api_client.get("/api/plugins/zerofactory/cron").json()["jobs"]
        if j["id"] == "zero-factory-task-queue-check"
    )
    assert wq_paused["enabled"] is False
    assert wq_paused["suppression_reason"] == "disabled"

    api_client.post("/api/plugins/zerofactory/cron/zero-factory-task-queue-check/reset")
    wq_reset = next(
        j
        for j in api_client.get("/api/plugins/zerofactory/cron").json()["jobs"]
        if j["id"] == "zero-factory-task-queue-check"
    )
    assert wq_reset["enabled"] is True
    assert wq_reset["last_run_at"] is None
    assert wq_reset["last_status"] == "idle"

    # Daily stats actually computes metrics on Run Now and records durable state
    run_ds = api_client.post(
        "/api/plugins/zerofactory/cron/zero-factory-daily-stats/run"
    )
    assert run_ds.status_code == 200
    ds_body = run_ds.json()
    assert ds_body["ok"] is True
    assert "Daily stats computed:" in ds_body["message"]
    assert ds_body["stats"]["active_boards"] >= 1

    ds = next(
        j
        for j in api_client.get("/api/plugins/zerofactory/cron").json()["jobs"]
        if j["id"] == "zero-factory-daily-stats"
    )
    assert ds["last_status"] == "ok"
    assert isinstance(ds["last_run_at"], str) and ds["last_run_at"].endswith("+00:00")
    assert ds["suppression_reason"] == "cooldown"


def test_scanner_manual_run_bypasses_scan_on_idle_and_reports_skip_reason(
    api_client: TestClient, default_board: str, monkeypatch
):
    """Manual Run Now on improvement scanner passes manual=True even when scan_on_idle=False and reports exact skip reasons."""
    from unittest.mock import MagicMock

    job_id = f"zero-factory-improvement-scanner-{default_board}"
    spawn_mock = MagicMock(return_value=88123)
    monkeypatch.setattr(cron_mod, "spawn_board_scanner", spawn_mock)
    monkeypatch.setattr(cron_mod, "get_active_scanner_pids", lambda: {})
    monkeypatch.setattr(cron_mod, "get_active_po_ideation_pids", lambda: {})

    res = api_client.post(f"/api/plugins/zerofactory/cron/{job_id}/run")
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["pid"] == 88123
    assert spawn_mock.call_count == 1
    assert spawn_mock.call_args.kwargs.get("manual") is True

    # When another scanner is already active, returns skipped=True with exact suppression_reason
    monkeypatch.setattr(
        cron_mod, "get_active_scanner_pids", lambda: {"other-board": 99999}
    )
    res_skip = api_client.post(f"/api/plugins/zerofactory/cron/{job_id}/run")
    assert res_skip.status_code == 200
    skip_body = res_skip.json()
    assert skip_body["ok"] is True
    assert skip_body["skipped"] is True
    assert skip_body["suppression_reason"] == "scanner_active"


def test_all_crons_report_global_cron_paused_and_scanner_honors_board_mcr(
    api_client: TestClient, test_db_path, default_board: str
):
    """Scanner uses board max_concurrent_running (not hardcoded 1) and all scheduled crons surface global_cron_paused."""
    import sqlite3

    with sqlite3.connect(str(test_db_path)) as conn:
        conn.execute(
            "UPDATE boards SET max_concurrent_running = 2 WHERE slug = ?",
            (default_board,),
        )
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, 'true', 1700000000)",
            (f"cron_enabled_zero-factory-improvement-scanner-{default_board}",),
        )
        conn.execute(
            "INSERT INTO tasks (id, board_slug, title, status, assignee, priority, created_at, updated_at) "
            "VALUES ('mcr-run-1', ?, 'Active task', 'running', 'zf-builder', 'P2', 1700000000, 1700000000)",
            (default_board,),
        )
        conn.commit()

    jobs = api_client.get("/api/plugins/zerofactory/cron").json()["jobs"]
    sc = next(
        j
        for j in jobs
        if j["id"] == f"zero-factory-improvement-scanner-{default_board}"
    )
    assert sc["suppression_reason"] != "board_busy"

    # Pausing master scheduler surfaces global_cron_paused across every scheduled cron family
    api_client.post(
        "/api/plugins/zerofactory/cron/scheduler/toggle",
        json={"enabled": False},
    )
    jobs_paused = api_client.get("/api/plugins/zerofactory/cron").json()["jobs"]
    by_id = {j["id"]: j for j in jobs_paused}
    for jid in (
        "zero-factory-daily-stats",
        f"zero-factory-improvement-scanner-{default_board}",
        f"zero-factory-po-ideation-{default_board}",
        f"zero-factory-openwiki-update-{default_board}",
        f"zero-factory-memory-reflect-{default_board}",
    ):
        assert by_id[jid]["suppression_reason"] == "global_cron_paused", jid

    # Re-enable scheduler for hygiene
    api_client.post(
        "/api/plugins/zerofactory/cron/scheduler/toggle",
        json={"enabled": True},
    )


def test_openwiki_and_memory_reflect_update_and_reset_cooldown(
    api_client: TestClient, default_board: str
):
    """OpenWiki and Memory Reflect persist custom cooldown intervals on PUT and restore 24h defaults on reset."""
    for jid in (
        f"zero-factory-openwiki-update-{default_board}",
        f"zero-factory-memory-reflect-{default_board}",
    ):
        upd = api_client.put(
            f"/api/plugins/zerofactory/cron/{jid}",
            json={"minutes": 360},
        )
        assert upd.status_code == 200
        job = next(
            j
            for j in api_client.get("/api/plugins/zerofactory/cron").json()["jobs"]
            if j["id"] == jid
        )
        assert job["schedule"]["kind"] == "interval"
        assert job["schedule"]["hours"] == 6
        assert job["schedule"]["minutes"] == 360

        rst = api_client.post(f"/api/plugins/zerofactory/cron/{jid}/reset")
        assert rst.status_code == 200
        job_after = next(
            j
            for j in api_client.get("/api/plugins/zerofactory/cron").json()["jobs"]
            if j["id"] == jid
        )
        assert job_after["schedule"]["hours"] == 24

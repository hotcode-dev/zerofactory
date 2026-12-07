"""Unit tests for dashboard/routes/cron.py endpoints."""

from fastapi.testclient import TestClient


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

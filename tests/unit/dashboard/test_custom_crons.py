"""Unit & API tests for Zero Factory SQLite-backed custom crons, CLI CRUD, and analytics digest."""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import dashboard.custom_cron_service as ccs


def test_cron_expr_validation_and_local_matching():
    """Verify 5-field cron expression parsing, shorthands, validation errors, and local matching."""
    assert ccs.validate_cron_expr("@daily") == "0 0 * * *"
    assert ccs.validate_cron_expr("  0   9 * * 1-5 ") == "0 9 * * 1-5"
    assert (
        ccs.validate_cron_expr("*/15 8-18 * jan,jun mon-fri")
        == "*/15 8-18 * jan,jun mon-fri"
    )

    for bad in (
        "",
        "* * *",
        "60 * * * *",
        "* 24 * * *",
        "* * 0 * *",
        "*/0 * * * *",
        "abc * * * *",
    ):
        with pytest.raises(ValueError):
            ccs.validate_cron_expr(bad)

    # Local timestamp: 2026-06-15 09:30 is a Monday (cron DOW = 1)
    dt = datetime(2026, 6, 15, 9, 30, 12)
    ts = int(dt.timestamp())
    assert ccs.cron_expr_matches_local_time("30 9 * * 1", ts) is True
    assert ccs.cron_expr_matches_local_time("30 9 * * mon-fri", ts) is True
    assert ccs.cron_expr_matches_local_time("31 9 * * 1", ts) is False
    assert ccs.cron_expr_matches_local_time("30 9 * * 0", ts) is False
    # Sunday supports both 0 and 7
    sun_ts = int(datetime(2026, 6, 14, 10, 0, 0).timestamp())
    assert ccs.cron_expr_matches_local_time("0 10 * * 0", sun_ts) is True
    assert ccs.cron_expr_matches_local_time("0 10 * * 7", sun_ts) is True


def test_custom_cron_id_normalization():
    """Verify custom-* ID prefixing and rejection of built-in zero-factory-* prefix."""
    assert (
        ccs.normalize_custom_cron_id(None, "Dep Drift Check!")
        == "custom-dep-drift-check"
    )
    assert ccs.normalize_custom_cron_id("my_job", "Ignored") == "custom-my-job"
    assert ccs.normalize_custom_cron_id("custom-already", "X") == "custom-already"
    with pytest.raises(ValueError, match="reserved"):
        ccs.normalize_custom_cron_id("zero-factory-hack", "X")
    with pytest.raises(ValueError):
        ccs.normalize_custom_cron_id("!!!", "   ")


def test_custom_cron_api_crud_and_board_lifecycle(
    api_client: TestClient, default_board: str
):
    """Verify full REST CRUD for global and board custom crons plus board disable/delete cleanup."""
    # Create board-scoped script cron
    res = api_client.post(
        "/api/plugins/zerofactory/cron/custom",
        json={
            "name": "Check Workspace Hygiene",
            "description": "Checks temp files",
            "board_slug": default_board,
            "kind": "script",
            "schedule_kind": "interval",
            "interval_minutes": 30,
            "script": "echo ok",
            "created_by": "session_analytics",
        },
    )
    assert res.status_code == 200, res.text
    job = res.json()["job"]
    jid = job["id"]
    assert jid == "custom-check-workspace-hygiene"
    assert job["category"] == "custom"
    assert job["is_custom"] is True
    assert job["board_slug"] == default_board
    assert job["created_by"] == "session_analytics"
    assert job["schedule_display"] == "Every 30m (0 tokens)"

    # Create global cron-expression job
    res_g = api_client.post(
        "/api/plugins/zerofactory/cron/custom",
        json={
            "name": "Daily Global Check",
            "kind": "both",
            "schedule_kind": "cron",
            "cron_expr": "0 9 * * 1-5",
            "script": "echo check",
            "prompt": "Summarize {{script_output}}",
        },
    )
    assert res_g.status_code == 200, res_g.text
    gid = res_g.json()["job"]["id"]
    assert res_g.json()["job"]["board_slug"] is None
    assert "0 9 * * 1-5" in res_g.json()["job"]["schedule_display"]

    # Unified GET /cron includes both
    list_res = api_client.get("/api/plugins/zerofactory/cron")
    assert list_res.status_code == 200
    all_ids = {j["id"] for j in list_res.json()["jobs"]}
    assert jid in all_ids
    assert gid in all_ids

    # GET single custom cron
    get_res = api_client.get(f"/api/plugins/zerofactory/cron/custom/{jid}")
    assert get_res.status_code == 200
    assert get_res.json()["job"]["id"] == jid

    # Update via unified PUT /cron/{id}
    upd_res = api_client.put(
        f"/api/plugins/zerofactory/cron/{jid}",
        json={"interval_minutes": 120, "description": "Updated desc"},
    )
    assert upd_res.status_code == 200
    assert upd_res.json()["job"]["schedule_display"] == "Every 2h (0 tokens)"
    assert upd_res.json()["job"]["description"] == "Updated desc"

    # Toggle pause & resume
    t_off = api_client.post(
        f"/api/plugins/zerofactory/cron/{jid}/toggle", json={"enabled": False}
    )
    assert t_off.status_code == 200
    assert t_off.json()["enabled"] is False

    t_on = api_client.post(
        f"/api/plugins/zerofactory/cron/{jid}/toggle", json={"enabled": True}
    )
    assert t_on.status_code == 200
    assert t_on.json()["enabled"] is True

    # Refuses deleting a built-in job
    del_builtin = api_client.delete(
        "/api/plugins/zerofactory/cron/zero-factory-task-queue-check"
    )
    assert del_builtin.status_code == 400

    # Disabling board hides board custom cron and blocks manual run with 409
    dis_res = api_client.patch(
        f"/api/plugins/zerofactory/boards/{default_board}",
        json={"enabled": False},
    )
    assert dis_res.status_code == 200
    list_after_disable = api_client.get("/api/plugins/zerofactory/cron").json()["jobs"]
    ids_after_disable = {j["id"] for j in list_after_disable}
    assert jid not in ids_after_disable
    assert gid in ids_after_disable

    run_disabled = api_client.post(f"/api/plugins/zerofactory/cron/{jid}/run")
    assert run_disabled.status_code == 409

    # Deleting global custom cron works cleanly
    del_g = api_client.delete(f"/api/plugins/zerofactory/cron/custom/{gid}")
    assert del_g.status_code == 200
    assert del_g.json()["deleted"] is True

    # Deleting board deletes its board-scoped custom cron
    del_board = api_client.delete(f"/api/plugins/zerofactory/boards/{default_board}")
    assert del_board.status_code == 200
    assert ccs.get_custom_cron(jid) is None


def test_custom_cron_execution_script_and_both_wake_gate(
    api_client: TestClient,
    default_board: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    """Verify script execution, both-mode exit-code wake-gate contract, and run log retrieval."""
    # 1. Script-only success (verifies injected env vars)
    job_ok = ccs.create_custom_cron(
        {
            "name": "Env Echo",
            "board_slug": default_board,
            "kind": "script",
            "schedule_kind": "interval",
            "interval_minutes": 15,
            "script": 'echo "id=$ZF_CRON_ID board=$ZF_BOARD_SLUG"',
            "workdir": str(tmp_path),
        }
    )
    res_ok = ccs.trigger_custom_cron(job_ok["id"], manual=True, wait=True)
    assert res_ok["ok"] is True
    assert res_ok["status"] == "ok"
    assert f"id={job_ok['id']} board={default_board}" in res_ok["last_output"]

    # Runs history endpoint includes this run
    runs_res = api_client.get(f"/api/plugins/zerofactory/cron/{job_ok['id']}/runs")
    assert runs_res.status_code == 200
    runs_payload = runs_res.json()
    assert runs_payload["count"] >= 1
    assert runs_payload["runs"][0]["status"] == "ok"
    assert f"id={job_ok['id']}" in runs_payload["log_tail"]

    # 2. Script-only failure
    job_fail = ccs.create_custom_cron(
        {
            "name": "Failing Script",
            "kind": "script",
            "schedule_kind": "interval",
            "interval_minutes": 15,
            "script": "echo boom >&2; exit 2",
            "workdir": str(tmp_path),
        }
    )
    res_fail = ccs.trigger_custom_cron(job_fail["id"], manual=True, wait=True)
    assert res_fail["status"] == "failed"
    assert "boom" in (res_fail["last_error"] or "")

    # 3. Both mode: spy on _run_llm_phase
    llm_calls: list[dict] = []

    def _fake_llm_phase(job, *, workdir, prompt, log_path, db_path=None):
        llm_calls.append({"id": job["id"], "prompt": prompt, "workdir": workdir})
        return 0, "LLM handled it", False

    monkeypatch.setattr(ccs, "_run_llm_phase", _fake_llm_phase)

    # 3a. Exit 0 + empty stdout -> skipped cleanly, 0 tokens (LLM NOT woken)
    job_empty = ccs.create_custom_cron(
        {
            "name": "Both Empty",
            "kind": "both",
            "schedule_kind": "interval",
            "interval_minutes": 15,
            "script": "true",
            "prompt": "Handle output",
            "workdir": str(tmp_path),
        }
    )
    r_empty = ccs.trigger_custom_cron(job_empty["id"], manual=True, wait=True)
    assert r_empty["status"] == "skipped"
    assert len(llm_calls) == 0

    # 3b. Exit 75 -> skipped cleanly, 0 tokens (LLM NOT woken)
    job_75 = ccs.create_custom_cron(
        {
            "name": "Both Exit 75",
            "kind": "both",
            "schedule_kind": "interval",
            "interval_minutes": 15,
            "script": "echo nothing-to-do; exit 75",
            "prompt": "Handle output",
            "workdir": str(tmp_path),
        }
    )
    r_75 = ccs.trigger_custom_cron(job_75["id"], manual=True, wait=True)
    assert r_75["status"] == "skipped"
    assert len(llm_calls) == 0

    # 3c. Exit 1 -> failed, LLM NOT woken
    job_err = ccs.create_custom_cron(
        {
            "name": "Both Error",
            "kind": "both",
            "schedule_kind": "interval",
            "interval_minutes": 15,
            "script": "echo broken >&2; exit 1",
            "prompt": "Handle output",
            "workdir": str(tmp_path),
        }
    )
    r_err = ccs.trigger_custom_cron(job_err["id"], manual=True, wait=True)
    assert r_err["status"] == "failed"
    assert len(llm_calls) == 0

    # 3d. Exit 0 + non-empty stdout -> wakes LLM with {{script_output}} substituted
    job_wake = ccs.create_custom_cron(
        {
            "name": "Both Wake",
            "board_slug": default_board,
            "kind": "both",
            "schedule_kind": "interval",
            "interval_minutes": 15,
            "script": "echo '3 outdated packages'",
            "prompt": "Inspect drift:\n{{script_output}}\nFile a triage task if urgent.",
            "workdir": str(tmp_path),
        }
    )
    r_wake = ccs.trigger_custom_cron(job_wake["id"], manual=True, wait=True)
    assert r_wake["status"] == "ok"
    assert len(llm_calls) == 1
    assert "3 outdated packages" in llm_calls[0]["prompt"]
    assert "{{script_output}}" not in llm_calls[0]["prompt"]


def test_custom_cron_wake_gate_and_analytics_digest(
    api_client: TestClient, default_board: str, tmp_path: Path
):
    """Verify interval/cron wake-gates and inclusion of board custom crons in analytics digest."""
    from dashboard.db import get_db_conn
    from dashboard.summary_service import build_session_analytics_digest

    job = ccs.create_custom_cron(
        {
            "name": "Digest Tracked Cron",
            "board_slug": default_board,
            "kind": "script",
            "schedule_kind": "interval",
            "interval_minutes": 60,
            "script": "echo tracked",
            "workdir": str(tmp_path),
            "created_by": "session_analytics",
        }
    )
    # Run once so cron_runs has an entry and last_run_at is populated
    res = ccs.trigger_custom_cron(job["id"], manual=True, wait=True)
    assert res["status"] == "ok"

    # Immediately afterwards, wake-gate suppresses due to cooldown
    now_ts = int(time.time())
    with get_db_conn() as conn:
        row = conn.execute(
            "SELECT * FROM custom_crons WHERE id = ?", (job["id"],)
        ).fetchone()
        ok, reason = ccs.evaluate_custom_cron_wake_gate(
            conn.cursor(), row, now_ts + 5, manual=False
        )
        assert ok is False
        assert reason.startswith("cooldown:")

        # After cooldown elapses, wake-gate passes
        ok2, reason2 = ccs.evaluate_custom_cron_wake_gate(
            conn.cursor(), row, now_ts + 3605, manual=False
        )
        assert ok2 is True
        assert reason2 == ""

        # Analytics pre-digest includes board custom crons and window_runs stats
        digest = build_session_analytics_digest(
            conn,
            window_start=now_ts - 3600,
            window_end=now_ts + 60,
            board_slug=default_board,
        )
        assert len(digest["boards"]) == 1
        b_crons = digest["boards"][0]["custom_crons"]
        match = next((c for c in b_crons if c["id"] == job["id"]), None)
        assert match is not None
        assert match["created_by"] == "session_analytics"
        assert match["window_runs"].get("ok", 0) >= 1


def test_cron_cli_crud_roundtrip(
    api_client: TestClient,
    default_board: str,
    tmp_path: Path,
):
    """Verify unified `hermes zerofactory cron` CLI CRUD (create/list/get/update/disable/enable/run/logs/delete)."""
    import argparse
    import contextlib
    import io
    from unittest import mock

    import __init__ as zf_cli

    fake_ctx = mock.MagicMock()
    zf_cli.register(fake_ctx)
    cli_kwargs = fake_ctx.register_cli_command.call_args[1]
    setup_fn = cli_kwargs["setup_fn"]
    handler_fn = cli_kwargs["handler_fn"]

    parser = argparse.ArgumentParser(prog="hermes zerofactory")
    setup_fn(parser)

    def _run_cli(*cli_args: str) -> tuple[int, str, str]:
        parsed = parser.parse_args(list(cli_args))
        out_buf = io.StringIO()
        err_buf = io.StringIO()
        rc = 0
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            try:
                handler_fn(parsed)
            except SystemExit as exc:
                rc = int(exc.code) if isinstance(exc.code, int) else 1
        return rc, out_buf.getvalue(), err_buf.getvalue()

    # Create
    rc, out, err = _run_cli(
        "cron",
        "create",
        "--name",
        "CLI Probe",
        "--board",
        default_board,
        "--kind",
        "script",
        "--interval-minutes",
        "45",
        "--script",
        "echo cli-hello",
        "--workdir",
        str(tmp_path),
        "--created-by",
        "session_analytics",
        "--json",
    )
    assert rc == 0, err
    created = json.loads(out)["job"]
    jid = created["id"]
    assert jid == "custom-cli-probe"

    # List --custom-only --board
    rc, out, err = _run_cli(
        "cron", "list", "--board", default_board, "--custom-only", "--json"
    )
    assert rc == 0, err
    listed = json.loads(out)["jobs"]
    assert any(j["id"] == jid for j in listed)

    # Get
    rc, out, err = _run_cli("cron", "get", jid, "--json")
    assert rc == 0, err
    assert json.loads(out)["job"]["interval_minutes"] == 45

    # Update custom cron
    rc, out, err = _run_cli("cron", "update", jid, "--interval-hours", "2", "--json")
    assert rc == 0, err
    assert json.loads(out)["job"]["interval_minutes"] == 120

    # Unified update & toggle on a built-in cron
    rc, out, err = _run_cli(
        "cron",
        "update",
        "zero-factory-overview-summary",
        "--interval-hours",
        "12",
        "--json",
    )
    assert rc == 0, err
    assert json.loads(out)["ok"] is True

    # Disable & Enable
    rc, out, err = _run_cli("cron", "disable", jid, "--json")
    assert rc == 0, err
    assert json.loads(out)["enabled"] is False

    rc, out, err = _run_cli("cron", "enable", jid, "--json")
    assert rc == 0, err
    assert json.loads(out)["enabled"] is True

    # Run --wait
    rc, out, err = _run_cli("cron", "run", jid, "--wait", "--json")
    assert rc == 0, err
    run_data = json.loads(out)
    assert run_data["status"] == "ok"
    assert "cli-hello" in run_data["last_output"]

    # Logs
    rc, out, err = _run_cli("cron", "logs", jid, "--json")
    assert rc == 0, err
    logs_data = json.loads(out)
    assert logs_data["count"] >= 1
    assert "cli-hello" in logs_data["log_tail"]

    # Delete custom cron
    rc, out, err = _run_cli("cron", "delete", jid, "--json")
    assert rc == 0, err
    assert json.loads(out)["deleted"] is True

    # Deleting built-in cron fails with non-zero exit
    rc, out, err = _run_cli("cron", "delete", "zero-factory-task-queue-check", "--json")
    assert rc != 0


def test_custom_cron_llm_uses_global_inactivity_and_task_timeouts(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    """Custom cron LLM runs enforce global inactivity_timeout_seconds and task_timeout_seconds."""
    from dashboard.db import get_db_conn

    fake_hermes = tmp_path / "fake_hermes.sh"
    fake_hermes.write_text("#!/bin/sh\nsleep 15\n", encoding="utf-8")
    fake_hermes.chmod(0o755)

    monkeypatch.setenv("HERMES_BIN", str(fake_hermes))
    monkeypatch.delenv("ZEROFACTORY_SKIP_WORKER_SPAWN", raising=False)
    monkeypatch.delenv("ZEROFACTORY_INACTIVITY_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("ZEROFACTORY_TASK_TIMEOUT_SECONDS", raising=False)

    now_ts = int(time.time())
    with get_db_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('inactivity_timeout_seconds', '1', ?)",
            (now_ts,),
        )
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('task_timeout_seconds', '60', ?)",
            (now_ts,),
        )
        conn.commit()

    job = ccs.create_custom_cron(
        {
            "name": "Silent LLM Timeout Check",
            "kind": "llm",
            "schedule_kind": "interval",
            "interval_minutes": 60,
            "prompt": "Do nothing",
            "llm_timeout_seconds": 600,
            "workdir": str(tmp_path),
        }
    )

    res = ccs.trigger_custom_cron(job["id"], manual=True, wait=True)
    assert res["status"] == "timed_out"
    assert "inactive with no updates" in (res["last_error"] or "").lower()
    assert "(limit 1s)" in (res["last_error"] or "")

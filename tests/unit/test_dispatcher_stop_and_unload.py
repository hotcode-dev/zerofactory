"""Tests for ctx.on_unload wiring and `hermes zerofactory stop [--workers]`."""

from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock


def test_register_wires_on_unload_callback_when_supported(tmp_path, monkeypatch):
    import __init__ as plugin_init

    unload_cbs = []

    class _CtxWithUnload:
        def register_cli_command(self, *args, **kwargs):
            pass

        def register_dashboard(self, *args, **kwargs):
            pass

        def register_hook(self, name, fn):
            pass

        def on_unload(self, cb):
            unload_cbs.append(cb)

    monkeypatch.setattr(plugin_init, "_should_auto_start_dispatcher", lambda: False)
    plugin_init.register(_CtxWithUnload())

    assert unload_cbs == [plugin_init.stop_background_dispatcher]


def test_register_tolerates_ctx_without_on_unload(monkeypatch):
    import __init__ as plugin_init

    class _LegacyCtx:
        def register_cli_command(self, *args, **kwargs):
            pass

        def register_dashboard(self, *args, **kwargs):
            pass

        def register_hook(self, name, fn):
            pass

    monkeypatch.setattr(plugin_init, "_should_auto_start_dispatcher", lambda: False)
    plugin_init.register(_LegacyCtx())


def test_stop_standalone_dispatcher_signals_live_pid_and_cleans_file(
    tmp_path, monkeypatch
):
    from dispatcher import stop_standalone_dispatcher

    pid_file = tmp_path / "zerofactory_dispatcher.pid"
    monkeypatch.setenv("ZEROFACTORY_PID_PATH", str(pid_file))

    # Missing PID file -> clean no-op
    res_missing = stop_standalone_dispatcher(timeout=0.5)
    assert res_missing["stopped"] is False
    assert res_missing["pid"] is None

    # Stale PID file -> cleaned up
    pid_file.write_text("99999999", encoding="utf-8")
    res_stale = stop_standalone_dispatcher(timeout=0.5)
    assert res_stale["stopped"] is False
    assert res_stale["stale_cleaned"] is True
    assert not pid_file.exists()

    # Live child process -> terminated cleanly and PID file removed
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        pid_file.write_text(str(child.pid), encoding="utf-8")
        res_live = stop_standalone_dispatcher(timeout=3.0)
        assert res_live["stopped"] is True
        assert res_live["pid"] == child.pid
        assert not pid_file.exists()
        assert child.wait(timeout=3.0) is not None
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=3.0)


def test_stop_all_active_workers_stops_tasks_scanners_po_and_custom_crons(
    tmp_path, monkeypatch
):
    import dispatcher.scheduler as sched
    import dispatcher.scanner as scanner_mod
    import dispatcher.process_manager as pm_mod
    import dashboard.custom_cron_service as cc_mod

    db_path = tmp_path / "zerofactory.db"
    now = int(time.time())
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """
            CREATE TABLE tasks (
                id TEXT PRIMARY KEY,
                board_slug TEXT,
                title TEXT,
                status TEXT,
                assignee TEXT,
                worker_pid INTEGER,
                metadata TEXT,
                updated_at INTEGER
            )
            """
        )
        conn.execute(
            "INSERT INTO tasks VALUES (?, ?, ?, 'running', 'zf-builder', 11111, '{}', ?)",
            ("t-build", "app", "Build feature", now),
        )
        conn.execute(
            "INSERT INTO tasks VALUES (?, ?, ?, 'running', 'zf-orchestrator', 22222, ?, ?)",
            (
                "t-spec",
                "app",
                "Draft spec",
                json.dumps({"triage_phase": "spec_draft"}),
                now,
            ),
        )
        conn.execute(
            "INSERT INTO tasks VALUES (?, ?, ?, 'running', 'zf-orchestrator', 33333, ?, ?)",
            (
                "t-rec",
                "app",
                "Recover task",
                json.dumps({"triage_phase": "recovery"}),
                now,
            ),
        )
        conn.commit()

    stopped_task_calls = []
    monkeypatch.setattr(
        pm_mod,
        "stop_task_worker",
        lambda tid, cur=None, pid=None: stopped_task_calls.append(tid),
    )
    monkeypatch.setattr(scanner_mod, "get_active_scanner_pids", lambda: {"app": 44444})
    monkeypatch.setattr(
        scanner_mod, "get_active_po_ideation_pids", lambda: {"app": 55555}
    )
    killed_scanners = []
    killed_pos = []
    monkeypatch.setattr(
        scanner_mod,
        "kill_board_scanner",
        lambda slug: killed_scanners.append(slug) or True,
    )
    monkeypatch.setattr(
        scanner_mod,
        "kill_board_po_ideation",
        lambda slug: killed_pos.append(slug) or True,
    )
    monkeypatch.setattr(
        cc_mod, "get_active_custom_cron_script_pids", lambda: {"custom-global": 66666}
    )
    monkeypatch.setattr(
        cc_mod, "get_active_custom_cron_llm_pids", lambda: {"custom-board": 77777}
    )
    killed_crons = []
    monkeypatch.setattr(
        cc_mod, "kill_custom_cron", lambda jid: killed_crons.append(jid) or True
    )

    res = sched.stop_all_active_workers(db_path=db_path)

    assert sorted(res["tasks"]) == ["t-build", "t-rec", "t-spec"]
    assert sorted(stopped_task_calls) == ["t-build", "t-rec", "t-spec"]
    assert res["scanners"] == ["app"]
    assert res["po_ideations"] == ["app"]
    assert sorted(res["custom_crons"]) == ["custom-board", "custom-global"]

    with sqlite3.connect(str(db_path)) as conn:
        rows = dict(conn.execute("SELECT id, status FROM tasks").fetchall())
    assert rows == {
        "t-build": "todo",
        "t-rec": "todo",
        "t-spec": "triage",
    }


def test_cli_stop_action_dispatches_flags(monkeypatch, capsys):
    import __init__ as plugin_init

    registered = {}

    class _FakeCtx:
        def register_cli_command(self, *, name, help, setup_fn, handler_fn):
            registered["setup"] = setup_fn
            registered["run"] = handler_fn

        def register_dashboard(self, *args, **kwargs):
            pass

        def register_hook(self, *args, **kwargs):
            pass

        def on_unload(self, cb):
            pass

    monkeypatch.setattr(plugin_init, "_should_auto_start_dispatcher", lambda: False)
    plugin_init.register(_FakeCtx())

    parser = argparse.ArgumentParser()
    registered["setup"](parser)
    args = parser.parse_args(["stop", "--workers"])
    assert args.action == "stop"
    assert args.workers is True

    monkeypatch.setattr(plugin_init, "stop_background_dispatcher", lambda: False)
    monkeypatch.setattr(
        plugin_init,
        "stop_standalone_dispatcher",
        lambda: {
            "stopped": True,
            "pid": 12345,
            "stale_cleaned": False,
            "escalated": False,
        },
    )
    workers_mock = MagicMock(
        return_value={
            "tasks": ["zf-1"],
            "scanners": ["app"],
            "po_ideations": [],
            "custom_crons": ["custom-nightly"],
        }
    )
    monkeypatch.setattr(plugin_init, "stop_all_active_workers", workers_mock)

    registered["run"](args)
    out = capsys.readouterr().out
    assert "PID 12345" in out
    assert "zf-1" in out
    assert "app" in out
    assert "custom-nightly" in out
    workers_mock.assert_called_once_with()

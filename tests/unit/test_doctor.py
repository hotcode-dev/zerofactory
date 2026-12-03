"""Unit tests for Zero Factory preflight diagnostics (`doctor`) and `setup --unattended`."""

from __future__ import annotations

import argparse
import sqlite3
from unittest import mock

import pytest

import __init__ as zf_plugin
import profile_manager as pm


class _DummyCtx:
    def __init__(self):
        self.cmd_setup = None
        self.cmd_run = None

    def register_cli_command(self, name, help, setup_fn, handler_fn):
        self.cmd_setup = setup_fn
        self.cmd_run = handler_fn


def test_run_doctor_flags_missing_profiles_and_unattended_warning(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with (
        mock.patch.object(
            pm.shutil, "which", side_effect=lambda cmd: f"/usr/bin/{cmd}"
        ),
        mock.patch.object(pm, "check_gh_auth_status", return_value=False),
        mock.patch.object(
            pm,
            "_load_zerofactory_settings",
            return_value={
                "allow_unattended_approvals": False,
                "auto_start_dispatcher": False,
            },
        ),
    ):
        report = pm.run_doctor(use_cache=False)

    assert report["ok"] is False
    by_id = {c["id"]: c for c in report["checks"]}
    assert by_id["profiles"]["status"] == "fail"
    assert by_id["gh_auth"]["status"] == "fail"
    assert by_id["unattended_approvals"]["status"] == "warn"
    assert "--unattended" in by_id["unattended_approvals"]["hint"]

    rendered = pm.format_doctor_report(report)
    assert "Zero Factory Doctor:" in rendered
    assert "hermes zerofactory setup" in rendered


def test_run_doctor_passes_when_ready_and_detects_profile_llm_key(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("GH_TOKEN", "ghp_test_token")
    pm.ensure_zf_profiles(force=True)

    # Write a non-Langfuse LLM API key into zf-builder/.env
    builder_env = tmp_path / "profiles" / "zf-builder" / ".env"
    builder_env.write_text(
        "HERMES_LANGFUSE_SECRET_KEY=ignored\nOPENAI_API_KEY=sk-test-123\n",
        encoding="utf-8",
    )

    with (
        mock.patch.object(
            pm.shutil, "which", side_effect=lambda cmd: f"/usr/bin/{cmd}"
        ),
        mock.patch.object(
            pm,
            "_load_zerofactory_settings",
            return_value={
                "allow_unattended_approvals": True,
                "auto_start_dispatcher": False,
            },
        ),
    ):
        report = pm.run_doctor(use_cache=False)

    assert report["ok"] is True
    by_id = {c["id"]: c for c in report["checks"]}
    assert by_id["profiles"]["status"] == "ok"
    assert by_id["gh_auth"]["status"] == "ok"
    assert by_id["llm_config"]["status"] == "ok"
    assert by_id["unattended_approvals"]["status"] == "ok"


def test_cli_setup_unattended_persists_setting_and_doctor_exits_cleanly(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("GH_TOKEN", "ghp_test_token")
    monkeypatch.setenv("ZEROFACTORY_SKIP_DISPATCHER", "1")

    ctx = _DummyCtx()
    zf_plugin.register(ctx)
    assert ctx.cmd_setup is not None and ctx.cmd_run is not None

    parser = argparse.ArgumentParser()
    ctx.cmd_setup(parser)

    with mock.patch.object(
        pm.shutil, "which", side_effect=lambda cmd: f"/usr/bin/{cmd}"
    ):
        args = parser.parse_args(["setup", "--unattended"])
        ctx.cmd_run(args)

        from dashboard.db import get_db_path

        with sqlite3.connect(str(get_db_path())) as conn:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = 'allow_unattended_approvals'"
            ).fetchone()
        assert row is not None and row[0] == "true"

        doctor_args = parser.parse_args(["doctor"])
        ctx.cmd_run(doctor_args)


def test_cli_doctor_exits_nonzero_on_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("ZEROFACTORY_SKIP_DISPATCHER", "1")

    ctx = _DummyCtx()
    zf_plugin.register(ctx)
    parser = argparse.ArgumentParser()
    ctx.cmd_setup(parser)

    with (
        mock.patch.object(pm, "run_doctor", return_value={"ok": False, "checks": []}),
        pytest.raises(SystemExit) as exc_info,
    ):
        ctx.cmd_run(parser.parse_args(["doctor"]))
    assert exc_info.value.code == 1

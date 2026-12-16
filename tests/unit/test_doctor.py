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


def test_doctor_warns_on_profile_llm_drift_without_leaking_secrets(
    tmp_path, monkeypatch
):
    """run_doctor flags drifted model/providers/reasoning or default.temperature without printing provider secrets."""
    import yaml

    import profile_manager as pm

    hermes_home = tmp_path / "hermes"
    hermes_home.mkdir()
    secret_val = "sk-super-secret-inline-token-999"
    (hermes_home / "config.yaml").write_text(
        yaml.dump(
            {
                "model": {"default": "Qwen4-35B-A3B-NVFP4", "provider": "custom"},
                "providers": {
                    "spark": {
                        "api": "https://spark.example.com/v1",
                        "api_key": secret_val,
                    }
                },
                "agent": {"reasoning_effort": "xhigh"},
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(pm, "get_hermes_home", lambda: hermes_home)
    monkeypatch.setattr(pm, "sync_langfuse_profiles", lambda *a, **kw: {"synced": []})
    pm.ensure_zf_profiles(force=False, update_prompts=False)

    # Introduce drift + unused default.temperature on zf-builder
    b_cfg = hermes_home / "profiles" / "zf-builder" / "config.yaml"
    raw_b_cfg = b_cfg.read_text(encoding="utf-8")
    assert secret_val not in raw_b_cfg
    data = yaml.safe_load(raw_b_cfg)
    data["model"] = {"default": "old-model"}
    data["default"] = {"temperature": 0.1}
    b_cfg.write_text(yaml.dump(data, sort_keys=False), encoding="utf-8")

    with (
        mock.patch.object(pm.shutil, "which", return_value="/usr/bin/fake"),
        mock.patch.object(pm, "check_gh_auth_status", return_value=True),
        mock.patch.object(pm, "check_plugin_update", return_value={}),
        mock.patch.object(
            pm,
            "_load_zerofactory_settings",
            return_value={
                "allow_unattended_approvals": True,
                "auto_start_dispatcher": False,
            },
        ),
    ):
        report = pm.run_doctor()
        by_id = {c["id"]: c for c in report["checks"]}
        assert by_id["profile_llm_config"]["status"] == "warn"
        assert "zf-builder" in by_id["profile_llm_config"]["detail"]
        assert "default.temperature" in by_id["profile_llm_config"]["detail"]
        assert "model" in by_id["profile_llm_config"]["detail"]
        # Never leak inline provider credentials into doctor output
        formatted = pm.format_doctor_report(report)
        assert secret_val not in formatted

        # After sync-profiles, profile_llm_config check turns ok
        pm.ensure_zf_profiles(force=False, update_prompts=True)
        report2 = pm.run_doctor()
        by_id2 = {c["id"]: c for c in report2["checks"]}
        assert by_id2["profile_llm_config"]["status"] == "ok"
        # Workers have no profile-scoped credentials yet -> profile_llm_auth warns with UI link hint
        assert by_id2["profile_llm_auth"]["status"] == "warn"
        assert "/models?profile=" in by_id2["profile_llm_auth"]["hint"]


def test_doctor_warns_when_po_ideation_enabled_but_cron_scheduler_disabled(
    tmp_path, monkeypatch
):
    """run_doctor emits a warning when PO ideation is enabled on a board while enable_cron_scheduler=false."""
    db_file = tmp_path / "doctor_po.db"
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("ZEROFACTORY_DB", str(db_file))
    monkeypatch.setenv("GH_TOKEN", "ghp_test")
    pm.ensure_zf_profiles(force=True)

    with sqlite3.connect(str(db_file)) as conn:
        conn.execute(
            "CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT, updated_at INTEGER)"
        )
        conn.execute(
            "INSERT INTO settings VALUES ('enable_cron_scheduler', 'false', 1000)"
        )
        conn.execute(
            "INSERT INTO settings VALUES ('cron_enabled_zero-factory-po-ideation-my-app', 'true', 1000)"
        )
        conn.commit()

    with (
        mock.patch.object(
            pm.shutil, "which", side_effect=lambda cmd: f"/usr/bin/{cmd}"
        ),
        mock.patch.object(pm, "check_gh_auth_status", return_value=True),
    ):
        report_warn = pm.run_doctor(use_cache=False)
    by_id = {c["id"]: c for c in report_warn["checks"]}
    assert "po_ideation_scheduler" in by_id
    assert by_id["po_ideation_scheduler"]["status"] == "warn"
    assert "my-app" in by_id["po_ideation_scheduler"]["detail"]

    # Enabling global cron scheduler clears the warning
    with sqlite3.connect(str(db_file)) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO settings VALUES ('enable_cron_scheduler', 'true', 1001)"
        )
        conn.commit()

    with (
        mock.patch.object(
            pm.shutil, "which", side_effect=lambda cmd: f"/usr/bin/{cmd}"
        ),
        mock.patch.object(pm, "check_gh_auth_status", return_value=True),
    ):
        report_ok = pm.run_doctor(use_cache=False)
    assert "po_ideation_scheduler" not in {c["id"] for c in report_ok["checks"]}

"""Unit tests for profile_manager.py."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

import profile_manager as PM


class TestProfileManagerUnit(unittest.TestCase):
    """Test profile setup, script deployment, symlinks, and env/config updates."""

    def test_ensure_zf_profiles(self):
        """Bootstraps the 3 Zero Factory profiles under fake home."""
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td)
            with patch("profile_manager.get_hermes_home", return_value=fake_home):
                res = PM.ensure_zf_profiles()
                self.assertIsInstance(res, dict)
                profiles_found = set(res["created"] + res["existing"] + res["updated"])
                for p in PM.ZF_PROFILES:
                    self.assertIn(p, profiles_found)
                    p_dir = fake_home / "profiles" / p
                    self.assertTrue(p_dir.exists())
                    self.assertTrue((p_dir / "SOUL.md").exists())
                    self.assertTrue((p_dir / "config.yaml").exists())

    def test_ensure_plugin_symlinks(self):
        """Creates symlink to zerofactory only in zf-* profiles (never root)."""
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td)
            with patch("profile_manager.get_hermes_home", return_value=fake_home):
                PM.ensure_zf_profiles()
                res = PM.ensure_plugin_symlinks()
                self.assertIsInstance(res, dict)
                self.assertFalse((fake_home / "plugins").exists())
                for role in PM.ZF_PROFILES:
                    self.assertTrue(
                        (
                            fake_home / "profiles" / role / "plugins" / "zerofactory"
                        ).is_symlink()
                    )

    def test_ensure_script_files(self):
        """Copies background scripts as real files only into zf-* profile scripts/."""
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td)
            with patch("profile_manager.get_hermes_home", return_value=fake_home):
                # Ensure profile directories exist first
                PM.ensure_zf_profiles()
                res = PM.ensure_script_files()
                self.assertIsInstance(res, dict)
                copied = res.get("copied", [])
                self.assertGreater(len(copied), 0)
                self.assertFalse((fake_home / "scripts").exists())

                expected_scripts = [
                    "zf_daily_stats.py",
                    "zf_openwiki_gate.py",
                ]
                for s in expected_scripts:
                    for role in PM.ZF_PROFILES:
                        prof_s = fake_home / "profiles" / role / "scripts" / s
                        self.assertTrue(prof_s.exists(), f"Missing {prof_s}")
                        self.assertFalse(prof_s.is_symlink())

    def test_update_env_file(self):
        """update_env_file preserves unrelated keys and comments."""
        with tempfile.TemporaryDirectory() as td:
            env_p = Path(td) / ".env"
            env_p.write_text(
                "# Custom comment\nOPENROUTER_API_KEY=existing-key\nOTHER_VAR=123\n",
                encoding="utf-8",
            )
            updates = {
                "HERMES_LANGFUSE_PUBLIC_KEY": "pk-lf-sample",
                "HERMES_LANGFUSE_SECRET_KEY": "sk-lf-sample",
            }
            PM.update_env_file(env_p, updates)
            lines = env_p.read_text(encoding="utf-8").splitlines()
            self.assertIn("# Custom comment", lines)
            self.assertIn("OPENROUTER_API_KEY=existing-key", lines)
            self.assertIn("OTHER_VAR=123", lines)
            self.assertIn("HERMES_LANGFUSE_PUBLIC_KEY=pk-lf-sample", lines)
            self.assertIn("HERMES_LANGFUSE_SECRET_KEY=sk-lf-sample", lines)

            # Update in-place
            PM.update_env_file(env_p, {"HERMES_LANGFUSE_PUBLIC_KEY": "pk-lf-modified"})
            lines2 = env_p.read_text(encoding="utf-8").splitlines()
            self.assertIn("HERMES_LANGFUSE_PUBLIC_KEY=pk-lf-modified", lines2)
            self.assertNotIn("HERMES_LANGFUSE_PUBLIC_KEY=pk-lf-sample", lines2)
            self.assertIn("OPENROUTER_API_KEY=existing-key", lines2)

    def test_check_setup_status_detects_outdated_profiles(self):
        """check_setup_status flags zf-* profiles whose SOUL.md differs from templates."""
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td)
            with (
                patch("profile_manager.get_hermes_home", return_value=fake_home),
                patch("profile_manager.check_gh_auth_status", return_value=True),
            ):
                PM.ensure_zf_profiles()
                status_fresh = PM.check_setup_status(use_cache=False)
                self.assertTrue(status_fresh["profiles_ready"])
                self.assertTrue(status_fresh["profiles_in_sync"])
                self.assertEqual(status_fresh["outdated_profiles"], [])

                # Simulate an outdated SOUL.md on zf-orchestrator
                (fake_home / "profiles" / "zf-orchestrator" / "SOUL.md").write_text(
                    "# Outdated prompt\n", encoding="utf-8"
                )
                status_stale = PM.check_setup_status(use_cache=False)
                self.assertTrue(status_stale["profiles_ready"])
                self.assertFalse(status_stale["profiles_in_sync"])
                self.assertEqual(status_stale["outdated_profiles"], ["zf-orchestrator"])

                # Syncing prompts resolves the drift
                PM.ensure_zf_profiles(update_prompts=True)
                status_synced = PM.check_setup_status(use_cache=False)
                self.assertTrue(status_synced["profiles_in_sync"])
                self.assertEqual(status_synced["outdated_profiles"], [])

    def test_check_plugin_update(self):
        """check_plugin_update reads Hermes Marketplace catalog (cache + live), compares semver, and fails silently."""
        import json
        import os

        class _FakeResp:
            def __init__(self, payload: dict):
                self._body = json.dumps(payload).encode("utf-8")

            def read(self, _n: int = -1) -> bytes:
                return self._body

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with tempfile.TemporaryDirectory() as td:
            fake_root = Path(td) / "plugin"
            fake_root.mkdir()
            fake_home = Path(td) / "hermes"
            fake_home.mkdir()
            (fake_root / "plugin.yaml").write_text(
                'name: zerofactory\nversion: "1.4.1"\n', encoding="utf-8"
            )
            with (
                patch("profile_manager.get_plugin_root", return_value=fake_root),
                patch("profile_manager.get_hermes_home", return_value=fake_home),
                patch.dict(os.environ, {}, clear=False),
            ):
                os.environ.pop("ZEROFACTORY_SKIP_UPDATE_CHECK", None)

                # Live Marketplace catalog newer version
                with patch(
                    "urllib.request.urlopen",
                    return_value=_FakeResp(
                        {"entries": [{"name": "zerofactory", "version": "1.5.0"}]}
                    ),
                ):
                    res = PM.check_plugin_update(use_cache=False)
                    self.assertEqual(res["plugin_version"], "1.4.1")
                    self.assertEqual(res["latest_plugin_version"], "1.5.0")
                    self.assertTrue(res["plugin_update_available"])

                # Live Marketplace catalog same or older version -> no warning
                with patch(
                    "urllib.request.urlopen",
                    return_value=_FakeResp(
                        {"entries": [{"name": "zerofactory", "version": "1.2.0"}]}
                    ),
                ):
                    res = PM.check_plugin_update(use_cache=False)
                    self.assertFalse(res["plugin_update_available"])

                # Local Hermes cache hit skips network call
                cache_file = fake_home / "cache" / "plugin-catalog.json"
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                cache_file.write_text(
                    json.dumps(
                        {"entries": [{"name": "zerofactory", "version": "1.6.0"}]}
                    ),
                    encoding="utf-8",
                )
                with patch("urllib.request.urlopen") as mock_open:
                    res = PM.check_plugin_update(use_cache=False)
                    self.assertTrue(res["plugin_update_available"])
                    self.assertEqual(res["latest_plugin_version"], "1.6.0")
                    mock_open.assert_not_called()
                cache_file.unlink()

                # Offline / network failure -> fail silent
                with patch(
                    "urllib.request.urlopen", side_effect=OSError("network down")
                ):
                    res = PM.check_plugin_update(use_cache=False)
                    self.assertFalse(res["plugin_update_available"])
                    self.assertIsNone(res["latest_plugin_version"])

                # Opt-out env var skips network call
                os.environ["ZEROFACTORY_SKIP_UPDATE_CHECK"] = "1"
                with patch("urllib.request.urlopen") as mock_open:
                    res = PM.check_plugin_update(use_cache=False)
                    self.assertFalse(res["plugin_update_available"])
                    mock_open.assert_not_called()

    def test_update_config_yaml_plugins(self):
        """update_config_yaml_plugins adds and removes plugins cleanly."""
        with tempfile.TemporaryDirectory() as td:
            cfg_p = Path(td) / "config.yaml"
            cfg_p.write_text(
                yaml.dump(
                    {
                        "plugins": {"enabled": ["zerofactory"]},
                        "model": {"default": "test"},
                    },
                    sort_keys=False,
                ),
                encoding="utf-8",
            )

            # Enable langfuse
            PM.update_config_yaml_plugins(cfg_p, enable_plugin="langfuse")
            loaded = yaml.safe_load(cfg_p.read_text(encoding="utf-8"))
            self.assertIn("langfuse", loaded["plugins"]["enabled"])
            self.assertIn("zerofactory", loaded["plugins"]["enabled"])

            # Disable langfuse
            PM.update_config_yaml_plugins(cfg_p, disable_plugin="langfuse")
            loaded_after = yaml.safe_load(cfg_p.read_text(encoding="utf-8"))
            self.assertNotIn("langfuse", loaded_after["plugins"]["enabled"])
            self.assertIn("zerofactory", loaded_after["plugins"]["enabled"])

    def test_selective_root_llm_sync_on_setup_and_sync_profiles(self):
        """Both setup (update_prompts=False) and sync-profiles sync root model/providers/reasoning, strip default.temperature, set 0o600, and preserve profile keys."""
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td) / "hermes"
            fake_home.mkdir()
            root_cfg = fake_home / "config.yaml"
            root_cfg.write_text(
                yaml.dump(
                    {
                        "model": {
                            "default": "Qwen4-35B-A3B-NVFP4",
                            "provider": "custom",
                            "base_url": "https://spark.example.com/v1",
                        },
                        "providers": {
                            "spark": {
                                "api": "https://spark.example.com/v1",
                                "default_model": "Qwen4-35B-A3B-NVFP4",
                                "extra_body": {
                                    "preserve_thinking": True,
                                    "temperature": 1.0,
                                    "top_p": 0.95,
                                    "top_k": 20,
                                },
                            }
                        },
                        "agent": {
                            "reasoning_effort": "xhigh",
                            "reasoning_overrides": {"fast-model": "none"},
                        },
                    },
                    sort_keys=False,
                ),
                encoding="utf-8",
            )

            with (
                patch("profile_manager.get_hermes_home", return_value=fake_home),
                patch(
                    "profile_manager.sync_langfuse_profiles",
                    return_value={"synced": []},
                ),
            ):
                # 1. Initial setup creates profiles with synced LLM config and no default.temperature
                res1 = PM.ensure_zf_profiles(force=False, update_prompts=False)
                self.assertEqual(set(res1["created"]), set(PM.ZF_PROFILES))

                builder_cfg_path = fake_home / "profiles" / "zf-builder" / "config.yaml"
                builder_cfg = yaml.safe_load(
                    builder_cfg_path.read_text(encoding="utf-8")
                )
                self.assertEqual(builder_cfg["model"]["default"], "Qwen4-35B-A3B-NVFP4")
                self.assertEqual(
                    builder_cfg["providers"]["spark"]["extra_body"][
                        "preserve_thinking"
                    ],
                    True,
                )
                self.assertEqual(builder_cfg["agent"]["reasoning_effort"], "xhigh")
                self.assertEqual(
                    builder_cfg["agent"]["reasoning_overrides"], {"fast-model": "none"}
                )
                self.assertNotIn("default", builder_cfg)
                self.assertEqual(builder_cfg_path.stat().st_mode & 0o777, 0o600)

                # Customize profile-owned keys and re-insert legacy default.temperature
                builder_cfg["plugins"]["enabled"].append("langfuse")
                builder_cfg["agent"]["max_turns"] = 140
                builder_cfg["default"] = {"temperature": 0.1}
                builder_cfg_path.write_text(
                    yaml.dump(builder_cfg, sort_keys=False), encoding="utf-8"
                )

                # Update root config (including explicit empty providers: {} clearing stale provider)
                root_cfg.write_text(
                    yaml.dump(
                        {
                            "model": {"default": "new-model", "provider": "openrouter"},
                            "providers": {},
                            "agent": {"reasoning_effort": "high"},
                        },
                        sort_keys=False,
                    ),
                    encoding="utf-8",
                )

                # 2. Re-running setup (update_prompts=False) MUST sync existing profiles & mark updated
                res2 = PM.ensure_zf_profiles(force=False, update_prompts=False)
                self.assertIn("zf-builder", res2["updated"])
                updated_cfg = yaml.safe_load(
                    builder_cfg_path.read_text(encoding="utf-8")
                )
                self.assertEqual(updated_cfg["model"]["default"], "new-model")
                self.assertEqual(updated_cfg["providers"], {})
                self.assertEqual(updated_cfg["agent"]["reasoning_effort"], "high")
                self.assertNotIn("default", updated_cfg)
                # Profile-owned keys preserved
                self.assertIn("langfuse", updated_cfg["plugins"]["enabled"])
                self.assertEqual(updated_cfg["agent"]["max_turns"], 140)
                self.assertIn("openwiki", updated_cfg["mcp_servers"])

                # 3. Idempotent re-run reports existing (no needless rewrite)
                res3 = PM.ensure_zf_profiles(force=False, update_prompts=False)
                self.assertEqual(set(res3["existing"]), set(PM.ZF_PROFILES))
                self.assertEqual(res3["updated"], [])

                # 4. Missing root config still strips legacy default.temperature
                root_cfg.unlink()
                updated_cfg["default"] = {"temperature": 0.0}
                builder_cfg_path.write_text(
                    yaml.dump(updated_cfg, sort_keys=False), encoding="utf-8"
                )
                res4 = PM.ensure_zf_profiles(force=False, update_prompts=True)
                self.assertIn("zf-builder", res4["updated"])
                stripped = yaml.safe_load(builder_cfg_path.read_text(encoding="utf-8"))
                self.assertNotIn("default", stripped)

                # 5. Malformed YAML in root or profile does not raise
                root_cfg.write_text(":::invalid: [yaml", encoding="utf-8")
                self.assertEqual(PM.get_root_llm_config(), {})
                builder_cfg_path.write_text(":::invalid: [yaml", encoding="utf-8")
                self.assertEqual(PM.read_profile_config("zf-builder"), {})

    def test_auto_skill_update_disabled_across_all_profiles(self):
        """Fresh setup and sync-profiles disable auto skill updates while preserving sibling keys."""
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td) / "hermes"
            fake_home.mkdir()
            with (
                patch("profile_manager.get_hermes_home", return_value=fake_home),
                patch(
                    "profile_manager.sync_langfuse_profiles",
                    return_value={"synced": []},
                ),
            ):
                PM.ensure_zf_profiles()
                for role in PM.ZF_PROFILES:
                    cfg = PM.read_profile_config(role)
                    self.assertEqual(cfg["skills"]["creation_nudge_interval"], 0)
                    self.assertNotIn("write_approval", cfg["skills"])
                    self.assertIs(cfg["curator"]["enabled"], False)

                # Simulate an existing profile with auto skill updates enabled + custom sibling keys
                orch_cfg_path = (
                    fake_home / "profiles" / "zf-orchestrator" / "config.yaml"
                )
                orch_cfg = yaml.safe_load(orch_cfg_path.read_text(encoding="utf-8"))
                orch_cfg["skills"] = {
                    "creation_nudge_interval": 15,
                    "write_approval": True,
                    "disabled": ["custom-disabled-skill"],
                }
                orch_cfg["curator"] = {"enabled": True, "interval_hours": 168}
                orch_cfg_path.write_text(
                    yaml.dump(orch_cfg, sort_keys=False), encoding="utf-8"
                )

                res = PM.ensure_zf_profiles(force=False, update_prompts=False)
                self.assertIn("zf-orchestrator", res["updated"])
                synced = PM.read_profile_config("zf-orchestrator")
                self.assertEqual(synced["skills"]["creation_nudge_interval"], 0)
                self.assertNotIn("write_approval", synced["skills"])
                self.assertEqual(
                    synced["skills"]["disabled"], ["custom-disabled-skill"]
                )
                self.assertIs(synced["curator"]["enabled"], False)
                self.assertEqual(synced["curator"]["interval_hours"], 168)

                # Second run is idempotent
                res_again = PM.ensure_zf_profiles(force=False, update_prompts=False)
                self.assertEqual(res_again["updated"], [])

    def test_root_provider_sync_excludes_secrets_and_preserves_worker_credentials(self):
        """Root sync copies only non-secret model/provider settings, strips URL creds, and preserves worker-scoped credentials."""
        import os

        from dashboard.memory_service import get_hermes_model_defaults

        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td) / "hermes"
            fake_home.mkdir()
            root_cfg = fake_home / "config.yaml"
            root_cfg.write_text(
                yaml.dump(
                    {
                        "model": {
                            "default": "Qwen4-35B-A3B-NVFP4",
                            "provider": "spark",
                            "base_url": "https://rootuser:rootpass@spark.example.com/v1",
                            "api_key": "sk-root-model-secret",
                            "extra_headers": {"Authorization": "Bearer root-model-hdr"},
                        },
                        "providers": {
                            "spark": {
                                "api": "https://rootuser:rootpass@spark.example.com/v1",
                                "default_model": "Qwen4-35B-A3B-NVFP4",
                                "api_key": "sk-root-provider-secret",
                                "apiKey": "sk-root-camel-secret",
                                "key_cmd": "op read op://vault/spark/key",
                                "key_env": "SPARK_API_KEY",
                                "extra_headers": {
                                    "Authorization": "Bearer root-provider-hdr"
                                },
                                "headers": {"X-Api-Key": "root-legacy-hdr"},
                                "extra_body": {
                                    "preserve_thinking": True,
                                    "temperature": 1.0,
                                },
                            }
                        },
                    },
                    sort_keys=False,
                ),
                encoding="utf-8",
            )

            with (
                patch("profile_manager.get_hermes_home", return_value=fake_home),
                patch(
                    "profile_manager.sync_langfuse_profiles",
                    return_value={"synced": []},
                ),
            ):
                PM.ensure_zf_profiles(force=False, update_prompts=False)

                builder_dir = fake_home / "profiles" / "zf-builder"
                builder_cfg_path = builder_dir / "config.yaml"
                raw_builder_text = builder_cfg_path.read_text(encoding="utf-8")
                builder_cfg = yaml.safe_load(raw_builder_text)

                # Non-secret settings synced (with URL userinfo stripped)
                self.assertEqual(builder_cfg["model"]["default"], "Qwen4-35B-A3B-NVFP4")
                self.assertEqual(builder_cfg["model"]["provider"], "spark")
                self.assertEqual(
                    builder_cfg["model"]["base_url"], "https://spark.example.com/v1"
                )
                spark = builder_cfg["providers"]["spark"]
                self.assertEqual(spark["api"], "https://spark.example.com/v1")
                self.assertEqual(spark["default_model"], "Qwen4-35B-A3B-NVFP4")
                self.assertEqual(spark["key_env"], "SPARK_API_KEY")
                self.assertEqual(
                    spark["extra_body"], {"preserve_thinking": True, "temperature": 1.0}
                )

                # Secret / credential / header / command keys NEVER copied to worker
                for forbidden in (
                    "sk-root-model-secret",
                    "sk-root-provider-secret",
                    "sk-root-camel-secret",
                    "root-model-hdr",
                    "root-provider-hdr",
                    "root-legacy-hdr",
                    "op read",
                    "rootuser",
                    "rootpass",
                ):
                    self.assertNotIn(forbidden, raw_builder_text)
                for secret_key in (
                    "api_key",
                    "apiKey",
                    "key_cmd",
                    "extra_headers",
                    "headers",
                ):
                    self.assertNotIn(secret_key, spark)
                    self.assertNotIn(secret_key, builder_cfg["model"])

                # Worker without credentials resolves empty api_key even when ambient env has keys
                with patch.dict(
                    os.environ,
                    {
                        "HERMES_HOME": str(builder_dir),
                        "OPENAI_API_KEY": "sk-ambient-openai",
                        "SPARK_API_KEY": "sk-ambient-spark",
                    },
                    clear=False,
                ):
                    os.environ.pop("ZEROFACTORY_REFLECT_API_KEY", None)
                    model, base_url, api_key = get_hermes_model_defaults()
                    self.assertEqual(model, "Qwen4-35B-A3B-NVFP4")
                    self.assertEqual(base_url, "https://spark.example.com/v1")
                    self.assertEqual(api_key, "")

                # Worker-scoped inline credentials in worker's own config.yaml are preserved across syncs
                builder_cfg["providers"]["spark"]["api_key"] = "sk-worker-own-key"
                builder_cfg_path.write_text(
                    yaml.dump(builder_cfg, sort_keys=False), encoding="utf-8"
                )

                # Drift check does not flag worker-scoped credentials as drift
                drift_ok, _ = PM._check_profile_llm_config_drift(fake_home)
                self.assertTrue(drift_ok)

                # Update non-secret root setting and re-sync
                root_data = yaml.safe_load(root_cfg.read_text(encoding="utf-8"))
                root_data["providers"]["spark"]["extra_body"]["temperature"] = 0.7
                root_cfg.write_text(
                    yaml.dump(root_data, sort_keys=False), encoding="utf-8"
                )
                res = PM.ensure_zf_profiles(force=False, update_prompts=False)
                self.assertIn("zf-builder", res["updated"])

                synced_builder = yaml.safe_load(
                    builder_cfg_path.read_text(encoding="utf-8")
                )
                self.assertEqual(
                    synced_builder["providers"]["spark"]["extra_body"]["temperature"],
                    0.7,
                )
                self.assertEqual(
                    synced_builder["providers"]["spark"]["api_key"],
                    "sk-worker-own-key",
                )

                # Sibling worker without credentials still has no api_key
                reviewer_cfg = yaml.safe_load(
                    (fake_home / "profiles" / "zf-reviewer" / "config.yaml").read_text(
                        encoding="utf-8"
                    )
                )
                self.assertNotIn("api_key", reviewer_cfg["providers"]["spark"])

    def test_check_setup_status_reports_profiles_missing_llm_auth(self):
        """check_setup_status lists zf-* profiles missing profile-scoped LLM credentials and clears them once configured."""
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td) / "hermes"
            fake_home.mkdir()
            with (
                patch("profile_manager.get_hermes_home", return_value=fake_home),
                patch("profile_manager.check_gh_auth_status", return_value=True),
                patch("profile_manager.check_plugin_update", return_value={}),
                patch(
                    "profile_manager.sync_langfuse_profiles",
                    return_value={"synced": []},
                ),
            ):
                PM.ensure_zf_profiles()

                # Fresh profiles with empty .env -> all 4 reported missing LLM auth
                st0 = PM.check_setup_status(use_cache=False)
                self.assertEqual(
                    set(st0["profiles_missing_llm_auth"]), set(PM.ZF_PROFILES)
                )

                # 1. zf-orchestrator gets .env API key
                (fake_home / "profiles" / "zf-orchestrator" / ".env").write_text(
                    "OPENROUTER_API_KEY=sk-orch\n", encoding="utf-8"
                )
                # 2. zf-builder gets OAuth auth.json
                (fake_home / "profiles" / "zf-builder" / "auth.json").write_text(
                    '{"provider": "nous", "access_token": "tok"}\n', encoding="utf-8"
                )
                # 3. zf-reviewer gets inline api_key in its own config.yaml
                rev_cfg_path = fake_home / "profiles" / "zf-reviewer" / "config.yaml"
                rev_cfg = yaml.safe_load(rev_cfg_path.read_text(encoding="utf-8"))
                rev_cfg["model"] = {"default": "custom", "api_key": "sk-rev"}
                rev_cfg_path.write_text(
                    yaml.dump(rev_cfg, sort_keys=False), encoding="utf-8"
                )
                # 4. zf-goldfish targets local loopback endpoint (no API key required)
                gf_cfg_path = fake_home / "profiles" / "zf-goldfish" / "config.yaml"
                gf_cfg = yaml.safe_load(gf_cfg_path.read_text(encoding="utf-8"))
                gf_cfg["model"] = {
                    "default": "ollama-qwen",
                    "base_url": "http://127.0.0.1:11434/v1",
                }
                gf_cfg_path.write_text(
                    yaml.dump(gf_cfg, sort_keys=False), encoding="utf-8"
                )

                st1 = PM.check_setup_status(use_cache=False)
                self.assertEqual(st1["profiles_missing_llm_auth"], [])

    def test_iter_env_pairs_shared_parser(self):
        """Shared .env parser: comments, blanks, export prefix, quotes, empty values, missing file."""
        with tempfile.TemporaryDirectory() as td:
            env_p = Path(td) / ".env"
            env_p.write_text(
                "# comment line\n"
                "\n"
                "PLAIN=plain\n"
                "export EXPORTED=exported-value\n"
                "SINGLE='sq'\n"
                'DOUBLE="dq"\n'
                "EMPTY=\n"
                "NO_EQUALS\n",
                encoding="utf-8",
            )
            self.assertEqual(
                dict(PM._iter_env_pairs(env_p)),
                {
                    "PLAIN": "plain",
                    "EXPORTED": "exported-value",
                    "SINGLE": "sq",
                    "DOUBLE": "dq",
                    "EMPTY": "",
                },
            )
            # Missing files yield nothing instead of raising
            self.assertEqual(list(PM._iter_env_pairs(Path(td) / "missing.env")), [])

    def test_read_dotenv_keys_detects_export_prefix(self):
        """_read_dotenv_keys picks up export-prefixed keys and still skips empty values."""
        with tempfile.TemporaryDirectory() as td:
            env_p = Path(td) / ".env"
            env_p.write_text(
                "export EXPORTED=exported-value\n"
                "export EMPTY_VALUE=\n"
                "# EXPORTED_COMMENT=nope\n",
                encoding="utf-8",
            )
            self.assertEqual(PM._read_dotenv_keys(env_p), {"EXPORTED"})

    def test_has_gh_token_in_zf_envs_detects_export_prefix(self):
        """GH-token detection honors export lines via the shared parser (unified behavior)."""
        with tempfile.TemporaryDirectory() as td:
            profiles = Path(td)
            (profiles / "zf-builder").mkdir()
            builder_env = profiles / "zf-builder" / ".env"
            # Assemble fixture assignments at runtime so secret-scanning
            # tooling cannot mask the fake token values in this file.
            eq = chr(61)
            builder_env.write_text("export GH_TOKEN" + eq + "abc\n", encoding="utf-8")
            self.assertTrue(PM._has_gh_token_in_zf_envs(profiles))
            # Empty export values still do not count
            builder_env.write_text("export GH_TOKEN" + eq + "\n", encoding="utf-8")
            self.assertFalse(PM._has_gh_token_in_zf_envs(profiles))

    def test_env_file_has_llm_key_detects_export_prefix(self):
        """LLM-key detection honors export lines; LANGFUSE keys and empty values stay excluded."""
        with tempfile.TemporaryDirectory() as td:
            env_p = Path(td) / ".env"
            # Assemble fixture assignments at runtime so secret-scanning
            # tooling cannot mask the fake key values in this file.
            eq = chr(61)
            env_p.write_text("export OPENAI_API_KEY" + eq + "abc\n", encoding="utf-8")
            self.assertTrue(PM._env_file_has_llm_key(env_p))
            env_p.write_text(
                "export HERMES_LANGFUSE_API_KEY" + eq + "abc\n", encoding="utf-8"
            )
            self.assertFalse(PM._env_file_has_llm_key(env_p))
            env_p.write_text("export OPENAI_API_KEY" + eq + "\n", encoding="utf-8")
            self.assertFalse(PM._env_file_has_llm_key(env_p))
            self.assertFalse(PM._env_file_has_llm_key(Path(td) / "missing.env"))

    def test_keyless_custom_endpoint_is_accepted_unless_root_defines_credentials(self):
        """Keyless custom endpoints (e.g. self-hosted vLLM/Ollama HTTPS proxy) do not trigger false missing-auth warnings unless root had credentials stripped."""
        with tempfile.TemporaryDirectory() as td:
            fake_home = Path(td) / "hermes"
            fake_home.mkdir()
            (fake_home / "config.yaml").write_text(
                yaml.dump(
                    {
                        "model": {
                            "default": "qwen4-35b-a3b",
                            "provider": "custom",
                            "base_url": "https://spark.example.internal:8001/v1",
                        }
                    },
                    sort_keys=False,
                ),
                encoding="utf-8",
            )
            with (
                patch("profile_manager.get_hermes_home", return_value=fake_home),
                patch("profile_manager.check_gh_auth_status", return_value=True),
                patch("profile_manager.check_plugin_update", return_value={}),
                patch(
                    "profile_manager.sync_langfuse_profiles",
                    return_value={"synced": []},
                ),
            ):
                PM.ensure_zf_profiles()
                st_keyless = PM.check_setup_status(use_cache=False)
                self.assertEqual(st_keyless["profiles_missing_llm_auth"], [])

                # If root defines an inline api_key (which sync strips from workers),
                # workers without their own credentials must still be flagged.
                (fake_home / "config.yaml").write_text(
                    yaml.dump(
                        {
                            "model": {
                                "default": "qwen4-35b-a3b",
                                "provider": "custom",
                                "base_url": "https://spark.example.internal:8001/v1",
                                "api_key": "sk-root-only",
                            }
                        },
                        sort_keys=False,
                    ),
                    encoding="utf-8",
                )
                st_keyed = PM.check_setup_status(use_cache=False)
                self.assertEqual(
                    set(st_keyed["profiles_missing_llm_auth"]), set(PM.ZF_PROFILES)
                )


if __name__ == "__main__":
    unittest.main()

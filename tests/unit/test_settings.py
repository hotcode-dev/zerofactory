"""Unit tests for settings.py shared global settings definitions and parsing."""

from __future__ import annotations

import sqlite3
import unittest

import settings as S


class TestSettingsUnit(unittest.TestCase):
    """Test defaults, parsing, clamping, and fallbacks in settings.py."""

    def test_default_constants_and_keys_consistency(self):
        """Every key in SETTING_KEYS has a matching default value in DEFAULT_SETTING_VALUES."""
        for key in S.SETTING_KEYS:
            self.assertIn(key, S.DEFAULT_SETTING_VALUES)

        # Ensure types and values match defaults
        self.assertEqual(
            S.DEFAULT_SETTING_VALUES["max_active_tasks"],
            str(S.DEFAULT_MAX_ACTIVE_TASKS),
        )
        self.assertEqual(
            S.DEFAULT_SETTING_VALUES["max_concurrent_llm_workers"],
            str(S.DEFAULT_MAX_CONCURRENT_LLM_WORKERS),
        )
        self.assertEqual(S.DEFAULT_MAX_TURNS, 100)
        self.assertEqual(
            S.DEFAULT_SETTING_VALUES["max_turns"],
            str(S.DEFAULT_MAX_TURNS),
        )
        self.assertEqual(S.DEFAULT_ACTIVITY_RETENTION_DAYS, 7)
        self.assertEqual(S.DEFAULT_DONE_ARCHIVE_DAYS, 7)
        self.assertEqual(
            S.DEFAULT_SETTING_VALUES["activity_retention_days"],
            str(S.DEFAULT_ACTIVITY_RETENTION_DAYS),
        )
        self.assertEqual(
            S.DEFAULT_SETTING_VALUES["done_archive_days"],
            str(S.DEFAULT_DONE_ARCHIVE_DAYS),
        )
        self.assertEqual(
            S.DEFAULT_SETTING_VALUES["task_timeout_seconds"],
            str(S.DEFAULT_TASK_TIMEOUT_SECONDS),
        )
        self.assertEqual(
            S.DEFAULT_SETTING_VALUES["inactivity_timeout_seconds"],
            str(S.DEFAULT_INACTIVITY_TIMEOUT_SECONDS),
        )
        self.assertEqual(
            S.DEFAULT_SETTING_VALUES["precommit_timeout_seconds"],
            str(S.DEFAULT_PRECOMMIT_TIMEOUT_SECONDS),
        )
        self.assertEqual(
            S.DEFAULT_SETTING_VALUES["enable_cron_scheduler"],
            "true" if S.DEFAULT_ENABLE_CRON_SCHEDULER else "false",
        )
        self.assertEqual(
            S.DEFAULT_SETTING_VALUES["auto_record_memory"],
            "true" if S.DEFAULT_AUTO_RECORD_MEMORY else "false",
        )
        self.assertNotIn("mem0_enabled", S.SETTING_KEYS)
        self.assertFalse(any(k.startswith("mem0_") for k in S.SETTING_KEYS))

    def test_load_settings_missing_table_returns_defaults(self):
        """When settings table is absent, load_settings returns module defaults."""
        conn = sqlite3.connect(":memory:")
        res = S.load_settings(conn)
        self.assertEqual(res["max_active_tasks"], S.DEFAULT_MAX_ACTIVE_TASKS)
        self.assertEqual(
            res["max_concurrent_llm_workers"], S.DEFAULT_MAX_CONCURRENT_LLM_WORKERS
        )
        self.assertEqual(res["max_turns"], S.DEFAULT_MAX_TURNS)
        self.assertEqual(
            res["activity_retention_days"], S.DEFAULT_ACTIVITY_RETENTION_DAYS
        )
        self.assertEqual(res["done_archive_days"], S.DEFAULT_DONE_ARCHIVE_DAYS)
        self.assertEqual(res["task_timeout_seconds"], S.DEFAULT_TASK_TIMEOUT_SECONDS)
        self.assertEqual(
            res["inactivity_timeout_seconds"], S.DEFAULT_INACTIVITY_TIMEOUT_SECONDS
        )
        self.assertEqual(
            res["precommit_timeout_seconds"], S.DEFAULT_PRECOMMIT_TIMEOUT_SECONDS
        )
        self.assertEqual(res["enable_cron_scheduler"], S.DEFAULT_ENABLE_CRON_SCHEDULER)
        self.assertEqual(res["auto_record_memory"], S.DEFAULT_AUTO_RECORD_MEMORY)
        self.assertNotIn("mem0_enabled", res)
        conn.close()

    def test_load_settings_clamping_and_coercion(self):
        """Negative or zero values are clamped to their lower bounds."""
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
        conn.executemany(
            "INSERT INTO settings VALUES (?, ?)",
            [
                ("max_active_tasks", "-5"),
                ("max_concurrent_llm_workers", "0"),
                ("max_turns", "0"),
                ("activity_retention_days", "0"),
                ("done_archive_days", "-3"),
                ("task_timeout_seconds", "-100"),
                ("inactivity_timeout_seconds", "0"),
                ("precommit_timeout_seconds", "-5"),
                ("enable_cron_scheduler", "1"),
                ("auto_record_memory", "yes"),
            ],
        )
        conn.commit()

        res = S.load_settings(conn)
        # Clamped to >= 1
        self.assertEqual(res["max_active_tasks"], 1)
        self.assertEqual(res["max_concurrent_llm_workers"], 1)
        self.assertEqual(res["max_turns"], 1)
        self.assertEqual(res["activity_retention_days"], 1)
        # Clamped to >= 0 (0 disables Done archiving)
        self.assertEqual(res["done_archive_days"], 0)
        self.assertEqual(res["task_timeout_seconds"], 1)
        self.assertEqual(res["inactivity_timeout_seconds"], 1)
        self.assertEqual(res["precommit_timeout_seconds"], 1)
        # Boolean parsing
        self.assertTrue(res["enable_cron_scheduler"])
        self.assertTrue(res["auto_record_memory"])
        conn.close()

    def test_load_settings_boolean_falsy(self):
        """Falsy string representations parse to False."""
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
        conn.executemany(
            "INSERT INTO settings VALUES (?, ?)",
            [
                ("enable_cron_scheduler", "0"),
                ("auto_record_memory", "no"),
            ],
        )
        conn.commit()

        res = S.load_settings(conn)
        self.assertFalse(res["enable_cron_scheduler"])
        self.assertFalse(res["auto_record_memory"])
        conn.close()

    def test_load_settings_summary_and_analytics_fields(self):
        """Cron-owned summary/analytics keys and removed Langfuse keys are absent from load_settings."""
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
        conn.executemany(
            "INSERT INTO settings VALUES (?, ?)",
            [
                ("overview_summary_enabled", "false"),
                ("overview_summary_interval_hours", "12"),
                ("session_analytics_enabled", "true"),
                ("session_analytics_interval_hours", "200"),
                ("langfuse_enabled", "true"),
            ],
        )
        conn.commit()

        res = S.load_settings(conn)
        self.assertNotIn("overview_summary_enabled", res)
        self.assertNotIn("session_analytics_enabled", res)
        self.assertNotIn("overview_summary_interval_hours", res)
        self.assertNotIn("session_analytics_interval_hours", res)
        self.assertNotIn("langfuse_enabled", res)
        conn.close()


if __name__ == "__main__":
    unittest.main()

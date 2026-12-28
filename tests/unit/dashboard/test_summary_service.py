"""Unit tests for dashboard/summary_service.py and /summaries & /cron integration."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from dashboard import db as zf_db
from dashboard import summary_service as SS
from dashboard.routes import router as zf_router


def _init_temp_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "zerofactory.db"
    zf_db._DB_INITIALIZED_PATHS.clear()
    with patch.dict("os.environ", {"ZEROFACTORY_DB": str(db_file)}):
        zf_db.init_db(force=True)
    return db_file


def _create_mock_state_db(path: Path, sessions: list[dict]) -> Path:
    conn = sqlite3.connect(str(path))
    conn.execute(
        """
        CREATE TABLE sessions (
            id TEXT PRIMARY KEY,
            model TEXT,
            cwd TEXT,
            title TEXT,
            started_at REAL,
            ended_at REAL,
            last_activity_at REAL,
            input_tokens INTEGER DEFAULT 0,
            output_tokens INTEGER DEFAULT 0,
            cache_read_tokens INTEGER DEFAULT 0,
            cache_write_tokens INTEGER DEFAULT 0,
            reasoning_tokens INTEGER DEFAULT 0,
            message_count INTEGER DEFAULT 0,
            tool_call_count INTEGER DEFAULT 0,
            end_reason TEXT DEFAULT ''
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT,
            role TEXT,
            tool_name TEXT,
            content TEXT
        )
        """
    )
    for s in sessions:
        conn.execute(
            """
            INSERT INTO sessions (
                id, model, cwd, title, started_at, ended_at, last_activity_at,
                input_tokens, output_tokens, cache_read_tokens, cache_write_tokens,
                reasoning_tokens, message_count, tool_call_count, end_reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                s["id"],
                s.get("model", "test-model"),
                s.get("cwd", ""),
                s.get("title", ""),
                s["started_at"],
                s.get("ended_at", s["started_at"] + 60),
                s.get("last_activity_at", s["started_at"] + 60),
                s.get("input_tokens", 0),
                s.get("output_tokens", 0),
                s.get("cache_read_tokens", 0),
                s.get("cache_write_tokens", 0),
                s.get("reasoning_tokens", 0),
                s.get("message_count", 4),
                s.get("tool_call_count", 2),
                s.get("end_reason", "completed"),
            ),
        )
        for m in s.get("messages", []):
            conn.execute(
                "INSERT INTO messages (session_id, role, tool_name, content) VALUES (?, ?, ?, ?)",
                (
                    s["id"],
                    m.get("role", "tool"),
                    m.get("tool_name", "terminal"),
                    m.get("content", ""),
                ),
            )
    conn.commit()
    conn.close()
    return path


def test_migration_0008_creates_tables_and_removes_langfuse_keys(tmp_path: Path):
    db_file = _init_temp_db(tmp_path)
    with sqlite3.connect(str(db_file)) as conn:
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert "cron_runs" in tables
        assert "summary_reports" in tables
        lf_rows = conn.execute(
            "SELECT key FROM settings WHERE key LIKE 'langfuse_%'"
        ).fetchall()
        assert lf_rows == []


def test_deterministic_overview_summary_stats_task_links_and_board_filter(
    tmp_path: Path,
):
    db_file = _init_temp_db(tmp_path)
    now = int(time.time())

    builder_state = _create_mock_state_db(
        tmp_path / "builder_state.db",
        [
            {
                "id": "sess-b1",
                "cwd": "/home/u/.zerofactory/workspaces/alpha/worktrees/zf-alp-111111/repo",
                "title": "Task ID: zf-alp-111111",
                "started_at": now - 1200,
                "input_tokens": 10000,
                "output_tokens": 2500,
                "cache_read_tokens": 4000,
                "reasoning_tokens": 500,
            },
            {
                "id": "sess-b2",
                "cwd": "/tmp/unattributed",
                "title": "General run",
                "started_at": now - 600,
                "input_tokens": 3000,
                "output_tokens": 1000,
            },
        ],
    )

    def fake_state_db(prof: str):
        return builder_state if prof == "zf-builder" else None

    with patch.dict("os.environ", {"ZEROFACTORY_DB": str(db_file)}):
        with zf_db.get_db_conn() as conn:
            conn.execute(
                "INSERT INTO boards (slug, description, created_at, updated_at) VALUES ('alpha', '', ?, ?)",
                (now - 5000, now - 5000),
            )
            conn.execute(
                "INSERT INTO boards (slug, description, created_at, updated_at) VALUES ('beta', '', ?, ?)",
                (now - 5000, now - 5000),
            )
            # Completed in window on alpha
            conn.execute(
                """
                INSERT INTO tasks (id, board_slug, title, status, assignee, priority, created_at, updated_at)
                VALUES ('zf-alp-111111', 'alpha', 'Ship overview cron', 'done', 'zf-builder', 'P1', ?, ?)
                """,
                (now - 3600, now - 300),
            )
            # Blocked (needs human) on beta
            conn.execute(
                """
                INSERT INTO tasks (id, board_slug, title, status, assignee, priority, created_at, updated_at)
                VALUES ('zf-bet-222222', 'beta', 'Fix flaky test', 'blocked', 'human', 'P2', ?, ?)
                """,
                (now - 2000, now - 100),
            )
            # Record meaningful cron runs (2 scans + 1 openwiki + 1 watchdog which should be ignored)
            SS.record_cron_run(
                conn,
                "zero-factory-improvement-scanner-alpha",
                "scanner",
                board_slug="alpha",
                now=now - 1000,
            )
            SS.record_cron_run(
                conn,
                "zero-factory-po-ideation-beta",
                "po_ideation",
                board_slug="beta",
                now=now - 900,
            )
            SS.record_cron_run(
                conn,
                "zero-factory-openwiki-update-alpha",
                "openwiki",
                board_slug="alpha",
                now=now - 800,
            )
            SS.record_cron_run(
                conn, "zero-factory-task-queue-check", "core", now=now - 60
            )
            conn.commit()

            with patch.object(
                SS, "_resolve_profile_state_db_dyn", side_effect=fake_state_db
            ):
                report = SS.generate_overview_summary(
                    conn, window_hours=24, now=now, persist=True
                )
            conn.commit()

    assert report["kind"] == "overview_summary"
    assert report["model"] is None
    assert report["stats"]["scans_count"] == 2
    # 2 scans + 1 openwiki + 1 overview_summary itself = 4 (watchdog 'core' excluded)
    assert report["stats"]["cron_runs_count"] == 4
    assert report["stats"]["tokens"]["input_tokens"] == 13000
    assert report["stats"]["tokens"]["output_tokens"] == 3500
    assert report["stats"]["tokens"]["total_tokens"] == 16500
    assert report["stats"]["tokens"]["cache_read_tokens"] == 4000
    assert report["stats"]["tokens"]["reasoning_tokens"] == 500
    assert "[zf-alp-111111](task://zf-alp-111111)" in report["summary_markdown"]
    assert "[zf-bet-222222](task://zf-bet-222222)" in report["summary_markdown"]

    # Board-filtered projection for alpha uses alpha's attributed tokens & tasks
    alpha_view = SS.filter_overview_report_for_board(report, "alpha")
    assert alpha_view["board_scope"] == "alpha"
    assert alpha_view["tokens_scope"] == "board"
    assert alpha_view["stats"]["tokens"]["total_tokens"] == 12500
    assert alpha_view["stats"]["scans_count"] == 1
    assert alpha_view["stats"]["task_counts"]["completed"] == 1
    assert alpha_view["stats"]["task_counts"]["needs_human"] == 0

    # Board-filtered projection for beta falls back to global tokens (beta had 0 attributed tokens)
    beta_view = SS.filter_overview_report_for_board(report, "beta")
    assert beta_view["board_scope"] == "beta"
    assert beta_view["tokens_scope"] == "global"
    assert beta_view["stats"]["tokens"]["total_tokens"] == 16500
    assert beta_view["stats"]["task_counts"]["needs_human"] == 1


def test_session_analytics_wake_gate_and_platform_board_findings(tmp_path: Path):
    db_file = _init_temp_db(tmp_path)
    now = int(time.time())

    builder_state = _create_mock_state_db(
        tmp_path / "builder_analytics.db",
        [
            {
                "id": "sess-hot-1",
                "cwd": "/home/u/.zerofactory/workspaces/checkout/worktrees/zf-chk-aaa111/api",
                "title": "Task ID: zf-chk-aaa111",
                "started_at": now - 1800,
                "input_tokens": 250000,
                "output_tokens": 18000,
                "cache_read_tokens": 100000,
                "message_count": 72,
                "tool_call_count": 55,
                "messages": [
                    {
                        "role": "tool",
                        "tool_name": "terminal",
                        "content": "Error: pytest command not found (exit code 127)",
                    }
                ],
            }
        ],
    )

    mock_llm_response = {
        "headline": "Checkout board builders burn setup turns installing pytest.",
        "summary_markdown": "- Add `.zerofactory/prestart.sh` for [zf-chk-aaa111](task://zf-chk-aaa111).",
        "findings": [
            {
                "title": "Add .zerofactory/prestart.sh to hydrate Python venv for checkout",
                "scope": "board",
                "board_slug": "checkout",
                "category": "deterministic_script",
                "severity": "high",
                "problem": "Builder hit command not found on pytest",
                "evidence": "sess-hot-1 burned 268k tokens",
                "suggested_fix": "Create .zerofactory/prestart.sh running uv sync --frozen",
                "task_ids": ["zf-chk-aaa111"],
                "session_ids": ["sess-hot-1"],
            },
            {
                "title": "Trim repetitive tool output in dispatcher retry prompts",
                "scope": "platform",
                "board_slug": None,
                "category": "zerofactory_platform",
                "severity": "medium",
                "problem": "Retry prompts repeat full logs",
                "evidence": "High input token growth across retries",
                "suggested_fix": "Cap failure tail to last 80 lines",
                "task_ids": [],
                "session_ids": ["sess-hot-1"],
            },
        ],
    }

    with patch.dict("os.environ", {"ZEROFACTORY_DB": str(db_file)}):
        with zf_db.get_db_conn() as conn:
            conn.execute(
                "INSERT INTO boards (slug, description, created_at, updated_at) VALUES ('checkout', '', ?, ?)",
                (now - 5000, now - 5000),
            )
            conn.execute(
                """
                INSERT INTO tasks (id, board_slug, title, status, assignee, priority, created_at, updated_at)
                VALUES ('zf-chk-aaa111', 'checkout', 'Add refund endpoint', 'running', 'zf-builder', 'P1', ?, ?)
                """,
                (now - 2000, now - 100),
            )
            conn.commit()

            # Default disabled wake-gate
            ok, reason = SS.evaluate_session_analytics_wake_gate(conn.cursor(), now)
            assert not ok
            assert reason == "disabled"

            # Enable, test no_new_sessions when no state DBs exist
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES ('session_analytics_enabled', 'true', ?)",
                (now,),
            )
            conn.commit()
            with patch.object(SS, "_resolve_profile_state_db_dyn", return_value=None):
                ok_empty, reason_empty = SS.evaluate_session_analytics_wake_gate(
                    conn.cursor(), now
                )
                assert not ok_empty
                assert reason_empty == "no_new_sessions"

            # Now run with mock state DB + mocked LLM call
            with (
                patch.object(
                    SS,
                    "_resolve_profile_state_db_dyn",
                    side_effect=lambda p: builder_state if p == "zf-builder" else None,
                ),
                patch.object(
                    SS,
                    "_call_analytics_llm",
                    return_value=(mock_llm_response, "test-analyst-model"),
                ),
            ):
                res = SS.run_session_analytics(
                    conn, window_hours=24, now=now, persist=True
                )
                conn.commit()

            assert res["ok"] is True
            rep = res["report"]
            assert rep["kind"] == "session_analytics"
            assert rep["model"] == "test-analyst-model"
            findings = rep["payload"]["findings"]
            assert len(findings) == 2
            assert findings[0]["scope"] == "board"
            assert findings[0]["board_slug"] == "checkout"
            assert findings[1]["scope"] == "platform"
            assert findings[1]["board_slug"] is None

            # Verify cron_runs recorded
            cnt = conn.execute(
                "SELECT COUNT(*) FROM cron_runs WHERE category = 'session_analytics'"
            ).fetchone()[0]
            assert cnt == 1


def test_summaries_and_cron_api_routes(tmp_path: Path):
    db_file = _init_temp_db(tmp_path)
    app = FastAPI()
    app.include_router(zf_router, prefix="/api/plugins/zerofactory")
    client = TestClient(app)

    with (
        patch.dict("os.environ", {"ZEROFACTORY_DB": str(db_file)}),
        patch.object(SS, "_resolve_profile_state_db_dyn", return_value=None),
    ):
        # 1. Both new core jobs listed in /cron
        cron_res = client.get("/api/plugins/zerofactory/cron")
        assert cron_res.status_code == 200
        job_ids = {j["id"] for j in cron_res.json()["jobs"]}
        assert SS.OVERVIEW_SUMMARY_JOB_ID in job_ids
        assert SS.SESSION_ANALYTICS_JOB_ID in job_ids

        # 2. Update interval via /cron/{id}
        upd = client.put(
            f"/api/plugins/zerofactory/cron/{SS.OVERVIEW_SUMMARY_JOB_ID}",
            json={"enabled": True, "interval_hours": 12},
        )
        assert upd.status_code == 200
        st = client.get("/api/plugins/zerofactory/settings").json()["settings"]
        assert st["overview_summary_interval_hours"] == 12

        # 3. Run overview summary via /summaries/overview/run and read back from /summaries
        run_res = client.post(
            "/api/plugins/zerofactory/summaries/overview/run", json={}
        )
        assert run_res.status_code == 200
        assert run_res.json()["report"]["window_hours"] == 12

        list_res = client.get("/api/plugins/zerofactory/summaries")
        assert list_res.status_code == 200
        data = list_res.json()
        assert data["total"] >= 1
        assert data["latest_overview"] is not None

        # 4. Toggle overview summary off via /settings and verify /summaries/latest reports enabled=False
        off_res = client.patch(
            "/api/plugins/zerofactory/settings",
            json={"overview_summary_enabled": False},
        )
        assert off_res.status_code == 200
        latest = client.get("/api/plugins/zerofactory/summaries/latest").json()
        assert latest["enabled"] is False

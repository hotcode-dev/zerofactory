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
        with zf_db.get_db_conn() as conn:
            now = int(time.time())
            conn.execute(
                "INSERT INTO boards (slug, description, created_at, updated_at) VALUES ('alpha', '', ?, ?)",
                (now, now),
            )
            conn.commit()

        # 1. Core overview job + per-board analytics job listed in /cron
        cron_res = client.get("/api/plugins/zerofactory/cron")
        assert cron_res.status_code == 200
        jobs = cron_res.json()["jobs"]
        job_ids = {j["id"] for j in jobs}
        assert SS.OVERVIEW_SUMMARY_JOB_ID in job_ids
        assert SS.session_analytics_job_id("alpha") in job_ids
        sa_job = next(
            j for j in jobs if j["id"] == SS.session_analytics_job_id("alpha")
        )
        assert sa_job["category"] == "session_analytics"
        assert sa_job["board_slug"] == "alpha"
        assert sa_job["enabled"] is False

        # 2. Toggle alpha board analytics on via /cron/{id}/toggle
        t_on = client.post(
            f"/api/plugins/zerofactory/cron/{SS.session_analytics_job_id('alpha')}/toggle",
            json={"enabled": True},
        )
        assert t_on.status_code == 200
        cron_after_toggle = client.get("/api/plugins/zerofactory/cron").json()["jobs"]
        sa_toggled = next(
            j
            for j in cron_after_toggle
            if j["id"] == SS.session_analytics_job_id("alpha")
        )
        assert sa_toggled["enabled"] is True
        assert sa_toggled["interval_hours"] == 24
        assert sa_toggled["custom_config"] is True

        # 3. Override alpha board interval via /cron/{id}, then reset back to default (disabled, 24h)
        b_upd = client.put(
            f"/api/plugins/zerofactory/cron/{SS.session_analytics_job_id('alpha')}",
            json={"enabled": True, "interval_hours": 48},
        )
        assert b_upd.status_code == 200
        cron_after_override = client.get("/api/plugins/zerofactory/cron").json()["jobs"]
        sa_custom = next(
            j
            for j in cron_after_override
            if j["id"] == SS.session_analytics_job_id("alpha")
        )
        assert sa_custom["interval_hours"] == 48
        assert sa_custom["custom_config"] is True

        rst = client.post(
            f"/api/plugins/zerofactory/cron/{SS.session_analytics_job_id('alpha')}/reset"
        )
        assert rst.status_code == 200
        cron_after_reset = client.get("/api/plugins/zerofactory/cron").json()["jobs"]
        sa_reset = next(
            j
            for j in cron_after_reset
            if j["id"] == SS.session_analytics_job_id("alpha")
        )
        assert sa_reset["enabled"] is False
        assert sa_reset["interval_hours"] == 24
        assert sa_reset["custom_config"] is False

        # 4. Update overview interval via /cron/{id} (configured in Cron, not global /settings)
        upd = client.put(
            f"/api/plugins/zerofactory/cron/{SS.OVERVIEW_SUMMARY_JOB_ID}",
            json={"enabled": True, "interval_hours": 12},
        )
        assert upd.status_code == 200
        cron_after_ov = client.get("/api/plugins/zerofactory/cron").json()["jobs"]
        ov_job = next(j for j in cron_after_ov if j["id"] == SS.OVERVIEW_SUMMARY_JOB_ID)
        assert ov_job["interval_hours"] == 12
        st = client.get("/api/plugins/zerofactory/settings").json()["settings"]
        assert "overview_summary_enabled" not in st
        assert "session_analytics_enabled" not in st
        assert "overview_summary_interval_hours" not in st
        assert "session_analytics_interval_hours" not in st

        # 5. Run overview summary via /summaries/overview/run and read back from /summaries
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

        # 6. Pause overview summary via /cron/{id}/toggle and verify /summaries/latest reports enabled=False
        off_res = client.post(
            f"/api/plugins/zerofactory/cron/{SS.OVERVIEW_SUMMARY_JOB_ID}/toggle",
            json={"enabled": False},
        )
        assert off_res.status_code == 200
        latest = client.get("/api/plugins/zerofactory/summaries/latest").json()
        assert latest["enabled"] is False


def test_session_analytics_works_on_legacy_tasks_table_without_blocked_reason(
    tmp_path: Path,
):
    """Regression: pre-0001 production DBs lack tasks.blocked_reason; analytics must not 500."""
    db_file = _init_temp_db(tmp_path)
    now = int(time.time())

    # Recreate tasks table without blocked_reason (matching legacy production schema)
    with sqlite3.connect(str(db_file)) as conn:
        conn.execute("DROP TABLE tasks")
        conn.execute(
            """
            CREATE TABLE tasks (
                id TEXT PRIMARY KEY,
                board_slug TEXT,
                repo_alias TEXT,
                title TEXT,
                description TEXT,
                status TEXT,
                assignee TEXT,
                priority TEXT,
                workspace_path TEXT,
                workspace_kind TEXT,
                branch_name TEXT,
                pr_url TEXT,
                tenant TEXT,
                skills TEXT,
                tags TEXT,
                metadata TEXT DEFAULT '{}',
                created_at INTEGER,
                updated_at INTEGER
            )
            """
        )
        conn.execute(
            "INSERT INTO boards (slug, description, created_at, updated_at) VALUES ('legacy', '', ?, ?)",
            (now - 5000, now - 5000),
        )
        conn.execute(
            """
            INSERT INTO tasks (id, board_slug, title, status, assignee, priority, created_at, updated_at)
            VALUES ('zf-leg-112233', 'legacy', 'Legacy schema task', 'done', 'zf-builder', 'P2', ?, ?)
            """,
            (now - 1000, now - 100),
        )
        conn.commit()

    app = FastAPI()
    app.include_router(zf_router, prefix="/api/plugins/zerofactory")
    client = TestClient(app)

    mock_llm = {
        "headline": "Legacy schema analyzed cleanly.",
        "summary_markdown": "- No regressions on legacy DB.",
        "findings": [],
    }
    with (
        patch.dict("os.environ", {"ZEROFACTORY_DB": str(db_file)}),
        patch.object(SS, "_resolve_profile_state_db_dyn", return_value=None),
        patch.object(
            SS,
            "_call_analytics_llm",
            return_value=(mock_llm, "test-model"),
        ),
    ):
        res = client.post(
            "/api/plugins/zerofactory/summaries/analytics/run",
            json={"board_slug": "legacy", "force": True, "inline": True},
        )
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["ok"] is True
        assert data["report"]["headline"] == "Legacy schema analyzed cleanly."


def test_per_board_analytics_task_lifecycle_record_and_feature_request(tmp_path: Path):
    """Per-board analytics creates zf-orchestrator task, records report, dedupes findings, and files feature requests."""
    db_file = _init_temp_db(tmp_path)
    now = int(time.time())
    app = FastAPI()
    app.include_router(zf_router, prefix="/api/plugins/zerofactory")
    client = TestClient(app)

    with (
        patch.dict(
            "os.environ",
            {"ZEROFACTORY_DB": str(db_file), "ZEROFACTORY_SKIP_DISPATCHER": "1"},
        ),
        patch.object(SS, "_resolve_profile_state_db_dyn", return_value=None),
    ):
        with zf_db.get_db_conn() as conn:
            conn.execute(
                "INSERT INTO boards (slug, description, created_at, updated_at) VALUES ('payments', '', ?, ?)",
                (now - 3600, now - 3600),
            )
            conn.execute(
                "INSERT INTO board_repositories (board_slug, repo_alias, git_url, target_branch, created_at, updated_at) VALUES ('payments', 'payments', 'https://github.com/org/payments.git', 'main', ?, ?)",
                (now - 3600, now - 3600),
            )
            conn.commit()

        # 1. Queue per-board analytics task via /summaries/analytics/run
        run_res = client.post(
            "/api/plugins/zerofactory/summaries/analytics/run",
            json={"board_slug": "payments", "window_hours": 24},
        )
        assert run_res.status_code == 200, run_res.text
        rdata = run_res.json()
        assert rdata["ok"] is True
        assert rdata["created"] is True
        assert rdata["queued"] is True
        task_id = rdata["task_id"]
        assert rdata["assignee"] == "zf-orchestrator"
        assert rdata["status"] == "todo"

        # 2. Second click while active is idempotent (deduped)
        dup_res = client.post(
            "/api/plugins/zerofactory/summaries/analytics/run",
            json={"board_slug": "payments"},
        )
        assert dup_res.status_code == 200
        assert dup_res.json()["skipped"] is True
        assert dup_res.json()["task_id"] == task_id

        # 3. GET /summaries exposes the active analytics task
        sum_res = client.get("/api/plugins/zerofactory/summaries?board=payments")
        assert sum_res.status_code == 200
        assert sum_res.json()["session_analytics_running"] is True
        assert len(sum_res.json()["active_analytics_tasks"]) == 1
        assert sum_res.json()["active_analytics_tasks"][0]["task_id"] == task_id

        # 4. Auto-creating a P3 follow-up finding parks in Human: triage and dedupes
        f1 = client.post(
            "/api/plugins/zerofactory/tasks",
            json={
                "title": "Add .zerofactory/prestart.sh for payments",
                "description": "Hydrate venv before builder starts",
                "board_slug": "payments",
                "status": "todo",
                "assignee": "zf-builder",
                "priority": "P1",
                "metadata": {"source": "session_analytics_finding"},
            },
        )
        assert f1.status_code == 200, f1.text
        f1_id = f1.json()["id"]
        f1_task = client.get(f"/api/plugins/zerofactory/tasks/{f1_id}").json()["task"]
        assert f1_task["status"] == "triage"
        assert f1_task["assignee"] == "human"
        assert f1_task["priority"] == "P3"

        f1_dup = client.post(
            "/api/plugins/zerofactory/tasks",
            json={
                "title": "Add .zerofactory/prestart.sh for payments",
                "description": "Duplicate",
                "board_slug": "payments",
                "metadata": {"source": "session_analytics_finding"},
            },
        )
        assert f1_dup.status_code == 409

        # 5. Feature request respects global auto_create_github_issues (off -> local only, never blocks task)
        fr_local = client.post(
            f"/api/plugins/zerofactory/tasks/{task_id}/request-feature",
            json={
                "title": "Add terminal error loop guard in dispatcher",
                "body": "Repeated failing commands burned 177 tool calls",
                "actor": "zf-orchestrator",
            },
        )
        assert fr_local.status_code == 200, fr_local.text
        assert fr_local.json()["issue_created"] is False
        # Task must NOT be blocked by request-feature
        t_after_local_raw = client.get(
            f"/api/plugins/zerofactory/tasks/{task_id}"
        ).json()
        t_after_local = t_after_local_raw.get("task") or t_after_local_raw
        assert t_after_local["status"] == "todo"

        # 6. Enable auto_create_github_issues -> publishes sanitized [Feature]: issue with enhancement,zerofactory labels
        client.patch(
            "/api/plugins/zerofactory/settings",
            json={"auto_create_github_issues": True},
        )
        gh_calls = []

        def fake_subprocess_run(cmd, **kwargs):
            gh_calls.append(cmd)

            class _Res:
                returncode = 0
                stdout = (
                    "[]"
                    if "list" in cmd
                    else "https://github.com/hotcode-dev/zerofactory/issues/999\n"
                )
                stderr = ""

            return _Res()

        with patch("subprocess.run", side_effect=fake_subprocess_run):
            fr_gh = client.post(
                f"/api/plugins/zerofactory/tasks/{task_id}/request-feature",
                json={
                    "title": "Add terminal error loop guard in dispatcher",
                    "body": "Leaked key sk-1234567890abcdefghijklmno in trace",
                    "actor": "zf-orchestrator",
                },
            )
        assert fr_gh.status_code == 200, fr_gh.text
        fr_data = fr_gh.json()
        assert fr_data["issue_created"] is True
        assert (
            fr_data["issue_url"]
            == "https://github.com/hotcode-dev/zerofactory/issues/999"
        )
        create_cmd = [c for c in gh_calls if "create" in c][0]
        assert "[Feature]: Add terminal error loop guard in dispatcher" in create_cmd
        assert "enhancement,zerofactory" in create_cmd
        body_arg = create_cmd[create_cmd.index("--body") + 1]
        assert "sk-1234567890abcdefghijklmno" not in body_arg
        assert "sk-***REDACTED***" in body_arg

        # 7. Record structured analytics report -> persisted to summary_reports + task comment
        rec_res = client.post(
            "/api/plugins/zerofactory/summaries/analytics/record",
            json={
                "task_id": task_id,
                "board_slug": "payments",
                "window_hours": 24,
                "headline": "Payments board ready for prestart.sh hydration.",
                "summary_markdown": "- Created follow-up task and feature request.",
                "findings": [
                    {
                        "title": "Add .zerofactory/prestart.sh for payments",
                        "scope": "board",
                        "board_slug": "payments",
                        "category": "deterministic_script",
                        "severity": "high",
                        "problem": "Missing prestart hydration",
                        "evidence": "High builder setup turns",
                        "suggested_fix": "Add .zerofactory/prestart.sh",
                        "created_task_id": f1_task["id"],
                    },
                    {
                        "title": "Add terminal error loop guard in dispatcher",
                        "scope": "platform",
                        "category": "zerofactory_platform",
                        "severity": "high",
                        "problem": "Repeated failing commands",
                        "evidence": "177 errors",
                        "suggested_fix": "Halt after N identical failures",
                        "issue_url": "https://github.com/hotcode-dev/zerofactory/issues/999",
                    },
                ],
            },
        )
        assert rec_res.status_code == 200, rec_res.text
        rep = rec_res.json()["report"]
        assert rep["payload"]["board_slug"] == "payments"
        assert rep["payload"]["task_id"] == task_id
        assert len(rep["payload"]["findings"]) == 2
        assert rep["payload"]["findings"][0]["created_task_id"] == f1_task["id"]
        assert (
            rep["payload"]["findings"][1]["issue_url"]
            == "https://github.com/hotcode-dev/zerofactory/issues/999"
        )

        # 8. Move analytics task running -> done as zf-orchestrator (closes terminally without PR packaging)
        run_mv = client.post(
            f"/api/plugins/zerofactory/tasks/{task_id}/move",
            json={"status": "running", "actor": "dispatcher"},
        )
        assert run_mv.status_code == 200, run_mv.text
        mv_res = client.post(
            f"/api/plugins/zerofactory/tasks/{task_id}/move",
            json={"status": "done", "actor": "zf-orchestrator"},
        )
        assert mv_res.status_code == 200, mv_res.text
        assert mv_res.json()["status"] == "done"

        # Active analytics tasks list is now empty
        sum_after = client.get(
            "/api/plugins/zerofactory/summaries?board=payments"
        ).json()
        assert sum_after["active_analytics_tasks"] == []
        assert any(r["id"] == rep["id"] for r in sum_after["reports"])


def test_session_analytics_digest_excludes_orphan_and_other_board_activity(
    tmp_path: Path,
):
    """Orphan task_activity rows and foreign-board friction must never leak into board digests."""
    db_file = _init_temp_db(tmp_path)
    now = int(time.time())
    with patch.dict("os.environ", {"ZEROFACTORY_DB": str(db_file)}):
        with sqlite3.connect(str(db_file)) as conn:
            conn.execute(
                "INSERT INTO boards (slug, description, created_at, updated_at) VALUES (?, ?, ?, ?)",
                ("board-a", "Board A", now, now),
            )
            conn.execute(
                "INSERT INTO boards (slug, description, created_at, updated_at) VALUES (?, ?, ?, ?)",
                ("board-b", "Board B", now, now),
            )
            conn.execute(
                "INSERT INTO tasks (id, title, status, assignee, priority, board_slug, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "zf-a-1",
                    "Task A",
                    "running",
                    "zf-builder",
                    "P2",
                    "board-a",
                    now - 60,
                    now,
                ),
            )
            conn.execute(
                "INSERT INTO tasks (id, title, status, assignee, priority, board_slug, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "zf-b-1",
                    "Task B",
                    "running",
                    "zf-builder",
                    "P2",
                    "board-b",
                    now - 60,
                    now,
                ),
            )
            # Valid board-a internal prestart error + board-b script failure
            conn.execute(
                "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, ?, ?, ?, ?)",
                (
                    "zf-a-1",
                    "dispatcher",
                    "prestart_internal_error",
                    "launch_error",
                    now - 30,
                ),
            )
            conn.execute(
                "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, ?, ?, ?, ?)",
                ("zf-b-1", "dispatcher", "prestart_failed", "exited 2", now - 20),
            )
            # Simulate legacy orphan row inserted with foreign_keys=OFF
            conn.execute("PRAGMA foreign_keys=OFF;")
            conn.execute(
                "INSERT INTO task_activity (task_id, actor, action, details, created_at) VALUES (?, ?, ?, ?, ?)",
                ("zf-bld-1", "dispatcher", "prestart_failed", "orphan leak", now - 10),
            )
            conn.commit()

        with (
            patch.object(SS, "_resolve_profile_state_db_dyn", return_value=None),
            sqlite3.connect(str(db_file)) as conn,
        ):
            conn.row_factory = sqlite3.Row
            digest_a = SS.build_session_analytics_digest(
                conn, now - 3600, now + 60, board_slug="board-a"
            )
            digest_all = SS.build_session_analytics_digest(
                conn, now - 3600, now + 60, board_slug="all"
            )

    assert digest_a["friction_by_action"] == {"prestart_internal_error": 1}
    assert all(s["task_id"] != "zf-bld-1" for s in digest_a["friction_samples"])
    assert all(s["board_slug"] == "board-a" for s in digest_a["friction_samples"])
    assert digest_all["friction_by_action"] == {
        "prestart_internal_error": 1,
        "prestart_failed": 1,
    }
    assert all(s["task_id"] != "zf-bld-1" for s in digest_all["friction_samples"])


def test_latest_summary_surfaces_analytics_only_when_improvements_available(
    tmp_path: Path,
):
    """GET /summaries/latest returns analytics_improvements iff the latest report has findings."""
    db_file = _init_temp_db(tmp_path)
    app = FastAPI()
    app.include_router(zf_router, prefix="/api/plugins/zerofactory")
    client = TestClient(app)
    now = int(time.time())

    with (
        patch.dict("os.environ", {"ZEROFACTORY_DB": str(db_file)}),
        patch.object(SS, "_resolve_profile_state_db_dyn", return_value=None),
    ):
        # 1. No analytics reports yet -> analytics_improvements is None
        res0 = client.get("/api/plugins/zerofactory/summaries/latest")
        assert res0.status_code == 200
        assert res0.json()["analytics_improvements"] is None

        with sqlite3.connect(str(db_file)) as conn:
            # Board A has an older report with 1 finding, then a newer report with 0 findings
            conn.execute(
                """
                INSERT INTO summary_reports
                    (kind, window_start, window_end, window_hours, headline, summary_markdown, stats_json, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "session_analytics",
                    now - 7200,
                    now - 3600,
                    24,
                    "Old A finding",
                    "Old",
                    "{}",
                    json.dumps(
                        {
                            "board_slug": "board-a",
                            "findings": [
                                {
                                    "title": "Old A fix",
                                    "scope": "board",
                                    "severity": "medium",
                                }
                            ],
                        }
                    ),
                    now - 3600,
                ),
            )
            conn.execute(
                """
                INSERT INTO summary_reports
                    (kind, window_start, window_end, window_hours, headline, summary_markdown, stats_json, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "session_analytics",
                    now - 3600,
                    now,
                    24,
                    "Board A clean",
                    "Clean",
                    "{}",
                    json.dumps({"board_slug": "board-a", "findings": []}),
                    now - 10,
                ),
            )
            # Board B has a latest report with 1 actionable finding
            conn.execute(
                """
                INSERT INTO summary_reports
                    (kind, window_start, window_end, window_hours, headline, summary_markdown, stats_json, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "session_analytics",
                    now - 3600,
                    now,
                    24,
                    "Board B improvement",
                    "Details",
                    "{}",
                    json.dumps(
                        {
                            "board_slug": "board-b",
                            "findings": [
                                {
                                    "title": "Add prestart hydration",
                                    "scope": "board",
                                    "board_slug": "board-b",
                                    "severity": "high",
                                }
                            ],
                        }
                    ),
                    now - 5,
                ),
            )
            conn.commit()

        # 2. Board A latest has 0 findings -> hidden (None)
        res_a = client.get("/api/plugins/zerofactory/summaries/latest?board=board-a")
        assert res_a.status_code == 200
        assert res_a.json()["analytics_improvements"] is None

        # 3. Board B latest has 1 finding -> surfaced
        res_b = client.get("/api/plugins/zerofactory/summaries/latest?board=board-b")
        assert res_b.status_code == 200
        imp_b = res_b.json()["analytics_improvements"]
        assert imp_b is not None
        assert imp_b["board_slug"] == "board-b"
        assert len(imp_b["findings"]) == 1
        assert imp_b["findings"][0]["title"] == "Add prestart hydration"

        # 4. Global ("all") view surfaces Board B's finding and drops Board A's superseded old finding
        res_all = client.get("/api/plugins/zerofactory/summaries/latest?board=all")
        assert res_all.status_code == 200
        imp_all = res_all.json()["analytics_improvements"]
        assert imp_all is not None
        assert [f["title"] for f in imp_all["findings"]] == ["Add prestart hydration"]
        assert imp_all["boards_with_improvements"] == ["board-b"]


def test_analytics_digest_structured_tool_errors_and_db_dedup(tmp_path: Path):
    """Structured JSON tool error parsing ignores Error:/FAILED text inside read_file
    source code, counts real JSON errors with samples, and deduplicates shared DB paths."""
    db_file = _init_temp_db(tmp_path)
    now = int(time.time())

    shared_state = _create_mock_state_db(
        tmp_path / "shared_state.db",
        [
            {
                "id": "sess-err-1",
                "cwd": "/home/u/.zerofactory/workspaces/alpha/worktrees/zf-alp-111111",
                "title": "Task ID: zf-alp-111111",
                "started_at": now - 1200,
                "input_tokens": 5000,
                "output_tokens": 1000,
                "cache_read_tokens": 10000,
                "message_count": 10,
                "tool_call_count": 6,
                "messages": [
                    {
                        "role": "tool",
                        "tool_name": "read_file",
                        "content": json.dumps(
                            {
                                "content": "throw new Error: FAILED with exit code 1",
                                "error": None,
                            }
                        ),
                    },
                    {
                        "role": "tool",
                        "tool_name": "read_file",
                        "content": json.dumps(
                            {
                                "content": "",
                                "error": "File not found: /missing/path.ts",
                            }
                        ),
                    },
                    {
                        "role": "tool",
                        "tool_name": "terminal",
                        "content": json.dumps(
                            {
                                "output": "ok\n",
                                "exit_code": 0,
                                "error": None,
                            }
                        ),
                    },
                    {
                        "role": "tool",
                        "tool_name": "terminal",
                        "content": json.dumps(
                            {
                                "output": "running tests...\nAssertionError: boom",
                                "exit_code": 1,
                                "error": None,
                            }
                        ),
                    },
                    {
                        "role": "tool",
                        "tool_name": "write_file",
                        "content": json.dumps(
                            {
                                "bytes_written": 100,
                                "lint": {
                                    "status": "error",
                                    "output": "npx timed out after 30s",
                                },
                            }
                        ),
                    },
                ],
            }
        ],
    )

    with patch.dict("os.environ", {"ZEROFACTORY_DB": str(db_file)}):
        with zf_db.get_db_conn() as conn:
            conn.execute(
                "INSERT INTO boards (slug, description, created_at, updated_at) VALUES ('alpha', '', ?, ?)",
                (now - 5000, now - 5000),
            )
            conn.commit()
            # Even if all 4 profiles point to the same fallback DB, it must only be counted once.
            with patch.object(
                SS, "_resolve_profile_state_db_dyn", return_value=shared_state
            ):
                digest = SS.build_session_analytics_digest(
                    conn, now - 3600, now, board_slug="alpha"
                )
                overview = SS.generate_overview_summary(
                    conn, window_hours=24, now=now, persist=False
                )

    assert digest["overview"]["total_sessions"] == 1
    assert digest["overview"]["total_tokens"] == 6000
    assert overview["stats"]["tokens"]["total_tokens"] == 6000
    assert digest["tool_error_counts"] == {
        "read_file": 1,
        "terminal": 1,
        "write_file": 1,
    }
    samples = digest["tool_error_samples"]
    assert any(
        s["tool"] == "read_file" and "File not found" in s["sample"] for s in samples
    )
    assert any(s["tool"] == "terminal" and "exit=1" in s["sample"] for s in samples)
    assert any(
        s["tool"] == "write_file" and "lint_error" in s["sample"] for s in samples
    )
    assert str(shared_state.resolve()) in digest["profile_state_dbs"].values()


def test_complete_cron_run_finalizes_running_row(tmp_path: Path):
    """Running cron_runs rows store NULL finished_at and complete_cron_run_standalone
    finalizes only the latest running row for that job."""
    db_file = _init_temp_db(tmp_path)
    now = int(time.time())

    assert SS.record_cron_run_standalone(
        "zero-factory-improvement-scanner-alpha",
        "scanner",
        board_slug="alpha",
        status="running",
        details="PID 1234",
        started_at=now - 120,
        finished_at=None,
        db_path=db_file,
    )
    with sqlite3.connect(str(db_file)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM cron_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        assert row["status"] == "running"
        assert row["finished_at"] is None

    assert SS.complete_cron_run_standalone(
        "zero-factory-improvement-scanner-alpha",
        "scanner",
        board_slug="alpha",
        status="ok",
        details="filed",
        finished_at=now,
        db_path=db_file,
    )
    with sqlite3.connect(str(db_file)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM cron_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        assert row["status"] == "ok"
        assert row["details"] == "filed"
        assert row["finished_at"] == now

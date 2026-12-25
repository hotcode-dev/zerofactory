"""Unit tests for per-board quality_mode policy, worker spawning, review cap, scheduler observability, and idle scanner isolation."""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from dispatcher.config import (
    get_board_quality_mode,
    resolve_max_review_rounds,
    resolve_thorough_worker_overrides,
    resolve_worker_max_turns,
    resolve_worker_reasoning_override,
)
from dispatcher.worker_spawner import spawn_agent_worker
from paths import normalize_quality_mode


class TestQualityModePolicyHelpers:
    def test_normalize_quality_mode(self):
        assert normalize_quality_mode("default") == "default"
        assert normalize_quality_mode("thorough") == "thorough"
        assert normalize_quality_mode("  THOROUGH ") == "thorough"
        assert normalize_quality_mode("fast") == "default"
        assert normalize_quality_mode("") == "default"
        assert normalize_quality_mode(None) == "default"
        assert normalize_quality_mode(123) == "default"

    def test_get_board_quality_mode_and_minimal_db_fallback(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        # Minimal DB without quality_mode column -> falls back to "default"
        conn.execute("CREATE TABLE boards (slug TEXT PRIMARY KEY, automerge INTEGER)")
        conn.execute("INSERT INTO boards VALUES ('legacy-board', 1)")
        assert get_board_quality_mode(conn, "legacy-board") == "default"
        assert get_board_quality_mode(conn, None) == "default"

        # Upgraded DB with quality_mode column
        conn.execute(
            "ALTER TABLE boards ADD COLUMN quality_mode TEXT NOT NULL DEFAULT 'default'"
        )
        conn.execute(
            "UPDATE boards SET quality_mode = 'thorough' WHERE slug = 'legacy-board'"
        )
        assert get_board_quality_mode(conn, "legacy-board") == "thorough"
        assert get_board_quality_mode(conn, "missing-board") == "default"
        conn.close()

    def test_resolve_max_review_rounds(self, monkeypatch):
        monkeypatch.delenv("ZEROFACTORY_MAX_REVIEW_ROUNDS", raising=False)
        assert resolve_max_review_rounds("default") == 2
        assert resolve_max_review_rounds("thorough") == 3
        assert resolve_max_review_rounds(None) == 2

        # Explicit positive integer env var beats board mode
        monkeypatch.setenv("ZEROFACTORY_MAX_REVIEW_ROUNDS", "5")
        assert resolve_max_review_rounds("default") == 5
        assert resolve_max_review_rounds("thorough") == 5

        # Invalid/non-positive/blank env vars fall back to board policy (0 must NOT clamp to 1)
        for bad in ("", "   ", "0", "-1", "abc"):
            monkeypatch.setenv("ZEROFACTORY_MAX_REVIEW_ROUNDS", bad)
            assert resolve_max_review_rounds("default") == 2
            assert resolve_max_review_rounds("thorough") == 3

    def test_resolve_worker_max_turns(self, tmp_path: Path):
        missing_db = tmp_path / "missing.db"
        # Uniform global default (100) across all modes and roles when unset in DB
        assert (
            resolve_worker_max_turns("default", "zf-builder", db_path=missing_db) == 100
        )
        assert (
            resolve_worker_max_turns("default", "zf-builder", 50, db_path=missing_db)
            == 100
        )
        assert (
            resolve_worker_max_turns("thorough", "zf-orchestrator", db_path=missing_db)
            == 100
        )
        assert (
            resolve_worker_max_turns("thorough", "zf-builder", 200, db_path=missing_db)
            == 100
        )
        assert (
            resolve_worker_max_turns("thorough", "unknown-role", db_path=missing_db)
            == 100
        )

        # Reads centralized max_turns from SQLite settings uniformly
        cfg_db = tmp_path / "custom_turns.db"
        with sqlite3.connect(str(cfg_db)) as conn:
            conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
            conn.execute("INSERT INTO settings VALUES ('max_turns', '175')")
            conn.commit()
        assert resolve_worker_max_turns("default", "zf-builder", db_path=cfg_db) == 175
        assert (
            resolve_worker_max_turns("thorough", "zf-goldfish", db_path=cfg_db) == 175
        )

    @pytest.mark.parametrize(
        "quality_mode,profile_cfg,expected",
        [
            # default mode never overrides
            ("default", {"agent": {"reasoning_effort": "medium"}}, None),
            ("default", {}, None),
            # thorough bumps unset / empty / below-high to "high"
            ("thorough", None, "high"),
            ("thorough", {}, "high"),
            ("thorough", {"agent": {}}, "high"),
            ("thorough", {"agent": {"reasoning_effort": ""}}, "high"),
            ("thorough", {"agent": {"reasoning_effort": "minimal"}}, "high"),
            ("thorough", {"agent": {"reasoning_effort": "low"}}, "high"),
            ("thorough", {"agent": {"reasoning_effort": "medium"}}, "high"),
            ("thorough", {"agent": {"reasoning_effort": " MEDIUM "}}, "high"),
            # disabled forms (including PyYAML bool False for `off`/`false`)
            ("thorough", {"agent": {"reasoning_effort": "none"}}, None),
            ("thorough", {"agent": {"reasoning_effort": "off"}}, None),
            ("thorough", {"agent": {"reasoning_effort": "disabled"}}, None),
            ("thorough", {"agent": {"reasoning_effort": False}}, None),
            ("thorough", {"agent": {"reasoning_effort": {"enabled": False}}}, None),
            (
                "thorough",
                {"agent": {"reasoning_effort": {"enabled": True, "effort": "none"}}},
                None,
            ),
            # enabled dict forms
            ("thorough", {"agent": {"reasoning_effort": {"enabled": True}}}, "high"),
            (
                "thorough",
                {"agent": {"reasoning_effort": {"enabled": True, "effort": "low"}}},
                "high",
            ),
            (
                "thorough",
                {"agent": {"reasoning_effort": {"enabled": True, "effort": "xhigh"}}},
                None,
            ),
            # >= high or unrecognized future tiers are never downgraded
            ("thorough", {"agent": {"reasoning_effort": "high"}}, None),
            ("thorough", {"agent": {"reasoning_effort": "xhigh"}}, None),
            ("thorough", {"agent": {"reasoning_effort": "max"}}, None),
            ("thorough", {"agent": {"reasoning_effort": "ultra"}}, None),
            ("thorough", {"agent": {"reasoning_effort": "super_ultra_v2"}}, None),
            # agent.reasoning_overrides exact-key precedence
            (
                "thorough",
                {
                    "model": {"default": "my-non-reasoning-model"},
                    "agent": {
                        "reasoning_effort": "medium",
                        "reasoning_overrides": {"my-non-reasoning-model": "none"},
                    },
                },
                None,
            ),
            (
                "thorough",
                {
                    "model": {"default": "Qwen4-35B-A3B-NVFP4"},
                    "agent": {
                        "reasoning_effort": "medium",
                        "reasoning_overrides": {"Qwen4-35B-A3B-NVFP4": "xhigh"},
                    },
                },
                None,
            ),
            (
                "thorough",
                {
                    "model": {"default": "other-model"},
                    "agent": {
                        "reasoning_effort": "low",
                        "reasoning_overrides": {"Qwen4-35B-A3B-NVFP4": "xhigh"},
                    },
                },
                "high",
            ),
        ],
    )
    def test_resolve_worker_reasoning_override(
        self, quality_mode, profile_cfg, expected
    ):
        assert resolve_worker_reasoning_override(quality_mode, profile_cfg) == expected


class TestResolveThoroughWorkerOverrides:
    """Shared helper deduping thorough reasoning + global max_turns resolution across scheduler + spawner."""

    def test_non_thorough_resolves_global_max_turns_and_never_reads_profile(
        self, tmp_path: Path
    ):
        missing_db = tmp_path / "missing.db"
        with patch("profile_manager.read_profile_config") as mock_rpc:
            assert resolve_thorough_worker_overrides(
                "default", "zf-builder", db_path=missing_db
            ) == (
                None,
                100,
            )
            assert resolve_thorough_worker_overrides(
                None, "zf-builder", db_path=missing_db
            ) == (None, 100)
            assert resolve_thorough_worker_overrides(
                "default", "zf-builder", "low", 50, db_path=missing_db
            ) == ("low", 50)
        mock_rpc.assert_not_called()

    def test_thorough_resolves_reasoning_from_profile_and_global_max_turns(
        self, tmp_path: Path
    ):
        missing_db = tmp_path / "missing.db"
        cfg = {"agent": {"reasoning_effort": "medium", "max_turns": 90}}
        with patch("profile_manager.read_profile_config", return_value=cfg) as mock_rpc:
            assert resolve_thorough_worker_overrides(
                "thorough", "zf-builder", db_path=missing_db
            ) == (
                "high",
                100,
            )
        mock_rpc.assert_called_once_with("zf-builder")

    def test_thorough_honors_preset_values(self, tmp_path: Path):
        missing_db = tmp_path / "missing.db"
        with patch("profile_manager.read_profile_config", return_value={}):
            # Both knobs pre-set -> returned untouched
            assert resolve_thorough_worker_overrides(
                "thorough", "zf-builder", "xhigh", 500, db_path=missing_db
            ) == ("xhigh", 500)
            # Partial presets -> only the missing knob is resolved
            assert resolve_thorough_worker_overrides(
                "thorough", "zf-builder", "low", db_path=missing_db
            ) == ("low", 100)
            assert resolve_thorough_worker_overrides(
                "thorough", "zf-builder", None, 200, db_path=missing_db
            ) == ("high", 200)

    def test_thorough_profile_read_failure_falls_back_to_empty_config(
        self, tmp_path: Path
    ):
        missing_db = tmp_path / "missing.db"
        with patch("profile_manager.read_profile_config", side_effect=OSError("boom")):
            assert resolve_thorough_worker_overrides(
                "thorough", "zf-builder", db_path=missing_db
            ) == (
                "high",
                100,
            )

    def test_thorough_normalizes_mode_and_uses_global_max_turns(self, tmp_path: Path):
        missing_db = tmp_path / "missing.db"
        with patch("profile_manager.read_profile_config", return_value={"agent": {}}):
            # " THOROUGH " normalizes to thorough; max_turns comes uniformly from global setting
            assert resolve_thorough_worker_overrides(
                " THOROUGH ", "zf-reviewer", db_path=missing_db
            ) == (
                "high",
                100,
            )
            assert resolve_thorough_worker_overrides(
                "thorough", "unknown-role", db_path=missing_db
            ) == (
                "high",
                100,
            )


def _setup_board_db(
    db_path: Path, slug: str, quality_mode: str, automerge: int = 0
) -> None:
    from migrations import run_migrations

    with sqlite3.connect(str(db_path)) as conn:
        run_migrations(conn)
        conn.execute(
            """INSERT INTO boards (slug, description, max_concurrent_running, auto_record_memory, automerge, quality_mode, created_at, updated_at)
               VALUES (?, '', 1, 1, ?, ?, 1000, 1000)""",
            (slug, automerge, quality_mode),
        )
        conn.commit()


def test_spawn_agent_worker_quality_mode_cli_flags_and_non_mutation(tmp_path: Path):
    """default omits flags; thorough adds --reasoning high and --max-turns after chat without touching config.yaml."""
    db_path = tmp_path / "zf.db"
    _setup_board_db(db_path, "board-default", "default")
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """INSERT INTO boards (slug, description, max_concurrent_running, auto_record_memory, automerge, quality_mode, created_at, updated_at)
               VALUES ('board-thorough', '', 1, 1, 0, 'thorough', 1000, 1000)"""
        )
        conn.commit()

    ws = tmp_path / "ws"
    ws.mkdir()
    hermes_home = tmp_path / "hermes"
    b_cfg = hermes_home / "profiles" / "zf-builder" / "config.yaml"
    b_cfg.parent.mkdir(parents=True, exist_ok=True)
    orig_yaml = "agent:\n  reasoning_effort: medium\n  max_turns: 90\n"
    b_cfg.write_text(orig_yaml, encoding="utf-8")

    mock_proc = MagicMock()
    mock_proc.pid = 4242
    mock_proc.poll.return_value = None

    def _capture_cmd(cmd, exit_prefix):
        return cmd

    with (
        patch.dict(
            os.environ,
            {
                "ZEROFACTORY_DB": str(db_path),
                "HERMES_HOME": str(hermes_home),
                "ZEROFACTORY_SKIP_GIT": "1",
            },
            clear=False,
        ),
        patch(
            "dispatcher.worker_spawner.build_shell_wrapper", side_effect=_capture_cmd
        ),
        patch(
            "dispatcher.worker_spawner.subprocess.Popen", return_value=mock_proc
        ) as mock_popen,
        patch("dispatcher.worker_spawner.resolve_profile_state_db", return_value=None),
    ):
        os.environ.pop("ZEROFACTORY_SKIP_WORKER_SPAWN", None)
        os.environ.pop("ZEROFACTORY_MAX_REVIEW_ROUNDS", None)

        # 1. Thorough board -> passes --reasoning high and global --max-turns 100 after "chat"
        spawn_agent_worker(
            task_id="t-thorough",
            title="Thorough task",
            description="Do thorough work",
            priority="P1",
            assignee="zf-builder",
            workspace_path=str(ws),
            branch_name="task/t-thorough",
            board_slug="board-thorough",
        )
        cmd_thorough = mock_popen.call_args[0][0]
        chat_idx = cmd_thorough.index("chat")
        q_idx = cmd_thorough.index("-q")
        between = cmd_thorough[chat_idx + 1 : q_idx]
        assert between == ["--reasoning", "high", "--max-turns", "100"]

        # 2. Default board right afterward -> omits --reasoning, passes uniform global --max-turns 100
        spawn_agent_worker(
            task_id="t-default",
            title="Default task",
            description="Do default work",
            priority="P1",
            assignee="zf-builder",
            workspace_path=str(ws),
            branch_name="task/t-default",
            board_slug="board-default",
        )
        cmd_default = mock_popen.call_args[0][0]
        assert "--reasoning" not in cmd_default
        assert "--max-turns" in cmd_default
        assert cmd_default[cmd_default.index("--max-turns") + 1] == "100"

        # 3. Thorough with xhigh profile -> omits --reasoning, keeps global --max-turns 100
        b_cfg.write_text(
            "agent:\n  reasoning_effort: xhigh\n  max_turns: 90\n", encoding="utf-8"
        )
        spawn_agent_worker(
            task_id="t-xhigh",
            title="Xhigh task",
            description="Keep xhigh",
            priority="P1",
            assignee="zf-builder",
            workspace_path=str(ws),
            branch_name="task/t-xhigh",
            board_slug="board-thorough",
        )
        cmd_xhigh = mock_popen.call_args[0][0]
        assert "--reasoning" not in cmd_xhigh
        assert "--max-turns" in cmd_xhigh
        assert cmd_xhigh[cmd_xhigh.index("--max-turns") + 1] == "100"

        # 4. Thorough with none profile -> omits --reasoning, keeps global --max-turns 100
        b_cfg.write_text(
            "agent:\n  reasoning_effort: none\n  max_turns: 90\n", encoding="utf-8"
        )
        spawn_agent_worker(
            task_id="t-none",
            title="None task",
            description="Non-reasoning",
            priority="P1",
            assignee="zf-builder",
            workspace_path=str(ws),
            branch_name="task/t-none",
            board_slug="board-thorough",
        )
        cmd_none = mock_popen.call_args[0][0]
        assert "--reasoning" not in cmd_none
        assert "--max-turns" in cmd_none
        assert cmd_none[cmd_none.index("--max-turns") + 1] == "100"

        # 5. Thorough reviewer prompt uses Round X of 3 and dynamic prior-rounds routing, plus global --max-turns
        r_cfg = hermes_home / "profiles" / "zf-reviewer" / "config.yaml"
        r_cfg.parent.mkdir(parents=True, exist_ok=True)
        r_cfg.write_text(
            "agent:\n  reasoning_effort: medium\n  max_turns: 60\n", encoding="utf-8"
        )
        spawn_agent_worker(
            task_id="t-rev",
            title="Review task",
            description="Check PR",
            priority="P1",
            assignee="zf-reviewer",
            workspace_path=str(ws),
            branch_name="task/t-rev",
            board_slug="board-thorough",
        )
        cmd_rev = mock_popen.call_args[0][0]
        rev_prompt = cmd_rev[-1]
        assert "Review Round: Round 1 of 3" in rev_prompt
        assert "routes rounds prior to Round 3 back to the builder" in rev_prompt
        assert "--max-turns" in cmd_rev
        assert cmd_rev[cmd_rev.index("--max-turns") + 1] == "100"

    # Profile config.yaml was never modified by spawning
    assert (
        b_cfg.read_text(encoding="utf-8")
        == "agent:\n  reasoning_effort: none\n  max_turns: 90\n"
    )


def test_spawn_agent_worker_explicit_quality_mode_skips_self_resolution(
    tmp_path: Path,
):
    """Caller-passed quality_mode means the caller owns overrides: thorough self-resolution never runs."""
    db_path = tmp_path / "zf-explicit.db"
    _setup_board_db(db_path, "board-thorough", "thorough")

    ws = tmp_path / "ws"
    ws.mkdir()
    hermes_home = tmp_path / "hermes"
    b_cfg = hermes_home / "profiles" / "zf-builder" / "config.yaml"
    b_cfg.parent.mkdir(parents=True, exist_ok=True)
    b_cfg.write_text(
        "agent:\n  reasoning_effort: medium\n  max_turns: 90\n", encoding="utf-8"
    )

    mock_proc = MagicMock()
    mock_proc.pid = 5150
    mock_proc.poll.return_value = None

    with (
        patch.dict(
            os.environ,
            {
                "ZEROFACTORY_DB": str(db_path),
                "HERMES_HOME": str(hermes_home),
                "ZEROFACTORY_SKIP_GIT": "1",
            },
            clear=False,
        ),
        patch(
            "dispatcher.worker_spawner.build_shell_wrapper", side_effect=lambda c, _: c
        ),
        patch(
            "dispatcher.worker_spawner.subprocess.Popen", return_value=mock_proc
        ) as mock_popen,
        patch("dispatcher.worker_spawner.resolve_profile_state_db", return_value=None),
        patch("profile_manager.read_profile_config") as mock_rpc,
    ):
        os.environ.pop("ZEROFACTORY_SKIP_WORKER_SPAWN", None)
        spawn_agent_worker(
            task_id="t-explicit",
            title="Explicit mode task",
            description="Caller controls overrides",
            priority="P1",
            assignee="zf-builder",
            workspace_path=str(ws),
            branch_name="task/t-explicit",
            board_slug="board-thorough",
            quality_mode="thorough",
        )
        cmd = mock_popen.call_args[0][0]
        # Explicit quality_mode from the caller: no self-resolved CLI flags,
        # and the profile config is never read (design-doc gate preserved).
        assert "--reasoning" not in cmd
        assert "--max-turns" not in cmd
        mock_rpc.assert_not_called()


def test_spawn_agent_worker_minimal_db_preserves_automerge(tmp_path: Path):
    """A minimal DB lacking boards.quality_mode must fall back to 'default' without breaking automerge."""
    db_path = tmp_path / "minimal.db"
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute("CREATE TABLE boards (slug TEXT PRIMARY KEY, automerge INTEGER)")
        conn.execute(
            "CREATE TABLE tasks (id TEXT PRIMARY KEY, tags TEXT, metadata TEXT)"
        )
        conn.execute("INSERT INTO boards VALUES ('b1', 1)")
        conn.execute("INSERT INTO tasks VALUES ('t-am', '[]', '{}')")
        conn.commit()

    ws = tmp_path / "ws"
    ws.mkdir()
    mock_proc = MagicMock()
    mock_proc.pid = 7777
    mock_proc.poll.return_value = None

    with (
        patch.dict(
            os.environ,
            {
                "ZEROFACTORY_DB": str(db_path),
                "ZEROFACTORY_SKIP_GIT": "1",
                "HERMES_HOME": str(tmp_path / "hermes"),
            },
            clear=False,
        ),
        patch(
            "dispatcher.worker_spawner.build_shell_wrapper", side_effect=lambda c, _: c
        ),
        patch(
            "dispatcher.worker_spawner.subprocess.Popen", return_value=mock_proc
        ) as mock_popen,
        patch("dispatcher.worker_spawner.resolve_profile_state_db", return_value=None),
    ):
        os.environ.pop("ZEROFACTORY_SKIP_WORKER_SPAWN", None)
        spawn_agent_worker(
            task_id="t-am",
            title="Automerge task",
            description="Check automerge",
            priority="P1",
            assignee="zf-reviewer",
            workspace_path=str(ws),
            branch_name="task/t-am",
            board_slug="b1",
        )
        cmd = mock_popen.call_args[0][0]
        assert "--reasoning" not in cmd
        assert "AUTO-MERGE ACTIVE" in cmd[-1]


def test_scheduler_records_quality_mode_in_session_metadata_and_activity(
    tmp_path: Path,
):
    """run_dispatch_cycle resolves quality_mode once and records it in sessions[-1] and task_activity.details."""
    import dispatcher
    from dispatcher.scheduler import run_dispatch_cycle

    db_path = tmp_path / "sched.db"
    _setup_board_db(db_path, "prod-board", "thorough")
    hermes_home = tmp_path / "hermes"
    b_cfg = hermes_home / "profiles" / "zf-builder" / "config.yaml"
    b_cfg.parent.mkdir(parents=True, exist_ok=True)
    b_cfg.write_text(
        "agent:\n  reasoning_effort: medium\n  max_turns: 90\n", encoding="utf-8"
    )

    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """INSERT INTO tasks (id, board_slug, title, description, status, assignee, priority, metadata, created_at, updated_at)
               VALUES ('zf-q-1', 'prod-board', 'Build feature', 'Details', 'todo', 'zf-builder', 'P1', '{}', 1000, 1000)"""
        )
        conn.commit()

    lock_file = tmp_path / "disp.lock"
    with (
        patch.dict(
            os.environ,
            {
                "ZEROFACTORY_DB": str(db_path),
                "HERMES_HOME": str(hermes_home),
                "ZEROFACTORY_SKIP_GIT": "1",
            },
            clear=False,
        ),
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.object(
            dispatcher, "spawn_agent_worker", return_value=(8888, "sess-thorough")
        ) as mock_spawn,
    ):
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True

    _, kwargs = mock_spawn.call_args
    assert kwargs["quality_mode"] == "thorough"
    assert kwargs["reasoning_override"] == "high"
    assert kwargs["max_turns_override"] == 100

    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        task = conn.execute("SELECT metadata FROM tasks WHERE id = 'zf-q-1'").fetchone()
        meta = json.loads(task["metadata"])
        sess = meta["sessions"][-1]
        assert sess["quality_mode"] == "thorough"
        assert sess["reasoning_override"] == "high"
        assert sess["max_turns_override"] == 100

        act = conn.execute(
            "SELECT details FROM task_activity WHERE task_id = 'zf-q-1' AND action = 'start'"
        ).fetchone()
        assert "Mode: thorough" in act["details"]
        assert "Reasoning: high" in act["details"]
        assert "MaxTurns: 100" in act["details"]


def test_thorough_board_allows_3_review_rounds_before_escalation(tmp_path: Path):
    """On a thorough board, Round 2 changes-requested routes back to zf-builder instead of escalating at 2."""
    import dispatcher
    from dispatcher.scheduler import run_dispatch_cycle

    db_path = tmp_path / "rev3.db"
    _setup_board_db(db_path, "prod-board", "thorough")
    lock_file = tmp_path / "disp.lock"
    wt_dir = tmp_path / "wt-rev3"
    wt_dir.mkdir()

    initial_meta = {
        "last_reviewed_commit": "sha111",
        "review_round": 1,
        "commit_review_count": 1,
        "processed_review_comment_ids": [],
        "blocked_reason_type": "changes-requested",
    }
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """INSERT INTO tasks (id, board_slug, title, status, assignee, pr_url, metadata, workspace_path, created_at, updated_at)
               VALUES ('t-rev3', 'prod-board', 'Review 3 rounds', 'blocked', 'zf-reviewer',
                       'https://github.com/acme/repo/pull/99', ?, ?, 1000, 1000)""",
            (json.dumps(initial_meta), str(wt_dir)),
        )
        conn.commit()

    fake_pr = {
        "state": "OPEN",
        "reviewDecision": "",
        "url": "https://github.com/acme/repo/pull/99",
        "mergeable": "MERGEABLE",
        "headRefOid": "sha222",
    }
    fake_comments = [
        {
            "comment_id": "c-r2",
            "type": "pr_comment",
            "author": "zf-reviewer",
            "state": "COMMENTED",
            "body": "[AI:zf-reviewer] [Reviewer Feedback] Round 2: Please fix edge case.",
        }
    ]

    def fake_run(cmd, *args, **kwargs):
        if "view" in cmd:
            return MagicMock(returncode=0, stdout=json.dumps(fake_pr))
        return MagicMock(returncode=0, stdout="")

    with (
        patch.object(dispatcher, "get_dispatcher_lock_path", return_value=lock_file),
        patch.dict(os.environ, {"ZEROFACTORY_SKIP_GIT": ""}, clear=False),
        patch.object(dispatcher, "resolve_task_repo_path", return_value=tmp_path),
        patch("dispatcher.scheduler.subprocess.run", side_effect=fake_run),
        patch.object(
            dispatcher, "fetch_pr_review_comments", return_value=fake_comments
        ),
        patch.object(dispatcher, "stop_task_worker"),
        patch.object(dispatcher, "_remove_worktree"),
        patch.object(dispatcher, "setup_worktree"),
        patch.object(dispatcher, "spawn_agent_worker", return_value=(1234, "s-r2")),
    ):
        os.environ.pop("ZEROFACTORY_MAX_REVIEW_ROUNDS", None)
        res = run_dispatch_cycle(db_path)
        assert res["ok"] is True

    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT status, assignee, metadata FROM tasks WHERE id = 't-rev3'"
        ).fetchone()
        # Round 2 < 3 -> routed back to zf-builder (not escalated to human blocked)
        assert row["assignee"] == "zf-builder"
        assert row["status"] in ("todo", "running")
        meta = json.loads(row["metadata"])
        assert meta["review_round"] == 2
        assert not meta.get("review_cap_reached")


def test_idle_scanner_stays_on_default_budget_even_on_thorough_board(tmp_path: Path):
    """dispatcher/scanner.py omits --reasoning and --max-turns even when the board is set to thorough."""
    from dispatcher.scanner import spawn_board_scanner

    db_path = tmp_path / "scan.db"
    _setup_board_db(db_path, "prod-board", "thorough")
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    mock_proc = MagicMock()
    mock_proc.pid = 3131

    with (
        patch.dict(
            os.environ,
            {"ZEROFACTORY_DB": str(db_path), "HERMES_HOME": str(tmp_path / "hermes")},
            clear=False,
        ),
        patch("dispatcher.scanner.get_active_scanner_pids", return_value={}),
        patch(
            "dispatcher.scanner.get_scanner_cron_config",
            return_value={"scan_on_idle": True},
        ),
        patch("dispatcher.scanner._build_scanner_dedup_context", return_value=""),
        patch("dispatcher.scanner.build_shell_wrapper", side_effect=lambda c, _: c),
        patch(
            "dispatcher.scanner.subprocess.Popen", return_value=mock_proc
        ) as mock_popen,
        patch("dispatcher.scanner.is_unattended_approvals_enabled", return_value=False),
    ):
        os.environ.pop("ZEROFACTORY_SKIP_WORKER_SPAWN", None)
        os.environ.pop("ZEROFACTORY_SKIP_SCANNER_SPAWN", None)
        pid = spawn_board_scanner("prod-board", repo_dir)
        assert pid == 3131
        cmd = mock_popen.call_args[0][0]
        assert "--reasoning" not in cmd
        assert "--max-turns" in cmd
        mt_idx = cmd.index("--max-turns")
        assert cmd[mt_idx + 1] == "100"


def test_global_max_turns_setting_overrides_all_spawns_uniformly(tmp_path: Path):
    """Updating global settings.max_turns propagates uniformly to task workers, scanner, and PO ideation."""
    from dashboard.models import SettingsUpdate
    from dashboard.routes.settings import get_settings, update_settings
    from dispatcher.scanner import (
        _active_po_ideations,
        _active_scanners,
        spawn_board_po_ideation,
        spawn_board_scanner,
    )
    from dispatcher.worker_spawner import spawn_agent_worker

    db_path = tmp_path / "global_turns.db"
    _setup_board_db(db_path, "prod-board", "thorough")
    ws = tmp_path / "ws"
    ws.mkdir()
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    hermes_home = tmp_path / "hermes"
    b_cfg = hermes_home / "profiles" / "zf-builder" / "config.yaml"
    b_cfg.parent.mkdir(parents=True, exist_ok=True)
    b_cfg.write_text(
        "agent:\n  reasoning_effort: medium\n  max_turns: 90\n", encoding="utf-8"
    )

    mock_proc = MagicMock()
    mock_proc.pid = 4321
    mock_proc.poll.return_value = None

    try:
        with (
            patch.dict(
                os.environ,
                {
                    "ZEROFACTORY_DB": str(db_path),
                    "HERMES_HOME": str(hermes_home),
                    "ZEROFACTORY_SKIP_GIT": "1",
                },
                clear=False,
            ),
            patch(
                "dispatcher.worker_spawner.build_shell_wrapper",
                side_effect=lambda c, _: c,
            ),
            patch(
                "dispatcher.worker_spawner.resolve_profile_state_db", return_value=None
            ),
            patch("dispatcher.scanner.get_active_scanner_pids", return_value={}),
            patch("dispatcher.scanner.get_active_po_ideation_pids", return_value={}),
            patch(
                "dispatcher.scanner.get_scanner_cron_config",
                return_value={"scan_on_idle": True},
            ),
            patch("dispatcher.scanner._build_scanner_dedup_context", return_value=""),
            patch("dispatcher.scanner.build_shell_wrapper", side_effect=lambda c, _: c),
            patch("subprocess.Popen", return_value=mock_proc) as mock_popen,
            patch(
                "dispatcher.scanner.is_unattended_approvals_enabled", return_value=False
            ),
            patch("dispatcher.scanner.get_board_repos_dir", return_value=repo_dir),
        ):
            os.environ.pop("ZEROFACTORY_SKIP_WORKER_SPAWN", None)
            os.environ.pop("ZEROFACTORY_SKIP_SCANNER_SPAWN", None)
            os.environ.pop("ZEROFACTORY_SKIP_PO_IDEATION", None)

            res = update_settings(SettingsUpdate(max_turns=165))
            assert res["settings"]["max_turns"] == 165
            assert get_settings()["settings"]["max_turns"] == 165

            # 1. Task worker on thorough board gets --max-turns 165
            spawn_agent_worker(
                task_id="t-global-turns",
                title="Uniform turns",
                description="Details",
                priority="P1",
                assignee="zf-builder",
                workspace_path=str(ws),
                branch_name="task/t-global-turns",
                board_slug="prod-board",
            )
            w_cmd = mock_popen.call_args[0][0]
            assert w_cmd[w_cmd.index("--max-turns") + 1] == "165"

            # 2. Idle scanner gets --max-turns 165
            assert spawn_board_scanner("prod-board", repo_dir, db_path=db_path) == 4321
            s_cmd = mock_popen.call_args[0][0]
            assert s_cmd[s_cmd.index("--max-turns") + 1] == "165"

            # 3. PO ideation gets --max-turns 165
            assert spawn_board_po_ideation("prod-board", db_path=db_path) == 4321
            p_cmd = mock_popen.call_args[0][0]
            assert p_cmd[p_cmd.index("--max-turns") + 1] == "165"
    finally:
        _active_scanners.clear()
        _active_po_ideations.clear()

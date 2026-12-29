"""Unit tests for the shared CLI board-setup dispatch (`_run_board_setup_action`).

Covers both `setup-repo` (precommit) and `setup-openwiki` actions through the
live `cmd_run` handler: required-board guard, actor resolution, the already-has
notice, and the fresh / deduped / failure task-creation result lines. All setup
services and DB init are patched, so the suite stays hermetic.
"""

from __future__ import annotations

import argparse
import contextlib
import io
from unittest import mock

import pytest

import __init__ as zf_cli

_PATCHED = (
    "init_db",
    "get_active_profile",
    "_check_board_precommit_status",
    "_create_precommit_setup_task",
    "_check_board_prestart_status",
    "_create_prestart_setup_task",
    "_check_board_openwiki_status",
    "_create_openwiki_setup_task",
)


@pytest.fixture()
def services(monkeypatch):
    """Patch DB init, profile lookup and both setup services; yield the mocks."""
    monkeypatch.delenv("ZEROFACTORY_PO_IDEATION", raising=False)
    monkeypatch.delenv("ZEROFACTORY_WORKFLOW_KIND", raising=False)
    with contextlib.ExitStack() as stack:
        mocks = {
            name: stack.enter_context(mock.patch.object(zf_cli, name))
            for name in _PATCHED
        }
        mocks["get_active_profile"].return_value = None
        yield mocks


def _run_cli_setup(action: str, **ns) -> str:
    """Drive the registered `zerofactory` CLI handler and capture stdout."""
    fake_ctx = mock.MagicMock()
    zf_cli.register(fake_ctx)
    handler = fake_ctx.register_cli_command.call_args[1]["handler_fn"]
    args = argparse.Namespace(action=action, **ns)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        handler(args)
    return buf.getvalue()


class TestSetupRepo:
    """`setup-repo` dispatches to the precommit checker/creator with precommit labels."""

    @pytest.mark.parametrize(
        "ns",
        [{}, {"board": None}, {"board": ""}],
        ids=["no-board-attr", "board-none", "board-empty"],
    )
    def test_missing_board_errors(self, services, ns):
        out = _run_cli_setup("setup-repo", **ns)
        assert "Error: --board <slug> is required." in out
        services["_check_board_precommit_status"].assert_not_called()
        services["_create_precommit_setup_task"].assert_not_called()

    def test_creates_p0_task_and_calls_precommit_helpers(self, services):
        services["_check_board_precommit_status"].return_value = {
            "ok": True,
            "has_precommit": False,
            "precommit_path": None,
        }
        services["_create_precommit_setup_task"].return_value = {
            "ok": True,
            "task_id": "zf-t1",
            "already_exists": False,
            "status": "todo",
        }
        out = _run_cli_setup("setup-repo", board="b1", actor="zf-builder")
        assert "✓ Created P0 precommit setup task: zf-t1" in out
        assert "Notice" not in out
        services["_check_board_precommit_status"].assert_called_once_with("b1")
        services["_create_precommit_setup_task"].assert_called_once_with(
            "b1", actor="zf-builder"
        )
        services["_check_board_openwiki_status"].assert_not_called()
        services["_create_openwiki_setup_task"].assert_not_called()

    def test_notice_when_precommit_script_exists(self, services):
        services["_check_board_precommit_status"].return_value = {
            "ok": True,
            "has_precommit": True,
            "precommit_path": "/repo/.zerofactory/precommit.sh",
        }
        services["_create_precommit_setup_task"].return_value = {
            "ok": True,
            "task_id": "zf-t2",
            "already_exists": False,
            "status": "todo",
        }
        out = _run_cli_setup("setup-repo", board="b1")
        assert (
            "Notice: Board 'b1' already has .zerofactory/precommit.sh "
            "at /repo/.zerofactory/precommit.sh." in out
        )
        services["_create_precommit_setup_task"].assert_called_once_with(
            "b1", actor="user"
        )

    def test_dedupes_to_already_active_task(self, services):
        services["_check_board_precommit_status"].return_value = {
            "ok": True,
            "has_precommit": False,
        }
        services["_create_precommit_setup_task"].return_value = {
            "ok": True,
            "task_id": "zf-t3",
            "already_exists": True,
            "status": "running",
        }
        out = _run_cli_setup("setup-repo", board="b1", actor="zf-orchestrator")
        assert "✓ Precommit setup task already active: zf-t3 (running)" in out
        assert "Created" not in out

    def test_failure_prints_error_line(self, services):
        services["_check_board_precommit_status"].return_value = {
            "ok": False,
            "error": "Board 'b1' not found",
        }
        services["_create_precommit_setup_task"].return_value = {
            "ok": False,
            "error": "Board 'b1' not found",
        }
        out = _run_cli_setup("setup-repo", board="b1")
        assert "✗ Failed to initiate setup task: Board 'b1' not found" in out
        assert "✓" not in out


class TestSetupPrestart:
    """`setup-prestart` dispatches to the prestart checker/creator with prestart labels."""

    def test_creates_p0_task_and_calls_prestart_helpers(self, services):
        services["_check_board_prestart_status"].return_value = {
            "ok": True,
            "has_prestart": False,
            "prestart_path": None,
        }
        services["_create_prestart_setup_task"].return_value = {
            "ok": True,
            "task_id": "zf-ps1",
            "already_exists": False,
            "status": "todo",
        }
        out = _run_cli_setup("setup-prestart", board="b3", actor="zf-builder")
        assert "✓ Created P0 prestart setup task: zf-ps1" in out
        assert "Notice" not in out
        services["_check_board_prestart_status"].assert_called_once_with("b3")
        services["_create_prestart_setup_task"].assert_called_once_with(
            "b3", actor="zf-builder"
        )
        services["_check_board_precommit_status"].assert_not_called()
        services["_check_board_openwiki_status"].assert_not_called()

    def test_missing_board_errors_without_side_effects(self, services):
        out = _run_cli_setup("setup-prestart")
        assert "Error: --board <slug> is required." in out
        services["_check_board_prestart_status"].assert_not_called()
        services["_create_prestart_setup_task"].assert_not_called()

    def test_notice_when_prestart_script_exists(self, services):
        services["_check_board_prestart_status"].return_value = {
            "ok": True,
            "has_prestart": True,
            "prestart_path": "/repo/.zerofactory/prestart.sh",
        }
        services["_create_prestart_setup_task"].return_value = {
            "ok": True,
            "task_id": "zf-ps2",
            "already_exists": False,
            "status": "todo",
        }
        out = _run_cli_setup("setup-prestart", board="b3")
        assert (
            "Notice: Board 'b3' already has .zerofactory/prestart.sh "
            "at /repo/.zerofactory/prestart.sh." in out
        )

    def test_dedupes_to_already_active_task(self, services):
        services["_check_board_prestart_status"].return_value = {
            "ok": True,
            "has_prestart": False,
        }
        services["_create_prestart_setup_task"].return_value = {
            "ok": True,
            "task_id": "zf-ps3",
            "already_exists": True,
            "status": "running",
        }
        out = _run_cli_setup("setup-prestart", board="b3")
        assert "✓ Prestart setup task already active: zf-ps3 (running)" in out

    def test_failure_prints_error_line(self, services):
        services["_check_board_prestart_status"].return_value = {
            "ok": False,
            "error": "Board 'b3' not found",
        }
        services["_create_prestart_setup_task"].return_value = {
            "ok": False,
            "error": "Board 'b3' not found",
        }
        out = _run_cli_setup("setup-prestart", board="b3")
        assert "✗ Failed to initiate setup task: Board 'b3' not found" in out


class TestSetupOpenwiki:
    """`setup-openwiki` dispatches to the openwiki checker/creator with OpenWiki labels."""

    def test_creates_p0_task_and_calls_openwiki_helpers(self, services):
        services["_check_board_openwiki_status"].return_value = {
            "ok": True,
            "has_openwiki": False,
            "openwiki_path": None,
        }
        services["_create_openwiki_setup_task"].return_value = {
            "ok": True,
            "task_id": "zf-t4",
            "already_exists": False,
            "status": "todo",
        }
        out = _run_cli_setup("setup-openwiki", board="b2", actor="zf-builder")
        assert "✓ Created P0 OpenWiki setup task: zf-t4" in out
        assert "Notice" not in out
        services["_check_board_openwiki_status"].assert_called_once_with("b2")
        services["_create_openwiki_setup_task"].assert_called_once_with(
            "b2", actor="zf-builder"
        )
        services["_check_board_precommit_status"].assert_not_called()
        services["_create_precommit_setup_task"].assert_not_called()

    def test_missing_board_errors_without_side_effects(self, services):
        out = _run_cli_setup("setup-openwiki")
        assert "Error: --board <slug> is required." in out
        services["_check_board_openwiki_status"].assert_not_called()
        services["_create_openwiki_setup_task"].assert_not_called()

    def test_notice_when_openwiki_exists(self, services):
        services["_check_board_openwiki_status"].return_value = {
            "ok": True,
            "has_openwiki": True,
            "openwiki_path": "/repo/openwiki",
        }
        services["_create_openwiki_setup_task"].return_value = {
            "ok": True,
            "task_id": "zf-t5",
            "already_exists": False,
            "status": "todo",
        }
        out = _run_cli_setup("setup-openwiki", board="b2")
        assert "Notice: Board 'b2' already has OpenWiki at /repo/openwiki." in out
        services["_create_openwiki_setup_task"].assert_called_once()

    def test_dedupes_to_already_active_task(self, services):
        services["_check_board_openwiki_status"].return_value = {
            "ok": True,
            "has_openwiki": False,
        }
        services["_create_openwiki_setup_task"].return_value = {
            "ok": True,
            "task_id": "zf-t6",
            "already_exists": True,
            "status": "todo",
        }
        out = _run_cli_setup("setup-openwiki", board="b2")
        assert "✓ OpenWiki setup task already active: zf-t6 (todo)" in out
        assert "Created" not in out

    def test_failure_prints_error_line(self, services):
        services["_check_board_openwiki_status"].return_value = {
            "ok": False,
            "error": "Board 'b2' not found",
        }
        services["_create_openwiki_setup_task"].return_value = {
            "ok": False,
            "error": "Board 'b2' not found",
        }
        out = _run_cli_setup("setup-openwiki", board="b2")
        assert "✗ Failed to initiate setup task: Board 'b2' not found" in out
        assert "✓" not in out


class TestActorResolution:
    """Actor precedence: explicit --actor > active profile > 'user'."""

    def test_explicit_actor_wins(self, services):
        services["get_active_profile"].return_value = "zf-goldfish"
        services["_check_board_precommit_status"].return_value = {
            "ok": True,
            "has_precommit": False,
        }
        services["_create_precommit_setup_task"].return_value = {
            "ok": True,
            "task_id": "zf-t7",
            "already_exists": False,
        }
        _run_cli_setup("setup-repo", board="b1", actor="zf-orchestrator")
        services["_create_precommit_setup_task"].assert_called_once_with(
            "b1", actor="zf-orchestrator"
        )

    def test_falls_back_to_active_profile(self, services):
        services["get_active_profile"].return_value = "zf-goldfish"
        services["_check_board_openwiki_status"].return_value = {
            "ok": True,
            "has_openwiki": False,
        }
        services["_create_openwiki_setup_task"].return_value = {
            "ok": True,
            "task_id": "zf-t8",
            "already_exists": False,
        }
        _run_cli_setup("setup-openwiki", board="b2", actor=None)
        services["_create_openwiki_setup_task"].assert_called_once_with(
            "b2", actor="zf-goldfish"
        )

    def test_falls_back_to_user_when_no_profile(self, services):
        services["get_active_profile"].return_value = None
        services["_check_board_precommit_status"].return_value = {
            "ok": True,
            "has_precommit": False,
        }
        services["_create_precommit_setup_task"].return_value = {
            "ok": True,
            "task_id": "zf-t9",
            "already_exists": False,
        }
        _run_cli_setup("setup-repo", board="b1", actor=None)
        services["_create_precommit_setup_task"].assert_called_once_with(
            "b1", actor="user"
        )


def test_setup_actions_dispatch_through_shared_helper():
    """Both CLI actions are one-line dispatches; guard/failure strings exist once."""
    from pathlib import Path

    src = Path(zf_cli.__file__).resolve().read_text(encoding="utf-8")
    assert (
        'elif action == "setup-repo":\n            _run_board_setup_action(args, "precommit")'
        in src
    )
    assert (
        'elif action == "setup-prestart":\n            _run_board_setup_action(args, "prestart")'
        in src
    )
    assert (
        'elif action == "setup-openwiki":\n            _run_board_setup_action(args, "openwiki")'
        in src
    )
    assert src.count("Error: --board <slug> is required.") == 1

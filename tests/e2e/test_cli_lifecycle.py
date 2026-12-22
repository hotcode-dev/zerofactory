"""End-to-End validation of all Zero Factory CLI commands."""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import sqlite3
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import __init__ as zf_cli
from dashboard.plugin_api import init_db


class TestZeroFactoryCLIE2E(unittest.TestCase):
    """End-to-End validation of all Zero Factory CLI commands."""

    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="zf-cli-e2e-")
        self.db_path = Path(self.td) / "cli_test.db"
        self.lock_path = Path(self.td) / "cli_lock.lock"
        self.fake_home = Path(self.td) / "home"
        self.fake_home.mkdir(parents=True)

        self.orig_env = {
            "ZEROFACTORY_DB": os.environ.get("ZEROFACTORY_DB"),
            "ZEROFACTORY_LOCK_PATH": os.environ.get("ZEROFACTORY_LOCK_PATH"),
            "ZEROFACTORY_DISABLE_DISPATCHER": os.environ.get(
                "ZEROFACTORY_DISABLE_DISPATCHER"
            ),
            "ZEROFACTORY_SKIP_WORKER_SPAWN": os.environ.get(
                "ZEROFACTORY_SKIP_WORKER_SPAWN"
            ),
            "ZEROFACTORY_SKIP_GIT": os.environ.get("ZEROFACTORY_SKIP_GIT"),
            "HOME": os.environ.get("HOME"),
            "HERMES_PROFILE": os.environ.get("HERMES_PROFILE"),
            "HERMES_HOME": os.environ.get("HERMES_HOME"),
        }

        os.environ["ZEROFACTORY_DB"] = str(self.db_path)
        os.environ["ZEROFACTORY_LOCK_PATH"] = str(self.lock_path)
        os.environ["ZEROFACTORY_DISABLE_DISPATCHER"] = "1"
        os.environ["ZEROFACTORY_SKIP_WORKER_SPAWN"] = "1"
        os.environ["ZEROFACTORY_SKIP_GIT"] = "1"
        os.environ["HOME"] = str(self.fake_home)
        # Pop HERMES_HOME (set in factory worker sessions) so get_hermes_home()
        # falls back to Path.home()/.hermes, which tracks HOME = fake_home.
        # NOTE: setting it to the scratch path instead would break
        # get_hermes_root() because TMPDIR itself lives under
        # ~/.hermes/profiles/<profile>/cache/scratch.
        os.environ.pop("HERMES_HOME", None)
        init_db(force=True)

        # Build real CLI parser via __init__.register
        self.parser = argparse.ArgumentParser(prog="hermes zerofactory")
        self.cli_handler = None

        class MockCtx:
            def register_cli_command(ctx_self, name, help, setup_fn, handler_fn):
                setup_fn(self.parser)
                self.cli_handler = handler_fn

        zf_cli.register(MockCtx())
        self.assertIsNotNone(self.cli_handler, "CLI handler must be registered")

    def tearDown(self):
        for k, v in self.orig_env.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)
        shutil.rmtree(self.td, ignore_errors=True)

    def _run_cli(self, args_list: list[str]) -> str:
        """Parse arguments and execute the CLI handler, returning captured stdout."""
        args = self.parser.parse_args(args_list)
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.cli_handler(args)
        return buf.getvalue()

    def test_01_cli_setup_and_sync_profiles(self):
        """CLI setup bootstraps profiles and sync-profiles updates templates."""
        # 1. Setup profiles
        out = self._run_cli(["setup"])
        self.assertIn("Zero Factory Profiles Setup", out)
        profiles_dir = self.fake_home / ".hermes" / "profiles"
        self.assertTrue(profiles_dir.exists())
        for prof in ("zf-orchestrator", "zf-builder", "zf-reviewer"):
            self.assertTrue((profiles_dir / prof).is_dir())
            self.assertTrue((profiles_dir / prof / "SOUL.md").is_file())
            self.assertTrue((profiles_dir / prof / "config.yaml").is_file())

        # 2. Sync profiles
        out_sync = self._run_cli(["sync-profiles"])
        self.assertIn("Zero Factory Profiles Synced", out_sync)

    def test_02_cli_board_crud(self):
        """CLI board create, list, and delete workflow."""
        # Create board
        out_create = self._run_cli(
            [
                "board",
                "create",
                "https://github.com/example/cli-demo.git",
                "--description",
                "Demo Board",
            ]
        )
        self.assertIn("Created board: example-cli-demo", out_create)

        # List boards
        out_list = self._run_cli(["board", "list"])
        self.assertIn("example-cli-demo", out_list)
        self.assertIn("https://github.com/example/cli-demo.git", out_list)

        # Delete board
        out_delete = self._run_cli(["board", "delete", "example-cli-demo"])
        self.assertIn("Deleted board 'example-cli-demo'", out_delete)

        # Verify board is gone
        out_list2 = self._run_cli(["board", "list"])
        self.assertNotIn("example-cli-demo", out_list2)

    def test_03_cli_task_lifecycle_create_move_block_comment(self):
        """CLI task lifecycle: create with description-file & dedup, move, block, comment, list, stats."""
        # Setup board first
        self._run_cli(["board", "create", "https://github.com/example/workflow.git"])

        # 1. Create with description file
        desc_file = Path(self.td) / "task_desc.md"
        desc_file.write_text(
            "Detailed multi-line\ntask description with 'quotes' and $special chars.\n",
            encoding="utf-8",
        )

        out_create = self._run_cli(
            [
                "create",
                "CLI Feature Task",
                "--board",
                "example-workflow",
                "--description-file",
                str(desc_file),
                "--priority",
                "P1",
                "--status",
                "triage",
                "--assignee",
                "zf-builder",
                "--files",
                "app/main.py,app/test.py",
                "--category",
                "bug-fix",
                "--actor",
                "test-engineer",
            ]
        )
        self.assertIn("Created task zf-", out_create)
        task_id = [part for part in out_create.split() if part.startswith("zf-")][
            0
        ].rstrip(":")

        # 2. Deduplication check: re-creating identical fingerprint is skipped
        out_dup = self._run_cli(
            [
                "create",
                "CLI Feature Task Duplicate",
                "--board",
                "example-workflow",
                "--files",
                "app/main.py,app/test.py",
                "--category",
                "bug-fix",
            ]
        )
        self.assertIn("[Duplicate Skipped]", out_dup)

        # 3. List tasks
        out_list = self._run_cli(
            ["list", "--board", "example-workflow", "--status", "triage"]
        )
        self.assertIn(task_id, out_list)
        self.assertIn("CLI Feature Task", out_list)

        # 4. Move task
        out_move = self._run_cli(
            ["move", task_id, "todo", "--actor", "zf-orchestrator"]
        )
        self.assertIn(f"Moved task {task_id} to todo", out_move)

        # 5. Block task with reason
        out_block = self._run_cli(
            [
                "block",
                task_id,
                "--reason",
                "Waiting on Database Migration",
                "--actor",
                "user",
            ]
        )
        self.assertIn(
            f"Task {task_id} marked as BLOCKED (Waiting on Database Migration)",
            out_block,
        )

        # 6. Add comment
        out_comment = self._run_cli(
            [
                "comment",
                task_id,
                "Database migration has landed",
                "--author",
                "dba-team",
            ]
        )
        self.assertIn(f"Added comment to task {task_id}", out_comment)

        # 7. Move with --assignee (human in todo normalizes to zf-builder; valid AI assignee like zf-reviewer is preserved)
        out_move_assignee = self._run_cli(
            ["move", task_id, "todo", "--assignee", "human"]
        )
        self.assertIn(f"Moved task {task_id} to todo", out_move_assignee)
        with sqlite3.connect(str(self.db_path)) as conn:
            r = conn.execute(
                "SELECT status, assignee FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
            self.assertEqual(r[0], "todo")
            self.assertEqual(r[1], "zf-builder")

        # 8. Update command
        out_update = self._run_cli(
            [
                "update",
                task_id,
                "--description",
                "Updated specification content",
                "--assignee",
                "zf-builder",
                "--priority",
                "P0",
            ]
        )
        self.assertIn(f"Updated task {task_id}", out_update)
        with sqlite3.connect(str(self.db_path)) as conn:
            r = conn.execute(
                "SELECT description, assignee, priority FROM tasks WHERE id = ?",
                (task_id,),
            ).fetchone()
            self.assertEqual(r[0], "Updated specification content")
            self.assertEqual(r[1], "zf-builder")
            self.assertEqual(r[2], "P0")

        # 9. Check stats
        out_stats = self._run_cli(["stats"])
        self.assertIn("Zero Factory Kanban Statistics", out_stats)
        self.assertIn("Total Tasks:     1", out_stats)

    def test_04_cli_check_stuck_and_reap(self):
        """CLI check-stuck audits hung workers and --reap terminates them."""
        self._run_cli(["board", "create", "https://github.com/example/stuck.git"])

        now_ts = int(time.time())
        # Insert a simulated stuck task (running for 3600 seconds with dead PID)
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute("""
                INSERT INTO tasks (id, board_slug, title, status, assignee, priority, metadata, created_at, updated_at)
                VALUES ('zf-stuck-1', 'example-stuck', 'Hung Task Test', 'running', 'zf-builder', 'P1',
                        '{"worker_pid": 9999999, "running_since": 1000}', 1000, 1000)
            """)
            conn.commit()

        # check-stuck inspection
        out_check = self._run_cli(
            ["check-stuck", "--timeout", "60", "--inactivity", "60"]
        )
        self.assertIn("zf-stuck-1", out_check)
        self.assertIn("STUCK", out_check)

        # check-stuck with reap
        out_reap = self._run_cli(
            ["check-stuck", "--timeout", "60", "--inactivity", "60", "--reap"]
        )
        self.assertIn("Reaped 1 stuck task", out_reap)
        self.assertIn("zf-stuck-1", out_reap)

        # Verify task is now blocked in DB
        with sqlite3.connect(str(self.db_path)) as conn:
            status = conn.execute(
                "SELECT status FROM tasks WHERE id = 'zf-stuck-1'"
            ).fetchone()[0]
            self.assertEqual(status, "blocked")

    def test_05_cli_dispatch(self):
        """CLI dispatch trigger."""
        out_disp = self._run_cli(["dispatch"])
        self.assertIn("Dispatch result", out_disp)

    def test_06_cli_setup_repo(self):
        """CLI setup-repo command creates P0 setup task."""
        # Create board first
        self._run_cli(
            ["board", "create", "https://github.com/setup-cli/repo-setup.git"]
        )

        # Run setup-repo command
        out = self._run_cli(["setup-repo", "--board", "setup-cli-repo-setup"])
        self.assertTrue(
            "Created P0 precommit setup task" in out
            or "Precommit setup task already active" in out
        )

        # Verify task in DB
        with sqlite3.connect(str(self.db_path)) as conn:
            row = conn.execute(
                "SELECT title, priority, assignee, status FROM tasks WHERE board_slug = 'setup-cli-repo-setup'"
            ).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row[0], "chore(repo): setup Zero Factory precommit script")
            self.assertEqual(row[1], "P0")
            self.assertEqual(row[2], "zf-builder")
            self.assertEqual(row[3], "todo")

    def test_07_cli_setup_openwiki(self):
        """CLI setup-openwiki command creates P0 setup task."""
        # Create board first
        self._run_cli(
            ["board", "create", "https://github.com/setup-cli/openwiki-cli.git"]
        )

        # Run setup-openwiki command
        out = self._run_cli(["setup-openwiki", "--board", "setup-cli-openwiki-cli"])
        self.assertTrue(
            "Created P0 OpenWiki setup task" in out
            or "OpenWiki setup task already active" in out
        )

        # Verify task in DB
        with sqlite3.connect(str(self.db_path)) as conn:
            row = conn.execute(
                "SELECT title, priority, assignee, status FROM tasks WHERE board_slug = 'setup-cli-openwiki-cli'"
            ).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(
                row[0],
                "chore(repo): setup OpenWiki machine-readable agent documentation",
            )
            self.assertEqual(row[1], "P0")
            self.assertEqual(row[2], "zf-builder")
            self.assertEqual(row[3], "todo")

    def test_08_cli_board_quality_mode(self):
        """CLI board create/update/list supports --quality-mode default|thorough."""
        out_create = self._run_cli(
            [
                "board",
                "create",
                "https://github.com/example/prod-service.git",
                "--slug",
                "prod-service",
                "--quality-mode",
                "thorough",
            ]
        )
        self.assertIn("Created board: prod-service", out_create)

        out_list = self._run_cli(["board", "list"])
        self.assertIn("QUALITY", out_list)
        self.assertIn("thorough", out_list)

        out_update = self._run_cli(
            ["board", "update", "prod-service", "--quality-mode", "default"]
        )
        self.assertIn("Updated board 'prod-service'", out_update)

        with sqlite3.connect(str(self.db_path)) as conn:
            qm = conn.execute(
                "SELECT quality_mode FROM boards WHERE slug = 'prod-service'"
            ).fetchone()[0]
            self.assertEqual(qm, "default")

    def test_09_cli_auto_egm_flags_and_workflow_guard(self):
        """CLI supports board --auto-egm on|off, triage --mode auto-egm|auto_egm, and ZEROFACTORY_WORKFLOW_KIND=auto_egm guard."""
        out_create = self._run_cli(
            [
                "board",
                "create",
                "https://github.com/example/aegm-cli.git",
                "--slug",
                "aegm-cli",
                "--auto-egm",
                "on",
            ]
        )
        self.assertIn("Created board: aegm-cli", out_create)
        with sqlite3.connect(str(self.db_path)) as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT auto_egm_enabled FROM boards WHERE slug = 'aegm-cli'"
                ).fetchone()[0],
                1,
            )

        self._run_cli(["board", "update", "aegm-cli", "--auto-egm", "off"])
        with sqlite3.connect(str(self.db_path)) as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT auto_egm_enabled FROM boards WHERE slug = 'aegm-cli'"
                ).fetchone()[0],
                0,
            )

        out_task = self._run_cli(
            ["create", "CLI Auto EGM Task", "--board", "aegm-cli", "--status", "triage"]
        )
        m = re.search(r"Created task (\S+):", out_task)
        self.assertIsNotNone(m)
        task_id = m.group(1)

        out_triage = self._run_cli(["triage", task_id, "--mode", "auto-egm"])
        self.assertIn("Standalone Auto EGM", out_triage)
        with sqlite3.connect(str(self.db_path)) as conn:
            meta = json.loads(
                conn.execute(
                    "SELECT metadata FROM tasks WHERE id = ?", (task_id,)
                ).fetchone()[0]
            )
            self.assertTrue(meta.get("auto_egm"))
            self.assertEqual(meta.get("triage_phase"), "elephant_drafting")

        # ZEROFACTORY_WORKFLOW_KIND=auto_egm guard blocks approve, split, memory add, and move
        prev_wk = os.environ.get("ZEROFACTORY_WORKFLOW_KIND")
        os.environ["ZEROFACTORY_WORKFLOW_KIND"] = "auto_egm"
        try:
            for blocked_args in (
                ["approve", task_id],
                ["split", task_id],
                ["move", task_id, "todo"],
                ["memory", "add", "--board", "aegm-cli", "Blocked mem"],
            ):
                with self.assertRaises(SystemExit) as cm:
                    self._run_cli(blocked_args)
                self.assertEqual(cm.exception.code, 1)

            # Saving specification via update remains allowed
            out_spec = self._run_cli(
                [
                    "update",
                    task_id,
                    "--specification",
                    "## Assumptions & Reversible Defaults\n- Allowed",
                ]
            )
            self.assertIn(f"Updated task {task_id}", out_spec)
        finally:
            if prev_wk is None:
                os.environ.pop("ZEROFACTORY_WORKFLOW_KIND", None)
            else:
                os.environ["ZEROFACTORY_WORKFLOW_KIND"] = prev_wk

    def test_10_cli_dismiss_memory_rejected_proposal_and_po_ideation_guard(self):
        """CLI supports dismiss, memory add/list --category rejected_proposal, and ZEROFACTORY_PO_IDEATION=1 guard."""
        self._run_cli(
            [
                "board",
                "create",
                "https://github.com/example/po-cli.git",
                "--slug",
                "po-cli",
            ]
        )

        # 1. ZEROFACTORY_PO_IDEATION=1 allows reads + clamped create, blocks mutating commands
        prev_po = os.environ.get("ZEROFACTORY_PO_IDEATION")
        os.environ["ZEROFACTORY_PO_IDEATION"] = "1"
        try:
            # Allowed reads
            self.assertIn("Zero Factory Kanban", self._run_cli(["list"]))
            self.assertIn("Zero Factory Kanban Statistics", self._run_cli(["stats"]))
            self.assertIn("po-cli", self._run_cli(["board", "list"]))
            self.assertIn(
                "Repository Memories",
                self._run_cli(["memory", "list", "--board", "po-cli"]),
            )
            self.assertIn(
                "Zero Factory Built-in Cron Jobs", self._run_cli(["cron", "list"])
            )

            # Allowed create (clamped to P3, triage, human, source=po_ideation)
            out_po = self._run_cli(
                [
                    "create",
                    "PO CLI Feature Idea",
                    "--board",
                    "po-cli",
                    "--priority",
                    "P0",
                    "--status",
                    "todo",
                    "--assignee",
                    "zf-builder",
                ]
            )
            m = re.search(r"Created task (\S+):", out_po)
            self.assertIsNotNone(m)
            po_task_id = m.group(1)

            with sqlite3.connect(str(self.db_path)) as conn:
                row = conn.execute(
                    "SELECT status, assignee, priority, metadata FROM tasks WHERE id = ?",
                    (po_task_id,),
                ).fetchone()
                self.assertEqual(row[0], "triage")
                self.assertEqual(row[1], "human")
                self.assertEqual(row[2], "P3")
                self.assertEqual(json.loads(row[3]).get("source"), "po_ideation")

            # Blocked mutations under ZEROFACTORY_PO_IDEATION=1
            for blocked_args in (
                ["move", po_task_id, "todo"],
                ["approve", po_task_id],
                ["dismiss", po_task_id],
                ["memory", "add", "--board", "po-cli", "Blocked"],
                ["board", "delete", "po-cli"],
                ["cron", "run", "zero-factory-task-queue-check"],
            ):
                with self.assertRaises(SystemExit) as cm:
                    self._run_cli(blocked_args)
                self.assertEqual(cm.exception.code, 1)
        finally:
            if prev_po is None:
                os.environ.pop("ZEROFACTORY_PO_IDEATION", None)
            else:
                os.environ["ZEROFACTORY_PO_IDEATION"] = prev_po

        # 2. Normal operator dismiss deletes task and records rejected_proposal memory
        out_dismiss = self._run_cli(
            ["dismiss", po_task_id, "--reason", "Out of roadmap scope"]
        )
        self.assertIn(f"Dismissed task {po_task_id}", out_dismiss)

        # 3. CLI memory list/add accepts --category rejected_proposal
        out_mlist = self._run_cli(
            [
                "memory",
                "list",
                "--board",
                "po-cli",
                "--category",
                "rejected_proposal",
            ]
        )
        self.assertIn("rejected_prop", out_mlist)
        out_madd = self._run_cli(
            [
                "memory",
                "add",
                "--board",
                "po-cli",
                "Dismissed proposal: Legacy SOAP bridge",
                "--category",
                "rejected_proposal",
            ]
        )
        self.assertIn("[rejected_proposal]", out_madd)

        # 4. Explicit --source po_ideation clamps without the env var (Hermes >=1.0.8
        # terminal children no longer inherit the launcher's ZEROFACTORY_* env).
        out_src = self._run_cli(
            [
                "create",
                "PO CLI Source Flag Idea",
                "--board",
                "po-cli",
                "--priority",
                "P0",
                "--assignee",
                "zf-builder",
                "--source",
                "po_ideation",
            ]
        )
        m_src = re.search(r"Created task (\S+):", out_src)
        self.assertIsNotNone(m_src)
        with sqlite3.connect(str(self.db_path)) as conn:
            row = conn.execute(
                "SELECT status, assignee, priority, metadata FROM tasks WHERE id = ?",
                (m_src.group(1),),
            ).fetchone()
            self.assertEqual(row[:3], ("triage", "human", "P3"))
            self.assertEqual(json.loads(row[3]).get("source"), "po_ideation")
            conn.execute("DELETE FROM tasks WHERE id = ?", (m_src.group(1),))
            conn.commit()


if __name__ == "__main__":
    unittest.main()

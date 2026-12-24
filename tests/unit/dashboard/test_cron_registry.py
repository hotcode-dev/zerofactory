"""Unit tests for the ZF-owned Hermes cron registry (zf_cron_registry).

Covers the reserve-then-create engine in dashboard/routes/cron.py: family argv
contracts (AC3), UNIQUE serialization + reservation ordering (AC11a), timeout
reservation-keeping + name adoption, probe three-way contract, pause semantics
(AC14), board-gone reaping (AC15), stale re-creation (AC11c), GET /cron merge
(AC5), custom add/remove (AC1/AC2/AC4), profile targeting (AC12), migration
(AC6), and the private-import guard (AC7).

Every test patches the two external seams — cron_mod._run_hermes_cron (the
subprocess boundary) and cron_mod.ensure_script_files — so no test can touch
the real ~/.hermes cron store or profile scripts dir.
"""

from __future__ import annotations

import re
import sqlite3
import subprocess
from pathlib import Path

import pytest

import dashboard.routes.cron as cron_mod
from dashboard.db import get_db_conn, init_db

_REPO_ROOT = Path(__file__).resolve().parents[3]
_EMPTY_STORE_OUT = (
    "No scheduled jobs in profile 'zf-orchestrator'.\n"
    "Create one with 'hermes cron create ...' or the /cron command in chat.\n"
)


class FakeProc:
    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = ""):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


class FakeHermes:
    """Stateful fake of the `hermes cron` CLI subprocess boundary."""

    def __init__(self) -> None:
        self.store: dict[str, dict] = {}  # hermes id -> {"name", "badge"}
        self.create_calls: list[list[str]] = []
        self.action_calls: list[tuple[str, str]] = []
        self.probe_rc = 0
        self.probe_out: str | None = None
        self.create_rc = 0
        self.create_out: str | None = None
        self.timeout_on: str | None = None  # "list" | "create"
        self.fail_action: str | None = None

    def __call__(self, args, timeout=30):
        kind = args[1]
        if kind == "list":
            if self.timeout_on == "list":
                raise subprocess.TimeoutExpired(cmd="hermes", timeout=timeout)
            if self.probe_out is not None:
                return FakeProc(self.probe_rc, self.probe_out)
            if self.probe_rc != 0:
                return FakeProc(self.probe_rc, "", "store unreadable")
            if not self.store:
                return FakeProc(0, _EMPTY_STORE_OUT)
            lines = ["Scheduled Jobs (profile: zf-orchestrator)", ""]
            for jid, meta in self.store.items():
                lines += [
                    f"  {jid} [{meta['badge']}]",
                    f"    Name:      {meta['name']}",
                    "",
                ]
            return FakeProc(0, "\n".join(lines))
        if kind == "create":
            self.create_calls.append(args)
            if self.timeout_on == "create":
                raise subprocess.TimeoutExpired(cmd="hermes", timeout=timeout)
            if self.create_out is not None:
                return FakeProc(self.create_rc, self.create_out)
            jid = f"job{len(self.create_calls):04d}abcdef"
            self.store[jid] = {
                "name": args[args.index("--name") + 1],
                "badge": "active",
            }
            return FakeProc(0, f"Created job: {jid}\n")
        action, job_id = args[1], args[2]
        self.action_calls.append((action, job_id))
        if self.fail_action == action:
            return FakeProc(1, "", "job not found")
        if action == "remove":
            self.store.pop(job_id, None)
        return FakeProc(0, f"{action} ok")


@pytest.fixture
def hermes(initialized_db, monkeypatch):
    """Fake hermes CLI + no-op script deployment (nothing touches ~/.hermes)."""
    fake = FakeHermes()
    monkeypatch.setattr(cron_mod, "_run_hermes_cron", fake)
    monkeypatch.setattr(cron_mod, "ensure_script_files", lambda *a, **k: {"copied": []})
    return fake


def _seed_board(slug: str = "reg-board", enabled: int = 1, repo_dir=None) -> None:
    with get_db_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO boards (slug, description, enabled, created_at, updated_at)"
            " VALUES (?, 'reg test board', ?, 1, 1)",
            (slug, enabled),
        )
        if repo_dir is not None:
            conn.execute(
                "INSERT OR REPLACE INTO board_repositories"
                " (board_slug, repo_alias, git_url, created_at, updated_at)"
                " VALUES (?, ?, ?, 1, 1)",
                (slug, slug, str(repo_dir)),
            )
        conn.commit()


def _registry_rows() -> list[dict]:
    with get_db_conn() as conn:
        return [
            dict(r) for r in conn.execute("SELECT * FROM zf_cron_registry ORDER BY id")
        ]


def _set_row(zf_job_id: str, **fields) -> None:
    with get_db_conn() as conn:
        sets = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(
            f"UPDATE zf_cron_registry SET {sets} WHERE zf_job_id = ?",
            (*fields.values(), zf_job_id),
        )
        conn.commit()


def _insert_reserved_row(zf_job_id: str, hermes_name: str) -> None:
    with get_db_conn() as conn:
        conn.execute(
            "INSERT INTO zf_cron_registry (zf_job_id, hermes_name, hermes_job_id,"
            " schedule, mode, registered_at, last_synced_at)"
            " VALUES (?, ?, NULL, '0 9 * * *', 'agent', 1, 1)",
            (zf_job_id, hermes_name),
        )
        conn.commit()


def _set_paused(zf_job_id: str, paused: bool) -> None:
    with get_db_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?, ?, 1)",
            (f"cron_enabled_{zf_job_id}", "false" if paused else "true"),
        )
        conn.commit()


# --- Family argv contracts (AC3, B1, in-process exclusion) -----------------------


def test_sync_creates_families_with_correct_argv(hermes, tmp_path):
    (tmp_path / ".git").mkdir()
    _seed_board("reg-board", repo_dir=tmp_path)
    res = cron_mod.sync_builtin_cron_jobs()
    assert res["ok"] is True
    # Only daily-stats is registered in Hermes cron; OpenWiki sync runs in-process.
    assert res["created"] == ["zero-factory-daily-stats"]
    creates = {c[c.index("--name") + 1]: c for c in hermes.create_calls}

    daily = creates["zero-factory-daily-stats"]
    # B1: daily-stats is an AGENT job — script + synthesis prompt, NOT --no-agent.
    assert daily[2] == cron_mod.DAILY_STATS_SCHEDULE == "0 9 * * *"
    assert daily[daily.index("--script") + 1] == "zf_daily_stats.py"
    assert "--no-agent" not in daily
    assert any("Synthesize" in tok for tok in daily)


def test_sync_skips_in_process_families(hermes):
    _seed_board("reg-on", enabled=1)
    _seed_board("reg-off", enabled=0)
    res = cron_mod.sync_builtin_cron_jobs()
    registered = {c[c.index("--name") + 1] for c in hermes.create_calls}
    # In-process families (including openwiki-update) are never registered into Hermes.
    for prefix in (
        "zero-factory-task-queue-check",
        "zero-factory-improvement-scanner-",
        "zero-factory-po-ideation-",
        "zero-factory-openwiki-update-",
    ):
        assert not any(j.startswith(prefix) for j in registered)
    assert res["ok"] is True


def test_sync_idempotent_second_sync_skips(hermes, tmp_path):
    (tmp_path / ".git").mkdir()
    _seed_board("reg-board", repo_dir=tmp_path)
    cron_mod.sync_builtin_cron_jobs()
    first_creates = len(hermes.create_calls)
    res2 = cron_mod.sync_builtin_cron_jobs()
    assert res2["created"] == []
    assert res2["skipped"] == ["zero-factory-daily-stats"]
    assert len(hermes.create_calls) == first_creates  # no duplicate creates


# --- Reserve-then-create ordering & concurrency (M2, AC11a, N9) -------------------


def test_reservation_committed_before_create_call(hermes, monkeypatch):
    """The registry row (hermes_job_id NULL) is committed BEFORE create runs."""
    _seed_board("reg-board")
    seen: list[tuple] = []
    real = hermes.__call__

    def spying(args, timeout=30):
        if args[1] == "create":
            name = args[args.index("--name") + 1]
            row = next((r for r in _registry_rows() if r["zf_job_id"] == name), None)
            seen.append((row is not None, row["hermes_job_id"] if row else None))
        return real(args, timeout=timeout)

    monkeypatch.setattr(cron_mod, "_run_hermes_cron", spying)
    cron_mod.sync_builtin_cron_jobs()
    assert seen, "no create calls captured"
    assert all(exists and hid is None for exists, hid in seen)


def test_duplicate_add_conflicts_without_second_create(hermes):
    """UNIQUE(zf_job_id) serializes adds: a second register is refused with
    zero Hermes calls (AC1/AC11a)."""
    _insert_reserved_row("api-custom", "api-custom")
    res = cron_mod.register_custom_cron_job(
        {"name": "api-custom", "schedule": "30m", "prompt": "x"}
    )
    assert res["ok"] is False and "already registered" in res["error"]
    assert hermes.create_calls == []
    assert len([r for r in _registry_rows() if r["zf_job_id"] == "api-custom"]) == 1


def test_reserve_locked_reports_explicit_failure(hermes):
    """'database is locked' surfaces as an explicit failure result, not a 500."""

    class LockedConn:
        def execute(self, *a, **k):
            raise sqlite3.OperationalError("database is locked")

        def commit(self):
            pass

    state, row_id = cron_mod._reserve_registry_row(
        LockedConn(), {"zf_job_id": "j", "hermes_name": "j", "schedule": "30m"}
    )
    assert state == "locked" and row_id is None


# --- Create outcomes: definitive failure vs timeout (AC11b, R3-Major1) ------------


def test_definitive_failure_releases_reservation(hermes):
    _seed_board("reg-board")
    hermes.create_rc = 1
    hermes.create_out = "Failed to create job: schedule grammar error\n"
    res = cron_mod.sync_builtin_cron_jobs()
    assert res["created"] == []
    assert len(res["failed"]) == 1  # daily-stats only; repoless board skipped
    assert "schedule grammar error" in res["failed"][0]["error"]
    assert _registry_rows() == []  # reservations deleted — no wedge


def test_timeout_keeps_reservation_and_next_sync_adopts(hermes):
    """A timeout does NOT prove failure: keep the reservation, adopt by name later."""
    hermes.timeout_on = "create"
    res1 = cron_mod.sync_builtin_cron_jobs()
    assert res1["created"] == []
    rows = _registry_rows()
    assert len(rows) == 1 and rows[0]["hermes_job_id"] is None  # reservation kept
    assert "reservation kept" in res1["failed"][0]["error"]

    # Simulate: hermes actually persisted the job despite the timeout.
    hermes.timeout_on = None
    hermes.store = {
        "aaaa11112222": {"name": "zero-factory-daily-stats", "badge": "active"}
    }
    res2 = cron_mod.sync_builtin_cron_jobs()
    assert res2["adopted"] == ["zero-factory-daily-stats"]
    assert res2["created"] == []  # no duplicate
    rows = {r["zf_job_id"]: r for r in _registry_rows()}
    assert rows["zero-factory-daily-stats"]["hermes_job_id"] == "aaaa11112222"


def test_adoption_tiebreak_first_match_wins(hermes):
    """N13/AC11d: NULL-id row adopts the FIRST store name match; dups logged."""
    _insert_reserved_row("tie-job", "tie-job")
    hermes.store = {
        "first11111111": {"name": "tie-job", "badge": "active"},
        "second22222222": {"name": "tie-job", "badge": "active"},
    }
    res = cron_mod.sync_builtin_cron_jobs()
    assert "tie-job" in res["adopted"]
    row = next(r for r in _registry_rows() if r["zf_job_id"] == "tie-job")
    assert row["hermes_job_id"] == "first11111111"


def test_abandoned_reservation_cleared(hermes):
    """NULL-id row with no store name match = abandoned reservation: cleared
    so the name is not wedged by a permanent conflict (R3-Major2)."""
    _insert_reserved_row("abandoned-job", "abandoned-job")
    res = cron_mod.sync_builtin_cron_jobs()
    assert "abandoned-job" in res["abandoned"]
    assert all(r["zf_job_id"] != "abandoned-job" for r in _registry_rows())
    out = cron_mod.register_custom_cron_job(
        {"name": "abandoned-job", "schedule": "30m", "prompt": "x"}
    )
    assert out["ok"] is True  # name is free again


# --- Reconciliation: stale ids, board lifecycle, pause (AC11c, M5, M6) ------------


def test_stale_id_reported_and_recreated(hermes, tmp_path):
    """AC11c: id absent from the store -> reported stale, cleared, re-created."""
    (tmp_path / ".git").mkdir()
    _seed_board("reg-board", repo_dir=tmp_path)
    cron_mod.sync_builtin_cron_jobs()
    rows = {r["zf_job_id"]: r for r in _registry_rows()}
    hermes.store.pop(
        rows["zero-factory-daily-stats"]["hermes_job_id"]
    )  # external removal
    res = cron_mod.sync_builtin_cron_jobs()
    assert "zero-factory-daily-stats" in res["stale"]
    assert "zero-factory-daily-stats" in res["created"]
    new_row = next(
        r for r in _registry_rows() if r["zf_job_id"] == "zero-factory-daily-stats"
    )
    assert new_row["hermes_job_id"] in hermes.store


def test_board_gone_reaps_job_and_row(hermes, tmp_path):
    """AC15: board deleted after registration -> board-scoped job unregistered + row reaped."""
    (tmp_path / ".git").mkdir()
    _seed_board("reg-board", repo_dir=tmp_path)
    hermes.store["board-job-1"] = {
        "name": "nightly-check",
        "badge": "active",
    }
    with get_db_conn() as conn:
        conn.execute(
            "INSERT INTO zf_cron_registry "
            "(zf_job_id, board_slug, hermes_job_id, hermes_name, schedule, mode, registered_at, last_synced_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 1, 1)",
            (
                "nightly-check",
                "reg-board",
                "board-job-1",
                "nightly-check",
                "0 3 * * *",
                "agent",
            ),
        )
        conn.execute("DELETE FROM boards WHERE slug = 'reg-board'")
        conn.commit()
    res = cron_mod.sync_builtin_cron_jobs()
    assert "nightly-check" in res["removed"]
    assert all(r["zf_job_id"] != "nightly-check" for r in _registry_rows())
    assert any(a[0] == "remove" for a in hermes.action_calls)


def test_disabled_board_row_kept(hermes, tmp_path):
    """AC15: board disabled (not deleted) keeps its board-scoped registration."""
    (tmp_path / ".git").mkdir()
    _seed_board("reg-board", repo_dir=tmp_path)
    hermes.store["board-job-1"] = {
        "name": "nightly-check",
        "badge": "active",
    }
    with get_db_conn() as conn:
        conn.execute(
            "INSERT INTO zf_cron_registry "
            "(zf_job_id, board_slug, hermes_job_id, hermes_name, schedule, mode, registered_at, last_synced_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 1, 1)",
            (
                "nightly-check",
                "reg-board",
                "board-job-1",
                "nightly-check",
                "0 3 * * *",
                "agent",
            ),
        )
        conn.commit()
    _seed_board("reg-board", enabled=0, repo_dir=tmp_path)
    res = cron_mod.sync_builtin_cron_jobs()
    assert res["removed"] == []
    assert any(r["zf_job_id"] == "nightly-check" for r in _registry_rows())


def test_legacy_openwiki_registry_row_reaped_on_sync(hermes, tmp_path):
    """Legacy zero-factory-openwiki-update-* rows are removed from Hermes on sync."""
    (tmp_path / ".git").mkdir()
    _seed_board("reg-board", repo_dir=tmp_path)
    hermes.store["legacy-ow-1"] = {
        "name": "zero-factory-openwiki-update-reg-board",
        "badge": "active",
    }
    with get_db_conn() as conn:
        conn.execute(
            "INSERT INTO zf_cron_registry "
            "(zf_job_id, board_slug, hermes_job_id, hermes_name, schedule, mode, registered_at, last_synced_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 1, 1)",
            (
                "zero-factory-openwiki-update-reg-board",
                "reg-board",
                "legacy-ow-1",
                "zero-factory-openwiki-update-reg-board",
                "0 4 * * *",
                "no_agent",
            ),
        )
        conn.commit()
    res = cron_mod.sync_builtin_cron_jobs()
    assert res["ok"] is True
    assert "zero-factory-openwiki-update-reg-board" in res["removed"]
    assert "legacy-ow-1" not in hermes.store
    assert all(
        r["zf_job_id"] != "zero-factory-openwiki-update-reg-board"
        for r in _registry_rows()
    )


def test_pause_unregisters_row_and_blocks_creation(hermes, tmp_path):
    """AC14: cron_enabled=false -> registered job unregistered (hermes cron
    remove once) + row deleted + reported in removed; second sync with the
    setting still false -> zero creates, zero removes."""
    (tmp_path / ".git").mkdir()
    _seed_board("reg-board", repo_dir=tmp_path)
    cron_mod.sync_builtin_cron_jobs()
    rows = {r["zf_job_id"]: r for r in _registry_rows()}
    daily_id = rows["zero-factory-daily-stats"]["hermes_job_id"]

    _set_paused("zero-factory-daily-stats", True)
    res = cron_mod.sync_builtin_cron_jobs()
    assert "zero-factory-daily-stats" in res["removed"]
    assert ("remove", daily_id) in hermes.action_calls
    assert daily_id not in hermes.store
    assert all(r["zf_job_id"] != "zero-factory-daily-stats" for r in _registry_rows())

    res2 = cron_mod.sync_builtin_cron_jobs()
    assert res2["created"] == [] and res2["removed"] == []
    assert "zero-factory-daily-stats" in res2["skipped"]


def test_paused_family_never_created(hermes):
    _set_paused("zero-factory-daily-stats", True)
    res = cron_mod.sync_builtin_cron_jobs()
    assert "zero-factory-daily-stats" in res["skipped"]
    assert all("daily-stats" not in " ".join(c) for c in hermes.create_calls)
    assert all(r["zf_job_id"] != "zero-factory-daily-stats" for r in _registry_rows())


# --- Probe three-way contract (R3-Major4) & ANSI stripping (N5) -------------------


@pytest.mark.parametrize(
    "probe_out, probe_rc, expect_ok",
    [
        (None, 2, False),  # store unreadable -> probe failure
        ("some unexpected banner with no structure\n", 0, False),  # garbage
        (_EMPTY_STORE_OUT, 0, True),  # empty-store marker -> success
    ],
)
def test_probe_three_way_contract(hermes, probe_out, probe_rc, expect_ok):
    _seed_board("reg-board")
    hermes.probe_out, hermes.probe_rc = probe_out, probe_rc
    res = cron_mod.sync_builtin_cron_jobs()
    assert res["ok"] is expect_ok
    if not expect_ok:
        assert hermes.create_calls == []  # zero creates against an unreadable store


def test_ansi_colored_output_parses(hermes):
    """Colorized 'Created job:' and list output parse after ANSI stripping."""
    hermes.create_out = "\x1b[32mCreated job: \x1b[0m\x1b[32mcccc55556666\x1b[0m\n"
    cron_mod.sync_builtin_cron_jobs()
    rows = {r["zf_job_id"]: r for r in _registry_rows()}
    assert rows["zero-factory-daily-stats"]["hermes_job_id"] == "cccc55556666"

    # A colorized store listing parses too (adoption by name).
    hermes.store = {}
    hermes.probe_out = (
        "Scheduled Jobs (profile: zf-orchestrator)\n\n"
        "  \x1b[33mdddd77778888\x1b[0m \x1b[32m[active]\x1b[0m\n"
        "    \x1b[0mName:      \x1b[0m\x1b[36mansi-job\x1b[0m\n\n"
    )
    _insert_reserved_row("ansi-adopt", "ansi-job")
    res = cron_mod.sync_builtin_cron_jobs()
    assert "ansi-adopt" in res["adopted"]
    row = next(r for r in _registry_rows() if r["zf_job_id"] == "ansi-adopt")
    assert row["hermes_job_id"] == "dddd77778888"


# --- GET /cron merge semantics (AC5) -----------------------------------------------


def test_get_cron_merge_augments_and_appends_without_duplicates(
    hermes, api_client, tmp_path
):
    (tmp_path / ".git").mkdir()
    _seed_board("reg-board", repo_dir=tmp_path)
    cron_mod.sync_builtin_cron_jobs()
    cron_mod.register_custom_cron_job(
        {"name": "merged-custom", "schedule": "30m", "prompt": "x"}
    )

    jobs = api_client.get("/api/plugins/zerofactory/cron").json()["jobs"]
    ids = [j["id"] for j in jobs]
    assert len(ids) == len(set(ids)), "duplicate ids in merged list"
    by_id = {j["id"]: j for j in jobs}

    daily = by_id["zero-factory-daily-stats"]
    # Registered builtin AUGMENTED by id — original fields intact.
    assert daily["registered"] is True
    assert daily["hermes_job_id"] in hermes.store
    assert daily["hermes_schedule"] == "0 9 * * *"

    custom = by_id["merged-custom"]
    # Custom job APPENDED with the pinned shape (name present for the modal title).
    assert custom["category"] == "custom"
    assert custom["name"] == "merged-custom"
    assert custom["schedule_display"] == "30m"
    assert custom["enabled"] is True
    assert custom["state"] == "scheduled"
    assert custom["last_status"] == "registered"
    assert custom["registered"] is True


# --- Custom add validation & roundtrip (AC1, AC2, AC4, N7, N11c) --------------------


@pytest.mark.parametrize(
    "spec",
    [
        {"schedule": "30m", "prompt": "x"},  # missing name
        {"name": "", "schedule": "30m", "prompt": "x"},  # empty name
        {"name": " pad ", "schedule": "30m", "prompt": "x"},  # padded name
        {"name": "zero-factory-squat", "schedule": "30m", "prompt": "x"},  # reserved
        {"name": "no-sched", "prompt": "x"},  # missing schedule
        {"name": "no-payload", "schedule": "30m"},  # neither prompt nor script
        {"name": "both", "schedule": "30m", "prompt": "x", "script": "s.py"},  # both
        {"name": "na", "schedule": "30m", "no_agent": True},  # no_agent w/o script
    ],
)
def test_custom_add_validation_precedes_subprocess(hermes, spec):
    """AC4: every invalid payload fails with ZERO subprocess invocations."""
    res = cron_mod.register_custom_cron_job(spec)
    assert res["ok"] is False
    assert hermes.create_calls == []
    assert _registry_rows() == []  # no orphan reservations


def test_custom_add_then_remove_roundtrip(hermes):
    """AC1/AC2: add creates exactly once with the full argv; remove unregisters
    the Hermes job and deletes the row."""
    res = cron_mod.register_custom_cron_job(
        {
            "name": "roundtrip-job",
            "schedule": "0 9 * * *",
            "prompt": "do the thing",
            "workdir": "/tmp",
            "repeat_count": 3,
        }
    )
    assert res["ok"] is True
    argv = hermes.create_calls[0]
    assert argv[2] == "0 9 * * *"
    assert "--workdir" in argv and argv[argv.index("--workdir") + 1] == "/tmp"
    assert "--repeat" in argv and argv[argv.index("--repeat") + 1] == "3"
    assert "--no-agent" not in argv

    dup = cron_mod.register_custom_cron_job(
        {"name": "roundtrip-job", "schedule": "0 9 * * *", "prompt": "do the thing"}
    )
    assert dup["ok"] is False  # AC1: second identical add -> conflict

    out = cron_mod.unregister_custom_cron_job("roundtrip-job")
    assert out["ok"] is True and out["removed_from_hermes"] is True
    assert ("remove", res["hermes_job_id"]) in hermes.action_calls
    assert all(r["zf_job_id"] != "roundtrip-job" for r in _registry_rows())


def test_remove_surfaces_hermes_error_but_still_deletes_row(hermes):
    """N11c: job already removed externally -> error surfaced, row still deleted."""
    cron_mod.register_custom_cron_job(
        {"name": "wedge-job", "schedule": "30m", "prompt": "x"}
    )
    hermes.fail_action = "remove"
    out = cron_mod.unregister_custom_cron_job("wedge-job")
    assert out["ok"] is True  # registry cannot wedge
    assert "hermes cron remove failed" in out.get("hermes_error", "")
    assert all(r["zf_job_id"] != "wedge-job" for r in _registry_rows())


def test_remove_unknown_job_errors_with_zero_calls(hermes):
    out = cron_mod.unregister_custom_cron_job("never-registered")
    assert out["ok"] is False and "not registered" in out["error"]
    assert hermes.action_calls == []  # unknown name -> zero subprocess calls


# --- REST endpoint contracts --------------------------------------------------------


def test_add_remove_sync_endpoints(api_client, hermes):
    base = "/api/plugins/zerofactory/cron"
    ok = api_client.post(
        f"{base}/add", json={"name": "api-custom", "schedule": "30m", "prompt": "hi"}
    )
    assert ok.status_code == 200 and ok.json()["ok"] is True
    assert (
        api_client.post(
            f"{base}/add",
            json={"name": "api-custom", "schedule": "30m", "prompt": "hi"},
        ).status_code
        == 409
    )
    assert (
        api_client.post(
            f"{base}/add",
            json={"name": "zero-factory-x", "schedule": "30m", "prompt": "hi"},
        ).status_code
        == 400
    )
    assert api_client.post(f"{base}/add", json={"schedule": "30m"}).status_code == 422

    gone = api_client.post(f"{base}/remove", json={"zf_job_id": "api-custom"})
    assert gone.status_code == 200 and gone.json()["ok"] is True
    assert (
        api_client.post(f"{base}/remove", json={"zf_job_id": "api-custom"}).status_code
        == 404
    )

    _seed_board("ep-board")
    sync = api_client.post(f"{base}/sync").json()
    assert sync["ok"] is True and sync["synced"] >= 1
    assert {"created", "skipped", "failed", "stale", "adopted", "removed"} <= set(sync)


# --- Subprocess targeting & binary resolution (AC12, assumption 16) -----------------


def test_run_hermes_cron_targets_zf_orchestrator_profile(monkeypatch):
    """AC12: every Hermes call is profile-targeted: hermes -p zf-orchestrator ..."""
    captured: dict = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"], captured["kwargs"] = cmd, kwargs
        return FakeProc(0, "")

    monkeypatch.setattr(cron_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(cron_mod, "_resolve_hermes_bin", lambda: "/bin/hermes")
    cron_mod._run_hermes_cron(["cron", "list", "--all"])
    assert captured["cmd"] == [
        "/bin/hermes",
        "-p",
        "zf-orchestrator",
        "cron",
        "list",
        "--all",
    ]
    assert captured["kwargs"].get("capture_output") is True  # piped stdout (N5)


def test_resolve_hermes_bin_precedence(monkeypatch, tmp_path):
    fake_bin = tmp_path / "hermes"
    fake_bin.write_text("#!/bin/sh\n")
    monkeypatch.setenv("HERMES_BIN", str(fake_bin))
    assert cron_mod._resolve_hermes_bin() == str(fake_bin)
    monkeypatch.delenv("HERMES_BIN")
    # Falls back to PATH resolution or the literal name — never raises.
    assert isinstance(cron_mod._resolve_hermes_bin(), str)


# --- Migration shape (AC6) & private-import guard (AC7) ------------------------------


def test_0006_migration_additive_and_idempotent(tmp_path):
    from migrations.runner import run_migrations

    with sqlite3.connect(str(tmp_path / "m.db")) as conn:
        applied = run_migrations(conn)
        assert "0006_cron_registry" in applied
        cols = {r[1] for r in conn.execute("PRAGMA table_info(zf_cron_registry)")}
        assert {
            "zf_job_id",
            "hermes_name",
            "hermes_job_id",
            "schedule",
            "mode",
            "board_slug",
        } <= cols
        conn.execute(
            "INSERT INTO zf_cron_registry (zf_job_id, hermes_name, schedule, registered_at)"
            " VALUES ('dup', 'dup', '30m', 1)"
        )
        with pytest.raises(sqlite3.IntegrityError):  # UNIQUE is the concurrency lock
            conn.execute(
                "INSERT INTO zf_cron_registry (zf_job_id, hermes_name, schedule, registered_at)"
                " VALUES ('dup', 'dup', '30m', 1)"
            )
        assert run_migrations(conn) == []  # migrate twice is a no-op


def test_no_private_hermes_cron_imports():
    """AC7: no module may import hermes core cron internals (cron.jobs,
    cron.scheduler, cron.plugin_api, ...). Covers indented function-level
    imports too."""
    pattern = re.compile(r"^\s*(import cron|from cron[. ])", re.MULTILINE)
    offenders: list[str] = []
    for root in ("dashboard", "dispatcher", "scripts", "migrations"):
        for path in sorted((_REPO_ROOT / root).rglob("*.py")):
            if pattern.search(path.read_text(encoding="utf-8")):
                offenders.append(str(path.relative_to(_REPO_ROOT)))
    assert offenders == [], f"private hermes cron imports found: {offenders}"


# --- CLI footer contract (Round-1 DEFECT 1 + print-wrapper gotcha) -------------


def test_cron_registry_summary_pins_footer_keys_and_store_home(
    initialized_db, monkeypatch, tmp_path
):
    """The `cron list` footer reads summary.get('profile') and
    summary.get('hermes_home') with NO defaults — a missing key renders as
    "None". Pin every key the wrapper reads, and the store home it names:
    hermes core resolves `-p zf-orchestrator` to <base>/profiles/
    zf-orchestrator even when HERMES_HOME points at a profile dir
    (profile_layout_root unwrapping — the store never nests under a profile)."""
    base = (tmp_path / "hermes").resolve()  # get_hermes_home() resolves too
    monkeypatch.setenv("HERMES_HOME", str(base))
    summary = cron_mod.cron_registry_summary()
    assert {
        "profile",
        "registry_rows",
        "registered_jobs",
        "hermes_home",
    } <= set(summary)
    assert summary["hermes_home"] == str(base / "profiles" / "zf-orchestrator")
    # A HERMES_HOME inside a profile dir anchors at its base (never nests).
    monkeypatch.setenv("HERMES_HOME", str(base / "profiles" / "zf-builder"))
    assert cron_mod.cron_registry_summary()["hermes_home"] == str(
        base / "profiles" / "zf-orchestrator"
    )


def test_cli_print_wrappers_reference_only_returned_keys(hermes):
    """GOTCHA guard: the thin CLI print wrappers in __init__.py must not read
    keys their dict-returning helpers never return — a defaultless missing key
    renders as "None" (DEFECT 1) and a phantom key ships dead output (the
    removed 'paused' loop). Pins both the cron list/sync blocks against the
    live helpers."""
    src = (_REPO_ROOT / "__init__.py").read_text(encoding="utf-8")
    list_block = src.split('if cron_act == "list":', 1)[1].split(
        'elif cron_act == "sync":', 1
    )[0]
    summary_keys = set(cron_mod.cron_registry_summary())
    summary_refs = set(re.findall(r"summary\.get\(\s*['\"](\w+)['\"]", list_block))
    assert summary_refs <= summary_keys, (
        f"cron list footer reads unknown summary keys: {summary_refs - summary_keys}"
    )
    sync_block = src.split('elif cron_act == "sync":', 1)[1].split(
        'elif cron_act == "add":', 1
    )[0]
    res_keys = set(cron_mod.sync_builtin_cron_jobs())
    res_refs = set(re.findall(r"res\.get\(\s*['\"](\w+)['\"]", sync_block))
    # 'error' is conditionally present (failure path) and printed with a default.
    assert res_refs - {"error"} <= res_keys, (
        f"cron sync wrapper reads unknown result keys: {res_refs - {'error'} - res_keys}"
    )


def test_cli_fallback_summary_stub_includes_hermes_home():
    """The degraded-mode fallback stub in __init__.py must keep the same shape
    as the real cron_registry_summary() — the footer prints hermes_home too."""
    src = (_REPO_ROOT / "__init__.py").read_text(encoding="utf-8")
    stub = src.split("def cron_registry_summary", 1)[1][:400]
    assert '"hermes_home"' in stub

"""Regression guards for the removal of the dead no-op `prune_cron` stub.

`prune_cron` was a `pass`-only stub returned as the second element of
`_get_cron_helpers()` in dashboard/routes/boards.py; its only consumer
(`delete_board`) guarded, try/except-wrapped and logged around a function
that did nothing, and no real prune implementation ever existed
(dashboard/routes/cron.py has no `prune` symbol). `dashboard/plugin_api.py`
additionally imported `_get_cron_helpers` in both fallback import blocks
without ever calling it. These tests lock the dead code against silent
reintroduction and pin the surviving structure the deletion must not erode:
the `ensure_builtin_cron_jobs` helper that still heads the tuple, the
`ensure_cron()` re-sync on every board route, and the remaining cron helper
tuple members.
"""

from __future__ import annotations

from pathlib import Path

from dashboard.routes.boards import _get_cron_helpers

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_DASHBOARD = _REPO_ROOT / "dashboard"


def _src(name: str) -> str:
    return (_DASHBOARD / name).read_text(encoding="utf-8")


def test_prune_cron_stub_absent_from_dashboard_source():
    """prune_cron was a pass-only stub with zero real implementation; its
    definition, tuple entry and consumer must stay deleted everywhere in
    dashboard/ (the guard test file itself is the only expected match)."""
    for path in sorted(_DASHBOARD.rglob("*.py")):
        assert "prune_cron" not in path.read_text(encoding="utf-8"), (
            f"prune_cron reintroduced in {path}"
        )


def test_cron_helpers_no_longer_imported_by_plugin_api():
    """plugin_api.py imported _get_cron_helpers twice (both fallback blocks)
    but never called it; the dead imports must stay deleted."""
    assert "_get_cron_helpers" not in _src("plugin_api.py")


def test_get_cron_helpers_returns_six_helpers_without_prune_slot():
    """The tuple shrank from 7 to 6 entries; ensure_builtin_cron_jobs still
    heads it (all call sites unpack position 0)."""
    helpers = _get_cron_helpers()
    assert len(helpers) == 6
    assert helpers[0].__name__ == "ensure_builtin_cron_jobs"
    assert "prune_cron" not in {getattr(h, "__name__", "") for h in helpers}


def test_all_board_routes_unpack_ensure_cron_first():
    """create/update/delete boards all unpack `ensure_cron, *_ =
    _get_cron_helpers()`; delete_board must not reintroduce a second
    unpacked slot."""
    boards_src = _src("routes/boards.py")
    assert boards_src.count("ensure_cron, *_ = _get_cron_helpers()") == 3
    assert "ensure_cron, prune_cron" not in boards_src


def test_delete_board_still_resyncs_cron_after_deletion():
    """Behavior guard: deleting a board must still call ensure_cron() through
    the same warning path — the deleted prune_cron path was a no-op."""
    boards_src = _src("routes/boards.py")
    assert "if ensure_cron:" in boards_src
    assert "ensure_cron()" in boards_src
    assert "Failed to sync cron jobs after deleting board %s: %s" in boards_src
    assert "Failed to prune cron job for deleted board" not in boards_src


def test_remaining_cron_helpers_still_returned():
    """Over-broad-delete guard: the other five helpers must survive inside
    the return tuple (8-space indent pins the tuple, not the import block)."""
    boards_src = _src("routes/boards.py")
    for name in (
        "ensure_builtin_cron_jobs",
        "trigger_builtin_job",
        "list_builtin_jobs",
        "update_builtin_job",
        "toggle_builtin_job",
        "reset_builtin_job",
    ):
        assert f"        {name},\n" in boards_src, f"{name} was dropped from the tuple"

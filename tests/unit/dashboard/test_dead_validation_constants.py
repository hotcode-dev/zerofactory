"""Regression guards for the removal of orphaned duplicate validation constants.

`VALID_ROLE_SCOPES` was defined in both dashboard/models.py and
dashboard/memory_service.py with zero consumers repo-wide; `VALID_MEMORY_STATUSES`
had a dead copy in models.py alongside the live one in memory_service.py.
These tests lock the dead copies against silent reintroduction and pin the
surviving structure the deletion must not erode: the single live
`VALID_MEMORY_STATUSES` definition, the adjacent constants in models.py, and
the live normalizers (`normalize_role_scope` / `normalize_memory_status`) that
own normalization and must stay untouched.
"""

from __future__ import annotations

from pathlib import Path

from dashboard.memory_service import normalize_memory_status, normalize_role_scope

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_DASHBOARD = _REPO_ROOT / "dashboard"


def _src(name: str) -> str:
    return (_DASHBOARD / name).read_text(encoding="utf-8")


def test_orphaned_valid_role_scopes_removed_from_both_modules():
    """VALID_ROLE_SCOPES had zero consumers; both dead copies must stay deleted."""
    assert "VALID_ROLE_SCOPES" not in _src("models.py")
    assert "VALID_ROLE_SCOPES" not in _src("memory_service.py")


def test_dead_valid_memory_statuses_copy_removed_from_models():
    """models.py's VALID_MEMORY_STATUSES copy had zero references; only the
    memory_service.py definition may survive."""
    assert "VALID_MEMORY_STATUSES" not in _src("models.py")


def test_live_valid_memory_statuses_definition_and_consumer_survive():
    """Exactly one VALID_MEMORY_STATUSES definition remains, still consulted by
    normalize_memory_status (over-broad delete guard)."""
    memory_src = _src("memory_service.py")
    assert memory_src.count("VALID_MEMORY_STATUSES =") == 1
    assert "cleaned in VALID_MEMORY_STATUSES" in memory_src


def test_adjacent_models_constants_untouched():
    """Neighbouring constants in models.py must survive the deletion."""
    models_src = _src("models.py")
    for name in (
        "VALID_STATUSES",
        "VALID_PRIORITIES",
        "VALID_MEMORY_CATEGORIES",
        "MEMORY_CONTENT_MAX_LENGTH",
    ):
        assert f"{name} =" in models_src, f"{name} was removed by an over-broad delete"


def test_normalize_role_scope_still_owns_alias_normalization():
    """normalize_role_scope was explicitly NOT rewired to the deleted set; its
    inline alias_map still owns normalization."""
    memory_src = _src("memory_service.py")
    assert '"builder": "zf-builder"' in memory_src
    assert normalize_role_scope("builder") == "zf-builder"
    assert normalize_role_scope("zf-Reviewer") == "zf-reviewer"
    assert normalize_role_scope(None) == "all"
    assert normalize_role_scope("nonsense") == "all"


def test_normalize_memory_status_still_uses_live_set():
    """The surviving VALID_MEMORY_STATUSES copy still drives status
    normalization; unknown values fall back to 'active'."""
    assert normalize_memory_status("superseded") == "superseded"
    assert normalize_memory_status("needs_reverify") == "needs_reverify"
    assert normalize_memory_status(None) == "active"
    assert normalize_memory_status("bogus") == "active"

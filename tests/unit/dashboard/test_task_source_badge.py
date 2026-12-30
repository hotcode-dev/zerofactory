"""Unit & source-inspection tests for dashboard task provenance badges."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_DASHBOARD_SRC = _REPO_ROOT / "dashboard" / "src"
_CONSTANTS_JS = _DASHBOARD_SRC / "constants.js"


def _read(relative_path: str) -> str:
    return (_DASHBOARD_SRC / relative_path).read_text(encoding="utf-8")


def _eval_resolve_task_source(payloads: list[object]) -> list[dict | None]:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available in PATH")
    script = (
        f"import {{ resolveTaskSource }} from {json.dumps(_CONSTANTS_JS.as_uri())};\n"
        f"const inputs = {json.dumps(payloads)};\n"
        "console.log(JSON.stringify(inputs.map((x) => resolveTaskSource(x))));\n"
    )
    proc = subprocess.run(
        [node, "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


def test_resolve_task_source_all_known_sources_and_edge_cases():
    cases = [
        # 0: Manual / operator
        {"source": "operator"},
        # 1: PO Ideation
        {"source": "po_ideation"},
        # 2: Session Analytics Finding (human-gated)
        {"source": "session_analytics_finding", "category": "bug-fix"},
        # 3: Session Analytics Run
        {"source": "session_analytics", "analytics_only": True},
        # 4: Idle Scanner
        {"source": "idle_scanner"},
        # 5: OpenWiki Sync
        {"source": "openwiki_sync"},
        # 6: Repo Setup
        {"source": "setup"},
        # 7: Legacy GitHub import (source missing, external_issue present)
        {
            "external_issue": {
                "source": "github",
                "id": "105",
                "key": "#105",
                "url": "https://github.com/hotcode-dev/zerohub/issues/105",
                "repo_or_project": "hotcode-dev/zerohub",
            }
        },
        # 8: github_issue without external_issue object
        {"source": "github_issue"},
        # 9: external_issue with unsafe URL is stripped
        {
            "external_issue": {
                "source": "github",
                "key": "#99",
                "url": "javascript:alert(1)",
            }
        },
        # 10: Legacy task without metadata.source -> omit badge
        {"category": "bug-fix", "dedup_key": "old-scan"},
        # 11: Empty / invalid JSON string -> omit badge
        "{not-json",
        # 12: JSON string input for session_analytics_finding
        json.dumps({"source": "session_analytics_finding"}),
        # 13: Unknown future source -> neutral formatted fallback
        {"source": "custom_cron"},
        # 14: Split child task retains inherited source
        {"source": "po_ideation", "decomposed_from": "zf-parent-1"},
    ]
    results = _eval_resolve_task_source(cases)

    assert results[0]["key"] == "operator"
    assert results[0]["icon"] == "👤"
    assert results[0]["label"] == "Manual"
    assert results[0]["url"] is None

    assert results[1]["key"] == "po_ideation"
    assert results[1]["icon"] == "💡"
    assert results[1]["label"] == "PO Proposal"
    assert "human-gated" in results[1]["title"]

    assert results[2]["key"] == "session_analytics_finding"
    assert results[2]["icon"] == "🔬"
    assert results[2]["label"] == "Analytics Finding"
    assert "human-gated" in results[2]["title"]

    assert results[3]["key"] == "session_analytics"
    assert results[3]["icon"] == "🔬"
    assert results[3]["label"] == "Analytics Run"

    assert results[4]["key"] == "idle_scanner"
    assert results[4]["label"] == "Idle Scan"

    assert results[5]["key"] == "openwiki_sync"
    assert results[5]["label"] == "OpenWiki"

    assert results[6]["key"] == "setup"
    assert results[6]["label"] == "Setup"

    assert results[7]["key"] == "github_issue"
    assert results[7]["icon"] == "🐙"
    assert results[7]["label"] == "#105"
    assert results[7]["url"] == "https://github.com/hotcode-dev/zerohub/issues/105"
    assert "hotcode-dev/zerohub" in results[7]["title"]

    assert results[8]["key"] == "github_issue"
    assert results[8]["label"] == "GitHub Issue"
    assert results[8]["url"] is None

    assert results[9]["key"] == "github_issue"
    assert results[9]["label"] == "#99"
    assert results[9]["url"] is None

    assert results[10] is None
    assert results[11] is None

    assert results[12]["key"] == "session_analytics_finding"
    assert results[12]["label"] == "Analytics Finding"

    assert results[13]["key"] == "custom_cron"
    assert results[13]["icon"] == "🏷️"
    assert results[13]["label"] == "Custom Cron"

    assert results[14]["key"] == "po_ideation"
    assert results[14]["label"] == "PO Proposal"


def test_kanban_and_task_detail_use_shared_task_source_badge():
    kanban = _read("components/KanbanBoard.jsx")
    modal = _read("modals/TaskDetailModal.jsx")
    badge = _read("components/TaskSourceBadge.jsx")

    assert 'import { TaskSourceBadge } from "./TaskSourceBadge.jsx"' in kanban
    assert (
        'React.createElement(TaskSourceBadge, { metadata: t.metadata, variant: "card" })'
        in kanban
    )
    assert 'meta.source === "po_ideation"' not in kanban

    assert (
        'import { TaskSourceBadge } from "../components/TaskSourceBadge.jsx"' in modal
    )
    assert (
        'React.createElement(TaskSourceBadge, { metadata: taskMeta, variant: "modal" })'
        in modal
    )
    assert 'taskMeta.source === "po_ideation"' not in modal

    assert 'import { resolveTaskSource } from "../constants.js"' in badge
    assert "e.stopPropagation()" in badge
    assert '"data-task-source": source.key' in badge

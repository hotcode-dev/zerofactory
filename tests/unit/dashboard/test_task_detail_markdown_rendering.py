"""Guard tests: task detail sections render agent markdown via MarkdownView.

Regression guards for zf-hdz-e18eb63c — the task detail modal (opened from a
kanban card) must render its free-text sections (Description, Goldfish audit
summary, pinned Assumptions, Technical Specification, comment bodies) through
the shared zero-dependency MarkdownView renderer instead of raw
whitespace-pre-wrap text, and MarkdownView must support fenced code blocks.

Source-inspection convention per tests/unit/dashboard/test_dashboard_css.py.
"""

from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_DASHBOARD_SRC = _REPO_ROOT / "dashboard" / "src"


def _read(relative_path):
    return (_DASHBOARD_SRC / relative_path).read_text(encoding="utf-8")


def test_task_detail_modal_imports_markdown_view():
    source = _read("modals/TaskDetailModal.jsx")
    assert 'import { MarkdownView } from "../components/MarkdownView.jsx"' in source


def test_task_detail_modal_renders_markdown_in_all_five_sections():
    source = _read("modals/TaskDetailModal.jsx")
    # Five converted sections: description, audit summary, assumptions,
    # specification, comment bodies.
    assert source.count("React.createElement(MarkdownView") >= 5


def test_task_detail_modal_dropped_pre_wrap_except_worker_log_tail():
    source = _read("modals/TaskDetailModal.jsx")
    # Exactly one whitespace-pre-wrap remains: the raw worker-log-tail <pre>,
    # which is process output, not agent markdown (spec non-goal).
    assert source.count("whitespace-pre-wrap") == 1
    assert "Show Worker Process Log Output" in source


def test_markdown_view_supports_fenced_code_blocks():
    source = _read("components/MarkdownView.jsx")
    # Fence marker detection plus a <pre>/<code> element for the block.
    assert "```" in source
    assert 'React.createElement("pre"' in source
    assert 'React.createElement("code"' in source
    # Fence content must bypass inline parsing (backticks stay literal).
    branch = source.split('if (trimmed.startsWith("```")) {')[1].split("continue;")[0]
    assert "parseInline" not in branch


def test_grill_interview_panel_still_uses_markdown_view():
    source = _read("components/GrillInterviewPanel.jsx")
    assert 'import { MarkdownView } from "./MarkdownView.jsx"' in source

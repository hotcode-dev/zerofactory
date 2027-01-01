"""Zero Factory Dashboard — Pydantic Request/Response Models and Enums."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Literal

# Ensure zerofactory plugin root is in sys.path for direct module imports
_PLUGIN_ROOT = str(Path(__file__).resolve().parent.parent)
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)

from pydantic import BaseModel, Field, model_validator

try:
    from ..paths import (  # type: ignore
        HUMAN,
        HUMAN_STAGES,
        PROFILE_MAP,
        UNASSIGNED,
        VALID_ASSIGNEES,
        VALID_TASK_STAGES,
        VALID_TODO_ASSIGNEES,
        derive_task_stage,
        derive_ui_column,
        normalize_assignee,
        normalize_blocked_reason_type,
        resolve_status_assignee,
    )
except (ImportError, ValueError):
    from paths import (  # type: ignore
        HUMAN,
        HUMAN_STAGES,
        PROFILE_MAP,
        UNASSIGNED,
        VALID_ASSIGNEES,
        VALID_TASK_STAGES,
        VALID_TODO_ASSIGNEES,
        derive_task_stage,
        derive_ui_column,
        normalize_assignee,
        normalize_blocked_reason_type,
        resolve_status_assignee,
    )

VALID_STATUSES = {"triage", "todo", "running", "blocked", "done"}
VALID_PRIORITIES = {"P0", "P1", "P2", "P3"}
VALID_MEMORY_CATEGORIES = {
    "decision",
    "gotcha",
    "convention",
    "rejected_path",
    "rejected_proposal",
    "general",
}

# Hard bound for manually written memory content (API + CLI). The auto-record
# path caps at 1000 chars; manual writes get a tighter 500-char cap so a single
# oversized blob can never bloat storage or the pre-injected worker prompt.
MEMORY_CONTENT_MAX_LENGTH = 500

ACTIVITY_ACTORS: list[str] = [
    "zf-orchestrator",
    "zf-builder",
    "zf-reviewer",
    "zf-goldfish",
    "dispatcher",
    "user",
    "other",
]


class BoardRepoCreate(BaseModel):
    repo_alias: str = Field(
        ...,
        min_length=1,
        max_length=128,
        description="Friendly alias (e.g. common-lib, order-service)",
    )
    git_url: str = Field(..., min_length=1, description="Remote Git URL")
    target_branch: str | None = Field(default="main", description="Target base branch")
    additional_reviewer_usernames: list[str] | None = Field(
        default_factory=list,
        description="Additional GitHub usernames whose PR feedback is trusted",
    )
    role: str | None = Field(
        default=None,
        description="Optional classification (service, library, worker, etc.)",
    )
    is_primary: bool | None = Field(default=None, description="Legacy/optional flag")


class BoardRepoUpdate(BaseModel):
    git_url: str | None = None
    target_branch: str | None = None
    additional_reviewer_usernames: list[str] | None = None
    role: str | None = None
    is_primary: bool | None = None


class BoardArchitectureUpdate(BaseModel):
    architecture: str = Field(
        ...,
        description="Hybrid YAML frontmatter + Markdown body describing architecture",
    )


class BoardCreate(BaseModel):
    slug: str | None = Field(
        default=None,
        description="Board slug / identifier. If omitted, derived from git_url or first repository.",
    )
    git_url: str | None = Field(
        default=None,
        description="Remote Git URL for initial repository (if repositories list is omitted)",
    )
    description: str | None = ""
    target_branch: str | None = Field(
        default="",
        description="Target/base branch to branch off and merge PRs into (e.g. main)",
    )
    max_concurrent_running: int | None = Field(
        default=1,
        ge=1,
        description="Max tasks running in parallel on this board (default 1)",
    )
    auto_record_memory: bool | None = Field(
        default=True,
        description="Enable automatic memory recording from reviewer feedback",
    )
    additional_reviewer_usernames: list[str] | None = Field(
        default_factory=list,
        description="Additional GitHub usernames whose PR feedback is trusted",
    )
    automerge: bool | None = Field(
        default=False,
        description="Enable automatic PR merging upon review approval",
    )
    quality_mode: Literal["default", "thorough"] | None = Field(
        default="default",
        description="Per-board quality mode ('default' or 'thorough')",
    )
    auto_egm_enabled: bool | None = Field(
        default=None,
        description="Enable creation-time standalone Auto EGM routing for new non-external triage tasks",
    )
    skip_ci_commits: bool | None = Field(
        default=False,
        description="Append [skip ci] to autonomous commits, branch-sync merges, and squash auto-merges",
    )
    auto_setup_precommit: bool | None = Field(
        default=False,
        description="Automatically trigger setup task for .zerofactory/precommit.sh if missing",
    )
    auto_setup_prestart: bool | None = Field(
        default=False,
        description="Automatically trigger setup task for .zerofactory/prestart.sh if missing",
    )
    architecture: str | None = Field(
        default="",
        description="Inter-service architecture and dependency notes",
    )
    repositories: list[BoardRepoCreate] | None = Field(
        default=None,
        description="List of linked repositories for this board",
    )

    @model_validator(mode="after")
    def validate_repositories_or_git_url(self):
        has_git_url = bool(self.git_url and self.git_url.strip())
        has_repos = bool(self.repositories and len(self.repositories) > 0)
        if not has_git_url and not has_repos:
            raise ValueError(
                "Either git_url or repositories must be provided and non-empty"
            )
        return self


class BoardUpdate(BaseModel):
    description: str | None = None
    git_url: str | None = None
    target_branch: str | None = Field(
        default=None,
        description="Target/base branch to branch off and merge PRs into (e.g. main)",
    )
    max_concurrent_running: int | None = Field(
        default=None, ge=1, description="Max tasks running in parallel on this board"
    )
    auto_record_memory: bool | None = Field(
        default=None,
        description="Enable automatic memory recording from reviewer feedback",
    )
    automerge: bool | None = Field(
        default=None,
        description="Enable automatic PR merging upon review approval",
    )
    quality_mode: Literal["default", "thorough"] | None = Field(
        default=None,
        description="Per-board quality mode ('default' or 'thorough')",
    )
    auto_egm_enabled: bool | None = Field(
        default=None,
        description="Enable creation-time standalone Auto EGM routing for new non-external triage tasks",
    )
    skip_ci_commits: bool | None = Field(
        default=None,
        description="Append [skip ci] to autonomous commits, branch-sync merges, and squash auto-merges",
    )
    enabled: bool | None = Field(
        default=None,
        description="Enable or pause autonomous execution for this board",
    )
    additional_reviewer_usernames: list[str] | None = Field(
        default=None,
        description="Additional GitHub usernames whose PR feedback is trusted",
    )
    architecture: str | None = Field(
        default=None,
        description="Inter-service architecture and dependency notes",
    )
    repositories: list[BoardRepoCreate] | None = Field(
        default=None,
        description="Optional list of linked repositories to create/update",
    )


class BoardTestClone(BaseModel):
    git_url: str = Field(
        ..., min_length=1, description="Remote Git URL to test cloning"
    )
    slug: str | None = Field(default=None, description="Optional board slug")
    repo_alias: str | None = Field(
        default=None, description="Optional repository alias"
    )


class TaskCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=256)
    description: str | None = ""
    board_slug: str | None = None
    repo_alias: str | None = None
    status: str | None = "triage"
    assignee: str | None = "unassigned"
    priority: str | None = "P2"
    workspace_path: str | None = None
    workspace_kind: str | None = "worktree"
    branch_name: str | None = None
    pr_url: str | None = None
    tenant: str | None = ""
    tags: list[str] | None = []
    parent_id: str | None = None
    files: list[str] | None = []
    category: str | None = "bug-fix"
    dedup_key: str | None = None
    actor: str | None = None
    target_repos: list[str] | None = None
    task_id: str | None = None
    metadata: dict[str, Any] | None = None


class TaskUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    specification: str | None = None
    board_slug: str | None = None
    repo_alias: str | None = None
    target_repos: list[str] | None = None
    status: str | None = None
    assignee: str | None = None
    priority: str | None = None
    workspace_path: str | None = None
    workspace_kind: str | None = None
    branch_name: str | None = None
    pr_url: str | None = None
    tenant: str | None = None
    tags: list[str] | None = None
    metadata: dict[str, Any] | None = None


class TaskMove(BaseModel):
    status: str = Field(..., pattern="^(human|triage|todo|running|blocked|done)$")
    actor: str | None = "user"
    reason: str | None = None
    assignee: str | None = None


class TaskTriageRequest(BaseModel):
    mode: str | None = Field(
        default="grill",
        description="Triage mode: 'grill' (Grill-with-Docs) or 'egm' (Sequential Elephant-Goldfish Model)",
    )
    actor: str | None = Field(default="user", description="Actor triggering triage")


class TaskSplitRequest(BaseModel):
    repos: list[str] | None = None
    tasks: list[dict[str, Any]] | None = None
    actor: str | None = None


class TaskApproveRequest(BaseModel):
    split: bool | None = Field(
        default=False,
        description="Whether to split into sub-tasks (if multi-repo or explicitly requested)",
    )
    actor: str | None = Field(
        default="user", description="Actor approving task specification"
    )


class TaskRejectRequest(BaseModel):
    feedback: str = Field(
        ...,
        min_length=1,
        description="Feedback or required changes for specification revision",
    )
    actor: str | None = Field(
        default="user", description="Actor rejecting or requesting revision"
    )


class TaskRecoverRequest(BaseModel):
    guidance: str | None = Field(
        default=None, description="Diagnostic guidance or instructions for zf-builder"
    )
    actor: str | None = Field(
        default="user", description="Actor executing recovery (zf-orchestrator or user)"
    )


class TaskReportBugRequest(BaseModel):
    title: str = Field(
        ..., min_length=5, description="Issue title for hotcode-dev/zerofactory"
    )
    body: str | None = Field(
        default=None, description="Detailed defect description and trace"
    )
    actor: str | None = Field(default="user", description="Actor filing bug report")
    create_issue: bool | None = Field(
        default=None,
        description="Whether to create a GitHub issue on hotcode-dev/zerofactory (defaults to global setting if omitted)",
    )


class TaskRequestFeatureRequest(BaseModel):
    title: str = Field(
        ...,
        min_length=5,
        description="Feature request title for hotcode-dev/zerofactory",
    )
    body: str | None = Field(
        default=None,
        description="Detailed problem evidence and proposed Zero Factory improvement",
    )
    board_slug: str | None = Field(
        default=None, description="Optional source board slug for telemetry context"
    )
    actor: str | None = Field(
        default="user", description="Actor filing feature request"
    )
    create_issue: bool | None = Field(
        default=None,
        description="Whether to create a GitHub issue on hotcode-dev/zerofactory (defaults to global auto_create_github_issues if omitted)",
    )


class CommentCreate(BaseModel):
    author: str | None = Field(default=None, max_length=64)
    body: str = Field(..., min_length=1)


class InterviewReply(BaseModel):
    selection: str = Field(
        ..., min_length=1, description="Selected option or response text"
    )
    notes: str | None = Field(
        default="", description="Optional additional clarifications or modifications"
    )
    advance: bool | None = Field(
        default=True, description="Whether to immediately resume triage dispatch"
    )


class DependencyLink(BaseModel):
    parent_id: str | None = None
    child_id: str | None = None
    link_type: str | None = "blocks"


class SettingsUpdate(BaseModel):
    max_active_tasks: int | None = Field(
        default=None,
        ge=1,
        description="Max total active tasks across all boards in running",
    )
    max_concurrent_llm_workers: int | None = Field(
        default=None,
        ge=1,
        description="Max concurrent task and scanner LLM workers across all boards",
    )
    activity_retention_days: int | None = Field(
        default=None,
        ge=1,
        description="Days to retain task_activity log rows before pruning (default 7)",
    )
    done_archive_days: int | None = Field(
        default=None,
        ge=0,
        description="Days before done tasks collapse into the Done archive without deleting history (default 7, 0 disables)",
    )
    task_timeout_seconds: int | None = Field(
        default=None,
        ge=1,
        description="Max running duration (seconds) before worker is considered stuck (default 3600)",
    )
    inactivity_timeout_seconds: int | None = Field(
        default=None,
        ge=1,
        description="Max idle duration (seconds) with no log output before worker is considered hung (default 900)",
    )
    precommit_timeout_seconds: int | None = Field(
        default=None,
        ge=1,
        description="Max execution duration (seconds) for deterministic .zerofactory/precommit.sh gate runs (default 300)",
    )
    max_turns: int | None = Field(
        default=None,
        ge=1,
        description="Global max turns limit applied uniformly across all spawned agent workers and background cron jobs (default 100)",
    )
    auto_record_memory: bool | None = Field(
        default=None,
        description="Automatically record gotchas/conventions to board memory on reviewer feedback",
    )
    auto_create_github_issues: bool | None = Field(
        default=None,
        description="Automatically file GitHub issues on hotcode-dev/zerofactory for platform defects and AI Session Analytics feature requests",
    )
    allow_unattended_approvals: bool | None = Field(
        default=None,
        description="Allow workers/scanners to pass --yolo and --accept-hooks unattended",
    )
    auto_start_dispatcher: bool | None = Field(
        default=None,
        description="Automatically start the background dispatcher during plugin register()",
    )


class MemoryCreate(BaseModel):
    category: str | None = Field(
        default="general",
        description="Category: decision, gotcha, convention, rejected_path, general",
    )
    content: str = Field(
        ...,
        min_length=1,
        max_length=MEMORY_CONTENT_MAX_LENGTH,
        description=f"Memory content / rule / finding (max {MEMORY_CONTENT_MAX_LENGTH} chars)",
    )
    tags: list[str] | None = Field(
        default_factory=list, description="Tags for categorization"
    )
    author: str | None = Field(default="user", description="Author: agent name or user")
    task_id: str | None = Field(
        default=None, description="Related task ID if applicable"
    )
    role_scope: str | None = Field(
        default="all",
        description="Target agent profile scope: all, zf-builder, zf-reviewer, zf-orchestrator, zf-goldfish",
    )
    scope_paths: list[str] | None = Field(
        default_factory=list,
        description="Repo-relative file paths/prefixes anchored to this memory",
    )
    evidence_sha: str | None = Field(
        default=None,
        description="Git commit SHA when this memory was recorded or verified",
    )
    supersedes: str | None = Field(
        default=None,
        description="Optional existing memory ID to mark superseded by this new entry",
    )


class MemoryUpdate(BaseModel):
    category: str | None = None
    content: str | None = Field(
        default=None,
        min_length=1,
        max_length=MEMORY_CONTENT_MAX_LENGTH,
        description=f"Replacement memory content (max {MEMORY_CONTENT_MAX_LENGTH} chars); omitted to keep current content",
    )
    tags: list[str] | None = None
    author: str | None = None
    task_id: str | None = None
    status: str | None = None
    role_scope: str | None = None
    scope_paths: list[str] | None = None
    evidence_sha: str | None = None
    superseded_by: str | None = None


class MemoryReflectRequest(BaseModel):
    use_llm: bool = Field(
        default=True,
        description="Run LLM consolidation after deterministic staleness/dedup hygiene",
    )
    dry_run: bool = Field(
        default=False,
        description="Preview Reflect actions without mutating board_memories",
    )


class TaskDismissRequest(BaseModel):
    reason: str | None = Field(
        default=None,
        description="Optional human reason recorded into rejected_proposal memory",
    )
    actor: str | None = Field(
        default=None,
        description="Actor dismissing the task (defaults to active profile or 'user')",
    )


class CronToggleRequest(BaseModel):
    enabled: bool | None = Field(
        default=None,
        description="Toggle status: true to enable/activate, false to pause",
    )


class CronJobUpdate(BaseModel):
    enabled: bool | None = None
    scan_on_idle: bool | None = Field(
        default=None,
        description="Whether to scan when the board is idle and capacity is available",
    )
    idle_scan_cooldown_minutes: int | None = Field(
        default=None, ge=1, le=10080, description="Minimum minutes between idle scans"
    )
    idle_scan_max_todo: int | None = Field(
        default=None,
        ge=1,
        le=50,
        description="Max todo tasks before pausing idle scans",
    )
    po_ideation_interval_hours: int | None = Field(
        default=None,
        ge=6,
        le=168,
        description="Hours between scheduled PO ideation runs (6-168)",
    )
    interval_hours: int | None = Field(
        default=None,
        ge=1,
        le=168,
        description="Interval in hours for global summary/analytics cron jobs (1-168)",
    )
    minutes: int | None = Field(default=None, ge=1, description="Interval in minutes")
    interval_minutes: int | None = Field(
        default=None, ge=1, le=43200, description="Custom cron interval in minutes"
    )
    cron_expr: str | None = Field(
        default=None, description="Standard cron expression (min hr dom mon dow)"
    )
    schedule_kind: str | None = Field(
        default=None, description="Schedule type: interval, cron, or idle"
    )
    kind: str | None = Field(
        default=None, description="Custom cron kind: script, llm, or both"
    )
    description: str | None = Field(
        default=None, description="Description of the cron job"
    )
    board_slug: str | None = Field(
        default=None, description="Optional board slug (omit/null for global)"
    )
    clear_board: bool | None = Field(
        default=None, description="When true, converts a board custom cron to global"
    )
    script: str | None = Field(
        default=None, description="Shell command or script path (bash -lc)"
    )
    prompt: str | None = Field(default=None, description="Task execution prompt")
    profile: str | None = Field(
        default=None, description="Hermes zf-* profile for LLM execution"
    )
    model: str | None = Field(default=None, description="LLM model override")
    workdir: str | None = Field(default=None, description="Working directory path")
    script_timeout_seconds: int | None = Field(
        default=None, ge=5, le=1800, description="Script timeout in seconds"
    )
    llm_timeout_seconds: int | None = Field(
        default=None,
        ge=30,
        le=86400,
        description="Deprecated; LLM crons use global task_timeout_seconds and inactivity_timeout_seconds",
    )
    max_turns: int | None = Field(
        default=None, ge=1, le=500, description="Max LLM turns override"
    )
    clear_max_turns: bool | None = Field(
        default=None, description="When true, reverts max_turns to global default"
    )
    created_by: str | None = Field(
        default=None, description="Actor creating/updating the custom cron"
    )
    name: str | None = Field(default=None, description="Display name of the job")


class CustomCronCreate(BaseModel):
    id: str | None = Field(
        default=None, description="Optional custom ID (normalized to custom-<slug>)"
    )
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    board_slug: str | None = Field(
        default=None, description="Optional board slug (null/empty = global)"
    )
    kind: str = Field(
        default="script", description="Execution mode: script, llm, or both"
    )
    schedule_kind: str | None = Field(
        default=None, description="interval or cron (auto-detected if omitted)"
    )
    interval_minutes: int | None = Field(default=None, ge=1, le=43200)
    interval_hours: int | None = Field(default=None, ge=1, le=720)
    cron_expr: str | None = Field(default=None)
    script: str = Field(default="")
    prompt: str = Field(default="")
    profile: str = Field(default="zf-orchestrator")
    workdir: str = Field(default="")
    script_timeout_seconds: int = Field(default=120, ge=5, le=1800)
    llm_timeout_seconds: int = Field(default=3600, ge=30, le=86400)
    max_turns: int | None = Field(default=None, ge=1, le=500)
    enabled: bool = Field(default=True)
    created_by: str = Field(default="user")

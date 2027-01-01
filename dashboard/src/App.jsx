import React, { useState, useEffect, useMemo, useCallback, useRef } from "react";
import { fetchJSON } from "./sdk.js";
import { API_BASE, COLUMNS, NEXT_STATUS_MAP, STAGE_META } from "./constants.js";
import { Header, MobileBottomNav } from "./components/Header.jsx";
import { OverviewSummaryStrip } from "./components/OverviewSummaryStrip.jsx";
import { StatsBar } from "./components/StatsBar.jsx";
import { FilterBar } from "./components/FilterBar.jsx";
import { SetupBanners } from "./components/SetupBanners.jsx";
import { KanbanBoard } from "./components/KanbanBoard.jsx";
import { EmptyBoardState } from "./components/EmptyBoardState.jsx";
import { Toast } from "./components/Toast.jsx";
import { ConfirmDialog } from "./components/ConfirmDialog.jsx";
import { AgentsView } from "./views/AgentsView.jsx";
import { InstructionsView } from "./views/InstructionsView.jsx";
import { TaskDetailModal } from "./modals/TaskDetailModal.jsx";
import { NewTaskModal } from "./modals/NewTaskModal.jsx";
import { NewBoardModal } from "./modals/NewBoardModal.jsx";
import { EditBoardModal } from "./modals/EditBoardModal.jsx";
import { SettingsView } from "./views/SettingsView.jsx";
import { CronView } from "./views/CronView.jsx";
import { AddMemoryModal } from "./modals/AddMemoryModal.jsx";

const DEFAULT_SETTINGS_FORM = {
  max_active_tasks: 10,
  max_concurrent_llm_workers: 10,
  max_turns: 100,
  done_archive_days: 7,
  task_timeout_seconds: 3600,
  inactivity_timeout_seconds: 900,
  precommit_timeout_seconds: 300,
  auto_record_memory: true,
  auto_create_github_issues: false,
  auto_start_dispatcher: false
};

function extractSettingsForm(src = {}) {
  return {
    max_active_tasks: src.max_active_tasks ?? 10,
    max_concurrent_llm_workers: src.max_concurrent_llm_workers ?? 10,
    max_turns: src.max_turns ?? 100,
    done_archive_days: src.done_archive_days ?? 7,
    task_timeout_seconds: src.task_timeout_seconds ?? 3600,
    inactivity_timeout_seconds: src.inactivity_timeout_seconds ?? 900,
    precommit_timeout_seconds: src.precommit_timeout_seconds ?? 300,
    auto_record_memory: src.auto_record_memory ?? true,
    auto_create_github_issues: Boolean(src.auto_create_github_issues),
    auto_start_dispatcher: Boolean(src.auto_start_dispatcher)
  };
}

function areSettingsEqual(a, b) {
  const numKeys = [
    "max_active_tasks",
    "max_concurrent_llm_workers",
    "max_turns",
    "done_archive_days",
    "task_timeout_seconds",
    "inactivity_timeout_seconds",
    "precommit_timeout_seconds"
  ];
  const boolKeys = [
    "auto_record_memory",
    "auto_create_github_issues",
    "auto_start_dispatcher"
  ];
  for (const k of numKeys) {
    if (String(a[k] ?? "") !== String(b[k] ?? "")) return false;
  }
  for (const k of boolKeys) {
    if (Boolean(a[k]) !== Boolean(b[k])) return false;
  }
  return true;
}

export function ZeroFactoryKanbanApp() {
    const [boards, setBoards] = useState([]);
    const [selectedBoard, setSelectedBoard] = useState("all");
    const boardsRef = useRef(boards);
    boardsRef.current = boards;
    const selectedBoardRef = useRef(selectedBoard);
    selectedBoardRef.current = selectedBoard;
    const [tasks, setTasks] = useState([]);
    const [stats, setStats] = useState(null);
    const [loading, setLoading] = useState(true);
    const [searchQuery, setSearchQuery] = useState("");
    const [assigneeFilter, setAssigneeFilter] = useState("all");
    const [priorityFilter, setPriorityFilter] = useState("all");
    const [prFilter, setPrFilter] = useState("all");
    const [autoRefresh, setAutoRefresh] = useState(true);
    const [isDispatching, setIsDispatching] = useState(false);
    const [dragOverCol, setDragOverCol] = useState(null);
    const [toast, setToast] = useState(null);

    // Modals
    const [selectedTask, setSelectedTask] = useState(null);
    const [showNewTaskModal, setShowNewTaskModal] = useState(false);
    const [showNewBoardModal, setShowNewBoardModal] = useState(false);
    const [showEditBoardModal, setShowEditBoardModal] = useState(false);
    const [settingsForm, setSettingsForm] = useState(DEFAULT_SETTINGS_FORM);
    const [savedSettings, setSavedSettings] = useState(DEFAULT_SETTINGS_FORM);
    const hasUnsavedSettings = useMemo(
      () => !areSettingsEqual(settingsForm, savedSettings),
      [settingsForm, savedSettings]
    );
    const hasUnsavedSettingsRef = useRef(hasUnsavedSettings);
    hasUnsavedSettingsRef.current = hasUnsavedSettings;
    const [isSavingSettings, setIsSavingSettings] = useState(false);
    const [isSyncingProfiles, setIsSyncingProfiles] = useState(false);
    const [syncProfilesResult, setSyncProfilesResult] = useState(null);
    const [syncForce, setSyncForce] = useState(false);
    // Overview Summary & AI Session Analytics State (driven by Cron config)
    const [overviewSummaryEnabled, setOverviewSummaryEnabled] = useState(true);
    const [sessionAnalyticsEnabled, setSessionAnalyticsEnabled] = useState(false);
    const [latestOverviewSummary, setLatestOverviewSummary] = useState(null);
    const [overviewSummaryExpanded, setOverviewSummaryExpanded] = useState(false);
    const [analyticsImprovements, setAnalyticsImprovements] = useState(null);
    const [analyticsExpanded, setAnalyticsExpanded] = useState(false);
    const [summaries, setSummaries] = useState([]);
    const [summariesTotal, setSummariesTotal] = useState(0);
    const [summariesLoading, setSummariesLoading] = useState(false);
    const [summaryKindFilter, setSummaryKindFilter] = useState("all");
    const [isRunningOverview, setIsRunningOverview] = useState(false);
    const [isRunningAnalytics, setIsRunningAnalytics] = useState(false);
    const [activeAnalyticsTasks, setActiveAnalyticsTasks] = useState([]);
    const [cronJobs, setCronJobs] = useState([]);
    const [cronSchedulerEnabled, setCronSchedulerEnabled] = useState(true);
    const [loadingCron, setLoadingCron] = useState(false);
    const [cronFilterTab, setCronFilterTab] = useState("all");
    const [runningCronId, setRunningCronId] = useState(null);
    const [editingCronId, setEditingCronId] = useState(null);
    const [cronEditForms, setCronEditForms] = useState({});
    const [cronSearchQuery, setCronSearchQuery] = useState("");
    const [cronSummary, setCronSummary] = useState(null);
    const [isSummarizingCron, setIsSummarizingCron] = useState(false);
    const [newCommentText, setNewCommentText] = useState("");
    const [activeView, setActiveViewState] = useState("board"); // "board" | "agents" | "cron" | "settings" | "instructions"
    const activeViewRef = useRef(activeView);
    activeViewRef.current = activeView;
    const [previousView, setPreviousView] = useState("board");
    const setActiveView = useCallback((nextView) => {
      const curr = activeViewRef.current;
      const normalizeTab = (v) => (v === "sessions" || v === "activities" ? "agents" : v);
      if (nextView === "instructions") {
        if (curr !== "instructions") {
          setPreviousView(normalizeTab(curr));
        }
      } else {
        setPreviousView(normalizeTab(nextView));
      }
      setActiveViewState(nextView);
    }, []);
    const handleToggleGuide = useCallback(() => {
      if (activeViewRef.current === "instructions") {
        setActiveViewState(previousView || "board");
      } else {
        setActiveView("instructions");
      }
    }, [previousView, setActiveView]);
    const [instructionTab, setInstructionTab] = useState("overview");
    const handleOpenScheduledAutomationGuide = useCallback(() => {
      setInstructionTab("crons");
      setActiveView("instructions");
    }, [setActiveView]);
    const [selectedSessionIdx, setSelectedSessionIdx] = useState(0);

    // Unified Agents View State (Sessions | Activity | Memory)
    const SPECIALIST_IDS = ["zf-orchestrator", "zf-goldfish", "zf-builder", "zf-reviewer"];
    const [selectedAgent, setSelectedAgent] = useState("all");
    const [sessionsList, setSessionsList] = useState([]);
    const [sessionsLoading, setSessionsLoading] = useState(false);
    const [sessionsStatusFilter, setSessionsStatusFilter] = useState("all");
    const [sessionsSearchQuery, setSessionsSearchQuery] = useState("");
    const [stoppingSessionId, setStoppingSessionId] = useState(null);

    const [agentsList, setAgentsList] = useState([]);
    const [agentsLoading, setAgentsLoading] = useState(false);
    const [agentsSubTab, setAgentsSubTab] = useState("sessions"); // "sessions" | "activity" | "memory"
    const [boardMemories, setBoardMemories] = useState([]);
    const [memoriesLoading, setMemoriesLoading] = useState(false);
    const [memoriesLoadingMore, setMemoriesLoadingMore] = useState(false);
    const [memoriesTotal, setMemoriesTotal] = useState(0);
    const [memoryCategoryCounts, setMemoryCategoryCounts] = useState(null);
    const [memoryStatusCounts, setMemoryStatusCounts] = useState(null);
    const [memoryStatusFilter, setMemoryStatusFilter] = useState("active");
    const [memoryCategoryFilter, setMemoryCategoryFilter] = useState("all");
    const [memorySearchQuery, setMemorySearchQuery] = useState("");
    const memoryStatusFilterRef = useRef("active");
    memoryStatusFilterRef.current = memoryStatusFilter;
    const memoryCategoryFilterRef = useRef("all");
    memoryCategoryFilterRef.current = memoryCategoryFilter;
    const memorySearchQueryRef = useRef("");
    memorySearchQueryRef.current = memorySearchQuery;
    const [showAddMemoryModal, setShowAddMemoryModal] = useState(false);
    const [newMemoryForm, setNewMemoryForm] = useState({ category: "general", content: "", tags: "", author: "user", task_id: "" });
    const [submittingMemory, setSubmittingMemory] = useState(false);

    // Activity Sub-Tab State (scoped by global selectedBoard)
    const [activities, setActivities] = useState([]);
    const [activitiesTotal, setActivitiesTotal] = useState(0);
    const [activitiesStats, setActivitiesStats] = useState(null);
    const [activitiesFilterOptions, setActivitiesFilterOptions] = useState({ actors: [], actions: [], boards: [], assignees: [] });
    const [activitiesLoading, setActivitiesLoading] = useState(false);
    const [activityActorFilter, setActivityActorFilter] = useState("all");
    const [activityActionFilter, setActivityActionFilter] = useState("all");
    const [activitySearchQuery, setActivitySearchQuery] = useState("");
    const [activityPage, setActivityPage] = useState(0);
    const [activityLimit] = useState(15);
    const [expandedActivityId, setExpandedActivityId] = useState(null);

    const handleSelectSpecialist = useCallback((agentId, opts = {}) => {
      const exact = Boolean(opts.exact);
      if (exact) {
        const next = agentId || "all";
        setSelectedAgent(next);
        setActivityActorFilter(next);
        setActivityPage(0);
        return;
      }
      if (agentsSubTab === "memory") {
        setAgentsSubTab("sessions");
        setSelectedAgent(agentId);
        setActivityActorFilter(agentId);
        setActivityPage(0);
        return;
      }
      setSelectedAgent((prev) => {
        const next = prev === agentId ? "all" : agentId;
        setActivityActorFilter(next);
        setActivityPage(0);
        return next;
      });
    }, [agentsSubTab]);

    const handleActivityActorChange = useCallback((actor) => {
      const next = actor || "all";
      setActivityActorFilter(next);
      setActivityPage(0);
      if (next === "all" || SPECIALIST_IDS.includes(next)) {
        setSelectedAgent(next);
      } else {
        setSelectedAgent("all");
      }
    }, []);

    // Form States
    const [newTaskForm, setNewTaskForm] = useState({
      title: "",
      description: "",
      status: "triage",
      priority: "P2",
      assignee: "unassigned",
      tenant: "",
      pr_url: "",
      board_slug: "",
      repo_alias: "",
      target_repos: []
    });

    const [newBoardForm, setNewBoardForm] = useState({
      slug: "",
      git_url: "",
      description: "",
      target_branch: "main",
      repositories: [
        { repo_alias: "", git_url: "", target_branch: "main", additional_reviewer_usernames: "" }
      ],
      architecture: "",
      max_concurrent_running: 1,
      auto_record_memory: true,
      automerge: false,
      quality_mode: "default",
      auto_egm_enabled: false,
      skip_ci_commits: false,
      enabled: true,
      additional_reviewer_usernames: "",
      auto_setup_precommit: true,
      auto_setup_prestart: false
    });

    const [editBoardForm, setEditBoardForm] = useState({
      slug: "",
      git_url: "",
      description: "",
      target_branch: "main",
      architecture: "",
      repositories: [],
      max_concurrent_running: 1,
      auto_record_memory: true,
      automerge: false,
      quality_mode: "default",
      auto_egm_enabled: false,
      skip_ci_commits: false,
      enabled: true,
      additional_reviewer_usernames: ""
    });

    const [precommitStatus, setPrecommitStatus] = useState(null);
    const [precommitStatuses, setPrecommitStatuses] = useState({});
    const [isLoadingPrecommit, setIsLoadingPrecommit] = useState(false);
    const [isSettingUpPrecommit, setIsSettingUpPrecommit] = useState(false);

    const [prestartStatus, setPrestartStatus] = useState(null);
    const [prestartStatuses, setPrestartStatuses] = useState({});
    const [isLoadingPrestart, setIsLoadingPrestart] = useState(false);
    const [isSettingUpPrestart, setIsSettingUpPrestart] = useState(false);

    const [openwikiStatus, setOpenwikiStatus] = useState(null);
    const [openwikiStatuses, setOpenwikiStatuses] = useState({});
    const [isLoadingOpenwiki, setIsLoadingOpenwiki] = useState(false);
    const [isSettingUpOpenwiki, setIsSettingUpOpenwiki] = useState(false);

    const [ghIssuesStatus, setGhIssuesStatus] = useState(null);
    const [ghIssuesStatuses, setGhIssuesStatuses] = useState({});
    const [isLoadingGhIssues, setIsLoadingGhIssues] = useState(false);
    const [isSettingUpGhIssues, setIsSettingUpGhIssues] = useState(false);
    const [isSyncingIssues, setIsSyncingIssues] = useState(false);
    const [setupStatus, setSetupStatus] = useState(null);
    const [isTogglingDispatcher, setIsTogglingDispatcher] = useState(false);

    const loadSetupStatus = useCallback(async () => {
      try {
        const res = await fetchJSON(API_BASE + "/setup/status");
        if (res && res.ok) setSetupStatus(res);
      } catch (e) {
        // Ignore transient status fetch errors
      }
    }, [fetchJSON]);

    const [createBoardError, setCreateBoardError] = useState("");
    const [isSubmittingBoard, setIsSubmittingBoard] = useState(false);
    const [isSubmittingTask, setIsSubmittingTask] = useState(false);
    const [isTestingClone, setIsTestingClone] = useState(false);
    const [cloneTestResult, setCloneTestResult] = useState(null);

    const handleOpenNewBoardModal = () => {
      setCreateBoardError("");
      setCloneTestResult(null);
      setNewBoardForm({
        git_url: "",
        description: "",
        target_branch: "",
        max_concurrent_running: 1,
        auto_record_memory: true,
        automerge: false,
        quality_mode: "default",
        additional_reviewer_usernames: "",
        auto_setup_precommit: true,
        auto_setup_prestart: false
      });
      setShowNewBoardModal(true);
    };

    const loadSettings = useCallback(async ({ force = false } = {}) => {
      try {
        const data = await fetchJSON(API_BASE + "/settings");
        if (data && data.settings) {
          const isCronEnabled = data.settings.enable_cron_scheduler ?? true;
          const next = extractSettingsForm(data.settings);
          setSavedSettings(next);
          if (force || !hasUnsavedSettingsRef.current) {
            setSettingsForm(next);
          }
          setCronSchedulerEnabled(isCronEnabled);
        }
      } catch (e) {
        console.error("Failed to load settings", e);
      }
    }, []);

    const handleResetSettings = useCallback(() => {
      setSettingsForm(savedSettings);
    }, [savedSettings]);

    const handleSaveSettings = async (e) => {
      if (e && e.preventDefault) e.preventDefault();
      setIsSavingSettings(true);
      try {
        const payload = {
          max_active_tasks: Math.max(1, parseInt(settingsForm.max_active_tasks, 10) || 10),
          max_concurrent_llm_workers: Math.max(1, parseInt(settingsForm.max_concurrent_llm_workers, 10) || 10),
          max_turns: Math.max(1, parseInt(settingsForm.max_turns, 10) || 100),
          done_archive_days: Math.max(0, Number.isNaN(parseInt(settingsForm.done_archive_days, 10)) ? 7 : parseInt(settingsForm.done_archive_days, 10)),
          task_timeout_seconds: Math.max(1, parseInt(settingsForm.task_timeout_seconds, 10) || 3600),
          inactivity_timeout_seconds: Math.max(1, parseInt(settingsForm.inactivity_timeout_seconds, 10) || 900),
          precommit_timeout_seconds: Math.max(1, parseInt(settingsForm.precommit_timeout_seconds, 10) || 300),
          auto_record_memory: Boolean(settingsForm.auto_record_memory !== false),
          auto_create_github_issues: Boolean(settingsForm.auto_create_github_issues),
          auto_start_dispatcher: Boolean(settingsForm.auto_start_dispatcher)
        };
        const res = await fetchJSON(API_BASE + "/settings", {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload)
        });
        if (res && res.settings) {
          const next = extractSettingsForm(res.settings);
          setSavedSettings(next);
          setSettingsForm(next);
        }
        loadLatestOverviewSummary(selectedBoardRef.current);
        loadCronJobs();
        showToast("Global settings saved successfully!", "success");
      } catch (err) {
        showToast("Failed to save settings: " + (err.message || String(err)), "error");
      } finally {
        setIsSavingSettings(false);
      }
    };

    const handleSyncProfiles = async () => {
      setIsSyncingProfiles(true);
      setSyncProfilesResult(null);
      try {
        const queryParams = syncForce ? "?force=true" : "";
        const res = await fetchJSON(API_BASE + "/settings/profiles/sync" + queryParams, {
          method: "POST"
        });
        if (res && res.ok) {
          const detail = res.result;
          let msg = res.message || "Profiles synced successfully!";
          if (detail) {
            const parts = [];
            if (detail.updated && detail.updated.length) parts.push("Updated: " + detail.updated.join(", "));
            if (detail.created && detail.created.length) parts.push("Created: " + detail.created.join(", "));
            if (detail.existing && detail.existing.length) parts.push("Verified: " + detail.existing.join(", "));
            if (parts.length) msg = parts.join(" | ");
          }
          setSyncProfilesResult({ ok: true, message: msg });
          showToast("Agent profiles synchronized successfully!", "success");
          loadSetupStatus();
        } else {
          const errMsg = (res && res.error) || "Failed to sync profiles";
          setSyncProfilesResult({ ok: false, message: errMsg });
          showToast(errMsg, "error");
        }
      } catch (err) {
        const errMsg = err.message || String(err);
        setSyncProfilesResult({ ok: false, message: errMsg });
        showToast("Error syncing profiles: " + errMsg, "error");
      } finally {
        setIsSyncingProfiles(false);
      }
    };

    // Toast helper (clears previous timer so rapid actions don't dismiss the latest toast)
    const toastTimerRef = useRef(null);
    const showToast = useCallback((msg, type = "info") => {
      if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
      setToast({ message: msg, msg, type });
      toastTimerRef.current = setTimeout(() => {
        setToast(null);
        toastTimerRef.current = null;
      }, 3500);
    }, []);

    const loadLatestOverviewSummary = useCallback(async (board = selectedBoardRef.current) => {
      try {
        const q = board && board !== "all" ? "?board=" + encodeURIComponent(board) : "";
        const res = await fetchJSON(API_BASE + "/summaries/latest" + q);
        if (res && res.ok) {
          setOverviewSummaryEnabled(res.enabled !== false);
          setLatestOverviewSummary(res.report || null);
          setAnalyticsImprovements(res.analytics_improvements || null);
        }
      } catch (e) {
        console.error("Failed to load latest overview summary", e);
      }
    }, []);

    const loadSummaries = useCallback(async (board = selectedBoardRef.current) => {
      setSummariesLoading(true);
      try {
        const params = new URLSearchParams({ kind: "all", limit: "30", offset: "0" });
        if (board && board !== "all") params.set("board", board);
        const res = await fetchJSON(API_BASE + "/summaries?" + params.toString());
        if (res && res.ok) {
          setSummaries(Array.isArray(res.reports) ? res.reports : []);
          setSummariesTotal(typeof res.total === "number" ? res.total : 0);
          setActiveAnalyticsTasks(
            Array.isArray(res.active_analytics_tasks) ? res.active_analytics_tasks : []
          );
          if (typeof res.overview_summary_enabled === "boolean") {
            setOverviewSummaryEnabled(res.overview_summary_enabled);
          }
          if (typeof res.session_analytics_enabled === "boolean") {
            setSessionAnalyticsEnabled(res.session_analytics_enabled);
          }
          if (res.latest_overview) {
            setLatestOverviewSummary(res.latest_overview);
          }
        }
      } catch (e) {
        console.error("Failed to load summaries", e);
      } finally {
        setSummariesLoading(false);
      }
    }, []);

    const handleRunOverviewSummary = useCallback(async () => {
      setIsRunningOverview(true);
      try {
        const res = await fetchJSON(API_BASE + "/summaries/overview/run", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({})
        });
        if (res && res.ok) {
          showToast(res.message || "Overview summary updated (0 tokens)", "success");
          await loadLatestOverviewSummary(selectedBoardRef.current);
          await loadSummaries(selectedBoardRef.current);
        } else {
          showToast("Failed to run overview summary", "error");
        }
      } catch (err) {
        showToast("Overview summary failed: " + (err.message || String(err)), "error");
      } finally {
        setIsRunningOverview(false);
      }
    }, [loadLatestOverviewSummary, loadSummaries, showToast]);

    const handleRequestFeatureFromFinding = useCallback(async (finding, boardSlug = null) => {
      if (!finding || !finding.title) return;
      const bodyLines = [];
      if (finding.problem) bodyLines.push("**Problem:** " + finding.problem);
      if (finding.evidence) bodyLines.push("**Evidence:** " + finding.evidence);
      if (finding.suggested_fix) bodyLines.push("**Suggested Improvement:** " + finding.suggested_fix);
      try {
        const res = await fetchJSON(API_BASE + "/summaries/analytics/request-feature", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            title: finding.title,
            body: bodyLines.join("\n\n") || finding.title,
            board_slug: boardSlug && boardSlug !== "all" ? boardSlug : null,
            create_issue: true
          })
        });
        if (res && res.ok) {
          if (res.issue_url) {
            showToast(
              (res.duplicate ? "Feature already tracked: " : "Feature request filed: ") + res.issue_url,
              res.duplicate ? "info" : "success"
            );
          } else {
            showToast(res.message || "Feature request recorded", "info");
          }
        } else {
          showToast("Feature request failed: " + ((res && (res.detail || res.error)) || "Unknown error"), "error");
        }
      } catch (err) {
        showToast("Feature request failed: " + (err.message || String(err)), "error");
      }
    }, [showToast]);

    const handleCreateTaskFromFinding = useCallback((finding) => {
      if (!finding) return;
      const activeBoards = (boardsRef.current || []).filter((b) => b.enabled !== false);
      let targetBoard = "";
      if (finding.scope === "board" && finding.board_slug && activeBoards.some((b) => b.slug === finding.board_slug)) {
        targetBoard = finding.board_slug;
      } else if (finding.scope === "platform" && activeBoards.some((b) => b.slug === "zerofactory")) {
        targetBoard = "zerofactory";
      } else if (selectedBoardRef.current && selectedBoardRef.current !== "all") {
        targetBoard = selectedBoardRef.current;
      } else if (activeBoards.length > 0) {
        targetBoard = activeBoards[0].slug;
      }
      const descLines = [];
      if (finding.problem) descLines.push("## Problem\n" + finding.problem);
      if (finding.evidence) descLines.push("## Evidence\n" + finding.evidence);
      if (finding.suggested_fix) descLines.push("## Suggested Fix\n" + finding.suggested_fix);
      if (finding.task_ids && finding.task_ids.length) {
        descLines.push("## Related Tasks\n" + finding.task_ids.map((id) => "- " + id).join("\n"));
      }
      if (finding.session_ids && finding.session_ids.length) {
        descLines.push("## Related Sessions\n" + finding.session_ids.map((id) => "- `" + id + "`").join("\n"));
      }
      setNewTaskForm((prev) => ({
        ...prev,
        title: finding.title || "",
        description: descLines.join("\n\n"),
        priority: "P3",
        status: "triage",
        board_slug: targetBoard
      }));
      setShowNewTaskModal(true);
    }, []);

    const handleToggleHeaderSummary = useCallback(() => {
      if (activeViewRef.current === "board") {
        setOverviewSummaryExpanded((prev) => !prev);
      } else {
        setActiveView("board");
        setOverviewSummaryExpanded(true);
      }
    }, [setActiveView]);

    // In-app Confirm / Prompt dialog replacing native window.confirm() and prompt()
    const [confirmDialogState, setConfirmDialogState] = useState(null);
    const confirmResolverRef = useRef(null);

    const openDialog = useCallback((opts) => {
      return new Promise((resolve) => {
        confirmResolverRef.current = resolve;
        setConfirmDialogState(opts);
      });
    }, []);

    const confirmAction = useCallback((opts) => openDialog({ mode: "confirm", ...opts }), [openDialog]);
    const promptAction = useCallback((opts) => openDialog({ mode: "prompt", ...opts }), [openDialog]);

    const handleResolveDialog = useCallback((result) => {
      const resolve = confirmResolverRef.current;
      confirmResolverRef.current = null;
      setConfirmDialogState(null);
      if (resolve) resolve(result);
    }, []);

    // Load Boards
    const loadBoards = useCallback(async () => {
      try {
        const data = await fetchJSON(API_BASE + "/boards");
        if (data && data.boards) {
          setBoards(data.boards);
          if (data.boards.length > 0) {
            setSelectedBoard(prev => {
              if (prev === "all") return "all";
              if (prev && data.boards.some(b => b.slug === prev)) return prev;
              return "all";
            });
          } else {
            setSelectedBoard("");
            setTasks([]);
            setStats(null);
            setShowNewBoardModal(true);
          }
        }
      } catch (err) {
        console.error("Failed to fetch boards:", err);
      }
    }, [fetchJSON]);

    // Precommit status loader
    const loadPrecommitStatus = useCallback(async (boardSlug, repoAlias) => {
      const bSlug = (typeof boardSlug === "string" && boardSlug) ? boardSlug : selectedBoardRef.current;
      if (!bSlug || bSlug === "all") {
        setPrecommitStatus(null);
        return;
      }
      setIsLoadingPrecommit(true);
      try {
        const url = repoAlias
          ? API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/repositories/" + encodeURIComponent(repoAlias) + "/precommit-status"
          : API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/precommit-status";
        const res = await fetchJSON(url);
        if (res && res.ok) {
          if (!repoAlias) setPrecommitStatus(res);
          const alias = repoAlias || res.repo_alias;
          if (alias) {
            setPrecommitStatuses((prev) => ({ ...prev, [alias]: res }));
          }
        } else if (!repoAlias) {
          setPrecommitStatus(null);
        }
      } catch (err) {
        if (!repoAlias) setPrecommitStatus(null);
      } finally {
        setIsLoadingPrecommit(false);
      }
    }, [fetchJSON]);

    const handleTriggerPrecommitSetup = async (boardSlug, repoAlias) => {
      const bSlug = (typeof boardSlug === "string" && boardSlug) ? boardSlug : selectedBoard;
      if (!bSlug || bSlug === "all") return;
      setIsSettingUpPrecommit(true);
      try {
        const url = repoAlias
          ? API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/repositories/" + encodeURIComponent(repoAlias) + "/setup-precommit"
          : API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/setup-precommit";
        const res = await fetchJSON(url, {
          method: "POST"
        });
        if (res && res.ok) {
          showToast(res.message || "Created setup task for .zerofactory/precommit.sh!", "success");
          await Promise.all([loadPrecommitStatus(bSlug, repoAlias), loadTasksAndStats(bSlug)]);
        } else {
          showToast((res && (res.detail || res.error || res.message)) || "Failed to trigger precommit setup", "error");
        }
      } catch (err) {
        showToast("Error initiating setup: " + (err.message || String(err)), "error");
      } finally {
        setIsSettingUpPrecommit(false);
      }
    };

    // Pre-Start status loader
    const loadPrestartStatus = useCallback(async (boardSlug, repoAlias) => {
      const bSlug = (typeof boardSlug === "string" && boardSlug) ? boardSlug : selectedBoardRef.current;
      if (!bSlug || bSlug === "all") {
        setPrestartStatus(null);
        return;
      }
      setIsLoadingPrestart(true);
      try {
        const url = repoAlias
          ? API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/repositories/" + encodeURIComponent(repoAlias) + "/prestart-status"
          : API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/prestart-status";
        const res = await fetchJSON(url);
        if (res && res.ok) {
          if (!repoAlias) setPrestartStatus(res);
          const alias = repoAlias || res.repo_alias;
          if (alias) {
            setPrestartStatuses((prev) => ({ ...prev, [alias]: res }));
          }
        } else if (!repoAlias) {
          setPrestartStatus(null);
        }
      } catch (err) {
        if (!repoAlias) setPrestartStatus(null);
      } finally {
        setIsLoadingPrestart(false);
      }
    }, [fetchJSON]);

    const handleTriggerPrestartSetup = async (boardSlug, repoAlias) => {
      const bSlug = (typeof boardSlug === "string" && boardSlug) ? boardSlug : selectedBoard;
      if (!bSlug || bSlug === "all") return;
      setIsSettingUpPrestart(true);
      try {
        const url = repoAlias
          ? API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/repositories/" + encodeURIComponent(repoAlias) + "/setup-prestart"
          : API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/setup-prestart";
        const res = await fetchJSON(url, {
          method: "POST"
        });
        if (res && res.ok) {
          showToast(res.message || "Created setup task for .zerofactory/prestart.sh!", "success");
          await Promise.all([loadPrestartStatus(bSlug, repoAlias), loadTasksAndStats(bSlug)]);
        } else {
          showToast((res && (res.detail || res.error || res.message)) || "Failed to trigger prestart setup", "error");
        }
      } catch (err) {
        showToast("Error initiating setup: " + (err.message || String(err)), "error");
      } finally {
        setIsSettingUpPrestart(false);
      }
    };

    // OpenWiki status loader
    const loadOpenwikiStatus = useCallback(async (boardSlug, repoAlias) => {
      const bSlug = (typeof boardSlug === "string" && boardSlug) ? boardSlug : selectedBoardRef.current;
      if (!bSlug || bSlug === "all") {
        setOpenwikiStatus(null);
        return;
      }
      setIsLoadingOpenwiki(true);
      try {
        const url = repoAlias
          ? API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/repositories/" + encodeURIComponent(repoAlias) + "/openwiki-status"
          : API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/openwiki-status";
        const res = await fetchJSON(url);
        if (res && res.ok) {
          if (!repoAlias) setOpenwikiStatus(res);
          const alias = repoAlias || res.repo_alias;
          if (alias) {
            setOpenwikiStatuses((prev) => ({ ...prev, [alias]: res }));
          }
        } else if (!repoAlias) {
          setOpenwikiStatus(null);
        }
      } catch (err) {
        if (!repoAlias) setOpenwikiStatus(null);
      } finally {
        setIsLoadingOpenwiki(false);
      }
    }, [fetchJSON]);

    const handleTriggerOpenwikiSetup = async (boardSlug, repoAlias) => {
      const bSlug = (typeof boardSlug === "string" && boardSlug) ? boardSlug : selectedBoard;
      if (!bSlug || bSlug === "all") return;
      setIsSettingUpOpenwiki(true);
      try {
        const url = repoAlias
          ? API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/repositories/" + encodeURIComponent(repoAlias) + "/setup-openwiki"
          : API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/setup-openwiki";
        const res = await fetchJSON(url, {
          method: "POST"
        });
        if (res && res.ok) {
          showToast(res.message || "Created setup task for OpenWiki!", "success");
          await Promise.all([loadOpenwikiStatus(bSlug, repoAlias), loadTasksAndStats(bSlug)]);
        } else {
          showToast((res && (res.detail || res.error || res.message)) || "Failed to trigger OpenWiki setup", "error");
        }
      } catch (err) {
        showToast("Error initiating setup: " + (err.message || String(err)), "error");
      } finally {
        setIsSettingUpOpenwiki(false);
      }
    };

    // GitHub Issues status loader
    const loadGhIssuesStatus = useCallback(async (boardSlug, repoAlias) => {
      const bSlug = (typeof boardSlug === "string" && boardSlug) ? boardSlug : selectedBoardRef.current;
      if (!bSlug || bSlug === "all") {
        setGhIssuesStatus(null);
        return;
      }
      setIsLoadingGhIssues(true);
      try {
        const url = repoAlias
          ? API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/repositories/" + encodeURIComponent(repoAlias) + "/gh-issues-status"
          : API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/gh-issues-status";
        const res = await fetchJSON(url);
        if (res && res.ok) {
          if (!repoAlias) setGhIssuesStatus(res);
          const alias = repoAlias || res.repo_alias;
          if (alias) {
            setGhIssuesStatuses((prev) => ({ ...prev, [alias]: res }));
          }
        } else if (!repoAlias) {
          setGhIssuesStatus(null);
        }
      } catch (err) {
        if (!repoAlias) setGhIssuesStatus(null);
      } finally {
        setIsLoadingGhIssues(false);
      }
    }, [fetchJSON]);

    const handleTriggerGhIssuesSetup = async (boardSlug, repoAlias) => {
      const bSlug = (typeof boardSlug === "string" && boardSlug) ? boardSlug : selectedBoard;
      if (!bSlug || bSlug === "all") return;
      setIsSettingUpGhIssues(true);
      try {
        const url = repoAlias
          ? API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/repositories/" + encodeURIComponent(repoAlias) + "/setup-gh-issues"
          : API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/setup-gh-issues";
        const res = await fetchJSON(url, {
          method: "POST"
        });
        if (res && res.ok) {
          showToast(res.message || "Created setup task for GitHub Issue templates & labels!", "success");
          await Promise.all([loadGhIssuesStatus(bSlug, repoAlias), loadTasksAndStats(bSlug)]);
        } else {
          showToast((res && (res.detail || res.error || res.message)) || "Failed to trigger GitHub issues setup", "error");
        }
      } catch (err) {
        showToast("Error initiating setup: " + (err.message || String(err)), "error");
      } finally {
        setIsSettingUpGhIssues(false);
      }
    };

    const handleSyncIssues = async (boardSlug) => {
      const bSlug = (typeof boardSlug === "string" && boardSlug) ? boardSlug : selectedBoard;
      if (!bSlug || bSlug === "all") {
        showToast("Please select a specific board to sync issues", "info");
        return;
      }
      setIsSyncingIssues(true);
      try {
        const res = await fetchJSON(API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/sync-gh-issues", {
          method: "POST"
        });
        if (res && res.ok) {
          showToast(res.message || `Synced ${res.imported_count || 0} issues!`, "success");
          await loadTasksAndStats(bSlug);
        } else {
          showToast((res && (res.detail || res.error || res.message)) || "Failed to sync GitHub issues", "error");
        }
      } catch (err) {
        showToast("Error syncing issues: " + (err.message || String(err)), "error");
      } finally {
        setIsSyncingIssues(false);
      }
    };

    // Load Tasks & Stats
    const loadTasksAndStats = useCallback(async (boardSlug) => {
      const bSlug = (typeof boardSlug === "string" && boardSlug) ? boardSlug : selectedBoardRef.current;
      if (!bSlug) {
        setLoading(false);
        setTasks([]);
        setStats(null);
        return;
      }
      try {
        const bParam = (bSlug && bSlug !== "all") ? ("?board=" + encodeURIComponent(bSlug)) : "";
        const [tasksData, statsData] = await Promise.all([
          fetchJSON(API_BASE + "/tasks" + bParam),
          fetchJSON(API_BASE + "/stats" + bParam)
        ]);

        if (tasksData && tasksData.tasks) {
          setTasks(tasksData.tasks);
        }
        if (statsData) {
          setStats(statsData);
        }
        if (bSlug && bSlug !== "all") {
          loadPrecommitStatus(bSlug);
          loadPrestartStatus(bSlug);
          loadOpenwikiStatus(bSlug);
          loadGhIssuesStatus(bSlug);
        } else {
          setPrecommitStatus(null);
          setPrestartStatus(null);
          setOpenwikiStatus(null);
          setGhIssuesStatus(null);
        }
      } catch (err) {
        console.error("Failed to load kanban data:", err);
      } finally {
        setLoading(false);
      }
    }, [fetchJSON, loadPrecommitStatus, loadPrestartStatus, loadOpenwikiStatus]);

    const handleRunSessionAnalytics = useCallback(async (board = selectedBoardRef.current) => {
      setIsRunningAnalytics(true);
      try {
        const res = await fetchJSON(API_BASE + "/summaries/analytics/run", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            board_slug: board && board !== "all" ? board : null,
            force: true
          })
        });
        if (res && res.ok) {
          if (res.skipped) {
            showToast(res.message || "AI Session Analytics task already active", "warning");
          } else {
            showToast(res.message || "Queued AI Session Analytics task!", "success");
          }
          await Promise.all([
            loadSummaries(selectedBoardRef.current),
            loadTasksAndStats(selectedBoardRef.current)
          ]);
        } else {
          showToast("AI Session Analytics failed: " + ((res && (res.detail || res.error)) || "Unknown error"), "error");
        }
      } catch (err) {
        showToast("AI Session Analytics failed: " + (err.message || String(err)), "error");
      } finally {
        setIsRunningAnalytics(false);
      }
    }, [loadSummaries, loadTasksAndStats, showToast]);

    // Cron management handlers
    const loadCronJobs = useCallback(async () => {
      try {
        setLoadingCron(true);
        const data = await fetchJSON(API_BASE + "/cron");
        if (data) {
          if (typeof data.scheduler_enabled === "boolean") {
            setCronSchedulerEnabled(data.scheduler_enabled);
          }
          if (data.jobs) {
            setCronJobs(data.jobs);
            const forms = {};
            data.jobs.forEach(j => {
              const sched = j.schedule || {};
              const isScanner = j.category === "scanner" || j.id.startsWith("zero-factory-improvement-scanner-");
              const isPoIdeation = j.category === "po_ideation" || j.id.startsWith("zero-factory-po-ideation-");
              const isCustom = j.category === "custom" || Boolean(j.is_custom) || j.id.startsWith("custom-");
              forms[j.id] = {
                category: j.category || (isCustom ? "custom" : isPoIdeation ? "po_ideation" : isScanner ? "scanner" : "core"),
                is_custom: isCustom,
                kind: j.kind || "script",
                description: j.description || "",
                board_slug: j.board_slug || "",
                minutes: (sched.kind === "interval" && sched.minutes && sched.minutes !== 10080) ? sched.minutes : (j.interval_minutes || 60),
                interval_minutes: j.interval_minutes || (sched.kind === "interval" ? sched.minutes : 60) || 60,
                cron_expr: sched.kind === "cron" ? (sched.expr || j.cron_expr || "0 9 * * *") : (j.cron_expr || "0 9 * * *"),
                schedule_kind: j.schedule_kind || (sched.kind === "idle" ? "idle" : (sched.kind || "interval")),
                script: j.script || "",
                prompt: j.prompt || "",
                profile: j.profile || "zf-orchestrator",
                model: j.model || "",
                workdir: j.workdir || "",
                script_timeout_seconds: j.script_timeout_seconds || 120,
                max_turns: j.max_turns !== undefined && j.max_turns !== null ? j.max_turns : "",
                created_by: j.created_by || "user",
                name: j.name || "",
                enabled: j.enabled !== false,
                scan_on_idle: isScanner ? (j.scan_on_idle !== undefined ? Boolean(j.scan_on_idle) : true) : false,
                idle_scan_cooldown_minutes: j.idle_scan_cooldown_minutes !== undefined ? j.idle_scan_cooldown_minutes : 60,
                idle_scan_max_todo: j.idle_scan_max_todo !== undefined ? j.idle_scan_max_todo : 2,
                po_ideation_interval_hours: j.po_ideation_interval_hours !== undefined ? j.po_ideation_interval_hours : 24,
                interval_hours: j.interval_hours !== undefined ? j.interval_hours : 24
              };
            });
            setCronEditForms(forms);
          }
        }
      } catch (err) {
        showToast("Failed to load cron automation jobs: " + err.message, "error");
      } finally {
        setLoadingCron(false);
      }
    }, [showToast]);

    const handleToggleCronScheduler = useCallback(async (currentEnabled) => {
      const nextEnabled = !currentEnabled;
      setCronSchedulerEnabled(nextEnabled);
      try {
        const res = await fetchJSON(API_BASE + "/cron/scheduler/toggle", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ enabled: nextEnabled })
        });
        if (res && res.ok) {
          showToast(nextEnabled ? "Cron scheduler activated" : "Cron scheduler paused", "success");
          await loadCronJobs();
          await loadSettings();
        } else {
          setCronSchedulerEnabled(currentEnabled);
          showToast("Failed to toggle cron scheduler: " + (res.error || "Unknown error"), "error");
        }
      } catch (err) {
        setCronSchedulerEnabled(currentEnabled);
        showToast("Error toggling cron scheduler: " + err.message, "error");
      }
    }, [loadCronJobs, loadSettings, showToast]);

    const handleToggleCronJob = useCallback(async (jobId, currentEnabled) => {
      const nextEnabled = !currentEnabled;
      // Optimistic UI state update so the toggle immediately reflects Paused / Active
      setCronJobs((prev) =>
        prev.map((job) =>
          job.id === jobId
            ? {
                ...job,
                enabled: nextEnabled,
                state: nextEnabled ? (job.state === "paused" ? "active" : job.state) : "paused"
              }
            : job
        )
      );
      try {
        const res = await fetchJSON(API_BASE + `/cron/${encodeURIComponent(jobId)}/toggle`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ enabled: nextEnabled })
        });
        if (res && res.ok) {
          showToast(nextEnabled ? "Cron job activated" : "Cron job paused", "success");
          await loadCronJobs();
          if (
            jobId === "zero-factory-overview-summary" ||
            jobId === "zero-factory-session-analytics" ||
            jobId.startsWith("zero-factory-session-analytics-")
          ) {
            await loadLatestOverviewSummary(selectedBoardRef.current);
            await loadSummaries(selectedBoardRef.current);
          }
        } else {
          // Revert optimistic update
          setCronJobs((prev) =>
            prev.map((job) =>
              job.id === jobId ? { ...job, enabled: currentEnabled } : job
            )
          );
          showToast("Failed to toggle cron job: " + (res.error || "Unknown error"), "error");
        }
      } catch (err) {
        // Revert optimistic update
        setCronJobs((prev) =>
          prev.map((job) =>
            job.id === jobId ? { ...job, enabled: currentEnabled } : job
          )
        );
        showToast("Error toggling cron job: " + err.message, "error");
      }
    }, [loadCronJobs, showToast]);

    const handleSummarizeCron = useCallback(async () => {
      setIsSummarizingCron(true);
      try {
        const res = await fetchJSON(API_BASE + "/cron/summarize", {
          method: "POST",
          timeoutMs: 90000
        });
        if (res && res.ok && res.summary) {
          setCronSummary(res);
        } else {
          showToast("Failed to summarize cron jobs: " + ((res && (res.detail || res.error)) || "Unknown error"), "error");
        }
      } catch (err) {
        showToast("AI summary failed: " + (err.message || String(err)), "error");
      } finally {
        setIsSummarizingCron(false);
      }
    }, [showToast]);

    const handleRunCronJob = useCallback(async (jobId) => {
      try {
        setRunningCronId(jobId);
        showToast(`Triggering execution for ${jobId}...`, "info");
        const res = await fetchJSON(API_BASE + `/cron/${jobId}/run`, {
          method: "POST"
        });
        if (res && res.ok) {
          if (res.skipped && res.message) {
            showToast(res.message, "warning");
          } else if (res.message) {
            showToast(res.message, "success");
          } else {
            const detail = res.pid ? `PID: ${res.pid}` : "running";
            showToast(`Job completed successfully (${detail})`, "success");
          }
          setTimeout(() => {
            loadCronJobs();
            if (
              jobId === "zero-factory-overview-summary" ||
              jobId === "zero-factory-session-analytics" ||
              jobId.startsWith("zero-factory-session-analytics-")
            ) {
              loadLatestOverviewSummary(selectedBoardRef.current);
              loadSummaries(selectedBoardRef.current);
              loadTasksAndStats(selectedBoardRef.current);
            }
          }, 1500);
        } else {
          showToast("Failed to run cron job: " + (res.error || (res && res.message) || "Unknown error"), "error");
        }
      } catch (err) {
        showToast("Error running cron job: " + err.message, "error");
      } finally {
        setRunningCronId(null);
      }
    }, [loadCronJobs, showToast]);

    const handleSaveCronJob = useCallback(async (jobId) => {
      const form = cronEditForms[jobId];
      if (!form) return;
      const isSummaryJob =
        jobId === "zero-factory-overview-summary" ||
        jobId === "zero-factory-session-analytics" ||
        jobId.startsWith("zero-factory-session-analytics-") ||
        form.category === "session_analytics";
      const isPoIdeation = form.category === "po_ideation" || jobId.startsWith("zero-factory-po-ideation-");
      const isScanner = form.category === "scanner" || jobId.startsWith("zero-factory-improvement-scanner-");
      const isCustom = form.category === "custom" || Boolean(form.is_custom) || jobId.startsWith("custom-");
      try {
        const payload = isCustom
          ? {
              name: (form.name || "").trim(),
              description: form.description || "",
              board_slug: (form.board_slug || "").trim() || null,
              clear_board: !(form.board_slug || "").trim(),
              kind: form.kind || "script",
              schedule_kind: form.schedule_kind === "cron" ? "cron" : "interval",
              interval_minutes: form.schedule_kind === "cron" ? null : Math.max(1, parseInt(form.interval_minutes || form.minutes, 10) || 60),
              cron_expr: form.schedule_kind === "cron" ? (form.cron_expr || "").trim() : null,
              script: form.script || "",
              prompt: form.prompt || "",
              profile: form.profile || "zf-orchestrator",
              workdir: (form.workdir || "").trim(),
              script_timeout_seconds: Math.max(5, Math.min(1800, parseInt(form.script_timeout_seconds, 10) || 120)),
              max_turns: form.max_turns !== "" && form.max_turns !== null && form.max_turns !== undefined ? parseInt(form.max_turns, 10) : null,
              clear_max_turns: form.max_turns === "" || form.max_turns === null || form.max_turns === undefined,
              enabled: form.enabled !== false
            }
          : isSummaryJob
          ? {
              enabled: form.enabled !== false,
              interval_hours: Math.max(1, Math.min(168, parseInt(form.interval_hours, 10) || 24))
            }
          : isPoIdeation
          ? {
              enabled: form.enabled !== false,
              po_ideation_interval_hours: Math.max(6, Math.min(168, parseInt(form.po_ideation_interval_hours, 10) || 24))
            }
          : {
              name: form.name,
              prompt: form.prompt,
              model: form.model || null,
              workdir: form.workdir || null,
              enabled: form.enabled !== false
            };
        if (!isCustom && !isPoIdeation && !isSummaryJob) {
          if (isScanner) {
            payload.scan_on_idle = Boolean(form.scan_on_idle);
            if (form.idle_scan_cooldown_minutes !== undefined) {
              payload.idle_scan_cooldown_minutes = parseInt(form.idle_scan_cooldown_minutes, 10) || 60;
            }
            if (form.idle_scan_max_todo !== undefined) {
              payload.idle_scan_max_todo = parseInt(form.idle_scan_max_todo, 10) >= 0 ? parseInt(form.idle_scan_max_todo, 10) : 0;
            }
          }
          if (isScanner && form.scan_on_idle) {
            payload.scan_on_idle = true;
            payload.schedule = { kind: "idle", display: "on idle" };
            payload.schedule_display = "on idle";
          } else {
            if (isScanner) {
              payload.scan_on_idle = false;
            }
            if (form.schedule_kind === "interval") {
              payload.minutes = parseInt(form.minutes, 10) || 60;
            } else {
              payload.cron_expr = form.cron_expr;
            }
          }
        }
        const res = await fetchJSON(API_BASE + `/cron/${jobId}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload)
        });
        if (res && res.ok) {
          showToast("Cron schedule & configuration saved", "success");
          setEditingCronId(null);
          loadCronJobs();
          if (
            jobId === "zero-factory-overview-summary" ||
            jobId === "zero-factory-session-analytics" ||
            jobId.startsWith("zero-factory-session-analytics-")
          ) {
            loadLatestOverviewSummary(selectedBoardRef.current);
            loadSummaries(selectedBoardRef.current);
          }
          if (isSummaryJob) {
            loadSettings(true);
            loadLatestOverviewSummary(selectedBoardRef.current);
          }
        } else {
          showToast("Failed to save cron job: " + (res.error || "Unknown error"), "error");
        }
      } catch (err) {
        showToast("Error saving cron job: " + err.message, "error");
      }
    }, [cronEditForms, loadCronJobs, showToast]);

    const handleCreateCustomCron = useCallback(async (payload) => {
      try {
        const res = await fetchJSON(API_BASE + "/cron/custom", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload)
        });
        if (res && res.ok) {
          showToast(`Custom cron '${res.job ? res.job.id : payload.name}' created`, "success");
          await loadCronJobs();
          setCronFilterTab("custom");
          return { ok: true, job: res.job };
        }
        const err = (res && (res.detail || res.error)) || "Unknown error";
        showToast("Failed to create custom cron: " + err, "error");
        return { ok: false, error: err };
      } catch (err) {
        showToast("Failed to create custom cron: " + (err.message || String(err)), "error");
        return { ok: false, error: err.message || String(err) };
      }
    }, [loadCronJobs, showToast]);

    const handleDeleteCustomCron = useCallback(async (jobId) => {
      const ok = await confirmAction({
        title: "Delete Custom Cron",
        message: `Permanently delete custom cron '${jobId}'? Any active run will be stopped.`,
        confirmLabel: "Delete Cron",
        variant: "danger"
      });
      if (!ok) return;
      try {
        const res = await fetchJSON(API_BASE + `/cron/custom/${encodeURIComponent(jobId)}`, {
          method: "DELETE"
        });
        if (res && res.ok) {
          showToast(`Deleted custom cron '${jobId}'`, "success");
          if (editingCronId === jobId) setEditingCronId(null);
          await loadCronJobs();
        } else {
          showToast("Failed to delete custom cron: " + ((res && (res.detail || res.error)) || "Unknown error"), "error");
        }
      } catch (err) {
        showToast("Error deleting custom cron: " + (err.message || String(err)), "error");
      }
    }, [confirmAction, editingCronId, loadCronJobs, showToast]);

    const handleLoadCronRuns = useCallback(async (jobId) => {
      try {
        return await fetchJSON(API_BASE + `/cron/${encodeURIComponent(jobId)}/runs?limit=15&tail_lines=80`);
      } catch (err) {
        return { ok: false, error: err.message || String(err), runs: [], log_tail: "" };
      }
    }, []);

    const handleResetCronJob = useCallback(async (jobId) => {
      const ok = await confirmAction({
        title: "Reset Cron Job",
        message: "Reset this cron job configuration back to built-in defaults?",
        confirmLabel: "Reset to Defaults",
        variant: "danger"
      });
      if (!ok) return;
      try {
        const res = await fetchJSON(API_BASE + `/cron/${jobId}/reset`, {
          method: "POST"
        });
        if (res && res.ok) {
          showToast("Job reset to default configuration", "success");
          setEditingCronId(null);
          loadCronJobs();
          if (
            jobId === "zero-factory-overview-summary" ||
            jobId === "zero-factory-session-analytics" ||
            jobId.startsWith("zero-factory-session-analytics-")
          ) {
            loadLatestOverviewSummary(selectedBoardRef.current);
            loadSummaries(selectedBoardRef.current);
          }
        } else {
          showToast("Failed to reset cron job: " + (res.error || "Unknown error"), "error");
        }
      } catch (err) {
        showToast("Error resetting cron job: " + err.message, "error");
      }
    }, [loadCronJobs, showToast]);

    // Load Activities (scoped by global selectedBoard)
    const loadActivities = useCallback(async (opts = {}) => {
      try {
        setActivitiesLoading(true);
        const limit = opts.limit !== undefined ? opts.limit : activityLimit;
        const page = opts.page !== undefined ? opts.page : activityPage;
        const actor = opts.actor !== undefined ? opts.actor : activityActorFilter;
        const action = opts.action !== undefined ? opts.action : activityActionFilter;
        const board = opts.board !== undefined ? opts.board : selectedBoardRef.current;
        const search = opts.search !== undefined ? opts.search : activitySearchQuery;

        const params = new URLSearchParams();
        params.set("limit", String(limit));
        params.set("offset", String(page * limit));
        if (actor && actor !== "all") params.set("actor", actor);
        if (action && action !== "all") params.set("action", action);
        if (board && board !== "all") params.set("board_slug", board);
        if (search && search.trim()) params.set("search", search.trim());

        const res = await fetchJSON(API_BASE + "/activities?" + params.toString());
        if (res && res.ok) {
          setActivities(res.activities || []);
          setActivitiesTotal(res.total || 0);
          if (res.stats) setActivitiesStats(res.stats);
          if (res.filter_options) setActivitiesFilterOptions(res.filter_options);
        }
      } catch (err) {
        console.error("Failed to load activities:", err);
      } finally {
        setActivitiesLoading(false);
      }
    }, [fetchJSON, activityLimit, activityPage, activityActorFilter, activityActionFilter, activitySearchQuery]);

    // Load AI Agent Sessions
    const loadSessions = useCallback(async (boardSlug) => {
      const bSlug = (typeof boardSlug === "string" && boardSlug) ? boardSlug : selectedBoardRef.current;
      try {
        setSessionsLoading(true);
        const query = (bSlug && bSlug !== "all") ? ("?limit=15&board_slug=" + encodeURIComponent(bSlug)) : "?limit=15";
        const res = await fetchJSON(API_BASE + "/sessions" + query);
        if (res && res.ok && res.sessions) {
          setSessionsList(res.sessions);
        }
      } catch (err) {
        console.error("Failed to load AI sessions:", err);
      } finally {
        setSessionsLoading(false);
      }
    }, [fetchJSON]);

    // Load Specialist Agents Status
    const loadAgents = useCallback(async (boardSlug) => {
      const bSlug = (typeof boardSlug === "string" && boardSlug) ? boardSlug : selectedBoardRef.current;
      try {
        setAgentsLoading(true);
        const query = (bSlug && bSlug !== "all") ? ("?board_slug=" + encodeURIComponent(bSlug)) : "";
        const res = await fetchJSON(API_BASE + "/agents" + query);
        if (res && res.ok && res.agents) {
          setAgentsList(res.agents);
        }
      } catch (err) {
        console.error("Failed to load agents status:", err);
      } finally {
        setAgentsLoading(false);
      }
    }, [fetchJSON]);

    // Load Board Memories (paginated + server-side filtered)
    const MEMORY_PAGE_SIZE = 60;
    const loadMemories = useCallback(async (slug, opts = {}) => {
      const bSlug = (typeof slug === "string" && slug) ? slug : selectedBoardRef.current;
      if (!bSlug) return;
      const limit = opts.limit || MEMORY_PAGE_SIZE;
      const offset = opts.offset || 0;
      const append = Boolean(opts.append);
      const status = opts.status !== undefined ? opts.status : memoryStatusFilterRef.current;
      const category = opts.category !== undefined ? opts.category : memoryCategoryFilterRef.current;
      const q = opts.q !== undefined ? opts.q : memorySearchQueryRef.current;

      const params = new URLSearchParams();
      params.set("limit", String(limit));
      if (offset > 0) params.set("offset", String(offset));
      if (status && status !== "all") params.set("status", status);
      if (category && category !== "all") params.set("category", category);
      if (q && q.trim()) params.set("q", q.trim());
      const qs = "?" + params.toString();

      try {
        if (append) {
          setMemoriesLoadingMore(true);
        } else {
          setMemoriesLoading(true);
        }
        const endpoint = bSlug === "all"
          ? API_BASE + "/boards/all/memories" + qs
          : API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/memories" + qs;
        const res = await fetchJSON(endpoint);
        if (res && res.ok && Array.isArray(res.memories)) {
          if (append) {
            setBoardMemories((prev) => {
              const seen = new Set(prev.map((m) => m.id));
              const next = [...prev];
              res.memories.forEach((m) => {
                if (!seen.has(m.id)) {
                  seen.add(m.id);
                  next.push(m);
                }
              });
              return next;
            });
          } else {
            setBoardMemories(res.memories);
          }
          setMemoriesTotal(typeof res.total === "number" ? res.total : res.memories.length);
          if (res.category_counts && typeof res.category_counts === "object") {
            setMemoryCategoryCounts(res.category_counts);
          }
          if (res.status_counts && typeof res.status_counts === "object") {
            setMemoryStatusCounts(res.status_counts);
          }
        }
      } catch (err) {
        console.error("Failed to load board memories:", err);
      } finally {
        if (append) {
          setMemoriesLoadingMore(false);
        } else {
          setMemoriesLoading(false);
        }
      }
    }, [fetchJSON]);

    const loadMoreMemories = useCallback(() => {
      if (memoriesLoading || memoriesLoadingMore) return;
      if (boardMemories.length >= memoriesTotal) return;
      loadMemories(selectedBoardRef.current, { offset: boardMemories.length, append: true });
    }, [boardMemories.length, memoriesTotal, memoriesLoading, memoriesLoadingMore, loadMemories]);

    const handleDeleteMemory = useCallback(async (memId) => {
      const ok = await confirmAction({
        title: "Delete Repository Memory",
        message: "Are you sure you want to delete this repository memory?",
        confirmLabel: "Delete Memory",
        variant: "danger"
      });
      if (!ok) return;
      try {
        const res = await fetchJSON(API_BASE + "/memories/" + encodeURIComponent(memId), { method: "DELETE" });
        if (res && res.ok) {
          setBoardMemories(prev => prev.filter(m => m.id !== memId));
          setMemoriesTotal(prev => Math.max(0, prev - 1));
          loadMemories(selectedBoardRef.current);
          showToast("Repository memory deleted", "info");
        }
      } catch (err) {
        console.error("Failed to delete memory:", err);
        showToast("Failed to delete memory: " + (err.message || err), "error");
      }
    }, [fetchJSON, confirmAction, showToast, loadMemories]);

    const handlePurgeSupersededMemories = useCallback(async () => {
      const bSlug = selectedBoardRef.current || "all";
      const scopeLabel = bSlug === "all" ? "all boards" : `board '${bSlug}'`;
      const ok = await confirmAction({
        title: "Purge Superseded Memories",
        message: `Permanently delete all superseded/archived memories for ${scopeLabel}? Active memories will not be affected.`,
        confirmLabel: "Purge Superseded",
        variant: "danger"
      });
      if (!ok) return;
      try {
        const res = await fetchJSON(
          API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/memories/superseded",
          { method: "DELETE" }
        );
        if (res && res.ok) {
          await loadMemories(bSlug);
          showToast(`Purged ${res.deleted_count || 0} superseded memories`, "success");
        }
      } catch (err) {
        console.error("Failed to purge superseded memories:", err);
        showToast("Failed to purge superseded memories: " + (err.message || err), "error");
      }
    }, [fetchJSON, confirmAction, showToast, loadMemories]);

    const handleCreateMemorySubmit = useCallback(async (e) => {
      if (e && e.preventDefault) e.preventDefault();
      if (!newMemoryForm.content.trim()) {
        showToast("Memory content is required", "error");
        return;
      }
      try {
        setSubmittingMemory(true);
        const tagList = newMemoryForm.tags ? newMemoryForm.tags.split(",").map(t => t.trim()).filter(Boolean) : [];
        const payload = {
          category: newMemoryForm.category || "general",
          content: newMemoryForm.content.trim(),
          tags: tagList,
          author: newMemoryForm.author || "user",
          task_id: newMemoryForm.task_id || null
        };
        const targetBoard = (selectedBoard && selectedBoard !== "all")
          ? selectedBoard
          : (newMemoryForm.board_slug || (boards[0] ? boards[0].slug : ""));
        const res = await fetchJSON(API_BASE + "/boards/" + encodeURIComponent(targetBoard) + "/memories", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload)
        });
        if (res && res.ok && res.memory) {
          setBoardMemories(prev => [res.memory, ...prev]);
          setMemoriesTotal(prev => prev + 1);
          setShowAddMemoryModal(false);
          setNewMemoryForm({ category: "general", content: "", tags: "", author: "user", task_id: "", board_slug: "" });
          showToast("Repository memory saved", "success");
        }
      } catch (err) {
        console.error("Failed to create memory:", err);
        showToast("Failed to create memory: " + (err.message || err), "error");
      } finally {
        setSubmittingMemory(false);
      }
    }, [fetchJSON, newMemoryForm, selectedBoard, boards, showToast]);

    // Initial load: mount only
    const initialLoadDone = useRef(false);
    useEffect(() => {
      if (initialLoadDone.current) return;
      initialLoadDone.current = true;
      loadBoards();
      loadTasksAndStats("all");
      loadCronJobs();
      loadSettings();
      loadActivities();
      loadSessions();
      loadAgents();
      loadMemories("all");
      loadLatestOverviewSummary("all");
      loadSummaries("all");
      loadSetupStatus();
    }, [loadBoards, loadTasksAndStats, loadCronJobs, loadSettings, loadActivities, loadSessions, loadAgents, loadMemories, loadLatestOverviewSummary, loadSummaries, loadSetupStatus]);

    // On selectedBoard change: reload board-specific data and reset activity pagination
    const prevSelectedBoard = useRef(selectedBoard);
    useEffect(() => {
      if (prevSelectedBoard.current === selectedBoard) return;
      prevSelectedBoard.current = selectedBoard;
      if (selectedBoard) {
        setActivityPage(0);
        loadTasksAndStats(selectedBoard);
        loadMemories(selectedBoard);
        loadSessions(selectedBoard);
        loadAgents(selectedBoard);
        loadActivities({ board: selectedBoard, page: 0 });
        loadLatestOverviewSummary(selectedBoard);
        loadSummaries(selectedBoard);
      }
    }, [selectedBoard, loadTasksAndStats, loadMemories, loadSessions, loadAgents, loadActivities, loadLatestOverviewSummary, loadSummaries]);

    // Fetch view data on view / sub-tab switch
    const isAgentsView = activeView === "agents" || activeView === "sessions" || activeView === "activities";
    useEffect(() => {
      if (activeView === "cron") {
        loadCronJobs();
      } else if (isAgentsView) {
        loadAgents(selectedBoard);
        if (agentsSubTab === "sessions") {
          loadSessions(selectedBoard);
        } else if (agentsSubTab === "activity") {
          loadActivities({ board: selectedBoard });
        } else if (agentsSubTab === "summaries") {
          loadSummaries(selectedBoard);
        } else if (agentsSubTab === "memory") {
          loadMemories(selectedBoard);
        }
      }
    }, [activeView, isAgentsView, agentsSubTab, selectedBoard, loadAgents, loadSessions, loadActivities, loadSummaries, loadMemories, loadCronJobs]);

    // Poll Summaries automatically while an AI Session Analytics task is active on the board
    useEffect(() => {
      if (!isAgentsView || agentsSubTab !== "summaries" || activeAnalyticsTasks.length === 0) {
        return;
      }
      const timer = setInterval(() => {
        loadSummaries(selectedBoardRef.current);
      }, 5000);
      return () => clearInterval(timer);
    }, [isAgentsView, agentsSubTab, activeAnalyticsTasks.length, loadSummaries]);

    // Reload activities when actor, action, page, or search changes (debounced for search)
    const prevActivityFilters = useRef({
      actor: activityActorFilter,
      action: activityActionFilter,
      page: activityPage,
      search: activitySearchQuery
    });
    useEffect(() => {
      if (
        prevActivityFilters.current.actor === activityActorFilter &&
        prevActivityFilters.current.action === activityActionFilter &&
        prevActivityFilters.current.page === activityPage &&
        prevActivityFilters.current.search === activitySearchQuery
      ) {
        return;
      }
      const searchChanged = prevActivityFilters.current.search !== activitySearchQuery;
      prevActivityFilters.current = {
        actor: activityActorFilter,
        action: activityActionFilter,
        page: activityPage,
        search: activitySearchQuery
      };
      const delay = searchChanged && activitySearchQuery.trim() ? 200 : 0;
      const timer = setTimeout(() => {
        loadActivities({
          board: selectedBoardRef.current,
          actor: activityActorFilter,
          action: activityActionFilter,
          page: activityPage,
          search: activitySearchQuery
        });
      }, delay);
      return () => clearTimeout(timer);
    }, [activityActorFilter, activityActionFilter, activityPage, activitySearchQuery, loadActivities]);

    // Reload memories server-side when status, category, or search query changes
    const prevMemoryFilters = useRef({ status: memoryStatusFilter, category: memoryCategoryFilter, q: memorySearchQuery });
    useEffect(() => {
      if (
        prevMemoryFilters.current.status === memoryStatusFilter &&
        prevMemoryFilters.current.category === memoryCategoryFilter &&
        prevMemoryFilters.current.q === memorySearchQuery
      ) {
        return;
      }
      const qChanged = prevMemoryFilters.current.q !== memorySearchQuery;
      prevMemoryFilters.current = { status: memoryStatusFilter, category: memoryCategoryFilter, q: memorySearchQuery };
      const delay = qChanged && memorySearchQuery.trim() ? 200 : 0;
      const timer = setTimeout(() => {
        loadMemories(selectedBoardRef.current, {
          status: memoryStatusFilter,
          category: memoryCategoryFilter,
          q: memorySearchQuery,
          offset: 0,
          append: false
        });
      }, delay);
      return () => clearTimeout(timer);
    }, [memoryStatusFilter, memoryCategoryFilter, memorySearchQuery, loadMemories]);

    // Single sub-tab-aware auto-refresh poll (obeys autoRefresh; idle on Memory, Settings & Instructions)
    useEffect(() => {
      if (!autoRefresh) return;
      if (activeView === "instructions" || activeView === "settings") return;
      if (isAgentsView && agentsSubTab === "memory") return;

      const intervalMs = isAgentsView && agentsSubTab === "sessions" ? 4000 : 8000;
      const timer = setInterval(() => {
        if (activeView === "cron") {
          loadCronJobs();
        } else if (isAgentsView) {
          loadAgents(selectedBoard);
          if (agentsSubTab === "sessions") {
            loadSessions(selectedBoard);
          } else if (agentsSubTab === "activity") {
            loadActivities({ board: selectedBoard });
          }
        } else {
          loadTasksAndStats(selectedBoard);
        }
      }, intervalMs);
      return () => clearInterval(timer);
    }, [autoRefresh, activeView, isAgentsView, agentsSubTab, selectedBoard, loadTasksAndStats, loadActivities, loadSessions, loadAgents, loadCronJobs]);

    const hasActiveAgents = useMemo(() => {
      return (
        agentsList.some((a) => a.is_active || a.status === "active" || a.status === "stuck") ||
        sessionsList.some((s) => s.status === "ongoing" || s.is_active) ||
        tasks.some((t) => t.status === "running")
      );
    }, [agentsList, sessionsList, tasks]);

    const effectiveActivities = useMemo(() => {
      let list = activities || [];

      if (activityActorFilter && activityActorFilter !== "all") {
        list = list.filter((item) => {
          if (activityActorFilter === "user") {
            return item.actor === "user";
          }
          if (activityActorFilter === "other") {
            return item.actor === "other" || !["zf-orchestrator", "zf-goldfish", "zf-builder", "zf-reviewer", "dispatcher", "user"].includes(item.actor);
          }
          return item.actor === activityActorFilter;
        });
      }
      if (activityActionFilter && activityActionFilter !== "all") {
        list = list.filter((item) => item.action === activityActionFilter);
      }
      if (selectedBoard && selectedBoard !== "all") {
        list = list.filter((item) => !item.board_slug || item.board_slug === selectedBoard);
      }
      if (activitySearchQuery && activitySearchQuery.trim()) {
        const q = activitySearchQuery.toLowerCase().trim();
        list = list.filter((item) =>
          (item.details || "").toLowerCase().includes(q) ||
          (item.task_title || "").toLowerCase().includes(q) ||
          (item.task_id || "").toLowerCase().includes(q) ||
          (item.actor || "").toLowerCase().includes(q) ||
          (item.action || "").toLowerCase().includes(q)
        );
      }
      return list;
    }, [activities, activityActorFilter, activityActionFilter, selectedBoard, activitySearchQuery]);

    const effectiveFilterOptions = useMemo(() => {
      const opts = {
        actors: ["zf-orchestrator", "zf-goldfish", "zf-builder", "zf-reviewer", "dispatcher", "user", "other"],
        actions: ["start", "worker_done", "pr_opened", "merged", "scan", "comment", "move", "unblock", "promote", "approved", "changes_requested"],
        boards: boards.map((b) => (typeof b === "string" ? b : b.slug || b.name)).filter(Boolean)
      };
      if (activitiesFilterOptions.actions && activitiesFilterOptions.actions.length > 0) {
        opts.actions = Array.from(new Set([...opts.actions, ...activitiesFilterOptions.actions]));
      }
      if (activities && activities.length > 0) {
        activities.forEach((a) => {
          if (a.action && !opts.actions.includes(a.action)) opts.actions.push(a.action);
        });
      }
      return opts;
    }, [activitiesFilterOptions, boards, activities]);

    const effectiveStats = useMemo(() => {
      if (activitiesStats && activitiesStats.total_activities !== undefined) {
        return activitiesStats;
      }
      return {
        total_activities: effectiveActivities.length,
        actions_today: effectiveActivities.length,
        action_breakdown: {}
      };
    }, [activitiesStats, effectiveActivities.length]);

    // Filtered Tasks
    const filteredTasks = useMemo(() => {
      return tasks.filter((t) => {
        if (assigneeFilter !== "all" && t.assignee !== assigneeFilter) return false;
        if (priorityFilter !== "all" && t.priority !== priorityFilter) return false;
        if (prFilter === "has_pr" && (!t.pr_url || !t.pr_url.trim())) return false;
        if (searchQuery.trim()) {
          const q = searchQuery.toLowerCase();
          const matchTitle = (t.title || "").toLowerCase().includes(q);
          const matchDesc = (t.description || "").toLowerCase().includes(q);
          const matchId = (t.id || "").toLowerCase().includes(q);
          const matchPr = (t.pr_url || "").toLowerCase().includes(q);
          const matchBranch = (t.branch_name || "").toLowerCase().includes(q);
          if (!matchTitle && !matchDesc && !matchId && !matchPr && !matchBranch) return false;
        }
        return true;
      });
    }, [tasks, assigneeFilter, priorityFilter, prFilter, searchQuery]);

    // Filtered Cron Jobs
    const filteredCronJobs = useMemo(() => {
      return cronJobs.filter((job) => {
        const cat = job.category || (
          job.id.startsWith("zero-factory-po-ideation-")
            ? "po_ideation"
            : job.id.startsWith("zero-factory-improvement-scanner-")
              ? "scanner"
              : job.id.startsWith("zero-factory-openwiki-update-")
                ? "openwiki"
                : "core"
        );
        if (cronFilterTab === "core" && cat !== "core") return false;
        if (cronFilterTab === "scanners" && cat !== "scanner") return false;
        if (cronFilterTab === "po_ideation" && cat !== "po_ideation") return false;
        if (cronFilterTab === "openwiki" && cat !== "openwiki") return false;
        if (cronSearchQuery.trim()) {
          const q = cronSearchQuery.toLowerCase();
          const matchName = (job.name || "").toLowerCase().includes(q);
          const matchId = (job.id || "").toLowerCase().includes(q);
          const matchWorkdir = (job.workdir || "").toLowerCase().includes(q);
          if (!matchName && !matchId && !matchWorkdir) return false;
        }
        return true;
      });
    }, [cronJobs, cronFilterTab, cronSearchQuery]);

    // Tasks grouped by column
    const tasksByColumn = useMemo(() => {
      const map = { human: [], todo: [], running: [], done: [] };
      const prioOrder = { P0: 0, P1: 1, P2: 2, P3: 3 };
      filteredTasks.forEach((t) => {
        const col = t.ui_column || (
          (t.status === "blocked" || (t.status === "triage" && t.assignee === "human"))
            ? "human"
            : t.status === "triage"
              ? "todo"
              : (t.status || "human")
        );
        if (map[col]) {
          map[col].push(t);
        } else {
          map["human"].push(t);
        }
      });
      map.human.sort((a, b) => {
        const urgA = (STAGE_META[a.stage] && STAGE_META[a.stage].urgency !== undefined) ? STAGE_META[a.stage].urgency : 5;
        const urgB = (STAGE_META[b.stage] && STAGE_META[b.stage].urgency !== undefined) ? STAGE_META[b.stage].urgency : 5;
        if (urgA !== urgB) return urgA - urgB;
        const pA = prioOrder[a.priority || "P2"] ?? 2;
        const pB = prioOrder[b.priority || "P2"] ?? 2;
        return pA - pB;
      });
      return map;
    }, [filteredTasks]);

    // Drag & Drop Handlers
    const handleDragStart = (e, task) => {
      e.dataTransfer.setData("text/plain", task.id);
      e.dataTransfer.effectAllowed = "move";
    };

    const handleDragOver = (e, colId) => {
      e.preventDefault();
      e.dataTransfer.dropEffect = "move";
      if (dragOverCol !== colId) {
        setDragOverCol(colId);
      }
    };

    const handleDragLeave = (e) => {
      e.preventDefault();
      setDragOverCol(null);
    };

    const handleDrop = async (e, targetStatus) => {
      e.preventDefault();
      setDragOverCol(null);
      const taskId = e.dataTransfer.getData("text/plain");
      if (!taskId) return;

      const current = tasks.find((t) => t.id === taskId);
      const currentCol = current ? (current.ui_column || current.status) : null;
      if (current && currentCol === targetStatus) return;

      // Optimistic update
      setTasks((prev) =>
        prev.map((t) => (t.id === taskId ? { ...t, ui_column: targetStatus } : t))
      );

      try {
        await fetchJSON(API_BASE + "/tasks/" + taskId + "/move", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ status: targetStatus, actor: "user" })
        });
        showToast("Task " + taskId + " moved to " + targetStatus, "success");
        loadTasksAndStats();
      } catch (err) {
        showToast("Failed to move task: " + err.message, "error");
        loadTasksAndStats();
      }
    };

    // Advance task to next stage
    const handleAdvanceTask = async (task, e) => {
      if (e) e.stopPropagation();
      const nextStatus = NEXT_STATUS_MAP[task.status] || "todo";
      try {
        await fetchJSON(API_BASE + "/tasks/" + task.id + "/move", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ status: nextStatus, actor: "user" })
        });
        showToast("Task " + task.id + " advanced to " + nextStatus, "success");
        loadTasksAndStats();
        if (selectedTask && selectedTask.id === task.id) {
          loadTaskDetails(task.id);
        }
      } catch (err) {
        showToast("Error advancing task: " + err.message, "error");
      }
    };

    // Triage task (Grill-with-Docs or Sequential EGM)
    const handleTriageTask = async (taskId, mode = "grill", e) => {
      if (e) e.stopPropagation();
      try {
        await fetchJSON(API_BASE + "/tasks/" + taskId + "/triage", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ mode })
        });
        const label =
          mode === "auto_egm" || mode === "auto-egm"
            ? "⚡ Standalone Auto EGM spec drafting"
            : mode === "egm"
              ? "🐘 Sequential EGM spec drafting"
              : "🧭 Grill-with-Docs triage";
        showToast(label + " dispatched to zf-orchestrator", "success");
        loadTasksAndStats();
        if (selectedTask && selectedTask.id === taskId) {
          loadTaskDetails(taskId);
        }
      } catch (err) {
        showToast("Triage dispatch failed: " + err.message, "error");
      }
    };

    // Task Details
    const loadTaskDetails = async (taskId) => {
      try {
        const res = await fetchJSON(API_BASE + "/tasks/" + taskId);
        if (res && res.task) {
          setSelectedSessionIdx(0);
          setSelectedTask(res.task);
        }
      } catch (err) {
        showToast("Failed to load task details", "error");
      }
    };

    // Refresh Session Progress
    const refreshSessionProgress = async (taskId) => {
      try {
        let prog = null;
        try {
          const res = await fetchJSON(API_BASE + "/tasks/" + taskId + "/session");
          if (res && res.session_progress) {
            prog = res.session_progress;
          }
        } catch (subErr) {
          // Fallback to task details if /session endpoint is unavailable
          const tRes = await fetchJSON(API_BASE + "/tasks/" + taskId);
          if (tRes && tRes.task && tRes.task.session_progress) {
            prog = tRes.task.session_progress;
          }
        }

        if (prog) {
          setSelectedTask(prev => prev && prev.id === taskId ? { ...prev, session_progress: prog } : prev);
          showToast("Session progress updated", "success");
        } else {
          showToast("No active session details found", "info");
        }
      } catch (err) {
        showToast("Failed to refresh session: " + (err.message || err), "error");
      }
    };

    // Auto-poll session progress while modal is open for a running task
    const activeRunningTaskId = (selectedTask && selectedTask.status === "running") ? selectedTask.id : null;
    useEffect(() => {
      if (!activeRunningTaskId) return;
      const timer = setInterval(async () => {
        try {
          const res = await fetchJSON(API_BASE + "/tasks/" + activeRunningTaskId + "/session");
          if (res && res.session_progress) {
            setSelectedTask(prev => prev && prev.id === activeRunningTaskId ? { ...prev, session_progress: res.session_progress } : prev);
          }
        } catch (e) {
          // Fallback poll
          try {
            const tRes = await fetchJSON(API_BASE + "/tasks/" + activeRunningTaskId);
            if (tRes && tRes.task && tRes.task.session_progress) {
              setSelectedTask(prev => prev && prev.id === activeRunningTaskId ? { ...prev, session_progress: tRes.task.session_progress } : prev);
            }
          } catch (_) { }
        }
      }, 3500);
      return () => clearInterval(timer);
    }, [activeRunningTaskId]);

    // Create Task
    const handleCreateTaskSubmit = async (e) => {
      e.preventDefault();
      if (!newTaskForm.title.trim()) return;

      try {
        setIsSubmittingTask(true);
        const chosenBoard = (newTaskForm.board_slug && newTaskForm.board_slug !== "all")
          ? newTaskForm.board_slug
          : (selectedBoard && selectedBoard !== "all"
            ? selectedBoard
            : ((boards.find((b) => b.enabled !== false) || boards[0])?.slug || ""));
        const chosenBoardObj = (boards || []).find((b) => b.slug === chosenBoard);
        const chosenRepos = (chosenBoardObj && chosenBoardObj.repositories) || [];
        const defaultRepo = chosenRepos[0];
        const targetRepoAlias = (newTaskForm.repo_alias || (defaultRepo ? defaultRepo.repo_alias : "")).trim() || undefined;

        const payload = {
          ...newTaskForm,
          repo_alias: targetRepoAlias,
          target_repos: newTaskForm.target_repos && newTaskForm.target_repos.length > 0
            ? newTaskForm.target_repos
            : (targetRepoAlias ? [targetRepoAlias] : undefined),
          pr_url: newTaskForm.pr_url && newTaskForm.pr_url.trim() ? newTaskForm.pr_url.trim() : null,
          board_slug: chosenBoard
        };
        const res = await fetchJSON(API_BASE + "/tasks", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload)
        });
        if (res && res.auto_egm_wip_capped) {
          showToast("Task " + res.id + " created in Human: triage (Auto EGM WIP cap of 2 reached)", "warning");
        } else if (res && res.auto_egm_routed) {
          showToast("Task " + res.id + " created and queued for Auto EGM!", "success");
        } else {
          showToast("Task " + res.id + " created!", "success");
        }
        setShowNewTaskModal(false);
        setNewTaskForm({
          title: "",
          description: "",
          status: "triage",
          priority: "P2",
          assignee: "unassigned",
          tenant: "",
          pr_url: "",
          board_slug: "",
          repo_alias: "",
          target_repos: []
        });
        loadTasksAndStats();
      } catch (err) {
        showToast("Failed to create task: " + err.message, "error");
      } finally {
        setIsSubmittingTask(false);
      }
    };

    const computeGitSlug = (gitUrl) => {
      if (!gitUrl) return "";
      let cleaned = gitUrl.trim().replace(/\.git$/, "").replace(/\/+$/, "");
      cleaned = cleaned.replace(/^[a-zA-Z]+:\/\//, "");
      if (cleaned.includes("@")) {
        cleaned = cleaned.split("@")[1];
        if (cleaned.includes(":")) cleaned = cleaned.split(":")[1];
        else if (cleaned.includes("/")) cleaned = cleaned.split("/").slice(1).join("/");
      } else if (cleaned.includes("/")) {
        const first = cleaned.split("/")[0];
        if (first.includes(".") || first.includes(":")) {
          cleaned = cleaned.split("/").slice(1).join("/");
        }
      }
      const parts = cleaned.split("/").filter(Boolean);
      let repo = parts.length >= 1 ? parts[parts.length - 1].replace(/[^a-zA-Z0-9_\-.]/g, "") : "";
      let owner = parts.length >= 2 ? parts[parts.length - 2].replace(/[^a-zA-Z0-9_\-.]/g, "") : "";
      if (owner && repo) {
        return (owner + "-" + repo).toLowerCase().replace(/[^a-zA-Z0-9_\-]/g, "-").replace(/^-+|-+$/g, "");
      }
      if (repo) {
        return repo.toLowerCase().replace(/[^a-zA-Z0-9_\-]/g, "-").replace(/^-+|-+$/g, "");
      }
      return "";
    };

    // Create Board
    const handleCreateBoardSubmit = async (e) => {
      e.preventDefault();
      const validRepos = (newBoardForm.repositories || []).filter((r) => r.git_url && r.git_url.trim());
      const firstUrl = validRepos[0]?.git_url || (newBoardForm.git_url || "").trim();
      if (!firstUrl && validRepos.length === 0) {
        showToast("Please enter at least one Remote Git URL", "warning");
        return;
      }

      const explicitSlug = (newBoardForm.slug || "").trim().toLowerCase()
        .replace(/[^a-z0-9_-]/g, "-")
        .replace(/-+/g, "-")
        .replace(/^-|-$/g, "");
      const fallbackSlug = computeGitSlug(firstUrl) || (validRepos[0]?.repo_alias || "").trim();
      const targetSlug = explicitSlug || fallbackSlug;

      if (!targetSlug) {
        const msg = "Please enter a valid Board Slug or Git URL.";
        setCreateBoardError(msg);
        showToast(msg, "warning");
        return;
      }

      if (boards.some((b) => b.slug === targetSlug)) {
        const msg = "Board '" + targetSlug + "' already exists. Please choose a different board slug.";
        setCreateBoardError(msg);
        showToast(msg, "warning");
        return;
      }

      setCreateBoardError("");
      setIsSubmittingBoard(true);

      try {
        const formattedRepos = validRepos.map((r) => ({
          repo_alias: (r.repo_alias || computeGitSlug(r.git_url) || "main").trim(),
          git_url: r.git_url.trim(),
          target_branch: (r.target_branch || "main").trim(),
          additional_reviewer_usernames: typeof r.additional_reviewer_usernames === "string"
            ? r.additional_reviewer_usernames.split(",").map((name) => name.trim()).filter(Boolean)
            : (r.additional_reviewer_usernames || [])
        }));

        const res = await fetchJSON(API_BASE + "/boards", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            slug: targetSlug,
            description: (newBoardForm.description || "").trim(),
            architecture: (newBoardForm.architecture || "").trim(),
            max_concurrent_running: Math.max(1, parseInt(newBoardForm.max_concurrent_running, 10) || 1),
            auto_record_memory: Boolean(newBoardForm.auto_record_memory !== false),
            automerge: Boolean(newBoardForm.automerge),
            quality_mode: newBoardForm.quality_mode === "thorough" ? "thorough" : "default",
            auto_egm_enabled: Boolean(newBoardForm.auto_egm_enabled),
            skip_ci_commits: Boolean(newBoardForm.skip_ci_commits),
            auto_setup_precommit: Boolean(newBoardForm.auto_setup_precommit !== false),
            auto_setup_prestart: Boolean(newBoardForm.auto_setup_prestart),
            repositories: formattedRepos.length > 0 ? formattedRepos : [{
              repo_alias: targetSlug,
              git_url: firstUrl,
              target_branch: (newBoardForm.target_branch || "main").trim(),
              additional_reviewer_usernames: (newBoardForm.additional_reviewer_usernames || "").split(",").map((name) => name.trim()).filter(Boolean)
            }]
          })
        });
        const createdSlug = (res && res.slug) ? res.slug : targetSlug;
        if (res && Array.isArray(res.clone_warnings) && res.clone_warnings.length > 0) {
          const warnText = res.clone_warnings
            .map((w) => (w.repo_alias ? w.repo_alias + ": " : "") + (w.error || "clone failed"))
            .join("; ");
          showToast(
            "Board '" + createdSlug + "' created, but auto-clone failed (" + warnText + "). Click 'Clone Now' to retry.",
            "warning"
          );
        } else {
          showToast("Board '" + createdSlug + "' created!", "success");
        }
        setShowNewBoardModal(false);
        setNewBoardForm({
          slug: "",
          git_url: "",
          description: "",
          target_branch: "main",
          repositories: [
            { repo_alias: "", git_url: "", target_branch: "main", additional_reviewer_usernames: "" }
          ],
          architecture: "",
          max_concurrent_running: 1,
          auto_record_memory: true,
          automerge: false,
          quality_mode: "default",
          auto_egm_enabled: false,
          skip_ci_commits: false,
          additional_reviewer_usernames: "",
          auto_setup_precommit: true,
          auto_setup_prestart: false
        });
        setCreateBoardError("");
        await loadBoards();
        setSelectedBoard(createdSlug);
      } catch (err) {
        const msg = (err && err.message) ? err.message : "Failed to create board";
        setCreateBoardError(msg);
        showToast("Failed to create board: " + msg, "error");
      } finally {
        setIsSubmittingBoard(false);
      }
    };

    // Test Git Clone (also refreshes board clone status when successful)
    const handleTestClone = async (gitUrl, slug, repoAlias) => {
      const url = (gitUrl || "").trim();
      if (!url) {
        setCloneTestResult({ ok: false, message: "Please enter a Remote Git URL to test" });
        return { ok: false };
      }
      setIsTestingClone(true);
      setCloneTestResult(null);
      try {
        const res = await fetchJSON(API_BASE + "/boards/test-clone", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ git_url: url, slug: slug || undefined, repo_alias: repoAlias || undefined })
        });
        if (res && res.ok) {
          setCloneTestResult({ ok: true, message: res.message || "Git clone verified successfully!" });
          await loadBoards();
          if (slug) {
            try {
              const updatedBoards = await fetchJSON(API_BASE + "/boards");
              if (updatedBoards && updatedBoards.boards) {
                const b = updatedBoards.boards.find((x) => x.slug === slug);
                if (b && editBoardForm.slug === slug) {
                  setEditBoardForm((prev) => ({ ...prev, repositories: b.repositories || [] }));
                }
              }
            } catch (_e) {}
          }
          return { ok: true, message: res.message };
        } else {
          const errMsg = (res && (res.detail || res.error || res.message)) || "Git clone test failed";
          setCloneTestResult({ ok: false, message: errMsg });
          return { ok: false, message: errMsg };
        }
      } catch (err) {
        const errMsg = (err && (err.detail || err.message)) || String(err);
        setCloneTestResult({ ok: false, message: errMsg });
        return { ok: false, message: errMsg };
      } finally {
        setIsTestingClone(false);
      }
    };

    const handleCloneBoardRepo = async (gitUrl, slug, repoAlias) => {
      const result = await handleTestClone(gitUrl, slug, repoAlias);
      if (result && result.ok) {
        showToast(result.message || ("Cloned repository '" + (repoAlias || slug) + "'"), "success");
        if (slug) {
          loadPrecommitStatus(slug);
          loadPrestartStatus(slug);
          loadOpenwikiStatus(slug);
          loadGhIssuesStatus(slug);
        }
        try {
          await fetchJSON(API_BASE + "/dispatch", { method: "POST" });
        } catch (_e) {}
      } else {
        showToast(
          "Clone failed for '" + (repoAlias || slug) + "': " + ((result && result.message) || "unknown error"),
          "error"
        );
      }
    };

    // Open Edit Board Modal
    const handleOpenEditBoard = (targetSlug) => {
      const slugToEdit = (typeof targetSlug === "string" && targetSlug) ? targetSlug : selectedBoard;
      if (!slugToEdit || slugToEdit === "all") return;
      const curr = boards.find((b) => b.slug === slugToEdit);
      if (curr) {
        setCloneTestResult(null);
        setEditBoardForm({
          slug: curr.slug || "",
          description: curr.description || "",
          git_url: curr.git_url || "",
          target_branch: curr.target_branch || "main",
          architecture: curr.architecture || "",
          repositories: curr.repositories || [],
          max_concurrent_running: (typeof curr.max_concurrent_running === "number" && curr.max_concurrent_running >= 1) ? curr.max_concurrent_running : 1,
          auto_record_memory: curr.auto_record_memory !== false,
          automerge: Boolean(curr.automerge),
          quality_mode: curr.quality_mode === "thorough" ? "thorough" : "default",
          auto_egm_enabled: Boolean(curr.auto_egm_enabled),
          skip_ci_commits: Boolean(curr.skip_ci_commits),
          enabled: curr.enabled !== false,
          additional_reviewer_usernames: Array.isArray(curr.additional_reviewer_usernames) ? curr.additional_reviewer_usernames.join(", ") : ""
        });
        (curr.repositories || []).forEach((r) => {
          loadPrecommitStatus(curr.slug, r.repo_alias);
          loadPrestartStatus(curr.slug, r.repo_alias);
          loadOpenwikiStatus(curr.slug, r.repo_alias);
          loadGhIssuesStatus(curr.slug, r.repo_alias);
        });
        loadPrecommitStatus(curr.slug);
        loadPrestartStatus(curr.slug);
        loadOpenwikiStatus(curr.slug);
        loadGhIssuesStatus(curr.slug);
        setShowEditBoardModal(true);
      }
    };

    // Update Board Submit
    const handleUpdateBoardSubmit = async (e) => {
      e.preventDefault();
      if (!editBoardForm.slug) return;

      try {
        const formattedRepos = (editBoardForm.repositories || []).map((r) => ({
          repo_alias: (r.repo_alias || "").trim(),
          git_url: (r.git_url || "").trim(),
          target_branch: (r.target_branch || "main").trim(),
          additional_reviewer_usernames: typeof r.additional_reviewer_usernames === "string"
            ? r.additional_reviewer_usernames.split(",").map((name) => name.trim()).filter(Boolean)
            : (r.additional_reviewer_usernames || [])
        }));

        const updateRes = await fetchJSON(API_BASE + "/boards/" + encodeURIComponent(editBoardForm.slug), {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            description: (editBoardForm.description || "").trim(),
            architecture: (editBoardForm.architecture || "").trim(),
            max_concurrent_running: Math.max(1, parseInt(editBoardForm.max_concurrent_running, 10) || 1),
            auto_record_memory: Boolean(editBoardForm.auto_record_memory !== false),
            automerge: Boolean(editBoardForm.automerge),
            quality_mode: editBoardForm.quality_mode === "thorough" ? "thorough" : "default",
            auto_egm_enabled: Boolean(editBoardForm.auto_egm_enabled),
            skip_ci_commits: Boolean(editBoardForm.skip_ci_commits),
            enabled: Boolean(editBoardForm.enabled !== false),
            repositories: formattedRepos
          })
        });
        if (updateRes && Array.isArray(updateRes.clone_warnings) && updateRes.clone_warnings.length > 0) {
          const warnText = updateRes.clone_warnings
            .map((w) => (w.repo_alias ? w.repo_alias + ": " : "") + (w.error || "clone failed"))
            .join("; ");
          showToast(
            "Board '" + editBoardForm.slug + "' updated, but auto-clone failed (" + warnText + ").",
            "warning"
          );
        } else {
          showToast("Board '" + editBoardForm.slug + "' updated!", "success");
        }
        setShowEditBoardModal(false);
        await loadBoards();
        await loadTasksAndStats(selectedBoard);
        await loadCronJobs();
      } catch (err) {
        showToast("Failed to update board: " + err.message, "error");
      }
    };

    // Board Repository Management Handlers
    const handleAddBoardRepo = async (slug, repoData) => {
      try {
        const addRes = await fetchJSON(API_BASE + "/boards/" + encodeURIComponent(slug) + "/repositories", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(repoData)
        });
        if (addRes && Array.isArray(addRes.clone_warnings) && addRes.clone_warnings.length > 0) {
          const warnText = addRes.clone_warnings
            .map((w) => (w.repo_alias ? w.repo_alias + ": " : "") + (w.error || "clone failed"))
            .join("; ");
          showToast(
            "Repository '" + repoData.repo_alias + "' added, but auto-clone failed (" + warnText + ").",
            "warning"
          );
        } else {
          showToast("Repository '" + repoData.repo_alias + "' added to board", "success");
        }
        await loadBoards();
        const updatedBoards = await fetchJSON(API_BASE + "/boards");
        if (updatedBoards && updatedBoards.boards) {
          const b = updatedBoards.boards.find((x) => x.slug === slug);
          if (b) setEditBoardForm((prev) => ({ ...prev, repositories: b.repositories || [] }));
        }
      } catch (err) {
        showToast("Failed to add repository: " + err.message, "error");
      }
    };

    const handleDeleteBoardRepo = async (slug, repoAlias) => {
      try {
        await fetchJSON(API_BASE + "/boards/" + encodeURIComponent(slug) + "/repositories/" + encodeURIComponent(repoAlias), {
          method: "DELETE"
        });
        showToast("Repository '" + repoAlias + "' removed from board", "info");
        await loadBoards();
        const updatedBoards = await fetchJSON(API_BASE + "/boards");
        if (updatedBoards && updatedBoards.boards) {
          const b = updatedBoards.boards.find((x) => x.slug === slug);
          if (b) setEditBoardForm((prev) => ({ ...prev, repositories: b.repositories || [] }));
        }
      } catch (err) {
        showToast("Failed to remove repository: " + err.message, "error");
      }
    };

    // Delete Board
    const handleDeleteBoard = async () => {
      if (!selectedBoard || selectedBoard === "all") return;
      const ok = await confirmAction({
        title: "Delete Board",
        message: "Are you sure you want to delete board \"" + selectedBoard + "\"?\n\nThis will permanently remove the board, all its tasks, and clear its scheduled improvement scanner job.",
        confirmLabel: "Delete Board",
        variant: "danger"
      });
      if (!ok) return;

      try {
        await fetchJSON(API_BASE + "/boards/" + encodeURIComponent(selectedBoard), {
          method: "DELETE"
        });
        showToast("Board '" + selectedBoard + "' deleted and scanner cron cleared", "info");
        setShowEditBoardModal(false);
        const remaining = boards.filter((b) => b.slug !== selectedBoard);
        setBoards(remaining);
        const nextSlug = remaining.length > 0 ? "all" : "";
        setSelectedBoard(nextSlug);
        if (remaining.length === 0) {
          setTasks([]);
          setStats(null);
          setShowNewBoardModal(true);
        }
        await loadBoards();
      } catch (err) {
        showToast("Failed to delete board: " + err.message, "error");
      }
    };

    // Add Comment
    const handleAddCommentSubmit = async (e) => {
      e.preventDefault();
      if (!newCommentText.trim() || !selectedTask) return;

      try {
        await fetchJSON(API_BASE + "/tasks/" + selectedTask.id + "/comments", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ author: "user", body: newCommentText.trim() })
        });
        setNewCommentText("");
        loadTaskDetails(selectedTask.id);
        showToast("Comment posted", "success");
      } catch (err) {
        showToast("Failed to post comment: " + err.message, "error");
      }
    };

    // Dismiss Pre-Approval Task / PO Proposal
    const handleDismissTask = async (taskId, reason = "") => {
      try {
        await fetchJSON(API_BASE + "/tasks/" + encodeURIComponent(taskId) + "/dismiss", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ reason: reason || "", actor: "user" })
        });
        showToast("Task " + taskId + " dismissed and recorded as rejected_proposal", "info");
        setSelectedTask(null);
        loadTasksAndStats();
      } catch (err) {
        showToast("Failed to dismiss task: " + err.message, "error");
      }
    };

    // Delete Task
    const handleDeleteTask = async (taskId) => {
      const ok = await confirmAction({
        title: "Delete Task",
        message: "Are you sure you want to delete task " + taskId + "?",
        confirmLabel: "Delete Task",
        variant: "danger"
      });
      if (!ok) return;
      try {
        await fetchJSON(API_BASE + "/tasks/" + taskId, { method: "DELETE" });
        showToast("Task " + taskId + " deleted", "info");
        setSelectedTask(null);
        loadTasksAndStats();
      } catch (err) {
        showToast("Failed to delete task: " + err.message, "error");
      }
    };

    // Stop / Abort AI Session
    const handleStopTaskSession = async (taskId, sessionId) => {
      const targetLabel = taskId ? ("Task " + taskId) : ("Session " + (sessionId ? sessionId.slice(0, 8) + "..." : ""));
      const ok = await confirmAction({
        title: "Stop AI Session",
        message: "Are you sure you want to stop this running AI session for " + targetLabel + "? The active worker process group will be safely terminated.",
        confirmLabel: "Stop Session",
        variant: "danger"
      });
      if (!ok) return;
      const stopKey = sessionId || taskId;
      setStoppingSessionId(stopKey);
      try {
        let res;
        if (taskId) {
          res = await fetchJSON(API_BASE + "/tasks/" + encodeURIComponent(taskId) + "/stop", { method: "POST" });
        } else if (sessionId) {
          res = await fetchJSON(API_BASE + "/sessions/" + encodeURIComponent(sessionId) + "/stop", { method: "POST" });
        }
        showToast(res?.message || "AI session stopped successfully", "info");
        loadTasksAndStats();
        if (isAgentsView) {
          loadSessions(selectedBoard);
          loadAgents(selectedBoard);
        }
        if (selectedTask && (!taskId || selectedTask.id === taskId)) {
          loadTaskDetails(selectedTask.id);
        }
      } catch (err) {
        showToast("Failed to stop session: " + err.message, "error");
      } finally {
        setStoppingSessionId(null);
      }
    };

    // Run Dispatcher (single cycle)
    const handleRunDispatcher = async () => {
      setIsDispatching(true);
      try {
        const res = await fetchJSON(API_BASE + "/dispatch/run", { method: "POST" });
        showToast(res.message || "Dispatch cycle finished", "success");
        loadTasksAndStats();
      } catch (err) {
        showToast("Dispatch error: " + err.message, "error");
      } finally {
        setIsDispatching(false);
      }
    };

    // Start / Stop continuous background dispatcher loop
    const handleStartDispatcher = async () => {
      setIsTogglingDispatcher(true);
      try {
        const res = await fetchJSON(API_BASE + "/dispatch/start", { method: "POST" });
        showToast(res.message || "Background dispatcher started", "success");
        await loadSetupStatus();
        loadTasksAndStats();
      } catch (err) {
        showToast("Failed to start dispatcher: " + err.message, "error");
      } finally {
        setIsTogglingDispatcher(false);
      }
    };

    const handleStopDispatcher = async () => {
      setIsTogglingDispatcher(true);
      try {
        const res = await fetchJSON(API_BASE + "/dispatch/stop", { method: "POST" });
        showToast(res.message || "Background dispatcher stopped", "info");
        await loadSetupStatus();
      } catch (err) {
        showToast("Failed to stop dispatcher: " + err.message, "error");
      } finally {
        setIsTogglingDispatcher(false);
      }
    };


  return React.createElement(
    "div",
    { className: "zerofactory-root flex flex-col w-full h-full min-h-0 flex-1 overflow-hidden" },
    React.createElement(
      "div",
      { className: "flex-1 min-h-0 overflow-y-auto overflow-x-hidden zfk-scrollbar zfk-scroll-contain" },
      React.createElement(
        "div",
        { className: "max-w-[1600px] mx-auto px-3 pt-2 pb-4 md:p-6 space-y-3 md:space-y-6 text-slate-100 font-sans antialiased" },
      React.createElement(Header, {
        activeView,
        setActiveView,
        hasActiveAgents,
        sessionsList,
        agentsList,
        loadSessions,
        loadAgents,
        loadMemories,
        boards,
        selectedBoard,
        setSelectedBoard,
        handleOpenEditBoard,
        handleOpenNewBoardModal,
        loadCronJobs,
        cronSchedulerEnabled,
        cronJobs,
        hasUnsavedSettings,
        handleToggleGuide,
        setShowNewTaskModal,
        setNewTaskForm,
        isDispatching,
        handleRunDispatcher,
        setupStatus,
        isTogglingDispatcher,
        handleStartDispatcher,
        handleStopDispatcher,
        loadBoards,
        loadTasksAndStats,
        overviewSummaryEnabled,
        latestOverviewSummary,
        overviewSummaryExpanded,
        onToggleHeaderSummary: handleToggleHeaderSummary
      }),
      activeView === "cron"
          ? React.createElement(CronView, {
              cronJobs,
              boards,
              cronSchedulerEnabled,
              loadingCron,
              cronFilterTab,
              setCronFilterTab,
              cronSearchQuery,
              setCronSearchQuery,
              runningCronId,
              handleRunCronJob,
              editingCronId,
              setEditingCronId,
              cronEditForms,
              setCronEditForms,
              handleSaveCronJob,
              handleToggleCronJob,
              handleToggleCronScheduler,
              handleResetCronJob,
              handleCreateCustomCron,
              handleDeleteCustomCron,
              handleLoadCronRuns,
              onOpenGuide: handleOpenScheduledAutomationGuide,
              loadCronJobs,
              cronSummary,
              setCronSummary,
              isSummarizingCron,
              handleSummarizeCron
            })
        : activeView === "settings"
          ? React.createElement(SettingsView, {
              settingsForm,
              setSettingsForm,
              hasUnsavedSettings,
              handleSaveSettings,
              handleResetSettings,
              isSavingSettings,
              isSyncingProfiles,
              handleSyncProfiles,
              syncProfilesResult,
              syncForce,
              setSyncForce
            })
        : activeView === "instructions"
          ? React.createElement(InstructionsView, {
              instructionTab,
              setInstructionTab,
              setActiveView,
              previousView,
              onBack: () => setActiveView(previousView || "board")
            })
          : isAgentsView
            ? React.createElement(AgentsView, {
                selectedBoard,
                tasks,
                boards,
                agentsList,
                agentsLoading,
                loadAgents,
                agentsSubTab,
                setAgentsSubTab,
                selectedAgent,
                onSelectSpecialist: handleSelectSpecialist,
                sessionsList,
                sessionsLoading,
                sessionsStatusFilter,
                setSessionsStatusFilter,
                sessionsSearchQuery,
                setSessionsSearchQuery,
                stoppingSessionId,
                handleStopTaskSession,
                loadSessions,
                activities,
                activitiesTotal,
                activitiesLoading,
                activityActorFilter,
                setActivityActorFilter: handleActivityActorChange,
                activityActionFilter,
                setActivityActionFilter,
                activitySearchQuery,
                setActivitySearchQuery,
                effectiveActivities,
                effectiveStats,
                effectiveFilterOptions,
                activityPage,
                setActivityPage,
                activityLimit,
                expandedActivityId,
                setExpandedActivityId,
                loadActivities,
                boardMemories,
                memoriesLoading,
                memoriesLoadingMore,
                memoriesTotal,
                memoryCategoryCounts,
                memoryStatusCounts,
                memoryStatusFilter,
                setMemoryStatusFilter,
                memoryCategoryFilter,
                setMemoryCategoryFilter,
                memorySearchQuery,
                setMemorySearchQuery,
                setShowAddMemoryModal,
                handleDeleteMemory,
                handlePurgeSupersededMemories,
                loadMemories,
                loadMoreMemories,
                summaries,
                summariesTotal,
                summariesLoading,
                summaryKindFilter,
                setSummaryKindFilter,
                isRunningOverview,
                isRunningAnalytics,
                activeAnalyticsTasks,
                overviewSummaryEnabled,
                sessionAnalyticsEnabled,
                autoCreateGithubIssues: Boolean(savedSettings.auto_create_github_issues),
                loadSummaries,
                handleRunOverviewSummary,
                handleRunSessionAnalytics,
                handleCreateTaskFromFinding,
                handleRequestFeatureFromFinding,
                autoRefresh,
                setAutoRefresh,
                loadTaskDetails,
                showToast,
                loadBoards
              })
            : boards.length === 0
              ? React.createElement(EmptyBoardState, {
                  onNewBoard: () => setShowNewBoardModal(true),
                  onInstructions: () => setActiveView("instructions")
                })
              : React.createElement(
                  "div",
                  { className: "space-y-6" },
                  React.createElement(OverviewSummaryStrip, {
                    enabled: overviewSummaryEnabled,
                    report: latestOverviewSummary,
                    expanded: overviewSummaryExpanded,
                    setExpanded: setOverviewSummaryExpanded,
                    isRunning: isRunningOverview,
                    onRunNow: handleRunOverviewSummary,
                    onOpenSummariesTab: () => {
                      setActiveView("agents");
                      setAgentsSubTab("summaries");
                      setSummaryKindFilter("all");
                      loadSummaries(selectedBoard);
                    },
                    onOpenTask: loadTaskDetails,
                    analyticsImprovements,
                    analyticsExpanded,
                    setAnalyticsExpanded,
                    onOpenAnalyticsTab: () => {
                      setActiveView("agents");
                      setAgentsSubTab("summaries");
                      setSummaryKindFilter("session_analytics");
                      loadSummaries(selectedBoard);
                    },
                    onCreateTaskFromFinding: handleCreateTaskFromFinding,
                    onRequestFeatureFromFinding: handleRequestFeatureFromFinding
                  }),
                  React.createElement(StatsBar, { stats, prFilter, setPrFilter }),
                  React.createElement(FilterBar, {
                    searchQuery,
                    setSearchQuery,
                    assigneeFilter,
                    setAssigneeFilter,
                    priorityFilter,
                    setPriorityFilter,
                    prFilter,
                    setPrFilter,
                    stats,
                    autoRefresh,
                    setAutoRefresh,
                    isSyncingIssues,
                    onSyncIssues: () => handleSyncIssues()
                  }),
                  React.createElement(SetupBanners, {
                    selectedBoard,
                    setupStatus,
                    isTogglingDispatcher,
                    handleStartDispatcher,
                    isSyncingProfiles,
                    handleSyncProfiles,
                    precommitStatus,
                    prestartStatus,
                    openwikiStatus,
                    ghIssuesStatus,
                    isSettingUpPrecommit,
                    handleTriggerPrecommitSetup,
                    isSettingUpPrestart,
                    handleTriggerPrestartSetup,
                    isSettingUpOpenwiki,
                    handleTriggerOpenwikiSetup,
                    isSettingUpGhIssues,
                    handleTriggerGhIssuesSetup,
                    currentBoard: boards.find((b) => b.slug === selectedBoard) || null,
                    isTestingClone,
                    handleCloneBoardRepo
                  }),
                  React.createElement(KanbanBoard, {
                    tasksByColumn,
                    doneArchiveDays: settingsForm.done_archive_days ?? 7,
                    dragOverCol,
                    handleDragOver,
                    handleDragLeave,
                    handleDrop,
                    handleDragStart,
                    loadTaskDetails,
                    selectedBoard,
                    currentBoard: boards.find(b => b.slug === selectedBoard),
                    stoppingSessionId,
                    handleStopTaskSession,
                    handleAdvanceTask,
                    handleTriageTask
                  })
                ),
      React.createElement(TaskDetailModal, {
        selectedTask,
        setSelectedTask,
        boards,
        tasks,
        handleDeleteTask,
        handleDismissTask,
        handleStopTaskSession,
        stoppingSessionId,
        activeRunningTaskId,
        newCommentText,
        setNewCommentText,
        handleAddCommentSubmit,
        loadTasksAndStats,
        loadTaskDetails,
        showToast,
        selectedSessionIdx,
        setSelectedSessionIdx,
        refreshSessionProgress,
        handleAdvanceTask,
        handleTriageTask,
        confirmAction,
        promptAction
      }),
      React.createElement(NewTaskModal, {
        showNewTaskModal,
        setShowNewTaskModal,
        newTaskForm,
        setNewTaskForm,
        handleCreateTaskSubmit,
        isSubmittingTask,
        boards,
        selectedBoard
      }),
      React.createElement(NewBoardModal, {
        showNewBoardModal,
        setShowNewBoardModal,
        newBoardForm,
        setNewBoardForm,
        handleCreateBoardSubmit,
        isSubmittingBoard,
        boards,
        setActiveView,
        createBoardError,
        setCreateBoardError,
        isTestingClone,
        handleTestClone,
        cloneTestResult,
        setCloneTestResult
      }),
      React.createElement(EditBoardModal, {
        showEditBoardModal,
        setShowEditBoardModal,
        editBoardForm,
        setEditBoardForm,
        handleUpdateBoardSubmit,
        handleDeleteBoard,
        isSubmittingBoard,
        selectedBoard,
        isTestingClone,
        handleTestClone,
        cloneTestResult,
        setCloneTestResult,
        precommitStatuses,
        precommitStatus,
        isSettingUpPrecommit,
        handleTriggerPrecommitSetup,
        prestartStatuses,
        prestartStatus,
        isSettingUpPrestart,
        handleTriggerPrestartSetup,
        openwikiStatuses,
        openwikiStatus,
        isSettingUpOpenwiki,
        handleTriggerOpenwikiSetup,
        ghIssuesStatuses,
        ghIssuesStatus,
        isSettingUpGhIssues,
        handleTriggerGhIssuesSetup,
        handleAddBoardRepo,
        handleDeleteBoardRepo,
        confirmAction,
        onOpenCronModal: (tab = "po_ideation", search = "") => {
          setShowEditBoardModal(false);
          setCronFilterTab(tab);
          setCronSearchQuery(search);
          setActiveView("cron");
          loadCronJobs();
        }
      }),
      React.createElement(AddMemoryModal, {
        showAddMemoryModal,
        setShowAddMemoryModal,
        newMemoryForm,
        setNewMemoryForm,
        handleCreateMemorySubmit,
        submittingMemory,
        selectedBoard,
        boards
      }),
      React.createElement(ConfirmDialog, {
        dialog: confirmDialogState,
        onResolve: handleResolveDialog
      }),
      React.createElement(Toast, { toast })
      )
    ),
    React.createElement(MobileBottomNav, {
      activeView,
      setActiveView,
      hasActiveAgents,
      sessionsList,
      agentsList,
      loadSessions,
      loadAgents,
      loadMemories,
      loadCronJobs,
      cronSchedulerEnabled,
      cronJobs,
      hasUnsavedSettings,
      selectedBoard
    })
  );
}

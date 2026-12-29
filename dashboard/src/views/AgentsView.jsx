import React from "react";
import { AGENT_META } from "../constants.js";
import { timeAgo } from "../utils/formatters.js";
import { SessionsTab } from "./agents/SessionsTab.jsx";
import { ActivityTab } from "./agents/ActivityTab.jsx";
import { SummariesTab } from "./agents/SummariesTab.jsx";
import { MemoryTab } from "./agents/MemoryTab.jsx";

const SPECIALIST_METAS = [
  { id: "zf-orchestrator", label: "Orchestrator", icon: "🧭", role: "Planning, Triage & Improvement Scans" },
  { id: "zf-goldfish", label: "Goldfish", icon: "🐟", role: "Spec Audit, Gatekeeping & Acceptance Criteria" },
  { id: "zf-builder", label: "Builder", icon: "🔨", role: "Implementation, Bug Fixing & Pull Requests" },
  { id: "zf-reviewer", label: "Reviewer", icon: "🔍", role: "Code Review, Testing & Quality Verification" }
];

export function AgentsView(props) {
  const {
    selectedBoard,
    tasks = [],
    boards = [],
    agentsList = [],
    agentsLoading = false,
    loadAgents = () => {},
    agentsSubTab = "sessions",
    setAgentsSubTab = () => {},
    // Shared agent filter across Sessions & Activity
    selectedAgent = "all",
    onSelectSpecialist = () => {},
    // Sessions props
    sessionsList = [],
    sessionsLoading = false,
    sessionsStatusFilter = "all",
    setSessionsStatusFilter = () => {},
    sessionsSearchQuery = "",
    setSessionsSearchQuery = () => {},
    stoppingSessionId = null,
    handleStopTaskSession = () => {},
    loadSessions = () => {},
    // Activity props
    activities = [],
    activitiesTotal = 0,
    activitiesLoading = false,
    activityActorFilter = "all",
    setActivityActorFilter = () => {},
    activityActionFilter = "all",
    setActivityActionFilter = () => {},
    activitySearchQuery = "",
    setActivitySearchQuery = () => {},
    effectiveActivities = [],
    effectiveStats = {},
    effectiveFilterOptions = { actors: [], actions: [], boards: [] },
    activityPage = 0,
    setActivityPage = () => {},
    activityLimit = 15,
    expandedActivityId = null,
    setExpandedActivityId = () => {},
    loadActivities = () => {},
    // Memory props
    boardMemories = [],
    memoriesLoading = false,
    memoriesLoadingMore = false,
    memoriesTotal = 0,
    memoryCategoryCounts = null,
    memoryStatusCounts = null,
    memoryStatusFilter = "active",
    setMemoryStatusFilter = () => {},
    memoryCategoryFilter = "all",
    setMemoryCategoryFilter = () => {},
    memorySearchQuery = "",
    setMemorySearchQuery = () => {},
    setShowAddMemoryModal = () => {},
    handleDeleteMemory = () => {},
    handlePurgeSupersededMemories = () => {},
    loadMemories = () => {},
    loadMoreMemories = () => {},
    // Summaries & AI Session Analytics props
    summaries = [],
    summariesTotal = 0,
    summariesLoading = false,
    summaryKindFilter = "all",
    setSummaryKindFilter = () => {},
    isRunningOverview = false,
    isRunningAnalytics = false,
    activeAnalyticsTasks = [],
    overviewSummaryEnabled = true,
    sessionAnalyticsEnabled = false,
    autoCreateGithubIssues = false,
    loadSummaries = () => {},
    handleRunOverviewSummary = () => {},
    handleRunSessionAnalytics = () => {},
    handleCreateTaskFromFinding = () => {},
    handleRequestFeatureFromFinding = () => {},
    // Global helpers
    autoRefresh = true,
    setAutoRefresh = () => {},
    loadTaskDetails = () => {},
    showToast = () => {},
    loadBoards = () => {}
  } = props;

  // Scope sessions to the active board selector
  const boardFilteredSessions = sessionsList.filter((s) => {
    if (!selectedBoard || selectedBoard === "all") return true;
    if (s.board_slug) return s.board_slug === selectedBoard;
    const cwdOrTitle = (s.cwd || "") + " " + (s.title || "");
    const taskMatch = cwdOrTitle.match(/zf-[a-z0-9_-]+/i) || cwdOrTitle.match(/task-[a-z0-9_-]+/i);
    if (taskMatch) {
      const tid = taskMatch[0].toLowerCase();
      const matchedTask = tasks.find((t) => t.id && t.id.toLowerCase() === tid);
      if (matchedTask) {
        return matchedTask.board_slug === selectedBoard;
      }
    }
    if (s.cwd && (s.cwd.includes(selectedBoard) || s.cwd.includes(selectedBoard.replace(/-/g, "/")))) {
      return true;
    }
    return false;
  });

  // Compute unified card models for the 4 specialists
  const specialistCards = SPECIALIST_METAS.map((meta) => {
    const agentInfo = agentsList.find((a) => (a.name || a.id) === meta.id) || {};
    const agentSessions = boardFilteredSessions.filter((s) => s.agent === meta.id);
    const activeSession =
      agentInfo.active_session || agentSessions.find((s) => s.status === "ongoing" || s.is_active) || null;

    let currentTask = agentInfo.current_task || null;
    if (!currentTask) {
      const fallbackTask = tasks.find((t) => {
        if (t.status !== "running") return false;
        if (selectedBoard && selectedBoard !== "all" && t.board_slug !== selectedBoard) return false;
        const ass = (t.assignee || "").toLowerCase();
        return ass === meta.id || ass.includes(meta.id);
      });
      if (fallbackTask) {
        const startedAt = fallbackTask.metadata?.started_at;
        currentTask = {
          id: fallbackTask.id,
          title: fallbackTask.title,
          board_slug: fallbackTask.board_slug || selectedBoard,
          priority: fallbackTask.priority,
          running_seconds: startedAt ? Math.max(0, Math.floor(Date.now() / 1000) - startedAt) : 0
        };
      }
    }

    const isStuck = Boolean(agentInfo.is_stuck || agentInfo.status === "stuck");
    const isActive = Boolean(
      isStuck ||
        agentInfo.is_active ||
        agentInfo.status === "active" ||
        currentTask ||
        activeSession
    );
    const sessionProgress = agentInfo.session_progress || null;
    const lastActivity = agentInfo.last_activity || null;
    const actionsToday =
      typeof agentInfo.actions_today === "number"
        ? agentInfo.actions_today
        : (agentInfo.stats && typeof agentInfo.stats.actions_today === "number"
            ? agentInfo.stats.actions_today
            : 0);
    const totalAgentTurns = agentSessions.reduce((acc, s) => acc + (s.turn_count || 0), 0);

    return {
      meta,
      agentSessions,
      activeSession,
      currentTask,
      sessionProgress,
      lastActivity,
      actionsToday,
      totalAgentTurns,
      isStuck,
      isActive
    };
  });

  const activeSpecialistCount = specialistCards.filter((c) => c.isActive).length;
  const stuckSpecialistCount = specialistCards.filter((c) => c.isStuck).length;

  const hasCategoryCounts = memoryCategoryCounts && typeof memoryCategoryCounts === "object";
  const allMemoryTotal = hasCategoryCounts
    ? Object.values(memoryCategoryCounts).reduce((acc, n) => acc + (Number(n) || 0), 0)
    : (memoriesTotal || boardMemories.length);

  const activityBadgeCount =
    typeof effectiveStats.actions_today === "number" && effectiveStats.actions_today > 0
      ? effectiveStats.actions_today
      : (typeof effectiveStats.total_activities === "number"
          ? effectiveStats.total_activities
          : (activitiesTotal || activities.length));

  const isAnyLoading =
    agentsLoading ||
    (agentsSubTab === "sessions" && sessionsLoading) ||
    (agentsSubTab === "activity" && activitiesLoading) ||
    (agentsSubTab === "summaries" && summariesLoading) ||
    (agentsSubTab === "memory" && memoriesLoading);

  const handleRefresh = () => {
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
  };

  return React.createElement(
    "div",
    { className: "space-y-5 pb-10" },
    // Top Header
    React.createElement(
      "div",
      { className: "flex flex-wrap items-center justify-between gap-4 bg-slate-900/60 backdrop-blur-md border border-slate-800/80 p-4 sm:p-5 rounded-2xl shadow-sm" },
      React.createElement(
        "div",
        { className: "flex items-center gap-3 min-w-0" },
        React.createElement(
          "div",
          { className: "w-10 h-10 sm:w-11 sm:h-11 rounded-xl bg-indigo-500/15 border border-indigo-500/30 flex items-center justify-center text-xl sm:text-2xl shadow-xs shrink-0" },
          "🤖"
        ),
        React.createElement(
          "div",
          { className: "min-w-0" },
          React.createElement(
            "h2",
            { className: "text-base font-bold text-white tracking-tight flex flex-wrap items-center gap-2 m-0" },
            "Specialist Agents",
            activeSpecialistCount > 0 &&
              React.createElement(
                "span",
                { className: "inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium bg-emerald-500/15 text-emerald-300 border border-emerald-500/30" },
                React.createElement("span", { className: "w-1.5 h-1.5 rounded-full bg-emerald-400 zfk-pulse-active" }),
                activeSpecialistCount + " Active"
              ),
            stuckSpecialistCount > 0 &&
              React.createElement(
                "span",
                { className: "inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-rose-500/15 text-rose-300 border border-rose-500/30" },
                "⚠️ " + stuckSpecialistCount + " Stuck"
              )
          ),
          React.createElement(
            "p",
            { className: "text-xs text-slate-400 mt-0.5 m-0" },
            "Live status of 4 specialist agents, AI sessions, event activity, and persistent repository memory."
          )
        )
      ),
      React.createElement(
        "div",
        { className: "flex items-center gap-2.5 shrink-0" },
        agentsSubTab !== "memory" &&
          React.createElement(
            "label",
            { className: "inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs text-slate-300 bg-slate-950/70 border border-slate-800 cursor-pointer select-none font-medium" },
            React.createElement("input", {
              type: "checkbox",
              checked: autoRefresh,
              onChange: (e) => setAutoRefresh(e.target.checked),
              className: "rounded border-slate-700 text-indigo-600 focus:ring-0 focus:ring-offset-0 bg-slate-950 cursor-pointer"
            }),
            React.createElement("span", { className: "text-[11px]" }, "Auto-poll")
          ),
        React.createElement(
          "button",
          {
            type: "button",
            className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-800/90 hover:bg-slate-700 text-slate-200 border border-slate-700 hover:border-slate-600 shadow-sm transition-all cursor-pointer disabled:opacity-60",
            onClick: handleRefresh,
            disabled: isAnyLoading
          },
          isAnyLoading ? React.createElement("span", { className: "zfk-spinning" }, "⏳") : "🔄",
          " Refresh"
        )
      )
    ),

    // Section 1: 4 Unified Specialist Agent Cards (click card to filter Sessions & Activity)
    React.createElement(
      "div",
      { className: "grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5" },
      specialistCards.map((card) => {
        const {
          meta,
          agentSessions,
          activeSession,
          currentTask,
          sessionProgress,
          lastActivity,
          actionsToday,
          totalAgentTurns,
          isStuck,
          isActive
        } = card;
        const badgeMeta = AGENT_META[meta.id] || {};
        const isSelected = selectedAgent === meta.id && agentsSubTab !== "memory";
        const stopKey = (activeSession && activeSession.session_id) || (currentTask && currentTask.id);

        const cardBorderClass = isSelected
          ? "border-indigo-500/80 ring-2 ring-indigo-500/40 shadow-indigo-950/30"
          : isStuck
            ? "border-rose-500/50 ring-1 ring-rose-500/30 shadow-rose-950/30"
            : isActive
              ? "border-emerald-500/40 ring-1 ring-emerald-500/20 shadow-emerald-950/20"
              : "border-slate-800/90 hover:border-slate-700";

        return React.createElement(
          "div",
          {
            key: meta.id,
            role: "button",
            tabIndex: 0,
            "aria-pressed": isSelected,
            title: isSelected
              ? `Filtering by ${meta.label} — click to show all agents`
              : `Click to filter ${agentsSubTab === "activity" ? "Activity" : "Sessions"} by ${meta.label}`,
            onClick: () => onSelectSpecialist(meta.id),
            onKeyDown: (e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                onSelectSpecialist(meta.id);
              }
            },
            className:
              "bg-slate-900/75 backdrop-blur-md border rounded-2xl p-4 transition-all duration-150 shadow-sm flex flex-col justify-between gap-3 cursor-pointer text-left select-none " +
              cardBorderClass
          },
          React.createElement(
            "div",
            { className: "space-y-2.5" },
            // Header row: Avatar, Name, Status Pill, Stop button
            React.createElement(
              "div",
              { className: "flex items-start justify-between gap-2" },
              React.createElement(
                "div",
                { className: "flex items-center gap-2.5 min-w-0" },
                React.createElement(
                  "div",
                  {
                    className:
                      "w-9 h-9 rounded-xl flex items-center justify-center text-lg shrink-0 border " +
                      (badgeMeta.badgeClass || "bg-slate-800/90 border-slate-700/60")
                  },
                  meta.icon
                ),
                React.createElement(
                  "div",
                  { className: "min-w-0" },
                  React.createElement("h3", { className: "text-sm font-bold text-white tracking-tight leading-tight truncate m-0" }, meta.label),
                  React.createElement("span", { className: "text-[10px] text-slate-400 font-mono truncate block" }, meta.id)
                )
              ),
              React.createElement(
                "div",
                { className: "flex items-center gap-1.5 shrink-0" },
                isStuck
                  ? React.createElement(
                      "span",
                      { className: "inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-rose-500/15 text-rose-300 border border-rose-500/30" },
                      "⚠️ Stuck"
                    )
                  : React.createElement(
                      "span",
                      {
                        className:
                          "inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-semibold border " +
                          (isActive
                            ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                            : "bg-slate-800/80 text-slate-400 border-slate-700/60")
                      },
                      React.createElement("span", {
                        className: "w-1.5 h-1.5 rounded-full " + (isActive ? "bg-emerald-400 zfk-pulse-active" : "bg-slate-500")
                      }),
                      isActive ? "Active" : "Idle"
                    ),
                isActive &&
                  (currentTask || activeSession) &&
                  React.createElement(
                    "button",
                    {
                      type: "button",
                      disabled: stoppingSessionId === stopKey,
                      className:
                        "inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-semibold bg-rose-950/70 hover:bg-rose-900 text-rose-300 border border-rose-800/80 transition-colors shadow-xs cursor-pointer disabled:opacity-50",
                      title: "Stop running AI session for " + meta.label,
                      onClick: (e) => {
                        e.stopPropagation();
                        handleStopTaskSession(currentTask && currentTask.id, activeSession && activeSession.session_id);
                      }
                    },
                    React.createElement("span", { className: "text-[9px]" }, "⏹"),
                    React.createElement("span", null, stoppingSessionId === stopKey ? "..." : "Stop")
                  )
              )
            ),
            // Live Work / Latest Activity box
            React.createElement(
              "div",
              { className: "bg-slate-950/65 p-2.5 rounded-xl border border-slate-800/80 space-y-1 min-h-[60px] flex flex-col justify-center" },
              currentTask
                ? React.createElement(
                    "div",
                    { className: "space-y-1" },
                    React.createElement(
                      "div",
                      { className: "flex items-center justify-between gap-1.5" },
                      React.createElement("span", { className: "text-[10px] font-bold uppercase tracking-wider text-amber-400" }, "Running Task"),
                      currentTask.priority &&
                        React.createElement(
                          "span",
                          { className: "text-[10px] font-mono px-1 rounded bg-indigo-900/60 text-indigo-200 border border-indigo-700/50 font-bold" },
                          currentTask.priority
                        )
                    ),
                    React.createElement(
                      "button",
                      {
                        type: "button",
                        className: "text-left text-xs font-semibold text-indigo-300 hover:text-indigo-200 hover:underline truncate block w-full cursor-pointer",
                        title: currentTask.title,
                        onClick: (e) => {
                          e.stopPropagation();
                          loadTaskDetails(currentTask.id);
                        }
                      },
                      `#${currentTask.id} ${currentTask.title}`
                    ),
                    (sessionProgress || currentTask.running_seconds > 0) &&
                      React.createElement(
                        "div",
                        { className: "text-[10px] text-slate-400 flex items-center gap-2 pt-0.5 flex-wrap" },
                        sessionProgress && React.createElement("span", null, `💬 ${sessionProgress.turn_count || 0}t`),
                        sessionProgress && React.createElement("span", null, `🔧 ${sessionProgress.tool_calls_count || 0}`),
                        currentTask.running_seconds > 0 &&
                          React.createElement(
                            "span",
                            { className: "text-emerald-400 font-medium" },
                            currentTask.running_seconds >= 60
                              ? `${Math.floor(currentTask.running_seconds / 60)}m active`
                              : `${currentTask.running_seconds}s active`
                          )
                      )
                  )
                : activeSession
                  ? React.createElement(
                      "div",
                      { className: "space-y-0.5" },
                      React.createElement("span", { className: "text-[10px] font-semibold uppercase tracking-wider text-emerald-400 block" }, "Active Session"),
                      React.createElement(
                        "div",
                        { className: "text-xs text-slate-300 truncate", title: activeSession.last_action || activeSession.title },
                        "⚡ " + (activeSession.last_action || activeSession.title || "Working on session...")
                      )
                    )
                  : lastActivity
                    ? React.createElement(
                        "div",
                        { className: "space-y-0.5" },
                        React.createElement(
                          "div",
                          { className: "flex items-center justify-between text-[10px] text-slate-400" },
                          React.createElement("span", { className: "font-semibold uppercase tracking-wider text-slate-300" }, "Latest Activity"),
                          React.createElement("span", null, timeAgo(lastActivity.created_at))
                        ),
                        React.createElement(
                          "p",
                          {
                            className: "text-xs text-slate-300 truncate m-0",
                            title: lastActivity.details || lastActivity.action
                          },
                          String(lastActivity.action || "event").replace(/_/g, " ") +
                            (lastActivity.details ? `: ${lastActivity.details}` : "")
                        )
                      )
                    : React.createElement("p", { className: "text-xs text-slate-500 italic m-0" }, "Ready for next dispatch cycle")
            )
          ),
          // Bottom compact metrics + filter indicator
          React.createElement(
            "div",
            { className: "flex items-center justify-between gap-2 pt-2 border-t border-slate-800/80 text-[11px]" },
            React.createElement(
              "div",
              { className: "flex items-center gap-2 text-slate-400 font-mono truncate" },
              React.createElement("span", { title: "Sessions on current board" }, `${agentSessions.length} sess`),
              React.createElement("span", { className: "text-slate-600" }, "·"),
              React.createElement("span", { className: "text-amber-300/90", title: "Total turns" }, `${totalAgentTurns}t`),
              React.createElement("span", { className: "text-slate-600" }, "·"),
              React.createElement("span", { title: "Activity events in past 24h" }, `${actionsToday}/24h`)
            ),
            React.createElement(
              "span",
              {
                className:
                  "text-[11px] font-semibold shrink-0 " +
                  (isSelected ? "text-indigo-300" : "text-slate-500")
              },
              isSelected ? "✓ Filtered" : "Filter"
            )
          )
        );
      })
    ),

    // Section 2: Sub-Tab Switcher (Sessions | Activity | Memory)
    React.createElement(
      "div",
      { className: "flex items-center gap-2 border-b border-slate-800 pb-3 overflow-x-auto zfk-no-scrollbar" },
      [
        {
          id: "sessions",
          icon: "💬",
          label: "AI Sessions",
          count: boardFilteredSessions.length,
          onClick: () => {
            setAgentsSubTab("sessions");
            loadSessions(selectedBoard);
          }
        },
        {
          id: "activity",
          icon: "⚡",
          label: "Activity",
          count: activityBadgeCount,
          onClick: () => {
            setAgentsSubTab("activity");
            loadActivities({ board: selectedBoard });
          }
        },
        {
          id: "summaries",
          icon: "📊",
          label: "Summaries",
          count: summariesTotal || summaries.length,
          onClick: () => {
            setAgentsSubTab("summaries");
            loadSummaries(selectedBoard);
          }
        },
        {
          id: "memory",
          icon: "🧠",
          label: "Repository Memory",
          count: allMemoryTotal,
          onClick: () => {
            setAgentsSubTab("memory");
            loadMemories(selectedBoard);
          }
        }
      ].map((tab) => {
        const isTabActive = agentsSubTab === tab.id;
        return React.createElement(
          "button",
          {
            key: tab.id,
            type: "button",
            className:
              "px-4 py-2 rounded-xl text-xs font-semibold transition-all cursor-pointer flex items-center gap-2 whitespace-nowrap shrink-0 " +
              (isTabActive
                ? "bg-indigo-600 text-white shadow-sm shadow-indigo-600/30"
                : "bg-slate-900/60 text-slate-400 hover:text-slate-200 hover:bg-slate-800 border border-slate-800/80"),
            onClick: tab.onClick
          },
          tab.icon + " " + tab.label,
          React.createElement(
            "span",
            {
              className:
                "px-2 py-0.5 rounded-full text-[10px] " +
                (isTabActive ? "bg-indigo-700 text-indigo-100" : "bg-slate-800 text-slate-400")
            },
            tab.count
          )
        );
      })
    ),

    // Section 3: Active Sub-Tab Content
    agentsSubTab === "sessions"
      ? React.createElement(SessionsTab, {
          selectedBoard,
          boardFilteredSessions,
          tasks,
          selectedAgent,
          onSelectAgent: onSelectSpecialist,
          sessionsStatusFilter,
          setSessionsStatusFilter,
          sessionsSearchQuery,
          setSessionsSearchQuery,
          stoppingSessionId,
          handleStopTaskSession,
          loadTaskDetails
        })
      : agentsSubTab === "activity"
        ? React.createElement(ActivityTab, {
            selectedBoard,
            activitiesTotal,
            activitiesLoading,
            activityActorFilter,
            setActivityActorFilter,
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
            loadTaskDetails
          })
        : agentsSubTab === "summaries"
          ? React.createElement(SummariesTab, {
              selectedBoard,
              summaries,
              summariesLoading,
              summaryKindFilter,
              setSummaryKindFilter,
              isRunningOverview,
              isRunningAnalytics,
              activeAnalyticsTasks,
              overviewSummaryEnabled,
              sessionAnalyticsEnabled,
              autoCreateGithubIssues,
              onRunOverviewNow: handleRunOverviewSummary,
              onRunAnalyticsNow: handleRunSessionAnalytics,
              onOpenTask: loadTaskDetails,
              onCreateTaskFromFinding: handleCreateTaskFromFinding,
              onRequestFeatureFromFinding: handleRequestFeatureFromFinding
            })
        : React.createElement(MemoryTab, {
            selectedBoard,
            boards,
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
            loadTaskDetails,
            showToast,
            loadBoards
          })
  );
}

import React from "react";
import { BoardSelector } from "./BoardSelector.jsx";
import { formatCompactTokens } from "./OverviewSummaryStrip.jsx";

export function Header(props) {
  const {
    activeView,
    setActiveView,
    hasActiveAgents,
    sessionsList = [],
    agentsList = [],
    loadSessions,
    loadAgents,
    loadMemories,
    boards = [],
    selectedBoard,
    setSelectedBoard,
    handleOpenEditBoard,
    handleOpenEditBoardModal,
    handleOpenNewBoardModal,
    handleOpenCronModal,
    setShowCronModal,
    loadCronJobs,
    cronSchedulerEnabled = true,
    cronJobs = [],
    hasUnsavedSettings = false,
    handleToggleGuide,
    setShowNewTaskModal,
    setNewTaskForm,
    isDispatching,
    handleRunDispatcher,
    handleDispatch,
    setupStatus,
    isTogglingDispatcher,
    handleStartDispatcher,
    handleStopDispatcher,
    loadBoards,
    loadTasksAndStats,
    overviewSummaryEnabled = true,
    latestOverviewSummary = null,
    overviewSummaryExpanded = false,
    onToggleHeaderSummary = null
  } = props;

  const isAgentsActive = activeView === "agents" || activeView === "sessions" || activeView === "activities";
  const agentsHaveActivity =
    hasActiveAgents ||
    sessionsList.some((s) => s.status === "ongoing" || s.is_active) ||
    agentsList.some((a) => a.is_active);

  const handleOpenAgents = () => {
    setActiveView("agents");
  };

  const handleNewTaskClick = () => {
    if (boards.length === 0) {
      if (handleOpenNewBoardModal) handleOpenNewBoardModal();
    } else {
      if (setNewTaskForm) {
        setNewTaskForm((prev) => ({
          ...prev,
          board_slug:
            selectedBoard && selectedBoard !== "all"
              ? selectedBoard
              : (boards.find((b) => b.enabled !== false) || boards[0])?.slug || ""
        }));
      }
      if (setShowNewTaskModal) setShowNewTaskModal(true);
    }
  };

  const navItems = [
    {
      id: "board",
      label: "Board",
      mobileLabel: "Board",
      icon: "📋",
      active: activeView === "board",
      pulse: false,
      onClick: () => setActiveView("board")
    },
    {
      id: "agents",
      label: "Agents",
      mobileLabel: "Agents",
      icon: "🤖",
      active: isAgentsActive,
      pulse: Boolean(agentsHaveActivity),
      onClick: handleOpenAgents
    },
    {
      id: "cron",
      label: "Cron",
      mobileLabel: "Cron",
      icon: "⏰",
      active: activeView === "cron",
      pulse: Boolean(
        cronSchedulerEnabled &&
          cronJobs.some((j) => j.status === "running" || j.last_status === "running")
      ),
      onClick: () => {
        setActiveView("cron");
        if (loadCronJobs) loadCronJobs();
      }
    },
    {
      id: "settings",
      label: "Settings",
      mobileLabel: "Settings",
      icon: "⚙️",
      active: activeView === "settings",
      pulse: false,
      dirty: Boolean(hasUnsavedSettings),
      onClick: () => setActiveView("settings")
    }
  ];

  return React.createElement(
    "header",
    { className: "space-y-2.5 md:space-y-4 pb-3 md:pb-5 border-b border-slate-800/80" },
    React.createElement(
      "div",
      { className: "flex flex-col lg:flex-row lg:items-center justify-between gap-2.5 md:gap-4" },
      // Top Row: Board Selector + Desktop Nav + Mobile Quick "+ New Task"
      React.createElement(
        "div",
        { className: "flex items-center justify-between md:justify-start gap-2 md:gap-4 min-w-0" },
        // Board Selector Dropdown
        React.createElement(BoardSelector, {
          boards,
          selectedBoard,
          onSelectBoard: (val) => {
            setSelectedBoard(val);
          },
          onOpenNewBoard: handleOpenNewBoardModal,
          onOpenEditBoard: handleOpenEditBoard || handleOpenEditBoardModal,
          liveSessions: sessionsList
        }),
        // Mobile Primary CTA (+ New Task) right next to Board Selector
        React.createElement(
          "button",
          {
            type: "button",
            className:
              "md:hidden inline-flex items-center justify-center gap-1.5 px-3 h-9 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-sm transition-all duration-150 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed shrink-0",
            onClick: handleNewTaskClick,
            disabled: boards.length === 0,
            title: boards.length === 0 ? "Create a board first" : "Create New Task"
          },
          "+ New Task"
        ),
        // Desktop Navigation Tabs (md+)
        React.createElement(
          "nav",
          {
            "aria-label": "Primary navigation",
            className: "hidden md:flex items-center bg-slate-900/90 border border-slate-800 rounded-xl p-1 gap-1"
          },
          navItems.map((item) =>
            React.createElement(
              "button",
              {
                key: item.id,
                type: "button",
                "aria-current": item.active ? "page" : undefined,
                className:
                  "flex items-center gap-2 px-3 h-9 rounded-lg text-xs font-semibold transition-all cursor-pointer relative " +
                  (item.active
                    ? "bg-indigo-600 text-white shadow-xs"
                    : "bg-transparent text-slate-300 hover:text-white hover:bg-slate-800/70"),
                onClick: item.onClick
              },
              item.icon + " " + item.label,
              item.pulse &&
                React.createElement("span", {
                  className: "w-2 h-2 rounded-full bg-emerald-400 zfk-pulse-active shrink-0"
                }),
              item.dirty &&
                React.createElement("span", {
                  className: "w-2 h-2 rounded-full bg-amber-400 shrink-0",
                  title: "Unsaved settings changes"
                })
            )
          )
        )
      ),
      // Action Toolbar (single-row horizontal scroll on mobile, wrapped right-aligned on desktop)
      React.createElement(
        "div",
        {
          className:
            "flex items-center gap-2 overflow-x-auto zfk-no-scrollbar md:flex-wrap md:justify-end lg:ml-auto"
        },
        overviewSummaryEnabled &&
          React.createElement(
            "button",
            {
              type: "button",
              className:
                "inline-flex items-center gap-1.5 px-2.5 h-9 rounded-lg text-xs font-semibold border shadow-sm transition-all duration-150 cursor-pointer shrink-0 " +
                (activeView === "board" && overviewSummaryExpanded
                  ? "bg-indigo-600/25 text-indigo-200 border-indigo-500/60"
                  : "bg-slate-900/80 hover:bg-slate-800 text-slate-200 border-slate-700/80 hover:border-slate-600"),
              onClick: () => {
                if (onToggleHeaderSummary) onToggleHeaderSummary();
              },
              title:
                (latestOverviewSummary && latestOverviewSummary.headline) ||
                "Toggle daily overview summary & token stats"
            },
            "📝",
            React.createElement(
              "span",
              { className: "font-mono text-[11px] text-emerald-300" },
              formatCompactTokens(
                (latestOverviewSummary &&
                  latestOverviewSummary.stats &&
                  latestOverviewSummary.stats.tokens &&
                  latestOverviewSummary.stats.tokens.total_tokens) ||
                  0
              )
            ),
            React.createElement(
              "span",
              { className: "text-[10px] text-slate-400 hidden sm:inline" },
              "· " +
                ((latestOverviewSummary &&
                  latestOverviewSummary.stats &&
                  latestOverviewSummary.stats.scans_count) ||
                  0) +
                " scans"
            )
          ),
        selectedBoard &&
          selectedBoard !== "all" &&
          React.createElement(
            "button",
            {
              type: "button",
              className:
                "inline-flex items-center gap-1.5 px-3 h-9 rounded-lg text-xs font-semibold bg-slate-800/80 hover:bg-slate-700/90 text-slate-200 border border-slate-700/80 hover:border-slate-600 shadow-sm transition-all duration-150 cursor-pointer shrink-0",
              onClick: handleOpenEditBoard || handleOpenEditBoardModal,
              title: "Edit board settings and manage board"
            },
            "⚙️ Edit Board"
          ),
        React.createElement(
          "button",
          {
            type: "button",
            "aria-pressed": activeView === "instructions",
            className:
              "inline-flex items-center gap-1.5 px-3 h-9 rounded-lg text-xs font-semibold border shadow-sm transition-all duration-150 cursor-pointer shrink-0 " +
              (activeView === "instructions"
                ? "bg-indigo-600 text-white border-indigo-400"
                : "bg-slate-800/80 hover:bg-slate-700/90 text-slate-200 border-slate-700/80 hover:border-slate-600"),
            onClick: () => {
              if (handleToggleGuide) {
                handleToggleGuide();
              } else {
                setActiveView(activeView === "instructions" ? "board" : "instructions");
              }
            },
            title:
              activeView === "instructions"
                ? "Return to previous view"
                : "Zero Factory Architecture & User Guide"
          },
          "📖 Guide"
        ),
        setupStatus &&
          (handleStartDispatcher || handleStopDispatcher) &&
          React.createElement(
            "button",
            {
              type: "button",
              className:
                "inline-flex items-center gap-1.5 px-3 h-9 rounded-lg text-xs font-semibold border shadow-sm transition-all duration-150 shrink-0 " +
                (setupStatus.dispatcher_running
                  ? setupStatus.dispatcher_in_process
                    ? "bg-emerald-950/70 hover:bg-rose-950/70 text-emerald-200 hover:text-rose-200 border-emerald-700/60 hover:border-rose-700/70 cursor-pointer"
                    : "bg-emerald-950/50 text-emerald-200 border-emerald-800/60 cursor-default"
                  : "bg-slate-800/80 hover:bg-emerald-700/80 text-slate-200 hover:text-white border-slate-700/80 hover:border-emerald-600/80 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"),
              onClick: () => {
                if (setupStatus.dispatcher_running) {
                  if (setupStatus.dispatcher_in_process && handleStopDispatcher) {
                    handleStopDispatcher();
                  }
                } else if (handleStartDispatcher) {
                  handleStartDispatcher();
                }
              },
              disabled:
                Boolean(isTogglingDispatcher) ||
                (!setupStatus.dispatcher_running && !setupStatus.profiles_ready) ||
                (setupStatus.dispatcher_running && !setupStatus.dispatcher_in_process),
              title: setupStatus.dispatcher_running
                ? setupStatus.dispatcher_in_process
                  ? "Background dispatcher loop is running in this server. Click to stop."
                  : "Background dispatcher is running externally via 'hermes zerofactory start'."
                : !setupStatus.profiles_ready
                  ? "Run 'hermes zerofactory setup' first to initialize profiles"
                  : "Start the continuous background dispatcher loop (30s interval)"
            },
            React.createElement("span", {
              className:
                "w-2 h-2 rounded-full " +
                (setupStatus.dispatcher_running ? "bg-emerald-400 animate-pulse" : "bg-slate-500")
            }),
            isTogglingDispatcher
              ? setupStatus.dispatcher_running
                ? "Stopping..."
                : "Starting..."
              : setupStatus.dispatcher_running
                ? setupStatus.dispatcher_in_process
                  ? "Dispatcher: ON"
                  : "Dispatcher: CLI"
                : "Start Dispatcher"
          ),
        React.createElement(
          "button",
          {
            type: "button",
            className:
              "inline-flex items-center gap-1.5 px-3.5 h-9 rounded-lg text-xs font-semibold bg-emerald-700 hover:bg-emerald-600 text-white shadow-sm transition-all duration-150 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed shrink-0" +
              (isDispatching ? " opacity-70 cursor-wait" : ""),
            onClick: handleRunDispatcher || handleDispatch,
            disabled: isDispatching || boards.length === 0,
            title: boards.length === 0 ? "Create a board first" : "Trigger a single Zero Factory Dispatcher Cycle now"
          },
          isDispatching ? React.createElement("span", { className: "zfk-spinning" }, "⏳") : "⚡",
          isDispatching ? "Dispatching..." : "Dispatch"
        ),
        // Desktop "+ New Task" button (mobile uses top-row button)
        React.createElement(
          "button",
          {
            type: "button",
            className:
              "hidden md:inline-flex items-center gap-1.5 px-3.5 h-9 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-sm transition-all duration-150 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed shrink-0",
            onClick: handleNewTaskClick,
            disabled: boards.length === 0,
            title: boards.length === 0 ? "Create a board first" : "Create New Task"
          },
          "+ New Task"
        )
      )
    )
  );
}

export function MobileBottomNav(props) {
  const {
    activeView,
    setActiveView,
    hasActiveAgents,
    sessionsList = [],
    agentsList = [],
    loadSessions,
    loadAgents,
    loadMemories,
    loadCronJobs,
    cronSchedulerEnabled = true,
    cronJobs = [],
    hasUnsavedSettings = false,
    selectedBoard
  } = props;

  const isAgentsActive = activeView === "agents" || activeView === "sessions" || activeView === "activities";
  const agentsHaveActivity =
    hasActiveAgents ||
    sessionsList.some((s) => s.status === "ongoing" || s.is_active) ||
    agentsList.some((a) => a.is_active);

  const navItems = [
    {
      id: "board",
      label: "Board",
      icon: "📋",
      active: activeView === "board",
      pulse: false,
      onClick: () => setActiveView("board")
    },
    {
      id: "agents",
      label: "Agents",
      icon: "🤖",
      active: isAgentsActive,
      pulse: Boolean(agentsHaveActivity),
      onClick: () => setActiveView("agents")
    },
    {
      id: "cron",
      label: "Cron",
      icon: "⏰",
      active: activeView === "cron",
      pulse: Boolean(
        cronSchedulerEnabled &&
          cronJobs.some((j) => j.status === "running" || j.last_status === "running")
      ),
      onClick: () => {
        setActiveView("cron");
        if (loadCronJobs) loadCronJobs();
      }
    },
    {
      id: "settings",
      label: "Settings",
      icon: "⚙️",
      active: activeView === "settings",
      pulse: false,
      dirty: Boolean(hasUnsavedSettings),
      onClick: () => setActiveView("settings")
    }
  ];

  return React.createElement(
    "nav",
    {
      "aria-label": "Mobile navigation",
      className:
        "md:hidden shrink-0 z-30 bg-slate-950/95 backdrop-blur-lg border-t border-slate-800/90 px-2 pt-1.5 zfk-safe-bottom"
    },
    React.createElement(
      "div",
      { className: "grid grid-cols-4 gap-1 max-w-md mx-auto" },
      navItems.map((item) =>
        React.createElement(
          "button",
          {
            key: "mobile-" + item.id,
            type: "button",
            "aria-current": item.active ? "page" : undefined,
            className:
              "relative flex flex-col items-center justify-center gap-0.5 h-12 px-2 py-1 rounded-xl text-[11px] font-semibold transition-colors cursor-pointer " +
              (item.active
                ? "bg-indigo-600/20 text-indigo-200 border border-indigo-500/40"
                : "bg-transparent text-slate-300 hover:text-white"),
            onClick: item.onClick
          },
          React.createElement("span", { className: "text-sm leading-none", "aria-hidden": "true" }, item.icon),
          React.createElement("span", { className: "leading-none truncate" }, item.label),
          item.pulse &&
            React.createElement("span", {
              className: "absolute top-1.5 right-3 w-1.5 h-1.5 rounded-full bg-emerald-400 zfk-pulse-active"
            }),
          item.dirty &&
            React.createElement("span", {
              className: "absolute top-1.5 right-3 w-1.5 h-1.5 rounded-full bg-amber-400",
              title: "Unsaved settings changes"
            })
        )
      )
    )
  );
}

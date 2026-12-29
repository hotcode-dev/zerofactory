import React from "react";
import { timeAgo } from "../utils/formatters.js";

export function CronView(props) {
  const {
    cronJobs = [],
    boards = [],
    cronSchedulerEnabled = true,
    loadingCron = false,
    cronFilterTab = "all",
    setCronFilterTab = () => {},
    cronSearchQuery = "",
    setCronSearchQuery = () => {},
    runningCronId,
    handleTriggerCron,
    handleRunCronJob = handleTriggerCron || (() => {}),
    editingCronId,
    setEditingCronId = () => {},
    cronEditForms = {},
    setCronEditForms = () => {},
    handleSaveCronEdit,
    handleSaveCronJob = handleSaveCronEdit || (() => {}),
    handleToggleCron,
    handleToggleCronJob = handleToggleCron || (() => {}),
    handleToggleScheduler,
    handleToggleCronScheduler = handleToggleScheduler || (() => {}),
    handleResetCronJob = () => {},
    handleCreateCustomCron = null,
    handleDeleteCustomCron = null,
    handleLoadCronRuns = null,
    onOpenGuide = null,
    loadCronJobs = () => {},
    cronSummary = null,
    setCronSummary = () => {},
    isSummarizingCron = false,
    handleSummarizeCron = () => {}
  } = props;

  const DEFAULT_CREATE_FORM = {
    name: "",
    id: "",
    description: "",
    board_slug: "",
    kind: "both",
    schedule_kind: "interval",
    interval_minutes: 60,
    cron_expr: "0 9 * * *",
    script: "",
    prompt: "",
    profile: "zf-orchestrator",
    workdir: "",
    script_timeout_seconds: 120,
    llm_timeout_seconds: 600,
    max_turns: "",
    enabled: true
  };

  const [showCreateModal, setShowCreateModal] = React.useState(false);
  const [createForm, setCreateForm] = React.useState(DEFAULT_CREATE_FORM);
  const [creatingCron, setCreatingCron] = React.useState(false);
  const [createError, setCreateError] = React.useState("");
  const [logsOpenJobId, setLogsOpenJobId] = React.useState(null);
  const [logsLoading, setLogsLoading] = React.useState(false);
  const [logsDataByJob, setLogsDataByJob] = React.useState({});

  const openCreateModal = () => {
    setCreateForm({ ...DEFAULT_CREATE_FORM });
    setCreateError("");
    setShowCreateModal(true);
  };

  const submitCreateCustomCron = async (e) => {
    if (e && e.preventDefault) e.preventDefault();
    if (!handleCreateCustomCron) return;
    const name = (createForm.name || "").trim();
    if (!name) {
      setCreateError("Name is required.");
      return;
    }
    if ((createForm.kind === "script" || createForm.kind === "both") && !(createForm.script || "").trim()) {
      setCreateError("Script command is required for Script and Script-Gated LLM modes.");
      return;
    }
    if ((createForm.kind === "llm" || createForm.kind === "both") && !(createForm.prompt || "").trim()) {
      setCreateError("LLM prompt is required for LLM and Script-Gated LLM modes.");
      return;
    }
    if (createForm.schedule_kind === "cron" && !(createForm.cron_expr || "").trim()) {
      setCreateError("5-field cron expression is required.");
      return;
    }
    setCreatingCron(true);
    setCreateError("");
    try {
      const payload = {
        id: (createForm.id || "").trim() || null,
        name,
        description: (createForm.description || "").trim(),
        board_slug: (createForm.board_slug || "").trim() || null,
        kind: createForm.kind,
        schedule_kind: createForm.schedule_kind,
        interval_minutes: createForm.schedule_kind === "interval" ? Math.max(1, parseInt(createForm.interval_minutes, 10) || 60) : null,
        cron_expr: createForm.schedule_kind === "cron" ? (createForm.cron_expr || "").trim() : null,
        script: createForm.script || "",
        prompt: createForm.prompt || "",
        profile: createForm.profile || "zf-orchestrator",
        workdir: (createForm.workdir || "").trim(),
        script_timeout_seconds: Math.max(5, Math.min(1800, parseInt(createForm.script_timeout_seconds, 10) || 120)),
        llm_timeout_seconds: Math.max(30, Math.min(3600, parseInt(createForm.llm_timeout_seconds, 10) || 600)),
        max_turns: createForm.max_turns !== "" && createForm.max_turns !== null ? parseInt(createForm.max_turns, 10) : null,
        enabled: Boolean(createForm.enabled),
        created_by: "user"
      };
      const res = await handleCreateCustomCron(payload);
      if (res && res.ok) {
        setShowCreateModal(false);
        setCreateForm({ ...DEFAULT_CREATE_FORM });
      } else {
        setCreateError((res && res.error) || "Failed to create custom cron.");
      }
    } finally {
      setCreatingCron(false);
    }
  };

  const toggleLogsDrawer = async (jobId) => {
    if (logsOpenJobId === jobId) {
      setLogsOpenJobId(null);
      return;
    }
    setLogsOpenJobId(jobId);
    if (!handleLoadCronRuns) return;
    setLogsLoading(true);
    try {
      const data = await handleLoadCronRuns(jobId);
      setLogsDataByJob((prev) => ({ ...prev, [jobId]: data }));
    } finally {
      setLogsLoading(false);
    }
  };

  const refreshLogsDrawer = async (jobId) => {
    if (!handleLoadCronRuns) return;
    setLogsLoading(true);
    try {
      const data = await handleLoadCronRuns(jobId);
      setLogsDataByJob((prev) => ({ ...prev, [jobId]: data }));
    } finally {
      setLogsLoading(false);
    }
  };

  const getJobCategory = (job) => {
    if (job && job.category) return job.category;
    const jid = (job && job.id) || "";
    if ((job && job.is_custom) || jid.startsWith("custom-")) return "custom";
    if (jid.startsWith("zero-factory-po-ideation-")) return "po_ideation";
    if (jid.startsWith("zero-factory-improvement-scanner-")) return "scanner";
    if (jid.startsWith("zero-factory-openwiki-update-")) return "openwiki";
    if (jid.startsWith("zero-factory-memory-reflect-")) return "memory";
    if (jid.startsWith("zero-factory-session-analytics-")) return "session_analytics";
    return "core";
  };

  const getCustomKindLabel = (kind) => {
    if (kind === "both") return "Script + LLM";
    if (kind === "llm") return "LLM";
    return "Script";
  };

  const categoryToTab = (cat) => (cat === "scanner" ? "scanners" : cat);

  const getBoardSlug = (job, cat) =>
    (job && job.board_slug) ||
    (cat === "scanner"
      ? job.id.replace("zero-factory-improvement-scanner-", "")
      : cat === "po_ideation"
        ? job.id.replace("zero-factory-po-ideation-", "")
        : cat === "openwiki"
          ? job.id.replace("zero-factory-openwiki-update-", "")
          : cat === "memory"
            ? job.id.replace("zero-factory-memory-reflect-", "")
            : cat === "session_analytics"
              ? job.id.replace("zero-factory-session-analytics-", "")
              : null);

  const formatLocalTimestamp = (val) => {
    if (!val) return null;
    const d = typeof val === "number" ? new Date(val > 1e12 ? val : val * 1000) : new Date(val);
    if (Number.isNaN(d.getTime())) return null;
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  };

  const getStatusPill = (job, cat) => {
    const poStatusMap = {
      filed: { label: "💡 Filed", cls: "bg-emerald-950/60 text-emerald-300 border-emerald-800/60" },
      no_proposal: { label: "✓ No Proposal", cls: "bg-sky-950/60 text-sky-300 border-sky-800/60" },
      timed_out: { label: "⏱ Timed Out", cls: "bg-rose-950/60 text-rose-300 border-rose-800/60" },
      failed: { label: "✕ Failed", cls: "bg-rose-950/60 text-rose-300 border-rose-800/60" }
    };
    const scannerStatusMap = {
      filed: { label: "✓ Filed", cls: "bg-emerald-950/60 text-emerald-300 border-emerald-800/60" },
      no_finding: { label: "✓ No Finding", cls: "bg-sky-950/60 text-sky-300 border-sky-800/60" },
      timed_out: { label: "⏱ Timed Out", cls: "bg-rose-950/60 text-rose-300 border-rose-800/60" },
      failed: { label: "✕ Failed", cls: "bg-rose-950/60 text-rose-300 border-rose-800/60" }
    };
    const openwikiStatusMap = {
      synced: { label: "✓ Synced", cls: "bg-emerald-950/60 text-emerald-300 border-emerald-800/60" },
      queued: { label: "📋 Queued", cls: "bg-sky-950/60 text-sky-300 border-sky-800/60" },
      running: { label: "⚡ Running", cls: "bg-indigo-950/60 text-indigo-300 border-indigo-800/60" },
      failed: { label: "✕ Blocked", cls: "bg-rose-950/60 text-rose-300 border-rose-800/60" }
    };
    const analyticsStatusMap = {
      ok: { label: "✓ Analyzed", cls: "bg-emerald-950/60 text-emerald-300 border-emerald-800/60" },
      queued: { label: "📋 Queued", cls: "bg-sky-950/60 text-sky-300 border-sky-800/60" },
      running: { label: "⚡ Analyzing", cls: "bg-indigo-950/60 text-indigo-300 border-indigo-800/60" },
      failed: { label: "✕ Failed", cls: "bg-rose-950/60 text-rose-300 border-rose-800/60" }
    };
    if (!job.enabled) return { label: "⏸ Paused", cls: "bg-amber-950/60 text-amber-300 border-amber-800/60" };
    if (job.last_status === "running") return { label: "⚡ Running", cls: "bg-indigo-950/60 text-indigo-300 border-indigo-800/60" };
    if (cat === "po_ideation" && poStatusMap[job.last_status]) return poStatusMap[job.last_status];
    if (cat === "scanner" && scannerStatusMap[job.last_status]) return scannerStatusMap[job.last_status];
    if (cat === "openwiki" && openwikiStatusMap[job.last_status]) return openwikiStatusMap[job.last_status];
    if (cat === "session_analytics" && analyticsStatusMap[job.last_status]) return analyticsStatusMap[job.last_status];
    if (job.last_status === "ok") return { label: "✓ OK", cls: "bg-emerald-950/60 text-emerald-300 border-emerald-800/60" };
    if (job.last_status === "skipped") return { label: "⏭ Skipped", cls: "bg-sky-950/60 text-sky-300 border-sky-800/60" };
    if (job.last_status === "timed_out") return { label: "⏱ Timed Out", cls: "bg-rose-950/60 text-rose-300 border-rose-800/60" };
    if (job.last_status === "error" || job.last_status === "failed") return { label: "✕ Failed", cls: "bg-rose-950/60 text-rose-300 border-rose-800/60" };
    return { label: "⏳ Scheduled", cls: "bg-slate-950 text-slate-300 border-slate-800" };
  };

  const watchdogJob = (cronJobs || []).find((j) => j.id === "zero-factory-task-queue-check");
  const watchdogLastMs = watchdogJob && watchdogJob.last_run_at
    ? (typeof watchdogJob.last_run_at === "number"
        ? (watchdogJob.last_run_at > 1e12 ? watchdogJob.last_run_at : watchdogJob.last_run_at * 1000)
        : new Date(watchdogJob.last_run_at).getTime())
    : 0;
  const isWatchdogStale = Boolean(
    !loadingCron &&
    cronSchedulerEnabled &&
    watchdogJob &&
    watchdogJob.enabled &&
    (!watchdogLastMs || Number.isNaN(watchdogLastMs) || (Date.now() - watchdogLastMs) > 120000)
  );

  const filteredCronJobs = React.useMemo(() => {
    return (cronJobs || []).filter((job) => {
      const cat = getJobCategory(job);
      if (cronFilterTab === "core" && cat !== "core") return false;
      if (cronFilterTab === "scanners" && cat !== "scanner") return false;
      if (cronFilterTab === "po_ideation" && cat !== "po_ideation") return false;
      if (cronFilterTab === "openwiki" && cat !== "openwiki") return false;
      if (cronFilterTab === "memory" && cat !== "memory") return false;
      if (cronFilterTab === "session_analytics" && cat !== "session_analytics") return false;
      if (cronFilterTab === "custom" && cat !== "custom") return false;
      if (cronSearchQuery && cronSearchQuery.trim()) {
        const q = cronSearchQuery.toLowerCase().trim();
        const matchesName = (job.name || "").toLowerCase().includes(q);
        const matchesId = (job.id || "").toLowerCase().includes(q);
        const matchesWorkdir = (job.workdir || "").toLowerCase().includes(q);
        const matchesBoard = (job.board_slug || "").toLowerCase().includes(q);
        const matchesKind = (job.kind || "").toLowerCase().includes(q);
        return Boolean(matchesName || matchesId || matchesWorkdir || matchesBoard || matchesKind);
      }
      return true;
    });
  }, [cronJobs, cronFilterTab, cronSearchQuery]);

  return React.createElement(
    "section",
    {
      className:
        "bg-slate-900/60 border border-slate-800/80 rounded-2xl overflow-hidden shadow-xl flex flex-col"
    },
    // Page Header
    React.createElement(
      "div",
      {
        className:
          "px-4 sm:px-6 py-4 bg-slate-900/90 border-b border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
      },
      React.createElement(
        "div",
        { className: "flex items-center gap-3 min-w-0" },
        React.createElement(
          "div",
          {
            className:
              "w-9 h-9 rounded-xl bg-gradient-to-br from-amber-500 to-indigo-600 flex items-center justify-center text-base shadow-md shrink-0"
          },
          "⏰"
        ),
        React.createElement(
          "div",
          { className: "min-w-0" },
          React.createElement(
            "h2",
            { className: "text-sm sm:text-base font-bold text-white tracking-tight m-0" },
            "Zero Factory Cron Automation"
          ),
          React.createElement(
            "p",
            { className: "text-[11px] sm:text-xs text-slate-400 m-0 mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5" },
            React.createElement("span", null, "Manage periodic health checks, scanners, PO ideation, OpenWiki, analytics, and custom crons."),
            onOpenGuide && React.createElement(
              "button",
              {
                type: "button",
                onClick: onOpenGuide,
                className: "text-indigo-300 hover:text-indigo-200 underline underline-offset-2 font-medium cursor-pointer bg-transparent border-0 p-0 text-[11px] sm:text-xs",
                title: "Open Guide -> Scheduled Automation to learn how each cron works"
              },
              "How each cron works →"
            )
          )
        )
      ),
      React.createElement(
        "div",
        { className: "flex items-center flex-wrap gap-2 shrink-0 self-end sm:self-auto" },
        handleCreateCustomCron && React.createElement(
          "button",
          {
            type: "button",
            className:
              "inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1.5 rounded-lg text-xs font-semibold bg-emerald-600/90 hover:bg-emerald-600 text-white border border-emerald-500/40 transition-colors cursor-pointer whitespace-nowrap",
            onClick: openCreateModal,
            title: "Create a custom cron job (script, LLM, or script-gated LLM)"
          },
          "+ New Custom Cron"
        ),
        onOpenGuide && React.createElement(
          "button",
          {
            type: "button",
            className:
              "inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-800/90 hover:bg-slate-700 text-indigo-200 border border-indigo-500/40 transition-colors cursor-pointer whitespace-nowrap",
            onClick: onOpenGuide,
            title: "Open the Scheduled Automation guide explaining how each cron works"
          },
          "📖 Scheduled Automation"
        ),
        React.createElement(
          "button",
          {
            type: "button",
            disabled: isSummarizingCron || loadingCron,
            className:
              "inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600/90 hover:bg-indigo-600 text-white border border-indigo-500/40 transition-colors cursor-pointer whitespace-nowrap disabled:opacity-50",
            onClick: handleSummarizeCron,
            title: "Run an on-demand AI summary of all cron statuses and wake-gates"
          },
          isSummarizingCron ? React.createElement("span", { className: "zfk-spinning inline-block" }, "⏳") : "✨",
          isSummarizingCron ? " Summarizing..." : " AI Summary"
        ),
        React.createElement(
          "button",
          {
            type: "button",
            className:
              "inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition-colors cursor-pointer whitespace-nowrap",
            onClick: loadCronJobs,
            title: "Refresh cron job statuses"
          },
          "↻ Refresh"
        )
      )
    ),
    // Master Scheduler Engine Control Banner
    React.createElement(
      "div",
      { className: "px-4 sm:px-6 py-3 sm:py-3.5 bg-slate-950/70 border-b border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-3 shrink-0" },
      React.createElement(
        "div",
        { className: "flex items-center gap-3" },
        React.createElement(
          "div",
          { className: "w-8 h-8 rounded-lg flex items-center justify-center text-sm font-bold " + (cronSchedulerEnabled ? "bg-emerald-500/10 text-emerald-400 border border-emerald-500/30" : "bg-rose-500/10 text-rose-400 border border-rose-500/30") },
          cronSchedulerEnabled ? "⚡" : "⏸"
        ),
        React.createElement(
          "div",
          null,
          React.createElement(
            "div",
            { className: "flex items-center gap-2" },
            React.createElement("span", { className: "text-xs font-bold text-white tracking-wide" }, "Periodic Cron Scheduler Engine"),
            React.createElement("span", { className: "px-2 py-0.5 rounded-full text-[10px] font-bold " + (cronSchedulerEnabled ? "bg-emerald-950 text-emerald-300 border border-emerald-800/60" : "bg-rose-950 text-rose-300 border border-rose-800/60") }, cronSchedulerEnabled ? "Running (30s Ticks)" : "Disabled / Paused")
          ),
          React.createElement("p", { className: "text-[11px] text-slate-400 m-0 mt-0.5" },
            cronSchedulerEnabled
              ? "Background daemon actively ticks due jobs and spawns idle improvement scanners."
              : "Master cron scheduler is disabled. All background ticking and autonomous scans are halted."
          )
        )
      ),
      React.createElement(
        "div",
        { className: "flex items-center gap-2.5 shrink-0 self-end sm:self-auto" },
        React.createElement("span", { className: "text-xs font-semibold " + (cronSchedulerEnabled ? "text-emerald-400" : "text-slate-500") }, cronSchedulerEnabled ? "Active" : "Disabled"),
        React.createElement(
          "button",
          {
            type: "button",
            role: "switch",
            "aria-checked": cronSchedulerEnabled,
            onClick: () => handleToggleCronScheduler(cronSchedulerEnabled),
            className: "relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none " + (cronSchedulerEnabled ? "bg-emerald-600" : "bg-slate-700")
          },
          React.createElement("span", {
            className: "pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow-md ring-0 transition duration-200 ease-in-out " + (cronSchedulerEnabled ? "translate-x-4" : "translate-x-0")
          })
        )
      )
    ),
    // Stale Gateway Warning Banner
    isWatchdogStale && React.createElement(
      "div",
      { className: "px-4 sm:px-6 py-2.5 bg-amber-950/40 border-b border-amber-800/60 flex items-center justify-between gap-2 text-xs text-amber-200 shrink-0" },
      React.createElement(
        "span",
        null,
        "⚠️ Task queue watchdog has not recorded a tick in over 2 minutes — run ",
        React.createElement("code", { className: "px-1.5 py-0.5 rounded bg-amber-950/80 border border-amber-800/60 font-mono text-[11px] text-amber-100" }, "hermes gateway restart"),
        " if you updated plugin code."
      )
    ),
    // Filter Tabs & Search Bar
    React.createElement(
      "div",
      { className: "px-4 sm:px-6 py-3 border-b border-slate-800/80 bg-slate-950/40 flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-2.5 sm:gap-3 shrink-0" },
      React.createElement(
        "div",
        { className: "flex items-center gap-1.5 bg-slate-900 p-1 rounded-lg border border-slate-800 text-xs overflow-x-auto zfk-scrollbar" },
        React.createElement(
          "button",
          {
            className: "px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer whitespace-nowrap shrink-0 " + (cronFilterTab === "all" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-400 hover:text-slate-200"),
            onClick: () => setCronFilterTab("all")
          },
          "Overview (" + cronJobs.length + ")"
        ),
        React.createElement(
          "button",
          {
            className: "px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer whitespace-nowrap shrink-0 " + (cronFilterTab === "core" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-400 hover:text-slate-200"),
            onClick: () => setCronFilterTab("core")
          },
          "Core (" + cronJobs.filter(j => getJobCategory(j) === "core").length + ")"
        ),
        React.createElement(
          "button",
          {
            className: "px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer whitespace-nowrap shrink-0 " + (cronFilterTab === "scanners" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-400 hover:text-slate-200"),
            onClick: () => setCronFilterTab("scanners")
          },
          "Scanners (" + cronJobs.filter(j => getJobCategory(j) === "scanner").length + ")"
        ),
        React.createElement(
          "button",
          {
            className: "px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer whitespace-nowrap shrink-0 " + (cronFilterTab === "po_ideation" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-400 hover:text-slate-200"),
            onClick: () => setCronFilterTab("po_ideation")
          },
          "PO Ideation (" + cronJobs.filter(j => getJobCategory(j) === "po_ideation").length + ")"
        ),
        React.createElement(
          "button",
          {
            className: "px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer whitespace-nowrap shrink-0 " + (cronFilterTab === "openwiki" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-400 hover:text-slate-200"),
            onClick: () => setCronFilterTab("openwiki")
          },
          "OpenWiki (" + cronJobs.filter(j => getJobCategory(j) === "openwiki").length + ")"
        ),
        React.createElement(
          "button",
          {
            className: "px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer whitespace-nowrap shrink-0 " + (cronFilterTab === "memory" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-400 hover:text-slate-200"),
            onClick: () => setCronFilterTab("memory")
          },
          "Memory (" + cronJobs.filter(j => getJobCategory(j) === "memory").length + ")"
        ),
        React.createElement(
          "button",
          {
            className: "px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer whitespace-nowrap shrink-0 " + (cronFilterTab === "session_analytics" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-400 hover:text-slate-200"),
            onClick: () => setCronFilterTab("session_analytics")
          },
          "Analytics (" + cronJobs.filter(j => getJobCategory(j) === "session_analytics").length + ")"
        ),
        React.createElement(
          "button",
          {
            className: "px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer whitespace-nowrap shrink-0 " + (cronFilterTab === "custom" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-400 hover:text-slate-200"),
            onClick: () => setCronFilterTab("custom")
          },
          "Custom (" + cronJobs.filter(j => getJobCategory(j) === "custom").length + ")"
        )
      ),
      React.createElement(
        "input",
        {
          className: "w-full sm:w-64 bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500 transition-colors",
          placeholder: "Search jobs by name or ID...",
          value: cronSearchQuery,
          onChange: (e) => setCronSearchQuery(e.target.value)
        }
      )
    ),
    // Job Overview Table / Category Cards Body
    React.createElement(
      "div",
      { className: "p-4 sm:p-6 space-y-4 bg-slate-950/20" },
                cronSummary && cronSummary.summary && React.createElement(
                  "div",
                  { className: "rounded-xl bg-indigo-950/30 border border-indigo-800/60 p-4 space-y-2" },
                  React.createElement(
                    "div",
                    { className: "flex items-center justify-between gap-2" },
                    React.createElement(
                      "div",
                      { className: "flex items-center gap-2 text-xs font-semibold text-indigo-200" },
                      React.createElement("span", null, "✨ AI Cron Summary"),
                      cronSummary.model && React.createElement("span", { className: "px-1.5 py-0.5 rounded bg-slate-900/80 border border-slate-700/80 font-mono text-[10px] text-slate-400" }, cronSummary.model)
                    ),
                    React.createElement(
                      "button",
                      {
                        type: "button",
                        className: "text-xs text-slate-400 hover:text-white px-1.5 py-0.5 rounded cursor-pointer",
                        onClick: () => setCronSummary(null),
                        title: "Dismiss summary"
                      },
                      "✕"
                    )
                  ),
                  React.createElement(
                    "div",
                    { className: "text-xs text-slate-200 whitespace-pre-wrap leading-relaxed" },
                    cronSummary.summary
                  )
                ),
                loadingCron && React.createElement("div", { className: "text-center py-12 text-slate-400 text-xs" }, React.createElement("span", { className: "zfk-spinning inline-block mr-2" }, "⏳"), "Loading cron schedules..."),
                !loadingCron && filteredCronJobs.length === 0 && (
                  cronFilterTab === "custom"
                    ? React.createElement(
                        "div",
                        { className: "text-center py-10 px-4 rounded-xl border border-dashed border-slate-700/80 bg-slate-900/50 space-y-3" },
                        React.createElement("div", { className: "text-2xl" }, "⚙️"),
                        React.createElement("div", { className: "text-sm font-semibold text-slate-200" }, "No custom crons configured yet"),
                        React.createElement(
                          "p",
                          { className: "text-xs text-slate-400 max-w-lg mx-auto m-0 leading-relaxed" },
                          "Add per-board or global scheduled automation running deterministic scripts (0 tokens), LLM passes, or script-gated LLM pipelines — via UI or ",
                          React.createElement("code", { className: "px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 text-emerald-300 font-mono text-[11px]" }, "hermes zerofactory cron create"),
                          "."
                        ),
                        React.createElement(
                          "div",
                          { className: "flex items-center justify-center gap-2 pt-1 flex-wrap" },
                          handleCreateCustomCron && React.createElement(
                            "button",
                            {
                              type: "button",
                              onClick: openCreateModal,
                              className: "px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white cursor-pointer transition-colors"
                            },
                            "+ New Custom Cron"
                          ),
                          onOpenGuide && React.createElement(
                            "button",
                            {
                              type: "button",
                              onClick: onOpenGuide,
                              className: "px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-indigo-200 border border-slate-700 cursor-pointer transition-colors"
                            },
                            "📖 Scheduled Automation Guide"
                          )
                        )
                      )
                    : React.createElement("div", { className: "text-center py-12 text-slate-500 text-xs" }, "No cron jobs match the selected filter.")
                ),
                !loadingCron && filteredCronJobs.length > 0 && cronFilterTab === "all" && React.createElement(
                  "div",
                  { className: "overflow-x-auto rounded-xl border border-slate-800/80 bg-slate-900/70" },
                  React.createElement(
                    "table",
                    { className: "w-full text-left border-collapse text-xs" },
                    React.createElement(
                      "thead",
                      null,
                      React.createElement(
                        "tr",
                        { className: "border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400 bg-slate-950/60" },
                        React.createElement("th", { className: "py-2.5 px-3 font-semibold" }, "Job"),
                        React.createElement("th", { className: "py-2.5 px-3 font-semibold" }, "Board"),
                        React.createElement("th", { className: "py-2.5 px-3 font-semibold" }, "Status / Last Run"),
                        React.createElement("th", { className: "py-2.5 px-3 font-semibold" }, "Wake-Gate"),
                        React.createElement("th", { className: "py-2.5 px-3 font-semibold text-right" }, "Action")
                      )
                    ),
                    React.createElement(
                      "tbody",
                      { className: "divide-y divide-slate-800/70" },
                      filteredCronJobs.map((job) => {
                        const cat = getJobCategory(job);
                        const boardSlug = getBoardSlug(job, cat);
                        const statusPill = getStatusPill(job, cat);
                        const localTs = formatLocalTimestamp(job.last_run_at);
                        const isRunning = runningCronId === job.id;
                        const wakeText = job.suppression_reason
                          ? job.suppression_reason
                          : job.last_error
                            ? job.last_error
                            : (job.enabled && job.last_status !== "running")
                              ? "due"
                              : "—";
                        const wakeCls = job.last_error && !job.suppression_reason
                          ? "text-rose-300"
                          : job.suppression_reason
                            ? "text-amber-300"
                            : wakeText === "due"
                              ? "text-emerald-300"
                              : "text-slate-500";
                        return React.createElement(
                          "tr",
                          {
                            key: job.id,
                            className: "hover:bg-slate-800/40 transition-colors cursor-pointer " + (job.enabled ? "" : "opacity-70"),
                            onClick: () => setCronFilterTab(categoryToTab(cat))
                          },
                          React.createElement(
                            "td",
                            { className: "py-2.5 px-3 font-medium text-slate-100 whitespace-nowrap" },
                            React.createElement(
                              "span",
                              {
                                className: "inline-block px-1.5 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider mr-2 " +
                                  (cat === "po_ideation"
                                    ? "bg-fuchsia-950/80 text-fuchsia-300 border border-fuchsia-800/60"
                                    : cat === "scanner"
                                      ? "bg-purple-950/80 text-purple-300 border border-purple-800/60"
                                      : cat === "openwiki"
                                        ? "bg-sky-950/80 text-sky-300 border border-sky-800/60"
                                        : cat === "memory"
                                          ? "bg-emerald-950/80 text-emerald-300 border border-emerald-800/60"
                                        : cat === "session_analytics"
                                          ? "bg-cyan-950/80 text-cyan-300 border border-cyan-800/60"
                                          : cat === "custom"
                                            ? "bg-amber-950/80 text-amber-300 border border-amber-800/60"
                                            : "bg-indigo-950/80 text-indigo-300 border border-indigo-800/60")
                              },
                              cat === "po_ideation" ? "PO" : cat === "scanner" ? "Scanner" : cat === "openwiki" ? "OpenWiki" : cat === "memory" ? "Memory" : cat === "session_analytics" ? "Analytics" : cat === "custom" ? ("Custom: " + getCustomKindLabel(job.kind)) : "Core"
                            ),
                            job.name
                          ),
                          React.createElement(
                            "td",
                            { className: "py-2.5 px-3 font-mono text-[11px] text-amber-300/90 whitespace-nowrap" },
                            boardSlug || (cat === "custom" ? "global" : "—")
                          ),
                          React.createElement(
                            "td",
                            { className: "py-2.5 px-3 whitespace-nowrap" },
                            React.createElement("span", { className: "px-2 py-0.5 rounded-md text-[11px] font-medium border " + statusPill.cls }, statusPill.label),
                            localTs && React.createElement("span", { className: "ml-2 font-mono text-[11px] text-slate-400" }, localTs)
                          ),
                          React.createElement(
                            "td",
                            { className: "py-2.5 px-3 font-mono text-[11px] max-w-xs truncate " + wakeCls, title: wakeText },
                            wakeText
                          ),
                          React.createElement(
                            "td",
                            { className: "py-2.5 px-3 text-right whitespace-nowrap", onClick: (e) => e.stopPropagation() },
                            React.createElement(
                              "button",
                              {
                                type: "button",
                                disabled: isRunning,
                                onClick: () => handleRunCronJob(job.id),
                                className: "inline-flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-semibold bg-emerald-600/90 hover:bg-emerald-600 text-white transition-colors cursor-pointer disabled:opacity-50",
                                title: "Run this job immediately"
                              },
                              isRunning ? "⏳" : "▶ Run"
                            )
                          )
                        );
                      })
                    )
                  )
                ),
                !loadingCron && cronFilterTab !== "all" && filteredCronJobs.map(job => {
                  const isEditing = editingCronId === job.id;
                  const form = cronEditForms[job.id] || {};
                  const cat = getJobCategory(job);
                  const isScanner = cat === "scanner";
                  const isPoIdeation = cat === "po_ideation";
                  const isOpenWiki = cat === "openwiki";
                  const isMemory = cat === "memory";
                  const isAnalytics = cat === "session_analytics";
                  const isCustom = cat === "custom";
                  const boardSlug = getBoardSlug(job, cat);
                  const isRunning = runningCronId === job.id;
                  const statusPill = getStatusPill(job, cat);
                  const isLogsOpen = logsOpenJobId === job.id;
                  const logsData = logsDataByJob[job.id] || null;

                  return React.createElement(
                    "div",
                    {
                      key: job.id,
                      className: "bg-slate-900/90 border " + (job.enabled ? "border-slate-700/80 shadow-sm" : "border-slate-800/50 opacity-75") + " rounded-xl p-4 transition-all duration-150"
                    },
                    // Card Header Row
                    React.createElement(
                      "div",
                      { className: "flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-slate-800/80" },
                      React.createElement(
                        "div",
                        { className: "flex items-start gap-2.5" },
                        React.createElement(
                          "span",
                          {
                            className: "px-2 py-0.5 rounded-md text-[10px] font-bold uppercase tracking-wider shrink-0 mt-0.5 " +
                              (isPoIdeation
                                ? "bg-fuchsia-950/80 text-fuchsia-300 border border-fuchsia-800/60"
                                : isScanner
                                  ? "bg-purple-950/80 text-purple-300 border border-purple-800/60"
                                  : isOpenWiki
                                    ? "bg-sky-950/80 text-sky-300 border border-sky-800/60"
                                    : isMemory
                                      ? "bg-emerald-950/80 text-emerald-300 border border-emerald-800/60"
                                      : isAnalytics
                                        ? "bg-cyan-950/80 text-cyan-300 border border-cyan-800/60"
                                        : isCustom
                                          ? "bg-amber-950/80 text-amber-300 border border-amber-800/60"
                                          : "bg-indigo-950/80 text-indigo-300 border border-indigo-800/60")
                          },
                          isPoIdeation ? "PO Ideation" : isScanner ? "Scanner" : isOpenWiki ? "OpenWiki" : isMemory ? "Memory" : isAnalytics ? "Analytics" : isCustom ? ("Custom • " + getCustomKindLabel(job.kind)) : "Core"
                        ),
                        React.createElement(
                          "div",
                          null,
                          React.createElement("h3", { className: "text-sm font-semibold text-white m-0" }, job.name),
                          (isPoIdeation || isScanner) && React.createElement(
                            "p",
                            { className: "text-[11px] text-slate-400 m-0 mt-0.5" },
                            isPoIdeation
                              ? "PO Ideation (Big Features -> Human: triage)"
                              : "Improvement Scanner (Tech Debt -> Todo)"
                          ),
                          isCustom && job.description && React.createElement(
                            "p",
                            { className: "text-[11px] text-slate-400 m-0 mt-0.5" },
                            job.description
                          ),
                          React.createElement(
                            "div",
                            { className: "flex flex-wrap items-center gap-2 mt-1 text-[11px] text-slate-400" },
                            React.createElement("span", { className: "text-[10px] text-slate-400 bg-slate-950/80 px-1.5 py-0.5 rounded border border-slate-800 font-mono" }, job.id),
                            boardSlug
                              ? React.createElement("span", { className: "text-amber-400/90 font-medium" }, "Board: " + boardSlug)
                              : (isCustom && React.createElement("span", { className: "text-indigo-300/90 font-medium" }, "Scope: Global")),
                            isCustom && job.kind !== "script" && job.profile && React.createElement("span", { className: "text-[10px] px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 text-emerald-300 font-mono" }, job.profile),
                            isCustom && job.created_by && React.createElement(
                              "span",
                              {
                                className: "text-[10px] px-1.5 py-0.5 rounded border font-mono " +
                                  (job.created_by === "session_analytics"
                                    ? "bg-cyan-950/70 text-cyan-300 border-cyan-800/60"
                                    : "bg-slate-950 text-slate-400 border-slate-800")
                              },
                              (job.created_by === "session_analytics" ? "🤖 " : "by ") + job.created_by
                            ),
                            job.workdir && React.createElement("span", { className: "truncate max-w-xs text-slate-400 font-mono text-[10px]" }, "📁 " + job.workdir)
                          )
                        )
                      ),
                      // Toggle Active / Paused switch
                      React.createElement(
                        "div",
                        { className: "flex items-center gap-2.5 shrink-0 self-end sm:self-auto" },
                        React.createElement("span", { className: "text-xs font-semibold " + (job.enabled ? "text-emerald-400" : "text-slate-500") }, job.enabled ? "Active" : "Paused"),
                        React.createElement(
                          "button",
                          {
                            type: "button",
                            role: "switch",
                            "aria-checked": job.enabled,
                            onClick: () => handleToggleCronJob(job.id, job.enabled),
                            className: "relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none " + (job.enabled ? "bg-emerald-600" : "bg-slate-700")
                          },
                          React.createElement("span", {
                            className: "pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow-md ring-0 transition duration-200 ease-in-out " + (job.enabled ? "translate-x-4" : "translate-x-0")
                          })
                        )
                      )
                    ),
                    // Metadata / Runtime Status Row
                    React.createElement(
                      "div",
                      { className: "flex flex-wrap items-center justify-between gap-2 pt-3 text-xs" },
                      React.createElement(
                        "div",
                        { className: "flex flex-wrap items-center gap-2" },
                        // Schedule badge
                        React.createElement(
                          "span",
                          { className: "px-2 py-0.5 rounded-md bg-slate-950 border border-slate-800 font-mono text-[11px] text-indigo-300 font-medium" },
                          "⏱️ " + (
                            isPoIdeation
                              ? (job.schedule_display || ("every " + (job.po_ideation_interval_hours || 24) + "h"))
                              : (isScanner && (job.scan_on_idle || job.schedule_display === "every 10080m" || (job.schedule && job.schedule.minutes === 10080)))
                                ? "on idle"
                                : (job.schedule_display || "on idle")
                          )
                        ),
                        // Status pill
                        React.createElement(
                          "span",
                          {
                            className: "px-2 py-0.5 rounded-md text-[11px] font-medium border " + statusPill.cls
                          },
                          statusPill.label
                        ),
                        // Last Run
                        job.last_run_at && React.createElement("span", { className: "text-slate-400 text-[11px]" }, "Last: " + timeAgo(typeof job.last_run_at === "number" ? (job.last_run_at > 1e12 ? job.last_run_at / 1000 : job.last_run_at) : new Date(job.last_run_at).getTime() / 1000)),
                        // Customized badge
                        job.custom_config && React.createElement("span", { className: "px-1.5 py-0.5 rounded text-[10px] font-semibold bg-sky-950 text-sky-300 border border-sky-800/60" }, "Customized")
                      ),
                      // Action Buttons
                      React.createElement(
                        "div",
                        { className: "flex items-center gap-2 shrink-0 ml-auto" },
                        React.createElement(
                          "button",
                          {
                            className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold bg-emerald-600/90 hover:bg-emerald-600 text-white shadow-xs transition-colors cursor-pointer disabled:opacity-50",
                            disabled: isRunning,
                            onClick: () => handleRunCronJob(job.id),
                            title: "Run this job immediately"
                          },
                          isRunning ? React.createElement("span", { className: "zfk-spinning" }, "⏳") : "▶",
                          isRunning ? " Running..." : " Run Now"
                        ),
                        React.createElement(
                          "button",
                          {
                            className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold " +
                              (job.enabled
                                ? "bg-slate-800 hover:bg-rose-950/50 text-slate-300 hover:text-rose-300 border border-slate-700 hover:border-rose-800/60"
                                : "bg-emerald-950/80 hover:bg-emerald-900 text-emerald-300 border border-emerald-700/80") +
                              " transition-colors cursor-pointer",
                            onClick: () => handleToggleCronJob(job.id, job.enabled),
                            title: job.enabled ? "Pause scheduled automation for this job" : "Resume scheduled automation for this job"
                          },
                          job.enabled ? "⏸ Pause" : "▶ Resume"
                        ),
                        handleLoadCronRuns && React.createElement(
                          "button",
                          {
                            type: "button",
                            className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold " +
                              (isLogsOpen
                                ? "bg-indigo-600 text-white border border-indigo-500"
                                : "bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700") +
                              " transition-colors cursor-pointer",
                            onClick: () => toggleLogsDrawer(job.id),
                            title: "Inspect recent runs and output logs"
                          },
                          isLogsOpen ? "▲ Runs" : "📜 Runs"
                        ),
                        React.createElement(
                          "button",
                          {
                            className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition-colors cursor-pointer",
                            onClick: () => setEditingCronId(isEditing ? null : job.id),
                            title: isEditing ? "Close configuration editor" : "Edit schedule and parameters"
                          },
                          isEditing ? "▲ Close" : "⚙ Edit"
                        ),
                        isCustom && handleDeleteCustomCron && React.createElement(
                          "button",
                          {
                            type: "button",
                            className: "inline-flex items-center gap-1 px-2 py-1 rounded-lg text-xs font-semibold bg-rose-950/50 hover:bg-rose-900/70 text-rose-300 border border-rose-800/60 transition-colors cursor-pointer",
                            onClick: () => handleDeleteCustomCron(job.id),
                            title: "Permanently delete this custom cron job"
                          },
                          "🗑 Delete"
                        ),
                        !isCustom && job.custom_config && React.createElement(
                          "button",
                          {
                            className: "inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11px] font-semibold text-slate-400 hover:text-amber-300 hover:bg-amber-950/30 border border-transparent hover:border-amber-800/40 transition-colors cursor-pointer",
                            onClick: () => handleResetCronJob(job.id),
                            title: "Reset schedule and settings to built-in default"
                          },
                          "↺ Reset"
                        )
                      )
                    ),
                    // Suppression Reason (live wake-gate status)
                    job.suppression_reason && React.createElement(
                      "div",
                      { className: "mt-2.5 p-2 rounded-lg bg-amber-950/30 border border-amber-800/50 text-xs text-amber-300 font-mono break-all" },
                      "ℹ️ Wake-gate: " + job.suppression_reason
                    ),
                    // Last Error Box if failed
                    job.last_error && React.createElement(
                      "div",
                      { className: "mt-2.5 p-2 rounded-lg bg-rose-950/40 border border-rose-900/60 text-xs text-rose-300 font-mono break-all" },
                      "⚠️ " + job.last_error
                    ),
                    // Expandable Recent Runs / Output Drawer
                    isLogsOpen && React.createElement(
                      "div",
                      { className: "mt-3 p-3.5 rounded-xl bg-slate-950/90 border border-slate-800 space-y-3" },
                      React.createElement(
                        "div",
                        { className: "flex items-center justify-between gap-2" },
                        React.createElement("span", { className: "text-xs font-bold text-indigo-300 uppercase tracking-wider" }, "📜 Recent Runs & Output"),
                        React.createElement(
                          "div",
                          { className: "flex items-center gap-2" },
                          logsData && logsData.log_path && React.createElement("span", { className: "text-[10px] font-mono text-slate-500 hidden sm:inline truncate max-w-xs" }, logsData.log_path),
                          React.createElement(
                            "button",
                            {
                              type: "button",
                              disabled: logsLoading,
                              onClick: () => refreshLogsDrawer(job.id),
                              className: "px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-[11px] text-slate-200 border border-slate-700 cursor-pointer disabled:opacity-50"
                            },
                            logsLoading ? "Loading..." : "↻ Refresh"
                          )
                        )
                      ),
                      logsLoading && !logsData && React.createElement("div", { className: "text-xs text-slate-400" }, "Loading recent runs..."),
                      logsData && (
                        logsData.runs && logsData.runs.length > 0
                          ? React.createElement(
                              "div",
                              { className: "max-h-44 overflow-y-auto zfk-scrollbar divide-y divide-slate-800/70 rounded-lg border border-slate-800/80 bg-slate-900/60" },
                              logsData.runs.map((r) =>
                                React.createElement(
                                  "div",
                                  { key: r.id, className: "px-2.5 py-1.5 flex items-start justify-between gap-2 text-[11px]" },
                                  React.createElement(
                                    "div",
                                    { className: "flex items-center gap-2 shrink-0" },
                                    React.createElement("span", { className: "font-mono text-slate-400" }, formatLocalTimestamp(r.started_at) || "—"),
                                    React.createElement(
                                      "span",
                                      {
                                        className: "px-1.5 py-0.5 rounded text-[10px] font-semibold border " +
                                          (r.status === "ok"
                                            ? "bg-emerald-950/60 text-emerald-300 border-emerald-800/60"
                                            : r.status === "skipped"
                                              ? "bg-sky-950/60 text-sky-300 border-sky-800/60"
                                              : r.status === "running"
                                                ? "bg-indigo-950/60 text-indigo-300 border-indigo-800/60"
                                                : "bg-rose-950/60 text-rose-300 border-rose-800/60")
                                      },
                                      r.status
                                    )
                                  ),
                                  React.createElement("span", { className: "font-mono text-slate-300 break-all text-right" }, r.details || "—")
                                )
                              )
                            )
                          : React.createElement("div", { className: "text-xs text-slate-500" }, "No recorded runs yet.")
                      ),
                      logsData && (logsData.log_tail || logsData.last_output) && React.createElement(
                        "div",
                        { className: "space-y-1" },
                        React.createElement("div", { className: "text-[10px] font-semibold uppercase tracking-wider text-slate-400" }, "Latest Log / Output Tail"),
                        React.createElement(
                          "pre",
                          { className: "m-0 p-2.5 rounded-lg bg-slate-950 border border-slate-800 text-[11px] font-mono text-slate-300 max-h-56 overflow-auto zfk-scrollbar whitespace-pre-wrap break-words" },
                          logsData.log_tail || logsData.last_output
                        )
                      )
                    ),
                    // Inline Edit Drawer
                    isEditing && React.createElement(
                      "div",
                      { className: "mt-3.5 pt-3.5 border-t border-slate-800/80 space-y-3.5 bg-slate-950/40 -mx-4 -mb-4 p-4 rounded-b-xl" },
                      isCustom
                        ? React.createElement(
                            React.Fragment,
                            null,
                            React.createElement(
                              "div",
                              { className: "grid grid-cols-1 sm:grid-cols-2 gap-3" },
                              React.createElement(
                                "div",
                                { className: "space-y-1" },
                                React.createElement("label", { className: "block text-xs font-medium text-slate-300" }, "Name"),
                                React.createElement("input", {
                                  type: "text",
                                  className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                                  value: form.name || "",
                                  onChange: (e) => setCronEditForms({ ...cronEditForms, [job.id]: { ...form, name: e.target.value } })
                                })
                              ),
                              React.createElement(
                                "div",
                                { className: "space-y-1" },
                                React.createElement("label", { className: "block text-xs font-medium text-slate-300" }, "Board Scope"),
                                React.createElement(
                                  "select",
                                  {
                                    className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                                    value: form.board_slug || "",
                                    onChange: (e) => setCronEditForms({ ...cronEditForms, [job.id]: { ...form, board_slug: e.target.value } })
                                  },
                                  React.createElement("option", { value: "" }, "Global (all boards)"),
                                  (boards || []).map((b) =>
                                    React.createElement("option", { key: b.slug, value: b.slug }, b.slug)
                                  )
                                )
                              )
                            ),
                            React.createElement(
                              "div",
                              { className: "space-y-1" },
                              React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Description"),
                              React.createElement("input", {
                                type: "text",
                                className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                                value: form.description || "",
                                onChange: (e) => setCronEditForms({ ...cronEditForms, [job.id]: { ...form, description: e.target.value } })
                              })
                            ),
                            React.createElement(
                              "div",
                              { className: "space-y-1.5" },
                              React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "Execution Mode"),
                              React.createElement(
                                "div",
                                { className: "flex flex-wrap gap-1.5" },
                                [
                                  { value: "script", label: "⚡ Script Only (0 tokens)" },
                                  { value: "both", label: "🛡️ Script-Gated LLM (Both)" },
                                  { value: "llm", label: "🤖 LLM Only" }
                                ].map((opt) =>
                                  React.createElement(
                                    "button",
                                    {
                                      key: opt.value,
                                      type: "button",
                                      onClick: () => setCronEditForms({ ...cronEditForms, [job.id]: { ...form, kind: opt.value } }),
                                      className: "px-2.5 py-1 rounded-md text-xs font-medium border cursor-pointer transition-colors " +
                                        ((form.kind || "script") === opt.value
                                          ? "bg-amber-600 text-white border-amber-500"
                                          : "bg-slate-900 text-slate-300 border-slate-700 hover:bg-slate-800")
                                    },
                                    opt.label
                                  )
                                )
                              )
                            ),
                            React.createElement(
                              "div",
                              { className: "grid grid-cols-1 sm:grid-cols-2 gap-3" },
                              React.createElement(
                                "div",
                                { className: "space-y-1.5" },
                                React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "Schedule Type"),
                                React.createElement(
                                  "div",
                                  { className: "flex gap-1.5" },
                                  [
                                    { value: "interval", label: "Interval (minutes)" },
                                    { value: "cron", label: "5-Field Cron (local)" }
                                  ].map((opt) =>
                                    React.createElement(
                                      "button",
                                      {
                                        key: opt.value,
                                        type: "button",
                                        onClick: () => setCronEditForms({ ...cronEditForms, [job.id]: { ...form, schedule_kind: opt.value } }),
                                        className: "px-2.5 py-1 rounded-md text-xs font-medium border cursor-pointer transition-colors " +
                                          ((form.schedule_kind || "interval") === opt.value
                                            ? "bg-indigo-600 text-white border-indigo-500"
                                            : "bg-slate-900 text-slate-300 border-slate-700 hover:bg-slate-800")
                                      },
                                      opt.label
                                    )
                                  )
                                )
                              ),
                              (form.schedule_kind === "cron")
                                ? React.createElement(
                                    "div",
                                    { className: "space-y-1" },
                                    React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Cron Expression (min hr dom mon dow)"),
                                    React.createElement("input", {
                                      type: "text",
                                      placeholder: "0 9 * * 1-5",
                                      className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-200 outline-none focus:border-indigo-500",
                                      value: form.cron_expr || "",
                                      onChange: (e) => setCronEditForms({ ...cronEditForms, [job.id]: { ...form, cron_expr: e.target.value } })
                                    })
                                  )
                                : React.createElement(
                                    "div",
                                    { className: "space-y-1" },
                                    React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Interval (Minutes, 1–43200)"),
                                    React.createElement("input", {
                                      type: "number",
                                      min: 1,
                                      max: 43200,
                                      className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                                      value: form.interval_minutes ?? form.minutes ?? 60,
                                      onChange: (e) => setCronEditForms({ ...cronEditForms, [job.id]: { ...form, interval_minutes: e.target.value, minutes: e.target.value } })
                                    })
                                  )
                            ),
                            (form.kind === "script" || form.kind === "both") && React.createElement(
                              "div",
                              { className: "space-y-1" },
                              React.createElement("label", { className: "block text-xs font-medium text-slate-300" }, "Script Command / Path (bash -lc)"),
                              React.createElement("textarea", {
                                rows: 3,
                                placeholder: "e.g. .zerofactory/check-deps.sh  or  git status --short",
                                className: "w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-[11px] font-mono text-emerald-200 outline-none focus:border-indigo-500 zfk-scrollbar",
                                value: form.script || "",
                                onChange: (e) => setCronEditForms({ ...cronEditForms, [job.id]: { ...form, script: e.target.value } })
                              }),
                              form.kind === "both" && React.createElement(
                                "p",
                                { className: "text-[10px] text-slate-400 m-0" },
                                "Wake-gate contract: exit 0 + non-empty stdout wakes LLM (<=32 KB stdout injected via {{script_output}} or appended); exit 0 + empty stdout or exit 75 skips at 0 tokens; other non-zero fails without waking LLM."
                              )
                            ),
                            (form.kind === "llm" || form.kind === "both") && React.createElement(
                              React.Fragment,
                              null,
                              React.createElement(
                                "div",
                                { className: "space-y-1" },
                                React.createElement("label", { className: "block text-xs font-medium text-slate-300" }, "LLM Prompt Instructions"),
                                React.createElement("textarea", {
                                  rows: 4,
                                  placeholder: "Describe what the agent should inspect or do...",
                                  className: "w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-[11px] font-mono text-slate-200 outline-none focus:border-indigo-500 zfk-scrollbar",
                                  value: form.prompt || "",
                                  onChange: (e) => setCronEditForms({ ...cronEditForms, [job.id]: { ...form, prompt: e.target.value } })
                                })
                              ),
                              React.createElement(
                                "div",
                                { className: "grid grid-cols-1 sm:grid-cols-3 gap-3" },
                                React.createElement(
                                  "div",
                                  { className: "space-y-1" },
                                  React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Agent Profile"),
                                  React.createElement(
                                    "select",
                                    {
                                      className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                                      value: form.profile || "zf-orchestrator",
                                      onChange: (e) => setCronEditForms({ ...cronEditForms, [job.id]: { ...form, profile: e.target.value } })
                                    },
                                    ["zf-orchestrator", "zf-goldfish", "zf-builder", "zf-reviewer"].map((p) =>
                                      React.createElement("option", { key: p, value: p }, p)
                                    )
                                  )
                                ),
                                React.createElement(
                                  "div",
                                  { className: "space-y-1" },
                                  React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "LLM Timeout (sec)"),
                                  React.createElement("input", {
                                    type: "number",
                                    min: 30,
                                    max: 3600,
                                    className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                                    value: form.llm_timeout_seconds ?? 600,
                                    onChange: (e) => setCronEditForms({ ...cronEditForms, [job.id]: { ...form, llm_timeout_seconds: e.target.value } })
                                  })
                                ),
                                React.createElement(
                                  "div",
                                  { className: "space-y-1" },
                                  React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Max Turns (optional)"),
                                  React.createElement("input", {
                                    type: "number",
                                    min: 1,
                                    max: 500,
                                    placeholder: "Global default",
                                    className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                                    value: form.max_turns ?? "",
                                    onChange: (e) => setCronEditForms({ ...cronEditForms, [job.id]: { ...form, max_turns: e.target.value } })
                                  })
                                )
                              )
                            ),
                            React.createElement(
                              "div",
                              { className: "grid grid-cols-1 sm:grid-cols-2 gap-3" },
                              React.createElement(
                                "div",
                                { className: "space-y-1" },
                                React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Working Directory Override (optional)"),
                                React.createElement("input", {
                                  type: "text",
                                  placeholder: "Defaults to board repo or ~/.zerofactory",
                                  className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-200 outline-none focus:border-indigo-500",
                                  value: form.workdir || "",
                                  onChange: (e) => setCronEditForms({ ...cronEditForms, [job.id]: { ...form, workdir: e.target.value } })
                                })
                              ),
                              (form.kind === "script" || form.kind === "both") && React.createElement(
                                "div",
                                { className: "space-y-1" },
                                React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Script Timeout (sec)"),
                                React.createElement("input", {
                                  type: "number",
                                  min: 5,
                                  max: 1800,
                                  className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                                  value: form.script_timeout_seconds ?? 120,
                                  onChange: (e) => setCronEditForms({ ...cronEditForms, [job.id]: { ...form, script_timeout_seconds: e.target.value } })
                                })
                              )
                            )
                          )
                        : (job.id === "zero-factory-overview-summary" || job.id === "zero-factory-session-analytics" || isAnalytics)
                        ? React.createElement(
                            React.Fragment,
                            null,
                            React.createElement(
                              "div",
                              { className: "space-y-1.5" },
                              React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "Window & Cadence Presets"),
                              React.createElement(
                                "div",
                                { className: "flex flex-wrap gap-1.5" },
                                [
                                  { label: "Every 6h", hours: 6 },
                                  { label: "Every 12h", hours: 12 },
                                  { label: "Daily (24h)", hours: 24 },
                                  { label: "Every 48h", hours: 48 },
                                  { label: "Weekly (168h)", hours: 168 }
                                ].map((preset) => {
                                  const currH = parseInt(form.interval_hours ?? job.interval_hours ?? 24, 10);
                                  const isSel = currH === preset.hours;
                                  return React.createElement(
                                    "button",
                                    {
                                      key: preset.hours,
                                      type: "button",
                                      className: "px-2.5 py-1 rounded-md text-xs font-medium border transition-colors cursor-pointer " +
                                        (isSel
                                          ? "bg-indigo-600 text-white border-indigo-500 shadow-xs"
                                          : "bg-slate-900 text-slate-300 border-slate-700 hover:bg-slate-800"),
                                      onClick: () => setCronEditForms({
                                        ...cronEditForms,
                                        [job.id]: { ...form, interval_hours: preset.hours }
                                      })
                                    },
                                    preset.label
                                  );
                                })
                              )
                            ),
                            React.createElement(
                              "div",
                              { className: "space-y-1" },
                              React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Interval & Telemetry Window (Hours, 1–168)"),
                              React.createElement("input", {
                                type: "number",
                                min: 1,
                                max: 168,
                                step: 1,
                                className: "w-full max-w-xs bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                                value: form.interval_hours ?? job.interval_hours ?? 24,
                                onChange: (e) => setCronEditForms({
                                  ...cronEditForms,
                                  [job.id]: { ...form, interval_hours: e.target.value }
                                })
                              })
                            )
                          )
                        : isPoIdeation
                        ? React.createElement(
                            React.Fragment,
                            null,
                            React.createElement(
                              "div",
                              { className: "space-y-1.5" },
                              React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "PO Ideation Cadence Presets"),
                              React.createElement(
                                "div",
                                { className: "flex flex-wrap gap-1.5" },
                                [
                                  { label: "Every 6h", hours: 6 },
                                  { label: "Every 12h", hours: 12 },
                                  { label: "Daily (24h)", hours: 24 },
                                  { label: "Every 48h", hours: 48 },
                                  { label: "Weekly (168h)", hours: 168 }
                                ].map((preset) => {
                                  const isSel = parseInt(form.po_ideation_interval_hours, 10) === preset.hours;
                                  return React.createElement(
                                    "button",
                                    {
                                      key: preset.hours,
                                      type: "button",
                                      className: "px-2.5 py-1 rounded-md text-xs font-medium border transition-colors cursor-pointer " +
                                        (isSel
                                          ? "bg-fuchsia-600 text-white border-fuchsia-500 shadow-xs"
                                          : "bg-slate-900 text-slate-300 border-slate-700 hover:bg-slate-800"),
                                      onClick: () => setCronEditForms({
                                        ...cronEditForms,
                                        [job.id]: { ...form, po_ideation_interval_hours: preset.hours }
                                      })
                                    },
                                    preset.label
                                  );
                                })
                              )
                            ),
                            React.createElement(
                              "div",
                              { className: "space-y-1" },
                              React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "PO Ideation Interval (Hours, 6–168)"),
                              React.createElement("input", {
                                type: "number",
                                min: 6,
                                max: 168,
                                step: 1,
                                className: "w-full max-w-xs bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                                value: form.po_ideation_interval_hours ?? 24,
                                onChange: (e) => setCronEditForms({
                                  ...cronEditForms,
                                  [job.id]: { ...form, po_ideation_interval_hours: e.target.value }
                                })
                              }),
                              React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Minimum interval between scheduled PO proposals. Always parks at most 1 unapproved P3 proposal in Human: triage.")
                            ),
                            React.createElement(
                              "div",
                              { className: "flex items-center justify-between p-3 rounded-xl bg-slate-900/90 border border-slate-800" },
                              React.createElement(
                                "div",
                                null,
                                React.createElement("span", { className: "text-xs font-semibold text-white block" }, "Schedule Status"),
                                React.createElement("span", { className: "text-[11px] text-slate-400 block mt-0.5" }, form.enabled !== false ? "PO Ideation runs on cadence when wake-gates pass." : "Schedule is paused — PO Ideation will not trigger automatically.")
                              ),
                              React.createElement(
                                "button",
                                {
                                  type: "button",
                                  className: "px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer border " +
                                    (form.enabled !== false
                                      ? "bg-emerald-950 text-emerald-300 border-emerald-700/80 hover:bg-emerald-900"
                                      : "bg-rose-950 text-rose-300 border-rose-700/80 hover:bg-rose-900"),
                                  onClick: () => setCronEditForms({
                                    ...cronEditForms,
                                    [job.id]: { ...form, enabled: form.enabled === false }
                                  })
                                },
                                form.enabled !== false ? "✓ Scheduled (Active)" : "⏸ Paused (Disabled)"
                              )
                            )
                          )
                        : React.createElement(
                            React.Fragment,
                            null,
                            React.createElement(
                              "div",
                              { className: "space-y-1.5" },
                              React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "Schedule Presets"),
                        React.createElement(
                          "div",
                          { className: "flex flex-wrap gap-1.5" },
                          [
                            ...(isScanner ? [{ label: "⚡ On Idle", kind: "idle" }] : []),
                            { label: "Every 15m", kind: "interval", minutes: 15 },
                            { label: "Every 30m", kind: "interval", minutes: 30 },
                            { label: "Every 60m", kind: "interval", minutes: 60 },
                            { label: "Every 120m", kind: "interval", minutes: 120 },
                            { label: "Daily (24h)", kind: "interval", minutes: 1440 },
                            { label: "Daily 09:00", kind: "cron", expr: "0 9 * * *" },
                            { label: "Custom Interval", kind: "interval", custom: true },
                            { label: "Custom Cron", kind: "cron", custom: true },
                            { label: form.enabled === false ? "⏸ Paused (Selected)" : "⏸ Pause Schedule", kind: "pause_toggle" }
                          ].map((preset, pIdx) => {
                            const isSel = preset.kind === "pause_toggle"
                              ? form.enabled === false
                              : preset.kind === "idle"
                                ? form.enabled !== false && form.scan_on_idle === true
                                : form.enabled !== false && (!isScanner || form.scan_on_idle !== true) && (preset.custom
                                  ? form.schedule_kind === preset.kind && form.is_custom_mode === preset.kind
                                  : form.schedule_kind === preset.kind && (preset.kind === "interval" ? parseInt(form.minutes, 10) === preset.minutes : form.cron_expr === preset.expr));
                            return React.createElement(
                              "button",
                              {
                                key: pIdx,
                                type: "button",
                                className: "px-2.5 py-1 rounded-md text-xs font-medium border transition-colors cursor-pointer " +
                                  (isSel
                                    ? (preset.kind === "pause_toggle" ? "bg-rose-600 text-white border-rose-500 shadow-xs" : preset.kind === "idle" ? "bg-purple-600 text-white border-purple-500 shadow-xs" : "bg-indigo-600 text-white border-indigo-500 shadow-xs")
                                    : (preset.kind === "pause_toggle" ? "bg-rose-950/40 text-rose-300 border-rose-900/60 hover:bg-rose-900/60" : preset.kind === "idle" ? "bg-purple-950/40 text-purple-300 border-purple-800/60 hover:bg-purple-500/30" : "bg-slate-900 text-slate-300 border-slate-700 hover:bg-slate-800")),
                                onClick: () => {
                                  if (preset.kind === "pause_toggle") {
                                    setCronEditForms({
                                      ...cronEditForms,
                                      [job.id]: { ...form, enabled: form.enabled === false }
                                    });
                                  } else if (preset.kind === "idle") {
                                    setCronEditForms({
                                      ...cronEditForms,
                                      [job.id]: { ...form, scan_on_idle: true, schedule_kind: "idle", is_custom_mode: null, enabled: true }
                                    });
                                  } else if (preset.custom) {
                                    setCronEditForms({
                                      ...cronEditForms,
                                      [job.id]: { ...form, scan_on_idle: false, schedule_kind: preset.kind, is_custom_mode: preset.kind, enabled: true }
                                    });
                                  } else if (preset.kind === "interval") {
                                    setCronEditForms({
                                      ...cronEditForms,
                                      [job.id]: { ...form, scan_on_idle: false, schedule_kind: "interval", minutes: preset.minutes, is_custom_mode: null, enabled: true }
                                    });
                                  } else {
                                    setCronEditForms({
                                      ...cronEditForms,
                                      [job.id]: { ...form, scan_on_idle: false, schedule_kind: "cron", cron_expr: preset.expr, is_custom_mode: null, enabled: true }
                                    });
                                  }
                                }
                              },
                              preset.label
                            );
                          })
                        )
                      ),
                      // Specific schedule inputs
                      (isScanner && form.scan_on_idle === true)
                        ? null
                        : (form.schedule_kind === "interval"
                          ? React.createElement(
                            "div",
                            { className: "space-y-1" },
                            React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Interval (Minutes)"),
                            React.createElement("input", {
                              type: "number",
                              min: 1,
                              max: 10080,
                              className: "w-full max-w-xs bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                              value: form.minutes || 60,
                              onChange: (e) => setCronEditForms({
                                ...cronEditForms,
                                [job.id]: { ...form, minutes: e.target.value }
                              })
                            })
                          )
                          : React.createElement(
                            "div",
                            { className: "space-y-1" },
                            React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Standard Cron Expression (minute hour dom month dow)"),
                            React.createElement("input", {
                              type: "text",
                              placeholder: "e.g. 0 9 * * *",
                              className: "w-full max-w-xs bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-200 outline-none focus:border-indigo-500",
                              value: form.cron_expr || "0 9 * * *",
                              onChange: (e) => setCronEditForms({
                                ...cronEditForms,
                                [job.id]: { ...form, cron_expr: e.target.value }
                              })
                            })
                          )
                        ),
                      // Model override & Workdir
                      React.createElement(
                        "div",
                        { className: "grid grid-cols-1 sm:grid-cols-2 gap-3" },
                        React.createElement(
                          "div",
                          { className: "space-y-1" },
                          React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Model Override (optional)"),
                          React.createElement("input", {
                            type: "text",
                            placeholder: "Inherit environment default",
                            className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                            value: form.model || "",
                            onChange: (e) => setCronEditForms({
                              ...cronEditForms,
                              [job.id]: { ...form, model: e.target.value }
                            })
                          })
                        ),
                        React.createElement(
                          "div",
                          { className: "space-y-1" },
                          React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Working Directory (Worktree Root)"),
                          React.createElement("input", {
                            type: "text",
                            placeholder: "/path/to/workspace",
                            className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-200 outline-none focus:border-indigo-500",
                            value: form.workdir || "",
                            onChange: (e) => setCronEditForms({
                              ...cronEditForms,
                              [job.id]: { ...form, workdir: e.target.value }
                            })
                          })
                        )
                      ),
                      // Schedule Status control in Edit Drawer
                      React.createElement(
                        "div",
                        { className: "flex items-center justify-between p-3 rounded-xl bg-slate-900/90 border border-slate-800" },
                        React.createElement(
                          "div",
                          null,
                          React.createElement("span", { className: "text-xs font-semibold text-white block" }, "Schedule Status"),
                          React.createElement("span", { className: "text-[11px] text-slate-400 block mt-0.5" }, form.enabled !== false ? "Job runs periodically according to schedule." : "Schedule is paused — job will not trigger automatically.")
                        ),
                        React.createElement(
                          "button",
                          {
                            type: "button",
                            className: "px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer border " +
                              (form.enabled !== false
                                ? "bg-emerald-950 text-emerald-300 border-emerald-700/80 hover:bg-emerald-900"
                                : "bg-rose-950 text-rose-300 border-rose-700/80 hover:bg-rose-900"),
                            onClick: () => setCronEditForms({
                              ...cronEditForms,
                              [job.id]: { ...form, enabled: form.enabled === false }
                            })
                          },
                          form.enabled !== false ? "✓ Scheduled (Active)" : "⏸ Paused (Disabled)"
                        )
                      ),
                      // Capacity-Driven Idle Scanning (only for improvement scanner jobs)
                      isScanner && React.createElement(
                        "div",
                        { className: "p-3 rounded-xl bg-slate-900/90 border border-slate-800 space-y-3" },
                        React.createElement(
                          "div",
                          { className: "flex items-center justify-between" },
                          React.createElement(
                            "div",
                            null,
                            React.createElement("label", { className: "block text-xs font-semibold text-purple-300" }, "⚡ Capacity-Driven Idle Scanning"),
                            React.createElement("p", { className: "text-[11px] text-slate-400 m-0" }, "Autonomously scan codebase when running agent workers are below board capacity.")
                          ),
                          React.createElement("input", {
                            type: "checkbox",
                            className: "h-4 w-4 rounded border-slate-700 bg-slate-950 text-indigo-600 focus:ring-indigo-500 cursor-pointer",
                            checked: Boolean(form.scan_on_idle !== false),
                            onChange: (e) => setCronEditForms({
                              ...cronEditForms,
                              [job.id]: {
                                ...form,
                                scan_on_idle: e.target.checked,
                                schedule_kind: e.target.checked ? "idle" : (form.schedule_kind === "idle" ? "interval" : form.schedule_kind)
                              }
                            })
                          })
                        ),
                        form.scan_on_idle !== false && React.createElement(
                          "div",
                          { className: "grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1 border-t border-slate-800/80" },
                            React.createElement("div", { className: "space-y-1" },
                              React.createElement("label", { className: "block text-[11px] font-medium text-slate-300" }, "Cooldown (Minutes)"),
                              React.createElement("input", {
                                type: "number",
                                min: 1,
                                step: 1,
                                className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                                value: form.idle_scan_cooldown_minutes ?? 60,
                                onChange: (e) => setCronEditForms({
                                  ...cronEditForms,
                                  [job.id]: { ...form, idle_scan_cooldown_minutes: e.target.value }
                                })
                              }),
                              React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Minimum interval between scans.")
                            ),
                            React.createElement("div", { className: "space-y-1" },
                              React.createElement("label", { className: "block text-[11px] font-medium text-slate-300" }, "Max Todo Limit"),
                              React.createElement("input", {
                                type: "number",
                                min: 0,
                                step: 1,
                                className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                                value: form.idle_scan_max_todo ?? 2,
                              onChange: (e) => setCronEditForms({
                                ...cronEditForms,
                                [job.id]: { ...form, idle_scan_max_todo: e.target.value }
                              })
                            }),
                            React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Suppresses scan if todo backlog >= this.")
                          )
                        )
                      ),
                      // Prompt Editor
                      React.createElement(
                        "div",
                        { className: "space-y-1" },
                        React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Task Prompt Instructions"),
                        React.createElement("textarea", {
                          rows: 5,
                          className: "w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-[11px] font-mono text-slate-300 outline-none focus:border-indigo-500 zfk-scrollbar leading-relaxed",
                          value: form.prompt || "",
                          onChange: (e) => setCronEditForms({
                            ...cronEditForms,
                            [job.id]: { ...form, prompt: e.target.value }
                          })
                        })
                      )
                      ),
                      // Drawer Action Buttons
                      React.createElement(
                        "div",
                        { className: "flex items-center justify-end gap-2 pt-2" },
                        React.createElement(
                          "button",
                          {
                            type: "button",
                            className: "px-3 py-1.5 rounded-lg text-xs font-medium text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 transition-colors cursor-pointer",
                            onClick: () => setEditingCronId(null)
                          },
                          "Cancel"
                        ),
                        React.createElement(
                          "button",
                          {
                            type: "button",
                            className: "px-3.5 py-1.5 rounded-lg text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-500 shadow-xs transition-colors cursor-pointer",
                            onClick: () => handleSaveCronJob(job.id)
                          },
                          "💾 Save Configuration"
                        )
                      )
                    )
                  );
                })
    ),
    // Create Custom Cron Modal
    showCreateModal && React.createElement(
      "div",
      {
        className: "fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-xs flex items-center justify-center p-4 overflow-y-auto",
        onClick: () => !creatingCron && setShowCreateModal(false)
      },
      React.createElement(
        "form",
        {
          onSubmit: submitCreateCustomCron,
          onClick: (e) => e.stopPropagation(),
          className: "w-full max-w-2xl bg-slate-900 border border-slate-700 rounded-2xl shadow-2xl overflow-hidden my-auto"
        },
        React.createElement(
          "div",
          { className: "px-5 py-4 bg-slate-950/80 border-b border-slate-800 flex items-center justify-between gap-3" },
          React.createElement(
            "div",
            null,
            React.createElement("h3", { className: "text-sm font-bold text-white m-0" }, "Create Custom Cron Job"),
            React.createElement("p", { className: "text-[11px] text-slate-400 m-0 mt-0.5" }, "Runs on the Zero Factory dispatcher using the same zero-token wake-gate standard.")
          ),
          React.createElement(
            "button",
            {
              type: "button",
              onClick: () => !creatingCron && setShowCreateModal(false),
              className: "text-slate-400 hover:text-white px-2 py-1 rounded cursor-pointer"
            },
            "✕"
          )
        ),
        React.createElement(
          "div",
          { className: "p-5 space-y-4 max-h-[75vh] overflow-y-auto zfk-scrollbar" },
          createError && React.createElement(
            "div",
            { className: "p-2.5 rounded-lg bg-rose-950/60 border border-rose-800/80 text-xs text-rose-200" },
            "⚠️ " + createError
          ),
          React.createElement(
            "div",
            { className: "grid grid-cols-1 sm:grid-cols-2 gap-3" },
            React.createElement(
              "div",
              { className: "space-y-1" },
              React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "Name *"),
              React.createElement("input", {
                type: "text",
                required: true,
                placeholder: "e.g. Dependency Drift Check",
                className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                value: createForm.name,
                onChange: (e) => setCreateForm({ ...createForm, name: e.target.value })
              })
            ),
            React.createElement(
              "div",
              { className: "space-y-1" },
              React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Custom ID (optional)"),
              React.createElement("input", {
                type: "text",
                placeholder: "Auto-generated (custom-<slug>)",
                className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-200 outline-none focus:border-indigo-500",
                value: createForm.id,
                onChange: (e) => setCreateForm({ ...createForm, id: e.target.value })
              })
            )
          ),
          React.createElement(
            "div",
            { className: "grid grid-cols-1 sm:grid-cols-2 gap-3" },
            React.createElement(
              "div",
              { className: "space-y-1" },
              React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "Scope"),
              React.createElement(
                "select",
                {
                  className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                  value: createForm.board_slug,
                  onChange: (e) => setCreateForm({ ...createForm, board_slug: e.target.value })
                },
                React.createElement("option", { value: "" }, "Global (all boards)"),
                (boards || []).map((b) =>
                  React.createElement("option", { key: b.slug, value: b.slug }, "Board: " + b.slug)
                )
              )
            ),
            React.createElement(
              "div",
              { className: "space-y-1" },
              React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Description"),
              React.createElement("input", {
                type: "text",
                placeholder: "Short explanation of what this cron checks or automates",
                className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                value: createForm.description,
                onChange: (e) => setCreateForm({ ...createForm, description: e.target.value })
              })
            )
          ),
          React.createElement(
            "div",
            { className: "space-y-1.5" },
            React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "Execution Mode"),
            React.createElement(
              "div",
              { className: "flex flex-wrap gap-2" },
              [
                { value: "script", label: "⚡ Script Only (0 tokens)" },
                { value: "both", label: "🛡️ Script-Gated LLM (Both)" },
                { value: "llm", label: "🤖 LLM Only" }
              ].map((opt) =>
                React.createElement(
                  "button",
                  {
                    key: opt.value,
                    type: "button",
                    onClick: () => setCreateForm({ ...createForm, kind: opt.value }),
                    className: "px-3 py-1.5 rounded-lg text-xs font-semibold border cursor-pointer transition-colors " +
                      (createForm.kind === opt.value
                        ? "bg-amber-600 text-white border-amber-500"
                        : "bg-slate-950 text-slate-300 border-slate-800 hover:bg-slate-800")
                  },
                  opt.label
                )
              )
            )
          ),
          React.createElement(
            "div",
            { className: "space-y-2 p-3 rounded-xl bg-slate-950/70 border border-slate-800" },
            React.createElement(
              "div",
              { className: "flex items-center justify-between flex-wrap gap-2" },
              React.createElement("label", { className: "text-xs font-semibold text-slate-300" }, "Schedule"),
              React.createElement(
                "div",
                { className: "flex gap-1.5" },
                [
                  { value: "interval", label: "Interval" },
                  { value: "cron", label: "5-Field Cron (Local Time)" }
                ].map((opt) =>
                  React.createElement(
                    "button",
                    {
                      key: opt.value,
                      type: "button",
                      onClick: () => setCreateForm({ ...createForm, schedule_kind: opt.value }),
                      className: "px-2.5 py-1 rounded-md text-xs font-medium border cursor-pointer transition-colors " +
                        (createForm.schedule_kind === opt.value
                          ? "bg-indigo-600 text-white border-indigo-500"
                          : "bg-slate-900 text-slate-300 border-slate-700 hover:bg-slate-800")
                    },
                    opt.label
                  )
                )
              )
            ),
            createForm.schedule_kind === "interval"
              ? React.createElement(
                  "div",
                  { className: "space-y-2" },
                  React.createElement(
                    "div",
                    { className: "flex flex-wrap gap-1.5" },
                    [
                      { label: "5m", min: 5 },
                      { label: "15m", min: 15 },
                      { label: "30m", min: 30 },
                      { label: "1h", min: 60 },
                      { label: "6h", min: 360 },
                      { label: "24h", min: 1440 }
                    ].map((p) =>
                      React.createElement(
                        "button",
                        {
                          key: p.min,
                          type: "button",
                          onClick: () => setCreateForm({ ...createForm, interval_minutes: p.min }),
                          className: "px-2 py-0.5 rounded text-[11px] font-mono border cursor-pointer " +
                            (parseInt(createForm.interval_minutes, 10) === p.min
                              ? "bg-indigo-600 text-white border-indigo-500"
                              : "bg-slate-900 text-slate-300 border-slate-700 hover:bg-slate-800")
                        },
                        p.label
                      )
                    )
                  ),
                  React.createElement("input", {
                    type: "number",
                    min: 1,
                    max: 43200,
                    className: "w-44 bg-slate-900 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                    value: createForm.interval_minutes,
                    onChange: (e) => setCreateForm({ ...createForm, interval_minutes: e.target.value })
                  })
                )
              : React.createElement(
                  "div",
                  { className: "space-y-2" },
                  React.createElement(
                    "div",
                    { className: "flex flex-wrap gap-1.5" },
                    [
                      { label: "Hourly", expr: "0 * * * *" },
                      { label: "Daily 09:00", expr: "0 9 * * *" },
                      { label: "Weekdays 09:00", expr: "0 9 * * 1-5" },
                      { label: "Every 30m", expr: "*/30 * * * *" }
                    ].map((p) =>
                      React.createElement(
                        "button",
                        {
                          key: p.expr,
                          type: "button",
                          onClick: () => setCreateForm({ ...createForm, cron_expr: p.expr }),
                          className: "px-2 py-0.5 rounded text-[11px] border cursor-pointer " +
                            (createForm.cron_expr === p.expr
                              ? "bg-indigo-600 text-white border-indigo-500"
                              : "bg-slate-900 text-slate-300 border-slate-700 hover:bg-slate-800")
                        },
                        p.label
                      )
                    )
                  ),
                  React.createElement("input", {
                    type: "text",
                    placeholder: "min hour dom month dow (e.g. 0 9 * * 1-5)",
                    className: "w-full bg-slate-900 border border-slate-800 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-200 outline-none focus:border-indigo-500",
                    value: createForm.cron_expr,
                    onChange: (e) => setCreateForm({ ...createForm, cron_expr: e.target.value })
                  })
                )
          ),
          (createForm.kind === "script" || createForm.kind === "both") && React.createElement(
            "div",
            { className: "space-y-1" },
            React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "Script Command / Path (bash -lc) *"),
            React.createElement("textarea", {
              rows: 3,
              placeholder: "e.g. .zerofactory/check-stale.sh  or  python3 scripts/check.py",
              className: "w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-[11px] font-mono text-emerald-200 outline-none focus:border-indigo-500",
              value: createForm.script,
              onChange: (e) => setCreateForm({ ...createForm, script: e.target.value })
            }),
            createForm.kind === "both" && React.createElement(
              "p",
              { className: "text-[10px] text-slate-400 m-0" },
              "Exit 0 + non-empty stdout wakes LLM (passing <=32 KB stdout); exit 0 + empty stdout or exit 75 skips cleanly at 0 tokens; any other non-zero fails without waking LLM."
            )
          ),
          (createForm.kind === "llm" || createForm.kind === "both") && React.createElement(
            React.Fragment,
            null,
            React.createElement(
              "div",
              { className: "space-y-1" },
              React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "LLM Prompt Instructions *"),
              React.createElement("textarea", {
                rows: 4,
                placeholder: "Instructions for the Hermes agent (use {{script_output}} to position script output, or omit to append automatically)...",
                className: "w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-[11px] font-mono text-slate-200 outline-none focus:border-indigo-500",
                value: createForm.prompt,
                onChange: (e) => setCreateForm({ ...createForm, prompt: e.target.value })
              })
            ),
            React.createElement(
              "div",
              { className: "grid grid-cols-1 sm:grid-cols-3 gap-3" },
              React.createElement(
                "div",
                { className: "space-y-1" },
                React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Agent Profile"),
                React.createElement(
                  "select",
                  {
                    className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                    value: createForm.profile,
                    onChange: (e) => setCreateForm({ ...createForm, profile: e.target.value })
                  },
                  ["zf-orchestrator", "zf-goldfish", "zf-builder", "zf-reviewer"].map((p) =>
                    React.createElement("option", { key: p, value: p }, p)
                  )
                )
              ),
              React.createElement(
                "div",
                { className: "space-y-1" },
                React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "LLM Timeout (sec)"),
                React.createElement("input", {
                  type: "number",
                  min: 30,
                  max: 3600,
                  className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                  value: createForm.llm_timeout_seconds,
                  onChange: (e) => setCreateForm({ ...createForm, llm_timeout_seconds: e.target.value })
                })
              ),
              React.createElement(
                "div",
                { className: "space-y-1" },
                React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Max Turns (optional)"),
                React.createElement("input", {
                  type: "number",
                  min: 1,
                  max: 500,
                  placeholder: "Global default",
                  className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                  value: createForm.max_turns,
                  onChange: (e) => setCreateForm({ ...createForm, max_turns: e.target.value })
                })
              )
            )
          ),
          React.createElement(
            "div",
            { className: "grid grid-cols-1 sm:grid-cols-2 gap-3" },
            React.createElement(
              "div",
              { className: "space-y-1" },
              React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Working Directory (optional)"),
              React.createElement("input", {
                type: "text",
                placeholder: "Defaults to board repo or ~/.zerofactory",
                className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-200 outline-none focus:border-indigo-500",
                value: createForm.workdir,
                onChange: (e) => setCreateForm({ ...createForm, workdir: e.target.value })
              })
            ),
            (createForm.kind === "script" || createForm.kind === "both") && React.createElement(
              "div",
              { className: "space-y-1" },
              React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Script Timeout (sec)"),
              React.createElement("input", {
                type: "number",
                min: 5,
                max: 1800,
                className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
                value: createForm.script_timeout_seconds,
                onChange: (e) => setCreateForm({ ...createForm, script_timeout_seconds: e.target.value })
              })
            )
          ),
          React.createElement(
            "label",
            { className: "inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer" },
            React.createElement("input", {
              type: "checkbox",
              checked: Boolean(createForm.enabled),
              onChange: (e) => setCreateForm({ ...createForm, enabled: e.target.checked }),
              className: "h-4 w-4 rounded border-slate-700 bg-slate-950 text-emerald-600 cursor-pointer"
            }),
            "Start enabled (active immediately)"
          )
        ),
        React.createElement(
          "div",
          { className: "px-5 py-3.5 bg-slate-950/80 border-t border-slate-800 flex items-center justify-end gap-2" },
          React.createElement(
            "button",
            {
              type: "button",
              disabled: creatingCron,
              onClick: () => setShowCreateModal(false),
              className: "px-3 py-1.5 rounded-lg text-xs font-medium text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 cursor-pointer disabled:opacity-50"
            },
            "Cancel"
          ),
          React.createElement(
            "button",
            {
              type: "submit",
              disabled: creatingCron,
              className: "px-4 py-1.5 rounded-lg text-xs font-semibold text-white bg-emerald-600 hover:bg-emerald-500 cursor-pointer disabled:opacity-50"
            },
            creatingCron ? "Creating..." : "✓ Create Custom Cron"
          )
        )
      )
    )
  );
}

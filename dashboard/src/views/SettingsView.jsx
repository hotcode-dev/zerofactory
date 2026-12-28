import React from "react";

function ToggleSwitch({ checked, onChange, ariaLabel }) {
  return React.createElement(
    "button",
    {
      type: "button",
      role: "switch",
      "aria-checked": Boolean(checked),
      "aria-label": ariaLabel,
      onClick: () => onChange(!checked),
      className:
        "relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none focus:ring-2 focus:ring-indigo-500/60 " +
        (checked ? "bg-indigo-600" : "bg-slate-700")
    },
    React.createElement("span", {
      className:
        "pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow-md ring-0 transition duration-200 ease-in-out " +
        (checked ? "translate-x-4" : "translate-x-0")
    })
  );
}

export function SettingsView(props) {
  const {
    settingsForm,
    setSettingsForm,
    hasUnsavedSettings = false,
    handleSaveSettings,
    handleResetSettings,
    isSavingSettings = false,
    isSyncingProfiles = false,
    handleSyncProfiles,
    syncProfilesResult,
    syncForce = false,
    setSyncForce
  } = props;

  const limitFields = [
    {
      key: "max_active_tasks",
      label: "Max Active Tasks (WIP Limit)",
      min: 1,
      step: 1,
      fallback: 10,
      help: "Caps total tasks allowed in 'running' across all boards combined. Controls how many git worktrees are prepared from 'todo' to prevent queue and disk flooding. Default: 10."
    },
    {
      key: "max_concurrent_llm_workers",
      label: "Global Max Concurrent LLM Workers",
      min: 1,
      step: 1,
      fallback: 10,
      help: "Caps task workers and improvement scans combined across all boards; per-board limits and task WIP still apply. Default: 10."
    },
    {
      key: "max_turns",
      label: "Global Max Turns (All Agents & Cron Jobs)",
      min: 1,
      step: 1,
      fallback: 100,
      help: "Single centralized turn cap passed via --max-turns to every spawned task worker, improvement scanner, and PO ideation run. Default: 100."
    },
    {
      key: "done_archive_days",
      label: "Archive Done Tasks (Days)",
      min: 0,
      step: 1,
      fallback: 7,
      help: "Collapses Done tasks older than N days into an expandable archive without deleting tasks, comments, or PR history. Default: 7 (0 disables)."
    },
    {
      key: "task_timeout_seconds",
      label: "Task Timeout (Seconds)",
      min: 60,
      step: 60,
      fallback: 3600,
      help: "Max running time before an active task worker is considered stuck and reaped. Increase if tasks run long test suites. Default: 3600 (1 hour)."
    },
    {
      key: "inactivity_timeout_seconds",
      label: "Inactivity Timeout (Seconds)",
      min: 60,
      step: 60,
      fallback: 900,
      help: "Max idle time with no log output or session update before a worker is reaped. Default: 900 (15 minutes)."
    },
    {
      key: "overview_summary_interval_hours",
      label: "Overview Summary Window (Hours)",
      min: 1,
      step: 1,
      fallback: 24,
      help: "Cadence and stats window (1–168 hours) for the deterministic Overview Summary cron (scans, cron runs, tokens). Default: 24."
    },
    {
      key: "session_analytics_interval_hours",
      label: "AI Session Analytics Window (Hours)",
      min: 1,
      step: 1,
      fallback: 24,
      help: "Cadence and analysis window (1–168 hours) for the opt-in AI Session Analytics cron. Default: 24."
    }
  ];

  const automationToggles = [
    {
      key: "overview_summary_enabled",
      icon: "📝",
      label: "Daily Overview Summary & Top-Bar Strip (0 LLM Tokens)",
      checked: Boolean(settingsForm.overview_summary_enabled !== false),
      desc: "Deterministically summarize tasks with clickable links plus scan, cron run, and token stats on the top bar and Agents -> Summaries. Disabling pauses the cron and hides the top bar strip."
    },
    {
      key: "session_analytics_enabled",
      icon: "🔬",
      label: "AI Session Analytics & Workflow Advisor (Opt-In)",
      checked: Boolean(settingsForm.session_analytics_enabled),
      desc: "Periodically analyze local Hermes profile sessions (tokens, tool errors, retries) to propose Zero Factory platform and per-board/repo workflow improvements in Agents -> Summaries."
    },
    {
      key: "auto_record_memory",
      icon: "🧠",
      label: "Auto-Record Repository Memory",
      checked: Boolean(settingsForm.auto_record_memory !== false),
      desc: "Automatically extract and persist gotchas, conventions, and rules when tasks complete or receive review feedback."
    },
    {
      key: "auto_start_dispatcher",
      icon: "🚀",
      label: "Auto-Start Dispatcher on Load",
      checked: Boolean(settingsForm.auto_start_dispatcher),
      desc: "Automatically start the background dispatcher polling loop when Hermes loads the Zero Factory plugin."
    },
    {
      key: "auto_create_github_issues",
      icon: "🐙",
      label: "Auto-Create GitHub Defect Issues",
      checked: Boolean(settingsForm.auto_create_github_issues),
      desc: "Automatically publish GitHub issues on hotcode-dev/zerofactory when internal platform defects are reported."
    }
  ];

  const renderActionButtons = () =>
    React.createElement(
      "div",
      { className: "flex items-center gap-2 shrink-0 flex-wrap justify-end" },
      hasUnsavedSettings &&
        React.createElement(
          "span",
          {
            className:
              "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-amber-950/70 text-amber-300 border border-amber-700/60"
          },
          React.createElement("span", { className: "w-1.5 h-1.5 rounded-full bg-amber-400" }),
          "Unsaved changes"
        ),
      React.createElement(
        "button",
        {
          type: "button",
          disabled: !hasUnsavedSettings || isSavingSettings,
          onClick: handleResetSettings,
          className:
            "px-3 py-1.5 rounded-lg text-xs font-semibold text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 border border-slate-700 transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
        },
        "Reset"
      ),
      React.createElement(
        "button",
        {
          type: "submit",
          disabled: !hasUnsavedSettings || isSavingSettings,
          className:
            "px-4 py-1.5 rounded-lg text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-500 transition-colors cursor-pointer shadow-xs shadow-indigo-600/30 disabled:opacity-40 disabled:cursor-not-allowed"
        },
        isSavingSettings ? "Saving..." : "Save Changes"
      )
    );

  return React.createElement(
    "form",
    {
      onSubmit: handleSaveSettings,
      className: "max-w-5xl mx-auto space-y-5 pb-12"
    },
    // Page Header Bar
    React.createElement(
      "div",
      {
        className:
          "bg-slate-900/90 border border-slate-800 rounded-2xl px-4 sm:px-6 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 shadow-lg"
      },
      React.createElement(
        "div",
        { className: "flex items-center gap-3 min-w-0" },
        React.createElement(
          "div",
          {
            className:
              "w-9 h-9 rounded-xl bg-gradient-to-br from-indigo-500 to-indigo-700 flex items-center justify-center text-white text-base shadow-md shrink-0"
          },
          "⚙️"
        ),
        React.createElement(
          "div",
          { className: "min-w-0" },
          React.createElement(
            "h2",
            { className: "text-sm sm:text-base font-bold text-white tracking-tight m-0" },
            "Zero Factory Global Settings"
          ),
          React.createElement(
            "p",
            { className: "text-[11px] sm:text-xs text-slate-400 m-0 mt-0.5" },
            "System-wide orchestration limits, automation defaults, profile sync, and observability"
          )
        )
      ),
      renderActionButtons()
    ),

    // Card 1: Orchestration Limits & Timeouts
    React.createElement(
      "section",
      { className: "bg-slate-900/75 border border-slate-800 rounded-2xl overflow-hidden shadow-lg" },
      React.createElement(
        "div",
        { className: "px-4 sm:px-6 py-3.5 border-b border-slate-800 bg-slate-900/60" },
        React.createElement(
          "h3",
          { className: "text-xs sm:text-sm font-bold text-white m-0 flex items-center gap-2" },
          React.createElement("span", null, "⚡"),
          "Orchestration Limits & Timeouts"
        ),
        React.createElement(
          "p",
          { className: "text-[11px] text-slate-400 m-0 mt-0.5" },
          "Concurrency caps, turn budgets, reaper watchdogs, and archive retention applied across all boards."
        )
      ),
      React.createElement(
        "div",
        { className: "p-4 sm:p-6 grid grid-cols-1 md:grid-cols-2 gap-4 sm:gap-5" },
        limitFields.map((field) =>
          React.createElement(
            "div",
            {
              key: field.key,
              className: "space-y-1.5 bg-slate-950/50 border border-slate-800/80 rounded-xl p-3.5"
            },
            React.createElement(
              "label",
              {
                htmlFor: "zf-setting-" + field.key,
                className: "block text-xs font-semibold text-slate-200 tracking-wide"
              },
              field.label
            ),
            React.createElement("input", {
              id: "zf-setting-" + field.key,
              type: "number",
              min: field.min,
              step: field.step,
              className:
                "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-100 placeholder-slate-500 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors",
              value: settingsForm[field.key] ?? field.fallback,
              onChange: (e) => setSettingsForm({ ...settingsForm, [field.key]: e.target.value })
            }),
            React.createElement(
              "p",
              { className: "text-[11px] text-slate-400 m-0 leading-relaxed" },
              field.help
            )
          )
        )
      )
    ),

    // Card 2: Automation & Defaults
    React.createElement(
      "section",
      { className: "bg-slate-900/75 border border-slate-800 rounded-2xl overflow-hidden shadow-lg" },
      React.createElement(
        "div",
        { className: "px-4 sm:px-6 py-3.5 border-b border-slate-800 bg-slate-900/60" },
        React.createElement(
          "h3",
          { className: "text-xs sm:text-sm font-bold text-white m-0 flex items-center gap-2" },
          React.createElement("span", null, "🎛️"),
          "Automation & Defaults"
        ),
        React.createElement(
          "p",
          { className: "text-[11px] text-slate-400 m-0 mt-0.5" },
          "System-wide toggles for memory extraction, dispatcher autostart, and defect reporting."
        )
      ),
      React.createElement(
        "div",
        { className: "divide-y divide-slate-800/80" },
        automationToggles.map((item) =>
          React.createElement(
            "div",
            {
              key: item.key,
              className: "px-4 sm:px-6 py-4 flex items-center justify-between gap-4"
            },
            React.createElement(
              "div",
              { className: "min-w-0" },
              React.createElement(
                "div",
                { className: "flex items-center gap-1.5" },
                React.createElement("span", { className: "text-sm" }, item.icon),
                React.createElement(
                  "span",
                  { className: "text-xs font-semibold text-slate-200 tracking-wide" },
                  item.label
                )
              ),
              React.createElement(
                "p",
                { className: "text-[11px] text-slate-400 m-0 leading-relaxed mt-0.5" },
                item.desc
              )
            ),
            React.createElement(ToggleSwitch, {
              checked: item.checked,
              ariaLabel: item.label,
              onChange: (nextVal) => setSettingsForm({ ...settingsForm, [item.key]: nextVal })
            })
          )
        )
      )
    ),

    // Card 3: Agent Profiles & Skills Sync
    React.createElement(
      "section",
      { className: "bg-slate-900/75 border border-slate-800 rounded-2xl overflow-hidden shadow-lg" },
      React.createElement(
        "div",
        {
          className:
            "px-4 sm:px-6 py-3.5 border-b border-slate-800 bg-slate-900/60 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
        },
        React.createElement(
          "div",
          null,
          React.createElement(
            "h3",
            { className: "text-xs sm:text-sm font-bold text-white m-0 flex items-center gap-2" },
            React.createElement("span", null, "🤖"),
            "Agent Profiles & Skills"
          ),
          React.createElement(
            "p",
            { className: "text-[11px] text-slate-400 m-0 mt-0.5" },
            "Synchronize SOUL.md prompts, skills, and non-secret root model/providers/reasoning settings across zf-orchestrator, zf-goldfish, zf-builder, and zf-reviewer."
          )
        ),
        React.createElement(
          "button",
          {
            type: "button",
            disabled: isSyncingProfiles,
            onClick: handleSyncProfiles,
            className:
              "px-3.5 py-1.5 rounded-lg bg-indigo-600/90 hover:bg-indigo-600 text-white font-semibold text-xs border border-indigo-500/30 inline-flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50 shrink-0 self-start sm:self-auto shadow-xs shadow-indigo-600/20"
          },
          isSyncingProfiles
            ? React.createElement("span", { className: "zfk-spinning text-xs inline-block" }, "⏳")
            : React.createElement("span", { className: "text-xs" }, "🔄"),
          isSyncingProfiles ? "Syncing..." : "Sync Profiles"
        )
      ),
      React.createElement(
        "div",
        { className: "p-4 sm:p-6 space-y-3" },
        React.createElement(
          "p",
          { className: "text-[11px] text-slate-400 m-0 leading-relaxed" },
          "Updates isolated profile templates under ~/.hermes/profiles/ while preserving profile plugins, MCP servers, toolsets, and .env secrets."
        ),
        React.createElement(
          "div",
          { className: "flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-[11px] text-slate-300" },
          React.createElement(
            "label",
            { className: "inline-flex items-center gap-2 cursor-pointer hover:text-white transition-colors" },
            React.createElement("input", {
              type: "checkbox",
              className:
                "h-3.5 w-3.5 rounded border-slate-700 bg-slate-950 text-indigo-600 focus:ring-indigo-500 cursor-pointer",
              checked: Boolean(syncForce),
              onChange: (e) => setSyncForce(e.target.checked)
            }),
            React.createElement("span", null, "Force overwrite config.yaml with defaults")
          ),
          React.createElement(
            "span",
            {
              className:
                "text-[10px] text-slate-400 font-mono bg-slate-950 border border-slate-800 px-2.5 py-1 rounded-md self-start sm:self-auto"
            },
            "hermes zerofactory sync-profiles"
          )
        ),
        syncProfilesResult &&
          React.createElement(
            "div",
            {
              className:
                "text-[11px] px-3 py-2 rounded-lg border " +
                (syncProfilesResult.ok
                  ? "bg-emerald-950/40 border-emerald-800/60 text-emerald-300"
                  : "bg-rose-950/40 border-rose-800/60 text-rose-300")
            },
            (syncProfilesResult.ok ? "✓ " : "✕ ") + syncProfilesResult.message
          )
      )
    ),

    // Bottom Save Footer Bar
    React.createElement(
      "div",
      {
        className:
          "bg-slate-900/80 border border-slate-800 rounded-2xl px-4 sm:px-6 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
      },
      React.createElement(
        "p",
        { className: "text-[11px] text-slate-400 m-0" },
        hasUnsavedSettings
          ? "You have unsaved changes. Click Save Changes to apply them across the dispatcher and agent profiles."
          : "All global settings are saved and active."
      ),
      renderActionButtons()
    )
  );
}

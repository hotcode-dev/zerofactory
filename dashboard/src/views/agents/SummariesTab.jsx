import React, { useState } from "react";
import { timeAgo } from "../../utils/formatters.js";
import { MarkdownView } from "../../components/MarkdownView.jsx";
import { formatCompactTokens } from "../../components/OverviewSummaryStrip.jsx";

function severityBadge(sev) {
  if (sev === "high") return "bg-rose-500/15 text-rose-300 border-rose-500/35";
  if (sev === "low") return "bg-slate-700/40 text-slate-300 border-slate-600/40";
  return "bg-amber-500/15 text-amber-300 border-amber-500/35";
}

function categoryLabel(cat) {
  const map = {
    zerofactory_platform: "Platform",
    repo_workflow: "Repo Workflow",
    deterministic_script: "Deterministic Script",
    prompt_tuning: "Prompt Tuning",
    token_efficiency: "Token Efficiency"
  };
  return map[cat] || cat || "Improvement";
}

export function SummariesTab(props) {
  const {
    selectedBoard = "all",
    summaries = [],
    summariesLoading = false,
    summaryKindFilter = "all",
    setSummaryKindFilter = () => {},
    isRunningOverview = false,
    isRunningAnalytics = false,
    overviewSummaryEnabled = true,
    sessionAnalyticsEnabled = false,
    onRunOverviewNow = () => {},
    onRunAnalyticsNow = () => {},
    onOpenTask = () => {},
    onCreateTaskFromFinding = () => {}
  } = props;

  const [scopeFilter, setScopeFilter] = useState("all"); // all | platform | board
  const [expandedIds, setExpandedIds] = useState({});

  const toggleExpand = (id, defaultOpen) => {
    setExpandedIds((prev) => ({
      ...prev,
      [id]: prev[id] !== undefined ? !prev[id] : !defaultOpen
    }));
  };

  const filteredReports = (summaries || []).filter((r) => {
    if (summaryKindFilter !== "all" && r.kind !== summaryKindFilter) return false;
    return true;
  });

  return React.createElement(
    "div",
    { className: "space-y-4" },
    // Top Control Bar
    React.createElement(
      "div",
      {
        className:
          "bg-slate-900/50 border border-slate-800/80 rounded-xl p-3 flex flex-col lg:flex-row lg:items-center justify-between gap-3"
      },
      React.createElement(
        "div",
        { className: "flex flex-wrap items-center gap-2" },
        // Report Kind Filter Pills
        React.createElement(
          "div",
          { className: "flex items-center gap-1 bg-slate-950 p-1 rounded-lg border border-slate-800 text-xs" },
          [
            { id: "all", label: "All Logs" },
            { id: "overview_summary", label: "📝 Overview" },
            { id: "session_analytics", label: "🔬 AI Analytics" }
          ].map((f) =>
            React.createElement(
              "button",
              {
                key: f.id,
                type: "button",
                onClick: () => setSummaryKindFilter(f.id),
                className:
                  "px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer " +
                  (summaryKindFilter === f.id
                    ? "bg-indigo-600 text-white shadow-xs"
                    : "text-slate-400 hover:text-slate-200")
              },
              f.label
            )
          )
        ),
        // Scope filter for analytics findings
        summaryKindFilter !== "overview_summary" &&
          React.createElement(
            "select",
            {
              className:
                "bg-slate-800 border border-slate-700 rounded-lg px-2.5 h-8 text-xs font-medium text-slate-200 focus:outline-none focus:ring-1 focus:ring-indigo-500 cursor-pointer",
              value: scopeFilter,
              onChange: (e) => setScopeFilter(e.target.value)
            },
            React.createElement("option", { value: "all" }, "All Finding Scopes"),
            React.createElement("option", { value: "platform" }, "Zero Factory Platform"),
            React.createElement("option", { value: "board" }, "Board / Repo Workflow")
          ),
        React.createElement(
          "span",
          { className: "text-[11px] text-slate-500 ml-1" },
          "Overview cron: ",
          React.createElement(
            "strong",
            { className: overviewSummaryEnabled ? "text-emerald-400" : "text-amber-400" },
            overviewSummaryEnabled ? "ON" : "OFF"
          ),
          " · AI Analytics cron: ",
          React.createElement(
            "strong",
            { className: sessionAnalyticsEnabled ? "text-emerald-400" : "text-slate-400" },
            sessionAnalyticsEnabled ? "ON" : "OFF"
          )
        )
      ),
      // Manual Run Triggers
      React.createElement(
        "div",
        { className: "flex flex-wrap items-center gap-2 shrink-0" },
        React.createElement(
          "button",
          {
            type: "button",
            disabled: isRunningOverview,
            onClick: onRunOverviewNow,
            className:
              "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-100 border border-slate-700 transition-colors cursor-pointer disabled:opacity-50"
          },
          isRunningOverview ? React.createElement("span", { className: "zfk-spinning inline-block" }, "⏳") : "📝",
          isRunningOverview ? "Generating..." : "Run Overview (0 tokens)"
        ),
        React.createElement(
          "button",
          {
            type: "button",
            disabled: isRunningAnalytics,
            onClick: () => onRunAnalyticsNow(selectedBoard),
            className:
              "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white border border-indigo-500/50 transition-colors cursor-pointer disabled:opacity-50"
          },
          isRunningAnalytics ? React.createElement("span", { className: "zfk-spinning inline-block" }, "⏳") : "🔬",
          isRunningAnalytics ? "Analyzing Sessions..." : "Run AI Session Analytics"
        )
      )
    ),

    // Reports List
    summariesLoading && filteredReports.length === 0
      ? React.createElement(
          "div",
          { className: "bg-slate-900/30 border border-slate-800 rounded-2xl p-10 text-center text-xs text-slate-400" },
          "Loading summary and analytics logs..."
        )
      : filteredReports.length === 0
        ? React.createElement(
            "div",
            { className: "bg-slate-900/30 border border-dashed border-slate-800 rounded-2xl p-12 text-center space-y-3" },
            React.createElement("div", { className: "text-3xl" }, "📊"),
            React.createElement("h3", { className: "text-sm font-semibold text-slate-200 m-0" }, "No Summary or Analytics Reports Yet"),
            React.createElement(
              "p",
              { className: "text-xs text-slate-500 max-w-md mx-auto m-0" },
              "Run a 0-token Overview Summary or trigger AI Session Analytics to inspect token hotspots, tool errors, and workflow improvements."
            )
          )
        : React.createElement(
            "div",
            { className: "space-y-3" },
            filteredReports.map((rep, idx) => {
              const isOverview = rep.kind === "overview_summary";
              const defaultOpen = idx === 0;
              const isOpen = expandedIds[rep.id] !== undefined ? expandedIds[rep.id] : defaultOpen;
              const stats = rep.stats || {};
              const payload = rep.payload || {};
              const tokens = isOverview ? (stats.tokens || {}) : (stats.overview || {});
              const findings = Array.isArray(payload.findings) ? payload.findings : [];
              const visibleFindings = findings.filter((f) => {
                if (scopeFilter !== "all" && f.scope !== scopeFilter) return false;
                if (selectedBoard && selectedBoard !== "all" && f.scope === "board" && f.board_slug && f.board_slug !== selectedBoard) {
                  return false;
                }
                return true;
              });

              return React.createElement(
                "article",
                {
                  key: rep.id || `${rep.kind}-${idx}`,
                  className: "bg-slate-900/70 border border-slate-800/90 rounded-2xl overflow-hidden shadow-sm"
                },
                // Card Header
                React.createElement(
                  "div",
                  {
                    role: "button",
                    tabIndex: 0,
                    onClick: () => toggleExpand(rep.id, defaultOpen),
                    onKeyDown: (e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        toggleExpand(rep.id, defaultOpen);
                      }
                    },
                    className:
                      "px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 cursor-pointer hover:bg-slate-800/30 transition-colors"
                  },
                  React.createElement(
                    "div",
                    { className: "flex items-start sm:items-center gap-2.5 min-w-0" },
                    React.createElement(
                      "span",
                      {
                        className:
                          "px-2 py-0.5 rounded-full text-[10px] font-bold border shrink-0 " +
                          (isOverview
                            ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/35"
                            : "bg-indigo-500/15 text-indigo-300 border-indigo-500/35")
                      },
                      isOverview ? "📝 Overview (0 tokens)" : "🔬 AI Analytics"
                    ),
                    React.createElement(
                      "span",
                      { className: "px-1.5 py-0.5 rounded text-[10px] font-mono bg-slate-950 text-slate-400 border border-slate-800 shrink-0" },
                      (rep.window_hours || 24) + "h"
                    ),
                    React.createElement(
                      "span",
                      { className: "text-xs font-semibold text-white truncate" },
                      rep.headline || (isOverview ? "Overview Summary" : "AI Session Analytics")
                    )
                  ),
                  React.createElement(
                    "div",
                    { className: "flex items-center gap-2 text-[11px] text-slate-400 shrink-0" },
                    isOverview
                      ? React.createElement(
                          React.Fragment,
                          null,
                          React.createElement("span", { className: "font-mono text-purple-300" }, (stats.scans_count || 0) + " scans"),
                          React.createElement("span", null, "·"),
                          React.createElement("span", { className: "font-mono text-sky-300" }, (stats.cron_runs_count || 0) + " crons"),
                          React.createElement("span", null, "·"),
                          React.createElement("span", { className: "font-mono text-emerald-300" }, formatCompactTokens(tokens.total_tokens || 0) + " tok")
                        )
                      : React.createElement(
                          React.Fragment,
                          null,
                          React.createElement("span", { className: "font-mono text-indigo-300" }, findings.length + " findings"),
                          rep.model && React.createElement("span", { className: "font-mono text-slate-500 hidden md:inline" }, rep.model)
                        ),
                    React.createElement("span", null, "·"),
                    React.createElement("span", null, rep.created_at ? timeAgo(rep.created_at) : ""),
                    React.createElement("span", { className: "text-slate-500 ml-1" }, isOpen ? "▲" : "▼")
                  )
                ),

                // Expanded Body
                isOpen &&
                  React.createElement(
                    "div",
                    { className: "px-4 pb-4 pt-3 border-t border-slate-800/80 bg-slate-950/35 space-y-4" },
                    // Metrics Strip for AI Session Analytics
                    !isOverview &&
                      React.createElement(
                        "div",
                        { className: "grid grid-cols-2 sm:grid-cols-4 gap-2.5" },
                        [
                          { label: "Sessions Analyzed", val: tokens.total_sessions || 0, cls: "text-white" },
                          { label: "Total Tokens", val: formatCompactTokens(tokens.total_tokens || 0), cls: "text-emerald-300" },
                          { label: "Cache Hit Rate", val: (tokens.cache_hit_pct ?? 0) + "%", cls: "text-sky-300" },
                          { label: "Improvements Found", val: findings.length, cls: "text-indigo-300" }
                        ].map((m) =>
                          React.createElement(
                            "div",
                            { key: m.label, className: "bg-slate-900/70 border border-slate-800 rounded-xl px-3 py-2" },
                            React.createElement("div", { className: "text-base font-bold font-mono " + m.cls }, m.val),
                            React.createElement("div", { className: "text-[10px] text-slate-400 mt-0.5" }, m.label)
                          )
                        )
                      ),

                    // Markdown Summary with Clickable Task Links
                    rep.summary_markdown &&
                      React.createElement(
                        "div",
                        { className: "bg-slate-900/50 border border-slate-800/70 rounded-xl p-3.5 text-xs" },
                        React.createElement(MarkdownView, {
                          content: rep.summary_markdown,
                          onTaskClick: onOpenTask
                        })
                      ),

                    // Improvement Findings (AI Session Analytics)
                    !isOverview && visibleFindings.length > 0 &&
                      React.createElement(
                        "div",
                        { className: "space-y-2.5" },
                        React.createElement(
                          "h4",
                          { className: "text-xs font-bold text-slate-200 m-0 flex items-center gap-2" },
                          "💡 Actionable Improvements (" + visibleFindings.length + ")"
                        ),
                        React.createElement(
                          "div",
                          { className: "grid grid-cols-1 lg:grid-cols-2 gap-3" },
                          visibleFindings.map((f, fIdx) =>
                            React.createElement(
                              "div",
                              {
                                key: f.id || fIdx,
                                className: "bg-slate-900/80 border border-slate-800 rounded-xl p-3.5 flex flex-col justify-between gap-3"
                              },
                              React.createElement(
                                "div",
                                { className: "space-y-2" },
                                React.createElement(
                                  "div",
                                  { className: "flex flex-wrap items-center gap-1.5" },
                                  React.createElement(
                                    "span",
                                    { className: "px-2 py-0.5 rounded-full text-[10px] font-bold uppercase border " + severityBadge(f.severity) },
                                    f.severity || "medium"
                                  ),
                                  React.createElement(
                                    "span",
                                    {
                                      className:
                                        "px-2 py-0.5 rounded-full text-[10px] font-semibold border " +
                                        (f.scope === "board"
                                          ? "bg-purple-500/15 text-purple-300 border-purple-500/35"
                                          : "bg-sky-500/15 text-sky-300 border-sky-500/35")
                                    },
                                    f.scope === "board"
                                      ? "Board: " + (f.board_slug || "repo")
                                      : "Zero Factory Platform"
                                  ),
                                  React.createElement(
                                    "span",
                                    { className: "px-2 py-0.5 rounded-full text-[10px] font-medium bg-slate-800 text-slate-300 border border-slate-700" },
                                    categoryLabel(f.category)
                                  )
                                ),
                                React.createElement("h5", { className: "text-xs font-bold text-white m-0" }, f.title),
                                f.problem &&
                                  React.createElement("p", { className: "text-[11px] text-slate-300 m-0 leading-relaxed" }, React.createElement("strong", { className: "text-slate-200" }, "Problem: "), f.problem),
                                f.evidence &&
                                  React.createElement("p", { className: "text-[11px] text-slate-400 m-0 leading-relaxed" }, React.createElement("strong", { className: "text-slate-300" }, "Evidence: "), f.evidence),
                                f.suggested_fix &&
                                  React.createElement("p", { className: "text-[11px] text-emerald-300/90 m-0 leading-relaxed" }, React.createElement("strong", { className: "text-emerald-200" }, "Suggested Fix: "), f.suggested_fix)
                              ),
                              React.createElement(
                                "div",
                                { className: "flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/80" },
                                React.createElement(
                                  "div",
                                  { className: "flex flex-wrap items-center gap-1" },
                                  (f.task_ids || []).map((tid) =>
                                    React.createElement(
                                      "button",
                                      {
                                        key: tid,
                                        type: "button",
                                        onClick: () => onOpenTask(tid),
                                        className:
                                          "px-1.5 py-0.5 rounded font-mono text-[10px] font-semibold bg-indigo-500/15 hover:bg-indigo-500/30 text-indigo-300 border border-indigo-500/35 cursor-pointer"
                                      },
                                      tid
                                    )
                                  )
                                ),
                                React.createElement(
                                  "button",
                                  {
                                    type: "button",
                                    onClick: () => onCreateTaskFromFinding(f),
                                    className:
                                      "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-xs transition-colors cursor-pointer shrink-0"
                                  },
                                  "+ Create Task"
                                )
                              )
                            )
                          )
                        )
                      )
                  )
              );
            })
          )
  );
}

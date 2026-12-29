import React from "react";
import { timeAgo } from "../utils/formatters.js";

export function formatCompactTokens(n) {
  const num = Number(n) || 0;
  if (num >= 1e9) return (num / 1e9).toFixed(2) + "B";
  if (num >= 1e6) return (num / 1e6).toFixed(2) + "M";
  if (num >= 1e3) return (num / 1e3).toFixed(1) + "k";
  return String(num);
}

const BUCKET_META = [
  { key: "needs_human", label: "Needs Human", icon: "🙋", badgeCls: "bg-amber-500/15 text-amber-300 border-amber-500/30" },
  { key: "completed", label: "Completed", icon: "✅", badgeCls: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30" },
  { key: "running", label: "Running", icon: "⚡", badgeCls: "bg-sky-500/15 text-sky-300 border-sky-500/30" },
  { key: "created", label: "New Tasks", icon: "✨", badgeCls: "bg-indigo-500/15 text-indigo-300 border-indigo-500/30" }
];

function analyticsSeverityCls(sev) {
  if (sev === "high") return "bg-rose-500/15 text-rose-300 border-rose-500/35";
  if (sev === "low") return "bg-slate-700/40 text-slate-300 border-slate-600/40";
  return "bg-amber-500/15 text-amber-300 border-amber-500/35";
}

export function OverviewSummaryStrip(props) {
  const {
    enabled = true,
    report = null,
    expanded = false,
    setExpanded = () => {},
    isRunning = false,
    onRunNow = () => {},
    onOpenSummariesTab = () => {},
    onOpenTask = () => {},
    analyticsImprovements = null,
    analyticsExpanded = false,
    setAnalyticsExpanded = () => {},
    onOpenAnalyticsTab = () => {},
    onCreateTaskFromFinding = () => {},
    onRequestFeatureFromFinding = () => {}
  } = props;

  const improvementFindings =
    analyticsImprovements && Array.isArray(analyticsImprovements.findings)
      ? analyticsImprovements.findings
      : [];
  const hasImprovements = improvementFindings.length > 0;
  const hasHighSeverity = improvementFindings.some((f) => f && f.severity === "high");

  if (!enabled && !hasImprovements) return null;

  const stats = (report && report.stats) || {};
  const tokens = stats.tokens || {};
  const payload = (report && report.payload) || {};
  const buckets = payload.buckets || {};
  const bucketTotals = payload.bucket_totals || {};
  const windowHours = (report && report.window_hours) || stats.window_hours || 24;
  const scansCount = stats.scans_count || 0;
  const cronRunsCount = stats.cron_runs_count || 0;
  const totalTokens = tokens.total_tokens || 0;
  const tokenTooltip =
    `Input: ${formatCompactTokens(tokens.input_tokens || 0)} · ` +
    `Output: ${formatCompactTokens(tokens.output_tokens || 0)} · ` +
    `Cache Read: ${formatCompactTokens(tokens.cache_read_tokens || 0)} · ` +
    `Reasoning: ${formatCompactTokens(tokens.reasoning_tokens || 0)}` +
    (report && report.tokens_scope === "global" && report.board_scope && report.board_scope !== "all"
      ? " (global across profiles)"
      : "");

  const byProfile = stats.tokens_by_profile || {};

  return React.createElement(
    "section",
    {
      id: "zf-overview-summary-strip",
      className:
        "bg-slate-900/70 backdrop-blur-md border border-slate-800/90 rounded-2xl overflow-hidden shadow-sm transition-all"
    },
    // Compact Top Row (Overview Summary)
    enabled &&
      React.createElement(
      "div",
      {
        className:
          "px-3.5 sm:px-4 py-2.5 flex flex-col lg:flex-row lg:items-center justify-between gap-2.5"
      },
      // Left: Icon + Window + Headline + Stats Pills
      React.createElement(
        "div",
        { className: "flex flex-wrap items-center gap-2 min-w-0 flex-1" },
        React.createElement(
          "button",
          {
            type: "button",
            onClick: () => setExpanded(!expanded),
            className:
              "inline-flex items-center gap-1.5 text-xs font-bold text-white hover:text-indigo-300 transition-colors cursor-pointer shrink-0",
            title: expanded ? "Collapse overview summary" : "Expand overview summary with task links"
          },
          React.createElement("span", null, "📝"),
          "Overview",
          React.createElement(
            "span",
            { className: "px-1.5 py-0.5 rounded-md text-[10px] font-mono bg-indigo-500/15 text-indigo-300 border border-indigo-500/30" },
            windowHours + "h"
          )
        ),
        // Compact Stat Pills (Scans, Cron Runs, Tokens)
        React.createElement(
          "div",
          { className: "flex flex-wrap items-center gap-1.5" },
          React.createElement(
            "span",
            {
              className:
                "inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-950/80 text-purple-300 border border-purple-500/30 tabular-nums",
              title: "Improvement scanner + PO ideation runs in window"
            },
            "🔎 " + scansCount + " scans"
          ),
          React.createElement(
            "span",
            {
              className:
                "inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-950/80 text-sky-300 border border-sky-500/30 tabular-nums",
              title: "Meaningful automation cron runs in window (excludes 30s watchdog ticks)"
            },
            "⏰ " + cronRunsCount + " cron runs"
          ),
          React.createElement(
            "span",
            {
              className:
                "inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-950/80 text-emerald-300 border border-emerald-500/30 tabular-nums",
              title: tokenTooltip
            },
            "🪙 " + formatCompactTokens(totalTokens) + " tokens",
            report && report.tokens_scope === "global" && report.board_scope && report.board_scope !== "all"
              ? React.createElement("span", { className: "text-[9px] text-slate-400 font-normal" }, "(all)")
              : null
          )
        ),
        // Concise Headline
        report && report.headline &&
          React.createElement(
            "span",
            { className: "text-xs text-slate-300 truncate min-w-0 hidden xl:inline" },
            report.headline
          )
      ),
      // Right: Timestamp + Actions
      React.createElement(
        "div",
        { className: "flex items-center gap-1.5 shrink-0 flex-wrap justify-end" },
        report && report.created_at &&
          React.createElement(
            "span",
            { className: "text-[11px] text-slate-500 mr-1 hidden sm:inline" },
            report.id ? "Updated " + timeAgo(report.created_at) : "Live preview"
          ),
        React.createElement(
          "button",
          {
            type: "button",
            disabled: isRunning,
            onClick: onRunNow,
            className:
              "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition-colors cursor-pointer disabled:opacity-50",
            title: "Run deterministic Overview Summary now (0 LLM tokens)"
          },
          isRunning ? React.createElement("span", { className: "zfk-spinning inline-block" }, "⏳") : "↻",
          isRunning ? "Running..." : "Refresh"
        ),
        React.createElement(
          "button",
          {
            type: "button",
            onClick: onOpenSummariesTab,
            className:
              "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-slate-800/80 hover:bg-slate-700 text-indigo-300 border border-slate-700/80 transition-colors cursor-pointer",
            title: "Open Agents -> Summaries log & AI Session Analytics"
          },
          "Logs →"
        ),
        React.createElement(
          "button",
          {
            type: "button",
            "aria-expanded": expanded,
            onClick: () => setExpanded(!expanded),
            className:
              "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-indigo-600/20 hover:bg-indigo-600/35 text-indigo-200 border border-indigo-500/40 transition-colors cursor-pointer"
          },
          expanded ? "Hide ▲" : "Details ▼"
        )
      )
    ),

    // Expanded Body: Task Links Grouped by Bucket + Token Breakdown
    enabled && expanded &&
      React.createElement(
        "div",
        { className: "px-4 pb-4 pt-3 border-t border-slate-800/80 bg-slate-950/40 space-y-3.5" },
        // Token breakdown row
        React.createElement(
          "div",
          { className: "flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400 bg-slate-900/70 border border-slate-800/80 rounded-xl px-3 py-2" },
          React.createElement(
            "div",
            { className: "flex flex-wrap items-center gap-3" },
            React.createElement("span", { className: "font-semibold text-slate-200" }, "Token Breakdown:"),
            React.createElement("span", null, "In: ", React.createElement("strong", { className: "text-slate-200 font-mono" }, formatCompactTokens(tokens.input_tokens || 0))),
            React.createElement("span", null, "Out: ", React.createElement("strong", { className: "text-slate-200 font-mono" }, formatCompactTokens(tokens.output_tokens || 0))),
            React.createElement("span", null, "Cache Read: ", React.createElement("strong", { className: "text-sky-300 font-mono" }, formatCompactTokens(tokens.cache_read_tokens || 0))),
            React.createElement("span", null, "Reasoning: ", React.createElement("strong", { className: "text-purple-300 font-mono" }, formatCompactTokens(tokens.reasoning_tokens || 0))),
            React.createElement("span", null, "Sessions: ", React.createElement("strong", { className: "text-slate-200 font-mono" }, tokens.session_count || 0))
          ),
          Object.keys(byProfile).length > 0 &&
            React.createElement(
              "div",
              { className: "flex flex-wrap items-center gap-2" },
              Object.entries(byProfile).map(([prof, pStats]) =>
                React.createElement(
                  "span",
                  {
                    key: prof,
                    className: "px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 font-mono text-[10px] text-slate-300"
                  },
                  prof.replace("zf-", "") + ": " + formatCompactTokens((pStats && pStats.total_tokens) || 0)
                )
              )
            )
        ),

        // Task Buckets Grid with Clickable Task Links
        React.createElement(
          "div",
          { className: "grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3" },
          BUCKET_META.map((bm) => {
            const items = buckets[bm.key] || [];
            const total = bucketTotals[bm.key] ?? items.length;
            return React.createElement(
              "div",
              {
                key: bm.key,
                className: "bg-slate-900/70 border border-slate-800/80 rounded-xl p-3 space-y-2"
              },
              React.createElement(
                "div",
                { className: "flex items-center justify-between gap-2" },
                React.createElement(
                  "span",
                  { className: "text-xs font-bold text-slate-200 flex items-center gap-1.5" },
                  bm.icon,
                  " ",
                  bm.label
                ),
                React.createElement(
                  "span",
                  { className: "px-2 py-0.5 rounded-full text-[10px] font-bold border " + bm.badgeCls },
                  total
                )
              ),
              items.length === 0
                ? React.createElement("p", { className: "text-[11px] text-slate-500 m-0 italic" }, "None in this window")
                : React.createElement(
                    "ul",
                    { className: "space-y-1.5 m-0 p-0 list-none" },
                    items.slice(0, 6).map((t) =>
                      React.createElement(
                        "li",
                        { key: t.id, className: "flex items-start gap-1.5 text-[11px] leading-snug" },
                        React.createElement(
                          "button",
                          {
                            type: "button",
                            onClick: () => onOpenTask(t.id),
                            className:
                              "text-left text-indigo-300 hover:text-indigo-200 hover:underline font-mono shrink-0 cursor-pointer",
                            title: "Open " + t.id
                          },
                          t.id
                        ),
                        React.createElement(
                          "button",
                          {
                            type: "button",
                            onClick: () => onOpenTask(t.id),
                            className: "text-left text-slate-200 hover:text-white truncate cursor-pointer min-w-0 flex-1",
                            title: t.title
                          },
                          t.title
                        )
                      )
                    ),
                    total > 6 &&
                      React.createElement(
                        "li",
                        { className: "text-[10px] text-slate-500 pt-0.5" },
                        "+" + (total - 6) + " more — ",
                        React.createElement(
                          "button",
                          {
                            type: "button",
                            onClick: onOpenSummariesTab,
                            className: "text-indigo-400 hover:underline cursor-pointer"
                          },
                          "view all in Summaries"
                        )
                      )
                  )
            );
          })
        )
      ),

    // AI Session Analytics Strip (only shown when improvements are available)
    hasImprovements &&
      React.createElement(
        "div",
        {
          id: "zf-ai-analytics-strip",
          className:
            (enabled ? "border-t border-indigo-500/25 " : "") +
            "bg-indigo-950/20"
        },
        React.createElement(
          "div",
          {
            className:
              "px-3.5 sm:px-4 py-2 flex flex-col lg:flex-row lg:items-center justify-between gap-2"
          },
          React.createElement(
            "div",
            { className: "flex flex-wrap items-center gap-2 min-w-0 flex-1" },
            React.createElement(
              "button",
              {
                type: "button",
                onClick: () => setAnalyticsExpanded(!analyticsExpanded),
                className:
                  "inline-flex items-center gap-1.5 text-xs font-bold text-indigo-200 hover:text-white transition-colors cursor-pointer shrink-0",
                title: analyticsExpanded
                  ? "Collapse AI Analytics improvements"
                  : "Expand AI Analytics improvements"
              },
              React.createElement("span", null, "🔬"),
              "AI Analytics"
            ),
            React.createElement(
              "span",
              {
                className:
                  "inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold border tabular-nums shrink-0 " +
                  (hasHighSeverity
                    ? "bg-amber-500/15 text-amber-200 border-amber-500/40"
                    : "bg-indigo-500/15 text-indigo-200 border-indigo-500/40")
              },
              "💡 " +
                improvementFindings.length +
                (improvementFindings.length === 1 ? " improvement" : " improvements")
            ),
            improvementFindings[0] && improvementFindings[0].title &&
              React.createElement(
                "span",
                { className: "text-xs text-slate-300 truncate min-w-0 hidden md:inline" },
                improvementFindings[0].title
              )
          ),
          React.createElement(
            "div",
            { className: "flex items-center gap-1.5 shrink-0 flex-wrap justify-end" },
            analyticsImprovements && analyticsImprovements.created_at &&
              React.createElement(
                "span",
                { className: "text-[11px] text-slate-500 mr-1 hidden sm:inline" },
                "Updated " + timeAgo(analyticsImprovements.created_at)
              ),
            React.createElement(
              "button",
              {
                type: "button",
                onClick: onOpenAnalyticsTab,
                className:
                  "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-slate-800/80 hover:bg-slate-700 text-indigo-300 border border-slate-700/80 transition-colors cursor-pointer",
                title: "Open Agents -> Summaries (AI Analytics)"
              },
              "AI Logs →"
            ),
            React.createElement(
              "button",
              {
                type: "button",
                "aria-expanded": analyticsExpanded,
                onClick: () => setAnalyticsExpanded(!analyticsExpanded),
                className:
                  "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-indigo-600/25 hover:bg-indigo-600/40 text-indigo-100 border border-indigo-500/40 transition-colors cursor-pointer"
              },
              analyticsExpanded ? "Hide ▲" : "Review ▼"
            )
          )
        ),

        analyticsExpanded &&
          React.createElement(
            "div",
            { className: "px-4 pb-4 pt-3 border-t border-indigo-500/20 bg-slate-950/45 space-y-2.5" },
            React.createElement(
              "div",
              { className: "grid grid-cols-1 lg:grid-cols-2 gap-2.5" },
              improvementFindings.slice(0, 6).map((f, fIdx) =>
                React.createElement(
                  "div",
                  {
                    key: f.id || fIdx,
                    className: "bg-slate-900/80 border border-slate-800 rounded-xl p-3 flex flex-col justify-between gap-2.5"
                  },
                  React.createElement(
                    "div",
                    { className: "space-y-1.5" },
                    React.createElement(
                      "div",
                      { className: "flex flex-wrap items-center gap-1.5" },
                      React.createElement(
                        "span",
                        {
                          className:
                            "px-1.5 py-0.5 rounded-full text-[10px] font-bold uppercase border " +
                            analyticsSeverityCls(f.severity)
                        },
                        f.severity || "medium"
                      ),
                      React.createElement(
                        "span",
                        {
                          className:
                            "px-1.5 py-0.5 rounded-full text-[10px] font-semibold border " +
                            (f.scope === "board"
                              ? "bg-purple-500/15 text-purple-300 border-purple-500/35"
                              : "bg-sky-500/15 text-sky-300 border-sky-500/35")
                        },
                        f.scope === "board"
                          ? "Board: " + (f.board_slug || f.report_board || "repo")
                          : "Platform"
                      )
                    ),
                    React.createElement("div", { className: "text-xs font-semibold text-white leading-snug" }, f.title),
                    f.suggested_fix &&
                      React.createElement(
                        "p",
                        { className: "text-[11px] text-emerald-300/90 m-0 leading-relaxed line-clamp-2" },
                        f.suggested_fix
                      )
                  ),
                  React.createElement(
                    "div",
                    { className: "flex flex-wrap items-center justify-end gap-1.5 pt-2 border-t border-slate-800/80" },
                    f.created_task_id &&
                      React.createElement(
                        "button",
                        {
                          type: "button",
                          onClick: () => onOpenTask(f.created_task_id),
                          className:
                            "inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-mono font-semibold bg-emerald-500/15 hover:bg-emerald-500/30 text-emerald-300 border border-emerald-500/35 cursor-pointer"
                        },
                        "✓ " + f.created_task_id
                      ),
                    f.issue_url &&
                      React.createElement(
                        "a",
                        {
                          href: f.issue_url,
                          target: "_blank",
                          rel: "noopener noreferrer",
                          className:
                            "inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-semibold bg-sky-500/15 hover:bg-sky-500/30 text-sky-300 border border-sky-500/35"
                        },
                        "🐙 Issue"
                      ),
                    f.scope === "platform" && !f.issue_url &&
                      React.createElement(
                        "button",
                        {
                          type: "button",
                          onClick: () => onRequestFeatureFromFinding(f, f.report_board || f.board_slug || null),
                          className:
                            "inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-semibold bg-slate-800 hover:bg-slate-700 text-sky-300 border border-sky-500/40 cursor-pointer"
                        },
                        "🐙 Request Feature"
                      ),
                    !f.created_task_id &&
                      React.createElement(
                        "button",
                        {
                          type: "button",
                          onClick: () => onCreateTaskFromFinding(f),
                          className:
                            "inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-semibold bg-indigo-600 hover:bg-indigo-500 text-white cursor-pointer"
                        },
                        "+ Create Task"
                      )
                  )
                )
              )
            ),
            improvementFindings.length > 6 &&
              React.createElement(
                "div",
                { className: "text-[11px] text-slate-400 text-right" },
                "+" + (improvementFindings.length - 6) + " more — ",
                React.createElement(
                  "button",
                  {
                    type: "button",
                    onClick: onOpenAnalyticsTab,
                    className: "text-indigo-400 hover:underline cursor-pointer"
                  },
                  "view all in AI Analytics"
                )
              )
          )
      )
  );
}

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

export function OverviewSummaryStrip(props) {
  const {
    enabled = true,
    report = null,
    expanded = false,
    setExpanded = () => {},
    isRunning = false,
    onRunNow = () => {},
    onOpenSummariesTab = () => {},
    onOpenTask = () => {}
  } = props;

  if (!enabled) return null;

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
    // Compact Top Row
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
    expanded &&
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
      )
  );
}

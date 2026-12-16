import React from "react";
import { renderPrIcon } from "../utils/icons.js";

export function StatsBar(props) {
  const { stats, prFilter, setPrFilter } = props;
  if (!stats) return null;
  const cardClass =
    "shrink-0 min-w-[136px] sm:min-w-0 snap-start bg-slate-900/60 backdrop-blur-md border border-slate-800/80 hover:border-slate-700/80 rounded-xl p-3 flex items-center gap-3 shadow-sm transition-all duration-150";
  return (
    React.createElement(
      "div",
      {
        className:
          "flex overflow-x-auto snap-x snap-mandatory gap-2 pb-1 -mx-1 px-1 zfk-no-scrollbar sm:mx-0 sm:px-0 sm:pb-0 sm:grid sm:grid-cols-3 lg:grid-cols-5 sm:gap-3"
      },
      React.createElement(
        "div",
        { className: cardClass },
        React.createElement("div", { className: "w-9 h-9 rounded-lg flex items-center justify-center text-base shrink-0 bg-indigo-500/15 text-indigo-400" }, "📊"),
        React.createElement(
          "div",
          { className: "flex flex-col min-w-0" },
          React.createElement("span", { className: "text-lg font-bold text-white tracking-tight leading-none tabular-nums" }, stats.total || 0),
          React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate mt-1" }, "Total Tasks")
        )
      ),
      React.createElement(
        "div",
        { className: cardClass },
        React.createElement("div", { className: "w-9 h-9 rounded-lg flex items-center justify-center text-base shrink-0 bg-amber-500/15 text-amber-400" }, "⚡"),
        React.createElement(
          "div",
          { className: "flex flex-col min-w-0" },
          React.createElement("span", { className: "text-lg font-bold text-white tracking-tight leading-none tabular-nums" }, (stats.columns && stats.columns.running) || 0),
          React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate mt-1" }, "In Progress")
        )
      ),
      React.createElement(
        "div",
        { className: cardClass },
        React.createElement("div", { className: "w-9 h-9 rounded-lg flex items-center justify-center text-base shrink-0 bg-rose-500/15 text-rose-400" }, "🛑"),
        React.createElement(
          "div",
          { className: "flex flex-col min-w-0" },
          React.createElement("span", { className: "text-lg font-bold text-white tracking-tight leading-none tabular-nums" }, (stats.columns && stats.columns.blocked) || 0),
          React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate mt-1" }, "Blocked")
        )
      ),
      React.createElement(
        "div",
        { className: cardClass },
        React.createElement("div", { className: "w-9 h-9 rounded-lg flex items-center justify-center text-base shrink-0 bg-purple-500/15 text-purple-400" }, "✅"),
        React.createElement(
          "div",
          { className: "flex flex-col min-w-0" },
          React.createElement("span", { className: "text-lg font-bold text-white tracking-tight leading-none tabular-nums" }, (stats.columns && stats.columns.done) || 0),
          React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate mt-1" }, "Completed")
        )
      ),
      React.createElement(
        "button",
        {
          type: "button",
          "aria-pressed": prFilter === "has_pr",
          className:
            cardClass +
            " text-left min-h-[44px] cursor-pointer " +
            (prFilter === "has_pr" ? "ring-1 ring-purple-500/50 bg-purple-950/20" : ""),
          onClick: () => setPrFilter && setPrFilter(prFilter === "has_pr" ? "all" : "has_pr"),
          title: "Filter by tasks with Pull Requests"
        },
        React.createElement("div", { className: "w-9 h-9 rounded-lg flex items-center justify-center text-base shrink-0 bg-purple-500/15 text-purple-400" }, renderPrIcon("w-4 h-4 text-purple-400")),
        React.createElement(
          "div",
          { className: "flex flex-col min-w-0" },
          React.createElement("span", { className: "text-lg font-bold text-white tracking-tight leading-none tabular-nums" }, stats.pr_count || 0),
          React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate mt-1" }, "Pull Requests")
        )
      )
    )
  );
}

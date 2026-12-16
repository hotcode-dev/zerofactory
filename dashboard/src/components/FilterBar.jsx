import React from "react";
import { renderPrIcon } from "../utils/icons.js";

export function FilterBar(props) {
  const {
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
    onSyncIssues
  } = props;

  const [mobileFiltersOpen, setMobileFiltersOpen] = React.useState(false);

  const activeFilterCount =
    (assigneeFilter && assigneeFilter !== "all" ? 1 : 0) +
    (priorityFilter && priorityFilter !== "all" ? 1 : 0) +
    (prFilter && prFilter !== "all" ? 1 : 0);

  return (
    React.createElement(
      "div",
      { className: "flex flex-col md:flex-row md:flex-wrap md:items-center justify-between gap-3 bg-slate-900/40 backdrop-blur-sm border border-slate-800/70 p-3 rounded-xl" },
      // Search + Mobile Filters Toggle Row
      React.createElement(
        "div",
        { className: "flex items-center gap-2 w-full md:w-auto" },
        React.createElement(
          "div",
          { className: "flex items-center gap-2 bg-slate-950/60 border border-slate-800 focus-within:border-indigo-500/80 focus-within:ring-1 focus-within:ring-indigo-500/40 rounded-lg px-3 py-2 min-h-[44px] md:min-h-[36px] flex-1 md:flex-initial md:w-80 transition-all" },
          React.createElement("span", { className: "text-xs text-slate-400 shrink-0", "aria-hidden": "true" }, "🔍"),
          React.createElement("input", {
            type: "search",
            enterKeyHint: "search",
            "aria-label": "Search tasks",
            className: "bg-transparent border-0 text-xs text-slate-100 placeholder-slate-400 outline-none w-full",
            placeholder: "Search tasks, ID or PR...",
            value: searchQuery,
            onChange: (e) => setSearchQuery(e.target.value)
          }),
          searchQuery &&
            React.createElement(
              "button",
              {
                type: "button",
                "aria-label": "Clear search",
                onClick: () => setSearchQuery(""),
                className: "text-slate-400 hover:text-white px-2 py-1 text-xs cursor-pointer shrink-0"
              },
              "✕"
            )
        ),
        React.createElement(
          "button",
          {
            type: "button",
            "aria-expanded": mobileFiltersOpen,
            onClick: () => setMobileFiltersOpen((prev) => !prev),
            className:
              "md:hidden inline-flex items-center justify-center gap-2 px-3 py-2 min-h-[44px] rounded-lg text-xs font-semibold border transition-colors cursor-pointer shrink-0 " +
              (mobileFiltersOpen || activeFilterCount > 0
                ? "bg-indigo-600/20 text-indigo-200 border-indigo-500/50"
                : "bg-slate-800/80 text-slate-200 border-slate-700/80")
          },
          "Filters",
          activeFilterCount > 0 &&
            React.createElement(
              "span",
              { className: "px-2 py-0.5 rounded-full text-[10px] font-bold bg-indigo-600 text-white" },
              activeFilterCount
            )
        )
      ),
      // Filter Groups (always visible on md+, collapsible drawer on mobile)
      React.createElement(
        "div",
        {
          className:
            (mobileFiltersOpen ? "flex" : "hidden md:flex") +
            " flex-wrap items-center gap-3 w-full md:w-auto md:flex-1 md:justify-end"
        },
        React.createElement(
          "div",
          { className: "flex items-center gap-2 flex-wrap" },
          React.createElement("span", { className: "text-xs text-slate-400 mr-1" }, "Role:"),
          [
            { id: "all", label: "All" },
            { id: "zf-orchestrator", label: "Orchestrator" },
            { id: "zf-goldfish", label: "Goldfish" },
            { id: "zf-builder", label: "Builder" },
            { id: "zf-reviewer", label: "Reviewer" },
            { id: "human", label: "Human" },
            { id: "unassigned", label: "Unassigned" }
          ].map((roleObj) =>
            React.createElement(
              "button",
              {
                key: roleObj.id,
                type: "button",
                className:
                  (assigneeFilter === roleObj.id
                    ? "bg-indigo-600 text-white border-indigo-500 shadow-xs"
                    : "bg-slate-800/70 text-slate-300 border-slate-700/60 hover:text-white hover:bg-slate-800") +
                  " px-3 py-2 md:py-1 min-h-[40px] md:min-h-0 rounded-md text-xs font-medium cursor-pointer transition-colors border text-center",
                onClick: () => setAssigneeFilter(roleObj.id)
              },
              roleObj.label
            )
          )
        ),
        React.createElement(
          "div",
          { className: "flex items-center gap-2 flex-wrap" },
          React.createElement("span", { className: "text-xs text-slate-400 mr-1" }, "Prio:"),
          ["all", "P0", "P1", "P2", "P3"].map((prio) =>
            React.createElement(
              "button",
              {
                key: prio,
                type: "button",
                className:
                  (priorityFilter === prio
                    ? "bg-indigo-600 text-white border-indigo-500 shadow-xs"
                    : "bg-slate-800/70 text-slate-300 border-slate-700/60 hover:text-white hover:bg-slate-800") +
                  " px-3 py-2 md:py-1 min-h-[40px] md:min-h-0 rounded-md text-xs font-medium cursor-pointer transition-colors border text-center",
                onClick: () => setPriorityFilter(prio)
              },
              prio
            )
          )
        ),
        React.createElement(
          "div",
          { className: "flex items-center gap-2 flex-wrap" },
          React.createElement("span", { className: "text-xs text-slate-400 mr-1" }, "PR:"),
          [
            { id: "all", label: "All" },
            { id: "has_pr", label: "Has PR" }
          ].map((item) =>
            React.createElement(
              "button",
              {
                key: item.id,
                type: "button",
                className:
                  (prFilter === item.id
                    ? "bg-purple-600 text-white border-purple-500 shadow-xs"
                    : "bg-slate-800/70 text-slate-300 border-slate-700/60 hover:text-white hover:bg-slate-800") +
                  " px-3 py-2 md:py-1 min-h-[40px] md:min-h-0 rounded-md text-xs font-medium cursor-pointer transition-colors border text-center inline-flex items-center gap-2",
                onClick: () => setPrFilter(item.id)
              },
              item.id === "has_pr" && renderPrIcon("w-3 h-3 shrink-0"),
              item.label,
              item.id === "has_pr" &&
                stats &&
                stats.pr_count > 0 &&
                React.createElement(
                  "span",
                  { className: "px-2 py-0.5 rounded-full text-[10px] font-bold bg-purple-950/80 text-purple-200 border border-purple-800/60" },
                  stats.pr_count
                )
            )
          )
        ),
        React.createElement(
          "div",
          { className: "flex items-center gap-3 flex-wrap" },
          onSyncIssues &&
            React.createElement(
              "button",
              {
                type: "button",
                disabled: isSyncingIssues,
                onClick: () => onSyncIssues(),
                className:
                  "px-3 py-2 md:py-1 min-h-[40px] md:min-h-0 rounded-md text-xs font-medium text-slate-200 hover:text-white bg-slate-800/80 hover:bg-slate-700/80 border border-slate-700/80 transition-all flex items-center gap-2 cursor-pointer disabled:opacity-50 shrink-0 shadow-xs",
                title: "Sync open GitHub issues requested for AI investigation into Triage"
              },
              React.createElement(
                "span",
                { className: isSyncingIssues ? "animate-spin inline-block text-xs" : "text-xs" },
                isSyncingIssues ? "🔄" : "🐙"
              ),
              isSyncingIssues ? "Syncing..." : "Sync GitHub Issues"
            ),
          React.createElement(
            "label",
            { className: "flex items-center gap-2 min-h-[40px] md:min-h-0 text-xs text-slate-300 hover:text-white cursor-pointer select-none" },
            React.createElement("input", {
              type: "checkbox",
              className: "w-4 h-4 rounded border-slate-700 bg-slate-950 text-indigo-600 focus:ring-indigo-500 cursor-pointer",
              checked: autoRefresh,
              onChange: (e) => setAutoRefresh(e.target.checked)
            }),
            "Live 10s Poll"
          )
        )
      )
    )
  );
}

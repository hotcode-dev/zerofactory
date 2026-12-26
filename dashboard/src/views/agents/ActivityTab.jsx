import React from "react";
import { AGENT_META } from "../../constants.js";
import { timeAgo } from "../../utils/formatters.js";

function getActionBadge(action) {
  switch (action) {
    case "start":
      return { label: "Dispatched", icon: "🚀", bg: "bg-indigo-500/15 text-indigo-300 border-indigo-500/30" };
    case "worker_done":
      return { label: "Completed", icon: "✅", bg: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30" };
    case "worker_failed":
      return { label: "Worker Failed", icon: "❌", bg: "bg-rose-500/15 text-rose-300 border-rose-500/30" };
    case "worker_timeout":
      return { label: "Timeout", icon: "⏱️", bg: "bg-red-500/15 text-red-300 border-red-500/30" };
    case "worker_lost":
      return { label: "Worker Lost", icon: "⚠️", bg: "bg-amber-500/15 text-amber-300 border-amber-500/30" };
    case "pr_conflict":
      return { label: "Git Conflict", icon: "🛑", bg: "bg-amber-500/15 text-amber-300 border-amber-500/30" };
    case "conflict_fixing":
      return { label: "Fixing Conflict", icon: "🔧", bg: "bg-amber-500/15 text-amber-300 border-amber-500/30" };
    case "conflict_resolved":
      return { label: "Conflict Resolved", icon: "🛠️", bg: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30" };
    case "pr_conflict_failed":
      return { label: "Conflict Failed", icon: "💥", bg: "bg-rose-500/15 text-rose-300 border-rose-500/30" };
    case "conflict_unverifiable":
      return { label: "Conflict Unverifiable", icon: "⚠️", bg: "bg-rose-500/15 text-rose-300 border-rose-500/30" };
    case "pr_opened":
      return { label: "PR Opened", icon: "🔍", bg: "bg-blue-500/15 text-blue-300 border-blue-500/30" };
    case "approved":
      return { label: "PR Approved", icon: "👁️", bg: "bg-purple-500/15 text-purple-300 border-purple-500/30" };
    case "changes_requested":
      return { label: "Changes Req.", icon: "💬", bg: "bg-orange-500/15 text-orange-300 border-orange-500/30" };
    case "merged":
      return { label: "PR Merged", icon: "🎉", bg: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30" };
    case "promote":
      return { label: "Promoted Ready", icon: "⚡", bg: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30" };
    case "unblock":
      return { label: "Unblocked", icon: "🔓", bg: "bg-teal-500/15 text-teal-300 border-teal-500/30" };
    case "move":
      return { label: "Status Move", icon: "📦", bg: "bg-slate-500/15 text-slate-300 border-slate-500/30" };
    case "create":
      return { label: "Created", icon: "✨", bg: "bg-sky-500/15 text-sky-300 border-sky-500/30" };
    case "comment":
      return { label: "Comment", icon: "💬", bg: "bg-violet-500/15 text-violet-300 border-violet-500/30" };
    default:
      return { label: action || "Event", icon: "⚡", bg: "bg-slate-700/40 text-slate-300 border-slate-600/40" };
  }
}

function getActorBadge(actor) {
  const meta = AGENT_META[actor];
  if (meta) {
    return { label: actor, icon: meta.icon, role: meta.role, color: meta.badgeClass };
  }
  return { label: actor || "other", icon: "📦", role: "Other", color: "text-slate-400 bg-slate-700/30 border-slate-600/30" };
}

export function ActivityTab(props) {
  const {
    selectedBoard,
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
    effectiveFilterOptions = { actors: [], actions: [] },
    activityPage = 0,
    setActivityPage = () => {},
    activityLimit = 15,
    expandedActivityId = null,
    setExpandedActivityId = () => {},
    loadTaskDetails = () => {}
  } = props;

  const hasActiveFilters =
    activityActorFilter !== "all" ||
    activityActionFilter !== "all" ||
    Boolean(activitySearchQuery.trim());
  const effectiveTotal = activitiesTotal || effectiveActivities.length;
  const totalPages = Math.ceil(effectiveTotal / activityLimit) || 1;
  const startIdx = effectiveTotal === 0 ? 0 : activityPage * activityLimit + 1;
  const endIdx = Math.min((activityPage + 1) * activityLimit, effectiveTotal);

  const resetFilters = () => {
    setActivityActorFilter("all");
    setActivityActionFilter("all");
    setActivitySearchQuery("");
    setActivityPage(0);
  };

  return React.createElement(
    "div",
    { className: "space-y-4" },
    // Compact single-row stat strip (3 slim metrics — avoids repeating Active Specialists shown above)
    React.createElement(
      "div",
      { className: "grid grid-cols-3 gap-3" },
      React.createElement(
        "div",
        { className: "bg-slate-900/60 border border-slate-800/80 rounded-xl px-3.5 py-2.5 flex items-center gap-3" },
        React.createElement("span", { className: "text-base shrink-0" }, "📋"),
        React.createElement(
          "div",
          { className: "min-w-0 flex items-baseline gap-2 flex-wrap" },
          React.createElement("span", { className: "text-lg font-bold text-white leading-none" }, effectiveStats.total_activities ?? effectiveTotal ?? 0),
          React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate" }, "Total Events")
        )
      ),
      React.createElement(
        "div",
        { className: "bg-slate-900/60 border border-slate-800/80 rounded-xl px-3.5 py-2.5 flex items-center gap-3" },
        React.createElement("span", { className: "text-base shrink-0" }, "🕒"),
        React.createElement(
          "div",
          { className: "min-w-0 flex items-baseline gap-2 flex-wrap" },
          React.createElement("span", { className: "text-lg font-bold text-purple-300 leading-none" }, effectiveStats.actions_today || 0),
          React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate" }, "Past 24h")
        )
      ),
      React.createElement(
        "div",
        { className: "bg-slate-900/60 border border-slate-800/80 rounded-xl px-3.5 py-2.5 flex items-center gap-3" },
        React.createElement("span", { className: "text-base shrink-0" }, "🎯"),
        React.createElement(
          "div",
          { className: "min-w-0 flex items-baseline gap-2 flex-wrap" },
          React.createElement(
            "span",
            { className: "text-lg font-bold text-emerald-300 leading-none" },
            (effectiveStats.action_breakdown && effectiveStats.action_breakdown.worker_done) || 0
          ),
          React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate" }, "Completed")
        )
      )
    ),

    // Interactive Filter & Search Toolbar (Board scope comes from global Header BoardSelector)
    React.createElement(
      "div",
      { className: "bg-slate-900/40 border border-slate-800/80 rounded-xl p-3 flex flex-col lg:flex-row lg:items-center justify-between gap-2.5" },
      React.createElement(
        "div",
        { className: "flex flex-wrap items-center gap-2" },
        // Actor Filter (includes specialist agents + dispatcher/user/other)
        React.createElement(
          "select",
          {
            className: "bg-slate-800 border border-slate-700 rounded-lg px-2.5 h-9 text-xs font-medium text-slate-200 focus:outline-none focus:ring-1 focus:ring-indigo-500 cursor-pointer",
            value: activityActorFilter,
            onChange: (e) => {
              setActivityActorFilter(e.target.value);
              setActivityPage(0);
            }
          },
          React.createElement("option", { value: "all" }, "🤖 All Agents / Actors"),
          (effectiveFilterOptions.actors || []).map((act) =>
            React.createElement("option", { key: act, value: act }, `Actor: ${act}`)
          )
        ),
        // Action Filter
        React.createElement(
          "select",
          {
            className: "bg-slate-800 border border-slate-700 rounded-lg px-2.5 h-9 text-xs font-medium text-slate-200 focus:outline-none focus:ring-1 focus:ring-indigo-500 cursor-pointer",
            value: activityActionFilter,
            onChange: (e) => {
              setActivityActionFilter(e.target.value);
              setActivityPage(0);
            }
          },
          React.createElement("option", { value: "all" }, "⚡ All Event Types"),
          (effectiveFilterOptions.actions || []).map((act) => {
            const b = getActionBadge(act);
            return React.createElement("option", { key: act, value: act }, `${b.icon} ${act} (${b.label})`);
          })
        ),
        hasActiveFilters &&
          React.createElement(
            "button",
            {
              type: "button",
              className: "text-xs font-semibold text-rose-400 hover:text-rose-300 px-2 py-1 rounded hover:bg-rose-950/30 transition-colors cursor-pointer",
              onClick: resetFilters
            },
            "✕ Reset Filters"
          )
      ),
      // Search Input
      React.createElement(
        "div",
        { className: "relative min-w-0 w-full lg:w-64" },
        React.createElement("input", {
          type: "search",
          enterKeyHint: "search",
          className: "w-full bg-slate-800 border border-slate-700 rounded-lg pl-8 pr-7 h-9 text-xs text-slate-200 placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-indigo-500",
          placeholder: "Search details, task ID, title...",
          value: activitySearchQuery,
          onChange: (e) => {
            setActivitySearchQuery(e.target.value);
            setActivityPage(0);
          }
        }),
        React.createElement("span", { className: "absolute left-2.5 top-2 text-slate-500 text-xs pointer-events-none" }, "🔍"),
        activitySearchQuery &&
          React.createElement(
            "button",
            {
              type: "button",
              className: "absolute right-2.5 top-2 text-slate-400 hover:text-slate-200 text-xs cursor-pointer",
              onClick: () => {
                setActivitySearchQuery("");
                setActivityPage(0);
              }
            },
            "✕"
          )
      )
    ),

    // Timeline Feed
    effectiveActivities.length === 0
      ? React.createElement(
          "div",
          { className: "bg-slate-900/30 border border-dashed border-slate-800 rounded-2xl p-12 text-center space-y-3" },
          React.createElement("div", { className: "w-12 h-12 rounded-full bg-slate-800/80 text-indigo-400 flex items-center justify-center text-2xl mx-auto" }, "⚡"),
          React.createElement("h3", { className: "text-sm font-semibold text-slate-200 m-0" }, "No Activity Events Found"),
          React.createElement(
            "p",
            { className: "text-xs text-slate-500 max-w-md mx-auto m-0" },
            hasActiveFilters
              ? "There are no events matching the selected actor, event type, or search query."
              : selectedBoard && selectedBoard !== "all"
                ? `No activity events recorded yet for board '${selectedBoard}'.`
                : "Task dispatches, PR reviews, and lifecycle events will appear here as workers run."
          ),
          hasActiveFilters &&
            React.createElement(
              "button",
              {
                type: "button",
                className: "inline-flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-xs transition-all cursor-pointer",
                onClick: resetFilters
              },
              "Reset All Filters"
            )
        )
      : React.createElement(
          "div",
          { className: "space-y-4" },
          React.createElement(
            "div",
            { className: "relative pl-6 sm:pl-8 border-l-2 border-slate-800/90 space-y-3.5 ml-3" },
            effectiveActivities.map((item) => {
              const actBadge = getActionBadge(item.action);
              const actorBadge = getActorBadge(item.actor);
              const isExpanded = expandedActivityId === item.id;
              const isLongDetails = item.details && item.details.length > 130;

              return React.createElement(
                "div",
                { key: item.id, className: "relative group" },
                // Timeline Node Dot
                React.createElement(
                  "div",
                  {
                    className: `absolute -left-[31px] sm:-left-[39px] top-3.5 w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold border-2 bg-slate-950 shadow-md ${actBadge.bg}`
                  },
                  actBadge.icon
                ),
                // Activity Card
                React.createElement(
                  "div",
                  { className: "bg-slate-900/75 backdrop-blur-md border border-slate-800/90 hover:border-slate-700 rounded-xl p-4 space-y-2.5 shadow-sm transition-all duration-150" },
                  React.createElement(
                    "div",
                    { className: "flex flex-wrap items-center justify-between gap-2" },
                    React.createElement(
                      "div",
                      { className: "flex flex-wrap items-center gap-2" },
                      React.createElement(
                        "span",
                        { className: `inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-lg text-xs font-bold border ${actBadge.bg}` },
                        actBadge.icon,
                        " " + actBadge.label
                      ),
                      React.createElement(
                        "span",
                        { className: `inline-flex items-center gap-1.5 px-2 py-0.5 rounded-lg text-xs font-mono font-bold border ${actorBadge.color}` },
                        actorBadge.icon,
                        " " + actorBadge.label
                      ),
                      item.task_id &&
                        React.createElement(
                          "button",
                          {
                            type: "button",
                            className: "inline-flex items-center gap-1.5 px-2 py-0.5 rounded-lg text-xs font-semibold bg-slate-950 hover:bg-slate-800 text-indigo-300 hover:text-indigo-200 border border-slate-700/80 transition-colors cursor-pointer",
                            onClick: () => loadTaskDetails(item.task_id),
                            title: "Open task details modal"
                          },
                          React.createElement("span", { className: "font-mono font-bold text-indigo-400" }, `#${item.task_id}`),
                          item.task_title &&
                            React.createElement("span", { className: "line-clamp-1 max-w-[260px] sm:max-w-[320px]" }, item.task_title),
                          React.createElement("span", { className: "text-slate-500" }, "↗")
                        ),
                      item.task_priority &&
                        React.createElement(
                          "span",
                          { className: "px-1.5 py-0.5 rounded text-[10px] font-bold font-mono bg-slate-800 text-slate-300 border border-slate-700" },
                          item.task_priority
                        ),
                      item.task_status &&
                        React.createElement(
                          "span",
                          { className: "px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wider bg-slate-800/60 text-slate-400 border border-slate-700/60" },
                          item.task_status
                        )
                    ),
                    React.createElement(
                      "div",
                      { className: "flex items-center gap-2 text-xs text-slate-400 shrink-0" },
                      selectedBoard === "all" &&
                        item.board_slug &&
                        React.createElement(
                          "span",
                          { className: "px-2 py-0.5 rounded text-[11px] font-mono bg-slate-950 text-sky-400 border border-slate-800" },
                          item.board_slug
                        ),
                      React.createElement(
                        "span",
                        {
                          className: "font-medium text-slate-400",
                          title: item.created_at ? new Date(item.created_at * 1000).toLocaleString() : ""
                        },
                        timeAgo(item.created_at)
                      )
                    )
                  ),

                  item.details &&
                    React.createElement(
                      "div",
                      { className: "space-y-1.5" },
                      React.createElement(
                        "div",
                        {
                          className:
                            "bg-slate-950/80 border border-slate-800/90 rounded-lg p-3 text-xs font-mono text-slate-300 leading-relaxed break-words whitespace-pre-wrap " +
                            (!isExpanded && isLongDetails ? "max-h-20 overflow-hidden relative" : "")
                        },
                        item.details,
                        !isExpanded &&
                          isLongDetails &&
                          React.createElement("div", {
                            className: "absolute inset-x-0 bottom-0 h-10 bg-gradient-to-t from-slate-950 to-transparent pointer-events-none"
                          })
                      ),
                      isLongDetails &&
                        React.createElement(
                          "button",
                          {
                            type: "button",
                            className: "text-xs font-semibold text-indigo-400 hover:text-indigo-300 cursor-pointer pt-0.5",
                            onClick: () => setExpandedActivityId(isExpanded ? null : item.id)
                          },
                          isExpanded ? "▲ Collapse details" : "▼ Show full details / trace"
                        )
                    ),

                  React.createElement(
                    "div",
                    { className: "flex items-center justify-between text-xs text-slate-500 pt-1 border-t border-slate-800/60" },
                    React.createElement(
                      "div",
                      { className: "flex items-center gap-3" },
                      React.createElement("span", { className: "text-[11px] text-slate-500 font-mono" }, `Event #${item.id}`),
                      item.task_assignee &&
                        React.createElement("span", { className: "text-[11px] text-slate-400" }, `Assignee: ${item.task_assignee}`)
                    ),
                    item.task_id &&
                      React.createElement(
                        "button",
                        {
                          type: "button",
                          className: "inline-flex items-center gap-1 text-xs font-semibold text-indigo-400 hover:text-indigo-300 transition-colors cursor-pointer",
                          onClick: () => loadTaskDetails(item.task_id)
                        },
                        "Inspect Task ↗"
                      )
                  )
                )
              );
            })
          ),

          // Pagination Controls
          React.createElement(
            "div",
            { className: "bg-slate-900/60 border border-slate-800/80 rounded-xl px-4 py-3 flex flex-col sm:flex-row items-center justify-between gap-3" },
            React.createElement(
              "div",
              { className: "text-xs text-slate-400 font-medium" },
              `Showing ${startIdx}–${endIdx} of ${effectiveTotal} events`
            ),
            React.createElement(
              "div",
              { className: "flex items-center gap-2" },
              React.createElement(
                "button",
                {
                  type: "button",
                  className: "px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-950 border border-slate-700/80 text-slate-300 hover:text-white hover:bg-slate-800 disabled:opacity-40 disabled:cursor-not-allowed transition-all cursor-pointer",
                  disabled: activityPage === 0 || activitiesLoading,
                  onClick: () => setActivityPage((p) => Math.max(0, p - 1))
                },
                "← Previous"
              ),
              React.createElement(
                "span",
                { className: "px-3 py-1 text-xs font-bold font-mono text-indigo-300 bg-indigo-950/60 border border-indigo-700/60 rounded-lg" },
                `Page ${activityPage + 1} of ${totalPages}`
              ),
              React.createElement(
                "button",
                {
                  type: "button",
                  className: "px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-950 border border-slate-700/80 text-slate-300 hover:text-white hover:bg-slate-800 disabled:opacity-40 disabled:cursor-not-allowed transition-all cursor-pointer",
                  disabled: (activityPage + 1) * activityLimit >= effectiveTotal || activitiesLoading,
                  onClick: () => setActivityPage((p) => p + 1)
                },
                "Next →"
              )
            )
          )
        )
  );
}

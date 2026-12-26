import React from "react";
import { AGENT_META } from "../../constants.js";
import { timeAgo } from "../../utils/formatters.js";

export function SessionsTab(props) {
  const {
    selectedBoard,
    boardFilteredSessions = [],
    tasks = [],
    selectedAgent = "all",
    onSelectAgent = () => {},
    sessionsStatusFilter = "all",
    setSessionsStatusFilter = () => {},
    sessionsSearchQuery = "",
    setSessionsSearchQuery = () => {},
    stoppingSessionId = null,
    handleStopTaskSession = () => {},
    loadTaskDetails = () => {}
  } = props;

  const effectiveSessions = boardFilteredSessions.filter((s) => {
    if (selectedAgent !== "all" && s.agent !== selectedAgent) return false;
    if (sessionsStatusFilter !== "all" && s.status !== sessionsStatusFilter) return false;
    if (sessionsSearchQuery.trim()) {
      const q = sessionsSearchQuery.toLowerCase();
      const matchTitle = (s.title || "").toLowerCase().includes(q);
      const matchId = (s.session_id || "").toLowerCase().includes(q);
      const matchModel = (s.model || "").toLowerCase().includes(q);
      const matchAgent = (s.agent || "").toLowerCase().includes(q);
      const matchCwd = (s.cwd || "").toLowerCase().includes(q);
      const matchBoard = (s.board_slug || "").toLowerCase().includes(q);
      if (!matchTitle && !matchId && !matchModel && !matchAgent && !matchCwd && !matchBoard) {
        return false;
      }
    }
    return true;
  });

  const totalCount = boardFilteredSessions.length;
  const finishedCount = boardFilteredSessions.filter((s) => s.status === "finished" && !s.is_active).length;
  const totalTurns = boardFilteredSessions.reduce((acc, s) => acc + (s.turn_count || 0), 0);

  const agentTabs = [
    { id: "all", label: "All Agents", count: totalCount },
    { id: "zf-orchestrator", label: "🧭 Orchestrator", count: boardFilteredSessions.filter((s) => s.agent === "zf-orchestrator").length },
    { id: "zf-goldfish", label: "🐟 Goldfish", count: boardFilteredSessions.filter((s) => s.agent === "zf-goldfish").length },
    { id: "zf-builder", label: "🔨 Builder", count: boardFilteredSessions.filter((s) => s.agent === "zf-builder").length },
    { id: "zf-reviewer", label: "🔍 Reviewer", count: boardFilteredSessions.filter((s) => s.agent === "zf-reviewer").length }
  ];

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
        React.createElement("span", { className: "text-base shrink-0" }, "💬"),
        React.createElement(
          "div",
          { className: "min-w-0 flex items-baseline gap-2 flex-wrap" },
          React.createElement("span", { className: "text-lg font-bold text-white leading-none" }, totalCount),
          React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate" }, "Total Sessions")
        )
      ),
      React.createElement(
        "div",
        { className: "bg-slate-900/60 border border-slate-800/80 rounded-xl px-3.5 py-2.5 flex items-center gap-3" },
        React.createElement("span", { className: "text-base shrink-0" }, "✅"),
        React.createElement(
          "div",
          { className: "min-w-0 flex items-baseline gap-2 flex-wrap" },
          React.createElement("span", { className: "text-lg font-bold text-white leading-none" }, finishedCount),
          React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate" }, "Completed")
        )
      ),
      React.createElement(
        "div",
        { className: "bg-slate-900/60 border border-slate-800/80 rounded-xl px-3.5 py-2.5 flex items-center gap-3" },
        React.createElement("span", { className: "text-base shrink-0" }, "🔄"),
        React.createElement(
          "div",
          { className: "min-w-0 flex items-baseline gap-2 flex-wrap" },
          React.createElement("span", { className: "text-lg font-bold text-amber-300 leading-none" }, totalTurns),
          React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate" }, "Total Turns")
        )
      )
    ),

    // Controls Bar: Agent Pills, Status Filter, Search
    React.createElement(
      "div",
      { className: "flex flex-col md:flex-row md:items-center justify-between gap-3 bg-slate-900/40 p-3 rounded-xl border border-slate-800/80" },
      React.createElement(
        "div",
        { className: "flex items-center gap-1.5 overflow-x-auto pb-1 md:pb-0 zfk-scrollbar" },
        agentTabs.map((tab) =>
          React.createElement(
            "button",
            {
              key: tab.id,
              type: "button",
              className:
                "px-3 py-1.5 rounded-lg text-xs font-medium transition-all cursor-pointer whitespace-nowrap flex items-center gap-1.5 " +
                (selectedAgent === tab.id
                  ? "bg-indigo-600 text-white shadow-xs"
                  : "bg-slate-800/60 hover:bg-slate-800 text-slate-400 hover:text-slate-200 border border-slate-700/60"),
              onClick: () => onSelectAgent(tab.id, { exact: true })
            },
            tab.label,
            React.createElement(
              "span",
              {
                className:
                  "text-[0.625rem] px-1.5 py-0.5 rounded-full " +
                  (selectedAgent === tab.id ? "bg-indigo-700 text-indigo-100" : "bg-slate-700 text-slate-400")
              },
              tab.count
            )
          )
        )
      ),
      React.createElement(
        "div",
        { className: "flex flex-col sm:flex-row sm:items-center gap-2 w-full md:w-auto min-w-0" },
        React.createElement(
          "select",
          {
            className: "bg-slate-800 border border-slate-700 rounded-lg px-2.5 h-9 text-xs text-slate-300 focus:outline-none focus:ring-1 focus:ring-indigo-500 cursor-pointer w-full sm:w-auto min-w-0",
            value: sessionsStatusFilter,
            onChange: (e) => setSessionsStatusFilter(e.target.value)
          },
          React.createElement("option", { value: "all" }, "All Statuses"),
          React.createElement("option", { value: "ongoing" }, "🟢 Ongoing"),
          React.createElement("option", { value: "finished" }, "⚪ Finished")
        ),
        React.createElement("input", {
          type: "search",
          enterKeyHint: "search",
          placeholder: "Search sessions, models, tasks...",
          className: "bg-slate-800 border border-slate-700 rounded-lg px-3 h-9 text-xs text-slate-200 placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-indigo-500 w-full sm:w-56 min-w-0",
          value: sessionsSearchQuery,
          onChange: (e) => setSessionsSearchQuery(e.target.value)
        })
      )
    ),

    // Session Cards Grid
    effectiveSessions.length === 0
      ? React.createElement(
          "div",
          { className: "bg-slate-900/30 border border-dashed border-slate-800 rounded-2xl p-12 text-center" },
          React.createElement("div", { className: "w-12 h-12 rounded-full bg-slate-800/80 flex items-center justify-center text-2xl mx-auto mb-3 text-slate-500" }, "🤖"),
          React.createElement("h3", { className: "text-sm font-semibold text-slate-300" }, "No AI Sessions Found"),
          React.createElement(
            "p",
            { className: "text-xs text-slate-500 mt-1 max-w-sm mx-auto" },
            sessionsSearchQuery || selectedAgent !== "all" || sessionsStatusFilter !== "all"
              ? "No sessions match your filter criteria. Try resetting the filters."
              : selectedBoard && selectedBoard !== "all"
                ? "No AI agent sessions recorded yet for board '" + selectedBoard + "'. Sessions will appear as tasks run on this board."
                : "AI agent sessions will appear here as Orchestrator, Goldfish, Builder, and Reviewer execute tasks."
          )
        )
      : React.createElement(
          "div",
          { className: "grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4" },
          effectiveSessions.map((s) => {
            const isOngoing = s.status === "ongoing" || s.is_active;
            const agentRole = s.agent || "zf-builder";
            const agentMeta = AGENT_META[agentRole] || AGENT_META["zf-builder"];

            const lastUpdateTs = s.last_activity_at || s.ended_at || s.started_at;
            const lastUpdateStr = lastUpdateTs ? timeAgo(lastUpdateTs) : null;
            const lastUpdateFull = lastUpdateTs ? new Date(lastUpdateTs * 1000).toLocaleString() : null;

            let matchedTaskId = s.task_id || null;
            let matchedBoardSlug = s.board_slug || null;
            if (!matchedTaskId) {
              const cwdOrTitle = (s.cwd || "") + " " + (s.title || "");
              const taskMatch = cwdOrTitle.match(/zf-[a-z0-9_-]+/i) || cwdOrTitle.match(/task-[a-z0-9_-]+/i);
              if (taskMatch) {
                matchedTaskId = taskMatch[0];
              }
            }
            if (!matchedBoardSlug && matchedTaskId) {
              const matchedTask = tasks.find((t) => t.id && t.id.toLowerCase() === matchedTaskId.toLowerCase());
              if (matchedTask && matchedTask.board_slug) {
                matchedBoardSlug = matchedTask.board_slug;
              }
            }

            const basePath =
              typeof window !== "undefined" && window.__HERMES_BASE_PATH__
                ? "/" + String(window.__HERMES_BASE_PATH__).replace(/^\/|\/$/g, "")
                : "";
            const chatUrl =
              basePath +
              "/chat?resume=" +
              encodeURIComponent(s.session_id) +
              (s.agent ? "&profile=" + encodeURIComponent(s.agent) : "");

            return React.createElement(
              "div",
              {
                key: s.session_id,
                className: "bg-slate-900/70 backdrop-blur-md border border-slate-800/90 hover:border-slate-700/80 rounded-xl p-4 transition-all duration-150 shadow-sm space-y-3 flex flex-col justify-between"
              },
              React.createElement(
                "div",
                { className: "space-y-2.5" },
                // Card Top Row
                React.createElement(
                  "div",
                  { className: "flex items-center justify-between gap-2" },
                  React.createElement(
                    "div",
                    { className: "flex items-center gap-2" },
                    React.createElement(
                      "span",
                      { className: "inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md text-xs font-semibold border " + agentMeta.badgeClass },
                      agentMeta.icon + " " + (s.agent_label || agentMeta.label)
                    ),
                    React.createElement(
                      "span",
                      { className: "inline-flex items-center gap-1 text-[11px] font-medium " + (isOngoing ? "text-emerald-400" : "text-slate-400") },
                      React.createElement("span", { className: "w-2 h-2 rounded-full " + (isOngoing ? "bg-emerald-400 zfk-pulse-active" : "bg-slate-500") }),
                      isOngoing ? "Ongoing" : "Finished"
                    ),
                    isOngoing &&
                      React.createElement(
                        "button",
                        {
                          type: "button",
                          disabled: stoppingSessionId === (s.session_id || matchedTaskId),
                          className:
                            "inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-semibold bg-rose-950/70 hover:bg-rose-900 text-rose-300 border border-rose-800/80 transition-colors shadow-xs cursor-pointer disabled:opacity-50",
                          title: "Kill / Stop running AI session",
                          onClick: (e) => {
                            e.stopPropagation();
                            handleStopTaskSession(matchedTaskId, s.session_id);
                          }
                        },
                        React.createElement("span", { className: "text-[9px]" }, "⏹"),
                        React.createElement("span", null, stoppingSessionId === (s.session_id || matchedTaskId) ? "Stopping..." : "Stop")
                      )
                  ),
                  React.createElement(
                    "div",
                    { className: "flex flex-col shrink-0", style: { alignItems: "flex-end", textAlign: "right" } },
                    lastUpdateStr
                      ? React.createElement(
                          "span",
                          {
                            className: "text-[11px] text-slate-300 font-mono flex items-center gap-1",
                            title: lastUpdateFull ? "Last updated: " + lastUpdateFull : undefined
                          },
                          React.createElement("span", { className: "text-slate-500 text-[10px]" }, "Updated"),
                          lastUpdateStr
                        )
                      : React.createElement("span", { className: "text-[11px] text-slate-400 font-mono" }, "No activity"),
                    s.duration_seconds != null && s.duration_seconds > 0
                      ? React.createElement(
                          "span",
                          { className: "text-[10px] text-slate-500 font-mono" },
                          `${Math.floor(s.duration_seconds / 60)}m ${s.duration_seconds % 60}s duration`
                        )
                      : null
                  )
                ),

                // Title & Associated Task (opens TaskDetailModal in-place)
                React.createElement(
                  "div",
                  { className: "space-y-1" },
                  React.createElement(
                    "div",
                    { className: "text-xs font-semibold text-white line-clamp-1", title: s.title },
                    s.title || "Autonomous Agent Execution"
                  ),
                  React.createElement(
                    "div",
                    { className: "flex flex-wrap items-center gap-2 pt-0.5" },
                    matchedTaskId &&
                      React.createElement(
                        "button",
                        {
                          type: "button",
                          className: "inline-flex items-center gap-1 text-[11px] font-mono text-indigo-400 hover:text-indigo-300 hover:underline cursor-pointer",
                          onClick: () => loadTaskDetails(matchedTaskId)
                        },
                        "📋 Task " + matchedTaskId + " ↗"
                      ),
                    selectedBoard === "all" &&
                      matchedBoardSlug &&
                      React.createElement(
                        "span",
                        {
                          className: "inline-flex items-center gap-1 text-sky-400 font-mono text-[10px] bg-sky-950/50 border border-sky-800/50 px-1.5 py-0.5 rounded truncate max-w-[150px]",
                          title: "Board: " + matchedBoardSlug
                        },
                        "🏷️ " + matchedBoardSlug
                      )
                  )
                ),

                // Telemetry Grid
                React.createElement(
                  "div",
                  { className: "grid grid-cols-3 gap-2 bg-slate-950/60 p-2 rounded-lg border border-slate-800/80 text-center" },
                  React.createElement(
                    "div",
                    null,
                    React.createElement("span", { className: "text-[10px] text-slate-500 uppercase tracking-wider block" }, "Turns"),
                    React.createElement("span", { className: "text-xs font-bold text-slate-200" }, s.turn_count || 0)
                  ),
                  React.createElement(
                    "div",
                    null,
                    React.createElement("span", { className: "text-[10px] text-slate-500 uppercase tracking-wider block" }, "Tool Calls"),
                    React.createElement("span", { className: "text-xs font-bold text-indigo-300" }, s.tool_calls_count || 0)
                  ),
                  React.createElement(
                    "div",
                    null,
                    React.createElement("span", { className: "text-[10px] text-slate-500 uppercase tracking-wider block" }, "Messages"),
                    React.createElement("span", { className: "text-xs font-bold text-slate-200" }, s.message_count || 0)
                  )
                ),

                // Last Action / Snippet
                s.last_action &&
                  React.createElement(
                    "div",
                    {
                      className: "text-[11px] text-slate-400 bg-slate-950/40 px-2.5 py-1.5 rounded-lg border border-slate-800/60 font-mono truncate",
                      title: s.last_action
                    },
                    "⚡ " + s.last_action
                  )
              ),

              // Bottom Action: Session ID & Open Chat
              React.createElement(
                "div",
                { className: "pt-2 border-t border-slate-800/80 flex items-center justify-between gap-2" },
                React.createElement(
                  "div",
                  { className: "flex items-center gap-1.5 min-w-0" },
                  React.createElement(
                    "span",
                    {
                      className: "text-xs font-mono font-medium text-purple-300 truncate max-w-[160px]",
                      title: "Session ID: " + s.session_id
                    },
                    s.session_id
                  ),
                  lastUpdateStr &&
                    React.createElement(
                      "span",
                      {
                        className: "text-[10px] text-slate-500 font-mono shrink-0 flex items-center gap-1",
                        title: lastUpdateFull ? "Last updated: " + lastUpdateFull : undefined
                      },
                      "• updated " + lastUpdateStr
                    )
                ),
                React.createElement(
                  "a",
                  {
                    href: chatUrl,
                    target: "_blank",
                    rel: "noreferrer",
                    className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-medium bg-indigo-600/90 hover:bg-indigo-600 text-white transition-colors cursor-pointer shadow-xs shrink-0"
                  },
                  "Open Chat ↗"
                )
              )
            );
          })
        )
  );
}

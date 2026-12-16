import React from "react";
import { AGENT_META, COLUMNS, STAGE_META } from "../constants.js";
import { formatPrLabel, timeAgo } from "../utils/formatters.js";
import { renderPrIcon } from "../utils/icons.js";

export function KanbanBoard(props) {
  const {
    tasksByColumn,
    doneArchiveDays = 7,
    dragOverCol,
    handleDragOver,
    handleDragLeave,
    handleDrop,
    handleDragStart,
    loadTaskDetails,
    selectedBoard,
    currentBoard,
    stoppingSessionId,
    handleStopTaskSession,
    handleAdvanceTask,
    handleTriageTask
  } = props;

  const [openLaneInfo, setOpenLaneInfo] = React.useState({});
  const [showArchivedDone, setShowArchivedDone] = React.useState(false);
  const [activeMobileCol, setActiveMobileCol] = React.useState(
    (COLUMNS[0] && COLUMNS[0].id) || "human"
  );
  const toggleLaneInfo = (colId) => {
    setOpenLaneInfo((prev) => ({ ...prev, [colId]: !prev[colId] }));
  };

  return (
                    React.createElement(
                      "div",
                      { className: "space-y-3 pb-4" },
                      // Mobile / Tablet (< lg) Segmented Column Switcher
                      React.createElement(
                        "div",
                        {
                          role: "tablist",
                          "aria-label": "Kanban columns",
                          className:
                            "lg:hidden sticky top-2 z-20 grid grid-cols-4 gap-1 p-1 rounded-xl bg-slate-900/95 backdrop-blur-md border border-slate-800 shadow-lg"
                        },
                        COLUMNS.map((col) => {
                          const count = (tasksByColumn[col.id] || []).length;
                          const isActive = activeMobileCol === col.id;
                          return React.createElement(
                            "button",
                            {
                              key: "tab-" + col.id,
                              type: "button",
                              role: "tab",
                              "aria-selected": isActive,
                              onClick: () => setActiveMobileCol(col.id),
                              className:
                                "flex items-center justify-center gap-1 min-h-[44px] px-1.5 py-2 rounded-lg text-[11px] font-semibold transition-colors cursor-pointer min-w-0 " +
                                (isActive
                                  ? "bg-indigo-600 text-white shadow-xs"
                                  : "bg-transparent text-slate-300 hover:text-white hover:bg-slate-800/70")
                            },
                            React.createElement("span", {
                              className: "w-1.5 h-1.5 rounded-full shrink-0",
                              style: { backgroundColor: col.dotColor }
                            }),
                            React.createElement("span", { className: "whitespace-nowrap" }, col.title),
                            React.createElement(
                              "span",
                              {
                                className:
                                  "text-[10px] font-mono tabular-nums px-1 py-0.5 rounded " +
                                  (isActive ? "bg-indigo-800/80 text-indigo-100" : "bg-slate-800 text-slate-300")
                              },
                              count
                            )
                          );
                        })
                      ),
                      React.createElement(
                        "div",
                        {
                          className: "grid grid-cols-1 lg:grid-cols-4 gap-4 items-start w-full"
                        },
                        COLUMNS.map((col) => {
                          const rawColTasks = tasksByColumn[col.id] || [];
                          const archiveDaysNum = Math.max(0, parseInt(doneArchiveDays, 10) || 0);
                          const archiveCutoff = archiveDaysNum > 0 ? Math.floor(Date.now() / 1000) - archiveDaysNum * 86400 : 0;
                          let colTasks = rawColTasks;
                          let archivedDoneCount = 0;
                          if (col.id === "done" && archiveDaysNum > 0) {
                            const recentTasks = [];
                            const archivedTasks = [];
                            rawColTasks.forEach((t) => {
                              const ts = Number(t.updated_at || t.created_at || 0);
                              if (ts > 0 && ts < archiveCutoff) {
                                archivedTasks.push(t);
                              } else {
                                recentTasks.push(t);
                              }
                            });
                            archivedDoneCount = archivedTasks.length;
                            colTasks = showArchivedDone ? recentTasks.concat(archivedTasks) : recentTasks;
                          }
                          const isOver = dragOverCol === col.id;
                          const isInfoOpen = Boolean(openLaneInfo[col.id]);

                          return React.createElement(
                            "div",
                            {
                              key: col.id,
                              className:
                                (activeMobileCol === col.id ? "flex " : "hidden lg:flex ") +
                                "flex-col gap-3 bg-slate-900/50 backdrop-blur-md border rounded-xl p-3 lg:min-h-[520px] transition-all duration-150 " +
                                (isOver ? "border-indigo-500 bg-indigo-950/20 ring-2 ring-indigo-500/30" : "border-slate-800/80"),
                              onDragOver: (e) => handleDragOver(e, col.id),
                              onDragLeave: handleDragLeave,
                              onDrop: (e) => handleDrop(e, col.id)
                            },
                            React.createElement(
                              "div",
                              { className: "flex items-center justify-between px-1 py-1 select-none" },
                              React.createElement(
                                "div",
                                { className: "flex items-center gap-2 min-w-0" },
                                React.createElement("div", { className: "w-2.5 h-2.5 rounded-full shrink-0 shadow-xs", style: { backgroundColor: col.dotColor, boxShadow: "0 0 6px " + col.dotColor + "88" } }),
                                React.createElement("h3", { className: "text-xs font-semibold uppercase tracking-wider text-slate-300 truncate m-0" }, col.title),
                                React.createElement(
                                  "button",
                                  {
                                    type: "button",
                                    "aria-label": `Toggle ${col.title} lane information`,
                                    "aria-expanded": isInfoOpen,
                                    title: isInfoOpen ? `Hide ${col.title} lane info` : `Show ${col.title} lane info`,
                                    onClick: () => toggleLaneInfo(col.id),
                                    className:
                                      "inline-flex items-center justify-center w-8 h-8 lg:w-5 lg:h-5 rounded-full text-[11px] lg:text-[10px] font-serif italic font-bold leading-none border transition-colors cursor-pointer shrink-0 " +
                                      (isInfoOpen
                                        ? "bg-indigo-500/25 text-indigo-200 border-indigo-400/60"
                                        : "bg-slate-800/80 text-slate-300 border-slate-700/70 hover:text-white hover:border-slate-500")
                                  },
                                  "i"
                                )
                              ),
                              React.createElement("span", { className: "text-[0.6875rem] font-bold px-2 py-0.5 rounded-full bg-slate-800 border border-slate-700/60 text-slate-300 font-mono tabular-nums" }, colTasks.length)
                            ),

                            isInfoOpen &&
                            React.createElement(
                              "div",
                              {
                                role: "region",
                                "aria-label": `${col.title} lane information`,
                                className: "rounded-lg border border-slate-700/70 bg-slate-950/75 p-2.5 text-xs space-y-2 shadow-inner"
                              },
                              col.role &&
                              React.createElement(
                                "div",
                                { className: "text-[10px] font-semibold uppercase tracking-wider text-slate-300" },
                                col.role
                              ),
                              React.createElement(
                                "p",
                                { className: "text-[11px] text-slate-400 leading-relaxed m-0" },
                                col.desc
                              ),
                              col.stages && col.stages.length > 0 &&
                              React.createElement(
                                "div",
                                { className: "flex flex-wrap gap-1 pt-1 border-t border-slate-800/80" },
                                col.stages.map((stageKey) => {
                                  const stg = STAGE_META[stageKey];
                                  if (!stg) return null;
                                  return React.createElement(
                                    "span",
                                    {
                                      key: stageKey,
                                      className: "inline-flex items-center gap-1 text-[10px] font-medium px-1.5 py-0.5 rounded border " + stg.badgeClass
                                    },
                                    stg.icon + " " + stg.label
                                  );
                                })
                              )
                            ),

                            React.createElement(
                              "div",
                              { className: "flex flex-col gap-2.5 flex-1 min-h-[120px]" },
                              colTasks.length === 0
                                ? React.createElement(
                                  "div",
                                  { className: "flex flex-col items-center justify-center p-6 text-center text-xs text-slate-500 border border-dashed border-slate-800/80 rounded-lg bg-slate-900/20 my-auto select-none" },
                                  "No " + col.title + " tasks",
                                  React.createElement("br", null),
                                  React.createElement("span", { className: "text-[0.6875rem] opacity-60 mt-1" }, "Drop tasks here")
                                )
                                : colTasks.map((t) => {
                                  const isRunning = t.status === "running";
                                  const prioClass = t.priority === "P0"
                                    ? "bg-rose-500/15 text-rose-300 border-rose-500/30"
                                    : t.priority === "P1"
                                      ? "bg-amber-500/15 text-amber-300 border-amber-500/30"
                                      : t.priority === "P3"
                                        ? "bg-slate-700/40 text-slate-400 border-slate-600/30"
                                        : "bg-sky-500/15 text-sky-300 border-sky-500/30";

                                  const roleMeta = AGENT_META[t.assignee];
                                  const roleClass = roleMeta
                                    ? roleMeta.badgeClass
                                    : "bg-slate-700/30 text-slate-400 border-slate-700/40";

                                  return React.createElement(
                                    "div",
                                    {
                                      key: t.id,
                                      role: "button",
                                      tabIndex: 0,
                                      "aria-label": `Open task ${t.id}: ${t.title}`,
                                      className: "group bg-slate-800/70 hover:bg-slate-800/95 border rounded-lg p-3 space-y-2 shadow-xs hover:shadow-md transition-all duration-150 cursor-pointer lg:cursor-grab lg:active:cursor-grabbing " + (isRunning ? "border-emerald-500/60" : "border-slate-700/60 hover:border-slate-600"),
                                      draggable: true,
                                      onDragStart: (e) => handleDragStart(e, t),
                                      onClick: () => loadTaskDetails(t.id),
                                      onKeyDown: (e) => {
                                        if (e.key === "Enter" || e.key === " ") {
                                          e.preventDefault();
                                          loadTaskDetails(t.id);
                                        }
                                      }
                                    },
                                    React.createElement(
                                      "div",
                                      { className: "flex items-center justify-between gap-2" },
                                      React.createElement("span", { className: "font-mono text-[0.6875rem] font-semibold text-slate-400 tracking-wider" }, t.id),
                                      React.createElement(
                                        "div",
                                        { className: "flex items-center gap-1.5 flex-wrap" },
                                        React.createElement(
                                          "span",
                                          { className: "text-[0.625rem] font-bold uppercase tracking-wider px-1.5 py-0.5 rounded border " + prioClass },
                                          t.priority || "P2"
                                        ),
                                        React.createElement(
                                          "span",
                                          { className: "text-[0.625rem] font-medium capitalize px-1.5 py-0.5 rounded border " + roleClass },
                                          t.assignee || "unassigned"
                                        )
                                      )
                                    ),
                                    React.createElement("h4", { className: "text-xs font-semibold text-slate-200 leading-snug line-clamp-2 m-0 group-hover:text-white" }, t.title),
                                    React.createElement(
                                      "div",
                                      { className: "flex items-center gap-2 text-[0.6875rem] text-slate-400 flex-wrap" },
                                      selectedBoard === "all" && t.board_slug && React.createElement("span", { className: "inline-flex items-center gap-1 text-sky-400 font-mono text-[0.625rem] bg-sky-950/50 border border-sky-800/50 px-1.5 py-0.5 rounded truncate max-w-[130px]" }, "📋 " + t.board_slug),
                                      t.target_repos && t.target_repos.length > 1 ?
                                        React.createElement(
                                          "span",
                                          {
                                            className: "inline-flex items-center gap-1 text-indigo-300 font-mono text-[0.625rem] bg-indigo-950/60 border border-indigo-800/60 px-1.5 py-0.5 rounded truncate max-w-[150px]",
                                            title: "Target Repos: " + t.target_repos.join(", ")
                                          },
                                          "🔀 " + t.target_repos.length + " repos (" + t.target_repos.join(", ") + ")"
                                        ) :
                                        (t.repo_alias && React.createElement("span", { className: "inline-flex items-center gap-1 text-teal-300 font-mono text-[0.625rem] bg-teal-950/60 border border-teal-800/60 px-1.5 py-0.5 rounded truncate max-w-[130px]" }, "📦 " + t.repo_alias)),
                                      t.tenant && !t.repo_alias && React.createElement("span", { className: "inline-flex items-center gap-1 truncate max-w-[140px]" }, "📁 " + t.tenant),
                                      t.branch_name && React.createElement("span", { className: "inline-flex items-center gap-1 text-indigo-300 font-mono truncate max-w-[120px]" }, "🌿 " + t.branch_name),
                                      t.pr_url &&
                                      React.createElement(
                                        "a",
                                        {
                                          href: t.pr_url,
                                          target: "_blank",
                                          rel: "noopener noreferrer",
                                          onClick: (e) => e.stopPropagation(),
                                          className: "inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[0.625rem] font-mono font-semibold bg-purple-500/15 hover:bg-purple-500/30 text-purple-300 hover:text-purple-100 border border-purple-500/30 transition-all duration-150 truncate max-w-[140px] shadow-xs cursor-pointer",
                                          title: "Pull Request: " + t.pr_url
                                        },
                                        renderPrIcon("w-2.5 h-2.5 shrink-0 text-purple-400"),
                                        formatPrLabel(t.pr_url)
                                      ),
                                      t.blocking_parent_count > 0 &&
                                      React.createElement(
                                        "span",
                                        { className: "text-[0.625rem] font-medium px-1.5 py-0.5 rounded bg-amber-500/10 text-amber-300 border border-amber-500/20" },
                                        "⏳ " + t.blocking_parent_count + " blocker"
                                      ),
                                      (() => {
                                        const meta = typeof t.metadata === "string" ? (() => { try { return JSON.parse(t.metadata); } catch(e) { return {}; } })() : (t.metadata || {});
                                        if (meta && meta.source === "po_ideation") {
                                          return React.createElement(
                                            "span",
                                            {
                                              className: "inline-flex items-center gap-1 text-fuchsia-300 font-mono text-[0.625rem] bg-fuchsia-950/60 border border-fuchsia-800/60 px-1.5 py-0.5 rounded truncate max-w-[130px] shadow-xs",
                                              title: "Scheduled PO Ideation Proposal"
                                            },
                                            "💡 PO Proposal"
                                          );
                                        }
                                        return null;
                                      })(),
                                      (() => {
                                        const tags = Array.isArray(t.tags) ? t.tags : (typeof t.tags === "string" ? t.tags.split(",") : []);
                                        const cleanTags = tags.map(x => String(x).trim().toLowerCase());
                                        if (cleanTags.some(x => x === "hitl" || x === "manual-review" || x === "tag:hitl" || x === "tag:manual-review")) return null;
                                        if (cleanTags.some(x => x === "automerge" || x === "yolo" || x === "tag:automerge" || x === "tag:yolo")) {
                                          return React.createElement(
                                            "span",
                                            { className: "inline-flex items-center gap-1 text-amber-300 font-mono text-[0.625rem] bg-amber-950/60 border border-amber-800/60 px-1.5 py-0.5 rounded truncate max-w-[120px] shadow-xs", title: "Auto-Merge Active: Merges automatically once approved by reviewer" },
                                            "⚡ Auto-merge"
                                          );
                                        }
                                        const meta = typeof t.metadata === "string" ? (() => { try { return JSON.parse(t.metadata); } catch(e) { return {}; } })() : (t.metadata || {});
                                        const issueLabels = (((meta && meta.external_issue && meta.external_issue.labels) || [])).map(x => String(x).trim().toLowerCase());
                                        if (issueLabels.some(x => x === "hitl" || x === "manual-review")) return null;
                                        if (issueLabels.some(x => x === "automerge" || x === "yolo")) {
                                          return React.createElement(
                                            "span",
                                            { className: "inline-flex items-center gap-1 text-amber-300 font-mono text-[0.625rem] bg-amber-950/60 border border-amber-800/60 px-1.5 py-0.5 rounded truncate max-w-[120px] shadow-xs", title: "Auto-Merge Active: Merges automatically once approved by reviewer" },
                                            "⚡ Auto-merge"
                                          );
                                        }
                                        if (currentBoard && currentBoard.automerge) {
                                          return React.createElement(
                                            "span",
                                            { className: "inline-flex items-center gap-1 text-amber-300 font-mono text-[0.625rem] bg-amber-950/60 border border-amber-800/60 px-1.5 py-0.5 rounded truncate max-w-[120px] shadow-xs", title: "Auto-Merge Active: Merges automatically once approved by reviewer" },
                                            "⚡ Auto-merge"
                                          );
                                        }
                                        return null;
                                      })()
                                    ),
                                    (t.status === "running" || (t.session_progress && (t.session_progress.has_session || (t.session_progress.sessions && t.session_progress.sessions.length > 0)))) &&
                                    (() => {
                                      const tSessions = (t.session_progress && t.session_progress.sessions) || [];
                                      const isRunning = t.status === "running";
                                      const ongoingSess = isRunning
                                        ? (tSessions.find(s => s.status === "ongoing" || s.is_active) || t.session_progress)
                                        : null;
                                      const activeAgent = t.assignee || (ongoingSess && ongoingSess.agent) || "zf-builder";
                                      const activeMeta = AGENT_META[activeAgent] || AGENT_META["zf-builder"];
                                      const agentIcon = activeMeta.icon;
                                      const agentLabel = activeMeta.runningLabel;

                                      if (isRunning) {
                                        return React.createElement(
                                          "div",
                                          { className: "flex items-center justify-between gap-1.5 p-1.5 rounded-md border text-xs " + activeMeta.runningClass },
                                          React.createElement(
                                            "div",
                                            { className: "flex items-center gap-1.5 min-w-0" },
                                            React.createElement("span", {
                                              className: "w-2 h-2 rounded-full shrink-0 " + (t.session_progress && t.session_progress.is_alive ? (activeMeta.dotClass + " zfk-pulse-active") : "bg-slate-500")
                                            }),
                                            React.createElement(
                                              "span",
                                              { className: "text-[0.6875rem] truncate font-medium" },
                                              agentIcon + " " + agentLabel +
                                              (t.session_progress && t.session_progress.turn_count ? " • " + t.session_progress.turn_count + " turns" : "") +
                                              (t.session_progress && t.session_progress.last_action ? " • " + t.session_progress.last_action : "")
                                            )
                                          ),
                                          React.createElement(
                                            "div",
                                            { className: "flex items-center gap-1 shrink-0" },
                                            tSessions.length > 1 &&
                                            React.createElement("span", { className: "text-[0.625rem] font-mono px-1.5 py-0.5 rounded bg-slate-800/80 text-slate-300 border border-slate-700/60" }, tSessions.length + " sess"),
                                            React.createElement(
                                              "button",
                                              {
                                                type: "button",
                                                "aria-label": "Stop running AI session",
                                                disabled: stoppingSessionId === ((ongoingSess && ongoingSess.session_id) || t.id),
                                                className: "p-0.5 px-1.5 rounded text-[10px] font-semibold bg-rose-950/70 hover:bg-rose-900 text-rose-300 border border-rose-800/70 hover:border-rose-800/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-500 transition-colors cursor-pointer shadow-xs disabled:opacity-50",
                                                title: "Stop running AI session",
                                                onClick: (e) => {
                                                  e.stopPropagation();
                                                  handleStopTaskSession(t.id, ongoingSess && ongoingSess.session_id);
                                                }
                                              },
                                              stoppingSessionId === ((ongoingSess && ongoingSess.session_id) || t.id) ? "..." : "⏹"
                                            )
                                          )
                                        );
                                      }

                                      // Completed sessions on non-running task
                                      if (tSessions.length > 0) {
                                        const uniqueAgents = Array.from(new Set(tSessions.map(s => s.agent || t.assignee)));
                                        const iconsStr = uniqueAgents.map(a => (AGENT_META[a] && AGENT_META[a].icon) || "🤖").join(" ");
                                        return React.createElement(
                                          "div",
                                          { className: "flex items-center justify-between gap-1.5 p-1.5 rounded-md border border-slate-800/80 bg-slate-900/50 text-slate-400 text-xs" },
                                          React.createElement(
                                            "span",
                                            { className: "text-[0.6875rem] truncate font-medium flex items-center gap-1 text-slate-300" },
                                            React.createElement("span", { className: "w-1.5 h-1.5 rounded-full bg-slate-500 shrink-0" }),
                                            tSessions.length + " AI session" + (tSessions.length > 1 ? "s" : "") + ": " + iconsStr
                                          ),
                                          t.session_progress && t.session_progress.turn_count ?
                                            React.createElement("span", { className: "text-[0.625rem] text-slate-500 font-mono shrink-0" }, t.session_progress.turn_count + "t") : null
                                        );
                                      }
                                      return null;
                                    })(),
                                    // Stage badge for non-running tasks (and queued AI tasks)
                                    t.status !== "running" &&
                                    t.status !== "done" &&
                                    (() => {
                                      const stg = t.stage ? STAGE_META[t.stage] : null;
                                      const parsedMeta = typeof t.metadata === "string"
                                        ? (() => { try { return JSON.parse(t.metadata); } catch (_) { return {}; } })()
                                        : (t.metadata || {});
                                      const isMultiRepoTriage = t.status === "triage" && t.target_repos && t.target_repos.length > 1;
                                      if (!stg && !isMultiRepoTriage) return null;

                                      let badgeClass = stg ? stg.badgeClass : "bg-indigo-500/15 border-indigo-500/30 text-indigo-300";
                                      let dotClass = stg ? stg.dotClass : "bg-indigo-400";
                                      let labelText = stg ? (stg.icon + " " + stg.label) : "🔀 Multi-Repo Triage • Ready to Split";

                                      if (t.stage === "spec_approval" && parsedMeta?.goldfish_audit?.has_blockers) {
                                        badgeClass = "bg-rose-500/15 border-rose-500/40 text-rose-200";
                                        dotClass = "bg-amber-400 zfk-pulse-active";
                                        labelText = "⚠️ Spec Approval • Blocker";
                                      } else if (t.stage === "triage" && isMultiRepoTriage) {
                                        labelText = "🔀 Multi-Repo Triage • Ready to Split";
                                      } else if (t.stage === "blocked" && Number(parsedMeta?.conflict_retries || 0) > 0) {
                                        badgeClass = "bg-amber-500/15 border-amber-500/30 text-amber-300";
                                        dotClass = "bg-amber-400";
                                        labelText = "🟠 Merge Conflict";
                                      } else if (t.stage === "blocked" && t.blocking_parent_count > 0) {
                                        badgeClass = "bg-slate-800 border-slate-700 text-slate-300";
                                        dotClass = "bg-slate-400";
                                        labelText = "⏳ Blocked by Parent Task";
                                      }

                                      return React.createElement(
                                        "div",
                                        { className: "flex items-center gap-2 p-1.5 rounded-md border text-xs " + badgeClass },
                                        React.createElement("span", { className: "w-2 h-2 rounded-full shrink-0 " + dotClass }),
                                        React.createElement("span", { className: "text-[0.6875rem] truncate font-medium" }, labelText)
                                      );
                                    })(),
                                    // Direct Triage Actions on canonical Triage cards (compact 2-row footer)
                                    t.stage === "triage" &&
                                    React.createElement(
                                      "div",
                                      { className: "flex flex-col gap-1 pt-1 border-t border-slate-700/40" },
                                      React.createElement(
                                        "div",
                                        { className: "flex items-center gap-1" },
                                        React.createElement(
                                          "button",
                                          {
                                            type: "button",
                                            onClick: (e) => handleTriageTask && handleTriageTask(t.id, "grill", e),
                                            className: "flex-1 py-2 lg:py-1 px-2 min-h-[44px] lg:min-h-0 rounded text-xs lg:text-[10px] font-semibold text-indigo-200 hover:text-white bg-indigo-950/60 hover:bg-indigo-900 border border-indigo-500/30 transition-all flex items-center justify-center gap-1 cursor-pointer truncate shadow-2xs",
                                            title: "Grill Me: fast 1-turn clarification & trade-offs interview"
                                          },
                                          React.createElement("span", null, "🧭"),
                                          React.createElement("span", null, "Grill")
                                        ),
                                        React.createElement(
                                          "button",
                                          {
                                            type: "button",
                                            onClick: (e) => handleTriageTask && handleTriageTask(t.id, "egm", e),
                                            className: "flex-1 py-2 lg:py-1 px-2 min-h-[44px] lg:min-h-0 rounded text-xs lg:text-[10px] font-semibold text-purple-200 hover:text-white bg-purple-950/60 hover:bg-purple-900 border border-purple-500/30 transition-all flex items-center justify-center gap-1 cursor-pointer truncate shadow-2xs",
                                            title: "Run EGM Spec: 2-stage spec drafting and adversarial audit"
                                          },
                                          React.createElement("span", null, "🐘"),
                                          React.createElement("span", null, "EGM")
                                        )
                                      ),
                                      React.createElement(
                                        "button",
                                        {
                                          type: "button",
                                          onClick: (e) => handleTriageTask && handleTriageTask(t.id, "auto_egm", e),
                                          className: "w-full py-2 lg:py-1 px-2 min-h-[44px] lg:min-h-0 rounded text-xs lg:text-[10px] font-semibold text-amber-200 hover:text-white bg-amber-950/50 hover:bg-amber-900/70 border border-amber-500/30 transition-all flex items-center justify-center gap-1 cursor-pointer truncate shadow-2xs",
                                          title: "Auto EGM: no interview; drafts & audits spec and parks for human approval"
                                        },
                                        React.createElement("span", null, "⚡"),
                                        React.createElement("span", null, "Auto EGM")
                                      )
                                    ),
                                    React.createElement(
                                      "div",
                                      { className: "flex items-center justify-between pt-1 border-t border-slate-700/40 text-[0.6875rem] text-slate-400" },
                                      React.createElement(
                                        "span",
                                        { className: "text-[0.6875rem] text-slate-500" },
                                        timeAgo(t.updated_at || t.created_at)
                                      ),
                                      React.createElement(
                                        "div",
                                        { className: "flex items-center gap-1.5" },
                                        t.comment_count > 0 &&
                                        React.createElement(
                                          "span",
                                          { className: "inline-flex items-center px-1.5 py-0.5 rounded text-[0.6875rem] bg-slate-700/50 text-slate-300 hover:text-white cursor-pointer", title: t.comment_count + " comments" },
                                          "💬 " + t.comment_count
                                        ),
                                        t.status !== "done" &&
                                        React.createElement(
                                          "button",
                                          {
                                            type: "button",
                                            "aria-label": `Advance task ${t.id} to next column`,
                                            className: "inline-flex items-center justify-center w-11 h-11 lg:w-8 lg:h-8 rounded-md bg-slate-700/60 hover:bg-indigo-600 text-slate-200 hover:text-white transition-colors cursor-pointer text-sm lg:text-xs leading-none font-bold",
                                            onClick: (e) => handleAdvanceTask(t, e),
                                            title: "Move to next column"
                                          },
                                          "→"
                                        )
                                      )
                                    )
                                  );
                                }),
                              col.id === "done" && archivedDoneCount > 0 &&
                              React.createElement(
                                "button",
                                {
                                  type: "button",
                                  onClick: () => setShowArchivedDone((prev) => !prev),
                                  className: "w-full mt-1 px-2.5 py-1.5 rounded-lg text-[11px] font-medium text-slate-400 hover:text-slate-200 bg-slate-900/60 hover:bg-slate-800/80 border border-dashed border-slate-700/70 transition-colors cursor-pointer flex items-center justify-center gap-1.5"
                                },
                                showArchivedDone
                                  ? `📦 Hide ${archivedDoneCount} archived (>${archiveDaysNum}d)`
                                  : `📦 Show ${archivedDoneCount} archived (>${archiveDaysNum}d)`
                              )
                            )
                          );
                        })
                      )
                    )
  );
}

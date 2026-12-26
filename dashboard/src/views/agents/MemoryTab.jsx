import React, { useState } from "react";
import { API_BASE } from "../../constants.js";
import { fetchJSON } from "../../sdk.js";
import { timeAgo } from "../../utils/formatters.js";

export function MemoryTab(props) {
  const {
    selectedBoard,
    boards = [],
    boardMemories = [],
    memoriesLoading = false,
    memoriesLoadingMore = false,
    memoriesTotal = 0,
    memoryCategoryCounts = null,
    memoryStatusCounts = null,
    memoryStatusFilter = "active",
    setMemoryStatusFilter = () => {},
    memoryCategoryFilter = "all",
    setMemoryCategoryFilter = () => {},
    memorySearchQuery = "",
    setMemorySearchQuery = () => {},
    setShowAddMemoryModal = () => {},
    handleDeleteMemory = () => {},
    handlePurgeSupersededMemories = () => {},
    loadMemories = () => {},
    loadMoreMemories = () => {},
    loadTaskDetails = () => {},
    showToast = () => {},
    loadBoards = () => {}
  } = props;

  const [reflecting, setReflecting] = useState(false);
  const [reflectResult, setReflectResult] = useState(null);

  const filteredMemories = boardMemories;
  const hasCategoryCounts = memoryCategoryCounts && typeof memoryCategoryCounts === "object";
  const allCategoryTotal = hasCategoryCounts
    ? Object.values(memoryCategoryCounts).reduce((acc, n) => acc + (Number(n) || 0), 0)
    : (memoriesTotal || boardMemories.length);
  const hasStatusCounts = memoryStatusCounts && typeof memoryStatusCounts === "object";
  const activeStatusCount = hasStatusCounts ? (Number(memoryStatusCounts.active) || 0) : allCategoryTotal;
  const reverifyStatusCount = hasStatusCounts ? (Number(memoryStatusCounts.needs_reverify) || 0) : 0;
  const supersededStatusCount = hasStatusCounts ? (Number(memoryStatusCounts.superseded) || 0) : 0;
  const totalAllStatusCount = activeStatusCount + reverifyStatusCount + supersededStatusCount;

  const memoryStatusTabs = [
    { id: "active", label: "Active", count: activeStatusCount },
    { id: "needs_reverify", label: "Needs Reverify", count: reverifyStatusCount },
    { id: "superseded", label: "Superseded", count: supersededStatusCount },
    { id: "all", label: "All", count: totalAllStatusCount }
  ];

  const memoryCategories = [
    { id: "all", label: "All", icon: "📚", count: allCategoryTotal },
    { id: "convention", label: "Convention", icon: "📐", count: hasCategoryCounts ? (memoryCategoryCounts.convention || 0) : boardMemories.filter((m) => m.category === "convention").length },
    { id: "gotcha", label: "Gotcha", icon: "⚠️", count: hasCategoryCounts ? (memoryCategoryCounts.gotcha || 0) : boardMemories.filter((m) => m.category === "gotcha").length },
    { id: "decision", label: "Decision", icon: "💡", count: hasCategoryCounts ? (memoryCategoryCounts.decision || 0) : boardMemories.filter((m) => m.category === "decision").length },
    { id: "rejected_path", label: "Rejected Path", icon: "🚫", count: hasCategoryCounts ? (memoryCategoryCounts.rejected_path || 0) : boardMemories.filter((m) => m.category === "rejected_path").length },
    { id: "rejected_proposal", label: "Rejected Proposal", icon: "🙅", count: hasCategoryCounts ? (memoryCategoryCounts.rejected_proposal || 0) : boardMemories.filter((m) => m.category === "rejected_proposal").length },
    { id: "general", label: "General", icon: "📝", count: hasCategoryCounts ? (memoryCategoryCounts.general || 0) : boardMemories.filter((m) => m.category === "general").length }
  ];

  const effectiveMemoriesTotal = memoriesTotal || filteredMemories.length;
  const hasMoreMemories = filteredMemories.length < effectiveMemoriesTotal;
  const currentBoard = boards.find((b) => b.slug === selectedBoard);
  const isAutoRecordOn = currentBoard ? currentBoard.auto_record_memory !== false : true;

  return React.createElement(
    "div",
    { className: "space-y-4" },
    // Memory Status Filter Bar
    React.createElement(
      "div",
      { className: "flex flex-wrap items-center justify-between gap-2 bg-slate-900/40 px-3 py-2 rounded-xl border border-slate-800/80" },
      React.createElement(
        "div",
        { className: "flex items-center gap-1.5 overflow-x-auto zfk-scrollbar" },
        React.createElement("span", { className: "text-[11px] font-semibold text-slate-500 uppercase tracking-wider mr-1" }, "Status:"),
        memoryStatusTabs.map((st) =>
          React.createElement(
            "button",
            {
              key: st.id,
              type: "button",
              className:
                "px-2.5 py-1 rounded-lg text-xs font-medium transition-all cursor-pointer whitespace-nowrap flex items-center gap-1.5 " +
                (memoryStatusFilter === st.id
                  ? st.id === "superseded"
                    ? "bg-slate-700 text-white shadow-xs"
                    : st.id === "needs_reverify"
                      ? "bg-amber-600/80 text-white shadow-xs"
                      : "bg-emerald-600/80 text-white shadow-xs"
                  : "bg-slate-800/60 hover:bg-slate-800 text-slate-400 hover:text-slate-200 border border-slate-700/60"),
              onClick: () => setMemoryStatusFilter(st.id)
            },
            st.label,
            React.createElement(
              "span",
              {
                className:
                  "text-[0.625rem] px-1.5 py-0.5 rounded-full " +
                  (memoryStatusFilter === st.id ? "bg-black/25 text-white" : "bg-slate-700 text-slate-400")
              },
              st.count
            )
          )
        )
      ),
      supersededStatusCount > 0 &&
        React.createElement(
          "button",
          {
            type: "button",
            className: "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-medium bg-rose-500/10 hover:bg-rose-500/20 text-rose-300 border border-rose-500/30 transition-colors cursor-pointer shrink-0",
            title: "Permanently delete superseded/archived memories",
            onClick: handlePurgeSupersededMemories
          },
          "🧹 Purge Superseded (" + supersededStatusCount + ")"
        )
    ),

    // Memory Action Bar: Category Filter Pills, Search, Reflect, Add Memory
    React.createElement(
      "div",
      { className: "flex flex-col md:flex-row md:items-center justify-between gap-3 bg-slate-900/40 p-3 rounded-xl border border-slate-800/80" },
      React.createElement(
        "div",
        { className: "flex items-center gap-1.5 overflow-x-auto pb-1 md:pb-0 zfk-scrollbar" },
        memoryCategories.map((cat) =>
          React.createElement(
            "button",
            {
              key: cat.id,
              type: "button",
              className:
                "px-3 py-1.5 rounded-lg text-xs font-medium transition-all cursor-pointer whitespace-nowrap flex items-center gap-1.5 " +
                (memoryCategoryFilter === cat.id
                  ? "bg-indigo-600 text-white shadow-xs"
                  : "bg-slate-800/60 hover:bg-slate-800 text-slate-400 hover:text-slate-200 border border-slate-700/60"),
              onClick: () => setMemoryCategoryFilter(cat.id)
            },
            cat.icon + " " + cat.label,
            React.createElement(
              "span",
              {
                className:
                  "text-[0.625rem] px-1.5 py-0.5 rounded-full " +
                  (memoryCategoryFilter === cat.id ? "bg-indigo-700 text-indigo-100" : "bg-slate-700 text-slate-400")
              },
              cat.count
            )
          )
        )
      ),
      React.createElement(
        "div",
        { className: "flex flex-wrap items-center gap-2" },
        currentBoard &&
          React.createElement(
            "button",
            {
              type: "button",
              className:
                "inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium border transition-all cursor-pointer shrink-0 " +
                (isAutoRecordOn
                  ? "bg-emerald-500/15 border-emerald-500/30 text-emerald-300 hover:text-white hover:bg-slate-800/80 shadow-xs"
                  : "bg-slate-800/80 border-slate-700 text-slate-400 hover:text-slate-200 hover:bg-slate-800"),
              title: "Click to toggle automatic memory recording from reviewer feedback for " + currentBoard.slug,
              onClick: async () => {
                const nextVal = !isAutoRecordOn;
                try {
                  await fetchJSON(API_BASE + "/boards/" + encodeURIComponent(currentBoard.slug), {
                    method: "PATCH",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ auto_record_memory: nextVal })
                  });
                  showToast(`Auto-record memory ${nextVal ? "enabled" : "disabled"} for ${currentBoard.slug}`, "success");
                  await loadBoards();
                } catch (err) {
                  showToast("Failed to toggle auto-record: " + (err.message || String(err)), "error");
                }
              }
            },
            React.createElement("span", {
              className: "w-2 h-2 rounded-full " + (isAutoRecordOn ? "bg-emerald-400 zfk-pulse-active" : "bg-slate-500")
            }),
            "Auto-Record: " + (isAutoRecordOn ? "ON" : "OFF")
          ),
        React.createElement("input", {
          type: "search",
          enterKeyHint: "search",
          placeholder: "Search memories, tags, author...",
          className: "bg-slate-800 border border-slate-700 rounded-lg px-3 h-9 text-xs text-slate-200 placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-indigo-500 w-full sm:w-56 min-w-0 flex-1",
          value: memorySearchQuery,
          onChange: (e) => setMemorySearchQuery(e.target.value)
        }),
        React.createElement(
          "button",
          {
            type: "button",
            disabled: reflecting || !currentBoard,
            title: currentBoard
              ? "Run Hindsight-style Reflect consolidation (Git staleness + deterministic dedup + LLM consolidation) for " + currentBoard.slug
              : "Select a specific board to run Reflect consolidation",
            className:
              "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition-all shrink-0 " +
              (!currentBoard
                ? "bg-slate-800/50 border-slate-700/60 text-slate-500 cursor-not-allowed"
                : "bg-sky-500/15 hover:bg-sky-500/25 border-sky-500/40 text-sky-200 hover:text-white shadow-xs cursor-pointer disabled:opacity-60"),
            onClick: async () => {
              if (!currentBoard || reflecting) return;
              setReflecting(true);
              try {
                const res = await fetchJSON(
                  API_BASE + "/boards/" + encodeURIComponent(currentBoard.slug) + "/memories/reflect",
                  {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ use_llm: true, dry_run: false }),
                    timeoutMs: 135000
                  }
                );
                setReflectResult({ board: currentBoard.slug, res, error: null, ts: Date.now() });
                await loadMemories(currentBoard.slug);
                const detCount = res && res.deterministic && Array.isArray(res.deterministic.applied) ? res.deterministic.applied.length : 0;
                const llmCount = res && res.llm && Array.isArray(res.llm.applied) ? res.llm.applied.length : 0;
                const staleCount = res && res.staleness && typeof res.staleness.flagged_stale === "number" ? res.staleness.flagged_stale : 0;
                const llmErr = res && res.llm ? res.llm.error : null;
                if (llmErr) {
                  showToast(`Reflect (${currentBoard.slug}): ${detCount} deterministic applied, ${staleCount} stale flagged — LLM error: ${llmErr}`, "error");
                } else {
                  showToast(`Reflect (${currentBoard.slug}): ${detCount} deterministic, ${llmCount} LLM applied, ${staleCount} stale flagged`, "success");
                }
              } catch (err) {
                const msg = err && err.message ? err.message : String(err);
                setReflectResult({ board: currentBoard.slug, res: null, error: msg, ts: Date.now() });
                showToast("Reflect failed: " + msg, "error");
              } finally {
                setReflecting(false);
              }
            }
          },
          reflecting && React.createElement("span", { className: "zfk-spinning" }, "⏳"),
          reflecting ? "Reflecting..." : "🪞 Reflect"
        ),
        React.createElement(
          "button",
          {
            type: "button",
            className: "inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-xs shadow-indigo-600/30 transition-all cursor-pointer shrink-0",
            onClick: () => setShowAddMemoryModal(true)
          },
          "➕ Add Memory"
        )
      )
    ),

    // Reflect Result Banner
    reflectResult &&
      (!selectedBoard || selectedBoard === "all" || reflectResult.board === selectedBoard) &&
      (() => {
        const r = reflectResult.res;
        const reqErr = reflectResult.error;
        const llmErr = r && r.llm ? r.llm.error : null;
        const staleChecked = r && r.staleness ? r.staleness.checked || 0 : 0;
        const staleFlagged = r && r.staleness ? r.staleness.flagged_stale || 0 : 0;
        const detApplied = r && r.deterministic && Array.isArray(r.deterministic.applied) ? r.deterministic.applied.length : 0;
        const llmApplied = r && r.llm && Array.isArray(r.llm.applied) ? r.llm.applied.length : 0;
        const toneClass = reqErr
          ? "bg-rose-950/50 border-rose-500/40 text-rose-200"
          : llmErr
            ? "bg-amber-950/50 border-amber-500/40 text-amber-200"
            : "bg-emerald-950/40 border-emerald-500/30 text-emerald-200";
        return React.createElement(
          "div",
          { className: "flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl border text-xs " + toneClass },
          React.createElement(
            "div",
            { className: "flex flex-wrap items-center gap-2 min-w-0" },
            React.createElement(
              "span",
              { className: "font-semibold" },
              reqErr
                ? "✕ Reflect failed (" + reflectResult.board + ")"
                : llmErr
                  ? "⚠️ Reflect deterministic pass done — LLM pass failed (" + reflectResult.board + ")"
                  : "✓ Reflect completed (" + reflectResult.board + ")"
            ),
            !reqErr &&
              React.createElement(
                "span",
                { className: "font-mono text-[11px] opacity-90" },
                `stale: ${staleFlagged}/${staleChecked} · deterministic: ${detApplied} · llm: ${llmApplied}`
              ),
            (reqErr || llmErr) &&
              React.createElement(
                "span",
                { className: "font-mono text-[11px] break-all opacity-90" },
                reqErr || llmErr
              )
          ),
          React.createElement(
            "button",
            {
              type: "button",
              className: "text-xs opacity-70 hover:opacity-100 cursor-pointer self-end sm:self-center shrink-0 px-1.5 py-0.5 rounded hover:bg-white/10",
              title: "Dismiss",
              onClick: () => setReflectResult(null)
            },
            "✕"
          )
        );
      })(),

    // Memory Cards Grid
    filteredMemories.length === 0
      ? React.createElement(
          "div",
          { className: "bg-slate-900/30 border border-dashed border-slate-800 rounded-2xl p-12 text-center" },
          React.createElement("div", { className: "w-12 h-12 rounded-full bg-slate-800/80 flex items-center justify-center text-2xl mx-auto mb-3 text-slate-500" }, "🧠"),
          React.createElement("h3", { className: "text-sm font-semibold text-slate-300" }, "No Repository Memories Found"),
          React.createElement(
            "p",
            { className: "text-xs text-slate-500 mt-1 max-w-md mx-auto" },
            memorySearchQuery || memoryCategoryFilter !== "all"
              ? "No memories match your filter criteria. Try resetting the category or search."
              : "Repository memories persist architectural decisions, conventions, gotchas, and rejected paths for " +
                (selectedBoard || "this board") +
                " so future agent workers avoid repeat mistakes."
          ),
          React.createElement(
            "button",
            {
              type: "button",
              className: "mt-4 inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-xs transition-all cursor-pointer",
              onClick: () => setShowAddMemoryModal(true)
            },
            "➕ Record First Memory"
          )
        )
      : React.createElement(
          "div",
          { className: "grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4" },
          filteredMemories.map((m) => {
            const catBadges = {
              decision: { icon: "💡", label: "Decision", bg: "bg-emerald-500/10 text-emerald-300 border-emerald-500/30" },
              gotcha: { icon: "⚠️", label: "Gotcha", bg: "bg-amber-500/10 text-amber-300 border-amber-500/30" },
              convention: { icon: "📐", label: "Convention", bg: "bg-sky-500/10 text-sky-300 border-sky-500/30" },
              rejected_path: { icon: "🚫", label: "Rejected Path", bg: "bg-purple-500/10 text-purple-300 border-purple-500/30" },
              rejected_proposal: { icon: "🙅", label: "Rejected Proposal", bg: "bg-rose-500/10 text-rose-300 border-rose-500/30" },
              general: { icon: "📝", label: "General", bg: "bg-slate-700/40 text-slate-300 border-slate-600/50" }
            };
            const badge = catBadges[m.category] || catBadges.general;
            const memStatus = m.status || "active";
            const isSuperseded = memStatus === "superseded";
            const isReverify = memStatus === "needs_reverify";

            return React.createElement(
              "div",
              {
                key: m.id,
                className:
                  "bg-slate-900/70 backdrop-blur-md border rounded-xl p-4 transition-all duration-150 shadow-sm flex flex-col justify-between space-y-3 " +
                  (isSuperseded
                    ? "border-slate-800/60 opacity-65 hover:opacity-90"
                    : isReverify
                      ? "border-amber-500/40 hover:border-amber-500/60"
                      : "border-slate-800/90 hover:border-slate-700/80")
              },
              React.createElement(
                "div",
                { className: "space-y-2.5" },
                React.createElement(
                  "div",
                  { className: "flex items-center justify-between gap-2" },
                  React.createElement(
                    "div",
                    { className: "flex flex-wrap items-center gap-1.5" },
                    React.createElement(
                      "span",
                      { className: "inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md text-xs font-semibold border " + badge.bg },
                      badge.icon + " " + badge.label
                    ),
                    isReverify &&
                      React.createElement(
                        "span",
                        { className: "inline-flex items-center gap-1 px-1.5 py-0.5 rounded-md text-[10px] font-semibold bg-amber-500/15 text-amber-300 border border-amber-500/30" },
                        "⚠ Needs Reverify"
                      ),
                    isSuperseded &&
                      React.createElement(
                        "span",
                        {
                          className: "inline-flex items-center gap-1 px-1.5 py-0.5 rounded-md text-[10px] font-semibold bg-slate-800 text-slate-400 border border-slate-700",
                          title: m.superseded_by ? "Superseded by " + m.superseded_by : "Archived / Superseded"
                        },
                        m.superseded_by ? "Superseded → " + m.superseded_by : "Superseded"
                      )
                  ),
                  React.createElement(
                    "div",
                    { className: "flex items-center gap-2" },
                    React.createElement("span", { className: "text-[11px] text-slate-500 font-mono" }, timeAgo(m.created_at)),
                    React.createElement(
                      "button",
                      {
                        type: "button",
                        title: "Delete Memory",
                        className: "text-slate-500 hover:text-rose-300 p-1 rounded-md hover:bg-rose-500/20 transition-colors text-xs cursor-pointer",
                        onClick: () => handleDeleteMemory(m.id)
                      },
                      "🗑️"
                    )
                  )
                ),
                React.createElement(
                  "div",
                  { className: "text-xs text-slate-200 leading-relaxed whitespace-pre-wrap select-text font-normal" },
                  m.content
                )
              ),
              React.createElement(
                "div",
                { className: "pt-2.5 border-t border-slate-800/80 flex flex-wrap items-center justify-between gap-2" },
                React.createElement(
                  "div",
                  { className: "flex flex-wrap items-center gap-1.5" },
                  selectedBoard === "all" &&
                    m.board_slug &&
                    React.createElement(
                      "span",
                      { className: "inline-flex items-center gap-1 text-[10px] text-sky-400 font-mono bg-sky-950/60 px-2 py-0.5 rounded-md border border-sky-800/60" },
                      "📋 " + m.board_slug
                    ),
                  React.createElement(
                    "span",
                    { className: "inline-flex items-center gap-1 text-[10px] text-slate-400 font-mono bg-slate-950/60 px-2 py-0.5 rounded-md border border-slate-800" },
                    "👤 " + (m.author || "user")
                  ),
                  (m.tags || []).map((t, idx) =>
                    React.createElement(
                      "span",
                      {
                        key: idx,
                        className: "text-[10px] font-mono px-1.5 py-0.5 rounded-md bg-indigo-500/10 text-indigo-300 border border-indigo-500/20"
                      },
                      "#" + t
                    )
                  )
                ),
                m.task_id &&
                  React.createElement(
                    "button",
                    {
                      type: "button",
                      className: "inline-flex items-center gap-1 text-[11px] font-mono text-indigo-400 hover:text-indigo-300 hover:underline cursor-pointer",
                      onClick: () => loadTaskDetails(m.task_id)
                    },
                    "📋 " + m.task_id + " ↗"
                  )
              )
            );
          })
        ),

    // Pagination Footer
    filteredMemories.length > 0 &&
      React.createElement(
        "div",
        { className: "flex flex-col sm:flex-row items-center justify-between gap-3 pt-2 border-t border-slate-800/60" },
        React.createElement(
          "span",
          { className: "text-xs text-slate-400 font-mono" },
          `Showing ${filteredMemories.length} of ${effectiveMemoriesTotal} memories`
        ),
        hasMoreMemories &&
          React.createElement(
            "button",
            {
              type: "button",
              disabled: memoriesLoadingMore || memoriesLoading,
              className: "inline-flex items-center gap-2 px-4 py-1.5 rounded-lg text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition-colors cursor-pointer disabled:opacity-50",
              onClick: loadMoreMemories
            },
            memoriesLoadingMore && React.createElement("span", { className: "zfk-spinning" }, "⏳"),
            memoriesLoadingMore ? "Loading more..." : `Load More (${effectiveMemoriesTotal - filteredMemories.length} remaining)`
          )
      )
  );
}

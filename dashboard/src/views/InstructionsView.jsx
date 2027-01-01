import React from "react";
import { renderPrIcon } from "../utils/icons.js";

export function InstructionsView({ instructionTab, setInstructionTab, setActiveView, previousView = "board", onBack }) {
    const renderOverviewSection = () => {
      return React.createElement(
        "div",
        { className: "space-y-6" },
        React.createElement(
          "div",
          { className: "grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4" },
          [
            {
              icon: "🏭",
              title: "24/7 Autonomous Factory",
              desc: "Continuous agile iterations with rolling handoffs and parallel worker execution across multiple tasks."
            },
            {
              icon: "🌳",
              title: "Isolated Git Worktrees",
              desc: "Every task executes in its own dedicated Git worktree (~/.zerofactory/workspaces/<board>/worktrees/<task_id>). Main is never touched directly."
            },
            {
              icon: "🔍",
              title: "Thematic Code Review",
              desc: "Layered code review (Correctness & Tests ➔ Verification & Polish), capped at up to 2 focused rounds before human merge."
            },
            {
              icon: "⚡",
              title: "Zero-Token Idle Watchdogs",
              desc: "In-process Python watchdogs and wake-gates suppress LLM queries when repositories are idle, saving up to 95% token usage."
            },
            {
              icon: "🛠️",
              title: "Autonomous Self-Recovery",
              desc: "3-tier self-healing: zero-token orphan process reaper, 1-shot zf-orchestrator diagnostic recovery, and human override."
            },
            {
              icon: "🧠",
              title: "SQLite FTS5 + Reflect Memory",
              desc: "Zero-dep SQLite FTS5 BM25 + file-path recall, Git evidence_sha staleness checks, and Hindsight-style Reflect consolidation."
            }
          ].map((card, idx) =>
            React.createElement(
              "div",
              { key: idx, className: "bg-slate-900/80 border border-slate-700/80 rounded-xl p-5 space-y-2 hover:border-slate-600 transition-colors shadow-sm" },
              React.createElement("div", { className: "text-2xl mb-1" }, card.icon),
              React.createElement("h3", { className: "text-sm font-bold text-white m-0 tracking-wide" }, card.title),
              React.createElement("p", { className: "text-xs text-slate-200 leading-relaxed m-0 font-normal" }, card.desc)
            )
          )
        ),
        React.createElement(
          "div",
          { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-6 shadow-md" },
          React.createElement(
            "div",
            { className: "flex items-center justify-between flex-wrap gap-2 pb-3 border-b border-slate-800" },
            React.createElement("h3", { className: "text-sm font-bold uppercase tracking-wider text-indigo-300 m-0 flex items-center gap-2" }, "🏗️ High-Level Architecture & Workflow"),
            React.createElement("span", { className: "text-xs font-mono text-indigo-100 bg-indigo-900/80 px-3 py-1 rounded-md border border-indigo-500/70 font-semibold shadow-xs" }, "4 Actor Columns • 13 Stages • 4 Specialist Agents • HITL Gates")
          ),

          // 1. The 4 Actor-Based Kanban Columns
          React.createElement(
            "div",
            { className: "space-y-3" },
            React.createElement("div", { className: "text-xs font-bold text-slate-200 uppercase tracking-wider" }, "4 Actor-Based Kanban Columns & 13 Stages"),
            React.createElement(
              "div",
              { className: "grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 text-xs" },
              [
                { step: "1. Human", color: "bg-rose-950/80 border-rose-500/70 text-rose-100", role: "All Human Gates (0 Tokens)", actor: "human", desc: "Sorted by urgency: awaiting_merge (PR ready), spec_approval, interview, blocked, and triage. Consumes zero LLM tokens until activated or merged." },
                { step: "2. Todo", color: "bg-sky-950/90 border-sky-500/70 text-sky-100", role: "AI Execution Queue", actor: "zf-* (Queued)", desc: "Tasks waiting for concurrency slots across 6 AI stages: grill, spec_draft, spec_audit, building, review, and recovery." },
                { step: "3. Running", color: "bg-emerald-950/90 border-emerald-500/70 text-emerald-100", role: "Active AI & Packaging", actor: "zf-* / dispatcher", desc: "Active worker subprocesses inside isolated Git worktrees (grill, spec_draft, spec_audit, building, review, recovery) plus deterministic packaging (precommit & PR)." },
                { step: "4. Done", color: "bg-slate-900 border-violet-500/70 text-violet-200", role: "Terminal Completed", actor: "System (Closed)", desc: "PR merged on GitHub or task closed terminally. Worktree pruned and repository memory extracted to SQLite FTS5." }
              ].map((col, idx) =>
                React.createElement(
                  "div",
                  { key: idx, className: "flex flex-col p-3.5 rounded-xl border text-center space-y-2 shadow-sm " + col.color },
                  React.createElement("span", { className: "font-bold font-mono text-xs text-white" }, col.step),
                  React.createElement("span", { className: "text-[11px] font-bold uppercase tracking-wider text-slate-100 truncate" }, col.role),
                  React.createElement("span", { className: "text-[10px] font-mono px-2 py-0.5 rounded bg-slate-950 border border-slate-700 text-slate-200 font-semibold truncate" }, col.actor),
                  React.createElement("p", { className: "text-xs text-slate-200 leading-snug m-0 text-left pt-1.5 border-t border-slate-700/60 font-normal" }, col.desc)
                )
              )
            )
          ),

          // 1b. Interactive SVG State Machine Diagram (4 Columns • 13 Stages)
          React.createElement(
            "div",
            { className: "space-y-3 pt-3 border-t border-slate-800" },
            React.createElement(
              "div",
              { className: "flex items-center justify-between flex-wrap gap-2" },
              React.createElement("div", { className: "text-xs font-bold text-slate-200 uppercase tracking-wider" }, "🗺️ State Machine Diagram (13 Stages & Transitions)"),
              React.createElement(
                "div",
                { className: "flex items-center gap-3 flex-wrap text-[11px] font-mono text-slate-300" },
                React.createElement("span", { className: "inline-flex items-center gap-1.5" }, React.createElement("span", { className: "w-2.5 h-2.5 rounded-sm bg-rose-500/80 border border-rose-300" }), "Human (0 tok)"),
                React.createElement("span", { className: "inline-flex items-center gap-1.5" }, React.createElement("span", { className: "w-2.5 h-2.5 rounded-sm bg-emerald-500/80 border border-emerald-300" }), "Todo / Running (AI)"),
                React.createElement("span", { className: "inline-flex items-center gap-1.5" }, React.createElement("span", { className: "w-2.5 h-2.5 rounded-sm bg-sky-500/80 border border-sky-300" }), "Dispatcher (0 tok)"),
                React.createElement("span", { className: "inline-flex items-center gap-1.5" }, React.createElement("span", { className: "w-2.5 h-2.5 rounded-sm bg-violet-500/80 border border-violet-300" }), "Done")
              )
            ),
            React.createElement(
              "div",
              { className: "w-full overflow-x-auto zfk-scrollbar bg-slate-950/90 border border-slate-800 rounded-xl p-4 shadow-inner" },
              (() => {
                const svgEl = React.createElement;
                const node = (x, y, w, h, fill, stroke, title, subtitle, badge) =>
                  svgEl(
                    "g",
                    { key: title + x + y },
                    svgEl("rect", { x, y, width: w, height: h, rx: 10, fill, stroke, strokeWidth: 1.5 }),
                    svgEl("text", { x: x + w / 2, y: y + 19, textAnchor: "middle", fill: "#f8fafc", fontSize: 12, fontWeight: "700", fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace" }, title),
                    svgEl("text", { x: x + w / 2, y: y + 35, textAnchor: "middle", fill: "#cbd5e1", fontSize: 10, fontFamily: "ui-sans-serif, system-ui, sans-serif" }, subtitle),
                    badge && svgEl("text", { x: x + w / 2, y: y + 48, textAnchor: "middle", fill: "#94a3b8", fontSize: 9, fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace" }, badge)
                  );

                const pill = (cx, cy, w, text, textColor = "#e2e8f0", borderColor = "#334155") =>
                  svgEl(
                    "g",
                    { key: text + cx + cy },
                    svgEl("rect", { x: cx - w / 2, y: cy - 9, width: w, height: 18, rx: 9, fill: "#020617", stroke: borderColor, strokeWidth: 1 }),
                    svgEl("text", { x: cx, y: cy + 3, textAnchor: "middle", fill: textColor, fontSize: 9.5, fontWeight: "600", fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace" }, text)
                  );

                return svgEl(
                  "svg",
                  {
                    viewBox: "0 0 1160 572",
                    className: "w-full min-w-[920px] h-auto block select-none",
                    role: "img",
                    "aria-label": "Zero Factory 13-stage state machine diagram across Human, Todo, Running, and Done columns"
                  },
                  svgEl(
                    "defs",
                    null,
                    svgEl("marker", { id: "zfk-arrow", viewBox: "0 0 10 10", refX: 8, refY: 5, markerWidth: 6, markerHeight: 6, orient: "auto-start-reverse" },
                      svgEl("path", { d: "M 0 1 L 10 5 L 0 9 z", fill: "#94a3b8" })
                    ),
                    svgEl("marker", { id: "zfk-arrow-amber", viewBox: "0 0 10 10", refX: 8, refY: 5, markerWidth: 6, markerHeight: 6, orient: "auto-start-reverse" },
                      svgEl("path", { d: "M 0 1 L 10 5 L 0 9 z", fill: "#fbbf24" })
                    ),
                    svgEl("marker", { id: "zfk-arrow-emerald", viewBox: "0 0 10 10", refX: 8, refY: 5, markerWidth: 6, markerHeight: 6, orient: "auto-start-reverse" },
                      svgEl("path", { d: "M 0 1 L 10 5 L 0 9 z", fill: "#34d399" })
                    ),
                    svgEl("marker", { id: "zfk-arrow-rose", viewBox: "0 0 10 10", refX: 8, refY: 5, markerWidth: 6, markerHeight: 6, orient: "auto-start-reverse" },
                      svgEl("path", { d: "M 0 1 L 10 5 L 0 9 z", fill: "#fb7185" })
                    )
                  ),

                  // Phase 1 Swimlane (y: 12..210)
                  svgEl("rect", { x: 14, y: 12, width: 1132, height: 198, rx: 12, fill: "#0f172a", stroke: "#1e293b", strokeWidth: 1 }),
                  svgEl("text", { x: 30, y: 31, fill: "#818cf8", fontSize: 10, fontWeight: "700", letterSpacing: "0.08em" }, "PHASE 1 • INTAKE & SEQUENTIAL EGM TRIAGE"),

                  // Phase 2 Swimlane (y: 246..412)
                  svgEl("rect", { x: 14, y: 246, width: 1132, height: 166, rx: 12, fill: "#0f172a", stroke: "#1e293b", strokeWidth: 1 }),
                  svgEl("text", { x: 224, y: 265, fill: "#34d399", fontSize: 10, fontWeight: "700", letterSpacing: "0.08em" }, "PHASE 2 • AUTONOMOUS BUILD, PRECOMMIT, PR REVIEW & HUMAN MERGE"),

                  // Phase 3 Swimlane (y: 446..562)
                  svgEl("rect", { x: 14, y: 446, width: 1132, height: 116, rx: 12, fill: "#0f172a", stroke: "#1e293b", strokeWidth: 1 }),
                  svgEl("text", { x: 500, y: 465, fill: "#fbbf24", fontSize: 10, fontWeight: "700", letterSpacing: "0.08em" }, "PHASE 3 • SELF-HEALING RECOVERY & HUMAN ESCALATION"),

                  // --- PHASE 1 ARROWS (drawn behind pills/nodes where appropriate) ---
                  // triage -> grill / spec_draft
                  svgEl("path", { d: "M 182 100 L 244 100", stroke: "#94a3b8", strokeWidth: 1.5, fill: "none", markerEnd: "url(#zfk-arrow)" }),
                  svgEl("text", { x: 213, y: 92, textAnchor: "middle", fill: "#cbd5e1", fontSize: 9 }, "Grill / EGM"),

                  // grill/spec_draft <-> interview
                  svgEl("path", { d: "M 320 128 L 320 150", stroke: "#94a3b8", strokeWidth: 1.4, strokeDasharray: "4 3", fill: "none", markerEnd: "url(#zfk-arrow)" }),
                  svgEl("text", { x: 294, y: 143, textAnchor: "middle", fill: "#94a3b8", fontSize: 9 }, "ask Q"),
                  svgEl("path", { d: "M 368 152 L 368 130", stroke: "#94a3b8", strokeWidth: 1.4, strokeDasharray: "4 3", fill: "none", markerEnd: "url(#zfk-arrow)" }),
                  svgEl("text", { x: 396, y: 143, textAnchor: "middle", fill: "#94a3b8", fontSize: 9 }, "reply"),

                  // grill / spec_draft -> spec_audit
                  svgEl("path", { d: "M 442 100 L 506 100", stroke: "#94a3b8", strokeWidth: 1.5, fill: "none", markerEnd: "url(#zfk-arrow)" }),
                  svgEl("text", { x: 474, y: 92, textAnchor: "middle", fill: "#cbd5e1", fontSize: 9 }, "spec ready"),

                  // spec_audit -> spec_approval
                  svgEl("path", { d: "M 686 100 L 752 100", stroke: "#94a3b8", strokeWidth: 1.5, fill: "none", markerEnd: "url(#zfk-arrow)" }),
                  svgEl("text", { x: 719, y: 92, textAnchor: "middle", fill: "#cbd5e1", fontSize: 9 }, "audited"),

                  // Reject loop: spec_approval -> spec_draft (dedicated top channel y=50)
                  svgEl("path", { d: "M 847 72 L 847 50 L 344 50 L 344 70", stroke: "#fb7185", strokeWidth: 1.4, strokeDasharray: "4 3", fill: "none", markerEnd: "url(#zfk-arrow-rose)" }),
                  pill(595, 50, 146, "reject (2–3 rounds)", "#fda4af", "#881337"),

                  // Approve path: spec_approval -> building (dedicated inter-phase channel y=228)
                  svgEl("path", { d: "M 847 128 L 847 228 L 119 228 L 119 300", stroke: "#34d399", strokeWidth: 1.8, fill: "none", markerEnd: "url(#zfk-arrow-emerald)" }),
                  pill(495, 228, 224, "approve [--split] ➔ Todo (building)", "#6ee7b7", "#065f46"),

                  // --- PHASE 1 NODES ---
                  node(32, 72, 150, 56, "#3b0724", "#f43f5e", "triage", "Human Column", "human • 0 tokens"),
                  node(246, 72, 196, 56, "#064e3b", "#10b981", "grill / spec_draft", "Todo ➔ Running", "zf-orchestrator"),
                  node(246, 152, 196, 48, "#3b0724", "#f43f5e", "interview", "Human Column • Q&A", null),
                  node(508, 72, 178, 56, "#064e3b", "#10b981", "spec_audit", "Todo ➔ Running", "zf-goldfish"),
                  node(754, 72, 186, 56, "#3b0724", "#f43f5e", "spec_approval", "Human Column", "human • approve/reject"),

                  // --- PHASE 2 ARROWS ---
                  // building -> packaging
                  svgEl("path", { d: "M 206 331 L 274 331", stroke: "#94a3b8", strokeWidth: 1.5, fill: "none", markerEnd: "url(#zfk-arrow)" }),
                  svgEl("text", { x: 240, y: 323, textAnchor: "middle", fill: "#cbd5e1", fontSize: 9 }, "exit 0"),

                  // packaging -> review
                  svgEl("path", { d: "M 456 331 L 524 331", stroke: "#94a3b8", strokeWidth: 1.5, fill: "none", markerEnd: "url(#zfk-arrow)" }),
                  svgEl("text", { x: 490, y: 323, textAnchor: "middle", fill: "#cbd5e1", fontSize: 9 }, "PR opened"),

                  // review -> awaiting_merge
                  svgEl("path", { d: "M 706 331 L 774 331", stroke: "#34d399", strokeWidth: 1.6, fill: "none", markerEnd: "url(#zfk-arrow-emerald)" }),
                  svgEl("text", { x: 740, y: 323, textAnchor: "middle", fill: "#6ee7b7", fontSize: 9 }, "approved"),

                  // awaiting_merge -> done
                  svgEl("path", { d: "M 950 331 L 1008 331", stroke: "#34d399", strokeWidth: 1.6, fill: "none", markerEnd: "url(#zfk-arrow-emerald)" }),
                  svgEl("text", { x: 979, y: 323, textAnchor: "middle", fill: "#6ee7b7", fontSize: 9 }, "merged"),

                  // Precommit fail loop: packaging -> building (y=282)
                  svgEl("path", { d: "M 366 302 L 366 282 L 166 282 L 166 300", stroke: "#fbbf24", strokeWidth: 1.4, strokeDasharray: "4 3", fill: "none", markerEnd: "url(#zfk-arrow-amber)" }),
                  pill(266, 282, 134, "precommit fail (≤3x)", "#fde68a", "#78350f"),

                  // Changes requested loop: review -> building (y=390)
                  svgEl("path", { d: "M 616 360 L 616 390 L 162 390 L 162 362", stroke: "#fbbf24", strokeWidth: 1.4, strokeDasharray: "4 3", fill: "none", markerEnd: "url(#zfk-arrow-amber)" }),
                  pill(505, 390, 198, "changes requested ➔ building", "#fde68a", "#78350f"),

                  // --- PHASE 2->3 & PHASE 3 ARROWS ---
                  // 3x retries exhausted: packaging -> recovery (inter-phase channel y=429)
                  svgEl("path", { d: "M 366 360 L 366 429 L 465 429 L 465 474", stroke: "#fbbf24", strokeWidth: 1.6, fill: "none", markerEnd: "url(#zfk-arrow-amber)" }),
                  pill(465, 429, 236, "3x retries exhausted (recovery = 0)", "#fde68a", "#78350f"),

                  // Recovery -> building (recover --guidance, vertical at x=112, clear of headers)
                  svgEl("path", { d: "M 340 504 L 112 504 L 112 362", stroke: "#34d399", strokeWidth: 1.6, fill: "none", markerEnd: "url(#zfk-arrow-emerald)" }),
                  pill(226, 504, 134, "recover --guidance", "#6ee7b7", "#065f46"),

                  // Recovery -> blocked
                  svgEl("path", { d: "M 590 504 L 774 504", stroke: "#fb7185", strokeWidth: 1.6, fill: "none", markerEnd: "url(#zfk-arrow-rose)" }),
                  pill(682, 504, 166, "report-bug / block / 2nd", "#fda4af", "#881337"),

                  // Human override: blocked -> building (bottom channel y=549, vertical at x=62)
                  svgEl("path", { d: "M 863 532 L 863 549 L 62 549 L 62 362", stroke: "#94a3b8", strokeWidth: 1.3, strokeDasharray: "4 3", fill: "none", markerEnd: "url(#zfk-arrow)" }),
                  pill(465, 549, 224, "human ⚡ Recover Task ➔ building", "#cbd5e1", "#334155"),

                  // --- PHASE 2 NODES ---
                  node(32, 302, 174, 58, "#064e3b", "#10b981", "building", "Todo ➔ Running", "zf-builder"),
                  node(276, 302, 180, 58, "#0c4a6e", "#38bdf8", "packaging", "Running (awaiting_pr)", "dispatcher • 0 tokens"),
                  node(526, 302, 180, 58, "#064e3b", "#10b981", "review", "Todo ➔ Running", "zf-reviewer (≤2 rnds)"),
                  node(776, 302, 174, 58, "#134e4a", "#14b8a6", "awaiting_merge", "Human Column (Top)", "human • PR ready"),
                  node(1010, 302, 118, 58, "#2e1065", "#a78bfa", "done", "Done Column", "terminal • FTS5"),

                  // --- PHASE 3 NODES ---
                  node(340, 476, 250, 56, "#78350f", "#f59e0b", "recovery", "Todo ➔ Running (Max 1x)", "zf-orchestrator"),
                  node(776, 476, 174, 56, "#4c0519", "#f43f5e", "blocked", "Human Column", "human • escalation")
                );
              })()
            )
          ),

          // 2. The 7-Step End-to-End Autonomous Lifecycle
          React.createElement(
            "div",
            { className: "space-y-3 pt-3 border-t border-slate-800" },
            React.createElement("div", { className: "text-xs font-bold text-slate-200 uppercase tracking-wider" }, "End-to-End Autonomous Execution Flow"),
            React.createElement(
              "div",
              { className: "grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs" },
              [
                {
                  num: "1",
                  title: "Goal Ingestion",
                  badge: "Human: triage",
                  bcolor: "text-indigo-100 bg-indigo-900/90 border-indigo-500/70",
                  desc: "Submit goals, epics, or synced GitHub issues via CLI or UI. Parked in Human (triage) with 0 tokens until you click Grill, EGM, or Auto EGM (or routed straight into Auto EGM at creation when board Auto EGM is enabled)."
                },
                {
                  num: "2",
                  title: "Sequential EGM / Auto EGM",
                  badge: "Todo ➔ Running",
                  bcolor: "text-purple-100 bg-purple-900/90 border-purple-500/70",
                  desc: "zf-orchestrator drafts the technical spec (pausing in Human: interview for interactive EGM, or committing to reversible defaults in Auto EGM), then read-only zf-goldfish runs a zero-context audit (spec_audit). REVISION REQUESTED verdicts auto-route back to zf-orchestrator (up to 2 rounds) before parking in Human: spec_approval."
                },
                {
                  num: "3",
                  title: "Human Release Gate",
                  badge: "Human ➔ Todo",
                  bcolor: "text-sky-100 bg-sky-900/90 border-sky-500/70",
                  desc: "Operator approves in Human (spec_approval) via UI or CLI (approve [--split]), promoting single-repo tasks to Todo (building) or splitting multi-repo epics."
                },
                {
                  num: "4",
                  title: "Worktree & Build",
                  badge: "Running: building",
                  bcolor: "text-emerald-100 bg-emerald-900/90 border-emerald-500/70",
                  desc: "Dispatcher enforces capacity & (status, assignee) invariants, provisions ~/.zerofactory/workspaces/<board>/worktrees/<task_id>, and launches zf-builder."
                },
                {
                  num: "5",
                  title: "Precommit, Slop Gate & PR",
                  badge: "Running: packaging",
                  bcolor: "text-sky-100 bg-sky-900/90 border-sky-500/70",
                  desc: "Dispatcher runs .zerofactory/precommit.sh (format ➔ build ➔ tests) and the zero-token Anti-Slop Gate (blocking debuggers, placeholder comments, skipped or assertion-free tests, untested >20-line production diffs excluding .zerofactory/ tooling and repo setup tasks, and Do Not Touch file edits, up to 3 retries; >1,000-line diffs emit a reviewer warning), merges latest main, pushes, and opens a GitHub PR (0 LLM tokens)."
                },
                {
                  num: "6",
                  title: "Thematic Review",
                  badge: "Running: review",
                  bcolor: "text-cyan-100 bg-cyan-900/90 border-cyan-500/70",
                  desc: "zf-reviewer inspects the pre-digested Diff Hygiene Scorecard (including mock-overload warnings) and conducts up to 2 cumulative rounds per PR (Correctness & Tests ➔ Verification & Polish). Round 1 rework loops to Todo (building); unresolved Round 2 escalates to Human (blocked); approval moves to Human (awaiting_merge)."
                },
                {
                  num: "7",
                  title: "Human Merge",
                  badge: "Human ➔ Done",
                  bcolor: "text-teal-100 bg-teal-900/90 border-teal-500/70",
                  desc: "Approved PRs surface at the top of Human (awaiting_merge). Once merged on GitHub, dispatcher marks Done, prunes the worktree, and extracts SQLite FTS5 memory."
                }
              ].map((step, idx) =>
                React.createElement(
                  "div",
                  { key: idx, className: "bg-slate-950/80 border border-slate-700/80 rounded-xl p-3.5 flex flex-col justify-between space-y-2 relative group hover:border-slate-500 transition-colors shadow-sm" },
                  React.createElement(
                    "div",
                    { className: "space-y-1.5" },
                    React.createElement(
                      "div",
                      { className: "flex items-center justify-between gap-1" },
                      React.createElement("span", { className: "w-6 h-6 rounded-full bg-indigo-900/90 text-indigo-100 font-mono font-bold text-xs flex items-center justify-center shrink-0 border border-indigo-500/60 shadow-xs" }, step.num),
                      React.createElement("span", { className: "text-xs font-mono px-2 py-0.5 rounded border font-bold truncate shadow-xs " + step.bcolor }, step.badge)
                    ),
                    React.createElement("div", { className: "text-xs font-bold text-white leading-tight pt-0.5" }, step.title),
                    React.createElement("p", { className: "text-xs text-slate-200 leading-snug m-0 font-normal break-words" }, step.desc)
                  )
                )
              )
            )
          ),

          // 3. Two Callouts: Feedback Loop + HITL Gates
          React.createElement(
            "div",
            { className: "grid grid-cols-1 md:grid-cols-2 gap-3.5 pt-2" },
            // Loopback Callout
            React.createElement(
              "div",
              { className: "p-4.5 bg-purple-950/50 border border-purple-600/70 rounded-xl space-y-2 text-xs shadow-sm" },
              React.createElement("div", { className: "font-bold flex items-center gap-2 text-purple-200 text-sm" }, "↩️ Reviewer Feedback Loop:"),
              React.createElement(
                "p",
                { className: "text-slate-100 text-xs leading-relaxed m-0 font-normal" },
                "When ",
                React.createElement("span", { className: "font-mono text-purple-200 bg-slate-900 px-1.5 py-0.5 rounded border border-purple-500/60 font-bold" }, "zf-reviewer"),
                " requests changes during review rounds in ",
                React.createElement("span", { className: "font-mono text-emerald-200 bg-slate-900 px-1.5 py-0.5 rounded border border-emerald-500/60 font-bold" }, "Running"),
                ", the dispatcher routes the ticket back to ",
                React.createElement("span", { className: "font-mono text-sky-200 bg-slate-900 px-1.5 py-0.5 rounded border border-sky-500/60 font-bold" }, "Todo"),
                " assigned to ",
                React.createElement("span", { className: "font-mono text-emerald-200 bg-slate-900 px-1.5 py-0.5 rounded border border-emerald-500/60 font-bold" }, "zf-builder"),
                ". The builder updates code and tests on the same branch, triggering automatic re-review."
              )
            ),
            // HITL Safety Gates
            React.createElement(
              "div",
              { className: "p-4.5 bg-amber-950/40 border border-amber-600/70 rounded-xl space-y-2 text-xs shadow-sm" },
              React.createElement("div", { className: "font-bold flex items-center gap-2 text-amber-200 text-sm" }, "🛡️ Human-in-the-Loop (HITL) Safety Gates:"),
              React.createElement(
                "p",
                { className: "text-slate-100 text-xs leading-relaxed m-0 font-normal" },
                React.createElement("strong", { className: "text-amber-200 font-bold" }, "PR Merge Gate: "),
                "Agents NEVER auto-merge to main. Every task produces an isolated PR; approved tasks surface at the top of ",
                React.createElement("span", { className: "font-mono text-teal-200 bg-slate-900 px-1.5 py-0.5 rounded border border-teal-500/60 font-bold" }, "Human (awaiting_merge)"),
                " until a human reviews and merges on GitHub. ",
                React.createElement("strong", { className: "text-amber-200 font-bold" }, "Autonomous Recovery & Escalation: "),
                "3× failure-exhausted tasks route once to ",
                React.createElement("span", { className: "font-mono text-amber-200 bg-slate-900 px-1.5 py-0.5 rounded border border-amber-500/60 font-bold" }, "Todo (recovery)"),
                " for ",
                React.createElement("span", { className: "font-mono text-purple-200 bg-slate-900 px-1.5 py-0.5 rounded border border-purple-500/60 font-bold" }, "zf-orchestrator"),
                " diagnosis before escalating to ",
                React.createElement("span", { className: "font-mono text-rose-200 bg-slate-900 px-1.5 py-0.5 rounded border border-rose-500/60 font-bold" }, "Human (blocked)"),
                "."
              )
            )
          )
        )
      );
    };

    const renderSpecialistsSection = () => {
      const specialists = [
        {
          name: "zf-orchestrator",
          title: "Pipeline Overseer & Elephant Planner",
          color: "border-indigo-500/70 bg-indigo-950/40 text-indigo-100",
          badge: "Indigo Profile (Pipeline Overseer)",
          desc: "Supervises the Kanban board, drafts technical specifications in triage, decomposes user epics into atomic tickets, schedules task execution, and detects stuck or hung worker processes.",
          responsibilities: [
            "Drafts end-to-end technical specifications, system contracts, and acceptance criteria in Triage",
            "Autonomously scans projects via Codebase Improvement Scanner strictly for technical debt (Ponytail ladder of laziness — never new product features) to file evidence-backed Todo tasks for zf-builder",
            "Optionally runs Scheduled PO Ideation (off by default) to propose at most 1 grounded P3 big-feature vertical slice (~300–600 net LOC) in Human: triage using a <= 32 KB multi-repo pre-digest with follow-up increment continuity",
            "Audits repository for dead code (Rung 1), stdlib reuse (Rungs 2-3), and anti-overengineering (Rung 6)",
            "Decomposes high-level goals into structured sub-tasks using kanban_decomposer",
            "Diagnoses failure logs and executes autonomous self-recovery for stuck tasks (strictly capped at 1 attempt)",
            "Manages ticket handoffs between zf-builder and zf-reviewer",
            "Escalates unresolvable blockers and human reviews",
            "Monitors queue health & executes 1-shot autonomous recovery (recovery stage) on 3x failure-exhausted tasks"
          ],
          dir: "~/.hermes/profiles/zf-orchestrator/"
        },
        {
          name: "zf-goldfish",
          title: "Spec Auditor & Gatekeeper",
          color: "border-amber-500/70 bg-amber-950/40 text-amber-100",
          badge: "Amber Profile (Spec Auditor)",
          desc: "Conducts zero-context adversarial reviews on drafted specifications during sequential triage, enforcing the Ponytail 7-Rung Ladder of Laziness and concrete testability criteria.",
          responsibilities: [
            "Performs zero-context adversarial audits on specifications drafted by zf-orchestrator",
            "Enforces Ponytail 7-rung Ladder of Laziness: stdlib-first, surgical minimal diffs, zero package bloat",
            "Verifies explicit acceptance criteria, clear contract boundaries, and edge-case coverage",
            "Flags architectural ambiguities and unmitigated risks before human sign-off",
            "Surfaces blockers and actionable nits back to the operator or planner"
          ],
          dir: "~/.hermes/profiles/zf-goldfish/"
        },
        {
          name: "zf-builder",
          title: "Senior Software Engineer",
          color: "border-emerald-500/70 bg-emerald-950/40 text-emerald-100",
          badge: "Emerald Profile (Senior Engineer)",
          desc: "Takes tickets from Todo into Running, operating in an isolated Git worktree. Writes clean code and tests applying the Ponytail Ladder of Laziness.",
          responsibilities: [
            "Operates inside dedicated Git worktrees (~/.zerofactory/workspaces/<board>/worktrees/<task_id>)",
            "Never touches or modifies the repository main branch directly",
            "Applies the 7-rung Ladder of Laziness: stdlib-first, surgical diffs, and zero package bloat",
            "Writes production code alongside automated unit and integration tests",
            "Verifies test suites pass cleanly before committing and opening PRs"
          ],
          dir: "~/.hermes/profiles/zf-builder/"
        },
        {
          name: "zf-reviewer",
          title: "Quality Gatekeeper",
          color: "border-purple-500/70 bg-purple-950/40 text-purple-100",
          badge: "Purple Profile (Quality Gatekeeper)",
          desc: "Conducts thematic code reviews on open Pull Requests. Capped strictly at 2 progressive rounds (Correctness & Tests ➔ Verification & Polish) before human merge.",
          responsibilities: [
            "Round 1: Testing coverage, edge cases, and functional correctness",
            "Round 2: Verification, polish, clean code & Ponytail anti-overengineering review",
            "Pre-digested git diff and commit history provided directly in prompt context to minimize redundant exploration",
            "Approves PR and moves task to Human (awaiting_merge) for merge"
          ],
          dir: "~/.hermes/profiles/zf-reviewer/"
        }
      ];

      return React.createElement(
        "div",
        { className: "space-y-5" },
        React.createElement(
          "div",
          { className: "grid grid-cols-1 md:grid-cols-2 lg:grid-cols-2 xl:grid-cols-4 gap-5" },
          specialists.map((agent, i) =>
            React.createElement(
              "div",
              { key: i, className: "flex flex-col bg-slate-900/80 border rounded-2xl p-5 space-y-4 shadow-lg " + agent.color.split(" ")[0] },
              React.createElement(
                "div",
                { className: "flex items-center justify-between gap-2" },
                React.createElement("h3", { className: "text-base font-bold text-white font-mono m-0" }, agent.name),
                React.createElement("span", { className: "text-xs font-bold px-2.5 py-1 rounded-full border shadow-xs " + agent.color }, agent.badge)
              ),
              React.createElement("p", { className: "text-xs font-bold text-slate-200 m-0" }, agent.title),
              React.createElement("p", { className: "text-xs text-slate-100 leading-relaxed m-0 flex-1 font-normal" }, agent.desc),
              React.createElement(
                "div",
                { className: "space-y-2 pt-3 border-t border-slate-700/80" },
                React.createElement("span", { className: "text-xs font-bold text-slate-200 uppercase tracking-wider block" }, "Core Responsibilities:"),
                React.createElement(
                  "ul",
                  { className: "list-disc list-inside space-y-1.5 text-xs text-slate-200 m-0 p-0 leading-relaxed font-normal" },
                  agent.responsibilities.map((r, idx) =>
                    React.createElement("li", { key: idx, className: "leading-relaxed" }, r)
                  )
                )
              ),
              React.createElement(
                "div",
                { className: "pt-3 text-xs font-mono text-slate-300 border-t border-slate-700/70 flex items-center justify-between gap-2" },
                React.createElement("span", { className: "font-semibold text-slate-300" }, "Profile Path:"),
                React.createElement("span", { className: "text-indigo-200 bg-slate-950 px-2 py-1 rounded-md border border-slate-700 font-bold select-all" }, agent.dir)
              )
            )
          )
        ),
        React.createElement(
          "div",
          { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs" },
          React.createElement(
            "div",
            { className: "space-y-1" },
            React.createElement("div", { className: "font-bold text-indigo-300" }, "🤖 Unified Agents Tab (AI Sessions • Activity • Summaries • Repository Memory)"),
            React.createElement(
              "p",
              { className: "text-slate-200 leading-relaxed m-0 font-normal" },
              "Monitor live Active/Stuck/Idle status, stop running sessions, click any specialist card to filter AI Sessions and the board-scoped Activity timeline, review deterministic Overview Summaries & opt-in AI Session Analytics (with 1-click Create Task), or browse/reflect Repository Memory from a single top-level Agents view."
            )
          ),
          React.createElement(
            "button",
            {
              type: "button",
              className: "px-3.5 py-2 rounded-xl text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-xs transition-colors cursor-pointer shrink-0",
              onClick: () => setActiveView && setActiveView("agents")
            },
            "Open Agents Tab →"
          )
        )
      );
    };

    const renderLifecycleSection = () => {
      const columns = [
        { id: "human", title: "Human", desc: "All human decision gates & escalations (0 LLM tokens), sorted by urgency: awaiting_merge, spec_approval, interview, blocked, triage.", trigger: "Goal created, PR approved, or escalation" },
        { id: "todo", title: "Todo", desc: "AI execution queue waiting for concurrency slots across 6 stages: grill, spec_draft, spec_audit, building, review, and recovery.", trigger: "Activated by human, approved, scanner, or rework" },
        { id: "running", title: "Running", desc: "Active AI worker sessions inside isolated Git worktrees plus deterministic packaging (precommit & PR, 0 LLM tokens).", trigger: "Autonomous pickup by dispatcher" },
        { id: "done", title: "Done", desc: "Terminal completed & merged tickets. Worktrees pruned and repository memory extracted to SQLite FTS5.", trigger: "PR merged on GitHub or closed" }
      ];

      return React.createElement(
        "div",
        { className: "space-y-6" },
        React.createElement(
          "div",
          { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-4 shadow-md" },
          React.createElement("h3", { className: "text-sm font-bold text-white m-0 flex items-center gap-2 tracking-wide" }, "🔄 4-Column Actor-Based Kanban Workflow"),
          React.createElement(
            "div",
            { className: "grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 pt-1" },
            columns.map((c) =>
              React.createElement(
                "div",
                { key: c.id, className: "bg-slate-950/80 border border-slate-700/80 rounded-xl p-4.5 space-y-2.5 shadow-sm" },
                React.createElement(
                  "div",
                  { className: "flex items-center justify-between gap-2" },
                  React.createElement("span", { className: "text-sm font-bold uppercase tracking-wider text-indigo-300" }, c.title),
                  React.createElement("span", { className: "text-xs font-mono font-semibold px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-200" }, c.id)
                ),
                React.createElement("p", { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" }, c.desc),
                React.createElement(
                  "div",
                  { className: "text-xs text-slate-300 pt-2 border-t border-slate-800 font-medium flex items-center justify-between gap-2 flex-wrap" },
                  React.createElement("span", null, "Trigger:"),
                  React.createElement("span", { className: "text-white font-semibold bg-slate-900 px-2 py-0.5 rounded border border-slate-700/80" }, c.trigger)
                )
              )
            )
          )
        ),
        React.createElement(
          "div",
          { className: "bg-gradient-to-br from-purple-950/50 via-slate-900/80 to-slate-900/80 border border-purple-600/70 rounded-2xl p-4 sm:p-6 space-y-3 shadow-md" },
          React.createElement(
            "div",
            { className: "flex items-center gap-3" },
            React.createElement("div", { className: "p-2.5 rounded-xl bg-purple-900/80 text-purple-200 border border-purple-500/50 shadow-xs" }, renderPrIcon("w-4 h-4")),
            React.createElement("h3", { className: "text-base font-bold text-white m-0 tracking-wide" }, "Pull Request Tracking & Verification")
          ),
          React.createElement(
            "p",
            { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" },
            "Tasks with active GitHub Pull Requests display an interactive PR link badge directly on the Kanban card. You can click the badge to jump straight to the GitHub review interface. Use the toolbar's ",
            React.createElement("span", { className: "font-mono text-purple-200 bg-slate-900 px-1.5 py-0.5 rounded border border-purple-500/60 font-bold text-xs" }, "Has PR"),
            " filter button to instantly isolate all tickets currently under active Pull Request review."
          )
        ),
        React.createElement(
          "div",
          { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-4 shadow-md" },
          React.createElement(
            "div",
            { className: "flex items-center justify-between flex-wrap gap-2 pb-2 border-b border-slate-800" },
            React.createElement("h3", { className: "text-sm font-bold text-white m-0 flex items-center gap-2 tracking-wide" }, "🛠️ Self-Healing, Process Reaping & Autonomous Recovery"),
            React.createElement("span", { className: "text-xs font-mono text-emerald-200 bg-emerald-950/80 px-3 py-1 rounded-md border border-emerald-500/60 font-semibold" }, "3-Tier Fault Tolerance")
          ),
          React.createElement(
            "p",
            { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" },
            "Tasks that fail build or test gates, hit worker crashes, or hang never get silently stranded. Zero Factory employs a three-tier recovery model combining deterministic zero-token process reaping, autonomous agent diagnosis, and human override gates:"
          ),
          React.createElement(
            "div",
            { className: "grid grid-cols-1 md:grid-cols-3 gap-4 pt-1 text-xs" },
            [
              {
                title: "1. Deterministic Reaper (0 Tokens)",
                badge: "Dispatcher Reaper",
                badgeColor: "bg-emerald-950 border-emerald-500/70 text-emerald-200",
                desc: "The built-in dispatcher reaper (dispatcher/reaper.py) audits active processes every 30s without invoking LLMs. Dead or orphaned sessions are reaped and restored to Todo (worker_recovered), and invalid (status, assignee) pairs are auto-repaired."
              },
              {
                title: "2. Autonomous Recovery Stage (Max 1)",
                badge: "zf-orchestrator",
                badgeColor: "bg-indigo-950 border-indigo-500/70 text-indigo-200",
                desc: "When a task exhausts 3 retries (worker crash/timeout, precommit, or merge conflict) and orchestrator_recovery_count < 1, it routes to Todo (recovery). zf-orchestrator inspects failure logs and runs recover --guidance, report-bug, or block."
              },
              {
                title: "3. Operator Rescue & HITL Gate",
                badge: "Human Column",
                badgeColor: "bg-purple-950 border-purple-500/70 text-purple-200",
                desc: "Post-recovery failures or external blockers escalate to Human (blocked). Operators can inspect diagnostics and click '⚡ Recover Task' in the Task Detail modal or run hermes zerofactory recover <task_id> [--guidance] to re-dispatch."
              }
            ].map((tier, idx) =>
              React.createElement(
                "div",
                { key: idx, className: "bg-slate-950/80 border border-slate-700/80 rounded-xl p-4.5 space-y-2.5 shadow-sm" },
                React.createElement(
                  "div",
                  { className: "flex items-center justify-between gap-2" },
                  React.createElement("span", { className: "text-xs font-bold text-white tracking-wide" }, tier.title),
                  React.createElement("span", { className: "text-[10px] font-mono px-2 py-0.5 rounded border font-semibold " + tier.badgeColor }, tier.badge)
                ),
                React.createElement("p", { className: "text-xs text-slate-200 leading-relaxed m-0 font-normal" }, tier.desc)
              )
            )
          )
        )
      );
    };

    const renderWorktreesSection = () => {
      return React.createElement(
        "div",
        { className: "space-y-6" },
        React.createElement(
          "div",
          { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-4 shadow-md" },
          React.createElement("h3", { className: "text-sm font-bold text-white m-0 tracking-wide" }, "🌳 The Git Worktree Isolation Model"),
          React.createElement(
            "p",
            { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" },
            "In traditional multi-agent systems, agents operate on the primary repository directory. This causes uncommitted file clashes, stash corruptions, and broken builds when parallel tasks run. Zero Factory completely eliminates this failure mode using dedicated Git worktrees."
          ),
          React.createElement(
            "div",
            { className: "p-4.5 bg-slate-950 border border-slate-700 rounded-xl space-y-2 font-mono text-xs text-slate-100 shadow-inner" },
            React.createElement("div", { className: "text-indigo-300 font-bold" }, "# Workspace Directory Structure"),
            React.createElement("div", { className: "text-white font-bold" }, "~/.zerofactory/workspaces/<board_slug>/"),
            React.createElement("div", { className: "pl-4 text-slate-300" }, "├── repos/"),
            React.createElement("div", { className: "pl-8 text-slate-300" }, "└── my-repo/              # Pristine origin mirror (auto-cloned on board setup, untouched by workers)"),
            React.createElement("div", { className: "pl-4 text-emerald-300 font-bold" }, "└── worktrees/"),
            React.createElement("div", { className: "pl-8 text-emerald-300 font-semibold" }, "├── zf-dev-9a4f210b/      # Isolated worktree for Task 1"),
            React.createElement("div", { className: "pl-12 text-slate-400" }, "└── my-repo/"),
            React.createElement("div", { className: "pl-8 text-emerald-300 font-semibold" }, "└── zf-dev-b72e189c/      # Isolated worktree for Task 2"),
            React.createElement("div", { className: "pl-12 text-slate-400" }, "└── my-repo/")
          ),
          React.createElement(
            "div",
            { className: "grid grid-cols-1 md:grid-cols-3 gap-4 pt-2" },
            [
              { title: "Auto-Clone & Guardrail", desc: "Repositories auto-clone into repos/ on board creation and worktree setup; if missing or auth fails, a Dashboard warning banner provides a one-click Clone Now button." },
              { title: "No Branch Conflicts", desc: "Workers branch cleanly from main without touching your active unstaged edits." },
              { title: "Parallel Test Suites & Cleanup", desc: "Multiple test runs execute simultaneously without file lock collisions, and merged worktrees are pruned automatically." }
            ].map((item, idx) =>
              React.createElement(
                "div",
                { key: idx, className: "p-4 bg-slate-950/80 border border-slate-700/80 rounded-xl space-y-1.5 shadow-sm" },
                React.createElement("h4", { className: "text-xs font-bold text-white m-0" }, item.title),
                React.createElement("p", { className: "text-xs text-slate-200 leading-relaxed m-0 font-normal" }, item.desc)
              )
            )
          )
        )
      );
    };

    const renderQualitySection = () => {
      return React.createElement(
        "div",
        { className: "space-y-6" },

        // 1. Precommit Pipeline Card
        React.createElement(
          "div",
          { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-5 shadow-md" },
          React.createElement(
            "div",
            { className: "flex items-center justify-between flex-wrap gap-2 pb-3 border-b border-slate-800" },
            React.createElement(
              "h3",
              { className: "text-base font-bold text-white m-0 flex items-center gap-2 tracking-wide" },
              React.createElement("span", null, "⚡"),
              "Deterministic Precommit Pipeline (.zerofactory/precommit.sh)"
            ),
            React.createElement(
              "span",
              { className: "text-xs font-mono px-2.5 py-0.5 rounded-full font-bold bg-amber-950/80 text-amber-300 border border-amber-800/60" },
              "Automated Quality Gate"
            )
          ),
          React.createElement(
            "p",
            { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" },
            "Zero Factory guarantees that no broken code, unformatted files, or failing tests reach a Pull Request. Before any commit or PR is generated, the dispatcher deterministically executes ",
            React.createElement("span", { className: "font-mono text-amber-300 bg-slate-950 px-1.5 py-0.5 rounded border border-slate-700 font-semibold" }, ".zerofactory/precommit.sh"),
            " inside the task's isolated Git worktree (timeout configurable via Settings → Precommit Timeout, default 300s, overridable via ",
            React.createElement("span", { className: "font-mono text-slate-200" }, "ZEROFACTORY_PRECOMMIT_TIMEOUT_SECONDS"),
            ") across three standard verification phases:"
          ),
          React.createElement(
            "div",
            { className: "grid grid-cols-1 md:grid-cols-3 gap-4" },
            [
              {
                phase: "1. Format & Lint",
                icon: "🎨",
                desc: "Runs automated linters (e.g. ruff check --fix, ruff format for Python; Prettier/ESLint for JS). Auto-installs missing tools to the system automatically and stages all formatted files."
              },
              {
                phase: "2. Build & Typecheck",
                icon: "🔨",
                desc: "Performs static syntax verification or bytecode compilation (e.g. python3 -m compileall, tsc --noEmit, cargo check) to guarantee zero syntax or import errors."
              },
              {
                phase: "3. Hermetic Tests",
                icon: "🧪",
                desc: "Executes the automated test suite (e.g. python3 -m pytest tests/ -q). Pull Requests are blocked from creation until all unit and integration tests pass cleanly with exit code 0."
              }
            ].map((p, idx) =>
              React.createElement(
                "div",
                { key: idx, className: "bg-slate-950/80 border border-slate-700/80 rounded-xl p-4.5 space-y-2 shadow-sm" },
                React.createElement(
                  "div",
                  { className: "flex items-center gap-2 font-bold text-white text-xs" },
                  React.createElement("span", null, p.icon),
                  p.phase
                ),
                React.createElement("p", { className: "text-xs text-slate-200 leading-relaxed m-0 font-normal" }, p.desc)
              )
            )
          ),
          React.createElement(
            "div",
            { className: "p-4.5 bg-amber-950/40 border border-amber-600/70 rounded-xl space-y-2 text-xs shadow-sm" },
            React.createElement("div", { className: "font-bold flex items-center gap-2 text-amber-200 text-sm" }, "🔁 Self-Healing Auto-Fix Feedback Loop:"),
            React.createElement(
              "p",
              { className: "text-slate-100 text-xs leading-relaxed m-0 font-normal" },
              "If precommit checks fail, the dispatcher does ",
              React.createElement("strong", { className: "text-white" }, "not"),
              " abandon the task or bother human reviewers. It captures the exact terminal stdout/stderr failure logs and re-spawns ",
              React.createElement("span", { className: "font-mono text-emerald-200 bg-slate-900 px-1.5 py-0.5 rounded border border-emerald-500/60 font-bold" }, "zf-builder"),
              " with the error trace to auto-fix regressions (up to 3 retries) before opening the PR."
            )
          ),
          React.createElement(
            "div",
            { className: "flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2 text-xs text-slate-300 font-medium" },
            React.createElement("span", null, "Setup trigger: 1-click warning banner on Kanban board, Board Settings modal, or CLI:"),
            React.createElement("span", { className: "font-mono text-amber-300 bg-slate-950 px-2.5 py-1 rounded-lg border border-slate-700 select-all shrink-0" }, "hermes zerofactory setup-repo --board <slug>")
          )
        ),

        // 1b. Worktree Pre-Start Hook Card
        React.createElement(
          "div",
          { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-5 shadow-md" },
          React.createElement(
            "div",
            { className: "flex items-center justify-between flex-wrap gap-2 pb-3 border-b border-slate-800" },
            React.createElement(
              "h3",
              { className: "text-base font-bold text-white m-0 flex items-center gap-2 tracking-wide" },
              React.createElement("span", null, "🚀"),
              "Worktree Pre-Start Hook (.zerofactory/prestart.sh)"
            ),
            React.createElement(
              "span",
              { className: "text-xs font-mono px-2.5 py-0.5 rounded-full font-bold bg-emerald-950/80 text-emerald-300 border border-emerald-800/60" },
              "0-Token Worktree Bootstrap"
            )
          ),
          React.createElement(
            "p",
            { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" },
            "Before launching ",
            React.createElement("span", { className: "font-mono text-emerald-200 bg-slate-950 px-1.5 py-0.5 rounded border border-emerald-700/60 font-semibold" }, "zf-builder"),
            " or ",
            React.createElement("span", { className: "font-mono text-emerald-200 bg-slate-950 px-1.5 py-0.5 rounded border border-emerald-700/60 font-semibold" }, "zf-reviewer"),
            " inside a task worktree, the dispatcher checks for ",
            React.createElement("span", { className: "font-mono text-emerald-300 bg-slate-950 px-1.5 py-0.5 rounded border border-slate-700 font-semibold" }, ".zerofactory/prestart.sh"),
            " and runs it deterministically (300s default timeout; bypass via ",
            React.createElement("span", { className: "font-mono text-slate-200" }, "ZEROFACTORY_SKIP_PRESTART=1"),
            ") so workers never waste initial turns hydrating dependencies or probing the environment:"
          ),
          React.createElement(
            "div",
            { className: "grid grid-cols-1 md:grid-cols-3 gap-4" },
            [
              {
                phase: "Exit 0 → Context Injected",
                icon: "✅",
                desc: "Hydrates worktree-local dependencies (e.g. node_modules, .env, pinned Python test stack), runs a fast baseline compile check, and injects concise stdout (<= 4,000 chars) into the worker's prompt."
              },
              {
                phase: "Exit != 0 → Upfront Warning",
                icon: "⚠️",
                desc: "Injects a prominent Worktree Pre-Start Warning with the exact failure tail into the worker prompt so builders and reviewers see baseline/env issues immediately without discovery turns."
              },
              {
                phase: "Exit 78 → Hard Block",
                icon: "🛑",
                desc: "Reserved for EX_CONFIG hard environment blocks (e.g. missing primary runtime). Aborts worker spawn cleanly without spending a single LLM token."
              }
            ].map((p, idx) =>
              React.createElement(
                "div",
                { key: idx, className: "bg-slate-950/80 border border-slate-700/80 rounded-xl p-4.5 space-y-2 shadow-sm" },
                React.createElement(
                  "div",
                  { className: "flex items-center gap-2 font-bold text-white text-xs" },
                  React.createElement("span", null, p.icon),
                  p.phase
                ),
                React.createElement("p", { className: "text-xs text-slate-200 leading-relaxed m-0 font-normal" }, p.desc)
              )
            )
          ),
          React.createElement(
            "div",
            { className: "flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2 text-xs text-slate-300 font-medium" },
            React.createElement("span", null, "Setup trigger: 1-click recommendation banner on Kanban board, Board Settings modal, or CLI:"),
            React.createElement("span", { className: "font-mono text-emerald-300 bg-slate-950 px-2.5 py-1 rounded-lg border border-slate-700 select-all shrink-0" }, "hermes zerofactory setup-prestart --board <slug>")
          )
        ),

        // 2. OpenWiki Context Optimization Card
        React.createElement(
          "div",
          { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-5 shadow-md" },
          React.createElement(
            "div",
            { className: "flex items-center justify-between flex-wrap gap-2 pb-3 border-b border-slate-800" },
            React.createElement(
              "h3",
              { className: "text-base font-bold text-white m-0 flex items-center gap-2 tracking-wide" },
              React.createElement("span", null, "📖"),
              "OpenWiki Architecture Knowledge Base (openwiki/)"
            ),
            React.createElement(
              "span",
              { className: "text-xs font-mono px-2.5 py-0.5 rounded-full font-bold bg-sky-950/80 text-sky-300 border border-sky-800/60" },
              "Context Optimization (30–40% Token Savings)"
            )
          ),
          React.createElement(
            "p",
            { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" },
            "Autonomous coding agents frequently burn thousands of unnecessary tokens by blindly grepping directories and reading irrelevant source files. Zero Factory adopts the ",
            React.createElement("strong", { className: "text-white" }, "OpenWiki / Docs for Agents"),
            " standard: a pre-digested, machine-readable architectural knowledge base located in ",
            React.createElement("span", { className: "font-mono text-sky-300 bg-slate-950 px-1.5 py-0.5 rounded border border-slate-700 font-semibold" }, "openwiki/"),
            " and referenced in ",
            React.createElement("span", { className: "font-mono text-sky-300 bg-slate-950 px-1.5 py-0.5 rounded border border-slate-700 font-semibold" }, "AGENTS.md"),
            "."
          ),
          React.createElement(
            "div",
            { className: "grid grid-cols-1 md:grid-cols-3 gap-4" },
            [
              {
                title: "openwiki/index.md",
                icon: "🗺️",
                desc: "Master system map: Subsystem catalog, database models, background services, API route trees, and cross-module contracts."
              },
              {
                title: "Module Guides",
                icon: "📦",
                desc: "High-signal architectural summaries explaining component boundaries, entrypoints, and design decisions without raw source noise."
              },
              {
                title: "AGENTS.md Linking",
                icon: "🔗",
                desc: "Explicit instructions directing zf-builder and zf-reviewer to read openwiki/index.md first before performing expensive exploratory tool calls."
              }
            ].map((w, idx) =>
              React.createElement(
                "div",
                { key: idx, className: "bg-slate-950/80 border border-slate-700/80 rounded-xl p-4.5 space-y-2 shadow-sm" },
                React.createElement(
                  "div",
                  { className: "flex items-center gap-2 font-bold text-white text-xs font-mono" },
                  React.createElement("span", null, w.icon),
                  w.title
                ),
                React.createElement("p", { className: "text-xs text-slate-200 leading-relaxed m-0 font-normal" }, w.desc)
              )
            )
          ),
          React.createElement(
            "div",
            { className: "p-4.5 bg-sky-950/50 border border-sky-500/70 rounded-xl space-y-2 text-xs shadow-sm" },
            React.createElement("div", { className: "font-bold flex items-center gap-2 text-sky-200 text-sm" }, "🎯 Key Agent Benefits:"),
            React.createElement(
              "ul",
              { className: "text-slate-100 text-xs leading-relaxed m-0 pl-4 space-y-1 font-normal list-disc" },
              React.createElement("li", null, React.createElement("strong", { className: "text-white" }, "30–40% Token Savings:"), " Slashes exploratory grep_search, find_by_name, and random file reads by up to 40%."),
              React.createElement("li", null, React.createElement("strong", { className: "text-white" }, "Prevents Context Drift:"), " Prevents agents from hallucinating outdated conventions or diverging from established patterns."),
              React.createElement("li", null, React.createElement("strong", { className: "text-white" }, "Native MCP Tools (Zero ENV):"), " Pre-configured stdio MCP server (openwiki_begin, openwiki_submit_page, openwiki_search) with 0 external API keys or manual exports required."),
              React.createElement("li", null, React.createElement("strong", { className: "text-white" }, "Fast Onboarding:"), " New tasks start immediately with full architectural orientation in a single compact markdown read.")
            )
          ),
          React.createElement(
            "div",
            { className: "flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2 text-xs text-slate-300 font-medium" },
            React.createElement("span", null, "Setup trigger: 1-click recommendation banner on Kanban board, Board Settings modal, or CLI:"),
            React.createElement("span", { className: "font-mono text-sky-300 bg-slate-950 px-2.5 py-1 rounded-lg border border-slate-700 select-all shrink-0" }, "hermes zerofactory setup-openwiki --board <slug>")
          )
        )
      );
    };

    const renderMemorySection = () => {
      return React.createElement(
        "div",
        { className: "space-y-6" },

        // 1. Architecture Hero Card
        React.createElement(
          "div",
          { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-5 shadow-md" },
          React.createElement(
            "div",
            { className: "flex items-center justify-between flex-wrap gap-2 pb-3 border-b border-slate-800" },
            React.createElement(
              "h3",
              { className: "text-base font-bold text-white m-0 flex items-center gap-2 tracking-wide" },
              React.createElement("span", null, "🧠"),
              "SQLite FTS5 + Git Evidence + Reflect Memory Engine"
            ),
            React.createElement(
              "span",
              { className: "text-xs font-mono px-2.5 py-0.5 rounded-full font-bold bg-indigo-950/80 text-indigo-300 border border-indigo-800/60" },
              "Zero-Dep SQLite FTS5 • Git-Grounded • Hindsight Reflect"
            )
          ),
          React.createElement(
            "p",
            { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" },
            "Zero Factory stores repository conventions, architectural decisions, and bug gotchas directly in ",
            React.createElement("strong", { className: "text-white" }, "SQLite (board_memories)"),
            " indexed with built-in ",
            React.createElement("strong", { className: "text-white" }, "FTS5 BM25"),
            " — zero external vector databases or embedding runtimes required. Memories are scoped by agent role and repo paths, verified against Git ",
            React.createElement("span", { className: "font-mono text-indigo-300 bg-slate-950 px-1 py-0.5 rounded border border-slate-700" }, "evidence_sha"),
            ", and consolidated via a Hindsight-style ",
            React.createElement("strong", { className: "text-white" }, "Reflect"),
            " pass."
          ),
          React.createElement(
            "div",
            { className: "grid grid-cols-1 md:grid-cols-3 gap-4" },
            [
              {
                title: "SQLite FTS5 + File-Path Recall",
                badge: "Zero External Deps",
                badgeColor: "text-emerald-300 bg-emerald-950/80 border-emerald-800/60",
                icon: "⚡",
                desc: "Combines FTS5 BM25 keyword search (catching exact symbols/files), scope_paths overlap boost, and role_scope filtering directly inside zerofactory.db."
              },
              {
                title: "Git evidence_sha Staleness Check",
                badge: "Zero Token Cost",
                badgeColor: "text-amber-300 bg-amber-950/80 border-amber-800/60",
                icon: "🔍",
                desc: "Deterministic git diff check against anchored scope_paths automatically flags memories as needs_reverify whenever their underlying files change."
              },
              {
                title: "Hindsight-Style Reflect Pass",
                badge: "Self-Cleaning",
                badgeColor: "text-sky-300 bg-sky-950/80 border-sky-800/60",
                icon: "🪞",
                desc: "Run from Agents -> Repository Memory (🪞 Reflect) or CLI to merge near-duplicate lessons, supersede contradictions, archive stale fragments, and inspect deterministic vs. LLM results."
              }
            ].map((item, idx) =>
              React.createElement(
                "div",
                { key: idx, className: "bg-slate-950/80 border border-slate-700/80 rounded-xl p-4.5 space-y-2 shadow-sm" },
                React.createElement(
                  "div",
                  { className: "flex items-center justify-between gap-1" },
                  React.createElement(
                    "div",
                    { className: "flex items-center gap-2 font-bold text-white text-xs font-mono" },
                    React.createElement("span", null, item.icon),
                    item.title
                  ),
                  React.createElement("span", { className: "text-[10px] font-mono px-1.5 py-0.5 rounded border font-semibold " + item.badgeColor }, item.badge)
                ),
                React.createElement("p", { className: "text-xs text-slate-200 leading-relaxed m-0 font-normal" }, item.desc)
              )
            )
          )
        ),

        // 2. Automated Background Recording Card
        React.createElement(
          "div",
          { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-4 shadow-md" },
          React.createElement(
            "div",
            { className: "flex items-center justify-between flex-wrap gap-2 pb-3 border-b border-slate-800" },
            React.createElement(
              "h3",
              { className: "text-base font-bold text-white m-0 flex items-center gap-2 tracking-wide" },
              React.createElement("span", null, "🔄"),
              "Automated Background Recording (No Manual Tasks Needed)"
            ),
            React.createElement(
              "span",
              { className: "text-xs font-mono px-2.5 py-0.5 rounded-full font-bold bg-emerald-950/80 text-emerald-300 border border-emerald-800/60" },
              "Zero Token Overhead"
            )
          ),
          React.createElement(
            "p",
            { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" },
            "Unlike traditional tools that require filing separate chore tickets to record memories, Zero Factory records repository knowledge automatically in the background:"
          ),
          React.createElement(
            "div",
            { className: "grid grid-cols-1 md:grid-cols-2 gap-4" },
            React.createElement(
              "div",
              { className: "p-4.5 bg-slate-950/80 border border-slate-700/80 rounded-xl space-y-2 shadow-sm" },
              React.createElement("div", { className: "font-bold text-emerald-300 text-xs flex items-center gap-2" }, "🎉 On PR Merge / Task Completion (Done):"),
              React.createElement(
                "p",
                { className: "text-slate-200 text-xs leading-relaxed m-0 font-normal" },
                "When a PR merges on GitHub and the dispatcher marks the ticket as ",
                React.createElement("span", { className: "font-mono text-emerald-300 bg-slate-900 px-1 py-0.5 rounded border border-slate-700" }, "Done"),
                ", key architectural implementations, conventions, and test patterns are parsed and automatically committed to SQLite board_memories (indexed by FTS5)."
              )
            ),
            React.createElement(
              "div",
              { className: "p-4.5 bg-slate-950/80 border border-slate-700/80 rounded-xl space-y-2 shadow-sm" },
              React.createElement("div", { className: "font-bold text-purple-300 text-xs flex items-center gap-2" }, "🔍 On Review Feedback & Blockers:"),
              React.createElement(
                "p",
                { className: "text-slate-200 text-xs leading-relaxed m-0 font-normal" },
                "When reviewers leave feedback or tasks are blocked with review reasons, structured prefixes like ",
                React.createElement("span", { className: "font-mono text-indigo-300 bg-slate-900 px-1 py-0.5 rounded border border-slate-700" }, "GOTCHA:"),
                ", ",
                React.createElement("span", { className: "font-mono text-indigo-300 bg-slate-900 px-1 py-0.5 rounded border border-slate-700" }, "CONVENTION:"),
                ", or ",
                React.createElement("span", { className: "font-mono text-indigo-300 bg-slate-900 px-1 py-0.5 rounded border border-slate-700" }, "DECISION:"),
                " are automatically captured."
              )
            )
          )
        ),

        // 3. Structured Taxonomy & Injection Card
        React.createElement(
          "div",
          { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-4 shadow-md" },
          React.createElement("h3", { className: "text-base font-bold text-white m-0 flex items-center gap-2 tracking-wide" },
            React.createElement("span", null, "🏷️"),
            "Structured Taxonomy & Prompt Pre-Digestion"
          ),
          React.createElement(
            "div",
            { className: "grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 text-xs" },
            [
              { cat: "convention", color: "text-indigo-300 bg-indigo-950/80 border-indigo-800/60", desc: "Coding styles, project layouts, test frameworks" },
              { cat: "gotcha", color: "text-rose-300 bg-rose-950/80 border-rose-800/60", desc: "Concurrency race conditions, fragile mocks, edge cases" },
              { cat: "decision", color: "text-emerald-300 bg-emerald-950/80 border-emerald-800/60", desc: "Key design choices that govern future implementations" },
              { cat: "rejected_path", color: "text-amber-300 bg-amber-950/80 border-amber-800/60", desc: "Discarded attempts to prevent repeating failed paths" },
              { cat: "rejected_proposal", color: "text-fuchsia-300 bg-fuchsia-950/80 border-fuchsia-800/60", desc: "Dismissed PO proposals (isolated from builder/reviewer prompt recall)" },
              { cat: "general", color: "text-slate-300 bg-slate-950/80 border-slate-700/80", desc: "Broad repository context and dependency nuances" }
            ].map((t, idx) =>
              React.createElement(
                "div",
                { key: idx, className: "p-3 rounded-xl border space-y-1.5 shadow-sm " + t.color },
                React.createElement("span", { className: "font-bold font-mono text-xs block" }, t.cat),
                React.createElement("p", { className: "text-[11px] text-slate-200 leading-snug m-0 font-normal" }, t.desc)
              )
            )
          ),
          React.createElement(
            "div",
            { className: "p-4 bg-indigo-950/40 border border-indigo-600/60 rounded-xl space-y-2 text-xs" },
            React.createElement("div", { className: "font-bold text-indigo-200 text-xs flex items-center gap-2" }, "🎯 Automatic Agent Injection:"),
            React.createElement(
              "p",
              { className: "text-slate-100 text-xs leading-relaxed m-0 font-normal" },
              "Before ",
              React.createElement("strong", { className: "text-white" }, "zf-builder"),
              " or ",
              React.createElement("strong", { className: "text-white" }, "zf-reviewer"),
              " launches, the dispatcher runs hybrid SQLite FTS5 BM25 + file-path overlap retrieval filtered by active status and agent role_scope. Matched conventions and gotchas are injected intact (no truncation) into the prompt."
            )
          )
        ),

        // 4. Configuration & Controls Card
        React.createElement(
          "div",
          { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-4 shadow-md" },
          React.createElement("h3", { className: "text-base font-bold text-white m-0 flex items-center gap-2 tracking-wide" },
            React.createElement("span", null, "⚙️"),
            "Configuration & Settings"
          ),
          React.createElement(
            "p",
            { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" },
            "Memory engine settings are easily accessible in the Dashboard ",
            React.createElement("strong", { className: "text-white" }, "Settings Tab"),
            " (top navigation bar):"
          ),
          React.createElement(
            "div",
            { className: "grid grid-cols-1 md:grid-cols-2 gap-3 text-xs" },
            React.createElement(
              "div",
              { className: "p-3.5 bg-slate-950/80 border border-slate-700/80 rounded-xl space-y-1" },
              React.createElement("div", { className: "font-mono font-bold text-indigo-300" }, "auto_record_memory"),
              React.createElement("p", { className: "text-slate-200 m-0 font-normal" }, "Global switch to auto-extract structured GOTCHA:/CONVENTION:/DECISION: notes from feedback.")
            ),
            React.createElement(
              "div",
              { className: "p-3.5 bg-slate-950/80 border border-slate-700/80 rounded-xl space-y-1" },
              React.createElement("div", { className: "font-mono font-bold text-indigo-300" }, "status & superseded_by"),
              React.createElement("p", { className: "text-slate-200 m-0 font-normal" }, "Tracks active, needs_reverify, and superseded lifecycle states so outdated rules never pollute prompts.")
            ),
            React.createElement(
              "div",
              { className: "p-3.5 bg-slate-950/80 border border-slate-700/80 rounded-xl space-y-1" },
              React.createElement("div", { className: "font-mono font-bold text-indigo-300" }, "role_scope & scope_paths"),
              React.createElement("p", { className: "text-slate-200 m-0 font-normal" }, "Scopes memories to specific profiles (e.g. zf-reviewer) and repo paths for targeted recall and Git staleness checks.")
            ),
            React.createElement(
              "div",
              { className: "p-3.5 bg-slate-950/80 border border-slate-700/80 rounded-xl space-y-1" },
              React.createElement("div", { className: "font-mono font-bold text-indigo-300" }, "Auto-Record Toggle"),
              React.createElement("p", { className: "text-slate-200 m-0 font-normal" }, "Per-board override button in Agents -> Repository Memory sub-tab header.")
            )
          )
        )
      );
    };

    const renderCliSection = () => {
      const cliGroups = [
        {
          group: "Profile & System Setup",
          cmds: [
            { cmd: "hermes zerofactory setup [--unattended]", desc: "Bootstrap zf-* profiles and optionally opt in to unattended headless approvals (--yolo)" },
            { cmd: "hermes zerofactory doctor", desc: "Run preflight diagnostics for git, gh auth, profiles, LLM keys, and dispatcher settings" },
            { cmd: "hermes zerofactory sync-profiles", desc: "Refresh SOUL.md prompts, sync non-secret root ~/.hermes/config.yaml model, providers (extra_body), and reasoning defaults (workers resolve credentials in their own scope), and disable auto skill updates across zf-* profiles" },
            { cmd: "hermes zerofactory start", desc: "Start the foreground dispatcher loop (requires setup)" },
            { cmd: "hermes zerofactory stop [--workers]", desc: "Stop the standalone dispatcher (add --workers to also terminate active task workers, scanners, PO runs, and custom crons)" }
          ]
        },
        {
          group: "Task Management",
          cmds: [
            { cmd: "hermes zerofactory list", desc: "List all active tickets across all boards" },
            { cmd: "hermes zerofactory list --board <slug> --status running", desc: "Filter tickets by board and status" },
            { cmd: "hermes zerofactory create \"<title>\" --description \"<desc>\" --board <slug> --priority P1", desc: "Create a new ticket (background workers add --source po_ideation|idle_scanner|session_analytics_finding; po_ideation and session_analytics_finding clamp to triage/human/P3; provenance badges display on Kanban cards and in Task Detail headers)" },
            { cmd: "hermes zerofactory triage <task_id> --mode grill|egm|auto-egm", desc: "Dispatch a triage task to Grill-with-Docs, Sequential EGM, or Standalone Auto EGM (non-interactive draft + audit -> human approval)" },
            { cmd: "hermes zerofactory approve <task_id> [--split]", desc: "Approve triage specification and promote/split to Todo" },
            { cmd: "hermes zerofactory reject <task_id> --feedback \"...\"", desc: "Request spec revision back to zf-orchestrator" },
            { cmd: "hermes zerofactory dismiss <task_id> [--reason \"...\"]", desc: "Dismiss a pre-approval task or PO proposal, delete it, and record a SQLite-only rejected_proposal memory" },
            { cmd: "hermes zerofactory split <task_id> [--repos api,web]", desc: "Decompose multi-repo triage into sibling Todo tasks" },
            { cmd: "hermes zerofactory move <task_id> running", desc: "Transition ticket status" },
            { cmd: "hermes zerofactory recover <task_id> [--guidance \"...\"]", desc: "Recover stuck task to Todo with builder advice" },
            { cmd: "hermes zerofactory report-bug --task <task_id> --title \"...\"", desc: "Report internal Zero Factory defect to GitHub issues" },
            { cmd: "hermes zerofactory request-feature --task <task_id> --title \"...\"", desc: "File sanitized Zero Factory feature request on GitHub (reuses auto_create_github_issues)" },
            { cmd: "hermes zerofactory record-analytics --task <task_id> --board <slug> --json-file <path>", desc: "Persist an AI Session Analytics report into Agents -> Summaries" },
            { cmd: "hermes zerofactory block <task_id> --reason \"<reason>\"", desc: "Mark ticket as blocked with explanation" },
            { cmd: "hermes zerofactory comment <task_id> \"<message>\"", desc: "Post a comment to a ticket" },
            { cmd: "hermes zerofactory import-gh-issue <issue> [--force]", desc: "Import GitHub issue into human-gated Triage task" },
            { cmd: "hermes zerofactory import-gh-issue --sync", desc: "Batch import open issues requested for AI investigation" }
          ]
        },
        {
          group: "Board & Dispatcher Operations",
          cmds: [
            { cmd: "hermes zerofactory board list", desc: "List all registered project boards" },
            { cmd: "hermes zerofactory board create <git_url> [--quality-mode default|thorough] [--auto-egm on|off] [--skip-ci on|off]", desc: "Register a new codebase board (configure quality mode, Auto EGM routing, or [skip ci] commits)" },
            { cmd: "hermes zerofactory board update <slug> [--quality-mode thorough] [--auto-egm on|off] [--skip-ci on|off]", desc: "Update board quality mode, Auto EGM routing, or [skip ci] commit/automerge tagging" },
            { cmd: "hermes zerofactory board disable <slug>", desc: "Pause a board: stop active workers/scans, skip all automation, and hide from All Boards & Cron without deleting data" },
            { cmd: "hermes zerofactory board enable <slug>", desc: "Re-enable a paused board and resume autonomous dispatch" },
            { cmd: "hermes zerofactory board delete <slug>", desc: "Delete a board and clear its scheduled scanner job" },
            { cmd: "hermes zerofactory setup-repo --board <slug>", desc: "Create P0 setup task to generate .zerofactory/precommit.sh" },
            { cmd: "hermes zerofactory setup-prestart --board <slug>", desc: "Create P0 setup task to generate .zerofactory/prestart.sh worktree bootstrap script" },
            { cmd: "hermes zerofactory setup-openwiki --board <slug>", desc: "Create P0 setup task to generate openwiki/ architecture docs" },
            { cmd: "hermes zerofactory setup-gh-issues --board <slug>", desc: "Create P0 setup task to generate GitHub Issue templates & labels" },
            { cmd: "hermes zerofactory stats", desc: "Show Kanban metrics, throughput, and worker states" },
            { cmd: "hermes zerofactory dispatch", desc: "Trigger an immediate autonomous dispatch cycle" },
            { cmd: "hermes zerofactory check-stuck", desc: "Audit and reap long-running or hung worker processes" }
          ]
        },
        {
          group: "Memory & Repository Knowledge",
          cmds: [
            { cmd: "hermes zerofactory memory list --board <slug> [--status active] [--category rejected_proposal]", desc: "List persistent repository memories, conventions, or dismissed proposal history" },
            { cmd: "hermes zerofactory memory add --board <slug> \"<content>\" --category convention [--role-scope zf-reviewer] [--scope-paths path1,path2] [--supersedes <id>]", desc: "Record a new repository memory, optionally anchored to paths or superseding an older ID" },
            { cmd: "hermes zerofactory memory check-staleness --board <slug> [--dry-run]", desc: "Run zero-token Git evidence_sha staleness sweep to flag memories whose backing files changed" },
            { cmd: "hermes zerofactory memory reflect --board <slug> [--no-llm] [--dry-run]", desc: "Run Hindsight-style Reflect consolidation (dedup, supersede contradictions, prune stale items)" },
            { cmd: "hermes zerofactory memory delete <memory_id>", desc: "Delete a repository memory by ID" }
          ]
        },
        {
          group: "Cron Automation & Migrations",
          cmds: [
            { cmd: "hermes zerofactory cron list [--board <slug>] [--custom-only] [--json]", desc: "View active built-in and custom periodic jobs, schedules, and wake-gate states" },
            { cmd: "hermes zerofactory cron get <job_id> [--json]", desc: "Inspect full configuration and runtime state of a built-in or custom cron job" },
            { cmd: "hermes zerofactory cron create --name <name> --kind <script|llm|both> (--interval-minutes <N> | --cron \"<expr>\") [--board <slug>] [--script <cmd>] [--prompt <text>] [--json]", desc: "Create a SQLite-backed custom cron job (global or board-scoped; script, llm, or script-gated both)" },
            { cmd: "hermes zerofactory cron update <job_id> [--interval-minutes <N> | --cron \"<expr>\"] [--script <cmd>] [--prompt <text>] [--enable|--disable] [--json]", desc: "Update a custom cron definition or tune a built-in cron schedule/toggle" },
            { cmd: "hermes zerofactory cron enable|disable <job_id>", desc: "Activate or pause a built-in or custom cron job immediately" },
            { cmd: "hermes zerofactory cron delete <custom_id>", desc: "Stop and permanently delete a custom cron job (custom-* only)" },
            { cmd: "hermes zerofactory cron run <job_id> [--wait] [--json]", desc: "Trigger immediate execution of a built-in or custom cron job" },
            { cmd: "hermes zerofactory cron logs <job_id> [--limit N] [--tail N] [--json]", desc: "Show recent cron_runs history and log output tail for a cron job" },
            { cmd: "hermes zerofactory migrate [--status]", desc: "Inspect or execute pending SQLite database migrations" }
          ]
        }
      ];

      return React.createElement(
        "div",
        { className: "space-y-5" },
        cliGroups.map((g, idx) =>
          React.createElement(
            "div",
            { key: idx, className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-5 space-y-3.5 shadow-md" },
            React.createElement("h3", { className: "text-sm font-bold uppercase tracking-wider text-indigo-300 m-0" }, g.group),
            React.createElement(
              "div",
              { className: "space-y-2.5" },
              g.cmds.map((item, cIdx) =>
                React.createElement(
                  "div",
                  { key: cIdx, className: "flex flex-col md:flex-row md:items-center justify-between gap-3 p-3.5 bg-slate-950 border border-slate-800 rounded-xl hover:border-slate-700 transition-colors shadow-xs" },
                  React.createElement("span", { className: "text-xs font-mono text-emerald-300 font-bold bg-slate-900 px-3 py-1.5 rounded-lg border border-slate-700 break-all select-all shadow-xs" }, item.cmd),
                  React.createElement("span", { className: "text-xs text-slate-200 font-medium md:text-right" }, item.desc)
                )
              )
            )
          )
        )
      );
    };

    const renderCronsSection = () => {
      const crons = [
        {
          id: "zero-factory-task-queue-check",
          title: "Task Queue Watchdog & Dispatcher",
          interval: "Every 30 seconds",
          tokens: "0 Tokens when Idle",
          desc: "Runs purely in Python inside the background dispatcher thread (0 LLM tokens). Audits running tasks, reaps crashed/timed-out subprocesses, recovers orphaned tasks, claims queued work, packages PRs, and evaluates all Step 4 periodic cron wake-gates (Improvement Scanner, PO Ideation, Memory Reflect, OpenWiki Sync, Daily Overview Summary, AI Session Analytics, and Custom Crons). Honors its Active/Paused toggle for scheduled ticks and persists durable last_run_at/last_status in SQLite.",
          badge: "Core • Deterministic Engine"
        },
        {
          id: "zero-factory-overview-summary",
          title: "Daily Overview Summary (Top Bar + Summaries Log)",
          interval: "Every 24h (configurable 1–168h)",
          tokens: "0 LLM Tokens",
          desc: "Enabled by default (pause in Cron to stop the job and hide the top-bar strip). Deterministically summarizes Completed, Needs Human, Running, and Newly Created tasks with clickable in-app task links, plus windowed Scans, Cron Runs (excluding 30s watchdog ticks), and Token stats from Hermes profile state.db databases. Board-filterable on the Board Overview top bar and archived in Agents -> Summaries.",
          badge: "Core • Deterministic"
        },
        {
          id: "zero-factory-session-analytics-{slug}",
          title: "AI Session Analytics & Workflow Advisor (Per-Board Task)",
          interval: "Every 24h (configurable 1–168h in Cron)",
          tokens: "0 Tokens when No New Sessions",
          desc: "Per-board opt-in workflow analyst (toggle and configure cadence per board in Cron). Queues a read-only zf-orchestrator task (no worktree/PR) with that board's pre-digested session telemetry and current custom cron stats, persists a structured report to Agents -> Summaries via record-analytics (surfaced on the Board Overview strip whenever improvements are available), auto-creates up to 3 deduped P3 follow-up tasks in Human: triage, can autonomously create/update/disable board-scoped custom crons via `hermes zerofactory cron` (preferring script or script-gated both), optionally files a sanitized GitHub feature request on hotcode-dev/zerofactory when Auto-Create GitHub Issues is enabled, and closes itself as done.",
          badge: "Per-Board • zf-orchestrator Task"
        },
        {
          id: "zero-factory-improvement-scanner-{slug}",
          title: "Improvement Scanner (Tech Debt -> Todo)",
          interval: "On Idle (60m base, up to 24h backoff)",
          tokens: "0 Tokens when Busy / Backoff",
          desc: "Opt-in per board (DEFAULT_SCAN_ON_IDLE = false). Strictly focused on technical debt & internal code health (dead code, real bugs, duplicate logic, dependency bloat, net-LOC simplifications — never new product features). Evaluated deterministically in dispatcher Step 4a (evaluate_idle_scan_wake_gate) with a global 1-scanner cap, durable SQLite KV state, composite remote HEAD-SHA reset, and capped exponential no-op backoff up to 24h. Manual Run Now works even while scan_on_idle is off (still enforcing mutual exclusion and global LLM capacity). Wakes zf-orchestrator (using Global Max Turns, default 100, and global Task & Inactivity Timeouts) to file up to remaining max_todo slots or exit cleanly with 0 tasks.",
          badge: "Wake-Gate • zf-orchestrator"
        },
        {
          id: "zero-factory-po-ideation-{slug}",
          title: "PO Ideation (Big Features -> Human: triage)",
          interval: "Every 24h (Opt-In, 6–168h)",
          tokens: "0 Tokens when Suppressed",
          desc: "Off by default; opt in per board in Cron Automation. Strictly focused on major user-facing product features (never tech debt or minor polish), framed with the full Big Feature Vision and scoped to a single shippable ~300–600 net LOC vertical slice (with depth-first Planned Follow-up Increments continuity across runs). Evaluates a 6-gate zero-token wake-gate (enabled, no active PO/scanner worker, no unapproved PO proposal pending, cadence elapsed, no queued P0–P2 triage/recovery work, global LLM capacity). Builds a synchronous <= 32 KB pre-digest (board description, ROADMAP.md, openwiki/quickstart.md, recent PO increment plans, recent tasks, and rejected_proposal memories) and wakes zf-orchestrator (using Global Max Turns, default 100, and global Task & Inactivity Timeouts) to file at most 1 P3 proposal in Human: triage (or route into Auto EGM if enabled, preserving Increment scope). Dismissing a proposal records a SQLite-only rejected_proposal memory to prevent repeat ideas.",
          badge: "Opt-In • zf-orchestrator"
        },
        {
          id: "zero-factory-openwiki-update-{slug}",
          title: "OpenWiki Drift Detector & Refresh Gate",
          interval: "Every 24h (configurable, wake-gated)",
          tokens: "0 Tokens (In-Process)",
          desc: "Evaluated deterministically in dispatcher Step 4d (dashboard/openwiki_service.py -> scripts/zf_openwiki_gate.py). Syncs base repo main, updates ~/.openwiki/wiki-workspaces.json across sibling repositories, and checks commit drift against openwiki/ docs. When non-doc code changes accumulate, files a deterministic docs_only Todo refresh task for zf-builder (default quality mode, dispatcher auto-commit on handoff, docs-only automerge checks) and surfaces synced/queued/running/blocked status in the Cron tab.",
          badge: "Wake-Gate • In-Process"
        },
        {
          id: "zero-factory-memory-reflect-{slug}",
          title: "Repository Memory Reflect",
          interval: "Every 24h (configurable, wake-gated)",
          tokens: "0 Tokens below threshold",
          desc: "Evaluated deterministically in dispatcher Step 4c (dashboard/memory_service.py:evaluate_auto_reflect_wake_gate). Runs Git evidence_sha staleness checks, exact-duplicate archival, and LLM consolidation only when >= 40 active memories or >= 10 new memories accumulate since the last run, recording durable last_run_at/last_status/last_error in SQLite.",
          badge: "Wake-Gate • Background Thread"
        },
        {
          id: "custom-{slug}",
          title: "Custom Crons (Global or Per-Board • Script / LLM / Both)",
          interval: "Interval (1m–30d) or 5-Field Cron (Local Time)",
          tokens: "0 Tokens (Script / Skipped Gate)",
          desc: "User- or analytics-managed SQLite crons evaluated in dispatcher Step 4g using the same zero-token wake-gate standard, single-flight overlap protection, and cron_runs history as built-in jobs. Supports three modes: `script` (deterministic `bash -lc`, 0 LLM tokens, receives ZF_CRON_ID/ZF_CRON_NAME/ZF_BOARD_SLUG/ZF_WORKDIR), `llm` (direct background `hermes` subprocess on a chosen zf-* profile respecting max_concurrent_llm_workers, logged to ~/.hermes/logs/custom_cron_<id>.log), and `both` (script-gated LLM: exit 0 + non-empty stdout wakes LLM with <= 32 KB stdout injected via {{script_output}} or appended context; exit 0 + empty stdout or exit 75 cleanly suppresses LLM at 0 tokens; any other non-zero exit records failed without waking LLM). Manage via the Cron -> Custom tab or `hermes zerofactory cron create|update|delete|enable|disable|run|logs` (also callable by AI Session Analytics).",
          badge: "Custom • Script / LLM / Both"
        }
      ];

      return React.createElement(
        "div",
        { className: "space-y-5" },
        crons.map((job) =>
          React.createElement(
            "div",
            { key: job.id, className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-5 space-y-3 shadow-md" },
            React.createElement(
              "div",
              { className: "flex flex-col md:flex-row md:items-center justify-between gap-2.5" },
              React.createElement(
                "div",
                { className: "space-y-1.5" },
                React.createElement("h3", { className: "text-base font-bold text-white m-0 tracking-wide" }, job.title),
                React.createElement("span", { className: "text-xs font-mono text-indigo-200 bg-slate-950 px-2.5 py-1 rounded-md border border-slate-700 font-bold select-all inline-block break-all" }, job.id)
              ),
              React.createElement(
                "div",
                { className: "flex items-center gap-2.5 flex-wrap" },
                React.createElement("span", { className: "text-xs font-bold px-3 py-1 rounded-full bg-emerald-900/90 text-emerald-100 border border-emerald-500/70 font-mono shadow-xs" }, job.tokens),
                React.createElement("span", { className: "text-xs font-bold px-3 py-1 rounded-full bg-slate-800 text-slate-100 border border-slate-600 font-mono shadow-xs" }, job.interval)
              )
            ),
            React.createElement("p", { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" }, job.desc)
          )
        )
      );
    };

      const tabs = [
        { id: "overview", label: "Architecture", icon: "🌟" },
        { id: "specialists", label: "Agent Specialists", icon: "🤖" },
        { id: "lifecycle", label: "Kanban & PR Lifecycle", icon: "🔄" },
        { id: "worktrees", label: "Git Worktree Isolation", icon: "🌳" },
        { id: "quality", label: "Precommit & OpenWiki", icon: "🛡️" },
        { id: "memory", label: "Repository Memory", icon: "🧠" },
        { id: "cli", label: "CLI Cheat Sheet", icon: "💻" },
        { id: "crons", label: "Scheduled Automation", icon: "⏰" }
      ];

      const backLabelMap = {
        board: "Board",
        agents: "Agents",
        cron: "Cron",
        settings: "Settings"
      };
      const backLabel = backLabelMap[previousView] || "Board";

      return React.createElement(
        "div",
        { className: "space-y-6 pb-12 max-w-[1400px] mx-auto" },

        // Compact Back Bar
        React.createElement(
          "div",
          { className: "flex items-center justify-between gap-3 flex-wrap" },
          React.createElement(
            "button",
            {
              type: "button",
              className:
                "inline-flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-900/90 hover:bg-slate-800 text-slate-200 hover:text-white border border-slate-700/80 transition-colors cursor-pointer",
              onClick: () => {
                if (onBack) {
                  onBack();
                } else if (setActiveView) {
                  setActiveView(previousView || "board");
                }
              }
            },
            "← Back to " + backLabel
          ),
          React.createElement(
            "span",
            { className: "text-[11px] font-mono text-slate-400" },
            "Reference Guide • Zero Factory"
          )
        ),

        // Instruction Hero Banner
        React.createElement(
          "div",
          { className: "relative overflow-hidden bg-gradient-to-br from-indigo-950/70 via-slate-900/90 to-purple-950/60 border border-slate-700/90 rounded-2xl p-4 sm:p-6 md:p-8 shadow-2xl" },
          React.createElement(
            "div",
            { className: "flex flex-col md:flex-row md:items-center justify-between gap-6 relative z-10" },
            React.createElement(
              "div",
              { className: "space-y-3.5" },
              React.createElement(
                "div",
                { className: "flex items-center gap-2.5 flex-wrap" },
                React.createElement("span", { className: "px-3 py-1 rounded-full text-xs font-bold uppercase tracking-wider bg-amber-950/80 text-amber-300 border border-amber-600/70 font-mono shadow-xs" }, "⚡ Active Beta"),
                React.createElement("span", { className: "px-3 py-1 rounded-full text-xs font-bold uppercase tracking-wider bg-indigo-900/80 text-indigo-100 border border-indigo-500/60 font-mono shadow-xs" }, "Hermes Plugin"),
                React.createElement("span", { className: "px-3 py-1 rounded-full text-xs font-bold uppercase tracking-wider bg-emerald-900/80 text-emerald-100 border border-emerald-500/60 font-mono shadow-xs" }, "Zero-Token Idle Watchdogs"),
                React.createElement("span", { className: "px-3 py-1 rounded-full text-xs font-bold uppercase tracking-wider bg-purple-900/80 text-purple-100 border border-purple-500/60 font-mono shadow-xs" }, "Thematic Review")
              ),
              React.createElement("h2", { className: "text-2xl md:text-3xl font-extrabold text-white tracking-tight m-0" }, "Zero Factory Architecture & User Guide"),
              React.createElement("p", { className: "text-xs md:text-sm text-slate-200 max-w-2xl leading-relaxed m-0 font-normal" }, "A 24/7 autonomous multi-agent software engineering factory built natively for Hermes Agent. Four specialist agent profiles collaborate through a durable SQLite Kanban board to decompose goals, implement features inside isolated Git worktrees, and conduct thematic PR reviews.")
            )
          )
        ),

        // Beta Notice & High-Frequency Change Warning Banner
        React.createElement(
          "div",
          { className: "flex items-start gap-3.5 p-4 md:p-6 rounded-2xl bg-amber-950/40 border border-amber-600/70 text-amber-200 text-xs md:text-sm leading-relaxed shadow-lg" },
          React.createElement("span", { className: "text-2xl shrink-0 select-none mt-0.5" }, "⚠️"),
          React.createElement(
            "div",
            { className: "space-y-1" },
            React.createElement("p", { className: "font-bold text-amber-200 text-sm m-0 flex items-center gap-2" }, "Beta Notice & High-Frequency Changes"),
            React.createElement("p", { className: "text-amber-300 text-xs md:text-sm m-0 leading-normal" }, "Zero Factory is currently in active beta and undergoing rapid evolution with high-frequency changes. APIs, CLI flags, configuration schemas, agent prompt templates, and internal orchestration mechanics evolve frequently. Please keep your plugin updated regularly.")
          )
        ),

        // Sub-Navigation Tabs
        React.createElement(
          "div",
          { className: "flex items-center gap-2 overflow-x-auto zfk-scrollbar pb-2 border-b border-slate-800" },
          tabs.map((tab) =>
            React.createElement(
              "button",
              {
                key: tab.id,
                type: "button",
                className: "flex items-center gap-2 px-3.5 sm:px-4 py-2 sm:py-2.5 rounded-xl text-xs font-bold whitespace-nowrap shrink-0 transition-all duration-150 cursor-pointer " +
                  (instructionTab === tab.id
                    ? "bg-indigo-600 text-white shadow-md shadow-indigo-600/30 border border-indigo-400"
                    : "bg-slate-900/80 text-slate-200 hover:text-white hover:bg-slate-800 border border-slate-700/80 font-medium"),
                onClick: () => setInstructionTab(tab.id)
              },
              React.createElement("span", null, tab.icon),
              tab.label
            )
          )
        ),

        // Content for Selected Tab
        instructionTab === "overview" && renderOverviewSection(),
        instructionTab === "specialists" && renderSpecialistsSection(),
        instructionTab === "lifecycle" && renderLifecycleSection(),
        instructionTab === "worktrees" && renderWorktreesSection(),
        instructionTab === "quality" && renderQualitySection(),
        instructionTab === "memory" && renderMemorySection(),
        instructionTab === "cli" && renderCliSection(),
        instructionTab === "crons" && renderCronsSection()
      );
}
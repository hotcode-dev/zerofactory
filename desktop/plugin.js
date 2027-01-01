import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { PALETTE_AREA, ROUTES_AREA, SIDEBAR_NAV_AREA, host } from "@hermes/plugin-sdk";
//#region dashboard/src/constants.js
var API_BASE = "/api/plugins/zerofactory";
var COLUMNS = [
	{
		id: "human",
		title: "Human",
		icon: "👤",
		dotColor: "#f43f5e",
		role: "All Human Gates (0 Tokens)",
		desc: "Human decision gates and escalations sorted by urgency. Consumes zero LLM tokens until activated or merged.",
		stages: [
			"awaiting_merge",
			"spec_approval",
			"interview",
			"blocked",
			"triage"
		]
	},
	{
		id: "todo",
		title: "Todo",
		icon: "📋",
		dotColor: "#38bdf8",
		role: "AI Execution Queue",
		desc: "Queued AI tasks waiting for available concurrency slots across specialist agents.",
		stages: [
			"grill",
			"spec_draft",
			"spec_audit",
			"building",
			"review",
			"recovery"
		]
	},
	{
		id: "running",
		title: "Running",
		icon: "⚡",
		dotColor: "#fbbf24",
		role: "Active AI & Packaging",
		desc: "Active worker sessions inside isolated Git worktrees plus deterministic precommit and PR packaging.",
		stages: [
			"grill",
			"spec_draft",
			"spec_audit",
			"building",
			"packaging",
			"review",
			"recovery"
		]
	},
	{
		id: "done",
		title: "Done",
		icon: "✅",
		dotColor: "#a78bfa",
		role: "Terminal Completed",
		desc: "PR merged on GitHub or task closed. Worktree is pruned and repository memory is extracted.",
		stages: ["done"]
	}
];
var NEXT_STATUS_MAP = {
	human: "todo",
	triage: "todo",
	todo: "running",
	running: "human",
	blocked: "done",
	done: "human"
};
var STAGE_META = {
	triage: {
		label: "Triage",
		actor: "human",
		icon: "📥",
		badgeClass: "bg-indigo-500/15 border-indigo-500/30 text-indigo-300",
		dotClass: "bg-indigo-400",
		urgency: 4
	},
	grill: {
		label: "Grill Me",
		actor: "zf-orchestrator",
		icon: "🧭",
		badgeClass: "bg-purple-500/15 border-purple-500/30 text-purple-300",
		dotClass: "bg-purple-400 zfk-pulse-active",
		urgency: 99
	},
	interview: {
		label: "Interview",
		actor: "human",
		icon: "🎯",
		badgeClass: "bg-indigo-500/20 border-indigo-500/40 text-indigo-200",
		dotClass: "bg-indigo-400 zfk-pulse-active",
		urgency: 2
	},
	spec_draft: {
		label: "Spec Drafting",
		actor: "zf-orchestrator",
		icon: "🐘",
		badgeClass: "bg-purple-500/15 border-purple-500/30 text-purple-300",
		dotClass: "bg-purple-400 zfk-pulse-active",
		urgency: 99
	},
	spec_audit: {
		label: "Spec Audit",
		actor: "zf-goldfish",
		icon: "🐠",
		badgeClass: "bg-amber-500/15 border-amber-500/30 text-amber-300",
		dotClass: "bg-amber-400 zfk-pulse-active",
		urgency: 99
	},
	spec_approval: {
		label: "Spec Approval",
		actor: "human",
		icon: "📋",
		badgeClass: "bg-purple-500/20 border-purple-500/40 text-purple-200",
		dotClass: "bg-purple-400 zfk-pulse-active",
		urgency: 1
	},
	building: {
		label: "Building",
		actor: "zf-builder",
		icon: "🔨",
		badgeClass: "bg-emerald-500/15 border-emerald-500/30 text-emerald-300",
		dotClass: "bg-emerald-400 zfk-pulse-active",
		urgency: 99
	},
	packaging: {
		label: "Precommit & PR",
		actor: "dispatcher",
		icon: "📦",
		badgeClass: "bg-sky-500/15 border-sky-500/30 text-sky-300",
		dotClass: "bg-sky-400 zfk-pulse-active",
		urgency: 99
	},
	review: {
		label: "PR Review",
		actor: "zf-reviewer",
		icon: "🔍",
		badgeClass: "bg-cyan-500/15 border-cyan-500/30 text-cyan-300",
		dotClass: "bg-cyan-400 zfk-pulse-active",
		urgency: 99
	},
	recovery: {
		label: "AI Recovery",
		actor: "zf-orchestrator",
		icon: "🩺",
		badgeClass: "bg-amber-500/20 border-amber-500/40 text-amber-200",
		dotClass: "bg-amber-400 zfk-pulse-active",
		urgency: 99
	},
	awaiting_merge: {
		label: "Waiting for Merge",
		actor: "human",
		icon: "🟢",
		badgeClass: "bg-teal-500/15 border-teal-500/30 text-teal-300",
		dotClass: "bg-teal-400 zfk-pulse-active",
		urgency: 0
	},
	blocked: {
		label: "Blocked",
		actor: "human",
		icon: "🛑",
		badgeClass: "bg-rose-500/15 border-rose-500/30 text-rose-300",
		dotClass: "bg-rose-400 zfk-pulse-active",
		urgency: 3
	},
	done: {
		label: "Done",
		actor: "human",
		icon: "✅",
		badgeClass: "bg-violet-500/15 border-violet-500/30 text-violet-300",
		dotClass: "bg-violet-400",
		urgency: 99
	}
};
var AGENT_META = {
	"zf-orchestrator": {
		label: "Orchestrator",
		role: "Orchestrator",
		icon: "🧭",
		runningLabel: "Orchestrating",
		badgeClass: "bg-indigo-500/15 text-indigo-300 border-indigo-500/30",
		runningClass: "bg-indigo-500/10 border-indigo-500/25 text-indigo-300",
		dotClass: "bg-indigo-400"
	},
	"zf-goldfish": {
		label: "Goldfish",
		role: "Spec Auditor",
		icon: "🐟",
		runningLabel: "Auditing Spec",
		badgeClass: "bg-amber-500/15 text-amber-300 border-amber-500/30",
		runningClass: "bg-amber-500/10 border-amber-500/25 text-amber-300",
		dotClass: "bg-amber-400"
	},
	"zf-builder": {
		label: "Builder",
		role: "Builder",
		icon: "🔨",
		runningLabel: "Implementing",
		badgeClass: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
		runningClass: "bg-emerald-500/10 border-emerald-500/25 text-emerald-300",
		dotClass: "bg-emerald-400"
	},
	"zf-reviewer": {
		label: "Reviewer",
		role: "Reviewer",
		icon: "🔍",
		runningLabel: "Reviewing PR",
		badgeClass: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
		runningClass: "bg-cyan-500/10 border-cyan-500/25 text-cyan-300",
		dotClass: "bg-cyan-400"
	},
	"human": {
		label: "Human",
		role: "Human",
		icon: "👤",
		runningLabel: "Human Review",
		badgeClass: "bg-violet-500/15 text-violet-300 border-violet-500/30 font-semibold",
		runningClass: "bg-violet-500/10 border-violet-500/25 text-violet-300",
		dotClass: "bg-violet-400"
	},
	"dispatcher": {
		label: "dispatcher",
		role: "Dispatcher Engine",
		icon: "⚙️",
		runningLabel: "Dispatching",
		badgeClass: "bg-sky-500/15 text-sky-300 border-sky-500/30",
		runningClass: "bg-sky-500/10 border-sky-500/25 text-sky-300",
		dotClass: "bg-sky-400"
	},
	"user": {
		label: "user",
		role: "User",
		icon: "👤",
		runningLabel: "User",
		badgeClass: "bg-sky-500/15 text-sky-300 border-sky-500/30",
		runningClass: "bg-sky-500/10 border-sky-500/25 text-sky-300",
		dotClass: "bg-sky-400"
	}
};
var COLUMN_DEFAULT_PREVIEW = {
	human: {
		stage: "triage",
		label: "📥 Triage",
		actor: "human"
	},
	triage: {
		stage: "triage",
		label: "📥 Triage",
		actor: "human"
	},
	todo: {
		stage: "building",
		label: "🔨 Building",
		actor: "zf-builder"
	},
	running: {
		stage: "building",
		label: "🔨 Building",
		actor: "zf-builder"
	},
	blocked: {
		stage: "blocked",
		label: "🛑 Blocked",
		actor: "human"
	},
	done: {
		stage: "done",
		label: "✅ Done",
		actor: "human"
	}
};
var TASK_SOURCE_META = {
	operator: {
		label: "Manual",
		icon: "👤",
		title: "Created manually by operator",
		cardClass: "text-slate-300 bg-slate-800/70 border-slate-700/60",
		modalClass: "bg-slate-800/80 text-slate-300 border-slate-700/60"
	},
	po_ideation: {
		label: "PO Proposal",
		icon: "💡",
		title: "Scheduled PO Ideation Proposal (human-gated)",
		cardClass: "text-fuchsia-300 bg-fuchsia-950/60 border-fuchsia-800/60",
		modalClass: "bg-fuchsia-950/80 text-fuchsia-300 border-fuchsia-800/60"
	},
	session_analytics_finding: {
		label: "Analytics Finding",
		icon: "🔬",
		title: "Auto-created by AI Session Analytics (human-gated)",
		cardClass: "text-cyan-300 bg-cyan-950/60 border-cyan-800/60",
		modalClass: "bg-cyan-950/80 text-cyan-300 border-cyan-800/60"
	},
	session_analytics: {
		label: "Analytics Run",
		icon: "🔬",
		title: "Scheduled read-only AI Session Analytics run",
		cardClass: "text-sky-300 bg-sky-950/60 border-sky-800/60",
		modalClass: "bg-sky-950/80 text-sky-300 border-sky-800/60"
	},
	idle_scanner: {
		label: "Idle Scan",
		icon: "🔍",
		title: "Auto-discovered by Idle Scanner",
		cardClass: "text-emerald-300 bg-emerald-950/60 border-emerald-800/60",
		modalClass: "bg-emerald-950/80 text-emerald-300 border-emerald-800/60"
	},
	openwiki_sync: {
		label: "OpenWiki",
		icon: "📚",
		title: "Scheduled OpenWiki documentation sync",
		cardClass: "text-indigo-300 bg-indigo-950/60 border-indigo-800/60",
		modalClass: "bg-indigo-950/80 text-indigo-300 border-indigo-800/60"
	},
	github_issue: {
		label: "GitHub Issue",
		icon: "🐙",
		title: "Imported from GitHub Issue (human-gated)",
		cardClass: "text-violet-300 bg-violet-950/60 border-violet-800/60",
		modalClass: "bg-violet-950/80 text-violet-300 border-violet-800/60",
		hoverCardClass: "hover:bg-violet-900/60 hover:text-violet-100",
		hoverModalClass: "hover:bg-violet-900/80 hover:text-violet-100"
	},
	setup: {
		label: "Setup",
		icon: "⚙️",
		title: "Automated repository/board setup",
		cardClass: "text-amber-300 bg-amber-950/60 border-amber-800/60",
		modalClass: "bg-amber-950/80 text-amber-300 border-amber-800/60"
	}
};
function parseTaskMetadata(rawMetadata) {
	if (!rawMetadata) return {};
	if (typeof rawMetadata === "string") try {
		const parsed = JSON.parse(rawMetadata);
		return parsed && typeof parsed === "object" ? parsed : {};
	} catch (_) {
		return {};
	}
	return typeof rawMetadata === "object" ? rawMetadata : {};
}
function resolveTaskSource(rawMetadata) {
	const meta = parseTaskMetadata(rawMetadata);
	const rawSource = String(meta.source || "").trim().toLowerCase();
	const ext = meta.external_issue && typeof meta.external_issue === "object" ? meta.external_issue : null;
	if (ext || rawSource === "github_issue") {
		const base = TASK_SOURCE_META.github_issue;
		const rawProvider = String(ext && ext.source || "github").trim().toLowerCase();
		const providerName = rawProvider === "github" ? "GitHub" : rawProvider ? rawProvider.charAt(0).toUpperCase() + rawProvider.slice(1) : "External";
		const rawKey = String(ext && (ext.key || (ext.id ? "#" + ext.id : "")) || "").trim();
		const label = rawKey ? rawProvider === "github" ? rawKey : providerName + " " + rawKey : providerName + " Issue";
		const repoPart = ext && ext.repo_or_project ? " " + String(ext.repo_or_project).trim() : "";
		const title = rawKey ? "Imported from " + providerName + repoPart + " " + rawKey + " (human-gated)" : "Imported from " + providerName + " Issue (human-gated)";
		const rawUrl = String(ext && ext.url || "").trim();
		const url = /^https?:\/\//i.test(rawUrl) ? rawUrl : null;
		return {
			key: "github_issue",
			icon: base.icon,
			label,
			title,
			url,
			cardClass: base.cardClass,
			modalClass: base.modalClass,
			hoverCardClass: base.hoverCardClass,
			hoverModalClass: base.hoverModalClass
		};
	}
	if (!rawSource) return null;
	const known = TASK_SOURCE_META[rawSource];
	if (known) return {
		key: rawSource,
		icon: known.icon,
		label: known.label,
		title: known.title,
		url: null,
		cardClass: known.cardClass,
		modalClass: known.modalClass,
		hoverCardClass: known.hoverCardClass || "",
		hoverModalClass: known.hoverModalClass || ""
	};
	return {
		key: rawSource,
		icon: "🏷️",
		label: rawSource.replace(/[_-]+/g, " ").replace(/\b\w/g, (ch) => ch.toUpperCase()),
		title: "Source: " + rawSource,
		url: null,
		cardClass: "text-slate-300 bg-slate-800/70 border-slate-700/60",
		modalClass: "bg-slate-800/80 text-slate-300 border-slate-700/60",
		hoverCardClass: "",
		hoverModalClass: ""
	};
}
//#endregion
//#region dashboard/src/sdk.js
var SDK = typeof window !== "undefined" && window.__HERMES_PLUGIN_SDK__ || {
	React: {},
	hooks: {},
	fetchJSON: () => Promise.resolve({}),
	utils: {}
};
var desktopRestClient = null;
var desktopNavigator = null;
/**
* Bind the Hermes Desktop / Webapp plugin `ctx.rest` transport so all
* `fetchJSON(API_BASE + "/...")` calls route through `/api/plugins/zerofactory`
* with gateway auth and active-profile scoping.
*/
function setRestClient(restFn) {
	desktopRestClient = typeof restFn === "function" ? restFn : null;
}
/**
* Bind the Hermes Desktop / Webapp `host.navigate` function so links to
* host pages (Settings/Providers, Profiles, Plugins) use HashRouter / SPA
* navigation instead of broken legacy BrowserRouter paths.
*/
function setHostNavigator(navFn) {
	desktopNavigator = typeof navFn === "function" ? navFn : null;
}
function getLegacyBasePath() {
	if (typeof window === "undefined") return "";
	const raw = window.__HERMES_BASE_PATH__;
	if (typeof raw !== "string") return "";
	return raw.replace(/\/+$/, "");
}
function getDesktopRoute(target, params) {
	if (target === "profile_llm") {
		const role = params && params.profile ? String(params.profile) : "";
		return "/settings?panel=settings&tab=providers" + (role ? "&agentProfile=" + encodeURIComponent(role) : "");
	}
	if (target === "profiles") return "/profiles";
	if (target === "plugins") return "/capabilities?tab=plugins";
	return "/";
}
function getLegacyRoute(target, params) {
	const base = getLegacyBasePath();
	if (target === "profile_llm") {
		const role = params && params.profile ? String(params.profile) : "";
		return base + "/models" + (role ? "?profile=" + encodeURIComponent(role) : "");
	}
	if (target === "profiles") return base + "/profiles";
	if (target === "plugins") return base + "/plugins";
	return base || "/";
}
function getHermesHref(target, params) {
	if (desktopNavigator) return "#" + getDesktopRoute(target, params);
	return getLegacyRoute(target, params);
}
function navigateHermes(event, target, params) {
	if (!desktopNavigator) return;
	if (event && (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0)) return;
	if (event && typeof event.preventDefault === "function") event.preventDefault();
	desktopNavigator(getDesktopRoute(target, params));
}
function fetchJSON(url, options) {
	if (desktopRestClient) {
		let relPath = String(url || "");
		if (relPath.startsWith("/api/plugins/zerofactory")) relPath = relPath.slice(24) || "/";
		if (!relPath.startsWith("/")) relPath = "/" + relPath;
		const restOpts = {};
		if (options && options.method) restOpts.method = options.method;
		if (options && options.body !== void 0) {
			if (typeof options.body === "string") try {
				restOpts.body = JSON.parse(options.body);
			} catch {
				restOpts.body = options.body;
			}
			else restOpts.body = options.body;
		}
		if (options && typeof options.timeoutMs === "number") restOpts.timeoutMs = options.timeoutMs;
		return desktopRestClient(relPath, restOpts);
	}
	return SDK.fetchJSON(url, options);
}
var utils = SDK.utils || {};
//#endregion
//#region dashboard/src/components/BoardSelector.jsx
function BoardSelector(props) {
	const { boards = [], selectedBoard = "all", onSelectBoard, onOpenNewBoard, onOpenEditBoard, liveSessions = [] } = props;
	const [isOpen, setIsOpen] = useState(false);
	const [search, setSearch] = useState("");
	const dropdownRef = useRef(null);
	const searchInputRef = useRef(null);
	useEffect(() => {
		function handleClickOutside(event) {
			if (dropdownRef.current && !dropdownRef.current.contains(event.target)) setIsOpen(false);
		}
		function handleKeyDown(event) {
			if (event.key === "Escape") setIsOpen(false);
		}
		if (isOpen) {
			document.addEventListener("mousedown", handleClickOutside);
			document.addEventListener("keydown", handleKeyDown);
			setTimeout(() => {
				if (searchInputRef.current) searchInputRef.current.focus();
			}, 50);
		}
		return () => {
			document.removeEventListener("mousedown", handleClickOutside);
			document.removeEventListener("keydown", handleKeyDown);
		};
	}, [isOpen]);
	if (boards.length === 0) return React.createElement("button", {
		type: "button",
		onClick: onOpenNewBoard,
		className: "inline-flex items-center gap-2 px-3 h-9 rounded-lg text-xs font-semibold text-amber-300 bg-amber-950/60 hover:bg-amber-900/60 border border-amber-800/60 hover:border-amber-700 transition-all cursor-pointer",
		title: "No boards configured. Click to create a board."
	}, React.createElement("span", { className: "text-amber-400" }, "⚠"), "No Boards (Click to + Create)");
	const isAll = selectedBoard === "all" || !selectedBoard;
	const currentBoard = boards.find((b) => b.slug === selectedBoard);
	const enabledBoards = boards.filter((b) => b.enabled !== false);
	const totalTasksAllBoards = enabledBoards.reduce((acc, b) => acc + (b.task_count || 0), 0);
	const activeWorkersByBoard = {};
	if (Array.isArray(liveSessions)) liveSessions.forEach((s) => {
		if (s.is_alive || s.status === "ongoing" || s.status === "running" || s.is_active) {
			const b = s.board_slug || "unknown";
			activeWorkersByBoard[b] = (activeWorkersByBoard[b] || 0) + 1;
		}
	});
	const getRunningCount = (b) => {
		const fromSessions = activeWorkersByBoard[b.slug] || 0;
		return Math.max(b.running_count || 0, fromSessions);
	};
	const totalRunningAllBoards = enabledBoards.reduce((acc, b) => acc + getRunningCount(b), 0);
	const currentRunningWorkers = isAll ? totalRunningAllBoards : currentBoard ? getRunningCount(currentBoard) : activeWorkersByBoard[selectedBoard] || 0;
	const filteredBoards = boards.filter((b) => {
		if (!search.trim()) return true;
		const q = search.toLowerCase();
		const slugMatch = b.slug.toLowerCase().includes(q);
		const descMatch = (b.description || "").toLowerCase().includes(q);
		const repoMatch = (b.repositories || []).some((r) => (r.repo_alias || "").toLowerCase().includes(q) || (r.git_url || "").toLowerCase().includes(q));
		const branchMatch = (b.target_branch || "").toLowerCase().includes(q);
		return slugMatch || descMatch || repoMatch || branchMatch;
	});
	const handleSelect = (slug) => {
		onSelectBoard(slug);
		setIsOpen(false);
		setSearch("");
	};
	return React.createElement("div", {
		className: "relative inline-block text-left z-30",
		ref: dropdownRef
	}, React.createElement("button", {
		type: "button",
		"aria-expanded": isOpen,
		"aria-haspopup": "listbox",
		onClick: () => setIsOpen((prev) => !prev),
		className: "group inline-flex items-center gap-2 px-3 h-9 rounded-lg text-xs font-medium bg-slate-900/90 hover:bg-slate-800/90 text-slate-200 border border-slate-700/80 hover:border-slate-600 transition-all shadow-sm cursor-pointer max-w-full"
	}, isAll ? React.createElement("span", { className: "w-5 h-5 rounded-md bg-indigo-950/80 border border-indigo-700/60 text-indigo-400 flex items-center justify-center text-[10px] font-bold" }, "🌐") : React.createElement("span", { className: "w-5 h-5 rounded-md bg-purple-950/80 border border-purple-700/60 text-purple-300 flex items-center justify-center text-[10px] font-bold" }, currentBoard?.slug?.slice(0, 2).toUpperCase() || "BD"), React.createElement("div", { className: "flex items-center gap-1.5 text-left" }, React.createElement("span", { className: "font-semibold text-slate-100 max-w-[140px] truncate" }, isAll ? "All Boards" : currentBoard?.slug || selectedBoard), React.createElement("span", { className: "text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700/70 text-slate-400" }, isAll ? totalTasksAllBoards : currentBoard?.task_count || 0)), currentRunningWorkers > 0 && React.createElement("span", {
		className: "inline-flex items-center gap-1 text-[10px] font-medium text-amber-300 bg-amber-950/60 border border-amber-800/60 px-1.5 py-0.5 rounded-full",
		title: `${currentRunningWorkers} active worker(s) running`
	}, React.createElement("span", { className: "w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse" }), currentRunningWorkers), !isAll && currentBoard?.enabled === false && React.createElement("span", {
		className: "text-[10px] font-bold px-1.5 py-0.5 rounded bg-slate-800 border border-slate-600/80 text-slate-400",
		title: "Board is paused (automation disabled)"
	}, "PAUSED"), !isAll && currentBoard?.quality_mode === "thorough" && React.createElement("span", {
		className: "text-[10px] font-bold px-1.5 py-0.5 rounded bg-indigo-950/80 border border-indigo-700/70 text-indigo-300",
		title: "Thorough quality mode active (high reasoning floor, elevated turns, 3 review rounds)"
	}, "THOROUGH"), !isAll && currentBoard?.automerge && React.createElement("span", {
		className: "text-[10px] font-bold px-1.5 py-0.5 rounded bg-emerald-950/80 border border-emerald-800/70 text-emerald-300",
		title: "Auto-Merge is active on this board"
	}, "⚡ Auto-Merge"), React.createElement("svg", {
		className: "w-3.5 h-3.5 text-slate-400 group-hover:text-slate-200 transition-transform duration-150 " + (isOpen ? "rotate-180" : ""),
		fill: "none",
		viewBox: "0 0 24 24",
		stroke: "currentColor",
		strokeWidth: 2
	}, React.createElement("path", {
		strokeLinecap: "round",
		strokeLinejoin: "round",
		d: "M19 9l-7 7-7-7"
	}))), isOpen && React.createElement("div", { className: "absolute left-0 mt-2 w-[min(calc(100vw-2rem),21rem)] rounded-xl bg-slate-900/95 backdrop-blur-xl border border-slate-700/80 shadow-2xl shadow-black/90 z-50 overflow-hidden flex flex-col max-h-[70dvh] sm:max-h-[460px]" }, boards.length > 2 && React.createElement("div", { className: "p-2.5 border-b border-slate-800 bg-slate-950/60" }, React.createElement("div", { className: "relative flex items-center" }, React.createElement("span", { className: "absolute left-2.5 text-slate-500 text-xs" }, "🔍"), React.createElement("input", {
		ref: searchInputRef,
		type: "text",
		value: search,
		onChange: (e) => setSearch(e.target.value),
		placeholder: "Search boards or repos...",
		className: "w-full bg-slate-900 border border-slate-800 rounded-lg pl-8 pr-7 py-1.5 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors"
	}), search && React.createElement("button", {
		type: "button",
		onClick: () => setSearch(""),
		className: "absolute right-2 text-slate-400 hover:text-slate-200 text-xs px-1 cursor-pointer"
	}, "✕"))), React.createElement("div", { className: "overflow-y-auto flex-1 p-2 space-y-1 zfk-scrollbar zfk-scroll-contain" }, (!search || "all boards".includes(search.toLowerCase())) && React.createElement("button", {
		type: "button",
		onClick: () => handleSelect("all"),
		className: "w-full flex items-center justify-between px-3 py-2 min-h-[44px] sm:min-h-0 rounded-lg text-xs text-left transition-colors cursor-pointer " + (isAll ? "bg-indigo-600/15 border border-indigo-500/30 text-indigo-200 font-semibold" : "hover:bg-slate-800/60 text-slate-300 border border-transparent")
	}, React.createElement("div", { className: "flex items-center gap-2.5 min-w-0" }, React.createElement("span", { className: "w-6 h-6 rounded-lg bg-indigo-950/80 border border-indigo-700/60 text-indigo-400 flex items-center justify-center text-xs shrink-0" }, "🌐"), React.createElement("div", { className: "min-w-0" }, React.createElement("div", { className: "font-medium text-slate-200 truncate" }, "All Boards"), React.createElement("div", { className: "text-[10px] text-slate-400" }, `${enabledBoards.length} active project board${enabledBoards.length === 1 ? "" : "s"}`))), React.createElement("div", { className: "flex items-center gap-1.5 shrink-0 ml-2" }, totalRunningAllBoards > 0 && React.createElement("span", {
		className: "w-2 h-2 rounded-full bg-amber-400 animate-pulse",
		title: `${totalRunningAllBoards} worker(s) active across all boards`
	}), React.createElement("span", { className: "text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-800 text-slate-300" }, totalTasksAllBoards))), boards.length > 0 && React.createElement("div", { className: "my-1 border-t border-slate-800/80" }), filteredBoards.length === 0 ? React.createElement("div", { className: "py-6 text-center text-xs text-slate-400" }, "No boards match your search") : filteredBoards.map((b) => {
		const isSelected = selectedBoard === b.slug;
		const repoCount = b.repositories?.length || (b.git_url ? 1 : 0);
		const runningWorkers = getRunningCount(b);
		return React.createElement("div", {
			key: b.slug,
			className: "group/item w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-xs text-left transition-all " + (isSelected ? "bg-indigo-600/15 border border-indigo-500/30" : "hover:bg-slate-800/60 border border-transparent")
		}, React.createElement("button", {
			type: "button",
			onClick: () => handleSelect(b.slug),
			className: "flex items-center gap-2.5 flex-1 min-w-0 text-left cursor-pointer"
		}, React.createElement("span", { className: "w-6 h-6 rounded-lg bg-slate-800 border border-slate-700/80 text-slate-300 flex items-center justify-center text-[10px] font-bold font-mono shrink-0 " + (isSelected ? "border-indigo-500/50 text-indigo-300 bg-indigo-950/40" : "") }, b.slug.slice(0, 2).toUpperCase()), React.createElement("div", { className: "min-w-0 flex-1" }, React.createElement("div", { className: "flex items-center gap-1.5" }, React.createElement("span", { className: "font-semibold truncate " + (isSelected ? "text-indigo-200" : "text-slate-200 group-hover/item:text-white") }, b.slug), b.enabled === false && React.createElement("span", {
			className: "text-[9px] px-1 py-0.5 rounded font-bold bg-slate-800 text-slate-400 border border-slate-700/80",
			title: "Board is paused (automation disabled)"
		}, "PAUSED"), b.quality_mode === "thorough" && React.createElement("span", {
			className: "text-[9px] px-1 py-0.5 rounded font-bold bg-indigo-950/80 text-indigo-300 border border-indigo-700/60",
			title: "Thorough quality mode enabled"
		}, "THOROUGH"), b.automerge && React.createElement("span", {
			className: "text-[9px] px-1 py-0.5 rounded font-bold bg-emerald-950/80 text-emerald-300 border border-emerald-800/60",
			title: "Auto-Merge enabled"
		}, "⚡"), runningWorkers > 0 && React.createElement("span", {
			className: "w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse",
			title: `${runningWorkers} worker(s) active`
		})), React.createElement("div", { className: "text-[10px] text-slate-400 flex items-center gap-2 mt-0.5" }, React.createElement("span", null, `${repoCount} repo${repoCount === 1 ? "" : "s"}`), b.target_branch && React.createElement("span", { className: "font-mono text-slate-400" }, `⎇ ${b.target_branch}`)))), React.createElement("div", { className: "flex items-center gap-1.5 shrink-0 ml-2" }, React.createElement("span", { className: "text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-800 text-slate-300" }, b.task_count || 0), onOpenEditBoard && React.createElement("button", {
			type: "button",
			onClick: (e) => {
				e.stopPropagation();
				onSelectBoard(b.slug);
				setIsOpen(false);
				if (typeof onOpenEditBoard === "function") onOpenEditBoard(b.slug);
			},
			className: "p-1 rounded hover:bg-slate-700/80 text-slate-400 hover:text-slate-200 transition-colors opacity-70 group-hover/item:opacity-100 cursor-pointer",
			title: `Edit settings for ${b.slug}`
		}, "⚙️")));
	})), React.createElement("div", { className: "p-2 border-t border-slate-800/80 bg-slate-950/60 flex items-center justify-between" }, React.createElement("button", {
		type: "button",
		onClick: () => {
			setIsOpen(false);
			if (onOpenNewBoard) onOpenNewBoard();
		},
		className: "w-full flex items-center justify-center gap-2 py-2 px-3 min-h-[44px] sm:min-h-0 rounded-lg text-xs font-semibold text-slate-300 hover:text-white bg-slate-800/70 hover:bg-slate-700/80 border border-slate-700/60 transition-colors cursor-pointer"
	}, React.createElement("span", { className: "text-indigo-400 font-bold" }, "+"), "Create New Board"))));
}
//#endregion
//#region dashboard/src/utils/formatters.js
var timeAgo = utils.timeAgo || function(ts) {
	if (!ts) return "";
	const diff = Math.floor(Date.now() / 1e3 - ts);
	if (diff < 60) return "just now";
	if (diff < 3600) return Math.floor(diff / 60) + "m ago";
	if (diff < 86400) return Math.floor(diff / 3600) + "h ago";
	return Math.floor(diff / 86400) + "d ago";
};
var formatPrLabel = function(url) {
	if (!url) return "";
	const trimmed = String(url).trim();
	if (/^#?\d+$/.test(trimmed)) return "PR #" + trimmed.replace(/^#/, "");
	const m = trimmed.match(/\/(?:pull|merge_requests)\/(\d+)/i);
	if (m) return "PR #" + m[1];
	return "PR ↗";
};
var computeGitSlug = function(gitUrl) {
	if (!gitUrl) return "";
	let cleaned = gitUrl.trim().replace(/\.git$/, "").replace(/\/+$/, "");
	cleaned = cleaned.replace(/^[a-zA-Z]+:\/\//, "");
	if (cleaned.includes("@")) {
		cleaned = cleaned.split("@")[1];
		if (cleaned.includes(":")) cleaned = cleaned.split(":")[1];
		else if (cleaned.includes("/")) cleaned = cleaned.split("/").slice(1).join("/");
	} else if (cleaned.includes("/")) {
		const first = cleaned.split("/")[0];
		if (first.includes(".") || first.includes(":")) cleaned = cleaned.split("/").slice(1).join("/");
	}
	const parts = cleaned.split("/").filter(Boolean);
	const repo = parts.length >= 1 ? parts[parts.length - 1].replace(/[^a-zA-Z0-9_\-.]/g, "") : "";
	const owner = parts.length >= 2 ? parts[parts.length - 2].replace(/[^a-zA-Z0-9_\-.]/g, "") : "";
	if (owner && repo) return (owner + "-" + repo).toLowerCase().replace(/[^a-zA-Z0-9_\-]/g, "-").replace(/^-+|-+$/g, "");
	if (repo) return repo.toLowerCase().replace(/[^a-zA-Z0-9_\-]/g, "-").replace(/^-+|-+$/g, "");
	return "";
};
//#endregion
//#region dashboard/src/components/OverviewSummaryStrip.jsx
function formatCompactTokens(n) {
	const num = Number(n) || 0;
	if (num >= 1e9) return (num / 1e9).toFixed(2) + "B";
	if (num >= 1e6) return (num / 1e6).toFixed(2) + "M";
	if (num >= 1e3) return (num / 1e3).toFixed(1) + "k";
	return String(num);
}
var BUCKET_META = [
	{
		key: "needs_human",
		label: "Needs Human",
		icon: "🙋",
		badgeCls: "bg-amber-500/15 text-amber-300 border-amber-500/30"
	},
	{
		key: "completed",
		label: "Completed",
		icon: "✅",
		badgeCls: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
	},
	{
		key: "running",
		label: "Running",
		icon: "⚡",
		badgeCls: "bg-sky-500/15 text-sky-300 border-sky-500/30"
	},
	{
		key: "created",
		label: "New Tasks",
		icon: "✨",
		badgeCls: "bg-indigo-500/15 text-indigo-300 border-indigo-500/30"
	}
];
function analyticsSeverityCls(sev) {
	if (sev === "high") return "bg-rose-500/15 text-rose-300 border-rose-500/35";
	if (sev === "low") return "bg-slate-700/40 text-slate-300 border-slate-600/40";
	return "bg-amber-500/15 text-amber-300 border-amber-500/35";
}
function OverviewSummaryStrip(props) {
	const { enabled = true, report = null, expanded = false, setExpanded = () => {}, isRunning = false, onRunNow = () => {}, onOpenSummariesTab = () => {}, onOpenTask = () => {}, analyticsImprovements = null, analyticsExpanded = false, setAnalyticsExpanded = () => {}, onOpenAnalyticsTab = () => {}, onCreateTaskFromFinding = () => {}, onRequestFeatureFromFinding = () => {} } = props;
	const improvementFindings = analyticsImprovements && Array.isArray(analyticsImprovements.findings) ? analyticsImprovements.findings : [];
	const hasImprovements = improvementFindings.length > 0;
	const hasHighSeverity = improvementFindings.some((f) => f && f.severity === "high");
	if (!enabled && !hasImprovements) return null;
	const stats = report && report.stats || {};
	const tokens = stats.tokens || {};
	const payload = report && report.payload || {};
	const buckets = payload.buckets || {};
	const bucketTotals = payload.bucket_totals || {};
	const windowHours = report && report.window_hours || stats.window_hours || 24;
	const scansCount = stats.scans_count || 0;
	const cronRunsCount = stats.cron_runs_count || 0;
	const totalTokens = tokens.total_tokens || 0;
	const tokenTooltip = `Input: ${formatCompactTokens(tokens.input_tokens || 0)} · Output: ${formatCompactTokens(tokens.output_tokens || 0)} · Cache Read: ${formatCompactTokens(tokens.cache_read_tokens || 0)} · Reasoning: ${formatCompactTokens(tokens.reasoning_tokens || 0)}` + (report && report.tokens_scope === "global" && report.board_scope && report.board_scope !== "all" ? " (global across profiles)" : "");
	const byProfile = stats.tokens_by_profile || {};
	return React.createElement("section", {
		id: "zf-overview-summary-strip",
		className: "bg-slate-900/70 backdrop-blur-md border border-slate-800/90 rounded-2xl overflow-hidden shadow-sm transition-all"
	}, enabled && React.createElement("div", { className: "px-3.5 sm:px-4 py-2.5 flex flex-col lg:flex-row lg:items-center justify-between gap-2.5" }, React.createElement("div", { className: "flex flex-wrap items-center gap-2 min-w-0 flex-1" }, React.createElement("button", {
		type: "button",
		onClick: () => setExpanded(!expanded),
		className: "inline-flex items-center gap-1.5 text-xs font-bold text-white hover:text-indigo-300 transition-colors cursor-pointer shrink-0",
		title: expanded ? "Collapse overview summary" : "Expand overview summary with task links"
	}, React.createElement("span", null, "📝"), "Overview", React.createElement("span", { className: "px-1.5 py-0.5 rounded-md text-[10px] font-mono bg-indigo-500/15 text-indigo-300 border border-indigo-500/30" }, windowHours + "h")), React.createElement("div", { className: "flex flex-wrap items-center gap-1.5" }, React.createElement("span", {
		className: "inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-950/80 text-purple-300 border border-purple-500/30 tabular-nums",
		title: "Improvement scanner + PO ideation runs in window"
	}, "🔎 " + scansCount + " scans"), React.createElement("span", {
		className: "inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-950/80 text-sky-300 border border-sky-500/30 tabular-nums",
		title: "Meaningful automation cron runs in window (excludes 30s watchdog ticks)"
	}, "⏰ " + cronRunsCount + " cron runs"), React.createElement("span", {
		className: "inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-950/80 text-emerald-300 border border-emerald-500/30 tabular-nums",
		title: tokenTooltip
	}, "🪙 " + formatCompactTokens(totalTokens) + " tokens", report && report.tokens_scope === "global" && report.board_scope && report.board_scope !== "all" ? React.createElement("span", { className: "text-[9px] text-slate-400 font-normal" }, "(all)") : null)), report && report.headline && React.createElement("span", { className: "text-xs text-slate-300 truncate min-w-0 hidden xl:inline" }, report.headline)), React.createElement("div", { className: "flex items-center gap-1.5 shrink-0 flex-wrap justify-end" }, report && report.created_at && React.createElement("span", { className: "text-[11px] text-slate-500 mr-1 hidden sm:inline" }, report.id ? "Updated " + timeAgo(report.created_at) : "Live preview"), React.createElement("button", {
		type: "button",
		disabled: isRunning,
		onClick: onRunNow,
		className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition-colors cursor-pointer disabled:opacity-50",
		title: "Run deterministic Overview Summary now (0 LLM tokens)"
	}, isRunning ? React.createElement("span", { className: "zfk-spinning inline-block" }, "⏳") : "↻", isRunning ? "Running..." : "Refresh"), React.createElement("button", {
		type: "button",
		onClick: onOpenSummariesTab,
		className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-slate-800/80 hover:bg-slate-700 text-indigo-300 border border-slate-700/80 transition-colors cursor-pointer",
		title: "Open Agents -> Summaries log & AI Session Analytics"
	}, "Logs →"), React.createElement("button", {
		type: "button",
		"aria-expanded": expanded,
		onClick: () => setExpanded(!expanded),
		className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-indigo-600/20 hover:bg-indigo-600/35 text-indigo-200 border border-indigo-500/40 transition-colors cursor-pointer"
	}, expanded ? "Hide ▲" : "Details ▼"))), enabled && expanded && React.createElement("div", { className: "px-4 pb-4 pt-3 border-t border-slate-800/80 bg-slate-950/40 space-y-3.5" }, React.createElement("div", { className: "flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400 bg-slate-900/70 border border-slate-800/80 rounded-xl px-3 py-2" }, React.createElement("div", { className: "flex flex-wrap items-center gap-3" }, React.createElement("span", { className: "font-semibold text-slate-200" }, "Token Breakdown:"), React.createElement("span", null, "In: ", React.createElement("strong", { className: "text-slate-200 font-mono" }, formatCompactTokens(tokens.input_tokens || 0))), React.createElement("span", null, "Out: ", React.createElement("strong", { className: "text-slate-200 font-mono" }, formatCompactTokens(tokens.output_tokens || 0))), React.createElement("span", null, "Cache Read: ", React.createElement("strong", { className: "text-sky-300 font-mono" }, formatCompactTokens(tokens.cache_read_tokens || 0))), React.createElement("span", null, "Reasoning: ", React.createElement("strong", { className: "text-purple-300 font-mono" }, formatCompactTokens(tokens.reasoning_tokens || 0))), React.createElement("span", null, "Sessions: ", React.createElement("strong", { className: "text-slate-200 font-mono" }, tokens.session_count || 0))), Object.keys(byProfile).length > 0 && React.createElement("div", { className: "flex flex-wrap items-center gap-2" }, Object.entries(byProfile).map(([prof, pStats]) => React.createElement("span", {
		key: prof,
		className: "px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 font-mono text-[10px] text-slate-300"
	}, prof.replace("zf-", "") + ": " + formatCompactTokens(pStats && pStats.total_tokens || 0))))), React.createElement("div", { className: "grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3" }, BUCKET_META.map((bm) => {
		const items = buckets[bm.key] || [];
		const total = bucketTotals[bm.key] ?? items.length;
		return React.createElement("div", {
			key: bm.key,
			className: "bg-slate-900/70 border border-slate-800/80 rounded-xl p-3 space-y-2"
		}, React.createElement("div", { className: "flex items-center justify-between gap-2" }, React.createElement("span", { className: "text-xs font-bold text-slate-200 flex items-center gap-1.5" }, bm.icon, " ", bm.label), React.createElement("span", { className: "px-2 py-0.5 rounded-full text-[10px] font-bold border " + bm.badgeCls }, total)), items.length === 0 ? React.createElement("p", { className: "text-[11px] text-slate-500 m-0 italic" }, "None in this window") : React.createElement("ul", { className: "space-y-1.5 m-0 p-0 list-none" }, items.slice(0, 6).map((t) => React.createElement("li", {
			key: t.id,
			className: "flex items-start gap-1.5 text-[11px] leading-snug"
		}, React.createElement("button", {
			type: "button",
			onClick: () => onOpenTask(t.id),
			className: "text-left text-indigo-300 hover:text-indigo-200 hover:underline font-mono shrink-0 cursor-pointer",
			title: "Open " + t.id
		}, t.id), React.createElement("button", {
			type: "button",
			onClick: () => onOpenTask(t.id),
			className: "text-left text-slate-200 hover:text-white truncate cursor-pointer min-w-0 flex-1",
			title: t.title
		}, t.title))), total > 6 && React.createElement("li", { className: "text-[10px] text-slate-500 pt-0.5" }, "+" + (total - 6) + " more — ", React.createElement("button", {
			type: "button",
			onClick: onOpenSummariesTab,
			className: "text-indigo-400 hover:underline cursor-pointer"
		}, "view all in Summaries"))));
	}))), hasImprovements && React.createElement("div", {
		id: "zf-ai-analytics-strip",
		className: (enabled ? "border-t border-indigo-500/25 " : "") + "bg-indigo-950/20"
	}, React.createElement("div", { className: "px-3.5 sm:px-4 py-2 flex flex-col lg:flex-row lg:items-center justify-between gap-2" }, React.createElement("div", { className: "flex flex-wrap items-center gap-2 min-w-0 flex-1" }, React.createElement("button", {
		type: "button",
		onClick: () => setAnalyticsExpanded(!analyticsExpanded),
		className: "inline-flex items-center gap-1.5 text-xs font-bold text-indigo-200 hover:text-white transition-colors cursor-pointer shrink-0",
		title: analyticsExpanded ? "Collapse AI Analytics improvements" : "Expand AI Analytics improvements"
	}, React.createElement("span", null, "🔬"), "AI Analytics"), React.createElement("span", { className: "inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold border tabular-nums shrink-0 " + (hasHighSeverity ? "bg-amber-500/15 text-amber-200 border-amber-500/40" : "bg-indigo-500/15 text-indigo-200 border-indigo-500/40") }, "💡 " + improvementFindings.length + (improvementFindings.length === 1 ? " improvement" : " improvements")), improvementFindings[0] && improvementFindings[0].title && React.createElement("span", { className: "text-xs text-slate-300 truncate min-w-0 hidden md:inline" }, improvementFindings[0].title)), React.createElement("div", { className: "flex items-center gap-1.5 shrink-0 flex-wrap justify-end" }, analyticsImprovements && analyticsImprovements.created_at && React.createElement("span", { className: "text-[11px] text-slate-500 mr-1 hidden sm:inline" }, "Updated " + timeAgo(analyticsImprovements.created_at)), React.createElement("button", {
		type: "button",
		onClick: onOpenAnalyticsTab,
		className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-slate-800/80 hover:bg-slate-700 text-indigo-300 border border-slate-700/80 transition-colors cursor-pointer",
		title: "Open Agents -> Summaries (AI Analytics)"
	}, "AI Logs →"), React.createElement("button", {
		type: "button",
		"aria-expanded": analyticsExpanded,
		onClick: () => setAnalyticsExpanded(!analyticsExpanded),
		className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-indigo-600/25 hover:bg-indigo-600/40 text-indigo-100 border border-indigo-500/40 transition-colors cursor-pointer"
	}, analyticsExpanded ? "Hide ▲" : "Review ▼"))), analyticsExpanded && React.createElement("div", { className: "px-4 pb-4 pt-3 border-t border-indigo-500/20 bg-slate-950/45 space-y-2.5" }, React.createElement("div", { className: "grid grid-cols-1 lg:grid-cols-2 gap-2.5" }, improvementFindings.slice(0, 6).map((f, fIdx) => React.createElement("div", {
		key: f.id || fIdx,
		className: "bg-slate-900/80 border border-slate-800 rounded-xl p-3 flex flex-col justify-between gap-2.5"
	}, React.createElement("div", { className: "space-y-1.5" }, React.createElement("div", { className: "flex flex-wrap items-center gap-1.5" }, React.createElement("span", { className: "px-1.5 py-0.5 rounded-full text-[10px] font-bold uppercase border " + analyticsSeverityCls(f.severity) }, f.severity || "medium"), React.createElement("span", { className: "px-1.5 py-0.5 rounded-full text-[10px] font-semibold border " + (f.scope === "board" ? "bg-purple-500/15 text-purple-300 border-purple-500/35" : "bg-sky-500/15 text-sky-300 border-sky-500/35") }, f.scope === "board" ? "Board: " + (f.board_slug || f.report_board || "repo") : "Platform")), React.createElement("div", { className: "text-xs font-semibold text-white leading-snug" }, f.title), f.suggested_fix && React.createElement("p", { className: "text-[11px] text-emerald-300/90 m-0 leading-relaxed line-clamp-2" }, f.suggested_fix)), React.createElement("div", { className: "flex flex-wrap items-center justify-end gap-1.5 pt-2 border-t border-slate-800/80" }, f.created_task_id && React.createElement("button", {
		type: "button",
		onClick: () => onOpenTask(f.created_task_id),
		className: "inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-mono font-semibold bg-emerald-500/15 hover:bg-emerald-500/30 text-emerald-300 border border-emerald-500/35 cursor-pointer"
	}, "✓ " + f.created_task_id), f.issue_url && React.createElement("a", {
		href: f.issue_url,
		target: "_blank",
		rel: "noopener noreferrer",
		className: "inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-semibold bg-sky-500/15 hover:bg-sky-500/30 text-sky-300 border border-sky-500/35"
	}, "🐙 Issue"), f.scope === "platform" && !f.issue_url && React.createElement("button", {
		type: "button",
		onClick: () => onRequestFeatureFromFinding(f, f.report_board || f.board_slug || null),
		className: "inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-semibold bg-slate-800 hover:bg-slate-700 text-sky-300 border border-sky-500/40 cursor-pointer"
	}, "🐙 Request Feature"), !f.created_task_id && React.createElement("button", {
		type: "button",
		onClick: () => onCreateTaskFromFinding(f),
		className: "inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-semibold bg-indigo-600 hover:bg-indigo-500 text-white cursor-pointer"
	}, "+ Create Task"))))), improvementFindings.length > 6 && React.createElement("div", { className: "text-[11px] text-slate-400 text-right" }, "+" + (improvementFindings.length - 6) + " more — ", React.createElement("button", {
		type: "button",
		onClick: onOpenAnalyticsTab,
		className: "text-indigo-400 hover:underline cursor-pointer"
	}, "view all in AI Analytics")))));
}
//#endregion
//#region dashboard/src/components/Header.jsx
function Header(props) {
	const { activeView, setActiveView, hasActiveAgents, sessionsList = [], agentsList = [], loadSessions, loadAgents, loadMemories, boards = [], selectedBoard, setSelectedBoard, handleOpenEditBoard, handleOpenEditBoardModal, handleOpenNewBoardModal, handleOpenCronModal, setShowCronModal, loadCronJobs, cronSchedulerEnabled = true, cronJobs = [], hasUnsavedSettings = false, handleToggleGuide, setShowNewTaskModal, setNewTaskForm, isDispatching, handleRunDispatcher, handleDispatch, setupStatus, isTogglingDispatcher, handleStartDispatcher, handleStopDispatcher, loadBoards, loadTasksAndStats, overviewSummaryEnabled = true, latestOverviewSummary = null, overviewSummaryExpanded = false, onToggleHeaderSummary = null } = props;
	const isAgentsActive = activeView === "agents" || activeView === "sessions" || activeView === "activities";
	const agentsHaveActivity = hasActiveAgents || sessionsList.some((s) => s.status === "ongoing" || s.is_active) || agentsList.some((a) => a.is_active);
	const handleOpenAgents = () => {
		setActiveView("agents");
	};
	const handleNewTaskClick = () => {
		if (boards.length === 0) {
			if (handleOpenNewBoardModal) handleOpenNewBoardModal();
		} else {
			if (setNewTaskForm) setNewTaskForm((prev) => ({
				...prev,
				board_slug: selectedBoard && selectedBoard !== "all" ? selectedBoard : (boards.find((b) => b.enabled !== false) || boards[0])?.slug || ""
			}));
			if (setShowNewTaskModal) setShowNewTaskModal(true);
		}
	};
	const navItems = [
		{
			id: "board",
			label: "Board",
			mobileLabel: "Board",
			icon: "📋",
			active: activeView === "board",
			pulse: false,
			onClick: () => setActiveView("board")
		},
		{
			id: "agents",
			label: "Agents",
			mobileLabel: "Agents",
			icon: "🤖",
			active: isAgentsActive,
			pulse: Boolean(agentsHaveActivity),
			onClick: handleOpenAgents
		},
		{
			id: "cron",
			label: "Cron",
			mobileLabel: "Cron",
			icon: "⏰",
			active: activeView === "cron",
			pulse: Boolean(cronSchedulerEnabled && cronJobs.some((j) => j.status === "running" || j.last_status === "running")),
			onClick: () => {
				setActiveView("cron");
				if (loadCronJobs) loadCronJobs();
			}
		},
		{
			id: "settings",
			label: "Settings",
			mobileLabel: "Settings",
			icon: "⚙️",
			active: activeView === "settings",
			pulse: false,
			dirty: Boolean(hasUnsavedSettings),
			onClick: () => setActiveView("settings")
		}
	];
	return React.createElement("header", { className: "space-y-2.5 md:space-y-4 pb-3 md:pb-5 border-b border-slate-800/80" }, React.createElement("div", { className: "flex flex-col lg:flex-row lg:items-center justify-between gap-2.5 md:gap-4" }, React.createElement("div", { className: "flex items-center justify-between md:justify-start gap-2 md:gap-4 min-w-0" }, React.createElement(BoardSelector, {
		boards,
		selectedBoard,
		onSelectBoard: (val) => {
			setSelectedBoard(val);
		},
		onOpenNewBoard: handleOpenNewBoardModal,
		onOpenEditBoard: handleOpenEditBoard || handleOpenEditBoardModal,
		liveSessions: sessionsList
	}), React.createElement("button", {
		type: "button",
		className: "md:hidden inline-flex items-center justify-center gap-1.5 px-3 h-9 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-sm transition-all duration-150 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed shrink-0",
		onClick: handleNewTaskClick,
		disabled: boards.length === 0,
		title: boards.length === 0 ? "Create a board first" : "Create New Task"
	}, "+ New Task"), React.createElement("nav", {
		"aria-label": "Primary navigation",
		className: "hidden md:flex items-center bg-slate-900/90 border border-slate-800 rounded-xl p-1 gap-1"
	}, navItems.map((item) => React.createElement("button", {
		key: item.id,
		type: "button",
		"aria-current": item.active ? "page" : void 0,
		className: "flex items-center gap-2 px-3 h-9 rounded-lg text-xs font-semibold transition-all cursor-pointer relative " + (item.active ? "bg-indigo-600 text-white shadow-xs" : "bg-transparent text-slate-300 hover:text-white hover:bg-slate-800/70"),
		onClick: item.onClick
	}, item.icon + " " + item.label, item.pulse && React.createElement("span", { className: "w-2 h-2 rounded-full bg-emerald-400 zfk-pulse-active shrink-0" }), item.dirty && React.createElement("span", {
		className: "w-2 h-2 rounded-full bg-amber-400 shrink-0",
		title: "Unsaved settings changes"
	}))))), React.createElement("div", { className: "flex items-center gap-2 overflow-x-auto zfk-no-scrollbar md:flex-wrap md:justify-end lg:ml-auto" }, overviewSummaryEnabled && React.createElement("button", {
		type: "button",
		className: "inline-flex items-center gap-1.5 px-2.5 h-9 rounded-lg text-xs font-semibold border shadow-sm transition-all duration-150 cursor-pointer shrink-0 " + (activeView === "board" && overviewSummaryExpanded ? "bg-indigo-600/25 text-indigo-200 border-indigo-500/60" : "bg-slate-900/80 hover:bg-slate-800 text-slate-200 border-slate-700/80 hover:border-slate-600"),
		onClick: () => {
			if (onToggleHeaderSummary) onToggleHeaderSummary();
		},
		title: latestOverviewSummary && latestOverviewSummary.headline || "Toggle daily overview summary & token stats"
	}, "📝", React.createElement("span", { className: "font-mono text-[11px] text-emerald-300" }, formatCompactTokens(latestOverviewSummary && latestOverviewSummary.stats && latestOverviewSummary.stats.tokens && latestOverviewSummary.stats.tokens.total_tokens || 0)), React.createElement("span", { className: "text-[10px] text-slate-400 hidden sm:inline" }, "· " + (latestOverviewSummary && latestOverviewSummary.stats && latestOverviewSummary.stats.scans_count || 0) + " scans")), selectedBoard && selectedBoard !== "all" && React.createElement("button", {
		type: "button",
		className: "inline-flex items-center gap-1.5 px-3 h-9 rounded-lg text-xs font-semibold bg-slate-800/80 hover:bg-slate-700/90 text-slate-200 border border-slate-700/80 hover:border-slate-600 shadow-sm transition-all duration-150 cursor-pointer shrink-0",
		onClick: handleOpenEditBoard || handleOpenEditBoardModal,
		title: "Edit board settings and manage board"
	}, "⚙️ Edit Board"), React.createElement("button", {
		type: "button",
		"aria-pressed": activeView === "instructions",
		className: "inline-flex items-center gap-1.5 px-3 h-9 rounded-lg text-xs font-semibold border shadow-sm transition-all duration-150 cursor-pointer shrink-0 " + (activeView === "instructions" ? "bg-indigo-600 text-white border-indigo-400" : "bg-slate-800/80 hover:bg-slate-700/90 text-slate-200 border-slate-700/80 hover:border-slate-600"),
		onClick: () => {
			if (handleToggleGuide) handleToggleGuide();
			else setActiveView(activeView === "instructions" ? "board" : "instructions");
		},
		title: activeView === "instructions" ? "Return to previous view" : "Zero Factory Architecture & User Guide"
	}, "📖 Guide"), setupStatus && (handleStartDispatcher || handleStopDispatcher) && React.createElement("button", {
		type: "button",
		className: "inline-flex items-center gap-1.5 px-3 h-9 rounded-lg text-xs font-semibold border shadow-sm transition-all duration-150 shrink-0 " + (setupStatus.dispatcher_running ? setupStatus.dispatcher_in_process ? "bg-emerald-950/70 hover:bg-rose-950/70 text-emerald-200 hover:text-rose-200 border-emerald-700/60 hover:border-rose-700/70 cursor-pointer" : "bg-emerald-950/50 text-emerald-200 border-emerald-800/60 cursor-default" : "bg-slate-800/80 hover:bg-emerald-700/80 text-slate-200 hover:text-white border-slate-700/80 hover:border-emerald-600/80 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"),
		onClick: () => {
			if (setupStatus.dispatcher_running) {
				if (setupStatus.dispatcher_in_process && handleStopDispatcher) handleStopDispatcher();
			} else if (handleStartDispatcher) handleStartDispatcher();
		},
		disabled: Boolean(isTogglingDispatcher) || !setupStatus.dispatcher_running && !setupStatus.profiles_ready || setupStatus.dispatcher_running && !setupStatus.dispatcher_in_process,
		title: setupStatus.dispatcher_running ? setupStatus.dispatcher_in_process ? "Background dispatcher loop is running in this server. Click to stop." : "Background dispatcher is running externally via 'hermes zerofactory start'." : !setupStatus.profiles_ready ? "Run 'hermes zerofactory setup' first to initialize profiles" : "Start the continuous background dispatcher loop (30s interval)"
	}, React.createElement("span", { className: "w-2 h-2 rounded-full " + (setupStatus.dispatcher_running ? "bg-emerald-400 animate-pulse" : "bg-slate-500") }), isTogglingDispatcher ? setupStatus.dispatcher_running ? "Stopping..." : "Starting..." : setupStatus.dispatcher_running ? setupStatus.dispatcher_in_process ? "Dispatcher: ON" : "Dispatcher: CLI" : "Start Dispatcher"), React.createElement("button", {
		type: "button",
		className: "inline-flex items-center gap-1.5 px-3.5 h-9 rounded-lg text-xs font-semibold bg-emerald-700 hover:bg-emerald-600 text-white shadow-sm transition-all duration-150 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed shrink-0" + (isDispatching ? " opacity-70 cursor-wait" : ""),
		onClick: handleRunDispatcher || handleDispatch,
		disabled: isDispatching || boards.length === 0,
		title: boards.length === 0 ? "Create a board first" : "Trigger a single Zero Factory Dispatcher Cycle now"
	}, isDispatching ? React.createElement("span", { className: "zfk-spinning" }, "⏳") : "⚡", isDispatching ? "Dispatching..." : "Dispatch"), React.createElement("button", {
		type: "button",
		className: "hidden md:inline-flex items-center gap-1.5 px-3.5 h-9 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-sm transition-all duration-150 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed shrink-0",
		onClick: handleNewTaskClick,
		disabled: boards.length === 0,
		title: boards.length === 0 ? "Create a board first" : "Create New Task"
	}, "+ New Task"))));
}
function MobileBottomNav(props) {
	const { activeView, setActiveView, hasActiveAgents, sessionsList = [], agentsList = [], loadSessions, loadAgents, loadMemories, loadCronJobs, cronSchedulerEnabled = true, cronJobs = [], hasUnsavedSettings = false, selectedBoard } = props;
	const isAgentsActive = activeView === "agents" || activeView === "sessions" || activeView === "activities";
	const agentsHaveActivity = hasActiveAgents || sessionsList.some((s) => s.status === "ongoing" || s.is_active) || agentsList.some((a) => a.is_active);
	const navItems = [
		{
			id: "board",
			label: "Board",
			icon: "📋",
			active: activeView === "board",
			pulse: false,
			onClick: () => setActiveView("board")
		},
		{
			id: "agents",
			label: "Agents",
			icon: "🤖",
			active: isAgentsActive,
			pulse: Boolean(agentsHaveActivity),
			onClick: () => setActiveView("agents")
		},
		{
			id: "cron",
			label: "Cron",
			icon: "⏰",
			active: activeView === "cron",
			pulse: Boolean(cronSchedulerEnabled && cronJobs.some((j) => j.status === "running" || j.last_status === "running")),
			onClick: () => {
				setActiveView("cron");
				if (loadCronJobs) loadCronJobs();
			}
		},
		{
			id: "settings",
			label: "Settings",
			icon: "⚙️",
			active: activeView === "settings",
			pulse: false,
			dirty: Boolean(hasUnsavedSettings),
			onClick: () => setActiveView("settings")
		}
	];
	return React.createElement("nav", {
		"aria-label": "Mobile navigation",
		className: "md:hidden shrink-0 z-30 bg-slate-950/95 backdrop-blur-lg border-t border-slate-800/90 px-2 pt-1.5 zfk-safe-bottom"
	}, React.createElement("div", { className: "grid grid-cols-4 gap-1 max-w-md mx-auto" }, navItems.map((item) => React.createElement("button", {
		key: "mobile-" + item.id,
		type: "button",
		"aria-current": item.active ? "page" : void 0,
		className: "relative flex flex-col items-center justify-center gap-0.5 h-12 px-2 py-1 rounded-xl text-[11px] font-semibold transition-colors cursor-pointer " + (item.active ? "bg-indigo-600/20 text-indigo-200 border border-indigo-500/40" : "bg-transparent text-slate-300 hover:text-white"),
		onClick: item.onClick
	}, React.createElement("span", {
		className: "text-sm leading-none",
		"aria-hidden": "true"
	}, item.icon), React.createElement("span", { className: "leading-none truncate" }, item.label), item.pulse && React.createElement("span", { className: "absolute top-1.5 right-3 w-1.5 h-1.5 rounded-full bg-emerald-400 zfk-pulse-active" }), item.dirty && React.createElement("span", {
		className: "absolute top-1.5 right-3 w-1.5 h-1.5 rounded-full bg-amber-400",
		title: "Unsaved settings changes"
	})))));
}
//#endregion
//#region dashboard/src/utils/icons.js
var renderPrIcon = function(className = "w-3 h-3 shrink-0") {
	return React.createElement("svg", {
		className,
		viewBox: "0 0 16 16",
		fill: "currentColor",
		xmlns: "http://www.w3.org/2000/svg"
	}, React.createElement("path", { d: "M7.177 3.073L9.573.677A.25.25 0 0110 .854v4.792a.25.25 0 01-.427.177L7.177 3.427a.25.25 0 010-.354zM3.75 2.5a.75.75 0 100 1.5.75.75 0 000-1.5zm-2.25.75a2.25 2.25 0 113 2.122v5.256a2.251 2.251 0 11-1.5 0V5.372A2.25 2.25 0 011.5 3.25zM11 2.5h-1V4h1a1 1 0 011 1v5.628a2.251 2.251 0 101.5 0V5A2.5 2.5 0 0011 2.5zm1 10.25a.75.75 0 111.5 0 .75.75 0 01-1.5 0zM3.75 12a.75.75 0 100 1.5.75.75 0 000-1.5z" }));
};
//#endregion
//#region dashboard/src/components/StatsBar.jsx
function StatsBar(props) {
	const { stats, prFilter, setPrFilter } = props;
	if (!stats) return null;
	const cardClass = "shrink-0 min-w-[136px] sm:min-w-0 snap-start bg-slate-900/60 backdrop-blur-md border border-slate-800/80 hover:border-slate-700/80 rounded-xl p-3 flex items-center gap-3 shadow-sm transition-all duration-150";
	return React.createElement("div", { className: "flex overflow-x-auto snap-x snap-mandatory gap-2 pb-1 -mx-1 px-1 zfk-no-scrollbar sm:mx-0 sm:px-0 sm:pb-0 sm:grid sm:grid-cols-3 lg:grid-cols-5 sm:gap-3" }, React.createElement("div", { className: cardClass }, React.createElement("div", { className: "w-9 h-9 rounded-lg flex items-center justify-center text-base shrink-0 bg-indigo-500/15 text-indigo-400" }, "📊"), React.createElement("div", { className: "flex flex-col min-w-0" }, React.createElement("span", { className: "text-lg font-bold text-white tracking-tight leading-none tabular-nums" }, stats.total || 0), React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate mt-1" }, "Total Tasks"))), React.createElement("div", { className: cardClass }, React.createElement("div", { className: "w-9 h-9 rounded-lg flex items-center justify-center text-base shrink-0 bg-amber-500/15 text-amber-400" }, "⚡"), React.createElement("div", { className: "flex flex-col min-w-0" }, React.createElement("span", { className: "text-lg font-bold text-white tracking-tight leading-none tabular-nums" }, stats.columns && stats.columns.running || 0), React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate mt-1" }, "In Progress"))), React.createElement("div", { className: cardClass }, React.createElement("div", { className: "w-9 h-9 rounded-lg flex items-center justify-center text-base shrink-0 bg-rose-500/15 text-rose-400" }, "🛑"), React.createElement("div", { className: "flex flex-col min-w-0" }, React.createElement("span", { className: "text-lg font-bold text-white tracking-tight leading-none tabular-nums" }, stats.columns && stats.columns.blocked || 0), React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate mt-1" }, "Blocked"))), React.createElement("div", { className: cardClass }, React.createElement("div", { className: "w-9 h-9 rounded-lg flex items-center justify-center text-base shrink-0 bg-purple-500/15 text-purple-400" }, "✅"), React.createElement("div", { className: "flex flex-col min-w-0" }, React.createElement("span", { className: "text-lg font-bold text-white tracking-tight leading-none tabular-nums" }, stats.columns && stats.columns.done || 0), React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate mt-1" }, "Completed"))), React.createElement("button", {
		type: "button",
		"aria-pressed": prFilter === "has_pr",
		className: cardClass + " text-left min-h-[44px] cursor-pointer " + (prFilter === "has_pr" ? "ring-1 ring-purple-500/50 bg-purple-950/20" : ""),
		onClick: () => setPrFilter && setPrFilter(prFilter === "has_pr" ? "all" : "has_pr"),
		title: "Filter by tasks with Pull Requests"
	}, React.createElement("div", { className: "w-9 h-9 rounded-lg flex items-center justify-center text-base shrink-0 bg-purple-500/15 text-purple-400" }, renderPrIcon("w-4 h-4 text-purple-400")), React.createElement("div", { className: "flex flex-col min-w-0" }, React.createElement("span", { className: "text-lg font-bold text-white tracking-tight leading-none tabular-nums" }, stats.pr_count || 0), React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate mt-1" }, "Pull Requests"))));
}
//#endregion
//#region dashboard/src/components/FilterBar.jsx
function FilterBar(props) {
	const { searchQuery, setSearchQuery, assigneeFilter, setAssigneeFilter, priorityFilter, setPriorityFilter, prFilter, setPrFilter, stats, autoRefresh, setAutoRefresh, isSyncingIssues, onSyncIssues } = props;
	const [mobileFiltersOpen, setMobileFiltersOpen] = React.useState(false);
	const activeFilterCount = (assigneeFilter && assigneeFilter !== "all" ? 1 : 0) + (priorityFilter && priorityFilter !== "all" ? 1 : 0) + (prFilter && prFilter !== "all" ? 1 : 0);
	return React.createElement("div", { className: "flex flex-col md:flex-row md:flex-wrap md:items-center justify-between gap-3 bg-slate-900/40 backdrop-blur-sm border border-slate-800/70 p-3 rounded-xl" }, React.createElement("div", { className: "flex items-center gap-2 w-full md:w-auto" }, React.createElement("div", { className: "flex items-center gap-2 bg-slate-950/60 border border-slate-800 focus-within:border-indigo-500/80 focus-within:ring-1 focus-within:ring-indigo-500/40 rounded-lg px-3 h-9 flex-1 md:flex-initial md:w-80 min-w-0 transition-all" }, React.createElement("span", {
		className: "text-xs text-slate-400 shrink-0",
		"aria-hidden": "true"
	}, "🔍"), React.createElement("input", {
		type: "search",
		enterKeyHint: "search",
		"aria-label": "Search tasks",
		className: "bg-transparent border-0 text-xs text-slate-100 placeholder-slate-400 outline-none w-full",
		placeholder: "Search tasks, ID or PR...",
		value: searchQuery,
		onChange: (e) => setSearchQuery(e.target.value)
	}), searchQuery && React.createElement("button", {
		type: "button",
		"aria-label": "Clear search",
		onClick: () => setSearchQuery(""),
		className: "text-slate-400 hover:text-white px-2 py-1 text-xs cursor-pointer shrink-0"
	}, "✕")), React.createElement("button", {
		type: "button",
		"aria-expanded": mobileFiltersOpen,
		onClick: () => setMobileFiltersOpen((prev) => !prev),
		className: "md:hidden inline-flex items-center justify-center gap-1.5 px-3 h-9 rounded-lg text-xs font-semibold border transition-colors cursor-pointer shrink-0 " + (mobileFiltersOpen || activeFilterCount > 0 ? "bg-indigo-600/20 text-indigo-200 border-indigo-500/50" : "bg-slate-800/80 text-slate-200 border-slate-700/80")
	}, "Filters", activeFilterCount > 0 && React.createElement("span", { className: "px-2 py-0.5 rounded-full text-[10px] font-bold bg-indigo-600 text-white" }, activeFilterCount))), React.createElement("div", { className: (mobileFiltersOpen ? "flex" : "hidden md:flex") + " flex-wrap items-center gap-3 w-full md:w-auto md:flex-1 md:justify-end" }, React.createElement("div", { className: "flex items-center gap-2 flex-wrap" }, React.createElement("span", { className: "text-xs text-slate-400 mr-1" }, "Role:"), [
		{
			id: "all",
			label: "All"
		},
		{
			id: "zf-orchestrator",
			label: "Orchestrator"
		},
		{
			id: "zf-goldfish",
			label: "Goldfish"
		},
		{
			id: "zf-builder",
			label: "Builder"
		},
		{
			id: "zf-reviewer",
			label: "Reviewer"
		},
		{
			id: "human",
			label: "Human"
		},
		{
			id: "unassigned",
			label: "Unassigned"
		}
	].map((roleObj) => React.createElement("button", {
		key: roleObj.id,
		type: "button",
		className: (assigneeFilter === roleObj.id ? "bg-indigo-600 text-white border-indigo-500 shadow-xs" : "bg-slate-800/70 text-slate-300 border-slate-700/60 hover:text-white hover:bg-slate-800") + " px-3 py-2 md:py-1 min-h-[40px] md:min-h-0 rounded-md text-xs font-medium cursor-pointer transition-colors border text-center",
		onClick: () => setAssigneeFilter(roleObj.id)
	}, roleObj.label))), React.createElement("div", { className: "flex items-center gap-2 flex-wrap" }, React.createElement("span", { className: "text-xs text-slate-400 mr-1" }, "Prio:"), [
		"all",
		"P0",
		"P1",
		"P2",
		"P3"
	].map((prio) => React.createElement("button", {
		key: prio,
		type: "button",
		className: (priorityFilter === prio ? "bg-indigo-600 text-white border-indigo-500 shadow-xs" : "bg-slate-800/70 text-slate-300 border-slate-700/60 hover:text-white hover:bg-slate-800") + " px-3 py-2 md:py-1 min-h-[40px] md:min-h-0 rounded-md text-xs font-medium cursor-pointer transition-colors border text-center",
		onClick: () => setPriorityFilter(prio)
	}, prio))), React.createElement("div", { className: "flex items-center gap-2 flex-wrap" }, React.createElement("span", { className: "text-xs text-slate-400 mr-1" }, "PR:"), [{
		id: "all",
		label: "All"
	}, {
		id: "has_pr",
		label: "Has PR"
	}].map((item) => React.createElement("button", {
		key: item.id,
		type: "button",
		className: (prFilter === item.id ? "bg-purple-600 text-white border-purple-500 shadow-xs" : "bg-slate-800/70 text-slate-300 border-slate-700/60 hover:text-white hover:bg-slate-800") + " px-3 py-2 md:py-1 min-h-[40px] md:min-h-0 rounded-md text-xs font-medium cursor-pointer transition-colors border text-center inline-flex items-center gap-2",
		onClick: () => setPrFilter(item.id)
	}, item.id === "has_pr" && renderPrIcon("w-3 h-3 shrink-0"), item.label, item.id === "has_pr" && stats && stats.pr_count > 0 && React.createElement("span", { className: "px-2 py-0.5 rounded-full text-[10px] font-bold bg-purple-950/80 text-purple-200 border border-purple-800/60" }, stats.pr_count)))), React.createElement("div", { className: "flex items-center gap-3 flex-wrap" }, onSyncIssues && React.createElement("button", {
		type: "button",
		disabled: isSyncingIssues,
		onClick: () => onSyncIssues(),
		className: "px-3 py-2 md:py-1 min-h-[40px] md:min-h-0 rounded-md text-xs font-medium text-slate-200 hover:text-white bg-slate-800/80 hover:bg-slate-700/80 border border-slate-700/80 transition-all flex items-center gap-2 cursor-pointer disabled:opacity-50 shrink-0 shadow-xs",
		title: "Sync open GitHub issues requested for AI investigation into Triage"
	}, React.createElement("span", { className: isSyncingIssues ? "animate-spin inline-block text-xs" : "text-xs" }, isSyncingIssues ? "🔄" : "🐙"), isSyncingIssues ? "Syncing..." : "Sync GitHub Issues"), React.createElement("label", { className: "flex items-center gap-2 min-h-[40px] md:min-h-0 text-xs text-slate-300 hover:text-white cursor-pointer select-none" }, React.createElement("input", {
		type: "checkbox",
		className: "w-4 h-4 rounded border-slate-700 bg-slate-950 text-indigo-600 focus:ring-indigo-500 cursor-pointer",
		checked: autoRefresh,
		onChange: (e) => setAutoRefresh(e.target.checked)
	}), "Live 10s Poll"))));
}
//#endregion
//#region dashboard/src/components/SetupBanners.jsx
function SetupBanners(props) {
	const { selectedBoard, setupStatus, isTogglingDispatcher, handleStartDispatcher, isSyncingProfiles, handleSyncProfiles, precommitStatus, prestartStatus, openwikiStatus, ghIssuesStatus, isSettingUpPrecommit, handleTriggerPrecommitSetup, isSettingUpPrestart, handleTriggerPrestartSetup, isSettingUpOpenwiki, handleTriggerOpenwikiSetup, isSettingUpGhIssues, handleTriggerGhIssuesSetup, currentBoard = null, isTestingClone = false, handleCloneBoardRepo = null } = props;
	const [dismissedUpdateVersion, setDismissedUpdateVersion] = React.useState(null);
	const unclonedRepos = selectedBoard && selectedBoard !== "all" && currentBoard && Array.isArray(currentBoard.repositories) ? currentBoard.repositories.filter((r) => Boolean((r.git_url || "").trim()) && r.is_cloned === false) : [];
	const outdatedProfiles = setupStatus && setupStatus.profiles_ready && Array.isArray(setupStatus.outdated_profiles) ? setupStatus.outdated_profiles : [];
	const profilesMissingLlmAuth = setupStatus && setupStatus.profiles_ready && Array.isArray(setupStatus.profiles_missing_llm_auth) ? setupStatus.profiles_missing_llm_auth : [];
	const showMissingLlmAuthBanner = profilesMissingLlmAuth.length > 0;
	const showPluginUpdateBanner = Boolean(setupStatus && setupStatus.plugin_update_available && setupStatus.latest_plugin_version && dismissedUpdateVersion !== setupStatus.latest_plugin_version);
	const missingSetupSteps = [];
	if (setupStatus && !setupStatus.profiles_ready) missingSetupSteps.push({
		id: "profiles",
		label: "Initialize Zero Factory profiles",
		cmd: "hermes zerofactory setup"
	});
	if (setupStatus && !setupStatus.gh_authenticated) missingSetupSteps.push({
		id: "gh",
		label: "Authenticate GitHub CLI",
		cmd: "gh auth login"
	});
	if (setupStatus && !setupStatus.dispatcher_running) missingSetupSteps.push({
		id: "dispatcher",
		label: "Start the dispatcher",
		cmd: "hermes zerofactory start"
	});
	return React.createElement(React.Fragment, null, showPluginUpdateBanner && React.createElement("div", { className: "mb-3.5 px-4 py-2.5 rounded-xl border border-indigo-500/35 bg-indigo-950/25 backdrop-blur-md flex flex-wrap items-center justify-between gap-3 text-xs" }, React.createElement("div", { className: "flex items-center gap-2.5 text-indigo-200" }, React.createElement("span", { className: "text-base" }, "⬆️"), React.createElement("div", null, React.createElement("div", { className: "font-semibold text-slate-100 flex flex-wrap items-center gap-1.5" }, "Zero Factory Plugin Update Available", React.createElement("span", { className: "px-1.5 py-0.5 rounded-full text-[10px] font-mono bg-indigo-950/80 text-indigo-300 border border-indigo-700/60" }, "v" + (setupStatus.plugin_version || "?") + " → v" + setupStatus.latest_plugin_version)), React.createElement("div", { className: "text-slate-400 text-[11px]" }, "A newer version of Zero Factory is available. Update the plugin, then sync profiles if prompted."))), React.createElement("div", { className: "flex items-center gap-2" }, React.createElement("code", { className: "hidden sm:inline font-mono text-[11px] text-indigo-300 bg-slate-950/70 px-2 py-1 rounded border border-slate-800 select-all" }, "hermes plugins update zerofactory"), React.createElement("a", {
		href: getHermesHref("plugins"),
		onClick: (e) => navigateHermes(e, "plugins"),
		className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold text-xs bg-indigo-600 hover:bg-indigo-500 text-white shadow-sm transition-all duration-150 cursor-pointer no-underline"
	}, "🧩 Open Hermes Marketplace"), React.createElement("button", {
		type: "button",
		title: "Dismiss update notice for this session",
		onClick: () => setDismissedUpdateVersion(setupStatus.latest_plugin_version),
		className: "px-2 py-1 rounded-md text-[11px] text-slate-400 hover:text-slate-100 hover:bg-slate-800/70 transition-colors cursor-pointer"
	}, "✕"))), missingSetupSteps.length > 0 && React.createElement("div", { className: "mb-3.5 px-4 py-3 rounded-xl border border-indigo-500/30 bg-indigo-950/25 backdrop-blur-md text-xs" }, React.createElement("div", { className: "font-semibold text-slate-100 mb-1" }, "Zero Factory Setup Checklist"), React.createElement("div", { className: "text-slate-400 text-[11px] mb-2" }, "Run the following CLI commands to complete setup:"), React.createElement("div", { className: "flex flex-col gap-1.5" }, missingSetupSteps.map((step) => React.createElement("div", {
		key: step.cmd,
		className: "flex flex-wrap items-center justify-between gap-2 bg-slate-900/60 px-2.5 py-1.5 rounded-lg border border-slate-800/80"
	}, React.createElement("span", { className: "text-slate-300" }, step.label), React.createElement("div", { className: "flex items-center gap-2" }, React.createElement("code", { className: "font-mono text-[11px] text-indigo-300 select-all" }, step.cmd), step.id === "dispatcher" && handleStartDispatcher && React.createElement("button", {
		type: "button",
		onClick: handleStartDispatcher,
		disabled: Boolean(isTogglingDispatcher) || !setupStatus.profiles_ready,
		title: !setupStatus.profiles_ready ? "Run 'hermes zerofactory setup' first to initialize profiles" : "Start the background dispatcher loop in this dashboard server",
		className: "px-2.5 py-1 rounded-md text-[11px] font-semibold bg-emerald-600 hover:bg-emerald-500 text-white transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
	}, isTogglingDispatcher ? "Starting..." : "▶ Start Dispatcher")))))), outdatedProfiles.length > 0 && React.createElement("div", { className: "mb-3.5 px-4 py-2.5 rounded-xl border border-amber-500/35 bg-amber-950/25 backdrop-blur-md flex flex-wrap items-center justify-between gap-3 text-xs" }, React.createElement("div", { className: "flex items-center gap-2.5 text-amber-200" }, React.createElement("span", { className: "text-base" }, "⚠️"), React.createElement("div", null, React.createElement("div", { className: "font-semibold text-slate-100 flex flex-wrap items-center gap-1.5" }, "Agent Profiles Out of Sync", React.createElement("span", { className: "px-1.5 py-0.5 rounded-full text-[10px] font-mono bg-amber-950/80 text-amber-300 border border-amber-700/60" }, outdatedProfiles.join(", "))), React.createElement("div", { className: "text-slate-400 text-[11px]" }, "Installed SOUL.md prompts in ~/.hermes/profiles/ differ from the latest plugin templates. Sync refreshes SOUL.md and syncs non-secret root model/providers/reasoning settings (preserves profile plugins, MCP servers, toolsets, and .env)."))), React.createElement("div", { className: "flex items-center gap-2" }, React.createElement("code", { className: "hidden sm:inline font-mono text-[11px] text-amber-300/90 bg-slate-950/70 px-2 py-1 rounded border border-slate-800 select-all" }, "hermes zerofactory sync-profiles"), handleSyncProfiles && React.createElement("button", {
		type: "button",
		disabled: Boolean(isSyncingProfiles),
		onClick: handleSyncProfiles,
		className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold text-xs bg-amber-600 hover:bg-amber-500 text-white shadow-sm transition-all duration-150 cursor-pointer disabled:opacity-50"
	}, isSyncingProfiles ? "⏳ Syncing..." : "🔄 Sync Profiles"))), showMissingLlmAuthBanner && React.createElement("div", { className: "mb-3.5 px-4 py-2.5 rounded-xl border border-amber-500/35 bg-amber-950/25 backdrop-blur-md flex flex-wrap items-center justify-between gap-3 text-xs" }, React.createElement("div", { className: "flex items-center gap-2.5 text-amber-200" }, React.createElement("span", { className: "text-base" }, "🔑"), React.createElement("div", null, React.createElement("div", { className: "font-semibold text-slate-100 flex flex-wrap items-center gap-1.5" }, "Worker Profile LLM Credentials Needed", React.createElement("span", { className: "px-1.5 py-0.5 rounded-full text-[10px] font-mono bg-amber-950/80 text-amber-300 border border-amber-700/60" }, profilesMissingLlmAuth.length + " profile" + (profilesMissingLlmAuth.length === 1 ? "" : "s"))), React.createElement("div", { className: "text-slate-400 text-[11px]" }, "Workers cannot run until LLM credentials are configured in each profile's own scope (root secrets are never copied). Open each profile's Hermes LLM settings to configure its API key or provider login:"))), React.createElement("div", { className: "flex flex-wrap items-center gap-1.5" }, profilesMissingLlmAuth.map((role) => React.createElement("a", {
		key: role,
		href: getHermesHref("profile_llm", { profile: role }),
		onClick: (e) => navigateHermes(e, "profile_llm", { profile: role }),
		title: "Open Hermes Provider & API Key settings for " + role,
		className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg font-mono text-[11px] font-semibold bg-amber-600/90 hover:bg-amber-500 text-white shadow-sm transition-colors cursor-pointer no-underline"
	}, "⚙️ " + role)), React.createElement("a", {
		href: getHermesHref("profiles"),
		onClick: (e) => navigateHermes(e, "profiles"),
		title: "Open Hermes Profiles page",
		className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-medium bg-slate-800/80 hover:bg-slate-700 text-slate-200 border border-slate-700/80 transition-colors cursor-pointer no-underline"
	}, "👥 Profiles"))), unclonedRepos.length > 0 && React.createElement("div", { className: "mb-3.5 px-4 py-2.5 rounded-xl border border-rose-500/45 bg-rose-950/30 backdrop-blur-md flex flex-wrap items-center justify-between gap-3 text-xs" }, React.createElement("div", { className: "flex items-center gap-2.5 text-rose-200" }, React.createElement("span", { className: "text-base" }, "⚠️"), React.createElement("div", null, React.createElement("div", { className: "font-semibold text-slate-100 flex flex-wrap items-center gap-1.5" }, "Repository Not Cloned Locally", React.createElement("span", { className: "px-1.5 py-0.5 rounded-full text-[10px] font-mono bg-rose-950/90 text-rose-200 border border-rose-700/70" }, unclonedRepos.map((r) => r.repo_alias).join(", "))), React.createElement("div", { className: "text-slate-300 text-[11px]" }, "Tasks on this board cannot be dispatched from Todo to Running until the repository is cloned into ~/.zerofactory/workspaces/" + (currentBoard && currentBoard.slug ? currentBoard.slug : selectedBoard) + "/repos/."))), handleCloneBoardRepo && React.createElement("div", { className: "flex flex-wrap items-center gap-1.5" }, unclonedRepos.map((r) => React.createElement("button", {
		key: r.repo_alias,
		type: "button",
		disabled: Boolean(isTestingClone),
		onClick: () => handleCloneBoardRepo(r.git_url, currentBoard.slug, r.repo_alias),
		className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold text-xs bg-rose-600 hover:bg-rose-500 text-white shadow-sm transition-all duration-150 cursor-pointer disabled:opacity-50"
	}, isTestingClone ? "⏳ Cloning..." : unclonedRepos.length > 1 ? "⬇️ Clone " + r.repo_alias : "⬇️ Clone Now")))), Boolean(selectedBoard && selectedBoard !== "all" && precommitStatus && !precommitStatus.has_precommit) && React.createElement("div", { className: "mb-3.5 px-4 py-2.5 rounded-xl border border-amber-500/30 bg-amber-950/20 backdrop-blur-md flex flex-wrap items-center justify-between gap-3 text-xs" }, React.createElement("div", { className: "flex items-center gap-2.5 text-amber-200" }, React.createElement("span", { className: "text-base" }, precommitStatus.pending_task_id ? "⚡" : "⚠️"), React.createElement("div", null, React.createElement("div", { className: "font-semibold text-slate-100" }, precommitStatus.pending_task_id ? "Precommit Setup Task in Progress" : "Precommit Verification Not Configured"), React.createElement("div", { className: "text-slate-400 text-[11px]" }, precommitStatus.pending_task_id ? "Task " + precommitStatus.pending_task_id + " (" + precommitStatus.pending_task_status + ") is generating .zerofactory/precommit.sh" : "This board lacks .zerofactory/precommit.sh. Set up standard automated test, build, and format verification for commits."))), !precommitStatus.pending_task_id && React.createElement("button", {
		type: "button",
		className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold text-xs bg-indigo-600 hover:bg-indigo-500 text-white shadow-sm transition-all duration-150 cursor-pointer disabled:opacity-50",
		disabled: isSettingUpPrecommit,
		onClick: () => handleTriggerPrecommitSetup(selectedBoard)
	}, isSettingUpPrecommit ? "Initiating Setup..." : "⚡ Setup Repo for Zero Factory")), Boolean(selectedBoard && selectedBoard !== "all" && prestartStatus && !prestartStatus.has_prestart) && React.createElement("div", { className: "mb-3.5 px-4 py-2.5 rounded-xl border border-emerald-500/30 bg-emerald-950/20 backdrop-blur-md flex flex-wrap items-center justify-between gap-3 text-xs" }, React.createElement("div", { className: "flex items-center gap-2.5 text-emerald-200" }, React.createElement("span", { className: "text-base" }, prestartStatus.pending_task_id ? "⏳" : "🚀"), React.createElement("div", null, React.createElement("div", { className: "font-semibold text-slate-100 flex items-center gap-1.5" }, prestartStatus.pending_task_id ? "Pre-Start Setup Task in Progress" : "Recommended: Worktree Pre-Start Script Not Configured", React.createElement("span", { className: "px-1.5 py-0.5 rounded-full text-[9px] font-bold bg-emerald-950/80 text-emerald-300 border border-emerald-800/60" }, "Worktree Bootstrap")), React.createElement("div", { className: "text-slate-400 text-[11px]" }, prestartStatus.pending_task_id ? "Task " + prestartStatus.pending_task_id + " (" + prestartStatus.pending_task_status + ") is generating .zerofactory/prestart.sh" : "Add .zerofactory/prestart.sh to hydrate dependencies, verify tooling, and inject worktree context before zf-builder and zf-reviewer start (0 LLM tokens)."))), !prestartStatus.pending_task_id && React.createElement("button", {
		type: "button",
		className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold text-xs bg-indigo-600 hover:bg-indigo-500 text-white shadow-sm transition-all duration-150 cursor-pointer disabled:opacity-50",
		disabled: isSettingUpPrestart,
		onClick: () => handleTriggerPrestartSetup(selectedBoard)
	}, isSettingUpPrestart ? "Initiating Setup..." : "🚀 Setup Prestart")), Boolean(selectedBoard && selectedBoard !== "all" && openwikiStatus && !openwikiStatus.has_openwiki) && React.createElement("div", { className: "mb-3.5 px-4 py-2.5 rounded-xl border border-sky-500/30 bg-sky-950/20 backdrop-blur-md flex flex-wrap items-center justify-between gap-3 text-xs" }, React.createElement("div", { className: "flex items-center gap-2.5 text-sky-200" }, React.createElement("span", { className: "text-base" }, openwikiStatus.pending_task_id ? "⏳" : "📖"), React.createElement("div", null, React.createElement("div", { className: "font-semibold text-slate-100 flex items-center gap-1.5" }, openwikiStatus.pending_task_id ? "OpenWiki Setup Task in Progress" : "Recommended: OpenWiki Architecture Docs Not Generated", React.createElement("span", { className: "px-1.5 py-0.5 rounded-full text-[9px] font-bold bg-sky-950/80 text-sky-300 border border-sky-800/60" }, "Context Optimization")), React.createElement("div", { className: "text-slate-400 text-[11px]" }, openwikiStatus.pending_task_id ? "Task " + openwikiStatus.pending_task_id + " (" + openwikiStatus.pending_task_status + ") is generating openwiki/ documentation." : "Generate a machine-readable architecture wiki (openwiki/) to cut exploratory agent tool calls and token bloat by 30–40%."))), !openwikiStatus.pending_task_id && React.createElement("button", {
		type: "button",
		className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold text-xs bg-indigo-600 hover:bg-indigo-500 text-white shadow-sm transition-all duration-150 cursor-pointer disabled:opacity-50",
		disabled: isSettingUpOpenwiki,
		onClick: () => handleTriggerOpenwikiSetup(selectedBoard)
	}, isSettingUpOpenwiki ? "Initiating Setup..." : "📖 Setup OpenWiki")), Boolean(selectedBoard && selectedBoard !== "all" && ghIssuesStatus && !ghIssuesStatus.has_gh_issues) && React.createElement("div", { className: "mb-3.5 px-4 py-2.5 rounded-xl border border-purple-500/30 bg-purple-950/20 backdrop-blur-md flex flex-wrap items-center justify-between gap-3 text-xs" }, React.createElement("div", { className: "flex items-center gap-2.5 text-purple-200" }, React.createElement("span", { className: "text-base" }, ghIssuesStatus.pending_task_id ? "⏳" : "🏷️"), React.createElement("div", null, React.createElement("div", { className: "font-semibold text-slate-100 flex items-center gap-1.5" }, ghIssuesStatus.pending_task_id ? "GitHub Issues Setup Task in Progress" : "Recommended: GitHub Issue Templates & AI Labels Not Configured", React.createElement("span", { className: "px-1.5 py-0.5 rounded-full text-[9px] font-bold bg-purple-950/80 text-purple-300 border border-purple-800/60" }, "AI Triage & Classification")), React.createElement("div", { className: "text-slate-400 text-[11px]" }, ghIssuesStatus.pending_task_id ? "Task " + ghIssuesStatus.pending_task_id + " (" + ghIssuesStatus.pending_task_status + ") is generating .github/ISSUE_TEMPLATE/ and triage labels." : "Set up standardized GitHub Issue templates (Bug Report, Feature Request) with 'zerofactory' human investigation labels."))), !ghIssuesStatus.pending_task_id && React.createElement("button", {
		type: "button",
		className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold text-xs bg-indigo-600 hover:bg-indigo-500 text-white shadow-sm transition-all duration-150 cursor-pointer disabled:opacity-50",
		disabled: isSettingUpGhIssues,
		onClick: () => handleTriggerGhIssuesSetup(selectedBoard)
	}, isSettingUpGhIssues ? "Initiating Setup..." : "🏷️ Setup GitHub Issues")));
}
//#endregion
//#region dashboard/src/components/TaskSourceBadge.jsx
function TaskSourceBadge({ metadata, variant = "card" }) {
	const source = resolveTaskSource(metadata);
	if (!source) return null;
	const isModal = variant === "modal";
	const baseClass = isModal ? "inline-flex items-center gap-1 font-mono text-xs font-semibold px-2 py-0.5 rounded border shadow-xs shrink-0 " + source.modalClass : "inline-flex items-center gap-1 font-mono text-[0.625rem] px-1.5 py-0.5 rounded border truncate max-w-[140px] shadow-xs " + source.cardClass;
	const content = source.icon + " " + source.label;
	if (source.url) {
		const hoverClass = isModal ? source.hoverModalClass : source.hoverCardClass;
		return React.createElement("a", {
			href: source.url,
			target: "_blank",
			rel: "noopener noreferrer",
			onClick: (e) => e.stopPropagation(),
			className: baseClass + (hoverClass ? " " + hoverClass : "") + " transition-colors duration-150 cursor-pointer",
			title: source.title + " — " + source.url,
			"data-task-source": source.key
		}, content);
	}
	return React.createElement("span", {
		className: baseClass,
		title: source.title,
		"data-task-source": source.key
	}, content);
}
//#endregion
//#region dashboard/src/components/KanbanBoard.jsx
function KanbanBoard(props) {
	const { tasksByColumn, doneArchiveDays = 7, dragOverCol, handleDragOver, handleDragLeave, handleDrop, handleDragStart, loadTaskDetails, selectedBoard, currentBoard, stoppingSessionId, handleStopTaskSession, handleAdvanceTask, handleTriageTask } = props;
	const [openLaneInfo, setOpenLaneInfo] = React.useState({});
	const [showArchivedDone, setShowArchivedDone] = React.useState(false);
	const [activeMobileCol, setActiveMobileCol] = React.useState(COLUMNS[0] && COLUMNS[0].id || "human");
	const toggleLaneInfo = (colId) => {
		setOpenLaneInfo((prev) => ({
			...prev,
			[colId]: !prev[colId]
		}));
	};
	return React.createElement("div", { className: "space-y-3 pb-4" }, React.createElement("div", {
		role: "tablist",
		"aria-label": "Kanban columns",
		className: "lg:hidden sticky top-0 z-20 grid grid-cols-4 gap-1 p-1 rounded-xl bg-slate-900/95 backdrop-blur-md border border-slate-800 shadow-lg"
	}, COLUMNS.map((col) => {
		const count = (tasksByColumn[col.id] || []).length;
		const isActive = activeMobileCol === col.id;
		return React.createElement("button", {
			key: "tab-" + col.id,
			type: "button",
			role: "tab",
			"aria-selected": isActive,
			onClick: () => setActiveMobileCol(col.id),
			className: "flex items-center justify-center gap-1 h-9 px-1.5 rounded-lg text-[11px] font-semibold transition-colors cursor-pointer min-w-0 " + (isActive ? "bg-indigo-600 text-white shadow-xs" : "bg-transparent text-slate-300 hover:text-white hover:bg-slate-800/70")
		}, React.createElement("span", {
			className: "w-1.5 h-1.5 rounded-full shrink-0",
			style: { backgroundColor: col.dotColor }
		}), React.createElement("span", { className: "whitespace-nowrap" }, col.title), React.createElement("span", { className: "text-[10px] font-mono tabular-nums px-1 py-0.5 rounded " + (isActive ? "bg-indigo-800/80 text-indigo-100" : "bg-slate-800 text-slate-300") }, count));
	})), React.createElement("div", { className: "grid grid-cols-1 lg:grid-cols-4 gap-4 items-start w-full" }, COLUMNS.map((col) => {
		const rawColTasks = tasksByColumn[col.id] || [];
		const archiveDaysNum = Math.max(0, parseInt(doneArchiveDays, 10) || 0);
		const archiveCutoff = archiveDaysNum > 0 ? Math.floor(Date.now() / 1e3) - archiveDaysNum * 86400 : 0;
		let colTasks = rawColTasks;
		let archivedDoneCount = 0;
		if (col.id === "done" && archiveDaysNum > 0) {
			const recentTasks = [];
			const archivedTasks = [];
			rawColTasks.forEach((t) => {
				const ts = Number(t.updated_at || t.created_at || 0);
				if (ts > 0 && ts < archiveCutoff) archivedTasks.push(t);
				else recentTasks.push(t);
			});
			archivedDoneCount = archivedTasks.length;
			colTasks = showArchivedDone ? recentTasks.concat(archivedTasks) : recentTasks;
		}
		const isOver = dragOverCol === col.id;
		const isInfoOpen = Boolean(openLaneInfo[col.id]);
		return React.createElement("div", {
			key: col.id,
			className: (activeMobileCol === col.id ? "flex " : "hidden lg:flex ") + "flex-col gap-3 bg-slate-900/50 backdrop-blur-md border rounded-xl p-3 lg:min-h-[520px] transition-all duration-150 " + (isOver ? "border-indigo-500 bg-indigo-950/20 ring-2 ring-indigo-500/30" : "border-slate-800/80"),
			onDragOver: (e) => handleDragOver(e, col.id),
			onDragLeave: handleDragLeave,
			onDrop: (e) => handleDrop(e, col.id)
		}, React.createElement("div", { className: "flex items-center justify-between px-1 py-1 select-none" }, React.createElement("div", { className: "flex items-center gap-2 min-w-0" }, React.createElement("div", {
			className: "w-2.5 h-2.5 rounded-full shrink-0 shadow-xs",
			style: {
				backgroundColor: col.dotColor,
				boxShadow: "0 0 6px " + col.dotColor + "88"
			}
		}), React.createElement("h3", { className: "text-xs font-semibold uppercase tracking-wider text-slate-300 truncate m-0" }, col.title), React.createElement("button", {
			type: "button",
			"aria-label": `Toggle ${col.title} lane information`,
			"aria-expanded": isInfoOpen,
			title: isInfoOpen ? `Hide ${col.title} lane info` : `Show ${col.title} lane info`,
			onClick: () => toggleLaneInfo(col.id),
			className: "inline-flex items-center justify-center w-5 h-5 rounded-full text-[10px] font-serif italic font-bold leading-none border transition-colors cursor-pointer shrink-0 " + (isInfoOpen ? "bg-indigo-500/25 text-indigo-200 border-indigo-400/60" : "bg-slate-800/80 text-slate-300 border-slate-700/70 hover:text-white hover:border-slate-500")
		}, "i")), React.createElement("span", { className: "text-[0.6875rem] font-bold px-2 py-0.5 rounded-full bg-slate-800 border border-slate-700/60 text-slate-300 font-mono tabular-nums" }, colTasks.length)), isInfoOpen && React.createElement("div", {
			role: "region",
			"aria-label": `${col.title} lane information`,
			className: "rounded-lg border border-slate-700/70 bg-slate-950/75 p-2.5 text-xs space-y-2 shadow-inner"
		}, col.role && React.createElement("div", { className: "text-[10px] font-semibold uppercase tracking-wider text-slate-300" }, col.role), React.createElement("p", { className: "text-[11px] text-slate-400 leading-relaxed m-0" }, col.desc), col.stages && col.stages.length > 0 && React.createElement("div", { className: "flex flex-wrap gap-1 pt-1 border-t border-slate-800/80" }, col.stages.map((stageKey) => {
			const stg = STAGE_META[stageKey];
			if (!stg) return null;
			return React.createElement("span", {
				key: stageKey,
				className: "inline-flex items-center gap-1 text-[10px] font-medium px-1.5 py-0.5 rounded border " + stg.badgeClass
			}, stg.icon + " " + stg.label);
		}))), React.createElement("div", { className: "flex flex-col gap-2.5 flex-1 min-h-[120px]" }, colTasks.length === 0 ? React.createElement("div", { className: "flex flex-col items-center justify-center p-6 text-center text-xs text-slate-500 border border-dashed border-slate-800/80 rounded-lg bg-slate-900/20 my-auto select-none" }, "No " + col.title + " tasks", React.createElement("br", null), React.createElement("span", { className: "text-[0.6875rem] opacity-60 mt-1" }, "Drop tasks here")) : colTasks.map((t) => {
			const isRunning = t.status === "running";
			const prioClass = t.priority === "P0" ? "bg-rose-500/15 text-rose-300 border-rose-500/30" : t.priority === "P1" ? "bg-amber-500/15 text-amber-300 border-amber-500/30" : t.priority === "P3" ? "bg-slate-700/40 text-slate-400 border-slate-600/30" : "bg-sky-500/15 text-sky-300 border-sky-500/30";
			const roleMeta = AGENT_META[t.assignee];
			const roleClass = roleMeta ? roleMeta.badgeClass : "bg-slate-700/30 text-slate-400 border-slate-700/40";
			return React.createElement("div", {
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
			}, React.createElement("div", { className: "flex items-center justify-between gap-2" }, React.createElement("span", { className: "font-mono text-[0.6875rem] font-semibold text-slate-400 tracking-wider" }, t.id), React.createElement("div", { className: "flex items-center gap-1.5 flex-wrap" }, React.createElement("span", { className: "text-[0.625rem] font-bold uppercase tracking-wider px-1.5 py-0.5 rounded border " + prioClass }, t.priority || "P2"), React.createElement("span", { className: "text-[0.625rem] font-medium capitalize px-1.5 py-0.5 rounded border " + roleClass }, t.assignee || "unassigned"))), React.createElement("h4", { className: "text-[13px] lg:text-xs font-semibold text-slate-100 leading-snug line-clamp-2 m-0 group-hover:text-white" }, t.title), React.createElement("div", { className: "flex items-center gap-2 text-[0.6875rem] text-slate-400 flex-wrap" }, selectedBoard === "all" && t.board_slug && React.createElement("span", { className: "inline-flex items-center gap-1 text-sky-400 font-mono text-[0.625rem] bg-sky-950/50 border border-sky-800/50 px-1.5 py-0.5 rounded truncate max-w-[130px]" }, "📋 " + t.board_slug), t.target_repos && t.target_repos.length > 1 ? React.createElement("span", {
				className: "inline-flex items-center gap-1 text-indigo-300 font-mono text-[0.625rem] bg-indigo-950/60 border border-indigo-800/60 px-1.5 py-0.5 rounded truncate max-w-[150px]",
				title: "Target Repos: " + t.target_repos.join(", ")
			}, "🔀 " + t.target_repos.length + " repos (" + t.target_repos.join(", ") + ")") : t.repo_alias && React.createElement("span", { className: "inline-flex items-center gap-1 text-teal-300 font-mono text-[0.625rem] bg-teal-950/60 border border-teal-800/60 px-1.5 py-0.5 rounded truncate max-w-[130px]" }, "📦 " + t.repo_alias), t.tenant && !t.repo_alias && React.createElement("span", { className: "inline-flex items-center gap-1 truncate max-w-[140px]" }, "📁 " + t.tenant), t.branch_name && React.createElement("span", { className: "inline-flex items-center gap-1 text-indigo-300 font-mono truncate max-w-[120px]" }, "🌿 " + t.branch_name), t.pr_url && React.createElement("a", {
				href: t.pr_url,
				target: "_blank",
				rel: "noopener noreferrer",
				onClick: (e) => e.stopPropagation(),
				className: "inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[0.625rem] font-mono font-semibold bg-purple-500/15 hover:bg-purple-500/30 text-purple-300 hover:text-purple-100 border border-purple-500/30 transition-all duration-150 truncate max-w-[140px] shadow-xs cursor-pointer",
				title: "Pull Request: " + t.pr_url
			}, renderPrIcon("w-2.5 h-2.5 shrink-0 text-purple-400"), formatPrLabel(t.pr_url)), t.blocking_parent_count > 0 && React.createElement("span", { className: "text-[0.625rem] font-medium px-1.5 py-0.5 rounded bg-amber-500/10 text-amber-300 border border-amber-500/20" }, "⏳ " + t.blocking_parent_count + " blocker"), React.createElement(TaskSourceBadge, {
				metadata: t.metadata,
				variant: "card"
			}), (() => {
				const cleanTags = (Array.isArray(t.tags) ? t.tags : typeof t.tags === "string" ? t.tags.split(",") : []).map((x) => String(x).trim().toLowerCase());
				if (cleanTags.some((x) => x === "hitl" || x === "manual-review" || x === "tag:hitl" || x === "tag:manual-review")) return null;
				if (cleanTags.some((x) => x === "automerge" || x === "yolo" || x === "tag:automerge" || x === "tag:yolo")) return React.createElement("span", {
					className: "inline-flex items-center gap-1 text-amber-300 font-mono text-[0.625rem] bg-amber-950/60 border border-amber-800/60 px-1.5 py-0.5 rounded truncate max-w-[120px] shadow-xs",
					title: "Auto-Merge Active: Merges automatically once approved by reviewer"
				}, "⚡ Auto-merge");
				const meta = typeof t.metadata === "string" ? (() => {
					try {
						return JSON.parse(t.metadata);
					} catch (e) {
						return {};
					}
				})() : t.metadata || {};
				const issueLabels = (meta && meta.external_issue && meta.external_issue.labels || []).map((x) => String(x).trim().toLowerCase());
				if (issueLabels.some((x) => x === "hitl" || x === "manual-review")) return null;
				if (issueLabels.some((x) => x === "automerge" || x === "yolo")) return React.createElement("span", {
					className: "inline-flex items-center gap-1 text-amber-300 font-mono text-[0.625rem] bg-amber-950/60 border border-amber-800/60 px-1.5 py-0.5 rounded truncate max-w-[120px] shadow-xs",
					title: "Auto-Merge Active: Merges automatically once approved by reviewer"
				}, "⚡ Auto-merge");
				if (currentBoard && currentBoard.automerge) return React.createElement("span", {
					className: "inline-flex items-center gap-1 text-amber-300 font-mono text-[0.625rem] bg-amber-950/60 border border-amber-800/60 px-1.5 py-0.5 rounded truncate max-w-[120px] shadow-xs",
					title: "Auto-Merge Active: Merges automatically once approved by reviewer"
				}, "⚡ Auto-merge");
				return null;
			})()), (t.status === "running" || t.session_progress && (t.session_progress.has_session || t.session_progress.sessions && t.session_progress.sessions.length > 0)) && (() => {
				const tSessions = t.session_progress && t.session_progress.sessions || [];
				const isRunning = t.status === "running";
				const ongoingSess = isRunning ? tSessions.find((s) => s.status === "ongoing" || s.is_active) || t.session_progress : null;
				const activeMeta = AGENT_META[t.assignee || ongoingSess && ongoingSess.agent || "zf-builder"] || AGENT_META["zf-builder"];
				const agentIcon = activeMeta.icon;
				const agentLabel = activeMeta.runningLabel;
				if (isRunning) return React.createElement("div", { className: "flex items-center justify-between gap-1.5 p-1.5 rounded-md border text-xs " + activeMeta.runningClass }, React.createElement("div", { className: "flex items-center gap-1.5 min-w-0" }, React.createElement("span", { className: "w-2 h-2 rounded-full shrink-0 " + (t.session_progress && t.session_progress.is_alive ? activeMeta.dotClass + " zfk-pulse-active" : "bg-slate-500") }), React.createElement("span", { className: "text-[0.6875rem] truncate font-medium" }, agentIcon + " " + agentLabel + (t.session_progress && t.session_progress.turn_count ? " • " + t.session_progress.turn_count + " turns" : "") + (t.session_progress && t.session_progress.last_action ? " • " + t.session_progress.last_action : ""))), React.createElement("div", { className: "flex items-center gap-1 shrink-0" }, tSessions.length > 1 && React.createElement("span", { className: "text-[0.625rem] font-mono px-1.5 py-0.5 rounded bg-slate-800/80 text-slate-300 border border-slate-700/60" }, tSessions.length + " sess"), React.createElement("button", {
					type: "button",
					"aria-label": "Stop running AI session",
					disabled: stoppingSessionId === (ongoingSess && ongoingSess.session_id || t.id),
					className: "p-0.5 px-1.5 rounded text-[10px] font-semibold bg-rose-950/70 hover:bg-rose-900 text-rose-300 border border-rose-800/70 hover:border-rose-800/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-500 transition-colors cursor-pointer shadow-xs disabled:opacity-50",
					title: "Stop running AI session",
					onClick: (e) => {
						e.stopPropagation();
						handleStopTaskSession(t.id, ongoingSess && ongoingSess.session_id);
					}
				}, stoppingSessionId === (ongoingSess && ongoingSess.session_id || t.id) ? "..." : "⏹")));
				if (tSessions.length > 0) {
					const iconsStr = Array.from(new Set(tSessions.map((s) => s.agent || t.assignee))).map((a) => AGENT_META[a] && AGENT_META[a].icon || "🤖").join(" ");
					return React.createElement("div", { className: "flex items-center justify-between gap-1.5 p-1.5 rounded-md border border-slate-800/80 bg-slate-900/50 text-slate-400 text-xs" }, React.createElement("span", { className: "text-[0.6875rem] truncate font-medium flex items-center gap-1 text-slate-300" }, React.createElement("span", { className: "w-1.5 h-1.5 rounded-full bg-slate-500 shrink-0" }), tSessions.length + " AI session" + (tSessions.length > 1 ? "s" : "") + ": " + iconsStr), t.session_progress && t.session_progress.turn_count ? React.createElement("span", { className: "text-[0.625rem] text-slate-500 font-mono shrink-0" }, t.session_progress.turn_count + "t") : null);
				}
				return null;
			})(), t.status !== "running" && t.status !== "done" && (() => {
				const stg = t.stage ? STAGE_META[t.stage] : null;
				const parsedMeta = typeof t.metadata === "string" ? (() => {
					try {
						return JSON.parse(t.metadata);
					} catch (_) {
						return {};
					}
				})() : t.metadata || {};
				const isMultiRepoTriage = t.status === "triage" && t.target_repos && t.target_repos.length > 1;
				if (!stg && !isMultiRepoTriage) return null;
				let badgeClass = stg ? stg.badgeClass : "bg-indigo-500/15 border-indigo-500/30 text-indigo-300";
				let dotClass = stg ? stg.dotClass : "bg-indigo-400";
				let labelText = stg ? stg.icon + " " + stg.label : "🔀 Multi-Repo Triage • Ready to Split";
				if (t.stage === "spec_approval" && parsedMeta?.goldfish_audit?.has_blockers) {
					badgeClass = "bg-rose-500/15 border-rose-500/40 text-rose-200";
					dotClass = "bg-amber-400 zfk-pulse-active";
					labelText = "⚠️ Spec Approval • Blocker";
				} else if (t.stage === "triage" && isMultiRepoTriage) labelText = "🔀 Multi-Repo Triage • Ready to Split";
				else if (t.stage === "blocked" && Number(parsedMeta?.conflict_retries || 0) > 0) {
					badgeClass = "bg-amber-500/15 border-amber-500/30 text-amber-300";
					dotClass = "bg-amber-400";
					labelText = "🟠 Merge Conflict";
				} else if (t.stage === "blocked" && t.blocking_parent_count > 0) {
					badgeClass = "bg-slate-800 border-slate-700 text-slate-300";
					dotClass = "bg-slate-400";
					labelText = "⏳ Blocked by Parent Task";
				}
				return React.createElement("div", { className: "flex items-center gap-2 p-1.5 rounded-md border text-xs " + badgeClass }, React.createElement("span", { className: "w-2 h-2 rounded-full shrink-0 " + dotClass }), React.createElement("span", { className: "text-[0.6875rem] truncate font-medium" }, labelText));
			})(), t.stage === "triage" && React.createElement("div", { className: "flex flex-col gap-1 pt-1 border-t border-slate-700/40" }, React.createElement("div", { className: "flex items-center gap-1" }, React.createElement("button", {
				type: "button",
				onClick: (e) => handleTriageTask && handleTriageTask(t.id, "grill", e),
				className: "flex-1 h-8 lg:h-7 px-2 rounded text-[11px] lg:text-[10px] font-semibold text-indigo-200 hover:text-white bg-indigo-950/60 hover:bg-indigo-900 border border-indigo-500/30 transition-all flex items-center justify-center gap-1 cursor-pointer truncate shadow-2xs",
				title: "Grill Me: fast 1-turn clarification & trade-offs interview"
			}, React.createElement("span", null, "🧭"), React.createElement("span", null, "Grill")), React.createElement("button", {
				type: "button",
				onClick: (e) => handleTriageTask && handleTriageTask(t.id, "egm", e),
				className: "flex-1 h-8 lg:h-7 px-2 rounded text-[11px] lg:text-[10px] font-semibold text-purple-200 hover:text-white bg-purple-950/60 hover:bg-purple-900 border border-purple-500/30 transition-all flex items-center justify-center gap-1 cursor-pointer truncate shadow-2xs",
				title: "Run EGM Spec: 2-stage spec drafting and adversarial audit"
			}, React.createElement("span", null, "🐘"), React.createElement("span", null, "EGM"))), React.createElement("button", {
				type: "button",
				onClick: (e) => handleTriageTask && handleTriageTask(t.id, "auto_egm", e),
				className: "w-full h-8 lg:h-7 px-2 rounded text-[11px] lg:text-[10px] font-semibold text-amber-200 hover:text-white bg-amber-950/50 hover:bg-amber-900/70 border border-amber-500/30 transition-all flex items-center justify-center gap-1 cursor-pointer truncate shadow-2xs",
				title: "Auto EGM: no interview; drafts & audits spec and parks for human approval"
			}, React.createElement("span", null, "⚡"), React.createElement("span", null, "Auto EGM"))), React.createElement("div", { className: "flex items-center justify-between pt-1 border-t border-slate-700/40 text-[0.6875rem] text-slate-400" }, React.createElement("span", { className: "text-[0.6875rem] text-slate-500" }, timeAgo(t.updated_at || t.created_at)), React.createElement("div", { className: "flex items-center gap-1.5" }, t.comment_count > 0 && React.createElement("span", {
				className: "inline-flex items-center px-1.5 py-0.5 rounded text-[0.6875rem] bg-slate-700/50 text-slate-300 hover:text-white cursor-pointer",
				title: t.comment_count + " comments"
			}, "💬 " + t.comment_count), t.status !== "done" && React.createElement("button", {
				type: "button",
				"aria-label": `Advance task ${t.id} to next column`,
				className: "inline-flex items-center justify-center w-8 h-8 rounded-md bg-slate-700/60 hover:bg-indigo-600 text-slate-200 hover:text-white transition-colors cursor-pointer text-xs leading-none font-bold",
				onClick: (e) => handleAdvanceTask(t, e),
				title: "Move to next column"
			}, "→"))));
		}), col.id === "done" && archivedDoneCount > 0 && React.createElement("button", {
			type: "button",
			onClick: () => setShowArchivedDone((prev) => !prev),
			className: "w-full mt-1 px-2.5 py-1.5 rounded-lg text-[11px] font-medium text-slate-400 hover:text-slate-200 bg-slate-900/60 hover:bg-slate-800/80 border border-dashed border-slate-700/70 transition-colors cursor-pointer flex items-center justify-center gap-1.5"
		}, showArchivedDone ? `📦 Hide ${archivedDoneCount} archived (>${archiveDaysNum}d)` : `📦 Show ${archivedDoneCount} archived (>${archiveDaysNum}d)`)));
	})));
}
//#endregion
//#region dashboard/src/components/EmptyBoardState.jsx
function EmptyBoardState({ onNewBoard, onInstructions }) {
	return React.createElement("div", { className: "flex flex-col items-center justify-center py-20 px-6 text-center bg-slate-900/40 backdrop-blur-sm border border-slate-800/80 rounded-2xl max-w-2xl mx-auto my-8 space-y-6 shadow-2xl" }, React.createElement("div", { className: "w-20 h-20 rounded-2xl bg-gradient-to-br from-indigo-500/20 to-purple-500/20 border border-indigo-500/30 flex items-center justify-center text-4xl shadow-inner shadow-indigo-500/10" }, "📋"), React.createElement("div", { className: "space-y-2 max-w-lg" }, React.createElement("h2", { className: "text-xl font-bold text-white tracking-tight" }, "No Kanban Boards Configured"), React.createElement("p", { className: "text-xs text-slate-400 leading-relaxed" }, "Zero Factory requires at least one project board to organize tasks, track GitHub Pull Requests, and orchestrate autonomous AI agents. Please create a board to get started.")), React.createElement("div", { className: "flex flex-wrap items-center justify-center gap-3 pt-2" }, React.createElement("button", {
		type: "button",
		className: "inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-lg shadow-indigo-600/30 transition-all duration-150 cursor-pointer",
		onClick: onNewBoard
	}, "✨ Create First Board"), React.createElement("button", {
		type: "button",
		className: "inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition-all duration-150 cursor-pointer",
		onClick: onInstructions
	}, "📖 Read Instructions & Architecture")));
}
//#endregion
//#region dashboard/src/components/Toast.jsx
function Toast({ toast }) {
	if (!toast) return null;
	return React.createElement("div", {
		role: toast.type === "error" ? "alert" : "status",
		"aria-live": toast.type === "error" ? "assertive" : "polite",
		style: {
			zIndex: 999999,
			top: "max(1rem, env(safe-area-inset-top, 0px))"
		},
		className: "fixed left-4 right-4 lg:left-auto lg:right-6 px-4 py-3 rounded-xl font-semibold text-sm shadow-2xl flex items-center gap-2 transition-all duration-200 border pointer-events-auto " + (toast.type === "error" ? "bg-rose-950/95 text-rose-200 border-rose-700 shadow-rose-950/80" : toast.type === "success" ? "bg-emerald-950/95 text-emerald-200 border-emerald-700 shadow-emerald-950/80" : "bg-indigo-950/95 text-indigo-200 border-indigo-700 shadow-indigo-950/80")
	}, toast.message);
}
//#endregion
//#region dashboard/src/components/Modal.jsx
/**
* Standard reusable Modal dialog for Zero Factory Dashboard.
* Enforces uniform responsive sizing, backdrop, mobile padding, and Escape-key listener.
* Uses the host SDK Dialog portal when available so overlays sit above the Hermes
* mobile menubar and sidebar stacking context.
*/
function Modal(props) {
	const { isOpen = true, onClose, title, subtitle, icon, iconBg, header, headerExtra, subHeader, footer, maxWidth = "max-w-4xl", children, className = "", bodyClassName = "p-4 sm:p-6 space-y-4 overflow-y-auto zfk-scrollbar zfk-scroll-contain flex-1", footerClassName = "flex flex-wrap items-center justify-end gap-2 sm:gap-3 px-4 sm:px-6 py-3 sm:py-4 border-t border-slate-800 bg-slate-900/50 shrink-0 zfk-safe-bottom-lg", onSubmit } = props;
	const { Dialog, DialogContent, DialogTitle } = SDK.components || {};
	const useHostDialog = Boolean(Dialog && DialogContent);
	useEffect(() => {
		if (!isOpen || useHostDialog) return;
		const prevOverflow = document.body.style.overflow;
		document.body.style.overflow = "hidden";
		const handleKeyDown = (e) => {
			if (e.key === "Escape" && onClose) onClose();
		};
		window.addEventListener("keydown", handleKeyDown);
		return () => {
			document.body.style.overflow = prevOverflow;
			window.removeEventListener("keydown", handleKeyDown);
		};
	}, [
		isOpen,
		onClose,
		useHostDialog
	]);
	if (!isOpen) return null;
	const headerNode = header !== void 0 ? header : title || onClose ? React.createElement("div", { className: "flex items-center justify-between gap-2 px-4 sm:px-6 py-3.5 sm:py-4 border-b border-slate-800 shrink-0 bg-slate-900/60" }, React.createElement("div", { className: "flex items-center gap-3 min-w-0 pr-2" }, icon && React.createElement("div", { className: `w-9 h-9 rounded-xl ${iconBg || "bg-gradient-to-br from-indigo-500 to-indigo-700"} flex items-center justify-center font-bold text-white shadow-md text-base shrink-0` }, icon), React.createElement("div", { className: "min-w-0" }, typeof title === "string" ? React.createElement("h2", { className: "text-sm sm:text-base font-bold text-white leading-snug line-clamp-2 m-0" }, title) : title, subtitle && React.createElement("p", { className: "text-xs text-slate-400 font-medium m-0 truncate" }, subtitle))), React.createElement("div", { className: "flex items-center gap-2 shrink-0" }, headerExtra, onClose && React.createElement("button", {
		type: "button",
		"aria-label": "Close dialog",
		className: "text-slate-300 hover:text-white p-1.5 rounded-lg hover:bg-slate-800 transition-colors text-base leading-none cursor-pointer w-9 h-9 sm:w-8 sm:h-8 flex items-center justify-center",
		onClick: onClose,
		title: "Close"
	}, "✕"))) : null;
	const innerContent = React.createElement(React.Fragment, null, headerNode, subHeader, React.createElement("div", { className: bodyClassName }, children), footer && React.createElement("div", { className: footerClassName }, footer));
	if (useHostDialog) return React.createElement(Dialog, {
		open: isOpen,
		onOpenChange: (open) => {
			if (!open && onClose) onClose();
		}
	}, React.createElement(DialogContent, {
		showCloseButton: false,
		"aria-describedby": void 0,
		onEscapeKeyDown: (e) => {
			if (!onClose) e.preventDefault();
		},
		onPointerDownOutside: (e) => {
			if (!onClose) e.preventDefault();
		},
		className: "zerofactory-root translate-x-0 translate-y-0",
		style: {
			position: "fixed",
			inset: 0,
			top: 0,
			left: 0,
			right: 0,
			bottom: 0,
			transform: "none",
			translate: "none",
			scale: "none",
			width: "100vw",
			height: "100dvh",
			maxWidth: "none",
			maxHeight: "none",
			display: "flex",
			alignItems: "center",
			justifyContent: "center",
			padding: "0.625rem",
			background: "transparent",
			border: "none",
			boxShadow: "none",
			zIndex: 100,
			pointerEvents: "none"
		}
	}, DialogTitle && React.createElement(DialogTitle, { className: "sr-only" }, typeof title === "string" ? title : "Dialog"), React.createElement(onSubmit ? "form" : "div", {
		onSubmit,
		style: { pointerEvents: "auto" },
		className: `bg-slate-900 border border-slate-800 rounded-2xl shadow-2xl w-full ${maxWidth} max-h-[92dvh] flex flex-col overflow-hidden text-slate-100 m-0 ${className}`,
		onClick: (e) => e.stopPropagation()
	}, innerContent)));
	return React.createElement("div", {
		className: "fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/75 backdrop-blur-xs p-0 sm:p-4 overflow-y-auto",
		onClick: () => onClose && onClose()
	}, React.createElement(onSubmit ? "form" : "div", {
		role: "dialog",
		"aria-modal": "true",
		"aria-label": typeof title === "string" ? title : "Dialog",
		onSubmit,
		className: `bg-slate-900 border border-slate-800 rounded-t-2xl sm:rounded-2xl shadow-2xl w-full ${maxWidth} max-h-[90dvh] sm:max-h-[92dvh] flex flex-col overflow-hidden text-slate-100 ${className}`,
		onClick: (e) => e.stopPropagation()
	}, innerContent));
}
//#endregion
//#region dashboard/src/components/ConfirmDialog.jsx
/**
* Lightweight in-app confirmation / prompt dialog replacing native window.confirm() and prompt().
*/
function ConfirmDialog({ dialog, onResolve }) {
	const [inputValue, setInputValue] = useState("");
	const inputRef = useRef(null);
	useEffect(() => {
		if (dialog) {
			setInputValue(dialog.defaultValue || "");
			if (dialog.mode === "prompt") setTimeout(() => inputRef.current && inputRef.current.focus(), 30);
		}
	}, [dialog]);
	if (!dialog) return null;
	const isPrompt = dialog.mode === "prompt";
	const isDanger = dialog.variant === "danger";
	const handleSubmit = (e) => {
		if (e && e.preventDefault) e.preventDefault();
		if (isPrompt) {
			if (!dialog.allowEmpty && !inputValue.trim()) return;
			onResolve(inputValue.trim());
		} else onResolve(true);
	};
	return React.createElement(Modal, {
		isOpen: Boolean(dialog),
		onClose: () => onResolve(isPrompt ? null : false),
		onSubmit: handleSubmit,
		title: dialog.title || (isPrompt ? "Provide Input" : "Confirm Action"),
		icon: dialog.icon || (isDanger ? "⚠️" : "💬"),
		iconBg: isDanger ? "bg-gradient-to-br from-rose-600 to-rose-800" : "bg-gradient-to-br from-indigo-500 to-indigo-700",
		maxWidth: "max-w-md",
		footer: React.createElement(React.Fragment, null, React.createElement("button", {
			type: "button",
			onClick: () => onResolve(isPrompt ? null : false),
			className: "px-3.5 py-1.5 rounded-lg text-xs font-medium text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 border border-slate-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 transition-colors cursor-pointer"
		}, dialog.cancelLabel || "Cancel"), React.createElement("button", {
			type: "submit",
			disabled: isPrompt && !dialog.allowEmpty && !inputValue.trim(),
			className: "px-4 py-1.5 rounded-lg text-xs font-semibold text-white transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 disabled:opacity-50 disabled:cursor-not-allowed " + (isDanger ? "bg-rose-600 hover:bg-rose-500 shadow-xs shadow-rose-600/30" : "bg-indigo-600 hover:bg-indigo-500 shadow-xs shadow-indigo-600/30")
		}, dialog.confirmLabel || (isDanger ? "Confirm" : "Submit")))
	}, dialog.message && React.createElement("p", { className: "text-xs text-slate-300 leading-relaxed whitespace-pre-line m-0" }, dialog.message), isPrompt && React.createElement("textarea", {
		ref: inputRef,
		rows: 3,
		value: inputValue,
		onChange: (e) => setInputValue(e.target.value),
		placeholder: dialog.placeholder || "Enter details...",
		className: "w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-xs text-slate-100 placeholder-slate-500 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors resize-y"
	}));
}
//#endregion
//#region dashboard/src/views/agents/SessionsTab.jsx
function SessionsTab(props) {
	const { selectedBoard, boardFilteredSessions = [], tasks = [], selectedAgent = "all", onSelectAgent = () => {}, sessionsStatusFilter = "all", setSessionsStatusFilter = () => {}, sessionsSearchQuery = "", setSessionsSearchQuery = () => {}, stoppingSessionId = null, handleStopTaskSession = () => {}, loadTaskDetails = () => {} } = props;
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
			if (!matchTitle && !matchId && !matchModel && !matchAgent && !matchCwd && !matchBoard) return false;
		}
		return true;
	});
	const totalCount = boardFilteredSessions.length;
	const finishedCount = boardFilteredSessions.filter((s) => s.status === "finished" && !s.is_active).length;
	const totalTurns = boardFilteredSessions.reduce((acc, s) => acc + (s.turn_count || 0), 0);
	const agentTabs = [
		{
			id: "all",
			label: "All Agents",
			count: totalCount
		},
		{
			id: "zf-orchestrator",
			label: "🧭 Orchestrator",
			count: boardFilteredSessions.filter((s) => s.agent === "zf-orchestrator").length
		},
		{
			id: "zf-goldfish",
			label: "🐟 Goldfish",
			count: boardFilteredSessions.filter((s) => s.agent === "zf-goldfish").length
		},
		{
			id: "zf-builder",
			label: "🔨 Builder",
			count: boardFilteredSessions.filter((s) => s.agent === "zf-builder").length
		},
		{
			id: "zf-reviewer",
			label: "🔍 Reviewer",
			count: boardFilteredSessions.filter((s) => s.agent === "zf-reviewer").length
		}
	];
	return React.createElement("div", { className: "space-y-4" }, React.createElement("div", { className: "grid grid-cols-3 gap-3" }, React.createElement("div", { className: "bg-slate-900/60 border border-slate-800/80 rounded-xl px-3.5 py-2.5 flex items-center gap-3" }, React.createElement("span", { className: "text-base shrink-0" }, "💬"), React.createElement("div", { className: "min-w-0 flex items-baseline gap-2 flex-wrap" }, React.createElement("span", { className: "text-lg font-bold text-white leading-none" }, totalCount), React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate" }, "Total Sessions"))), React.createElement("div", { className: "bg-slate-900/60 border border-slate-800/80 rounded-xl px-3.5 py-2.5 flex items-center gap-3" }, React.createElement("span", { className: "text-base shrink-0" }, "✅"), React.createElement("div", { className: "min-w-0 flex items-baseline gap-2 flex-wrap" }, React.createElement("span", { className: "text-lg font-bold text-white leading-none" }, finishedCount), React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate" }, "Completed"))), React.createElement("div", { className: "bg-slate-900/60 border border-slate-800/80 rounded-xl px-3.5 py-2.5 flex items-center gap-3" }, React.createElement("span", { className: "text-base shrink-0" }, "🔄"), React.createElement("div", { className: "min-w-0 flex items-baseline gap-2 flex-wrap" }, React.createElement("span", { className: "text-lg font-bold text-amber-300 leading-none" }, totalTurns), React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate" }, "Total Turns")))), React.createElement("div", { className: "flex flex-col md:flex-row md:items-center justify-between gap-3 bg-slate-900/40 p-3 rounded-xl border border-slate-800/80" }, React.createElement("div", { className: "flex items-center gap-1.5 overflow-x-auto pb-1 md:pb-0 zfk-scrollbar" }, agentTabs.map((tab) => React.createElement("button", {
		key: tab.id,
		type: "button",
		className: "px-3 py-1.5 rounded-lg text-xs font-medium transition-all cursor-pointer whitespace-nowrap flex items-center gap-1.5 " + (selectedAgent === tab.id ? "bg-indigo-600 text-white shadow-xs" : "bg-slate-800/60 hover:bg-slate-800 text-slate-400 hover:text-slate-200 border border-slate-700/60"),
		onClick: () => onSelectAgent(tab.id, { exact: true })
	}, tab.label, React.createElement("span", { className: "text-[0.625rem] px-1.5 py-0.5 rounded-full " + (selectedAgent === tab.id ? "bg-indigo-700 text-indigo-100" : "bg-slate-700 text-slate-400") }, tab.count)))), React.createElement("div", { className: "flex flex-col sm:flex-row sm:items-center gap-2 w-full md:w-auto min-w-0" }, React.createElement("select", {
		className: "bg-slate-800 border border-slate-700 rounded-lg px-2.5 h-9 text-xs text-slate-300 focus:outline-none focus:ring-1 focus:ring-indigo-500 cursor-pointer w-full sm:w-auto min-w-0",
		value: sessionsStatusFilter,
		onChange: (e) => setSessionsStatusFilter(e.target.value)
	}, React.createElement("option", { value: "all" }, "All Statuses"), React.createElement("option", { value: "ongoing" }, "🟢 Ongoing"), React.createElement("option", { value: "finished" }, "⚪ Finished")), React.createElement("input", {
		type: "search",
		enterKeyHint: "search",
		placeholder: "Search sessions, models, tasks...",
		className: "bg-slate-800 border border-slate-700 rounded-lg px-3 h-9 text-xs text-slate-200 placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-indigo-500 w-full sm:w-56 min-w-0",
		value: sessionsSearchQuery,
		onChange: (e) => setSessionsSearchQuery(e.target.value)
	}))), effectiveSessions.length === 0 ? React.createElement("div", { className: "bg-slate-900/30 border border-dashed border-slate-800 rounded-2xl p-12 text-center" }, React.createElement("div", { className: "w-12 h-12 rounded-full bg-slate-800/80 flex items-center justify-center text-2xl mx-auto mb-3 text-slate-500" }, "🤖"), React.createElement("h3", { className: "text-sm font-semibold text-slate-300" }, "No AI Sessions Found"), React.createElement("p", { className: "text-xs text-slate-500 mt-1 max-w-sm mx-auto" }, sessionsSearchQuery || selectedAgent !== "all" || sessionsStatusFilter !== "all" ? "No sessions match your filter criteria. Try resetting the filters." : selectedBoard && selectedBoard !== "all" ? "No AI agent sessions recorded yet for board '" + selectedBoard + "'. Sessions will appear as tasks run on this board." : "AI agent sessions will appear here as Orchestrator, Goldfish, Builder, and Reviewer execute tasks.")) : React.createElement("div", { className: "grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4" }, effectiveSessions.map((s) => {
		const isOngoing = s.status === "ongoing" || s.is_active;
		const agentMeta = AGENT_META[s.agent || "zf-builder"] || AGENT_META["zf-builder"];
		const lastUpdateTs = s.last_activity_at || s.ended_at || s.started_at;
		const lastUpdateStr = lastUpdateTs ? timeAgo(lastUpdateTs) : null;
		const lastUpdateFull = lastUpdateTs ? (/* @__PURE__ */ new Date(lastUpdateTs * 1e3)).toLocaleString() : null;
		let matchedTaskId = s.task_id || null;
		let matchedBoardSlug = s.board_slug || null;
		if (!matchedTaskId) {
			const cwdOrTitle = (s.cwd || "") + " " + (s.title || "");
			const taskMatch = cwdOrTitle.match(/zf-[a-z0-9_-]+/i) || cwdOrTitle.match(/task-[a-z0-9_-]+/i);
			if (taskMatch) matchedTaskId = taskMatch[0];
		}
		if (!matchedBoardSlug && matchedTaskId) {
			const matchedTask = tasks.find((t) => t.id && t.id.toLowerCase() === matchedTaskId.toLowerCase());
			if (matchedTask && matchedTask.board_slug) matchedBoardSlug = matchedTask.board_slug;
		}
		const chatUrl = (typeof window !== "undefined" && window.__HERMES_BASE_PATH__ ? "/" + String(window.__HERMES_BASE_PATH__).replace(/^\/|\/$/g, "") : "") + "/chat?resume=" + encodeURIComponent(s.session_id) + (s.agent ? "&profile=" + encodeURIComponent(s.agent) : "");
		return React.createElement("div", {
			key: s.session_id,
			className: "bg-slate-900/70 backdrop-blur-md border border-slate-800/90 hover:border-slate-700/80 rounded-xl p-4 transition-all duration-150 shadow-sm space-y-3 flex flex-col justify-between"
		}, React.createElement("div", { className: "space-y-2.5" }, React.createElement("div", { className: "flex items-center justify-between gap-2" }, React.createElement("div", { className: "flex items-center gap-2" }, React.createElement("span", { className: "inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md text-xs font-semibold border " + agentMeta.badgeClass }, agentMeta.icon + " " + (s.agent_label || agentMeta.label)), React.createElement("span", { className: "inline-flex items-center gap-1 text-[11px] font-medium " + (isOngoing ? "text-emerald-400" : "text-slate-400") }, React.createElement("span", { className: "w-2 h-2 rounded-full " + (isOngoing ? "bg-emerald-400 zfk-pulse-active" : "bg-slate-500") }), isOngoing ? "Ongoing" : "Finished"), isOngoing && React.createElement("button", {
			type: "button",
			disabled: stoppingSessionId === (s.session_id || matchedTaskId),
			className: "inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-semibold bg-rose-950/70 hover:bg-rose-900 text-rose-300 border border-rose-800/80 transition-colors shadow-xs cursor-pointer disabled:opacity-50",
			title: "Kill / Stop running AI session",
			onClick: (e) => {
				e.stopPropagation();
				handleStopTaskSession(matchedTaskId, s.session_id);
			}
		}, React.createElement("span", { className: "text-[9px]" }, "⏹"), React.createElement("span", null, stoppingSessionId === (s.session_id || matchedTaskId) ? "Stopping..." : "Stop"))), React.createElement("div", {
			className: "flex flex-col shrink-0",
			style: {
				alignItems: "flex-end",
				textAlign: "right"
			}
		}, lastUpdateStr ? React.createElement("span", {
			className: "text-[11px] text-slate-300 font-mono flex items-center gap-1",
			title: lastUpdateFull ? "Last updated: " + lastUpdateFull : void 0
		}, React.createElement("span", { className: "text-slate-500 text-[10px]" }, "Updated"), lastUpdateStr) : React.createElement("span", { className: "text-[11px] text-slate-400 font-mono" }, "No activity"), s.duration_seconds != null && s.duration_seconds > 0 ? React.createElement("span", { className: "text-[10px] text-slate-500 font-mono" }, `${Math.floor(s.duration_seconds / 60)}m ${s.duration_seconds % 60}s duration`) : null)), React.createElement("div", { className: "space-y-1" }, React.createElement("div", {
			className: "text-xs font-semibold text-white line-clamp-1",
			title: s.title
		}, s.title || "Autonomous Agent Execution"), React.createElement("div", { className: "flex flex-wrap items-center gap-2 pt-0.5" }, matchedTaskId && React.createElement("button", {
			type: "button",
			className: "inline-flex items-center gap-1 text-[11px] font-mono text-indigo-400 hover:text-indigo-300 hover:underline cursor-pointer",
			onClick: () => loadTaskDetails(matchedTaskId)
		}, "📋 Task " + matchedTaskId + " ↗"), selectedBoard === "all" && matchedBoardSlug && React.createElement("span", {
			className: "inline-flex items-center gap-1 text-sky-400 font-mono text-[10px] bg-sky-950/50 border border-sky-800/50 px-1.5 py-0.5 rounded truncate max-w-[150px]",
			title: "Board: " + matchedBoardSlug
		}, "🏷️ " + matchedBoardSlug))), React.createElement("div", { className: "grid grid-cols-3 gap-2 bg-slate-950/60 p-2 rounded-lg border border-slate-800/80 text-center" }, React.createElement("div", null, React.createElement("span", { className: "text-[10px] text-slate-500 uppercase tracking-wider block" }, "Turns"), React.createElement("span", { className: "text-xs font-bold text-slate-200" }, s.turn_count || 0)), React.createElement("div", null, React.createElement("span", { className: "text-[10px] text-slate-500 uppercase tracking-wider block" }, "Tool Calls"), React.createElement("span", { className: "text-xs font-bold text-indigo-300" }, s.tool_calls_count || 0)), React.createElement("div", null, React.createElement("span", { className: "text-[10px] text-slate-500 uppercase tracking-wider block" }, "Messages"), React.createElement("span", { className: "text-xs font-bold text-slate-200" }, s.message_count || 0))), s.last_action && React.createElement("div", {
			className: "text-[11px] text-slate-400 bg-slate-950/40 px-2.5 py-1.5 rounded-lg border border-slate-800/60 font-mono truncate",
			title: s.last_action
		}, "⚡ " + s.last_action)), React.createElement("div", { className: "pt-2 border-t border-slate-800/80 flex items-center justify-between gap-2" }, React.createElement("div", { className: "flex items-center gap-1.5 min-w-0" }, React.createElement("span", {
			className: "text-xs font-mono font-medium text-purple-300 truncate max-w-[160px]",
			title: "Session ID: " + s.session_id
		}, s.session_id), lastUpdateStr && React.createElement("span", {
			className: "text-[10px] text-slate-500 font-mono shrink-0 flex items-center gap-1",
			title: lastUpdateFull ? "Last updated: " + lastUpdateFull : void 0
		}, "• updated " + lastUpdateStr)), React.createElement("a", {
			href: chatUrl,
			target: "_blank",
			rel: "noreferrer",
			className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-medium bg-indigo-600/90 hover:bg-indigo-600 text-white transition-colors cursor-pointer shadow-xs shrink-0"
		}, "Open Chat ↗")));
	})));
}
//#endregion
//#region dashboard/src/views/agents/ActivityTab.jsx
function getActionBadge(action) {
	switch (action) {
		case "start": return {
			label: "Dispatched",
			icon: "🚀",
			bg: "bg-indigo-500/15 text-indigo-300 border-indigo-500/30"
		};
		case "worker_done": return {
			label: "Completed",
			icon: "✅",
			bg: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
		};
		case "worker_failed": return {
			label: "Worker Failed",
			icon: "❌",
			bg: "bg-rose-500/15 text-rose-300 border-rose-500/30"
		};
		case "worker_timeout": return {
			label: "Timeout",
			icon: "⏱️",
			bg: "bg-red-500/15 text-red-300 border-red-500/30"
		};
		case "worker_lost": return {
			label: "Worker Lost",
			icon: "⚠️",
			bg: "bg-amber-500/15 text-amber-300 border-amber-500/30"
		};
		case "pr_conflict": return {
			label: "Git Conflict",
			icon: "🛑",
			bg: "bg-amber-500/15 text-amber-300 border-amber-500/30"
		};
		case "conflict_fixing": return {
			label: "Fixing Conflict",
			icon: "🔧",
			bg: "bg-amber-500/15 text-amber-300 border-amber-500/30"
		};
		case "conflict_resolved": return {
			label: "Conflict Resolved",
			icon: "🛠️",
			bg: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
		};
		case "pr_conflict_failed": return {
			label: "Conflict Failed",
			icon: "💥",
			bg: "bg-rose-500/15 text-rose-300 border-rose-500/30"
		};
		case "conflict_unverifiable": return {
			label: "Conflict Unverifiable",
			icon: "⚠️",
			bg: "bg-rose-500/15 text-rose-300 border-rose-500/30"
		};
		case "pr_opened": return {
			label: "PR Opened",
			icon: "🔍",
			bg: "bg-blue-500/15 text-blue-300 border-blue-500/30"
		};
		case "approved": return {
			label: "PR Approved",
			icon: "👁️",
			bg: "bg-purple-500/15 text-purple-300 border-purple-500/30"
		};
		case "changes_requested": return {
			label: "Changes Req.",
			icon: "💬",
			bg: "bg-orange-500/15 text-orange-300 border-orange-500/30"
		};
		case "merged": return {
			label: "PR Merged",
			icon: "🎉",
			bg: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
		};
		case "promote": return {
			label: "Promoted Ready",
			icon: "⚡",
			bg: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30"
		};
		case "unblock": return {
			label: "Unblocked",
			icon: "🔓",
			bg: "bg-teal-500/15 text-teal-300 border-teal-500/30"
		};
		case "move": return {
			label: "Status Move",
			icon: "📦",
			bg: "bg-slate-500/15 text-slate-300 border-slate-500/30"
		};
		case "create": return {
			label: "Created",
			icon: "✨",
			bg: "bg-sky-500/15 text-sky-300 border-sky-500/30"
		};
		case "comment": return {
			label: "Comment",
			icon: "💬",
			bg: "bg-violet-500/15 text-violet-300 border-violet-500/30"
		};
		default: return {
			label: action || "Event",
			icon: "⚡",
			bg: "bg-slate-700/40 text-slate-300 border-slate-600/40"
		};
	}
}
function getActorBadge(actor) {
	const meta = AGENT_META[actor];
	if (meta) return {
		label: actor,
		icon: meta.icon,
		role: meta.role,
		color: meta.badgeClass
	};
	return {
		label: actor || "other",
		icon: "📦",
		role: "Other",
		color: "text-slate-400 bg-slate-700/30 border-slate-600/30"
	};
}
function ActivityTab(props) {
	const { selectedBoard, activitiesTotal = 0, activitiesLoading = false, activityActorFilter = "all", setActivityActorFilter = () => {}, activityActionFilter = "all", setActivityActionFilter = () => {}, activitySearchQuery = "", setActivitySearchQuery = () => {}, effectiveActivities = [], effectiveStats = {}, effectiveFilterOptions = {
		actors: [],
		actions: []
	}, activityPage = 0, setActivityPage = () => {}, activityLimit = 15, expandedActivityId = null, setExpandedActivityId = () => {}, loadTaskDetails = () => {} } = props;
	const hasActiveFilters = activityActorFilter !== "all" || activityActionFilter !== "all" || Boolean(activitySearchQuery.trim());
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
	return React.createElement("div", { className: "space-y-4" }, React.createElement("div", { className: "grid grid-cols-3 gap-3" }, React.createElement("div", { className: "bg-slate-900/60 border border-slate-800/80 rounded-xl px-3.5 py-2.5 flex items-center gap-3" }, React.createElement("span", { className: "text-base shrink-0" }, "📋"), React.createElement("div", { className: "min-w-0 flex items-baseline gap-2 flex-wrap" }, React.createElement("span", { className: "text-lg font-bold text-white leading-none" }, effectiveStats.total_activities ?? effectiveTotal ?? 0), React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate" }, "Total Events"))), React.createElement("div", { className: "bg-slate-900/60 border border-slate-800/80 rounded-xl px-3.5 py-2.5 flex items-center gap-3" }, React.createElement("span", { className: "text-base shrink-0" }, "🕒"), React.createElement("div", { className: "min-w-0 flex items-baseline gap-2 flex-wrap" }, React.createElement("span", { className: "text-lg font-bold text-purple-300 leading-none" }, effectiveStats.actions_today || 0), React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate" }, "Past 24h"))), React.createElement("div", { className: "bg-slate-900/60 border border-slate-800/80 rounded-xl px-3.5 py-2.5 flex items-center gap-3" }, React.createElement("span", { className: "text-base shrink-0" }, "🎯"), React.createElement("div", { className: "min-w-0 flex items-baseline gap-2 flex-wrap" }, React.createElement("span", { className: "text-lg font-bold text-emerald-300 leading-none" }, effectiveStats.action_breakdown && effectiveStats.action_breakdown.worker_done || 0), React.createElement("span", { className: "text-[11px] text-slate-400 font-medium truncate" }, "Completed")))), React.createElement("div", { className: "bg-slate-900/40 border border-slate-800/80 rounded-xl p-3 flex flex-col lg:flex-row lg:items-center justify-between gap-2.5" }, React.createElement("div", { className: "flex flex-wrap items-center gap-2" }, React.createElement("select", {
		className: "bg-slate-800 border border-slate-700 rounded-lg px-2.5 h-9 text-xs font-medium text-slate-200 focus:outline-none focus:ring-1 focus:ring-indigo-500 cursor-pointer",
		value: activityActorFilter,
		onChange: (e) => {
			setActivityActorFilter(e.target.value);
			setActivityPage(0);
		}
	}, React.createElement("option", { value: "all" }, "🤖 All Agents / Actors"), (effectiveFilterOptions.actors || []).map((act) => React.createElement("option", {
		key: act,
		value: act
	}, `Actor: ${act}`))), React.createElement("select", {
		className: "bg-slate-800 border border-slate-700 rounded-lg px-2.5 h-9 text-xs font-medium text-slate-200 focus:outline-none focus:ring-1 focus:ring-indigo-500 cursor-pointer",
		value: activityActionFilter,
		onChange: (e) => {
			setActivityActionFilter(e.target.value);
			setActivityPage(0);
		}
	}, React.createElement("option", { value: "all" }, "⚡ All Event Types"), (effectiveFilterOptions.actions || []).map((act) => {
		const b = getActionBadge(act);
		return React.createElement("option", {
			key: act,
			value: act
		}, `${b.icon} ${act} (${b.label})`);
	})), hasActiveFilters && React.createElement("button", {
		type: "button",
		className: "text-xs font-semibold text-rose-400 hover:text-rose-300 px-2 py-1 rounded hover:bg-rose-950/30 transition-colors cursor-pointer",
		onClick: resetFilters
	}, "✕ Reset Filters")), React.createElement("div", { className: "relative min-w-0 w-full lg:w-64" }, React.createElement("input", {
		type: "search",
		enterKeyHint: "search",
		className: "w-full bg-slate-800 border border-slate-700 rounded-lg pl-8 pr-7 h-9 text-xs text-slate-200 placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-indigo-500",
		placeholder: "Search details, task ID, title...",
		value: activitySearchQuery,
		onChange: (e) => {
			setActivitySearchQuery(e.target.value);
			setActivityPage(0);
		}
	}), React.createElement("span", { className: "absolute left-2.5 top-2 text-slate-500 text-xs pointer-events-none" }, "🔍"), activitySearchQuery && React.createElement("button", {
		type: "button",
		className: "absolute right-2.5 top-2 text-slate-400 hover:text-slate-200 text-xs cursor-pointer",
		onClick: () => {
			setActivitySearchQuery("");
			setActivityPage(0);
		}
	}, "✕"))), effectiveActivities.length === 0 ? React.createElement("div", { className: "bg-slate-900/30 border border-dashed border-slate-800 rounded-2xl p-12 text-center space-y-3" }, React.createElement("div", { className: "w-12 h-12 rounded-full bg-slate-800/80 text-indigo-400 flex items-center justify-center text-2xl mx-auto" }, "⚡"), React.createElement("h3", { className: "text-sm font-semibold text-slate-200 m-0" }, "No Activity Events Found"), React.createElement("p", { className: "text-xs text-slate-500 max-w-md mx-auto m-0" }, hasActiveFilters ? "There are no events matching the selected actor, event type, or search query." : selectedBoard && selectedBoard !== "all" ? `No activity events recorded yet for board '${selectedBoard}'.` : "Task dispatches, PR reviews, and lifecycle events will appear here as workers run."), hasActiveFilters && React.createElement("button", {
		type: "button",
		className: "inline-flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-xs transition-all cursor-pointer",
		onClick: resetFilters
	}, "Reset All Filters")) : React.createElement("div", { className: "space-y-4" }, React.createElement("div", { className: "relative pl-6 sm:pl-8 border-l-2 border-slate-800/90 space-y-3.5 ml-3" }, effectiveActivities.map((item) => {
		const actBadge = getActionBadge(item.action);
		const actorBadge = getActorBadge(item.actor);
		const isExpanded = expandedActivityId === item.id;
		const isLongDetails = item.details && item.details.length > 130;
		return React.createElement("div", {
			key: item.id,
			className: "relative group"
		}, React.createElement("div", { className: `absolute -left-[31px] sm:-left-[39px] top-3.5 w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold border-2 bg-slate-950 shadow-md ${actBadge.bg}` }, actBadge.icon), React.createElement("div", { className: "bg-slate-900/75 backdrop-blur-md border border-slate-800/90 hover:border-slate-700 rounded-xl p-4 space-y-2.5 shadow-sm transition-all duration-150" }, React.createElement("div", { className: "flex flex-wrap items-center justify-between gap-2" }, React.createElement("div", { className: "flex flex-wrap items-center gap-2" }, React.createElement("span", { className: `inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-lg text-xs font-bold border ${actBadge.bg}` }, actBadge.icon, " " + actBadge.label), React.createElement("span", { className: `inline-flex items-center gap-1.5 px-2 py-0.5 rounded-lg text-xs font-mono font-bold border ${actorBadge.color}` }, actorBadge.icon, " " + actorBadge.label), item.task_id && React.createElement("button", {
			type: "button",
			className: "inline-flex items-center gap-1.5 px-2 py-0.5 rounded-lg text-xs font-semibold bg-slate-950 hover:bg-slate-800 text-indigo-300 hover:text-indigo-200 border border-slate-700/80 transition-colors cursor-pointer",
			onClick: () => loadTaskDetails(item.task_id),
			title: "Open task details modal"
		}, React.createElement("span", { className: "font-mono font-bold text-indigo-400" }, `#${item.task_id}`), item.task_title && React.createElement("span", { className: "line-clamp-1 max-w-[260px] sm:max-w-[320px]" }, item.task_title), React.createElement("span", { className: "text-slate-500" }, "↗")), item.task_priority && React.createElement("span", { className: "px-1.5 py-0.5 rounded text-[10px] font-bold font-mono bg-slate-800 text-slate-300 border border-slate-700" }, item.task_priority), item.task_status && React.createElement("span", { className: "px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wider bg-slate-800/60 text-slate-400 border border-slate-700/60" }, item.task_status)), React.createElement("div", { className: "flex items-center gap-2 text-xs text-slate-400 shrink-0" }, selectedBoard === "all" && item.board_slug && React.createElement("span", { className: "px-2 py-0.5 rounded text-[11px] font-mono bg-slate-950 text-sky-400 border border-slate-800" }, item.board_slug), React.createElement("span", {
			className: "font-medium text-slate-400",
			title: item.created_at ? (/* @__PURE__ */ new Date(item.created_at * 1e3)).toLocaleString() : ""
		}, timeAgo(item.created_at)))), item.details && React.createElement("div", { className: "space-y-1.5" }, React.createElement("div", { className: "bg-slate-950/80 border border-slate-800/90 rounded-lg p-3 text-xs font-mono text-slate-300 leading-relaxed break-words whitespace-pre-wrap " + (!isExpanded && isLongDetails ? "max-h-20 overflow-hidden relative" : "") }, item.details, !isExpanded && isLongDetails && React.createElement("div", { className: "absolute inset-x-0 bottom-0 h-10 bg-gradient-to-t from-slate-950 to-transparent pointer-events-none" })), isLongDetails && React.createElement("button", {
			type: "button",
			className: "text-xs font-semibold text-indigo-400 hover:text-indigo-300 cursor-pointer pt-0.5",
			onClick: () => setExpandedActivityId(isExpanded ? null : item.id)
		}, isExpanded ? "▲ Collapse details" : "▼ Show full details / trace")), React.createElement("div", { className: "flex items-center justify-between text-xs text-slate-500 pt-1 border-t border-slate-800/60" }, React.createElement("div", { className: "flex items-center gap-3" }, React.createElement("span", { className: "text-[11px] text-slate-500 font-mono" }, `Event #${item.id}`), item.task_assignee && React.createElement("span", { className: "text-[11px] text-slate-400" }, `Assignee: ${item.task_assignee}`)), item.task_id && React.createElement("button", {
			type: "button",
			className: "inline-flex items-center gap-1 text-xs font-semibold text-indigo-400 hover:text-indigo-300 transition-colors cursor-pointer",
			onClick: () => loadTaskDetails(item.task_id)
		}, "Inspect Task ↗"))));
	})), React.createElement("div", { className: "bg-slate-900/60 border border-slate-800/80 rounded-xl px-4 py-3 flex flex-col sm:flex-row items-center justify-between gap-3" }, React.createElement("div", { className: "text-xs text-slate-400 font-medium" }, `Showing ${startIdx}–${endIdx} of ${effectiveTotal} events`), React.createElement("div", { className: "flex items-center gap-2" }, React.createElement("button", {
		type: "button",
		className: "px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-950 border border-slate-700/80 text-slate-300 hover:text-white hover:bg-slate-800 disabled:opacity-40 disabled:cursor-not-allowed transition-all cursor-pointer",
		disabled: activityPage === 0 || activitiesLoading,
		onClick: () => setActivityPage((p) => Math.max(0, p - 1))
	}, "← Previous"), React.createElement("span", { className: "px-3 py-1 text-xs font-bold font-mono text-indigo-300 bg-indigo-950/60 border border-indigo-700/60 rounded-lg" }, `Page ${activityPage + 1} of ${totalPages}`), React.createElement("button", {
		type: "button",
		className: "px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-950 border border-slate-700/80 text-slate-300 hover:text-white hover:bg-slate-800 disabled:opacity-40 disabled:cursor-not-allowed transition-all cursor-pointer",
		disabled: (activityPage + 1) * activityLimit >= effectiveTotal || activitiesLoading,
		onClick: () => setActivityPage((p) => p + 1)
	}, "Next →")))));
}
//#endregion
//#region dashboard/src/components/MarkdownView.jsx
/**
* Lightweight, zero-dependency Markdown renderer for Zero Factory dashboard.
* Parses headers, bold, italics, inline code, links, lists, and Pros/Cons callouts.
*/
function parseInline(text, onTaskClick) {
	if (!text) return null;
	return text.split(/(`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*|\[[^\]]+\]\([^)]+\))/g).map((part, index) => {
		if (!part) return null;
		if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
			const code = part.slice(1, -1);
			return React.createElement("code", {
				key: index,
				className: "px-1.5 py-0.5 mx-0.5 rounded font-mono text-[0.6875rem] bg-slate-800 text-indigo-200 border border-slate-700/60 font-medium"
			}, code);
		}
		if (part.startsWith("**") && part.endsWith("**") && part.length >= 4) {
			const boldText = part.slice(2, -2);
			return React.createElement("strong", {
				key: index,
				className: "font-semibold text-white"
			}, parseInline(boldText, onTaskClick));
		}
		if (part.startsWith("*") && part.endsWith("*") && part.length >= 2) {
			const italicText = part.slice(1, -1);
			return React.createElement("em", {
				key: index,
				className: "italic text-slate-200"
			}, parseInline(italicText, onTaskClick));
		}
		const linkMatch = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
		if (linkMatch) {
			const label = linkMatch[1];
			const href = linkMatch[2];
			if (href.startsWith("task://")) {
				const taskId = href.slice(7).trim();
				return React.createElement("button", {
					key: index,
					type: "button",
					className: "inline-flex items-center font-mono text-[11px] font-semibold text-indigo-300 hover:text-indigo-200 bg-indigo-500/15 hover:bg-indigo-500/25 border border-indigo-500/35 px-1.5 py-0.5 rounded cursor-pointer transition-colors align-baseline",
					onClick: (e) => {
						e.stopPropagation();
						if (onTaskClick && taskId) onTaskClick(taskId);
					},
					title: "Open task " + taskId
				}, label);
			}
			return React.createElement("a", {
				key: index,
				href,
				target: "_blank",
				rel: "noopener noreferrer",
				className: "text-indigo-400 hover:text-indigo-300 underline underline-offset-2 transition-colors",
				onClick: (e) => e.stopPropagation()
			}, label);
		}
		return part;
	});
}
function MarkdownView({ content = "", className = "", onTaskClick = null }) {
	if (!content) return null;
	const rawLines = content.split("\n");
	const elements = [];
	let currentList = null;
	const flushList = () => {
		if (currentList) {
			elements.push(React.createElement(currentList.type, {
				key: `list-${elements.length}`,
				className: "space-y-1 my-1.5 pl-4 list-outside text-slate-300 " + (currentList.type === "ul" ? "list-disc" : "list-decimal")
			}, currentList.items.map((item, idx) => {
				const isPros = item.trim().startsWith("Pros:") || item.trim().startsWith("- Pros:");
				const isCons = item.trim().startsWith("Cons:") || item.trim().startsWith("- Cons:");
				if (isPros) return React.createElement("li", {
					key: idx,
					className: "leading-relaxed text-slate-200"
				}, React.createElement("span", { className: "inline-flex items-center gap-1 font-semibold text-emerald-400 bg-emerald-950/40 border border-emerald-500/30 px-1.5 py-0.5 rounded text-[0.6875rem] mr-1.5" }, "✓ Pros:"), parseInline(item.replace(/^[-*]?\s*Pros:\s*/i, ""), onTaskClick));
				if (isCons) return React.createElement("li", {
					key: idx,
					className: "leading-relaxed text-slate-200"
				}, React.createElement("span", { className: "inline-flex items-center gap-1 font-semibold text-rose-300 bg-rose-950/40 border border-rose-500/30 px-1.5 py-0.5 rounded text-[0.6875rem] mr-1.5" }, "✗ Cons:"), parseInline(item.replace(/^[-*]?\s*Cons:\s*/i, ""), onTaskClick));
				return React.createElement("li", {
					key: idx,
					className: "leading-relaxed text-slate-300"
				}, parseInline(item, onTaskClick));
			})));
			currentList = null;
		}
	};
	for (let i = 0; i < rawLines.length; i++) {
		const trimmed = rawLines[i].trim();
		if (!trimmed) {
			flushList();
			continue;
		}
		if (trimmed.startsWith("```")) {
			flushList();
			const codeLines = [];
			i += 1;
			while (i < rawLines.length && !rawLines[i].trim().startsWith("```")) {
				codeLines.push(rawLines[i]);
				i += 1;
			}
			elements.push(React.createElement("pre", {
				key: `code-${i}`,
				className: "mt-1.5 mb-1 p-2.5 bg-black/40 border border-slate-800 rounded-lg text-[0.6875rem] font-mono text-emerald-300/90 whitespace-pre-wrap overflow-x-auto zfk-scrollbar leading-relaxed"
			}, React.createElement("code", null, codeLines.join("\n"))));
			continue;
		}
		if (trimmed.startsWith("#### ")) {
			flushList();
			elements.push(React.createElement("h5", {
				key: `h4-${i}`,
				className: "text-[11px] font-bold text-slate-200 uppercase tracking-wide mt-2 mb-1"
			}, parseInline(trimmed.replace(/^####\s+/, ""), onTaskClick)));
			continue;
		}
		if (trimmed.startsWith("### ")) {
			flushList();
			elements.push(React.createElement("h4", {
				key: `h3-${i}`,
				className: "text-xs font-bold text-indigo-300 mt-2.5 mb-1 flex items-center gap-1.5"
			}, parseInline(trimmed.replace(/^###\s+/, ""), onTaskClick)));
			continue;
		}
		if (trimmed.startsWith("## ")) {
			flushList();
			elements.push(React.createElement("h3", {
				key: `h2-${i}`,
				className: "text-sm font-bold text-slate-100 mt-3 mb-1"
			}, parseInline(trimmed.replace(/^##\s+/, ""), onTaskClick)));
			continue;
		}
		if (trimmed.startsWith("# ")) {
			flushList();
			elements.push(React.createElement("h2", {
				key: `h1-${i}`,
				className: "text-base font-bold text-white mt-3.5 mb-1.5"
			}, parseInline(trimmed.replace(/^#\s+/, ""), onTaskClick)));
			continue;
		}
		const bulletMatch = trimmed.match(/^[-*]\s+(.*)$/);
		if (bulletMatch) {
			if (!currentList || currentList.type !== "ul") {
				flushList();
				currentList = {
					type: "ul",
					items: []
				};
			}
			currentList.items.push(bulletMatch[1]);
			continue;
		}
		const numMatch = trimmed.match(/^\d+\.\s+(.*)$/);
		if (numMatch) {
			if (!currentList || currentList.type !== "ol") {
				flushList();
				currentList = {
					type: "ol",
					items: []
				};
			}
			currentList.items.push(numMatch[1]);
			continue;
		}
		flushList();
		elements.push(React.createElement("p", {
			key: `p-${i}`,
			className: "my-1 leading-relaxed text-slate-300"
		}, parseInline(trimmed, onTaskClick)));
	}
	flushList();
	return React.createElement("div", { className: `text-xs leading-relaxed space-y-1 ${className}` }, elements);
}
//#endregion
//#region dashboard/src/views/agents/SummariesTab.jsx
function severityBadge(sev) {
	if (sev === "high") return "bg-rose-500/15 text-rose-300 border-rose-500/35";
	if (sev === "low") return "bg-slate-700/40 text-slate-300 border-slate-600/40";
	return "bg-amber-500/15 text-amber-300 border-amber-500/35";
}
function categoryLabel(cat) {
	return {
		zerofactory_platform: "Platform",
		repo_workflow: "Repo Workflow",
		deterministic_script: "Deterministic Script",
		prompt_tuning: "Prompt Tuning",
		token_efficiency: "Token Efficiency"
	}[cat] || cat || "Improvement";
}
function SummariesTab(props) {
	const { selectedBoard = "all", summaries = [], summariesLoading = false, summaryKindFilter = "all", setSummaryKindFilter = () => {}, isRunningOverview = false, isRunningAnalytics = false, activeAnalyticsTasks = [], overviewSummaryEnabled = true, sessionAnalyticsEnabled = false, autoCreateGithubIssues = false, onRunOverviewNow = () => {}, onRunAnalyticsNow = () => {}, onOpenTask = () => {}, onCreateTaskFromFinding = () => {}, onRequestFeatureFromFinding = () => {} } = props;
	const [scopeFilter, setScopeFilter] = useState("all");
	const [expandedIds, setExpandedIds] = useState({});
	const toggleExpand = (id, defaultOpen) => {
		setExpandedIds((prev) => ({
			...prev,
			[id]: prev[id] !== void 0 ? !prev[id] : !defaultOpen
		}));
	};
	const filteredReports = (summaries || []).filter((r) => {
		if (summaryKindFilter !== "all" && r.kind !== summaryKindFilter) return false;
		return true;
	});
	return React.createElement("div", { className: "space-y-4" }, React.createElement("div", { className: "bg-slate-900/50 border border-slate-800/80 rounded-xl p-3 flex flex-col lg:flex-row lg:items-center justify-between gap-3" }, React.createElement("div", { className: "flex flex-wrap items-center gap-2" }, React.createElement("div", { className: "flex items-center gap-1 bg-slate-950 p-1 rounded-lg border border-slate-800 text-xs" }, [
		{
			id: "all",
			label: "All Logs"
		},
		{
			id: "overview_summary",
			label: "📝 Overview"
		},
		{
			id: "session_analytics",
			label: "🔬 AI Analytics"
		}
	].map((f) => React.createElement("button", {
		key: f.id,
		type: "button",
		onClick: () => setSummaryKindFilter(f.id),
		className: "px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer " + (summaryKindFilter === f.id ? "bg-indigo-600 text-white shadow-xs" : "text-slate-400 hover:text-slate-200")
	}, f.label))), summaryKindFilter !== "overview_summary" && React.createElement("select", {
		className: "bg-slate-800 border border-slate-700 rounded-lg px-2.5 h-8 text-xs font-medium text-slate-200 focus:outline-none focus:ring-1 focus:ring-indigo-500 cursor-pointer",
		value: scopeFilter,
		onChange: (e) => setScopeFilter(e.target.value)
	}, React.createElement("option", { value: "all" }, "All Finding Scopes"), React.createElement("option", { value: "platform" }, "Zero Factory Platform"), React.createElement("option", { value: "board" }, "Board / Repo Workflow")), React.createElement("span", { className: "text-[11px] text-slate-500 ml-1" }, "Overview cron: ", React.createElement("strong", { className: overviewSummaryEnabled ? "text-emerald-400" : "text-amber-400" }, overviewSummaryEnabled ? "ON" : "OFF"), " · AI Analytics cron: ", React.createElement("strong", { className: sessionAnalyticsEnabled ? "text-emerald-400" : "text-slate-400" }, sessionAnalyticsEnabled ? "ON" : selectedBoard && selectedBoard !== "all" ? "OFF (Cron)" : "Per-board (Cron)"))), React.createElement("div", { className: "flex flex-wrap items-center gap-2 shrink-0" }, React.createElement("button", {
		type: "button",
		disabled: isRunningOverview,
		onClick: onRunOverviewNow,
		className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-100 border border-slate-700 transition-colors cursor-pointer disabled:opacity-50"
	}, isRunningOverview ? React.createElement("span", { className: "zfk-spinning inline-block" }, "⏳") : "📝", isRunningOverview ? "Generating..." : "Run Overview (0 tokens)"), React.createElement("button", {
		type: "button",
		disabled: isRunningAnalytics,
		onClick: () => onRunAnalyticsNow(selectedBoard),
		className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white border border-indigo-500/50 transition-colors cursor-pointer disabled:opacity-50"
	}, isRunningAnalytics ? React.createElement("span", { className: "zfk-spinning inline-block" }, "⏳") : "🔬", isRunningAnalytics ? "Queueing Task..." : selectedBoard && selectedBoard !== "all" ? "Analyze " + selectedBoard : "Queue Board Analytics"))), Array.isArray(activeAnalyticsTasks) && activeAnalyticsTasks.length > 0 && React.createElement("div", { className: "bg-indigo-950/35 border border-indigo-700/50 rounded-xl px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs" }, React.createElement("div", { className: "flex items-center gap-2 text-indigo-200 font-medium" }, React.createElement("span", { className: "zfk-spinning inline-block" }, "⏳"), React.createElement("span", null, "Active AI Session Analytics " + (activeAnalyticsTasks.length === 1 ? "task" : "tasks") + " (zf-orchestrator):")), React.createElement("div", { className: "flex flex-wrap items-center gap-1.5" }, activeAnalyticsTasks.map((t) => React.createElement("button", {
		key: t.task_id,
		type: "button",
		onClick: () => onOpenTask(t.task_id),
		className: "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900/90 hover:bg-indigo-900/50 border border-indigo-500/40 text-indigo-200 font-mono text-[11px] cursor-pointer transition-colors"
	}, React.createElement("span", { className: "text-amber-300" }, t.board_slug || "board"), React.createElement("span", { className: "text-slate-500" }, "·"), React.createElement("span", null, t.task_id), React.createElement("span", { className: "px-1.5 py-0.2 rounded bg-indigo-500/20 text-indigo-300 text-[10px] uppercase" }, t.status))))), summariesLoading && filteredReports.length === 0 ? React.createElement("div", { className: "bg-slate-900/30 border border-slate-800 rounded-2xl p-10 text-center text-xs text-slate-400" }, "Loading summary and analytics logs...") : filteredReports.length === 0 ? React.createElement("div", { className: "bg-slate-900/30 border border-dashed border-slate-800 rounded-2xl p-12 text-center space-y-3" }, React.createElement("div", { className: "text-3xl" }, "📊"), React.createElement("h3", { className: "text-sm font-semibold text-slate-200 m-0" }, "No Summary or Analytics Reports Yet"), React.createElement("p", { className: "text-xs text-slate-500 max-w-md mx-auto m-0" }, "Run a 0-token Overview Summary or trigger AI Session Analytics to inspect token hotspots, tool errors, and workflow improvements.")) : React.createElement("div", { className: "space-y-3" }, filteredReports.map((rep, idx) => {
		const isOverview = rep.kind === "overview_summary";
		const defaultOpen = idx === 0;
		const isOpen = expandedIds[rep.id] !== void 0 ? expandedIds[rep.id] : defaultOpen;
		const stats = rep.stats || {};
		const payload = rep.payload || {};
		const tokens = isOverview ? stats.tokens || {} : stats.overview || {};
		const findings = Array.isArray(payload.findings) ? payload.findings : [];
		const visibleFindings = findings.filter((f) => {
			if (scopeFilter !== "all" && f.scope !== scopeFilter) return false;
			if (selectedBoard && selectedBoard !== "all" && f.scope === "board" && f.board_slug && f.board_slug !== selectedBoard) return false;
			return true;
		});
		return React.createElement("article", {
			key: rep.id || `${rep.kind}-${idx}`,
			className: "bg-slate-900/70 border border-slate-800/90 rounded-2xl overflow-hidden shadow-sm"
		}, React.createElement("div", {
			role: "button",
			tabIndex: 0,
			onClick: () => toggleExpand(rep.id, defaultOpen),
			onKeyDown: (e) => {
				if (e.key === "Enter" || e.key === " ") {
					e.preventDefault();
					toggleExpand(rep.id, defaultOpen);
				}
			},
			className: "px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 cursor-pointer hover:bg-slate-800/30 transition-colors"
		}, React.createElement("div", { className: "flex items-start sm:items-center gap-2.5 min-w-0" }, React.createElement("span", { className: "px-2 py-0.5 rounded-full text-[10px] font-bold border shrink-0 " + (isOverview ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/35" : "bg-indigo-500/15 text-indigo-300 border-indigo-500/35") }, isOverview ? "📝 Overview (0 tokens)" : "🔬 AI Analytics"), React.createElement("span", { className: "px-1.5 py-0.5 rounded text-[10px] font-mono bg-slate-950 text-slate-400 border border-slate-800 shrink-0" }, (rep.window_hours || 24) + "h"), !isOverview && (payload.board_slug || payload.board_filter && payload.board_filter !== "all") && React.createElement("span", { className: "px-1.5 py-0.5 rounded text-[10px] font-mono bg-amber-950/60 text-amber-300 border border-amber-800/50 shrink-0" }, payload.board_slug || payload.board_filter), !isOverview && payload.task_id && React.createElement("button", {
			type: "button",
			onClick: (e) => {
				e.stopPropagation();
				onOpenTask(payload.task_id);
			},
			className: "px-1.5 py-0.5 rounded text-[10px] font-mono bg-indigo-500/15 hover:bg-indigo-500/30 text-indigo-300 border border-indigo-500/35 shrink-0 cursor-pointer"
		}, payload.task_id), React.createElement("span", { className: "text-xs font-semibold text-white truncate" }, rep.headline || (isOverview ? "Overview Summary" : "AI Session Analytics"))), React.createElement("div", { className: "flex items-center gap-2 text-[11px] text-slate-400 shrink-0" }, isOverview ? React.createElement(React.Fragment, null, React.createElement("span", { className: "font-mono text-purple-300" }, (stats.scans_count || 0) + " scans"), React.createElement("span", null, "·"), React.createElement("span", { className: "font-mono text-sky-300" }, (stats.cron_runs_count || 0) + " crons"), React.createElement("span", null, "·"), React.createElement("span", { className: "font-mono text-emerald-300" }, formatCompactTokens(tokens.total_tokens || 0) + " tok")) : React.createElement(React.Fragment, null, React.createElement("span", { className: "font-mono text-indigo-300" }, findings.length + " findings"), rep.model && React.createElement("span", { className: "font-mono text-slate-500 hidden md:inline" }, rep.model)), React.createElement("span", null, "·"), React.createElement("span", null, rep.created_at ? timeAgo(rep.created_at) : ""), React.createElement("span", { className: "text-slate-500 ml-1" }, isOpen ? "▲" : "▼"))), isOpen && React.createElement("div", { className: "px-4 pb-4 pt-3 border-t border-slate-800/80 bg-slate-950/35 space-y-4" }, !isOverview && React.createElement("div", { className: "grid grid-cols-2 sm:grid-cols-4 gap-2.5" }, [
			{
				label: "Sessions Analyzed",
				val: tokens.total_sessions || 0,
				cls: "text-white"
			},
			{
				label: "Total Tokens",
				val: formatCompactTokens(tokens.total_tokens || 0),
				cls: "text-emerald-300"
			},
			{
				label: "Cache Hit Rate",
				val: (tokens.cache_hit_pct ?? 0) + "%",
				cls: "text-sky-300"
			},
			{
				label: "Improvements Found",
				val: findings.length,
				cls: "text-indigo-300"
			}
		].map((m) => React.createElement("div", {
			key: m.label,
			className: "bg-slate-900/70 border border-slate-800 rounded-xl px-3 py-2"
		}, React.createElement("div", { className: "text-base font-bold font-mono " + m.cls }, m.val), React.createElement("div", { className: "text-[10px] text-slate-400 mt-0.5" }, m.label)))), rep.summary_markdown && React.createElement("div", { className: "bg-slate-900/50 border border-slate-800/70 rounded-xl p-3.5 text-xs" }, React.createElement(MarkdownView, {
			content: rep.summary_markdown,
			onTaskClick: onOpenTask
		})), !isOverview && visibleFindings.length > 0 && React.createElement("div", { className: "space-y-2.5" }, React.createElement("h4", { className: "text-xs font-bold text-slate-200 m-0 flex items-center gap-2" }, "💡 Actionable Improvements (" + visibleFindings.length + ")"), React.createElement("div", { className: "grid grid-cols-1 lg:grid-cols-2 gap-3" }, visibleFindings.map((f, fIdx) => React.createElement("div", {
			key: f.id || fIdx,
			className: "bg-slate-900/80 border border-slate-800 rounded-xl p-3.5 flex flex-col justify-between gap-3"
		}, React.createElement("div", { className: "space-y-2" }, React.createElement("div", { className: "flex flex-wrap items-center gap-1.5" }, React.createElement("span", { className: "px-2 py-0.5 rounded-full text-[10px] font-bold uppercase border " + severityBadge(f.severity) }, f.severity || "medium"), React.createElement("span", { className: "px-2 py-0.5 rounded-full text-[10px] font-semibold border " + (f.scope === "board" ? "bg-purple-500/15 text-purple-300 border-purple-500/35" : "bg-sky-500/15 text-sky-300 border-sky-500/35") }, f.scope === "board" ? "Board: " + (f.board_slug || "repo") : "Zero Factory Platform"), React.createElement("span", { className: "px-2 py-0.5 rounded-full text-[10px] font-medium bg-slate-800 text-slate-300 border border-slate-700" }, categoryLabel(f.category))), React.createElement("h5", { className: "text-xs font-bold text-white m-0" }, f.title), f.problem && React.createElement("p", { className: "text-[11px] text-slate-300 m-0 leading-relaxed" }, React.createElement("strong", { className: "text-slate-200" }, "Problem: "), f.problem), f.evidence && React.createElement("p", { className: "text-[11px] text-slate-400 m-0 leading-relaxed" }, React.createElement("strong", { className: "text-slate-300" }, "Evidence: "), f.evidence), f.suggested_fix && React.createElement("p", { className: "text-[11px] text-emerald-300/90 m-0 leading-relaxed" }, React.createElement("strong", { className: "text-emerald-200" }, "Suggested Fix: "), f.suggested_fix)), React.createElement("div", { className: "flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/80" }, React.createElement("div", { className: "flex flex-wrap items-center gap-1" }, (f.task_ids || []).map((tid) => React.createElement("button", {
			key: tid,
			type: "button",
			onClick: () => onOpenTask(tid),
			className: "px-1.5 py-0.5 rounded font-mono text-[10px] font-semibold bg-indigo-500/15 hover:bg-indigo-500/30 text-indigo-300 border border-indigo-500/35 cursor-pointer"
		}, tid))), React.createElement("div", { className: "flex flex-wrap items-center gap-1.5 shrink-0" }, f.created_task_id && React.createElement("button", {
			type: "button",
			onClick: () => onOpenTask(f.created_task_id),
			className: "inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11px] font-mono font-semibold bg-emerald-500/15 hover:bg-emerald-500/30 text-emerald-300 border border-emerald-500/35 transition-colors cursor-pointer shrink-0"
		}, "✓ " + f.created_task_id), f.issue_url && React.createElement("a", {
			href: f.issue_url,
			target: "_blank",
			rel: "noopener noreferrer",
			className: "inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11px] font-semibold bg-sky-500/15 hover:bg-sky-500/30 text-sky-300 border border-sky-500/35 transition-colors shrink-0"
		}, "🐙 Feature Issue"), f.scope === "platform" && !f.issue_url && React.createElement("button", {
			type: "button",
			onClick: () => onRequestFeatureFromFinding(f, payload.board_slug || selectedBoard),
			title: autoCreateGithubIssues ? "Publish sanitized feature request on hotcode-dev/zerofactory" : "File feature request on hotcode-dev/zerofactory (auto-create is off; click to publish)",
			className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-slate-800 hover:bg-slate-700 text-sky-300 border border-sky-500/40 transition-colors cursor-pointer shrink-0"
		}, "🐙 Request Feature"), !f.created_task_id && React.createElement("button", {
			type: "button",
			onClick: () => onCreateTaskFromFinding(f),
			className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-xs transition-colors cursor-pointer shrink-0"
		}, "+ Create Task")))))))));
	})));
}
//#endregion
//#region dashboard/src/views/agents/MemoryTab.jsx
function MemoryTab(props) {
	const { selectedBoard, boards = [], boardMemories = [], memoriesLoading = false, memoriesLoadingMore = false, memoriesTotal = 0, memoryCategoryCounts = null, memoryStatusCounts = null, memoryStatusFilter = "active", setMemoryStatusFilter = () => {}, memoryCategoryFilter = "all", setMemoryCategoryFilter = () => {}, memorySearchQuery = "", setMemorySearchQuery = () => {}, setShowAddMemoryModal = () => {}, handleDeleteMemory = () => {}, handlePurgeSupersededMemories = () => {}, loadMemories = () => {}, loadMoreMemories = () => {}, loadTaskDetails = () => {}, showToast = () => {}, loadBoards = () => {} } = props;
	const [reflecting, setReflecting] = useState(false);
	const [reflectResult, setReflectResult] = useState(null);
	const filteredMemories = boardMemories;
	const hasCategoryCounts = memoryCategoryCounts && typeof memoryCategoryCounts === "object";
	const allCategoryTotal = hasCategoryCounts ? Object.values(memoryCategoryCounts).reduce((acc, n) => acc + (Number(n) || 0), 0) : memoriesTotal || boardMemories.length;
	const hasStatusCounts = memoryStatusCounts && typeof memoryStatusCounts === "object";
	const activeStatusCount = hasStatusCounts ? Number(memoryStatusCounts.active) || 0 : allCategoryTotal;
	const reverifyStatusCount = hasStatusCounts ? Number(memoryStatusCounts.needs_reverify) || 0 : 0;
	const supersededStatusCount = hasStatusCounts ? Number(memoryStatusCounts.superseded) || 0 : 0;
	const totalAllStatusCount = activeStatusCount + reverifyStatusCount + supersededStatusCount;
	const memoryStatusTabs = [
		{
			id: "active",
			label: "Active",
			count: activeStatusCount
		},
		{
			id: "needs_reverify",
			label: "Needs Reverify",
			count: reverifyStatusCount
		},
		{
			id: "superseded",
			label: "Superseded",
			count: supersededStatusCount
		},
		{
			id: "all",
			label: "All",
			count: totalAllStatusCount
		}
	];
	const memoryCategories = [
		{
			id: "all",
			label: "All",
			icon: "📚",
			count: allCategoryTotal
		},
		{
			id: "convention",
			label: "Convention",
			icon: "📐",
			count: hasCategoryCounts ? memoryCategoryCounts.convention || 0 : boardMemories.filter((m) => m.category === "convention").length
		},
		{
			id: "gotcha",
			label: "Gotcha",
			icon: "⚠️",
			count: hasCategoryCounts ? memoryCategoryCounts.gotcha || 0 : boardMemories.filter((m) => m.category === "gotcha").length
		},
		{
			id: "decision",
			label: "Decision",
			icon: "💡",
			count: hasCategoryCounts ? memoryCategoryCounts.decision || 0 : boardMemories.filter((m) => m.category === "decision").length
		},
		{
			id: "rejected_path",
			label: "Rejected Path",
			icon: "🚫",
			count: hasCategoryCounts ? memoryCategoryCounts.rejected_path || 0 : boardMemories.filter((m) => m.category === "rejected_path").length
		},
		{
			id: "rejected_proposal",
			label: "Rejected Proposal",
			icon: "🙅",
			count: hasCategoryCounts ? memoryCategoryCounts.rejected_proposal || 0 : boardMemories.filter((m) => m.category === "rejected_proposal").length
		},
		{
			id: "general",
			label: "General",
			icon: "📝",
			count: hasCategoryCounts ? memoryCategoryCounts.general || 0 : boardMemories.filter((m) => m.category === "general").length
		}
	];
	const effectiveMemoriesTotal = memoriesTotal || filteredMemories.length;
	const hasMoreMemories = filteredMemories.length < effectiveMemoriesTotal;
	const currentBoard = boards.find((b) => b.slug === selectedBoard);
	const isAutoRecordOn = currentBoard ? currentBoard.auto_record_memory !== false : true;
	return React.createElement("div", { className: "space-y-4" }, React.createElement("div", { className: "flex flex-wrap items-center justify-between gap-2 bg-slate-900/40 px-3 py-2 rounded-xl border border-slate-800/80" }, React.createElement("div", { className: "flex items-center gap-1.5 overflow-x-auto zfk-scrollbar" }, React.createElement("span", { className: "text-[11px] font-semibold text-slate-500 uppercase tracking-wider mr-1" }, "Status:"), memoryStatusTabs.map((st) => React.createElement("button", {
		key: st.id,
		type: "button",
		className: "px-2.5 py-1 rounded-lg text-xs font-medium transition-all cursor-pointer whitespace-nowrap flex items-center gap-1.5 " + (memoryStatusFilter === st.id ? st.id === "superseded" ? "bg-slate-700 text-white shadow-xs" : st.id === "needs_reverify" ? "bg-amber-600/80 text-white shadow-xs" : "bg-emerald-600/80 text-white shadow-xs" : "bg-slate-800/60 hover:bg-slate-800 text-slate-400 hover:text-slate-200 border border-slate-700/60"),
		onClick: () => setMemoryStatusFilter(st.id)
	}, st.label, React.createElement("span", { className: "text-[0.625rem] px-1.5 py-0.5 rounded-full " + (memoryStatusFilter === st.id ? "bg-black/25 text-white" : "bg-slate-700 text-slate-400") }, st.count)))), supersededStatusCount > 0 && React.createElement("button", {
		type: "button",
		className: "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-medium bg-rose-500/10 hover:bg-rose-500/20 text-rose-300 border border-rose-500/30 transition-colors cursor-pointer shrink-0",
		title: "Permanently delete superseded/archived memories",
		onClick: handlePurgeSupersededMemories
	}, "🧹 Purge Superseded (" + supersededStatusCount + ")")), React.createElement("div", { className: "flex flex-col md:flex-row md:items-center justify-between gap-3 bg-slate-900/40 p-3 rounded-xl border border-slate-800/80" }, React.createElement("div", { className: "flex items-center gap-1.5 overflow-x-auto pb-1 md:pb-0 zfk-scrollbar" }, memoryCategories.map((cat) => React.createElement("button", {
		key: cat.id,
		type: "button",
		className: "px-3 py-1.5 rounded-lg text-xs font-medium transition-all cursor-pointer whitespace-nowrap flex items-center gap-1.5 " + (memoryCategoryFilter === cat.id ? "bg-indigo-600 text-white shadow-xs" : "bg-slate-800/60 hover:bg-slate-800 text-slate-400 hover:text-slate-200 border border-slate-700/60"),
		onClick: () => setMemoryCategoryFilter(cat.id)
	}, cat.icon + " " + cat.label, React.createElement("span", { className: "text-[0.625rem] px-1.5 py-0.5 rounded-full " + (memoryCategoryFilter === cat.id ? "bg-indigo-700 text-indigo-100" : "bg-slate-700 text-slate-400") }, cat.count)))), React.createElement("div", { className: "flex flex-wrap items-center gap-2" }, currentBoard && React.createElement("button", {
		type: "button",
		className: "inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium border transition-all cursor-pointer shrink-0 " + (isAutoRecordOn ? "bg-emerald-500/15 border-emerald-500/30 text-emerald-300 hover:text-white hover:bg-slate-800/80 shadow-xs" : "bg-slate-800/80 border-slate-700 text-slate-400 hover:text-slate-200 hover:bg-slate-800"),
		title: "Click to toggle automatic memory recording from reviewer feedback for " + currentBoard.slug,
		onClick: async () => {
			const nextVal = !isAutoRecordOn;
			try {
				await fetchJSON("/api/plugins/zerofactory/boards/" + encodeURIComponent(currentBoard.slug), {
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
	}, React.createElement("span", { className: "w-2 h-2 rounded-full " + (isAutoRecordOn ? "bg-emerald-400 zfk-pulse-active" : "bg-slate-500") }), "Auto-Record: " + (isAutoRecordOn ? "ON" : "OFF")), React.createElement("input", {
		type: "search",
		enterKeyHint: "search",
		placeholder: "Search memories, tags, author...",
		className: "bg-slate-800 border border-slate-700 rounded-lg px-3 h-9 text-xs text-slate-200 placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-indigo-500 w-full sm:w-56 min-w-0 flex-1",
		value: memorySearchQuery,
		onChange: (e) => setMemorySearchQuery(e.target.value)
	}), React.createElement("button", {
		type: "button",
		disabled: reflecting || !currentBoard,
		title: currentBoard ? "Run Hindsight-style Reflect consolidation (Git staleness + deterministic dedup + LLM consolidation) for " + currentBoard.slug : "Select a specific board to run Reflect consolidation",
		className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition-all shrink-0 " + (!currentBoard ? "bg-slate-800/50 border-slate-700/60 text-slate-500 cursor-not-allowed" : "bg-sky-500/15 hover:bg-sky-500/25 border-sky-500/40 text-sky-200 hover:text-white shadow-xs cursor-pointer disabled:opacity-60"),
		onClick: async () => {
			if (!currentBoard || reflecting) return;
			setReflecting(true);
			try {
				const res = await fetchJSON(API_BASE + "/boards/" + encodeURIComponent(currentBoard.slug) + "/memories/reflect", {
					method: "POST",
					headers: { "Content-Type": "application/json" },
					body: JSON.stringify({
						use_llm: true,
						dry_run: false
					}),
					timeoutMs: 135e3
				});
				setReflectResult({
					board: currentBoard.slug,
					res,
					error: null,
					ts: Date.now()
				});
				await loadMemories(currentBoard.slug);
				const detCount = res && res.deterministic && Array.isArray(res.deterministic.applied) ? res.deterministic.applied.length : 0;
				const llmCount = res && res.llm && Array.isArray(res.llm.applied) ? res.llm.applied.length : 0;
				const staleCount = res && res.staleness && typeof res.staleness.flagged_stale === "number" ? res.staleness.flagged_stale : 0;
				const llmErr = res && res.llm ? res.llm.error : null;
				if (llmErr) showToast(`Reflect (${currentBoard.slug}): ${detCount} deterministic applied, ${staleCount} stale flagged — LLM error: ${llmErr}`, "error");
				else showToast(`Reflect (${currentBoard.slug}): ${detCount} deterministic, ${llmCount} LLM applied, ${staleCount} stale flagged`, "success");
			} catch (err) {
				const msg = err && err.message ? err.message : String(err);
				setReflectResult({
					board: currentBoard.slug,
					res: null,
					error: msg,
					ts: Date.now()
				});
				showToast("Reflect failed: " + msg, "error");
			} finally {
				setReflecting(false);
			}
		}
	}, reflecting && React.createElement("span", { className: "zfk-spinning" }, "⏳"), reflecting ? "Reflecting..." : "🪞 Reflect"), React.createElement("button", {
		type: "button",
		className: "inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-xs shadow-indigo-600/30 transition-all cursor-pointer shrink-0",
		onClick: () => setShowAddMemoryModal(true)
	}, "➕ Add Memory"))), reflectResult && (!selectedBoard || selectedBoard === "all" || reflectResult.board === selectedBoard) && (() => {
		const r = reflectResult.res;
		const reqErr = reflectResult.error;
		const llmErr = r && r.llm ? r.llm.error : null;
		const staleChecked = r && r.staleness ? r.staleness.checked || 0 : 0;
		const staleFlagged = r && r.staleness ? r.staleness.flagged_stale || 0 : 0;
		const detApplied = r && r.deterministic && Array.isArray(r.deterministic.applied) ? r.deterministic.applied.length : 0;
		const llmApplied = r && r.llm && Array.isArray(r.llm.applied) ? r.llm.applied.length : 0;
		const toneClass = reqErr ? "bg-rose-950/50 border-rose-500/40 text-rose-200" : llmErr ? "bg-amber-950/50 border-amber-500/40 text-amber-200" : "bg-emerald-950/40 border-emerald-500/30 text-emerald-200";
		return React.createElement("div", { className: "flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl border text-xs " + toneClass }, React.createElement("div", { className: "flex flex-wrap items-center gap-2 min-w-0" }, React.createElement("span", { className: "font-semibold" }, reqErr ? "✕ Reflect failed (" + reflectResult.board + ")" : llmErr ? "⚠️ Reflect deterministic pass done — LLM pass failed (" + reflectResult.board + ")" : "✓ Reflect completed (" + reflectResult.board + ")"), !reqErr && React.createElement("span", { className: "font-mono text-[11px] opacity-90" }, `stale: ${staleFlagged}/${staleChecked} · deterministic: ${detApplied} · llm: ${llmApplied}`), (reqErr || llmErr) && React.createElement("span", { className: "font-mono text-[11px] break-all opacity-90" }, reqErr || llmErr)), React.createElement("button", {
			type: "button",
			className: "text-xs opacity-70 hover:opacity-100 cursor-pointer self-end sm:self-center shrink-0 px-1.5 py-0.5 rounded hover:bg-white/10",
			title: "Dismiss",
			onClick: () => setReflectResult(null)
		}, "✕"));
	})(), filteredMemories.length === 0 ? React.createElement("div", { className: "bg-slate-900/30 border border-dashed border-slate-800 rounded-2xl p-12 text-center" }, React.createElement("div", { className: "w-12 h-12 rounded-full bg-slate-800/80 flex items-center justify-center text-2xl mx-auto mb-3 text-slate-500" }, "🧠"), React.createElement("h3", { className: "text-sm font-semibold text-slate-300" }, "No Repository Memories Found"), React.createElement("p", { className: "text-xs text-slate-500 mt-1 max-w-md mx-auto" }, memorySearchQuery || memoryCategoryFilter !== "all" ? "No memories match your filter criteria. Try resetting the category or search." : "Repository memories persist architectural decisions, conventions, gotchas, and rejected paths for " + (selectedBoard || "this board") + " so future agent workers avoid repeat mistakes."), React.createElement("button", {
		type: "button",
		className: "mt-4 inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-xs transition-all cursor-pointer",
		onClick: () => setShowAddMemoryModal(true)
	}, "➕ Record First Memory")) : React.createElement("div", { className: "grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4" }, filteredMemories.map((m) => {
		const catBadges = {
			decision: {
				icon: "💡",
				label: "Decision",
				bg: "bg-emerald-500/10 text-emerald-300 border-emerald-500/30"
			},
			gotcha: {
				icon: "⚠️",
				label: "Gotcha",
				bg: "bg-amber-500/10 text-amber-300 border-amber-500/30"
			},
			convention: {
				icon: "📐",
				label: "Convention",
				bg: "bg-sky-500/10 text-sky-300 border-sky-500/30"
			},
			rejected_path: {
				icon: "🚫",
				label: "Rejected Path",
				bg: "bg-purple-500/10 text-purple-300 border-purple-500/30"
			},
			rejected_proposal: {
				icon: "🙅",
				label: "Rejected Proposal",
				bg: "bg-rose-500/10 text-rose-300 border-rose-500/30"
			},
			general: {
				icon: "📝",
				label: "General",
				bg: "bg-slate-700/40 text-slate-300 border-slate-600/50"
			}
		};
		const badge = catBadges[m.category] || catBadges.general;
		const memStatus = m.status || "active";
		const isSuperseded = memStatus === "superseded";
		const isReverify = memStatus === "needs_reverify";
		return React.createElement("div", {
			key: m.id,
			className: "bg-slate-900/70 backdrop-blur-md border rounded-xl p-4 transition-all duration-150 shadow-sm flex flex-col justify-between space-y-3 " + (isSuperseded ? "border-slate-800/60 opacity-65 hover:opacity-90" : isReverify ? "border-amber-500/40 hover:border-amber-500/60" : "border-slate-800/90 hover:border-slate-700/80")
		}, React.createElement("div", { className: "space-y-2.5" }, React.createElement("div", { className: "flex items-center justify-between gap-2" }, React.createElement("div", { className: "flex flex-wrap items-center gap-1.5" }, React.createElement("span", { className: "inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md text-xs font-semibold border " + badge.bg }, badge.icon + " " + badge.label), isReverify && React.createElement("span", { className: "inline-flex items-center gap-1 px-1.5 py-0.5 rounded-md text-[10px] font-semibold bg-amber-500/15 text-amber-300 border border-amber-500/30" }, "⚠ Needs Reverify"), isSuperseded && React.createElement("span", {
			className: "inline-flex items-center gap-1 px-1.5 py-0.5 rounded-md text-[10px] font-semibold bg-slate-800 text-slate-400 border border-slate-700",
			title: m.superseded_by ? "Superseded by " + m.superseded_by : "Archived / Superseded"
		}, m.superseded_by ? "Superseded → " + m.superseded_by : "Superseded")), React.createElement("div", { className: "flex items-center gap-2" }, React.createElement("span", { className: "text-[11px] text-slate-500 font-mono" }, timeAgo(m.created_at)), React.createElement("button", {
			type: "button",
			title: "Delete Memory",
			className: "text-slate-500 hover:text-rose-300 p-1 rounded-md hover:bg-rose-500/20 transition-colors text-xs cursor-pointer",
			onClick: () => handleDeleteMemory(m.id)
		}, "🗑️"))), React.createElement("div", { className: "text-xs text-slate-200 leading-relaxed whitespace-pre-wrap select-text font-normal" }, m.content)), React.createElement("div", { className: "pt-2.5 border-t border-slate-800/80 flex flex-wrap items-center justify-between gap-2" }, React.createElement("div", { className: "flex flex-wrap items-center gap-1.5" }, selectedBoard === "all" && m.board_slug && React.createElement("span", { className: "inline-flex items-center gap-1 text-[10px] text-sky-400 font-mono bg-sky-950/60 px-2 py-0.5 rounded-md border border-sky-800/60" }, "📋 " + m.board_slug), React.createElement("span", { className: "inline-flex items-center gap-1 text-[10px] text-slate-400 font-mono bg-slate-950/60 px-2 py-0.5 rounded-md border border-slate-800" }, "👤 " + (m.author || "user")), (m.tags || []).map((t, idx) => React.createElement("span", {
			key: idx,
			className: "text-[10px] font-mono px-1.5 py-0.5 rounded-md bg-indigo-500/10 text-indigo-300 border border-indigo-500/20"
		}, "#" + t))), m.task_id && React.createElement("button", {
			type: "button",
			className: "inline-flex items-center gap-1 text-[11px] font-mono text-indigo-400 hover:text-indigo-300 hover:underline cursor-pointer",
			onClick: () => loadTaskDetails(m.task_id)
		}, "📋 " + m.task_id + " ↗")));
	})), filteredMemories.length > 0 && React.createElement("div", { className: "flex flex-col sm:flex-row items-center justify-between gap-3 pt-2 border-t border-slate-800/60" }, React.createElement("span", { className: "text-xs text-slate-400 font-mono" }, `Showing ${filteredMemories.length} of ${effectiveMemoriesTotal} memories`), hasMoreMemories && React.createElement("button", {
		type: "button",
		disabled: memoriesLoadingMore || memoriesLoading,
		className: "inline-flex items-center gap-2 px-4 py-1.5 rounded-lg text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition-colors cursor-pointer disabled:opacity-50",
		onClick: loadMoreMemories
	}, memoriesLoadingMore && React.createElement("span", { className: "zfk-spinning" }, "⏳"), memoriesLoadingMore ? "Loading more..." : `Load More (${effectiveMemoriesTotal - filteredMemories.length} remaining)`)));
}
//#endregion
//#region dashboard/src/views/AgentsView.jsx
var SPECIALIST_METAS = [
	{
		id: "zf-orchestrator",
		label: "Orchestrator",
		icon: "🧭",
		role: "Planning, Triage & Improvement Scans"
	},
	{
		id: "zf-goldfish",
		label: "Goldfish",
		icon: "🐟",
		role: "Spec Audit, Gatekeeping & Acceptance Criteria"
	},
	{
		id: "zf-builder",
		label: "Builder",
		icon: "🔨",
		role: "Implementation, Bug Fixing & Pull Requests"
	},
	{
		id: "zf-reviewer",
		label: "Reviewer",
		icon: "🔍",
		role: "Code Review, Testing & Quality Verification"
	}
];
function AgentsView(props) {
	const { selectedBoard, tasks = [], boards = [], agentsList = [], agentsLoading = false, loadAgents = () => {}, agentsSubTab = "sessions", setAgentsSubTab = () => {}, selectedAgent = "all", onSelectSpecialist = () => {}, sessionsList = [], sessionsLoading = false, sessionsStatusFilter = "all", setSessionsStatusFilter = () => {}, sessionsSearchQuery = "", setSessionsSearchQuery = () => {}, stoppingSessionId = null, handleStopTaskSession = () => {}, loadSessions = () => {}, activities = [], activitiesTotal = 0, activitiesLoading = false, activityActorFilter = "all", setActivityActorFilter = () => {}, activityActionFilter = "all", setActivityActionFilter = () => {}, activitySearchQuery = "", setActivitySearchQuery = () => {}, effectiveActivities = [], effectiveStats = {}, effectiveFilterOptions = {
		actors: [],
		actions: [],
		boards: []
	}, activityPage = 0, setActivityPage = () => {}, activityLimit = 15, expandedActivityId = null, setExpandedActivityId = () => {}, loadActivities = () => {}, boardMemories = [], memoriesLoading = false, memoriesLoadingMore = false, memoriesTotal = 0, memoryCategoryCounts = null, memoryStatusCounts = null, memoryStatusFilter = "active", setMemoryStatusFilter = () => {}, memoryCategoryFilter = "all", setMemoryCategoryFilter = () => {}, memorySearchQuery = "", setMemorySearchQuery = () => {}, setShowAddMemoryModal = () => {}, handleDeleteMemory = () => {}, handlePurgeSupersededMemories = () => {}, loadMemories = () => {}, loadMoreMemories = () => {}, summaries = [], summariesTotal = 0, summariesLoading = false, summaryKindFilter = "all", setSummaryKindFilter = () => {}, isRunningOverview = false, isRunningAnalytics = false, activeAnalyticsTasks = [], overviewSummaryEnabled = true, sessionAnalyticsEnabled = false, autoCreateGithubIssues = false, loadSummaries = () => {}, handleRunOverviewSummary = () => {}, handleRunSessionAnalytics = () => {}, handleCreateTaskFromFinding = () => {}, handleRequestFeatureFromFinding = () => {}, autoRefresh = true, setAutoRefresh = () => {}, loadTaskDetails = () => {}, showToast = () => {}, loadBoards = () => {} } = props;
	const boardFilteredSessions = sessionsList.filter((s) => {
		if (!selectedBoard || selectedBoard === "all") return true;
		if (s.board_slug) return s.board_slug === selectedBoard;
		const cwdOrTitle = (s.cwd || "") + " " + (s.title || "");
		const taskMatch = cwdOrTitle.match(/zf-[a-z0-9_-]+/i) || cwdOrTitle.match(/task-[a-z0-9_-]+/i);
		if (taskMatch) {
			const tid = taskMatch[0].toLowerCase();
			const matchedTask = tasks.find((t) => t.id && t.id.toLowerCase() === tid);
			if (matchedTask) return matchedTask.board_slug === selectedBoard;
		}
		if (s.cwd && (s.cwd.includes(selectedBoard) || s.cwd.includes(selectedBoard.replace(/-/g, "/")))) return true;
		return false;
	});
	const specialistCards = SPECIALIST_METAS.map((meta) => {
		const agentInfo = agentsList.find((a) => (a.name || a.id) === meta.id) || {};
		const agentSessions = boardFilteredSessions.filter((s) => s.agent === meta.id);
		const activeSession = agentInfo.active_session || agentSessions.find((s) => s.status === "ongoing" || s.is_active) || null;
		let currentTask = agentInfo.current_task || null;
		if (!currentTask) {
			const fallbackTask = tasks.find((t) => {
				if (t.status !== "running") return false;
				if (selectedBoard && selectedBoard !== "all" && t.board_slug !== selectedBoard) return false;
				const ass = (t.assignee || "").toLowerCase();
				return ass === meta.id || ass.includes(meta.id);
			});
			if (fallbackTask) {
				const startedAt = fallbackTask.metadata?.started_at;
				currentTask = {
					id: fallbackTask.id,
					title: fallbackTask.title,
					board_slug: fallbackTask.board_slug || selectedBoard,
					priority: fallbackTask.priority,
					running_seconds: startedAt ? Math.max(0, Math.floor(Date.now() / 1e3) - startedAt) : 0
				};
			}
		}
		const isStuck = Boolean(agentInfo.is_stuck || agentInfo.status === "stuck");
		const isActive = Boolean(isStuck || agentInfo.is_active || agentInfo.status === "active" || currentTask || activeSession);
		const sessionProgress = agentInfo.session_progress || null;
		const lastActivity = agentInfo.last_activity || null;
		const actionsToday = typeof agentInfo.actions_today === "number" ? agentInfo.actions_today : agentInfo.stats && typeof agentInfo.stats.actions_today === "number" ? agentInfo.stats.actions_today : 0;
		const totalAgentTurns = agentSessions.reduce((acc, s) => acc + (s.turn_count || 0), 0);
		return {
			meta,
			agentSessions,
			activeSession,
			currentTask,
			sessionProgress,
			lastActivity,
			actionsToday,
			totalAgentTurns,
			isStuck,
			isActive
		};
	});
	const activeSpecialistCount = specialistCards.filter((c) => c.isActive).length;
	const stuckSpecialistCount = specialistCards.filter((c) => c.isStuck).length;
	const allMemoryTotal = memoryCategoryCounts && typeof memoryCategoryCounts === "object" ? Object.values(memoryCategoryCounts).reduce((acc, n) => acc + (Number(n) || 0), 0) : memoriesTotal || boardMemories.length;
	const activityBadgeCount = typeof effectiveStats.actions_today === "number" && effectiveStats.actions_today > 0 ? effectiveStats.actions_today : typeof effectiveStats.total_activities === "number" ? effectiveStats.total_activities : activitiesTotal || activities.length;
	const isAnyLoading = agentsLoading || agentsSubTab === "sessions" && sessionsLoading || agentsSubTab === "activity" && activitiesLoading || agentsSubTab === "summaries" && summariesLoading || agentsSubTab === "memory" && memoriesLoading;
	const handleRefresh = () => {
		loadAgents(selectedBoard);
		if (agentsSubTab === "sessions") loadSessions(selectedBoard);
		else if (agentsSubTab === "activity") loadActivities({ board: selectedBoard });
		else if (agentsSubTab === "summaries") loadSummaries(selectedBoard);
		else if (agentsSubTab === "memory") loadMemories(selectedBoard);
	};
	return React.createElement("div", { className: "space-y-5 pb-10" }, React.createElement("div", { className: "flex flex-wrap items-center justify-between gap-4 bg-slate-900/60 backdrop-blur-md border border-slate-800/80 p-4 sm:p-5 rounded-2xl shadow-sm" }, React.createElement("div", { className: "flex items-center gap-3 min-w-0" }, React.createElement("div", { className: "w-10 h-10 sm:w-11 sm:h-11 rounded-xl bg-indigo-500/15 border border-indigo-500/30 flex items-center justify-center text-xl sm:text-2xl shadow-xs shrink-0" }, "🤖"), React.createElement("div", { className: "min-w-0" }, React.createElement("h2", { className: "text-base font-bold text-white tracking-tight flex flex-wrap items-center gap-2 m-0" }, "Specialist Agents", activeSpecialistCount > 0 && React.createElement("span", { className: "inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium bg-emerald-500/15 text-emerald-300 border border-emerald-500/30" }, React.createElement("span", { className: "w-1.5 h-1.5 rounded-full bg-emerald-400 zfk-pulse-active" }), activeSpecialistCount + " Active"), stuckSpecialistCount > 0 && React.createElement("span", { className: "inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-rose-500/15 text-rose-300 border border-rose-500/30" }, "⚠️ " + stuckSpecialistCount + " Stuck")), React.createElement("p", { className: "text-xs text-slate-400 mt-0.5 m-0" }, "Live status of 4 specialist agents, AI sessions, event activity, and persistent repository memory."))), React.createElement("div", { className: "flex items-center gap-2.5 shrink-0" }, agentsSubTab !== "memory" && React.createElement("label", { className: "inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs text-slate-300 bg-slate-950/70 border border-slate-800 cursor-pointer select-none font-medium" }, React.createElement("input", {
		type: "checkbox",
		checked: autoRefresh,
		onChange: (e) => setAutoRefresh(e.target.checked),
		className: "rounded border-slate-700 text-indigo-600 focus:ring-0 focus:ring-offset-0 bg-slate-950 cursor-pointer"
	}), React.createElement("span", { className: "text-[11px]" }, "Auto-poll")), React.createElement("button", {
		type: "button",
		className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-800/90 hover:bg-slate-700 text-slate-200 border border-slate-700 hover:border-slate-600 shadow-sm transition-all cursor-pointer disabled:opacity-60",
		onClick: handleRefresh,
		disabled: isAnyLoading
	}, isAnyLoading ? React.createElement("span", { className: "zfk-spinning" }, "⏳") : "🔄", " Refresh"))), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5" }, specialistCards.map((card) => {
		const { meta, agentSessions, activeSession, currentTask, sessionProgress, lastActivity, actionsToday, totalAgentTurns, isStuck, isActive } = card;
		const badgeMeta = AGENT_META[meta.id] || {};
		const isSelected = selectedAgent === meta.id && agentsSubTab !== "memory";
		const stopKey = activeSession && activeSession.session_id || currentTask && currentTask.id;
		const cardBorderClass = isSelected ? "border-indigo-500/80 ring-2 ring-indigo-500/40 shadow-indigo-950/30" : isStuck ? "border-rose-500/50 ring-1 ring-rose-500/30 shadow-rose-950/30" : isActive ? "border-emerald-500/40 ring-1 ring-emerald-500/20 shadow-emerald-950/20" : "border-slate-800/90 hover:border-slate-700";
		return React.createElement("div", {
			key: meta.id,
			role: "button",
			tabIndex: 0,
			"aria-pressed": isSelected,
			title: isSelected ? `Filtering by ${meta.label} — click to show all agents` : `Click to filter ${agentsSubTab === "activity" ? "Activity" : "Sessions"} by ${meta.label}`,
			onClick: () => onSelectSpecialist(meta.id),
			onKeyDown: (e) => {
				if (e.key === "Enter" || e.key === " ") {
					e.preventDefault();
					onSelectSpecialist(meta.id);
				}
			},
			className: "bg-slate-900/75 backdrop-blur-md border rounded-2xl p-4 transition-all duration-150 shadow-sm flex flex-col justify-between gap-3 cursor-pointer text-left select-none " + cardBorderClass
		}, React.createElement("div", { className: "space-y-2.5" }, React.createElement("div", { className: "flex items-start justify-between gap-2" }, React.createElement("div", { className: "flex items-center gap-2.5 min-w-0" }, React.createElement("div", { className: "w-9 h-9 rounded-xl flex items-center justify-center text-lg shrink-0 border " + (badgeMeta.badgeClass || "bg-slate-800/90 border-slate-700/60") }, meta.icon), React.createElement("div", { className: "min-w-0" }, React.createElement("h3", { className: "text-sm font-bold text-white tracking-tight leading-tight truncate m-0" }, meta.label), React.createElement("span", { className: "text-[10px] text-slate-400 font-mono truncate block" }, meta.id))), React.createElement("div", { className: "flex items-center gap-1.5 shrink-0" }, isStuck ? React.createElement("span", { className: "inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-rose-500/15 text-rose-300 border border-rose-500/30" }, "⚠️ Stuck") : React.createElement("span", { className: "inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-semibold border " + (isActive ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30" : "bg-slate-800/80 text-slate-400 border-slate-700/60") }, React.createElement("span", { className: "w-1.5 h-1.5 rounded-full " + (isActive ? "bg-emerald-400 zfk-pulse-active" : "bg-slate-500") }), isActive ? "Active" : "Idle"), isActive && (currentTask || activeSession) && React.createElement("button", {
			type: "button",
			disabled: stoppingSessionId === stopKey,
			className: "inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-semibold bg-rose-950/70 hover:bg-rose-900 text-rose-300 border border-rose-800/80 transition-colors shadow-xs cursor-pointer disabled:opacity-50",
			title: "Stop running AI session for " + meta.label,
			onClick: (e) => {
				e.stopPropagation();
				handleStopTaskSession(currentTask && currentTask.id, activeSession && activeSession.session_id);
			}
		}, React.createElement("span", { className: "text-[9px]" }, "⏹"), React.createElement("span", null, stoppingSessionId === stopKey ? "..." : "Stop")))), React.createElement("div", { className: "bg-slate-950/65 p-2.5 rounded-xl border border-slate-800/80 space-y-1 min-h-[60px] flex flex-col justify-center" }, currentTask ? React.createElement("div", { className: "space-y-1" }, React.createElement("div", { className: "flex items-center justify-between gap-1.5" }, React.createElement("span", { className: "text-[10px] font-bold uppercase tracking-wider text-amber-400" }, "Running Task"), currentTask.priority && React.createElement("span", { className: "text-[10px] font-mono px-1 rounded bg-indigo-900/60 text-indigo-200 border border-indigo-700/50 font-bold" }, currentTask.priority)), React.createElement("button", {
			type: "button",
			className: "text-left text-xs font-semibold text-indigo-300 hover:text-indigo-200 hover:underline truncate block w-full cursor-pointer",
			title: currentTask.title,
			onClick: (e) => {
				e.stopPropagation();
				loadTaskDetails(currentTask.id);
			}
		}, `#${currentTask.id} ${currentTask.title}`), (sessionProgress || currentTask.running_seconds > 0) && React.createElement("div", { className: "text-[10px] text-slate-400 flex items-center gap-2 pt-0.5 flex-wrap" }, sessionProgress && React.createElement("span", null, `💬 ${sessionProgress.turn_count || 0}t`), sessionProgress && React.createElement("span", null, `🔧 ${sessionProgress.tool_calls_count || 0}`), currentTask.running_seconds > 0 && React.createElement("span", { className: "text-emerald-400 font-medium" }, currentTask.running_seconds >= 60 ? `${Math.floor(currentTask.running_seconds / 60)}m active` : `${currentTask.running_seconds}s active`))) : activeSession ? React.createElement("div", { className: "space-y-0.5" }, React.createElement("span", { className: "text-[10px] font-semibold uppercase tracking-wider text-emerald-400 block" }, "Active Session"), React.createElement("div", {
			className: "text-xs text-slate-300 truncate",
			title: activeSession.last_action || activeSession.title
		}, "⚡ " + (activeSession.last_action || activeSession.title || "Working on session..."))) : lastActivity ? React.createElement("div", { className: "space-y-0.5" }, React.createElement("div", { className: "flex items-center justify-between text-[10px] text-slate-400" }, React.createElement("span", { className: "font-semibold uppercase tracking-wider text-slate-300" }, "Latest Activity"), React.createElement("span", null, timeAgo(lastActivity.created_at))), React.createElement("p", {
			className: "text-xs text-slate-300 truncate m-0",
			title: lastActivity.details || lastActivity.action
		}, String(lastActivity.action || "event").replace(/_/g, " ") + (lastActivity.details ? `: ${lastActivity.details}` : ""))) : React.createElement("p", { className: "text-xs text-slate-500 italic m-0" }, "Ready for next dispatch cycle"))), React.createElement("div", { className: "flex items-center justify-between gap-2 pt-2 border-t border-slate-800/80 text-[11px]" }, React.createElement("div", { className: "flex items-center gap-2 text-slate-400 font-mono truncate" }, React.createElement("span", { title: "Sessions on current board" }, `${agentSessions.length} sess`), React.createElement("span", { className: "text-slate-600" }, "·"), React.createElement("span", {
			className: "text-amber-300/90",
			title: "Total turns"
		}, `${totalAgentTurns}t`), React.createElement("span", { className: "text-slate-600" }, "·"), React.createElement("span", { title: "Activity events in past 24h" }, `${actionsToday}/24h`)), React.createElement("span", { className: "text-[11px] font-semibold shrink-0 " + (isSelected ? "text-indigo-300" : "text-slate-500") }, isSelected ? "✓ Filtered" : "Filter")));
	})), React.createElement("div", { className: "flex items-center gap-2 border-b border-slate-800 pb-3 overflow-x-auto zfk-no-scrollbar" }, [
		{
			id: "sessions",
			icon: "💬",
			label: "AI Sessions",
			count: boardFilteredSessions.length,
			onClick: () => {
				setAgentsSubTab("sessions");
				loadSessions(selectedBoard);
			}
		},
		{
			id: "activity",
			icon: "⚡",
			label: "Activity",
			count: activityBadgeCount,
			onClick: () => {
				setAgentsSubTab("activity");
				loadActivities({ board: selectedBoard });
			}
		},
		{
			id: "summaries",
			icon: "📊",
			label: "Summaries",
			count: summariesTotal || summaries.length,
			onClick: () => {
				setAgentsSubTab("summaries");
				loadSummaries(selectedBoard);
			}
		},
		{
			id: "memory",
			icon: "🧠",
			label: "Repository Memory",
			count: allMemoryTotal,
			onClick: () => {
				setAgentsSubTab("memory");
				loadMemories(selectedBoard);
			}
		}
	].map((tab) => {
		const isTabActive = agentsSubTab === tab.id;
		return React.createElement("button", {
			key: tab.id,
			type: "button",
			className: "px-4 py-2 rounded-xl text-xs font-semibold transition-all cursor-pointer flex items-center gap-2 whitespace-nowrap shrink-0 " + (isTabActive ? "bg-indigo-600 text-white shadow-sm shadow-indigo-600/30" : "bg-slate-900/60 text-slate-400 hover:text-slate-200 hover:bg-slate-800 border border-slate-800/80"),
			onClick: tab.onClick
		}, tab.icon + " " + tab.label, React.createElement("span", { className: "px-2 py-0.5 rounded-full text-[10px] " + (isTabActive ? "bg-indigo-700 text-indigo-100" : "bg-slate-800 text-slate-400") }, tab.count));
	})), agentsSubTab === "sessions" ? React.createElement(SessionsTab, {
		selectedBoard,
		boardFilteredSessions,
		tasks,
		selectedAgent,
		onSelectAgent: onSelectSpecialist,
		sessionsStatusFilter,
		setSessionsStatusFilter,
		sessionsSearchQuery,
		setSessionsSearchQuery,
		stoppingSessionId,
		handleStopTaskSession,
		loadTaskDetails
	}) : agentsSubTab === "activity" ? React.createElement(ActivityTab, {
		selectedBoard,
		activitiesTotal,
		activitiesLoading,
		activityActorFilter,
		setActivityActorFilter,
		activityActionFilter,
		setActivityActionFilter,
		activitySearchQuery,
		setActivitySearchQuery,
		effectiveActivities,
		effectiveStats,
		effectiveFilterOptions,
		activityPage,
		setActivityPage,
		activityLimit,
		expandedActivityId,
		setExpandedActivityId,
		loadTaskDetails
	}) : agentsSubTab === "summaries" ? React.createElement(SummariesTab, {
		selectedBoard,
		summaries,
		summariesLoading,
		summaryKindFilter,
		setSummaryKindFilter,
		isRunningOverview,
		isRunningAnalytics,
		activeAnalyticsTasks,
		overviewSummaryEnabled,
		sessionAnalyticsEnabled,
		autoCreateGithubIssues,
		onRunOverviewNow: handleRunOverviewSummary,
		onRunAnalyticsNow: handleRunSessionAnalytics,
		onOpenTask: loadTaskDetails,
		onCreateTaskFromFinding: handleCreateTaskFromFinding,
		onRequestFeatureFromFinding: handleRequestFeatureFromFinding
	}) : React.createElement(MemoryTab, {
		selectedBoard,
		boards,
		boardMemories,
		memoriesLoading,
		memoriesLoadingMore,
		memoriesTotal,
		memoryCategoryCounts,
		memoryStatusCounts,
		memoryStatusFilter,
		setMemoryStatusFilter,
		memoryCategoryFilter,
		setMemoryCategoryFilter,
		memorySearchQuery,
		setMemorySearchQuery,
		setShowAddMemoryModal,
		handleDeleteMemory,
		handlePurgeSupersededMemories,
		loadMemories,
		loadMoreMemories,
		loadTaskDetails,
		showToast,
		loadBoards
	}));
}
//#endregion
//#region dashboard/src/views/InstructionsView.jsx
function InstructionsView({ instructionTab, setInstructionTab, setActiveView, previousView = "board", onBack }) {
	const renderOverviewSection = () => {
		return React.createElement("div", { className: "space-y-6" }, React.createElement("div", { className: "grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4" }, [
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
		].map((card, idx) => React.createElement("div", {
			key: idx,
			className: "bg-slate-900/80 border border-slate-700/80 rounded-xl p-5 space-y-2 hover:border-slate-600 transition-colors shadow-sm"
		}, React.createElement("div", { className: "text-2xl mb-1" }, card.icon), React.createElement("h3", { className: "text-sm font-bold text-white m-0 tracking-wide" }, card.title), React.createElement("p", { className: "text-xs text-slate-200 leading-relaxed m-0 font-normal" }, card.desc)))), React.createElement("div", { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-6 shadow-md" }, React.createElement("div", { className: "flex items-center justify-between flex-wrap gap-2 pb-3 border-b border-slate-800" }, React.createElement("h3", { className: "text-sm font-bold uppercase tracking-wider text-indigo-300 m-0 flex items-center gap-2" }, "🏗️ High-Level Architecture & Workflow"), React.createElement("span", { className: "text-xs font-mono text-indigo-100 bg-indigo-900/80 px-3 py-1 rounded-md border border-indigo-500/70 font-semibold shadow-xs" }, "4 Actor Columns • 13 Stages • 4 Specialist Agents • HITL Gates")), React.createElement("div", { className: "space-y-3" }, React.createElement("div", { className: "text-xs font-bold text-slate-200 uppercase tracking-wider" }, "4 Actor-Based Kanban Columns & 13 Stages"), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 text-xs" }, [
			{
				step: "1. Human",
				color: "bg-rose-950/80 border-rose-500/70 text-rose-100",
				role: "All Human Gates (0 Tokens)",
				actor: "human",
				desc: "Sorted by urgency: awaiting_merge (PR ready), spec_approval, interview, blocked, and triage. Consumes zero LLM tokens until activated or merged."
			},
			{
				step: "2. Todo",
				color: "bg-sky-950/90 border-sky-500/70 text-sky-100",
				role: "AI Execution Queue",
				actor: "zf-* (Queued)",
				desc: "Tasks waiting for concurrency slots across 6 AI stages: grill, spec_draft, spec_audit, building, review, and recovery."
			},
			{
				step: "3. Running",
				color: "bg-emerald-950/90 border-emerald-500/70 text-emerald-100",
				role: "Active AI & Packaging",
				actor: "zf-* / dispatcher",
				desc: "Active worker subprocesses inside isolated Git worktrees (grill, spec_draft, spec_audit, building, review, recovery) plus deterministic packaging (precommit & PR)."
			},
			{
				step: "4. Done",
				color: "bg-slate-900 border-violet-500/70 text-violet-200",
				role: "Terminal Completed",
				actor: "System (Closed)",
				desc: "PR merged on GitHub or task closed terminally. Worktree pruned and repository memory extracted to SQLite FTS5."
			}
		].map((col, idx) => React.createElement("div", {
			key: idx,
			className: "flex flex-col p-3.5 rounded-xl border text-center space-y-2 shadow-sm " + col.color
		}, React.createElement("span", { className: "font-bold font-mono text-xs text-white" }, col.step), React.createElement("span", { className: "text-[11px] font-bold uppercase tracking-wider text-slate-100 truncate" }, col.role), React.createElement("span", { className: "text-[10px] font-mono px-2 py-0.5 rounded bg-slate-950 border border-slate-700 text-slate-200 font-semibold truncate" }, col.actor), React.createElement("p", { className: "text-xs text-slate-200 leading-snug m-0 text-left pt-1.5 border-t border-slate-700/60 font-normal" }, col.desc))))), React.createElement("div", { className: "space-y-3 pt-3 border-t border-slate-800" }, React.createElement("div", { className: "flex items-center justify-between flex-wrap gap-2" }, React.createElement("div", { className: "text-xs font-bold text-slate-200 uppercase tracking-wider" }, "🗺️ State Machine Diagram (13 Stages & Transitions)"), React.createElement("div", { className: "flex items-center gap-3 flex-wrap text-[11px] font-mono text-slate-300" }, React.createElement("span", { className: "inline-flex items-center gap-1.5" }, React.createElement("span", { className: "w-2.5 h-2.5 rounded-sm bg-rose-500/80 border border-rose-300" }), "Human (0 tok)"), React.createElement("span", { className: "inline-flex items-center gap-1.5" }, React.createElement("span", { className: "w-2.5 h-2.5 rounded-sm bg-emerald-500/80 border border-emerald-300" }), "Todo / Running (AI)"), React.createElement("span", { className: "inline-flex items-center gap-1.5" }, React.createElement("span", { className: "w-2.5 h-2.5 rounded-sm bg-sky-500/80 border border-sky-300" }), "Dispatcher (0 tok)"), React.createElement("span", { className: "inline-flex items-center gap-1.5" }, React.createElement("span", { className: "w-2.5 h-2.5 rounded-sm bg-violet-500/80 border border-violet-300" }), "Done"))), React.createElement("div", { className: "w-full overflow-x-auto zfk-scrollbar bg-slate-950/90 border border-slate-800 rounded-xl p-4 shadow-inner" }, (() => {
			const svgEl = React.createElement;
			const node = (x, y, w, h, fill, stroke, title, subtitle, badge) => svgEl("g", { key: title + x + y }, svgEl("rect", {
				x,
				y,
				width: w,
				height: h,
				rx: 10,
				fill,
				stroke,
				strokeWidth: 1.5
			}), svgEl("text", {
				x: x + w / 2,
				y: y + 19,
				textAnchor: "middle",
				fill: "#f8fafc",
				fontSize: 12,
				fontWeight: "700",
				fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace"
			}, title), svgEl("text", {
				x: x + w / 2,
				y: y + 35,
				textAnchor: "middle",
				fill: "#cbd5e1",
				fontSize: 10,
				fontFamily: "ui-sans-serif, system-ui, sans-serif"
			}, subtitle), badge && svgEl("text", {
				x: x + w / 2,
				y: y + 48,
				textAnchor: "middle",
				fill: "#94a3b8",
				fontSize: 9,
				fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace"
			}, badge));
			const pill = (cx, cy, w, text, textColor = "#e2e8f0", borderColor = "#334155") => svgEl("g", { key: text + cx + cy }, svgEl("rect", {
				x: cx - w / 2,
				y: cy - 9,
				width: w,
				height: 18,
				rx: 9,
				fill: "#020617",
				stroke: borderColor,
				strokeWidth: 1
			}), svgEl("text", {
				x: cx,
				y: cy + 3,
				textAnchor: "middle",
				fill: textColor,
				fontSize: 9.5,
				fontWeight: "600",
				fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace"
			}, text));
			return svgEl("svg", {
				viewBox: "0 0 1160 572",
				className: "w-full min-w-[920px] h-auto block select-none",
				role: "img",
				"aria-label": "Zero Factory 13-stage state machine diagram across Human, Todo, Running, and Done columns"
			}, svgEl("defs", null, svgEl("marker", {
				id: "zfk-arrow",
				viewBox: "0 0 10 10",
				refX: 8,
				refY: 5,
				markerWidth: 6,
				markerHeight: 6,
				orient: "auto-start-reverse"
			}, svgEl("path", {
				d: "M 0 1 L 10 5 L 0 9 z",
				fill: "#94a3b8"
			})), svgEl("marker", {
				id: "zfk-arrow-amber",
				viewBox: "0 0 10 10",
				refX: 8,
				refY: 5,
				markerWidth: 6,
				markerHeight: 6,
				orient: "auto-start-reverse"
			}, svgEl("path", {
				d: "M 0 1 L 10 5 L 0 9 z",
				fill: "#fbbf24"
			})), svgEl("marker", {
				id: "zfk-arrow-emerald",
				viewBox: "0 0 10 10",
				refX: 8,
				refY: 5,
				markerWidth: 6,
				markerHeight: 6,
				orient: "auto-start-reverse"
			}, svgEl("path", {
				d: "M 0 1 L 10 5 L 0 9 z",
				fill: "#34d399"
			})), svgEl("marker", {
				id: "zfk-arrow-rose",
				viewBox: "0 0 10 10",
				refX: 8,
				refY: 5,
				markerWidth: 6,
				markerHeight: 6,
				orient: "auto-start-reverse"
			}, svgEl("path", {
				d: "M 0 1 L 10 5 L 0 9 z",
				fill: "#fb7185"
			}))), svgEl("rect", {
				x: 14,
				y: 12,
				width: 1132,
				height: 198,
				rx: 12,
				fill: "#0f172a",
				stroke: "#1e293b",
				strokeWidth: 1
			}), svgEl("text", {
				x: 30,
				y: 31,
				fill: "#818cf8",
				fontSize: 10,
				fontWeight: "700",
				letterSpacing: "0.08em"
			}, "PHASE 1 • INTAKE & SEQUENTIAL EGM TRIAGE"), svgEl("rect", {
				x: 14,
				y: 246,
				width: 1132,
				height: 166,
				rx: 12,
				fill: "#0f172a",
				stroke: "#1e293b",
				strokeWidth: 1
			}), svgEl("text", {
				x: 224,
				y: 265,
				fill: "#34d399",
				fontSize: 10,
				fontWeight: "700",
				letterSpacing: "0.08em"
			}, "PHASE 2 • AUTONOMOUS BUILD, PRECOMMIT, PR REVIEW & HUMAN MERGE"), svgEl("rect", {
				x: 14,
				y: 446,
				width: 1132,
				height: 116,
				rx: 12,
				fill: "#0f172a",
				stroke: "#1e293b",
				strokeWidth: 1
			}), svgEl("text", {
				x: 500,
				y: 465,
				fill: "#fbbf24",
				fontSize: 10,
				fontWeight: "700",
				letterSpacing: "0.08em"
			}, "PHASE 3 • SELF-HEALING RECOVERY & HUMAN ESCALATION"), svgEl("path", {
				d: "M 182 100 L 244 100",
				stroke: "#94a3b8",
				strokeWidth: 1.5,
				fill: "none",
				markerEnd: "url(#zfk-arrow)"
			}), svgEl("text", {
				x: 213,
				y: 92,
				textAnchor: "middle",
				fill: "#cbd5e1",
				fontSize: 9
			}, "Grill / EGM"), svgEl("path", {
				d: "M 320 128 L 320 150",
				stroke: "#94a3b8",
				strokeWidth: 1.4,
				strokeDasharray: "4 3",
				fill: "none",
				markerEnd: "url(#zfk-arrow)"
			}), svgEl("text", {
				x: 294,
				y: 143,
				textAnchor: "middle",
				fill: "#94a3b8",
				fontSize: 9
			}, "ask Q"), svgEl("path", {
				d: "M 368 152 L 368 130",
				stroke: "#94a3b8",
				strokeWidth: 1.4,
				strokeDasharray: "4 3",
				fill: "none",
				markerEnd: "url(#zfk-arrow)"
			}), svgEl("text", {
				x: 396,
				y: 143,
				textAnchor: "middle",
				fill: "#94a3b8",
				fontSize: 9
			}, "reply"), svgEl("path", {
				d: "M 442 100 L 506 100",
				stroke: "#94a3b8",
				strokeWidth: 1.5,
				fill: "none",
				markerEnd: "url(#zfk-arrow)"
			}), svgEl("text", {
				x: 474,
				y: 92,
				textAnchor: "middle",
				fill: "#cbd5e1",
				fontSize: 9
			}, "spec ready"), svgEl("path", {
				d: "M 686 100 L 752 100",
				stroke: "#94a3b8",
				strokeWidth: 1.5,
				fill: "none",
				markerEnd: "url(#zfk-arrow)"
			}), svgEl("text", {
				x: 719,
				y: 92,
				textAnchor: "middle",
				fill: "#cbd5e1",
				fontSize: 9
			}, "audited"), svgEl("path", {
				d: "M 847 72 L 847 50 L 344 50 L 344 70",
				stroke: "#fb7185",
				strokeWidth: 1.4,
				strokeDasharray: "4 3",
				fill: "none",
				markerEnd: "url(#zfk-arrow-rose)"
			}), pill(595, 50, 146, "reject (2–3 rounds)", "#fda4af", "#881337"), svgEl("path", {
				d: "M 847 128 L 847 228 L 119 228 L 119 300",
				stroke: "#34d399",
				strokeWidth: 1.8,
				fill: "none",
				markerEnd: "url(#zfk-arrow-emerald)"
			}), pill(495, 228, 224, "approve [--split] ➔ Todo (building)", "#6ee7b7", "#065f46"), node(32, 72, 150, 56, "#3b0724", "#f43f5e", "triage", "Human Column", "human • 0 tokens"), node(246, 72, 196, 56, "#064e3b", "#10b981", "grill / spec_draft", "Todo ➔ Running", "zf-orchestrator"), node(246, 152, 196, 48, "#3b0724", "#f43f5e", "interview", "Human Column • Q&A", null), node(508, 72, 178, 56, "#064e3b", "#10b981", "spec_audit", "Todo ➔ Running", "zf-goldfish"), node(754, 72, 186, 56, "#3b0724", "#f43f5e", "spec_approval", "Human Column", "human • approve/reject"), svgEl("path", {
				d: "M 206 331 L 274 331",
				stroke: "#94a3b8",
				strokeWidth: 1.5,
				fill: "none",
				markerEnd: "url(#zfk-arrow)"
			}), svgEl("text", {
				x: 240,
				y: 323,
				textAnchor: "middle",
				fill: "#cbd5e1",
				fontSize: 9
			}, "exit 0"), svgEl("path", {
				d: "M 456 331 L 524 331",
				stroke: "#94a3b8",
				strokeWidth: 1.5,
				fill: "none",
				markerEnd: "url(#zfk-arrow)"
			}), svgEl("text", {
				x: 490,
				y: 323,
				textAnchor: "middle",
				fill: "#cbd5e1",
				fontSize: 9
			}, "PR opened"), svgEl("path", {
				d: "M 706 331 L 774 331",
				stroke: "#34d399",
				strokeWidth: 1.6,
				fill: "none",
				markerEnd: "url(#zfk-arrow-emerald)"
			}), svgEl("text", {
				x: 740,
				y: 323,
				textAnchor: "middle",
				fill: "#6ee7b7",
				fontSize: 9
			}, "approved"), svgEl("path", {
				d: "M 950 331 L 1008 331",
				stroke: "#34d399",
				strokeWidth: 1.6,
				fill: "none",
				markerEnd: "url(#zfk-arrow-emerald)"
			}), svgEl("text", {
				x: 979,
				y: 323,
				textAnchor: "middle",
				fill: "#6ee7b7",
				fontSize: 9
			}, "merged"), svgEl("path", {
				d: "M 366 302 L 366 282 L 166 282 L 166 300",
				stroke: "#fbbf24",
				strokeWidth: 1.4,
				strokeDasharray: "4 3",
				fill: "none",
				markerEnd: "url(#zfk-arrow-amber)"
			}), pill(266, 282, 134, "precommit fail (≤3x)", "#fde68a", "#78350f"), svgEl("path", {
				d: "M 616 360 L 616 390 L 162 390 L 162 362",
				stroke: "#fbbf24",
				strokeWidth: 1.4,
				strokeDasharray: "4 3",
				fill: "none",
				markerEnd: "url(#zfk-arrow-amber)"
			}), pill(505, 390, 198, "changes requested ➔ building", "#fde68a", "#78350f"), svgEl("path", {
				d: "M 366 360 L 366 429 L 465 429 L 465 474",
				stroke: "#fbbf24",
				strokeWidth: 1.6,
				fill: "none",
				markerEnd: "url(#zfk-arrow-amber)"
			}), pill(465, 429, 236, "3x retries exhausted (recovery = 0)", "#fde68a", "#78350f"), svgEl("path", {
				d: "M 340 504 L 112 504 L 112 362",
				stroke: "#34d399",
				strokeWidth: 1.6,
				fill: "none",
				markerEnd: "url(#zfk-arrow-emerald)"
			}), pill(226, 504, 134, "recover --guidance", "#6ee7b7", "#065f46"), svgEl("path", {
				d: "M 590 504 L 774 504",
				stroke: "#fb7185",
				strokeWidth: 1.6,
				fill: "none",
				markerEnd: "url(#zfk-arrow-rose)"
			}), pill(682, 504, 166, "report-bug / block / 2nd", "#fda4af", "#881337"), svgEl("path", {
				d: "M 863 532 L 863 549 L 62 549 L 62 362",
				stroke: "#94a3b8",
				strokeWidth: 1.3,
				strokeDasharray: "4 3",
				fill: "none",
				markerEnd: "url(#zfk-arrow)"
			}), pill(465, 549, 224, "human ⚡ Recover Task ➔ building", "#cbd5e1", "#334155"), node(32, 302, 174, 58, "#064e3b", "#10b981", "building", "Todo ➔ Running", "zf-builder"), node(276, 302, 180, 58, "#0c4a6e", "#38bdf8", "packaging", "Running (awaiting_pr)", "dispatcher • 0 tokens"), node(526, 302, 180, 58, "#064e3b", "#10b981", "review", "Todo ➔ Running", "zf-reviewer (≤2 rnds)"), node(776, 302, 174, 58, "#134e4a", "#14b8a6", "awaiting_merge", "Human Column (Top)", "human • PR ready"), node(1010, 302, 118, 58, "#2e1065", "#a78bfa", "done", "Done Column", "terminal • FTS5"), node(340, 476, 250, 56, "#78350f", "#f59e0b", "recovery", "Todo ➔ Running (Max 1x)", "zf-orchestrator"), node(776, 476, 174, 56, "#4c0519", "#f43f5e", "blocked", "Human Column", "human • escalation"));
		})())), React.createElement("div", { className: "space-y-3 pt-3 border-t border-slate-800" }, React.createElement("div", { className: "text-xs font-bold text-slate-200 uppercase tracking-wider" }, "End-to-End Autonomous Execution Flow"), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs" }, [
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
		].map((step, idx) => React.createElement("div", {
			key: idx,
			className: "bg-slate-950/80 border border-slate-700/80 rounded-xl p-3.5 flex flex-col justify-between space-y-2 relative group hover:border-slate-500 transition-colors shadow-sm"
		}, React.createElement("div", { className: "space-y-1.5" }, React.createElement("div", { className: "flex items-center justify-between gap-1" }, React.createElement("span", { className: "w-6 h-6 rounded-full bg-indigo-900/90 text-indigo-100 font-mono font-bold text-xs flex items-center justify-center shrink-0 border border-indigo-500/60 shadow-xs" }, step.num), React.createElement("span", { className: "text-xs font-mono px-2 py-0.5 rounded border font-bold truncate shadow-xs " + step.bcolor }, step.badge)), React.createElement("div", { className: "text-xs font-bold text-white leading-tight pt-0.5" }, step.title), React.createElement("p", { className: "text-xs text-slate-200 leading-snug m-0 font-normal break-words" }, step.desc)))))), React.createElement("div", { className: "grid grid-cols-1 md:grid-cols-2 gap-3.5 pt-2" }, React.createElement("div", { className: "p-4.5 bg-purple-950/50 border border-purple-600/70 rounded-xl space-y-2 text-xs shadow-sm" }, React.createElement("div", { className: "font-bold flex items-center gap-2 text-purple-200 text-sm" }, "↩️ Reviewer Feedback Loop:"), React.createElement("p", { className: "text-slate-100 text-xs leading-relaxed m-0 font-normal" }, "When ", React.createElement("span", { className: "font-mono text-purple-200 bg-slate-900 px-1.5 py-0.5 rounded border border-purple-500/60 font-bold" }, "zf-reviewer"), " requests changes during review rounds in ", React.createElement("span", { className: "font-mono text-emerald-200 bg-slate-900 px-1.5 py-0.5 rounded border border-emerald-500/60 font-bold" }, "Running"), ", the dispatcher routes the ticket back to ", React.createElement("span", { className: "font-mono text-sky-200 bg-slate-900 px-1.5 py-0.5 rounded border border-sky-500/60 font-bold" }, "Todo"), " assigned to ", React.createElement("span", { className: "font-mono text-emerald-200 bg-slate-900 px-1.5 py-0.5 rounded border border-emerald-500/60 font-bold" }, "zf-builder"), ". The builder updates code and tests on the same branch, triggering automatic re-review.")), React.createElement("div", { className: "p-4.5 bg-amber-950/40 border border-amber-600/70 rounded-xl space-y-2 text-xs shadow-sm" }, React.createElement("div", { className: "font-bold flex items-center gap-2 text-amber-200 text-sm" }, "🛡️ Human-in-the-Loop (HITL) Safety Gates:"), React.createElement("p", { className: "text-slate-100 text-xs leading-relaxed m-0 font-normal" }, React.createElement("strong", { className: "text-amber-200 font-bold" }, "PR Merge Gate: "), "Agents NEVER auto-merge to main. Every task produces an isolated PR; approved tasks surface at the top of ", React.createElement("span", { className: "font-mono text-teal-200 bg-slate-900 px-1.5 py-0.5 rounded border border-teal-500/60 font-bold" }, "Human (awaiting_merge)"), " until a human reviews and merges on GitHub. ", React.createElement("strong", { className: "text-amber-200 font-bold" }, "Autonomous Recovery & Escalation: "), "3× failure-exhausted tasks route once to ", React.createElement("span", { className: "font-mono text-amber-200 bg-slate-900 px-1.5 py-0.5 rounded border border-amber-500/60 font-bold" }, "Todo (recovery)"), " for ", React.createElement("span", { className: "font-mono text-purple-200 bg-slate-900 px-1.5 py-0.5 rounded border border-purple-500/60 font-bold" }, "zf-orchestrator"), " diagnosis before escalating to ", React.createElement("span", { className: "font-mono text-rose-200 bg-slate-900 px-1.5 py-0.5 rounded border border-rose-500/60 font-bold" }, "Human (blocked)"), ".")))));
	};
	const renderSpecialistsSection = () => {
		return React.createElement("div", { className: "space-y-5" }, React.createElement("div", { className: "grid grid-cols-1 md:grid-cols-2 lg:grid-cols-2 xl:grid-cols-4 gap-5" }, [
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
		].map((agent, i) => React.createElement("div", {
			key: i,
			className: "flex flex-col bg-slate-900/80 border rounded-2xl p-5 space-y-4 shadow-lg " + agent.color.split(" ")[0]
		}, React.createElement("div", { className: "flex items-center justify-between gap-2" }, React.createElement("h3", { className: "text-base font-bold text-white font-mono m-0" }, agent.name), React.createElement("span", { className: "text-xs font-bold px-2.5 py-1 rounded-full border shadow-xs " + agent.color }, agent.badge)), React.createElement("p", { className: "text-xs font-bold text-slate-200 m-0" }, agent.title), React.createElement("p", { className: "text-xs text-slate-100 leading-relaxed m-0 flex-1 font-normal" }, agent.desc), React.createElement("div", { className: "space-y-2 pt-3 border-t border-slate-700/80" }, React.createElement("span", { className: "text-xs font-bold text-slate-200 uppercase tracking-wider block" }, "Core Responsibilities:"), React.createElement("ul", { className: "list-disc list-inside space-y-1.5 text-xs text-slate-200 m-0 p-0 leading-relaxed font-normal" }, agent.responsibilities.map((r, idx) => React.createElement("li", {
			key: idx,
			className: "leading-relaxed"
		}, r)))), React.createElement("div", { className: "pt-3 text-xs font-mono text-slate-300 border-t border-slate-700/70 flex items-center justify-between gap-2" }, React.createElement("span", { className: "font-semibold text-slate-300" }, "Profile Path:"), React.createElement("span", { className: "text-indigo-200 bg-slate-950 px-2 py-1 rounded-md border border-slate-700 font-bold select-all" }, agent.dir))))), React.createElement("div", { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs" }, React.createElement("div", { className: "space-y-1" }, React.createElement("div", { className: "font-bold text-indigo-300" }, "🤖 Unified Agents Tab (AI Sessions • Activity • Summaries • Repository Memory)"), React.createElement("p", { className: "text-slate-200 leading-relaxed m-0 font-normal" }, "Monitor live Active/Stuck/Idle status, stop running sessions, click any specialist card to filter AI Sessions and the board-scoped Activity timeline, review deterministic Overview Summaries & opt-in AI Session Analytics (with 1-click Create Task), or browse/reflect Repository Memory from a single top-level Agents view.")), React.createElement("button", {
			type: "button",
			className: "px-3.5 py-2 rounded-xl text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white shadow-xs transition-colors cursor-pointer shrink-0",
			onClick: () => setActiveView && setActiveView("agents")
		}, "Open Agents Tab →")));
	};
	const renderLifecycleSection = () => {
		return React.createElement("div", { className: "space-y-6" }, React.createElement("div", { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-4 shadow-md" }, React.createElement("h3", { className: "text-sm font-bold text-white m-0 flex items-center gap-2 tracking-wide" }, "🔄 4-Column Actor-Based Kanban Workflow"), React.createElement("div", { className: "grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 pt-1" }, [
			{
				id: "human",
				title: "Human",
				desc: "All human decision gates & escalations (0 LLM tokens), sorted by urgency: awaiting_merge, spec_approval, interview, blocked, triage.",
				trigger: "Goal created, PR approved, or escalation"
			},
			{
				id: "todo",
				title: "Todo",
				desc: "AI execution queue waiting for concurrency slots across 6 stages: grill, spec_draft, spec_audit, building, review, and recovery.",
				trigger: "Activated by human, approved, scanner, or rework"
			},
			{
				id: "running",
				title: "Running",
				desc: "Active AI worker sessions inside isolated Git worktrees plus deterministic packaging (precommit & PR, 0 LLM tokens).",
				trigger: "Autonomous pickup by dispatcher"
			},
			{
				id: "done",
				title: "Done",
				desc: "Terminal completed & merged tickets. Worktrees pruned and repository memory extracted to SQLite FTS5.",
				trigger: "PR merged on GitHub or closed"
			}
		].map((c) => React.createElement("div", {
			key: c.id,
			className: "bg-slate-950/80 border border-slate-700/80 rounded-xl p-4.5 space-y-2.5 shadow-sm"
		}, React.createElement("div", { className: "flex items-center justify-between gap-2" }, React.createElement("span", { className: "text-sm font-bold uppercase tracking-wider text-indigo-300" }, c.title), React.createElement("span", { className: "text-xs font-mono font-semibold px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-200" }, c.id)), React.createElement("p", { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" }, c.desc), React.createElement("div", { className: "text-xs text-slate-300 pt-2 border-t border-slate-800 font-medium flex items-center justify-between gap-2 flex-wrap" }, React.createElement("span", null, "Trigger:"), React.createElement("span", { className: "text-white font-semibold bg-slate-900 px-2 py-0.5 rounded border border-slate-700/80" }, c.trigger)))))), React.createElement("div", { className: "bg-gradient-to-br from-purple-950/50 via-slate-900/80 to-slate-900/80 border border-purple-600/70 rounded-2xl p-4 sm:p-6 space-y-3 shadow-md" }, React.createElement("div", { className: "flex items-center gap-3" }, React.createElement("div", { className: "p-2.5 rounded-xl bg-purple-900/80 text-purple-200 border border-purple-500/50 shadow-xs" }, renderPrIcon("w-4 h-4")), React.createElement("h3", { className: "text-base font-bold text-white m-0 tracking-wide" }, "Pull Request Tracking & Verification")), React.createElement("p", { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" }, "Tasks with active GitHub Pull Requests display an interactive PR link badge directly on the Kanban card. You can click the badge to jump straight to the GitHub review interface. Use the toolbar's ", React.createElement("span", { className: "font-mono text-purple-200 bg-slate-900 px-1.5 py-0.5 rounded border border-purple-500/60 font-bold text-xs" }, "Has PR"), " filter button to instantly isolate all tickets currently under active Pull Request review.")), React.createElement("div", { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-4 shadow-md" }, React.createElement("div", { className: "flex items-center justify-between flex-wrap gap-2 pb-2 border-b border-slate-800" }, React.createElement("h3", { className: "text-sm font-bold text-white m-0 flex items-center gap-2 tracking-wide" }, "🛠️ Self-Healing, Process Reaping & Autonomous Recovery"), React.createElement("span", { className: "text-xs font-mono text-emerald-200 bg-emerald-950/80 px-3 py-1 rounded-md border border-emerald-500/60 font-semibold" }, "3-Tier Fault Tolerance")), React.createElement("p", { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" }, "Tasks that fail build or test gates, hit worker crashes, or hang never get silently stranded. Zero Factory employs a three-tier recovery model combining deterministic zero-token process reaping, autonomous agent diagnosis, and human override gates:"), React.createElement("div", { className: "grid grid-cols-1 md:grid-cols-3 gap-4 pt-1 text-xs" }, [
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
		].map((tier, idx) => React.createElement("div", {
			key: idx,
			className: "bg-slate-950/80 border border-slate-700/80 rounded-xl p-4.5 space-y-2.5 shadow-sm"
		}, React.createElement("div", { className: "flex items-center justify-between gap-2" }, React.createElement("span", { className: "text-xs font-bold text-white tracking-wide" }, tier.title), React.createElement("span", { className: "text-[10px] font-mono px-2 py-0.5 rounded border font-semibold " + tier.badgeColor }, tier.badge)), React.createElement("p", { className: "text-xs text-slate-200 leading-relaxed m-0 font-normal" }, tier.desc))))));
	};
	const renderWorktreesSection = () => {
		return React.createElement("div", { className: "space-y-6" }, React.createElement("div", { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-4 shadow-md" }, React.createElement("h3", { className: "text-sm font-bold text-white m-0 tracking-wide" }, "🌳 The Git Worktree Isolation Model"), React.createElement("p", { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" }, "In traditional multi-agent systems, agents operate on the primary repository directory. This causes uncommitted file clashes, stash corruptions, and broken builds when parallel tasks run. Zero Factory completely eliminates this failure mode using dedicated Git worktrees."), React.createElement("div", { className: "p-4.5 bg-slate-950 border border-slate-700 rounded-xl space-y-2 font-mono text-xs text-slate-100 shadow-inner" }, React.createElement("div", { className: "text-indigo-300 font-bold" }, "# Workspace Directory Structure"), React.createElement("div", { className: "text-white font-bold" }, "~/.zerofactory/workspaces/<board_slug>/"), React.createElement("div", { className: "pl-4 text-slate-300" }, "├── repos/"), React.createElement("div", { className: "pl-8 text-slate-300" }, "└── my-repo/              # Pristine origin mirror (auto-cloned on board setup, untouched by workers)"), React.createElement("div", { className: "pl-4 text-emerald-300 font-bold" }, "└── worktrees/"), React.createElement("div", { className: "pl-8 text-emerald-300 font-semibold" }, "├── zf-dev-9a4f210b/      # Isolated worktree for Task 1"), React.createElement("div", { className: "pl-12 text-slate-400" }, "└── my-repo/"), React.createElement("div", { className: "pl-8 text-emerald-300 font-semibold" }, "└── zf-dev-b72e189c/      # Isolated worktree for Task 2"), React.createElement("div", { className: "pl-12 text-slate-400" }, "└── my-repo/")), React.createElement("div", { className: "grid grid-cols-1 md:grid-cols-3 gap-4 pt-2" }, [
			{
				title: "Auto-Clone & Guardrail",
				desc: "Repositories auto-clone into repos/ on board creation and worktree setup; if missing or auth fails, a Dashboard warning banner provides a one-click Clone Now button."
			},
			{
				title: "No Branch Conflicts",
				desc: "Workers branch cleanly from main without touching your active unstaged edits."
			},
			{
				title: "Parallel Test Suites & Cleanup",
				desc: "Multiple test runs execute simultaneously without file lock collisions, and merged worktrees are pruned automatically."
			}
		].map((item, idx) => React.createElement("div", {
			key: idx,
			className: "p-4 bg-slate-950/80 border border-slate-700/80 rounded-xl space-y-1.5 shadow-sm"
		}, React.createElement("h4", { className: "text-xs font-bold text-white m-0" }, item.title), React.createElement("p", { className: "text-xs text-slate-200 leading-relaxed m-0 font-normal" }, item.desc))))));
	};
	const renderQualitySection = () => {
		return React.createElement("div", { className: "space-y-6" }, React.createElement("div", { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-5 shadow-md" }, React.createElement("div", { className: "flex items-center justify-between flex-wrap gap-2 pb-3 border-b border-slate-800" }, React.createElement("h3", { className: "text-base font-bold text-white m-0 flex items-center gap-2 tracking-wide" }, React.createElement("span", null, "⚡"), "Deterministic Precommit Pipeline (.zerofactory/precommit.sh)"), React.createElement("span", { className: "text-xs font-mono px-2.5 py-0.5 rounded-full font-bold bg-amber-950/80 text-amber-300 border border-amber-800/60" }, "Automated Quality Gate")), React.createElement("p", { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" }, "Zero Factory guarantees that no broken code, unformatted files, or failing tests reach a Pull Request. Before any commit or PR is generated, the dispatcher deterministically executes ", React.createElement("span", { className: "font-mono text-amber-300 bg-slate-950 px-1.5 py-0.5 rounded border border-slate-700 font-semibold" }, ".zerofactory/precommit.sh"), " inside the task's isolated Git worktree (timeout configurable via Settings → Precommit Timeout, default 300s, overridable via ", React.createElement("span", { className: "font-mono text-slate-200" }, "ZEROFACTORY_PRECOMMIT_TIMEOUT_SECONDS"), ") across three standard verification phases:"), React.createElement("div", { className: "grid grid-cols-1 md:grid-cols-3 gap-4" }, [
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
		].map((p, idx) => React.createElement("div", {
			key: idx,
			className: "bg-slate-950/80 border border-slate-700/80 rounded-xl p-4.5 space-y-2 shadow-sm"
		}, React.createElement("div", { className: "flex items-center gap-2 font-bold text-white text-xs" }, React.createElement("span", null, p.icon), p.phase), React.createElement("p", { className: "text-xs text-slate-200 leading-relaxed m-0 font-normal" }, p.desc)))), React.createElement("div", { className: "p-4.5 bg-amber-950/40 border border-amber-600/70 rounded-xl space-y-2 text-xs shadow-sm" }, React.createElement("div", { className: "font-bold flex items-center gap-2 text-amber-200 text-sm" }, "🔁 Self-Healing Auto-Fix Feedback Loop:"), React.createElement("p", { className: "text-slate-100 text-xs leading-relaxed m-0 font-normal" }, "If precommit checks fail, the dispatcher does ", React.createElement("strong", { className: "text-white" }, "not"), " abandon the task or bother human reviewers. It captures the exact terminal stdout/stderr failure logs and re-spawns ", React.createElement("span", { className: "font-mono text-emerald-200 bg-slate-900 px-1.5 py-0.5 rounded border border-emerald-500/60 font-bold" }, "zf-builder"), " with the error trace to auto-fix regressions (up to 3 retries) before opening the PR.")), React.createElement("div", { className: "flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2 text-xs text-slate-300 font-medium" }, React.createElement("span", null, "Setup trigger: 1-click warning banner on Kanban board, Board Settings modal, or CLI:"), React.createElement("span", { className: "font-mono text-amber-300 bg-slate-950 px-2.5 py-1 rounded-lg border border-slate-700 select-all shrink-0" }, "hermes zerofactory setup-repo --board <slug>"))), React.createElement("div", { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-5 shadow-md" }, React.createElement("div", { className: "flex items-center justify-between flex-wrap gap-2 pb-3 border-b border-slate-800" }, React.createElement("h3", { className: "text-base font-bold text-white m-0 flex items-center gap-2 tracking-wide" }, React.createElement("span", null, "🚀"), "Worktree Pre-Start Hook (.zerofactory/prestart.sh)"), React.createElement("span", { className: "text-xs font-mono px-2.5 py-0.5 rounded-full font-bold bg-emerald-950/80 text-emerald-300 border border-emerald-800/60" }, "0-Token Worktree Bootstrap")), React.createElement("p", { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" }, "Before launching ", React.createElement("span", { className: "font-mono text-emerald-200 bg-slate-950 px-1.5 py-0.5 rounded border border-emerald-700/60 font-semibold" }, "zf-builder"), " or ", React.createElement("span", { className: "font-mono text-emerald-200 bg-slate-950 px-1.5 py-0.5 rounded border border-emerald-700/60 font-semibold" }, "zf-reviewer"), " inside a task worktree, the dispatcher checks for ", React.createElement("span", { className: "font-mono text-emerald-300 bg-slate-950 px-1.5 py-0.5 rounded border border-slate-700 font-semibold" }, ".zerofactory/prestart.sh"), " and runs it deterministically (300s default timeout; bypass via ", React.createElement("span", { className: "font-mono text-slate-200" }, "ZEROFACTORY_SKIP_PRESTART=1"), ") so workers never waste initial turns hydrating dependencies or probing the environment:"), React.createElement("div", { className: "grid grid-cols-1 md:grid-cols-3 gap-4" }, [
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
		].map((p, idx) => React.createElement("div", {
			key: idx,
			className: "bg-slate-950/80 border border-slate-700/80 rounded-xl p-4.5 space-y-2 shadow-sm"
		}, React.createElement("div", { className: "flex items-center gap-2 font-bold text-white text-xs" }, React.createElement("span", null, p.icon), p.phase), React.createElement("p", { className: "text-xs text-slate-200 leading-relaxed m-0 font-normal" }, p.desc)))), React.createElement("div", { className: "flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2 text-xs text-slate-300 font-medium" }, React.createElement("span", null, "Setup trigger: 1-click recommendation banner on Kanban board, Board Settings modal, or CLI:"), React.createElement("span", { className: "font-mono text-emerald-300 bg-slate-950 px-2.5 py-1 rounded-lg border border-slate-700 select-all shrink-0" }, "hermes zerofactory setup-prestart --board <slug>"))), React.createElement("div", { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-5 shadow-md" }, React.createElement("div", { className: "flex items-center justify-between flex-wrap gap-2 pb-3 border-b border-slate-800" }, React.createElement("h3", { className: "text-base font-bold text-white m-0 flex items-center gap-2 tracking-wide" }, React.createElement("span", null, "📖"), "OpenWiki Architecture Knowledge Base (openwiki/)"), React.createElement("span", { className: "text-xs font-mono px-2.5 py-0.5 rounded-full font-bold bg-sky-950/80 text-sky-300 border border-sky-800/60" }, "Context Optimization (30–40% Token Savings)")), React.createElement("p", { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" }, "Autonomous coding agents frequently burn thousands of unnecessary tokens by blindly grepping directories and reading irrelevant source files. Zero Factory adopts the ", React.createElement("strong", { className: "text-white" }, "OpenWiki / Docs for Agents"), " standard: a pre-digested, machine-readable architectural knowledge base located in ", React.createElement("span", { className: "font-mono text-sky-300 bg-slate-950 px-1.5 py-0.5 rounded border border-slate-700 font-semibold" }, "openwiki/"), " and referenced in ", React.createElement("span", { className: "font-mono text-sky-300 bg-slate-950 px-1.5 py-0.5 rounded border border-slate-700 font-semibold" }, "AGENTS.md"), "."), React.createElement("div", { className: "grid grid-cols-1 md:grid-cols-3 gap-4" }, [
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
		].map((w, idx) => React.createElement("div", {
			key: idx,
			className: "bg-slate-950/80 border border-slate-700/80 rounded-xl p-4.5 space-y-2 shadow-sm"
		}, React.createElement("div", { className: "flex items-center gap-2 font-bold text-white text-xs font-mono" }, React.createElement("span", null, w.icon), w.title), React.createElement("p", { className: "text-xs text-slate-200 leading-relaxed m-0 font-normal" }, w.desc)))), React.createElement("div", { className: "p-4.5 bg-sky-950/50 border border-sky-500/70 rounded-xl space-y-2 text-xs shadow-sm" }, React.createElement("div", { className: "font-bold flex items-center gap-2 text-sky-200 text-sm" }, "🎯 Key Agent Benefits:"), React.createElement("ul", { className: "text-slate-100 text-xs leading-relaxed m-0 pl-4 space-y-1 font-normal list-disc" }, React.createElement("li", null, React.createElement("strong", { className: "text-white" }, "30–40% Token Savings:"), " Slashes exploratory grep_search, find_by_name, and random file reads by up to 40%."), React.createElement("li", null, React.createElement("strong", { className: "text-white" }, "Prevents Context Drift:"), " Prevents agents from hallucinating outdated conventions or diverging from established patterns."), React.createElement("li", null, React.createElement("strong", { className: "text-white" }, "Native MCP Tools (Zero ENV):"), " Pre-configured stdio MCP server (openwiki_begin, openwiki_submit_page, openwiki_search) with 0 external API keys or manual exports required."), React.createElement("li", null, React.createElement("strong", { className: "text-white" }, "Fast Onboarding:"), " New tasks start immediately with full architectural orientation in a single compact markdown read."))), React.createElement("div", { className: "flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2 text-xs text-slate-300 font-medium" }, React.createElement("span", null, "Setup trigger: 1-click recommendation banner on Kanban board, Board Settings modal, or CLI:"), React.createElement("span", { className: "font-mono text-sky-300 bg-slate-950 px-2.5 py-1 rounded-lg border border-slate-700 select-all shrink-0" }, "hermes zerofactory setup-openwiki --board <slug>"))));
	};
	const renderMemorySection = () => {
		return React.createElement("div", { className: "space-y-6" }, React.createElement("div", { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-5 shadow-md" }, React.createElement("div", { className: "flex items-center justify-between flex-wrap gap-2 pb-3 border-b border-slate-800" }, React.createElement("h3", { className: "text-base font-bold text-white m-0 flex items-center gap-2 tracking-wide" }, React.createElement("span", null, "🧠"), "SQLite FTS5 + Git Evidence + Reflect Memory Engine"), React.createElement("span", { className: "text-xs font-mono px-2.5 py-0.5 rounded-full font-bold bg-indigo-950/80 text-indigo-300 border border-indigo-800/60" }, "Zero-Dep SQLite FTS5 • Git-Grounded • Hindsight Reflect")), React.createElement("p", { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" }, "Zero Factory stores repository conventions, architectural decisions, and bug gotchas directly in ", React.createElement("strong", { className: "text-white" }, "SQLite (board_memories)"), " indexed with built-in ", React.createElement("strong", { className: "text-white" }, "FTS5 BM25"), " — zero external vector databases or embedding runtimes required. Memories are scoped by agent role and repo paths, verified against Git ", React.createElement("span", { className: "font-mono text-indigo-300 bg-slate-950 px-1 py-0.5 rounded border border-slate-700" }, "evidence_sha"), ", and consolidated via a Hindsight-style ", React.createElement("strong", { className: "text-white" }, "Reflect"), " pass."), React.createElement("div", { className: "grid grid-cols-1 md:grid-cols-3 gap-4" }, [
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
		].map((item, idx) => React.createElement("div", {
			key: idx,
			className: "bg-slate-950/80 border border-slate-700/80 rounded-xl p-4.5 space-y-2 shadow-sm"
		}, React.createElement("div", { className: "flex items-center justify-between gap-1" }, React.createElement("div", { className: "flex items-center gap-2 font-bold text-white text-xs font-mono" }, React.createElement("span", null, item.icon), item.title), React.createElement("span", { className: "text-[10px] font-mono px-1.5 py-0.5 rounded border font-semibold " + item.badgeColor }, item.badge)), React.createElement("p", { className: "text-xs text-slate-200 leading-relaxed m-0 font-normal" }, item.desc))))), React.createElement("div", { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-4 shadow-md" }, React.createElement("div", { className: "flex items-center justify-between flex-wrap gap-2 pb-3 border-b border-slate-800" }, React.createElement("h3", { className: "text-base font-bold text-white m-0 flex items-center gap-2 tracking-wide" }, React.createElement("span", null, "🔄"), "Automated Background Recording (No Manual Tasks Needed)"), React.createElement("span", { className: "text-xs font-mono px-2.5 py-0.5 rounded-full font-bold bg-emerald-950/80 text-emerald-300 border border-emerald-800/60" }, "Zero Token Overhead")), React.createElement("p", { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" }, "Unlike traditional tools that require filing separate chore tickets to record memories, Zero Factory records repository knowledge automatically in the background:"), React.createElement("div", { className: "grid grid-cols-1 md:grid-cols-2 gap-4" }, React.createElement("div", { className: "p-4.5 bg-slate-950/80 border border-slate-700/80 rounded-xl space-y-2 shadow-sm" }, React.createElement("div", { className: "font-bold text-emerald-300 text-xs flex items-center gap-2" }, "🎉 On PR Merge / Task Completion (Done):"), React.createElement("p", { className: "text-slate-200 text-xs leading-relaxed m-0 font-normal" }, "When a PR merges on GitHub and the dispatcher marks the ticket as ", React.createElement("span", { className: "font-mono text-emerald-300 bg-slate-900 px-1 py-0.5 rounded border border-slate-700" }, "Done"), ", key architectural implementations, conventions, and test patterns are parsed and automatically committed to SQLite board_memories (indexed by FTS5).")), React.createElement("div", { className: "p-4.5 bg-slate-950/80 border border-slate-700/80 rounded-xl space-y-2 shadow-sm" }, React.createElement("div", { className: "font-bold text-purple-300 text-xs flex items-center gap-2" }, "🔍 On Review Feedback & Blockers:"), React.createElement("p", { className: "text-slate-200 text-xs leading-relaxed m-0 font-normal" }, "When reviewers leave feedback or tasks are blocked with review reasons, structured prefixes like ", React.createElement("span", { className: "font-mono text-indigo-300 bg-slate-900 px-1 py-0.5 rounded border border-slate-700" }, "GOTCHA:"), ", ", React.createElement("span", { className: "font-mono text-indigo-300 bg-slate-900 px-1 py-0.5 rounded border border-slate-700" }, "CONVENTION:"), ", or ", React.createElement("span", { className: "font-mono text-indigo-300 bg-slate-900 px-1 py-0.5 rounded border border-slate-700" }, "DECISION:"), " are automatically captured.")))), React.createElement("div", { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-4 shadow-md" }, React.createElement("h3", { className: "text-base font-bold text-white m-0 flex items-center gap-2 tracking-wide" }, React.createElement("span", null, "🏷️"), "Structured Taxonomy & Prompt Pre-Digestion"), React.createElement("div", { className: "grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 text-xs" }, [
			{
				cat: "convention",
				color: "text-indigo-300 bg-indigo-950/80 border-indigo-800/60",
				desc: "Coding styles, project layouts, test frameworks"
			},
			{
				cat: "gotcha",
				color: "text-rose-300 bg-rose-950/80 border-rose-800/60",
				desc: "Concurrency race conditions, fragile mocks, edge cases"
			},
			{
				cat: "decision",
				color: "text-emerald-300 bg-emerald-950/80 border-emerald-800/60",
				desc: "Key design choices that govern future implementations"
			},
			{
				cat: "rejected_path",
				color: "text-amber-300 bg-amber-950/80 border-amber-800/60",
				desc: "Discarded attempts to prevent repeating failed paths"
			},
			{
				cat: "rejected_proposal",
				color: "text-fuchsia-300 bg-fuchsia-950/80 border-fuchsia-800/60",
				desc: "Dismissed PO proposals (isolated from builder/reviewer prompt recall)"
			},
			{
				cat: "general",
				color: "text-slate-300 bg-slate-950/80 border-slate-700/80",
				desc: "Broad repository context and dependency nuances"
			}
		].map((t, idx) => React.createElement("div", {
			key: idx,
			className: "p-3 rounded-xl border space-y-1.5 shadow-sm " + t.color
		}, React.createElement("span", { className: "font-bold font-mono text-xs block" }, t.cat), React.createElement("p", { className: "text-[11px] text-slate-200 leading-snug m-0 font-normal" }, t.desc)))), React.createElement("div", { className: "p-4 bg-indigo-950/40 border border-indigo-600/60 rounded-xl space-y-2 text-xs" }, React.createElement("div", { className: "font-bold text-indigo-200 text-xs flex items-center gap-2" }, "🎯 Automatic Agent Injection:"), React.createElement("p", { className: "text-slate-100 text-xs leading-relaxed m-0 font-normal" }, "Before ", React.createElement("strong", { className: "text-white" }, "zf-builder"), " or ", React.createElement("strong", { className: "text-white" }, "zf-reviewer"), " launches, the dispatcher runs hybrid SQLite FTS5 BM25 + file-path overlap retrieval filtered by active status and agent role_scope. Matched conventions and gotchas are injected intact (no truncation) into the prompt."))), React.createElement("div", { className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-4 sm:p-6 space-y-4 shadow-md" }, React.createElement("h3", { className: "text-base font-bold text-white m-0 flex items-center gap-2 tracking-wide" }, React.createElement("span", null, "⚙️"), "Configuration & Settings"), React.createElement("p", { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" }, "Memory engine settings are easily accessible in the Dashboard ", React.createElement("strong", { className: "text-white" }, "Settings Tab"), " (top navigation bar):"), React.createElement("div", { className: "grid grid-cols-1 md:grid-cols-2 gap-3 text-xs" }, React.createElement("div", { className: "p-3.5 bg-slate-950/80 border border-slate-700/80 rounded-xl space-y-1" }, React.createElement("div", { className: "font-mono font-bold text-indigo-300" }, "auto_record_memory"), React.createElement("p", { className: "text-slate-200 m-0 font-normal" }, "Global switch to auto-extract structured GOTCHA:/CONVENTION:/DECISION: notes from feedback.")), React.createElement("div", { className: "p-3.5 bg-slate-950/80 border border-slate-700/80 rounded-xl space-y-1" }, React.createElement("div", { className: "font-mono font-bold text-indigo-300" }, "status & superseded_by"), React.createElement("p", { className: "text-slate-200 m-0 font-normal" }, "Tracks active, needs_reverify, and superseded lifecycle states so outdated rules never pollute prompts.")), React.createElement("div", { className: "p-3.5 bg-slate-950/80 border border-slate-700/80 rounded-xl space-y-1" }, React.createElement("div", { className: "font-mono font-bold text-indigo-300" }, "role_scope & scope_paths"), React.createElement("p", { className: "text-slate-200 m-0 font-normal" }, "Scopes memories to specific profiles (e.g. zf-reviewer) and repo paths for targeted recall and Git staleness checks.")), React.createElement("div", { className: "p-3.5 bg-slate-950/80 border border-slate-700/80 rounded-xl space-y-1" }, React.createElement("div", { className: "font-mono font-bold text-indigo-300" }, "Auto-Record Toggle"), React.createElement("p", { className: "text-slate-200 m-0 font-normal" }, "Per-board override button in Agents -> Repository Memory sub-tab header.")))));
	};
	const renderCliSection = () => {
		return React.createElement("div", { className: "space-y-5" }, [
			{
				group: "Profile & System Setup",
				cmds: [
					{
						cmd: "hermes zerofactory setup [--unattended]",
						desc: "Bootstrap zf-* profiles and optionally opt in to unattended headless approvals (--yolo)"
					},
					{
						cmd: "hermes zerofactory doctor",
						desc: "Run preflight diagnostics for git, gh auth, profiles, LLM keys, and dispatcher settings"
					},
					{
						cmd: "hermes zerofactory sync-profiles",
						desc: "Refresh SOUL.md prompts, sync non-secret root ~/.hermes/config.yaml model, providers (extra_body), and reasoning defaults (workers resolve credentials in their own scope), and disable auto skill updates across zf-* profiles"
					},
					{
						cmd: "hermes zerofactory start",
						desc: "Start the foreground dispatcher loop (requires setup)"
					},
					{
						cmd: "hermes zerofactory stop [--workers]",
						desc: "Stop the standalone dispatcher (add --workers to also terminate active task workers, scanners, PO runs, and custom crons)"
					}
				]
			},
			{
				group: "Task Management",
				cmds: [
					{
						cmd: "hermes zerofactory list",
						desc: "List all active tickets across all boards"
					},
					{
						cmd: "hermes zerofactory list --board <slug> --status running",
						desc: "Filter tickets by board and status"
					},
					{
						cmd: "hermes zerofactory create \"<title>\" --description \"<desc>\" --board <slug> --priority P1",
						desc: "Create a new ticket (background workers add --source po_ideation|idle_scanner|session_analytics_finding; po_ideation and session_analytics_finding clamp to triage/human/P3; provenance badges display on Kanban cards and in Task Detail headers)"
					},
					{
						cmd: "hermes zerofactory triage <task_id> --mode grill|egm|auto-egm",
						desc: "Dispatch a triage task to Grill-with-Docs, Sequential EGM, or Standalone Auto EGM (non-interactive draft + audit -> human approval)"
					},
					{
						cmd: "hermes zerofactory approve <task_id> [--split]",
						desc: "Approve triage specification and promote/split to Todo"
					},
					{
						cmd: "hermes zerofactory reject <task_id> --feedback \"...\"",
						desc: "Request spec revision back to zf-orchestrator"
					},
					{
						cmd: "hermes zerofactory dismiss <task_id> [--reason \"...\"]",
						desc: "Dismiss a pre-approval task or PO proposal, delete it, and record a SQLite-only rejected_proposal memory"
					},
					{
						cmd: "hermes zerofactory split <task_id> [--repos api,web]",
						desc: "Decompose multi-repo triage into sibling Todo tasks"
					},
					{
						cmd: "hermes zerofactory move <task_id> running",
						desc: "Transition ticket status"
					},
					{
						cmd: "hermes zerofactory recover <task_id> [--guidance \"...\"]",
						desc: "Recover stuck task to Todo with builder advice"
					},
					{
						cmd: "hermes zerofactory report-bug --task <task_id> --title \"...\"",
						desc: "Report internal Zero Factory defect to GitHub issues"
					},
					{
						cmd: "hermes zerofactory request-feature --task <task_id> --title \"...\"",
						desc: "File sanitized Zero Factory feature request on GitHub (reuses auto_create_github_issues)"
					},
					{
						cmd: "hermes zerofactory record-analytics --task <task_id> --board <slug> --json-file <path>",
						desc: "Persist an AI Session Analytics report into Agents -> Summaries"
					},
					{
						cmd: "hermes zerofactory block <task_id> --reason \"<reason>\"",
						desc: "Mark ticket as blocked with explanation"
					},
					{
						cmd: "hermes zerofactory comment <task_id> \"<message>\"",
						desc: "Post a comment to a ticket"
					},
					{
						cmd: "hermes zerofactory import-gh-issue <issue> [--force]",
						desc: "Import GitHub issue into human-gated Triage task"
					},
					{
						cmd: "hermes zerofactory import-gh-issue --sync",
						desc: "Batch import open issues requested for AI investigation"
					}
				]
			},
			{
				group: "Board & Dispatcher Operations",
				cmds: [
					{
						cmd: "hermes zerofactory board list",
						desc: "List all registered project boards"
					},
					{
						cmd: "hermes zerofactory board create <git_url> [--quality-mode default|thorough] [--auto-egm on|off] [--skip-ci on|off]",
						desc: "Register a new codebase board (configure quality mode, Auto EGM routing, or [skip ci] commits)"
					},
					{
						cmd: "hermes zerofactory board update <slug> [--quality-mode thorough] [--auto-egm on|off] [--skip-ci on|off]",
						desc: "Update board quality mode, Auto EGM routing, or [skip ci] commit/automerge tagging"
					},
					{
						cmd: "hermes zerofactory board disable <slug>",
						desc: "Pause a board: stop active workers/scans, skip all automation, and hide from All Boards & Cron without deleting data"
					},
					{
						cmd: "hermes zerofactory board enable <slug>",
						desc: "Re-enable a paused board and resume autonomous dispatch"
					},
					{
						cmd: "hermes zerofactory board delete <slug>",
						desc: "Delete a board and clear its scheduled scanner job"
					},
					{
						cmd: "hermes zerofactory setup-repo --board <slug>",
						desc: "Create P0 setup task to generate .zerofactory/precommit.sh"
					},
					{
						cmd: "hermes zerofactory setup-prestart --board <slug>",
						desc: "Create P0 setup task to generate .zerofactory/prestart.sh worktree bootstrap script"
					},
					{
						cmd: "hermes zerofactory setup-openwiki --board <slug>",
						desc: "Create P0 setup task to generate openwiki/ architecture docs"
					},
					{
						cmd: "hermes zerofactory setup-gh-issues --board <slug>",
						desc: "Create P0 setup task to generate GitHub Issue templates & labels"
					},
					{
						cmd: "hermes zerofactory stats",
						desc: "Show Kanban metrics, throughput, and worker states"
					},
					{
						cmd: "hermes zerofactory dispatch",
						desc: "Trigger an immediate autonomous dispatch cycle"
					},
					{
						cmd: "hermes zerofactory check-stuck",
						desc: "Audit and reap long-running or hung worker processes"
					}
				]
			},
			{
				group: "Memory & Repository Knowledge",
				cmds: [
					{
						cmd: "hermes zerofactory memory list --board <slug> [--status active] [--category rejected_proposal]",
						desc: "List persistent repository memories, conventions, or dismissed proposal history"
					},
					{
						cmd: "hermes zerofactory memory add --board <slug> \"<content>\" --category convention [--role-scope zf-reviewer] [--scope-paths path1,path2] [--supersedes <id>]",
						desc: "Record a new repository memory, optionally anchored to paths or superseding an older ID"
					},
					{
						cmd: "hermes zerofactory memory check-staleness --board <slug> [--dry-run]",
						desc: "Run zero-token Git evidence_sha staleness sweep to flag memories whose backing files changed"
					},
					{
						cmd: "hermes zerofactory memory reflect --board <slug> [--no-llm] [--dry-run]",
						desc: "Run Hindsight-style Reflect consolidation (dedup, supersede contradictions, prune stale items)"
					},
					{
						cmd: "hermes zerofactory memory delete <memory_id>",
						desc: "Delete a repository memory by ID"
					}
				]
			},
			{
				group: "Cron Automation & Migrations",
				cmds: [
					{
						cmd: "hermes zerofactory cron list [--board <slug>] [--custom-only] [--json]",
						desc: "View active built-in and custom periodic jobs, schedules, and wake-gate states"
					},
					{
						cmd: "hermes zerofactory cron get <job_id> [--json]",
						desc: "Inspect full configuration and runtime state of a built-in or custom cron job"
					},
					{
						cmd: "hermes zerofactory cron create --name <name> --kind <script|llm|both> (--interval-minutes <N> | --cron \"<expr>\") [--board <slug>] [--script <cmd>] [--prompt <text>] [--json]",
						desc: "Create a SQLite-backed custom cron job (global or board-scoped; script, llm, or script-gated both)"
					},
					{
						cmd: "hermes zerofactory cron update <job_id> [--interval-minutes <N> | --cron \"<expr>\"] [--script <cmd>] [--prompt <text>] [--enable|--disable] [--json]",
						desc: "Update a custom cron definition or tune a built-in cron schedule/toggle"
					},
					{
						cmd: "hermes zerofactory cron enable|disable <job_id>",
						desc: "Activate or pause a built-in or custom cron job immediately"
					},
					{
						cmd: "hermes zerofactory cron delete <custom_id>",
						desc: "Stop and permanently delete a custom cron job (custom-* only)"
					},
					{
						cmd: "hermes zerofactory cron run <job_id> [--wait] [--json]",
						desc: "Trigger immediate execution of a built-in or custom cron job"
					},
					{
						cmd: "hermes zerofactory cron logs <job_id> [--limit N] [--tail N] [--json]",
						desc: "Show recent cron_runs history and log output tail for a cron job"
					},
					{
						cmd: "hermes zerofactory migrate [--status]",
						desc: "Inspect or execute pending SQLite database migrations"
					}
				]
			}
		].map((g, idx) => React.createElement("div", {
			key: idx,
			className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-5 space-y-3.5 shadow-md"
		}, React.createElement("h3", { className: "text-sm font-bold uppercase tracking-wider text-indigo-300 m-0" }, g.group), React.createElement("div", { className: "space-y-2.5" }, g.cmds.map((item, cIdx) => React.createElement("div", {
			key: cIdx,
			className: "flex flex-col md:flex-row md:items-center justify-between gap-3 p-3.5 bg-slate-950 border border-slate-800 rounded-xl hover:border-slate-700 transition-colors shadow-xs"
		}, React.createElement("span", { className: "text-xs font-mono text-emerald-300 font-bold bg-slate-900 px-3 py-1.5 rounded-lg border border-slate-700 break-all select-all shadow-xs" }, item.cmd), React.createElement("span", { className: "text-xs text-slate-200 font-medium md:text-right" }, item.desc)))))));
	};
	const renderCronsSection = () => {
		return React.createElement("div", { className: "space-y-5" }, [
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
		].map((job) => React.createElement("div", {
			key: job.id,
			className: "bg-slate-900/70 border border-slate-700/80 rounded-2xl p-5 space-y-3 shadow-md"
		}, React.createElement("div", { className: "flex flex-col md:flex-row md:items-center justify-between gap-2.5" }, React.createElement("div", { className: "space-y-1.5" }, React.createElement("h3", { className: "text-base font-bold text-white m-0 tracking-wide" }, job.title), React.createElement("span", { className: "text-xs font-mono text-indigo-200 bg-slate-950 px-2.5 py-1 rounded-md border border-slate-700 font-bold select-all inline-block break-all" }, job.id)), React.createElement("div", { className: "flex items-center gap-2.5 flex-wrap" }, React.createElement("span", { className: "text-xs font-bold px-3 py-1 rounded-full bg-emerald-900/90 text-emerald-100 border border-emerald-500/70 font-mono shadow-xs" }, job.tokens), React.createElement("span", { className: "text-xs font-bold px-3 py-1 rounded-full bg-slate-800 text-slate-100 border border-slate-600 font-mono shadow-xs" }, job.interval))), React.createElement("p", { className: "text-xs text-slate-100 leading-relaxed m-0 font-normal" }, job.desc))));
	};
	const tabs = [
		{
			id: "overview",
			label: "Architecture",
			icon: "🌟"
		},
		{
			id: "specialists",
			label: "Agent Specialists",
			icon: "🤖"
		},
		{
			id: "lifecycle",
			label: "Kanban & PR Lifecycle",
			icon: "🔄"
		},
		{
			id: "worktrees",
			label: "Git Worktree Isolation",
			icon: "🌳"
		},
		{
			id: "quality",
			label: "Precommit & OpenWiki",
			icon: "🛡️"
		},
		{
			id: "memory",
			label: "Repository Memory",
			icon: "🧠"
		},
		{
			id: "cli",
			label: "CLI Cheat Sheet",
			icon: "💻"
		},
		{
			id: "crons",
			label: "Scheduled Automation",
			icon: "⏰"
		}
	];
	const backLabel = {
		board: "Board",
		agents: "Agents",
		cron: "Cron",
		settings: "Settings"
	}[previousView] || "Board";
	return React.createElement("div", { className: "space-y-6 pb-12 max-w-[1400px] mx-auto" }, React.createElement("div", { className: "flex items-center justify-between gap-3 flex-wrap" }, React.createElement("button", {
		type: "button",
		className: "inline-flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-900/90 hover:bg-slate-800 text-slate-200 hover:text-white border border-slate-700/80 transition-colors cursor-pointer",
		onClick: () => {
			if (onBack) onBack();
			else if (setActiveView) setActiveView(previousView || "board");
		}
	}, "← Back to " + backLabel), React.createElement("span", { className: "text-[11px] font-mono text-slate-400" }, "Reference Guide • Zero Factory")), React.createElement("div", { className: "relative overflow-hidden bg-gradient-to-br from-indigo-950/70 via-slate-900/90 to-purple-950/60 border border-slate-700/90 rounded-2xl p-4 sm:p-6 md:p-8 shadow-2xl" }, React.createElement("div", { className: "flex flex-col md:flex-row md:items-center justify-between gap-6 relative z-10" }, React.createElement("div", { className: "space-y-3.5" }, React.createElement("div", { className: "flex items-center gap-2.5 flex-wrap" }, React.createElement("span", { className: "px-3 py-1 rounded-full text-xs font-bold uppercase tracking-wider bg-amber-950/80 text-amber-300 border border-amber-600/70 font-mono shadow-xs" }, "⚡ Active Beta"), React.createElement("span", { className: "px-3 py-1 rounded-full text-xs font-bold uppercase tracking-wider bg-indigo-900/80 text-indigo-100 border border-indigo-500/60 font-mono shadow-xs" }, "Hermes Plugin"), React.createElement("span", { className: "px-3 py-1 rounded-full text-xs font-bold uppercase tracking-wider bg-emerald-900/80 text-emerald-100 border border-emerald-500/60 font-mono shadow-xs" }, "Zero-Token Idle Watchdogs"), React.createElement("span", { className: "px-3 py-1 rounded-full text-xs font-bold uppercase tracking-wider bg-purple-900/80 text-purple-100 border border-purple-500/60 font-mono shadow-xs" }, "Thematic Review")), React.createElement("h2", { className: "text-2xl md:text-3xl font-extrabold text-white tracking-tight m-0" }, "Zero Factory Architecture & User Guide"), React.createElement("p", { className: "text-xs md:text-sm text-slate-200 max-w-2xl leading-relaxed m-0 font-normal" }, "A 24/7 autonomous multi-agent software engineering factory built natively for Hermes Agent. Four specialist agent profiles collaborate through a durable SQLite Kanban board to decompose goals, implement features inside isolated Git worktrees, and conduct thematic PR reviews.")))), React.createElement("div", { className: "flex items-start gap-3.5 p-4 md:p-6 rounded-2xl bg-amber-950/40 border border-amber-600/70 text-amber-200 text-xs md:text-sm leading-relaxed shadow-lg" }, React.createElement("span", { className: "text-2xl shrink-0 select-none mt-0.5" }, "⚠️"), React.createElement("div", { className: "space-y-1" }, React.createElement("p", { className: "font-bold text-amber-200 text-sm m-0 flex items-center gap-2" }, "Beta Notice & High-Frequency Changes"), React.createElement("p", { className: "text-amber-300 text-xs md:text-sm m-0 leading-normal" }, "Zero Factory is currently in active beta and undergoing rapid evolution with high-frequency changes. APIs, CLI flags, configuration schemas, agent prompt templates, and internal orchestration mechanics evolve frequently. Please keep your plugin updated regularly."))), React.createElement("div", { className: "flex items-center gap-2 overflow-x-auto zfk-scrollbar pb-2 border-b border-slate-800" }, tabs.map((tab) => React.createElement("button", {
		key: tab.id,
		type: "button",
		className: "flex items-center gap-2 px-3.5 sm:px-4 py-2 sm:py-2.5 rounded-xl text-xs font-bold whitespace-nowrap shrink-0 transition-all duration-150 cursor-pointer " + (instructionTab === tab.id ? "bg-indigo-600 text-white shadow-md shadow-indigo-600/30 border border-indigo-400" : "bg-slate-900/80 text-slate-200 hover:text-white hover:bg-slate-800 border border-slate-700/80 font-medium"),
		onClick: () => setInstructionTab(tab.id)
	}, React.createElement("span", null, tab.icon), tab.label))), instructionTab === "overview" && renderOverviewSection(), instructionTab === "specialists" && renderSpecialistsSection(), instructionTab === "lifecycle" && renderLifecycleSection(), instructionTab === "worktrees" && renderWorktreesSection(), instructionTab === "quality" && renderQualitySection(), instructionTab === "memory" && renderMemorySection(), instructionTab === "cli" && renderCliSection(), instructionTab === "crons" && renderCronsSection());
}
//#endregion
//#region dashboard/src/utils/grillParser.js
/**
* Parser for Grill-with-Docs interview questions and human replies.
*/
function parseActiveGrillQuestion(comments = [], task = {}) {
	if (!comments || comments.length === 0) {
		const meta = typeof task.metadata === "string" ? safeJsonParse(task.metadata) : task.metadata || {};
		if (meta.active_interview && !meta.last_interview_reply) return {
			questionText: meta.active_interview.question || "Technical Decision Required",
			options: meta.active_interview.options || [],
			contextText: meta.active_interview.context || "",
			hasReplied: false
		};
		return null;
	}
	for (let i = comments.length - 1; i >= 0; i--) {
		const c = comments[i];
		const body = c.body || "";
		if (body.includes("Grill-with-Docs: Decision Required") || body.includes("Grill-with-Docs") && (body.includes("Option A") || body.includes("Question:"))) {
			const replyComment = comments.slice(i + 1).find((sub) => (sub.body || "").includes("[Grill-with-Docs Human Response]") || (sub.body || "").includes("Grill-with-Docs Response") || sub.author === "human" || sub.author === "user");
			const hasReplied = Boolean(replyComment);
			let questionText = "";
			const qMatch = body.match(/\*\*Question:\*\*\s*(.+?)(?=\n\s*[-*0-9]|\n\*\*|$)/s);
			if (qMatch) questionText = qMatch[1].trim();
			else {
				const qLine = body.split("\n").find((l) => l.toLowerCase().includes("question:") || l.startsWith("###"));
				questionText = qLine ? qLine.replace(/^###\s*|^\*\*Question:\*\*\s*/i, "").trim() : "Technical & Architectural Decision Required";
			}
			const options = [];
			const optionHeaderRegex = /(?:^|\n)(?:[-*]\s*(?:\[[\sXx]?\]\s*)?|\d+\.\s*)\*\*Option\s+([A-Z0-9]+):\*\*\s*/gi;
			const matches = [];
			let m;
			while ((m = optionHeaderRegex.exec(body)) !== null) matches.push({
				id: m[1].trim(),
				index: m.index,
				headerEnd: m.index + m[0].length
			});
			const docContextIdx = body.search(/\n\s*\*\*Documentation Context:\*\*/i);
			const endLimit = docContextIdx !== -1 ? docContextIdx : body.length;
			if (matches.length > 0) matches.forEach((cur, idx) => {
				const nextStart = idx + 1 < matches.length ? matches[idx + 1].index : endLimit;
				const rawChunk = body.slice(cur.headerEnd, nextStart).trim();
				const firstLine = rawChunk.split("\n")[0].trim();
				const isRecommended = rawChunk.includes("(Recommended)") || firstLine.includes("(Recommended)");
				options.push({
					id: cur.id,
					key: `Option ${cur.id}`,
					label: `Option ${cur.id}: ${firstLine.replace(/\(Recommended\)/i, "").trim()}`,
					details: firstLine,
					content: rawChunk,
					isRecommended
				});
			});
			else {
				const fallbackRegex = /(?:[-*]\s*|\d+\.\s*)Option\s+([A-Z0-9]+)[:\s-]+([^\n]+)/gi;
				let fbMatch;
				while ((fbMatch = fallbackRegex.exec(body)) !== null) options.push({
					id: fbMatch[1].trim(),
					key: `Option ${fbMatch[1].trim()}`,
					label: `Option ${fbMatch[1].trim()}: ${fbMatch[2].trim()}`,
					details: fbMatch[2].trim(),
					content: fbMatch[2].trim(),
					isRecommended: fbMatch[2].includes("(Recommended)")
				});
			}
			let contextText = "";
			const ctxMatch = body.match(/\*\*Documentation Context:\*\*\s*(.+?)(?=\n\n|$)/s);
			if (ctxMatch) contextText = ctxMatch[1].trim();
			return {
				commentId: c.id,
				author: c.author,
				createdAt: c.created_at,
				questionText,
				options,
				contextText,
				rawBody: body,
				hasReplied,
				lastReply: replyComment ? replyComment.body : null
			};
		}
	}
	return null;
}
function safeJsonParse(val) {
	try {
		return JSON.parse(val);
	} catch {
		return {};
	}
}
//#endregion
//#region dashboard/src/components/GrillInterviewPanel.jsx
function GrillInterviewPanel({ task, loadTaskDetails, loadTasksAndStats, showToast = () => {} }) {
	if (!task) return null;
	const interview = parseActiveGrillQuestion(task.comments || [], task);
	const isTriage = task.status === "triage";
	const [customNotes, setCustomNotes] = useState("");
	const [submittingKey, setSubmittingKey] = useState(null);
	const [isSubmitting, setIsSubmitting] = useState(false);
	const [isDispatchingTriage, setIsDispatchingTriage] = useState(false);
	const handleStartTriage = async (mode = "grill") => {
		setIsDispatchingTriage(mode);
		try {
			await fetchJSON(`${API_BASE}/tasks/${task.id}/triage`, {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({ mode })
			});
			showToast(`${mode === "auto_egm" || mode === "auto-egm" ? "⚡ Standalone Auto EGM spec drafting" : mode === "egm" ? "🐘 Sequential EGM spec drafting" : "🧭 Grill-with-Docs triage"} dispatched to zf-orchestrator`, "success");
			await loadTaskDetails(task.id);
			loadTasksAndStats();
		} catch (err) {
			showToast(`Failed to dispatch triage: ${err.message}`, "error");
		} finally {
			setIsDispatchingTriage(false);
		}
	};
	const handleOptionSubmit = async (opt) => {
		setIsSubmitting(true);
		setSubmittingKey(opt.key);
		try {
			await fetchJSON(`${API_BASE}/tasks/${task.id}/interview-reply`, {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({
					selection: opt.label,
					notes: "",
					advance: true
				})
			});
			showToast(`Selected ${opt.key}! zf-orchestrator resuming triage...`, "success");
			await loadTaskDetails(task.id);
			loadTasksAndStats();
		} catch (err) {
			showToast(`Failed to submit response: ${err.message}`, "error");
		} finally {
			setIsSubmitting(false);
			setSubmittingKey(null);
		}
	};
	const handleCustomSubmit = async (e) => {
		if (e) e.preventDefault();
		if (!customNotes.trim()) {
			showToast("Please enter your custom answer before submitting", "warning");
			return;
		}
		setIsSubmitting(true);
		setSubmittingKey("custom");
		try {
			await fetchJSON(`${API_BASE}/tasks/${task.id}/interview-reply`, {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({
					selection: `Custom / Other: ${customNotes.trim()}`,
					notes: customNotes.trim(),
					advance: true
				})
			});
			showToast("Custom answer submitted! zf-orchestrator resuming triage...", "success");
			setCustomNotes("");
			await loadTaskDetails(task.id);
			loadTasksAndStats();
		} catch (err) {
			showToast(`Failed to submit custom answer: ${err.message}`, "error");
		} finally {
			setIsSubmitting(false);
			setSubmittingKey(null);
		}
	};
	if (interview) return React.createElement("div", { className: "rounded-xl border p-4 space-y-4 shadow-sm transition-all " + (interview.hasReplied ? "bg-slate-950/60 border-slate-800" : "bg-indigo-950/30 border-indigo-500/40 shadow-indigo-950/20") }, React.createElement("div", { className: "flex items-center justify-between gap-2 flex-wrap" }, React.createElement("div", { className: "flex items-center gap-2" }, React.createElement("span", { className: "text-base" }, "🧭"), React.createElement("span", { className: "font-semibold text-xs text-indigo-200 tracking-wide uppercase" }, "Grill-with-Docs • Requirements & Design Interview")), React.createElement("span", { className: "inline-flex items-center gap-1.5 text-[0.6875rem] font-semibold px-2.5 py-0.5 rounded-full border " + (interview.hasReplied ? "bg-emerald-500/15 border-emerald-500/30 text-emerald-300" : "bg-amber-500/20 border-amber-500/40 text-amber-300 animate-pulse") }, React.createElement("span", { className: "w-2 h-2 rounded-full " + (interview.hasReplied ? "bg-emerald-400" : "bg-amber-400") }), interview.hasReplied ? "Decision Recorded" : "Awaiting Human Input")), React.createElement("div", { className: "bg-slate-900/90 border border-slate-800 rounded-lg p-3.5 space-y-2 text-xs text-slate-200" }, React.createElement("div", { className: "font-semibold text-indigo-300 flex items-center gap-1.5" }, React.createElement("span", null, "🎯"), React.createElement("span", null, "Design Decision / Clarification Question:")), React.createElement("div", { className: "pl-5" }, React.createElement(MarkdownView, { content: interview.questionText })), interview.contextText && React.createElement("div", { className: "mt-2 pt-2 border-t border-slate-800 text-[0.6875rem] text-slate-400 space-y-1" }, React.createElement("div", { className: "flex items-center gap-1.5 font-semibold text-slate-400" }, React.createElement("span", null, "📚"), React.createElement("span", null, "Documentation Context:")), React.createElement("div", { className: "pl-5 font-mono text-[0.625rem] text-slate-300" }, React.createElement(MarkdownView, { content: interview.contextText })))), interview.hasReplied && React.createElement("div", { className: "space-y-2.5" }, React.createElement("div", { className: "p-3 rounded-lg bg-emerald-950/30 border border-emerald-500/30 text-xs text-emerald-300 space-y-1.5" }, React.createElement("div", { className: "flex items-center justify-between gap-2" }, React.createElement("span", { className: "font-semibold flex items-center gap-1.5" }, React.createElement("span", null, "✓"), React.createElement("span", null, "Decision recorded. zf-orchestrator is grounding decisions into repository substrate.")), React.createElement("button", {
		type: "button",
		onClick: handleStartTriage,
		disabled: isDispatchingTriage,
		className: "shrink-0 px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-[0.6875rem] text-slate-200 border border-slate-700 cursor-pointer"
	}, isDispatchingTriage ? "Running..." : "Re-run Triage ↻")), interview.lastReply && React.createElement("div", { className: "pt-1 text-[0.6875rem] text-slate-300 border-t border-emerald-500/20" }, React.createElement(MarkdownView, { content: interview.lastReply })))), !interview.hasReplied && React.createElement("div", { className: "space-y-3" }, interview.options && interview.options.length > 0 && React.createElement("div", { className: "space-y-2" }, React.createElement("div", { className: "flex items-center justify-between gap-2" }, React.createElement("label", { className: "block text-[0.6875rem] font-semibold uppercase tracking-wider text-slate-400" }, "Click an Option Button to Choose:"), React.createElement("span", { className: "text-[0.625rem] text-slate-500" }, "1-click selection • no typing required")), React.createElement("div", { className: "grid grid-cols-1 gap-2.5" }, interview.options.map((opt) => {
		const isThisSubmitting = isSubmitting && submittingKey === opt.key;
		return React.createElement("div", {
			key: opt.id,
			className: "p-3.5 rounded-lg border text-xs transition-all duration-150 space-y-2 " + (opt.isRecommended ? "bg-indigo-950/25 border-indigo-500/40 hover:border-indigo-400/80 shadow-xs" : "bg-slate-900/60 border-slate-800 hover:border-slate-700 text-slate-300")
		}, React.createElement("div", { className: "flex items-center justify-between gap-2 flex-wrap" }, React.createElement("div", { className: "flex items-center gap-2" }, React.createElement("span", { className: "px-2 py-0.5 rounded font-mono text-[0.6875rem] font-bold border " + (opt.isRecommended ? "bg-indigo-500/30 text-indigo-200 border-indigo-500/50" : "bg-slate-800 text-slate-300 border-slate-700") }, opt.key), opt.isRecommended && React.createElement("span", { className: "px-2 py-0.5 rounded-full text-[0.625rem] font-bold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 flex items-center gap-1" }, "⭐ Recommended")), React.createElement("button", {
			type: "button",
			onClick: () => handleOptionSubmit(opt),
			disabled: isSubmitting,
			className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-white transition-all cursor-pointer shadow-xs disabled:opacity-50 disabled:cursor-not-allowed " + (opt.isRecommended ? "bg-indigo-600 hover:bg-indigo-500 active:bg-indigo-700 shadow-indigo-600/30" : "bg-slate-800 hover:bg-slate-700 border border-slate-700 hover:border-slate-600 text-slate-200")
		}, isThisSubmitting ? "Submitting..." : `Choose ${opt.key} ${opt.isRecommended ? "★" : ""} →`)), React.createElement("div", { className: "pt-1 text-slate-300" }, React.createElement(MarkdownView, { content: opt.content })));
	}))), React.createElement("form", {
		onSubmit: handleCustomSubmit,
		className: "p-3.5 rounded-lg border border-slate-800 bg-slate-900/50 space-y-2.5 text-xs"
	}, React.createElement("div", { className: "flex items-center justify-between gap-2" }, React.createElement("div", { className: "font-semibold text-slate-300 flex items-center gap-1.5" }, React.createElement("span", null, "✏️"), React.createElement("span", null, "Other Answer / Custom Specifications:")), React.createElement("span", { className: "text-[0.625rem] text-slate-500" }, "Optional • for custom constraints or alternative ideas")), React.createElement("textarea", {
		rows: 2,
		value: customNotes,
		onChange: (e) => setCustomNotes(e.target.value),
		placeholder: "Type your custom decision, hybrid preference, or specific trade-offs here...",
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors zfk-scrollbar"
	}), React.createElement("div", { className: "flex items-center justify-end gap-2" }, React.createElement("button", {
		type: "submit",
		disabled: isSubmitting || !customNotes.trim(),
		className: "px-3.5 py-1.5 rounded-lg text-xs font-semibold text-white bg-slate-800 hover:bg-slate-700 active:bg-slate-800 border border-slate-700 transition-colors cursor-pointer shadow-xs disabled:opacity-40 disabled:cursor-not-allowed flex items-center gap-1.5"
	}, isSubmitting && submittingKey === "custom" ? "Submitting..." : "Submit Custom Answer →")))));
	if (isTriage) return React.createElement("div", { className: "rounded-xl border border-indigo-500/30 bg-indigo-950/20 p-3.5 space-y-3" }, React.createElement("div", { className: "space-y-0.5 min-w-0" }, React.createElement("div", { className: "text-xs font-semibold text-indigo-300 flex items-center gap-1.5" }, React.createElement("span", null, "🎯"), React.createElement("span", null, "Triage Action Required")), React.createElement("div", { className: "text-[0.6875rem] text-slate-400 leading-snug" }, "Choose a triage protocol to analyze this task before implementation by zf-builder:")), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-3 gap-2.5 pt-0.5" }, React.createElement("div", { className: "p-3 rounded-lg bg-slate-900/80 border border-indigo-900/40 flex flex-col justify-between gap-2.5" }, React.createElement("div", { className: "space-y-1" }, React.createElement("div", { className: "text-xs font-semibold text-indigo-300 flex items-center gap-1.5" }, React.createElement("span", null, "🧭"), React.createElement("span", null, "Grill Me (Small Task)")), React.createElement("div", { className: "text-[0.6875rem] text-slate-400 leading-relaxed" }, "Fast 1-turn clarification & trade-offs interview. Formulates acceptance criteria directly for zf-builder.")), React.createElement("button", {
		type: "button",
		onClick: () => handleStartTriage("grill"),
		disabled: Boolean(isDispatchingTriage),
		className: "w-full inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-500 transition-colors shadow-xs shadow-indigo-600/30 cursor-pointer disabled:opacity-50"
	}, React.createElement("span", null, "🧭"), React.createElement("span", null, isDispatchingTriage === "grill" ? "Dispatching..." : "Grill Me"))), React.createElement("div", { className: "p-3 rounded-lg bg-slate-900/80 border border-purple-900/40 flex flex-col justify-between gap-2.5" }, React.createElement("div", { className: "space-y-1" }, React.createElement("div", { className: "text-xs font-semibold text-purple-300 flex items-center gap-1.5" }, React.createElement("span", null, "🐘"), React.createElement("span", null, "Run EGM Spec (Epic Task)")), React.createElement("div", { className: "text-[0.6875rem] text-slate-400 leading-relaxed" }, "Sequential EGM: Elephant drafts technical specification, Goldfish audits for YAGNI bloat, then pauses for human sign-off.")), React.createElement("button", {
		type: "button",
		onClick: () => handleStartTriage("egm"),
		disabled: Boolean(isDispatchingTriage),
		className: "w-full inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-white bg-purple-600 hover:bg-purple-500 transition-colors shadow-xs shadow-purple-600/30 cursor-pointer disabled:opacity-50"
	}, React.createElement("span", null, "🐘"), React.createElement("span", null, isDispatchingTriage === "egm" ? "Dispatching..." : "Run EGM Spec"))), React.createElement("div", { className: "p-3 rounded-lg bg-slate-900/80 border border-amber-900/40 flex flex-col justify-between gap-2.5" }, React.createElement("div", { className: "space-y-1" }, React.createElement("div", { className: "text-xs font-semibold text-amber-300 flex items-center gap-1.5" }, React.createElement("span", null, "⚡"), React.createElement("span", null, "Auto EGM")), React.createElement("div", { className: "text-[0.6875rem] text-slate-400 leading-relaxed" }, "No interview • Human approval required. Elephant commits to reversible defaults, Goldfish audits, and parks in Spec Approval.")), React.createElement("button", {
		type: "button",
		onClick: () => handleStartTriage("auto_egm"),
		disabled: Boolean(isDispatchingTriage),
		className: "w-full inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-white bg-amber-600 hover:bg-amber-500 transition-colors shadow-xs shadow-amber-600/30 cursor-pointer disabled:opacity-50"
	}, React.createElement("span", null, "⚡"), React.createElement("span", null, isDispatchingTriage === "auto_egm" ? "Dispatching..." : "Auto EGM")))));
	return null;
}
//#endregion
//#region dashboard/src/modals/TaskDetailModal.jsx
function TaskDetailModal(props) {
	const { selectedTask, setSelectedTask, boards = [], handleUpdateTask, handleDeleteTask, handleDismissTask, handleRunAgent, handleStopTaskSession, stoppingSessionId, activeRunningTaskId, newCommentText, setNewCommentText, handleAddComment, handleAddCommentSubmit = handleAddComment, loadTasksAndStats, loadTaskDetails, showToast = () => {}, selectedSessionIdx = null, setSelectedSessionIdx = () => {}, refreshSessionProgress = () => {}, handleAdvanceTask = () => {}, confirmAction, tasks = [] } = props;
	const extractAssumptionsSection = (specText) => {
		if (!specText || typeof specText !== "string") return "";
		const match = specText.match(/^##\s+Assumptions\s*&\s*Reversible\s+Defaults[ \t]*$/im);
		if (!match) return "";
		const rest = specText.slice(match.index + match[0].length);
		const nextHeading = rest.search(/^##\s+/m);
		return (nextHeading === -1 ? rest : rest.slice(0, nextHeading)).trim();
	};
	const [depTaskId, setDepTaskId] = React.useState("");
	const [depLinkType, setDepLinkType] = React.useState("blocks");
	const [depSearchQuery, setDepSearchQuery] = React.useState("");
	const [isDepDropdownOpen, setIsDepDropdownOpen] = React.useState(false);
	const depDropdownRef = React.useRef(null);
	React.useEffect(() => {
		function handleClickOutside(event) {
			if (depDropdownRef.current && !depDropdownRef.current.contains(event.target)) setIsDepDropdownOpen(false);
		}
		document.addEventListener("mousedown", handleClickOutside);
		return () => document.removeEventListener("mousedown", handleClickOutside);
	}, []);
	const handleLinkDependency = async () => {
		if (!depTaskId || !selectedTask) return;
		try {
			await fetchJSON(API_BASE + "/tasks/" + selectedTask.id + "/dependencies", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({
					parent_id: depTaskId,
					link_type: depLinkType
				})
			});
			showToast("Linked dependency #" + depTaskId + " (" + depLinkType + ")", "success");
			setDepTaskId("");
			setDepSearchQuery("");
			setIsDepDropdownOpen(false);
			loadTaskDetails(selectedTask.id);
			loadTasksAndStats();
		} catch (err) {
			showToast("Failed to link dependency: " + err.message, "error");
		}
	};
	const handleRemoveDependency = async (parentId) => {
		if (!selectedTask) return;
		try {
			await fetchJSON(API_BASE + "/tasks/" + selectedTask.id + "/dependencies/" + parentId, { method: "DELETE" });
			showToast("Removed dependency link #" + parentId, "info");
			loadTaskDetails(selectedTask.id);
			loadTasksAndStats();
		} catch (err) {
			showToast("Failed to unlink: " + err.message, "error");
		}
	};
	if (!selectedTask) return null;
	const taskMeta = typeof selectedTask.metadata === "string" ? (() => {
		try {
			return JSON.parse(selectedTask.metadata);
		} catch (e) {
			return {};
		}
	})() : selectedTask.metadata || {};
	return React.createElement(Modal, {
		isOpen: Boolean(selectedTask),
		onClose: () => setSelectedTask(null),
		title: React.createElement("div", { className: "flex flex-col gap-1.5 min-w-0" }, React.createElement("div", { className: "flex items-center gap-2 flex-wrap min-w-0" }, React.createElement("span", { className: "font-mono text-xs font-semibold px-2 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700/60 shrink-0" }, selectedTask.id), React.createElement(TaskSourceBadge, {
			metadata: taskMeta,
			variant: "modal"
		}), (() => {
			const cleanTags = (Array.isArray(selectedTask.tags) ? selectedTask.tags : typeof selectedTask.tags === "string" ? selectedTask.tags.split(",") : []).map((x) => String(x).trim().toLowerCase());
			if (cleanTags.some((x) => x === "hitl" || x === "manual-review" || x === "tag:hitl" || x === "tag:manual-review")) return null;
			if (cleanTags.some((x) => x === "automerge" || x === "yolo" || x === "tag:automerge" || x === "tag:yolo")) return React.createElement("span", {
				className: "font-mono text-xs font-semibold px-2 py-0.5 rounded bg-amber-950/80 text-amber-300 border border-amber-800/60 shadow-xs shrink-0",
				title: "Auto-Merge Active"
			}, "⚡ Auto-merge");
			const meta = typeof selectedTask.metadata === "string" ? (() => {
				try {
					return JSON.parse(selectedTask.metadata);
				} catch (e) {
					return {};
				}
			})() : selectedTask.metadata || {};
			const issueLabels = (meta && meta.external_issue && meta.external_issue.labels || []).map((x) => String(x).trim().toLowerCase());
			if (issueLabels.some((x) => x === "hitl" || x === "manual-review")) return null;
			if (issueLabels.some((x) => x === "automerge" || x === "yolo")) return React.createElement("span", {
				className: "font-mono text-xs font-semibold px-2 py-0.5 rounded bg-amber-950/80 text-amber-300 border border-amber-800/60 shadow-xs shrink-0",
				title: "Auto-Merge Active"
			}, "⚡ Auto-merge");
			const b = (boards || []).find((x) => x.slug === selectedTask.board_slug);
			if (b && b.automerge) return React.createElement("span", {
				className: "font-mono text-xs font-semibold px-2 py-0.5 rounded bg-amber-950/80 text-amber-300 border border-amber-800/60 shadow-xs shrink-0",
				title: "Auto-Merge Active"
			}, "⚡ Auto-merge");
			return null;
		})()), React.createElement("h2", { className: "text-sm sm:text-base font-semibold text-white leading-snug line-clamp-2 m-0" }, selectedTask.title)),
		bodyClassName: "p-4 sm:p-6 space-y-5 overflow-y-auto zfk-scrollbar flex-1",
		footerClassName: "flex flex-wrap items-center justify-between gap-2 px-4 sm:px-6 py-3 sm:py-3.5 border-t border-slate-800 bg-slate-900/50 shrink-0",
		footer: React.createElement(React.Fragment, null, React.createElement("div", { className: "flex items-center gap-2 shrink-0" }, React.createElement("button", {
			type: "button",
			className: "px-3.5 py-1.5 rounded-lg text-xs font-medium text-rose-400 hover:text-rose-300 bg-rose-500/10 hover:bg-rose-500/20 border border-rose-500/30 transition-colors cursor-pointer shrink-0",
			onClick: () => handleDeleteTask(selectedTask.id)
		}, "Delete Task"), ![
			"building",
			"packaging",
			"review",
			"awaiting_merge",
			"done"
		].includes(selectedTask.stage) && selectedTask.status !== "done" && !taskMeta?.approved_at && !selectedTask.pr_url && React.createElement("button", {
			type: "button",
			className: "px-3.5 py-1.5 rounded-lg text-xs font-medium text-amber-300 hover:text-amber-200 bg-amber-500/10 hover:bg-amber-500/20 border border-amber-500/30 transition-colors cursor-pointer shrink-0",
			title: "Dismiss this pre-approval proposal or task and record a rejected_proposal memory",
			onClick: async () => {
				const reason = props.promptAction ? await props.promptAction({
					title: "Dismiss Proposal / Task",
					message: "Optionally explain why this proposal or task is not wanted. Zero Factory will delete the card and store a rejected_proposal memory so Scheduled PO Ideation avoids re-proposing it.",
					placeholder: "Optional reason (leave blank to dismiss without a note)...",
					confirmLabel: "Dismiss",
					variant: "danger",
					allowEmpty: true
				}) : "";
				if (reason === null || reason === void 0) return;
				if (handleDismissTask) await handleDismissTask(selectedTask.id, reason);
			}
		}, "✕ Dismiss")), React.createElement("div", { className: "flex flex-wrap items-center justify-end gap-2" }, selectedTask.status === "triage" && Boolean(taskMeta && (taskMeta.awaiting_approval || taskMeta.triage_phase === "human_approval")) && React.createElement("button", {
			type: "button",
			className: "px-3.5 py-1.5 rounded-lg text-xs font-semibold text-emerald-300 hover:text-white bg-emerald-950/70 hover:bg-emerald-900 border border-emerald-500/40 transition-colors cursor-pointer flex items-center gap-1.5 shadow-xs",
			onClick: async () => {
				const audit = taskMeta && taskMeta.goldfish_audit;
				if (audit && audit.has_blockers && confirmAction) {
					const verdictLabel = audit.verdict === "unparseable" ? "an unparseable Goldfish audit" : "Goldfish audit blockers (" + (audit.blocker_count || "1+") + ")";
					if (!await confirmAction({
						title: "Approve Specification Despite Blockers?",
						message: "This specification currently has " + verdictLabel + (audit.summary ? ": " + audit.summary : "") + ". Approve and dispatch to zf-builder anyway?",
						confirmLabel: "Approve Anyway",
						variant: "warning"
					})) return;
				}
				try {
					await fetchJSON("/api/plugins/zerofactory/tasks/" + selectedTask.id + "/approve", {
						method: "POST",
						headers: { "Content-Type": "application/json" },
						body: JSON.stringify({ actor: "user" })
					});
					showToast("✅ Specification approved! Promoted to Todo", "success");
					loadTaskDetails(selectedTask.id);
					loadTasksAndStats();
				} catch (err) {
					showToast("Approve failed: " + err.message, "error");
				}
			}
		}, "✅ Approve Spec"), selectedTask.status === "triage" && Boolean(taskMeta && (taskMeta.awaiting_approval || taskMeta.triage_phase === "human_approval")) && React.createElement("button", {
			type: "button",
			className: "px-3.5 py-1.5 rounded-lg text-xs font-semibold text-rose-300 hover:text-white bg-rose-950/70 hover:bg-rose-900 border border-rose-500/40 transition-colors cursor-pointer flex items-center gap-1.5 shadow-xs",
			onClick: async () => {
				const feedback = props.promptAction ? await props.promptAction({
					title: "Request Specification Revision",
					message: "Provide revision feedback for zf-orchestrator to address in the next drafting round.",
					placeholder: "Describe what needs to change in the specification...",
					confirmLabel: "Send Revision Feedback"
				}) : null;
				if (!feedback || !feedback.trim()) return;
				try {
					await fetchJSON("/api/plugins/zerofactory/tasks/" + selectedTask.id + "/reject", {
						method: "POST",
						headers: { "Content-Type": "application/json" },
						body: JSON.stringify({
							feedback: feedback.trim(),
							actor: "user"
						})
					});
					showToast("🔄 Revision requested. Returned to Elephant drafting", "success");
					loadTaskDetails(selectedTask.id);
					loadTasksAndStats();
				} catch (err) {
					showToast("Revision request failed: " + err.message, "error");
				}
			}
		}, "🔄 Request Revision"), selectedTask.status === "triage" && React.createElement("button", {
			type: "button",
			className: "px-3.5 py-1.5 rounded-lg text-xs font-semibold text-teal-300 hover:text-white bg-teal-950/70 hover:bg-teal-900 border border-teal-500/40 transition-colors cursor-pointer flex items-center gap-1.5 shadow-xs",
			onClick: async () => {
				try {
					const res = await fetchJSON("/api/plugins/zerofactory/tasks/" + selectedTask.id + "/split", { method: "POST" });
					const count = res.created_tasks && res.created_tasks.length || 0;
					showToast("🔀 Split triage task into " + count + " Todo tasks", "success");
					loadTaskDetails(selectedTask.id);
					loadTasksAndStats();
				} catch (err) {
					showToast("Split failed: " + err.message, "error");
				}
			}
		}, "🔀 Split into Todo"), selectedTask.status === "triage" && !Boolean(taskMeta && (taskMeta.awaiting_approval || taskMeta.triage_phase === "human_approval")) && React.createElement(React.Fragment, null, React.createElement("button", {
			type: "button",
			className: "px-3 py-1.5 rounded-lg text-xs font-semibold text-indigo-300 hover:text-white bg-indigo-950/70 hover:bg-indigo-900 border border-indigo-500/40 transition-colors cursor-pointer flex items-center gap-1.5 shadow-xs",
			title: "Grill Me: fast 1-turn clarification & trade-offs interview",
			onClick: async () => {
				try {
					await fetchJSON("/api/plugins/zerofactory/tasks/" + selectedTask.id + "/triage", {
						method: "POST",
						headers: { "Content-Type": "application/json" },
						body: JSON.stringify({ mode: "grill" })
					});
					showToast("🧭 Grill-with-Docs triage dispatched to zf-orchestrator", "success");
					loadTaskDetails(selectedTask.id);
					loadTasksAndStats();
				} catch (err) {
					showToast("Triage dispatch failed: " + err.message, "error");
				}
			}
		}, "🧭 Grill Me"), React.createElement("button", {
			type: "button",
			className: "px-3 py-1.5 rounded-lg text-xs font-semibold text-purple-300 hover:text-white bg-purple-950/70 hover:bg-purple-900 border border-purple-500/40 transition-colors cursor-pointer flex items-center gap-1.5 shadow-xs",
			title: "Run EGM Spec: 2-stage spec drafting and adversarial audit",
			onClick: async () => {
				try {
					await fetchJSON("/api/plugins/zerofactory/tasks/" + selectedTask.id + "/triage", {
						method: "POST",
						headers: { "Content-Type": "application/json" },
						body: JSON.stringify({ mode: "egm" })
					});
					showToast("🐘 Sequential EGM spec drafting dispatched to zf-orchestrator", "success");
					loadTaskDetails(selectedTask.id);
					loadTasksAndStats();
				} catch (err) {
					showToast("Triage dispatch failed: " + err.message, "error");
				}
			}
		}, "🐘 Run EGM Spec"), React.createElement("button", {
			type: "button",
			className: "px-3 py-1.5 rounded-lg text-xs font-semibold text-amber-300 hover:text-white bg-amber-950/70 hover:bg-amber-900 border border-amber-500/40 transition-colors cursor-pointer flex items-center gap-1.5 shadow-xs",
			title: "Auto EGM: no interview; drafts & audits spec and parks for human approval",
			onClick: async () => {
				try {
					await fetchJSON("/api/plugins/zerofactory/tasks/" + selectedTask.id + "/triage", {
						method: "POST",
						headers: { "Content-Type": "application/json" },
						body: JSON.stringify({ mode: "auto_egm" })
					});
					showToast("⚡ Standalone Auto EGM spec drafting dispatched to zf-orchestrator", "success");
					loadTaskDetails(selectedTask.id);
					loadTasksAndStats();
				} catch (err) {
					showToast("Triage dispatch failed: " + err.message, "error");
				}
			}
		}, "⚡ Auto EGM")), (selectedTask.status === "blocked" || selectedTask.status === "running") && React.createElement("button", {
			type: "button",
			className: "px-3.5 py-1.5 rounded-lg text-xs font-semibold text-amber-300 hover:text-white bg-amber-950/70 hover:bg-amber-900 border border-amber-500/40 transition-colors cursor-pointer flex items-center gap-1.5 shadow-xs",
			title: "Reset failure counters and retry task in Todo",
			onClick: async () => {
				try {
					await fetchJSON("/api/plugins/zerofactory/tasks/" + selectedTask.id + "/recover", {
						method: "POST",
						headers: { "Content-Type": "application/json" },
						body: JSON.stringify({ actor: "user" })
					});
					showToast("🔄 Task recovered back to Todo", "success");
					loadTaskDetails(selectedTask.id);
					loadTasksAndStats();
				} catch (err) {
					showToast("Recovery failed: " + err.message, "error");
				}
			}
		}, "⚡ Recover Task"), React.createElement("button", {
			type: "button",
			className: "px-4 py-1.5 rounded-lg text-xs font-medium text-white bg-indigo-600 hover:bg-indigo-500 transition-colors cursor-pointer shadow-xs shadow-indigo-600/30",
			onClick: () => handleAdvanceTask(selectedTask)
		}, "Advance Stage →")))
	}, (() => {
		const taskMeta = typeof selectedTask.metadata === "string" ? (() => {
			try {
				return JSON.parse(selectedTask.metadata);
			} catch (e) {
				return {};
			}
		})() : selectedTask.metadata || {};
		const bugReport = taskMeta && taskMeta.zf_bug_report;
		if (!bugReport) return null;
		if (bugReport.issue_url) return React.createElement("div", { className: "mb-3 px-3.5 py-2.5 rounded-xl border border-purple-500/30 bg-purple-950/20 backdrop-blur-md flex items-center justify-between gap-3 text-xs" }, React.createElement("div", { className: "flex items-center gap-2 text-purple-200 min-w-0" }, React.createElement("span", { className: "text-base" }, "🐛"), React.createElement("div", { className: "truncate" }, React.createElement("div", { className: "font-semibold text-slate-100 flex items-center gap-1.5" }, "Zero Factory Defect Tracked on GitHub", React.createElement("span", { className: "px-1.5 py-0.5 rounded-full text-[9px] font-bold bg-purple-950/80 text-purple-300 border border-purple-800/60" }, "Upstream")), React.createElement("div", { className: "text-slate-400 text-[11px] truncate" }, bugReport.title || selectedTask.title))), React.createElement("a", {
			href: bugReport.issue_url,
			target: "_blank",
			rel: "noopener noreferrer",
			className: "px-2.5 py-1 rounded bg-purple-900/60 hover:bg-purple-800 text-purple-200 border border-purple-500/30 font-medium text-[11px] shrink-0 transition-colors inline-flex items-center gap-1"
		}, "View Issue ↗"));
		return React.createElement("div", { className: "mb-3 px-3.5 py-2.5 rounded-xl border border-amber-500/30 bg-amber-950/20 backdrop-blur-md flex items-center justify-between gap-3 text-xs" }, React.createElement("div", { className: "flex items-center gap-2 text-amber-200 min-w-0" }, React.createElement("span", { className: "text-base" }, "🛠️"), React.createElement("div", { className: "truncate" }, React.createElement("div", { className: "font-semibold text-slate-100 flex items-center gap-1.5" }, "Internal Zero Factory Defect (Recorded Locally)", React.createElement("span", { className: "px-1.5 py-0.5 rounded-full text-[9px] font-bold bg-amber-950/80 text-amber-300 border border-amber-800/60" }, "Local Only")), React.createElement("div", { className: "text-slate-400 text-[11px] truncate" }, bugReport.title || selectedTask.title))), React.createElement("button", {
			type: "button",
			className: "px-2.5 py-1 rounded bg-amber-600/80 hover:bg-amber-600 text-white font-medium text-[11px] shrink-0 transition-colors inline-flex items-center gap-1 cursor-pointer shadow-xs",
			title: "Sanitize and publish this defect report to hotcode-dev/zerofactory",
			onClick: async () => {
				try {
					const res = await fetchJSON(API_BASE + "/tasks/" + selectedTask.id + "/report-bug", {
						method: "POST",
						headers: { "Content-Type": "application/json" },
						body: JSON.stringify({
							title: bugReport.title || selectedTask.title,
							body: bugReport.body || "Internal platform defect recorded locally.",
							actor: "user",
							create_issue: true
						})
					});
					if (res && res.issue_url) showToast("🐙 Published issue to GitHub: " + res.issue_url, "success");
					else if (res && res.ok) showToast(res.message || "Defect updated", "info");
					loadTaskDetails(selectedTask.id);
					loadTasksAndStats();
				} catch (err) {
					showToast("Publish failed: " + err.message, "error");
				}
			}
		}, "🐙 Publish to GitHub"));
	})(), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-2 gap-4" }, React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Column"), React.createElement("select", {
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors cursor-pointer",
		value: selectedTask.ui_column || (selectedTask.status === "triage" || selectedTask.status === "blocked" ? "human" : selectedTask.status),
		onChange: async (e) => {
			const newStatus = e.target.value;
			await fetchJSON(API_BASE + "/tasks/" + selectedTask.id + "/move", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({ status: newStatus })
			});
			loadTaskDetails(selectedTask.id);
			loadTasksAndStats();
		}
	}, COLUMNS.map((c) => React.createElement("option", {
		key: c.id,
		value: c.id
	}, c.title)))), React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Stage & Actor"), (() => {
		const stg = selectedTask.stage && STAGE_META[selectedTask.stage] || STAGE_META.triage;
		return React.createElement("div", { className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 flex items-center justify-between gap-2" }, React.createElement("span", { className: "font-semibold truncate" }, stg.icon + " " + stg.label), React.createElement("span", { className: "font-mono text-[11px] text-slate-400 shrink-0" }, selectedTask.assignee || stg.actor));
	})())), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-2 gap-4" }, React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Priority"), React.createElement("select", {
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors cursor-pointer",
		value: selectedTask.priority || "P2",
		onChange: async (e) => {
			const newPrio = e.target.value;
			await fetchJSON(API_BASE + "/tasks/" + selectedTask.id, {
				method: "PATCH",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({ priority: newPrio })
			});
			loadTaskDetails(selectedTask.id);
			loadTasksAndStats();
		}
	}, [
		"P0",
		"P1",
		"P2",
		"P3"
	].map((p) => React.createElement("option", {
		key: p,
		value: p
	}, p)))), React.createElement("div", { className: "space-y-1.5" }, React.createElement("div", { className: "flex items-center justify-between" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, selectedTask.target_repos && selectedTask.target_repos.length > 1 ? "Target Repositories (" + selectedTask.target_repos.length + " repos)" : "Target Repository & Board"), selectedTask.target_repos && selectedTask.target_repos.length > 1 && selectedTask.status === "triage" && React.createElement("span", { className: "text-[10px] text-teal-400 font-mono" }, "Ready to Split 🔀")), React.createElement("div", { className: "flex items-center flex-wrap gap-1.5 px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-xs font-mono min-h-[34px]" }, selectedTask.target_repos && selectedTask.target_repos.length > 1 ? selectedTask.target_repos.map((r) => React.createElement("span", {
		key: r,
		className: "px-2 py-0.5 rounded font-semibold bg-indigo-950/80 text-indigo-300 border border-indigo-800/60"
	}, "📦 " + r)) : selectedTask.repo_alias ? React.createElement("span", { className: "px-2 py-0.5 rounded font-semibold bg-teal-950/80 text-teal-300 border border-teal-800/60" }, "📦 " + selectedTask.repo_alias) : React.createElement("span", { className: "text-slate-400" }, "Default Repo"), selectedTask.board_slug && React.createElement("span", { className: "text-slate-500 text-[11px]" }, "(" + selectedTask.board_slug + ")")))), React.createElement("div", { className: "space-y-1.5" }, React.createElement("div", { className: "flex items-center justify-between" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Pull Request URL"), selectedTask.pr_url && React.createElement("a", {
		href: selectedTask.pr_url,
		target: "_blank",
		rel: "noopener noreferrer",
		className: "inline-flex items-center gap-1 text-[11px] text-purple-400 hover:text-purple-300 font-medium transition-colors"
	}, renderPrIcon("w-2.5 h-2.5 shrink-0"), "Open Link ↗")), React.createElement("div", { className: "flex items-center gap-2" }, React.createElement("input", {
		key: selectedTask.id + (selectedTask.pr_url || ""),
		defaultValue: selectedTask.pr_url || "",
		placeholder: "e.g. https://github.com/owner/repo/pull/123",
		className: "flex-1 bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-purple-500 focus:ring-1 focus:ring-purple-500 transition-colors font-mono",
		onBlur: async (e) => {
			const newPr = e.target.value.trim();
			if (newPr !== (selectedTask.pr_url || "")) try {
				await fetchJSON(API_BASE + "/tasks/" + selectedTask.id, {
					method: "PATCH",
					headers: { "Content-Type": "application/json" },
					body: JSON.stringify({ pr_url: newPr || null })
				});
				loadTaskDetails(selectedTask.id);
				loadTasksAndStats();
				showToast("Updated Pull Request URL", "success");
			} catch (err) {
				showToast("Failed to update PR URL: " + err.message, "error");
			}
		},
		onKeyDown: (e) => {
			if (e.key === "Enter") e.target.blur();
		}
	}))), React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Description / Acceptance Criteria"), React.createElement("div", { className: "bg-slate-950/60 border border-slate-800/80 rounded-lg p-3.5 text-xs leading-relaxed text-slate-300" }, selectedTask.description ? React.createElement(MarkdownView, { content: selectedTask.description }) : "(No description provided)")), (() => {
		const isSpecApproval = selectedTask.stage === "spec_approval" || Boolean(taskMeta && (taskMeta.awaiting_approval || taskMeta.triage_phase === "human_approval"));
		const audit = taskMeta && taskMeta.goldfish_audit;
		const assumptionsText = extractAssumptionsSection(taskMeta && taskMeta.specification);
		if (!isSpecApproval && !audit) return null;
		const verdict = audit && audit.verdict;
		const bannerClass = verdict === "approved" ? "bg-emerald-950/30 border-emerald-500/40 text-emerald-200" : verdict === "revision_requested" ? "bg-rose-950/30 border-rose-500/40 text-rose-200" : "bg-amber-950/30 border-amber-500/40 text-amber-200";
		const verdictBadge = verdict === "approved" ? "✅ SPEC AUDIT: APPROVED" : verdict === "revision_requested" ? "🔴 SPEC AUDIT: REVISION REQUESTED" + (audit && audit.blocker_count > 0 ? " (" + audit.blocker_count + " blocker" + (audit.blocker_count > 1 ? "s" : "") + ")" : "") : verdict === "unparseable" ? "⚠️ SPEC AUDIT: UNPARSEABLE (Review Carefully)" : "📋 SPEC APPROVAL PENDING";
		return React.createElement("div", { className: "rounded-xl border p-3.5 space-y-2.5 text-xs " + bannerClass }, React.createElement("div", { className: "flex items-center justify-between gap-2 flex-wrap" }, React.createElement("span", { className: "font-bold tracking-wide" }, verdictBadge), Boolean(taskMeta && taskMeta.auto_egm) && React.createElement("span", { className: "px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold bg-amber-950/70 text-amber-200 border border-amber-500/40" }, "⚡ Auto EGM")), audit && audit.summary && React.createElement("div", { className: "text-[11px] opacity-90 leading-relaxed" }, React.createElement(MarkdownView, { content: audit.summary })), assumptionsText ? React.createElement("div", { className: "pt-2 border-t border-white/10 space-y-1" }, React.createElement("div", { className: "text-[11px] font-semibold uppercase tracking-wider opacity-85" }, "Assumptions & Reversible Defaults"), React.createElement("div", { className: "bg-slate-950/70 border border-slate-800/80 rounded-lg p-2.5 text-[11px] text-slate-200 leading-relaxed" }, React.createElement(MarkdownView, { content: assumptionsText }))) : Boolean(taskMeta && taskMeta.auto_egm) && React.createElement("div", { className: "pt-1.5 border-t border-white/10 text-[11px] opacity-85" }, "Auto EGM mode active — verify specification defaults below before approving."));
	})(), Boolean(taskMeta && taskMeta.specification) && React.createElement("div", { className: "space-y-1.5" }, React.createElement("div", { className: "flex items-center justify-between" }, React.createElement("label", { className: "block text-xs font-semibold text-purple-400 tracking-wide flex items-center gap-1.5" }, "📋 Technical Specification (Sequential EGM)"), taskMeta.triage_phase && React.createElement("span", { className: "text-[10px] font-mono px-2 py-0.5 rounded-full bg-purple-950/80 text-purple-300 border border-purple-800/60 uppercase" }, taskMeta.triage_phase)), React.createElement("div", { className: "bg-purple-950/20 border border-purple-800/50 rounded-lg p-3.5 text-xs leading-relaxed text-purple-200 select-text" }, React.createElement(MarkdownView, { content: taskMeta.specification }))), React.createElement(GrillInterviewPanel, {
		task: selectedTask,
		loadTaskDetails,
		loadTasksAndStats,
		showToast
	}), selectedTask.workspace_path && React.createElement("div", { className: "p-3 bg-emerald-500/10 border border-emerald-500/20 rounded-lg text-xs space-y-1" }, React.createElement("strong", { className: "text-emerald-400 font-semibold" }, "Git Worktree Active: "), React.createElement("span", { className: "text-indigo-300 font-mono text-[0.6875rem] break-all" }, selectedTask.workspace_path), selectedTask.branch_name && React.createElement("div", { className: "text-slate-400 text-[0.6875rem] mt-0.5" }, "Branch: " + selectedTask.branch_name)), selectedTask.pr_url && React.createElement("div", { className: "p-3.5 bg-purple-500/10 border border-purple-500/25 rounded-lg text-xs space-y-2 shadow-xs" }, React.createElement("div", { className: "flex items-center justify-between gap-2 flex-wrap" }, React.createElement("div", { className: "flex items-center gap-2 text-purple-300 font-semibold" }, renderPrIcon("w-4 h-4 text-purple-400 shrink-0"), React.createElement("span", null, "Pull Request:"), React.createElement("span", { className: "font-mono font-bold bg-purple-500/20 px-2 py-0.5 rounded border border-purple-500/30 text-purple-200" }, formatPrLabel(selectedTask.pr_url))), React.createElement("a", {
		href: selectedTask.pr_url,
		target: "_blank",
		rel: "noopener noreferrer",
		className: "inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-purple-600 hover:bg-purple-500 text-white font-semibold text-xs shadow-md shadow-purple-600/20 transition-all duration-150 cursor-pointer"
	}, "View on GitHub ↗")), React.createElement("div", { className: "flex items-center justify-between gap-2 pt-1 border-t border-purple-500/20 text-slate-300" }, React.createElement("a", {
		href: selectedTask.pr_url,
		target: "_blank",
		rel: "noopener noreferrer",
		className: "text-purple-300 hover:text-purple-200 font-mono text-[0.6875rem] break-all underline decoration-purple-500/50 hover:decoration-purple-300 transition-colors"
	}, selectedTask.pr_url), React.createElement("button", {
		type: "button",
		onClick: () => {
			if (navigator.clipboard) navigator.clipboard.writeText(selectedTask.pr_url);
			showToast("Copied PR URL to clipboard!", "success");
		},
		className: "shrink-0 px-2 py-0.5 rounded text-[0.625rem] bg-purple-500/20 hover:bg-purple-500/30 text-purple-300 border border-purple-500/30 cursor-pointer transition-colors",
		title: "Copy PR URL"
	}, "Copy"))), (() => {
		const prog = selectedTask.session_progress;
		const rawSessions = prog && prog.sessions && prog.sessions.length > 0 ? prog.sessions : prog && prog.has_session ? [prog] : [];
		if (rawSessions.length === 0 && selectedTask.status !== "running") return null;
		const taskSessions = rawSessions.slice().reverse();
		const activeIdx = selectedSessionIdx >= 0 && selectedSessionIdx < taskSessions.length ? selectedSessionIdx : 0;
		const currentSession = taskSessions[activeIdx] || prog || {};
		const isOngoing = currentSession.status === "ongoing" || currentSession.is_active || prog && prog.is_alive && (currentSession.session_id ? currentSession.session_id === prog.session_id : activeIdx === 0);
		const agentRole = currentSession.agent || selectedTask.assignee || "zf-builder";
		const agentMeta = AGENT_META[agentRole] || {};
		const agentIcon = currentSession.agent_icon || agentMeta.icon || "🤖";
		const agentLabel = currentSession.agent_label || agentMeta.label || agentRole;
		const basePath = typeof window !== "undefined" && window.__HERMES_BASE_PATH__ ? "/" + String(window.__HERMES_BASE_PATH__).replace(/^\/|\/$/g, "") : "";
		const curSid = currentSession.session_id || prog && prog.session_id;
		const chatUrl = curSid ? basePath + "/chat?resume=" + encodeURIComponent(curSid) + (agentRole ? "&profile=" + encodeURIComponent(agentRole) : "") : null;
		return React.createElement("div", { className: "bg-slate-950/80 border border-indigo-500/30 rounded-xl p-4 space-y-3.5 shadow-sm" }, taskSessions.length > 1 && React.createElement("div", { className: "space-y-1.5 pb-3 border-b border-slate-800/80" }, React.createElement("div", { className: "text-[11px] font-semibold text-slate-400 uppercase tracking-wider flex items-center justify-between" }, React.createElement("span", null, "AI Sessions (" + taskSessions.length + ")"), React.createElement("span", { className: "text-slate-500 font-normal lowercase" }, "click session to inspect")), React.createElement("div", { className: "flex items-center gap-1.5 overflow-x-auto pb-1 zfk-scrollbar" }, taskSessions.map((s, sIdx) => {
			const sIsOngoing = s.status === "ongoing" || s.is_active || prog && prog.is_alive && (s.session_id ? s.session_id === prog.session_id : sIdx === 0);
			const sMeta = AGENT_META[s.agent] || {};
			const sIcon = s.agent_icon || sMeta.icon || "🤖";
			const sLabel = s.agent_label || sMeta.label || s.agent || "Agent";
			const sNum = taskSessions.length - sIdx;
			return React.createElement("button", {
				key: s.session_id || sIdx,
				type: "button",
				className: "flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-medium border transition-all cursor-pointer shrink-0 " + (sIdx === activeIdx ? "bg-indigo-600/30 border-indigo-400 text-white font-semibold shadow-xs" : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200 hover:bg-slate-800/80"),
				onClick: () => setSelectedSessionIdx(sIdx)
			}, React.createElement("span", null, sIcon), React.createElement("span", null, sLabel + " #" + sNum), React.createElement("span", { className: "w-2 h-2 rounded-full " + (sIsOngoing ? "bg-emerald-400 zfk-pulse-active" : "bg-slate-600") }), s.turn_count ? React.createElement("span", { className: "text-[10px] text-slate-400 font-mono" }, s.turn_count + "t") : null);
		}))), React.createElement("div", { className: "flex flex-wrap items-center justify-between gap-2 pb-2" }, React.createElement("div", { className: "flex items-center gap-2 flex-wrap" }, React.createElement("span", { className: "w-2.5 h-2.5 rounded-full shrink-0 " + (isOngoing ? "bg-emerald-400 zfk-pulse-active" : "bg-slate-500") }), React.createElement("span", { className: "font-semibold text-xs text-white flex items-center gap-1.5" }, agentIcon, agentLabel, React.createElement("span", { className: "font-normal text-slate-400" }, isOngoing ? "• Ongoing Execution" : "• Finished Session")), prog && prog.worker_pid && isOngoing && React.createElement("span", { className: "text-[0.625rem] font-mono px-2 py-0.5 rounded-full bg-slate-800 text-slate-400 border border-slate-700/60" }, "PID: " + prog.worker_pid), curSid && React.createElement("span", {
			className: "text-xs font-mono font-medium text-purple-300 truncate max-w-[160px]",
			title: "Session ID: " + curSid
		}, curSid)), React.createElement("div", { className: "flex items-center gap-2" }, isOngoing && React.createElement("button", {
			type: "button",
			disabled: stoppingSessionId === (curSid || selectedTask.id),
			className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-semibold bg-rose-950/70 hover:bg-rose-900 text-rose-300 border border-rose-800/80 hover:border-rose-800/60 transition-colors cursor-pointer shadow-xs disabled:opacity-50",
			onClick: () => handleStopTaskSession(selectedTask.id, curSid),
			title: "Safely terminate worker process group and stop session"
		}, React.createElement("span", null, "⏹"), React.createElement("span", null, stoppingSessionId === (curSid || selectedTask.id) ? "Stopping..." : "Stop Session")), chatUrl && React.createElement("a", {
			href: chatUrl,
			className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-medium bg-indigo-600 hover:bg-indigo-500 text-white transition-colors cursor-pointer shadow-xs",
			target: "_blank",
			rel: "noreferrer",
			title: "Open session in Hermes Chat"
		}, "Open Chat ↗"), React.createElement("button", {
			type: "button",
			className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-white border border-slate-700/60 transition-colors cursor-pointer",
			onClick: () => refreshSessionProgress(selectedTask.id),
			title: "Refresh session status"
		}, "🔄 Refresh"))), React.createElement("div", { className: "grid grid-cols-2 sm:grid-cols-4 gap-2.5" }, React.createElement("div", { className: "bg-slate-900/80 border border-slate-800/80 rounded-lg p-2.5 flex flex-col gap-1" }, React.createElement("span", { className: "text-[0.625rem] font-semibold uppercase tracking-wider text-purple-400/90" }, "Session ID"), React.createElement("span", {
			className: "text-xs font-medium text-purple-300 font-mono truncate",
			title: curSid
		}, curSid || "Detecting...")), React.createElement("div", { className: "bg-slate-900/80 border border-slate-800/80 rounded-lg p-2.5 flex flex-col gap-1" }, React.createElement("span", { className: "text-[0.625rem] font-semibold uppercase tracking-wider text-slate-400" }, "Model"), React.createElement("span", { className: "text-xs font-medium text-slate-200 truncate" }, currentSession.model || prog && prog.model || "Default")), React.createElement("div", { className: "bg-slate-900/80 border border-slate-800/80 rounded-lg p-2.5 flex flex-col gap-1" }, React.createElement("span", { className: "text-[0.625rem] font-semibold uppercase tracking-wider text-slate-400" }, "Turns / Msgs"), React.createElement("span", { className: "text-xs font-semibold text-emerald-400 truncate" }, (currentSession.turn_count || 0) + " turns (" + (currentSession.message_count || 0) + " msgs)")), React.createElement("div", { className: "bg-slate-900/80 border border-slate-800/80 rounded-lg p-2.5 flex flex-col gap-1" }, React.createElement("span", { className: "text-[0.625rem] font-semibold uppercase tracking-wider text-slate-400" }, "Duration / Time"), React.createElement("span", { className: "text-xs font-medium text-slate-200 truncate" }, currentSession.duration_seconds ? `${Math.floor(currentSession.duration_seconds / 60)}m ${currentSession.duration_seconds % 60}s` : timeAgo(currentSession.ended_at || currentSession.started_at || prog && prog.last_active) || "Just now"))), currentSession.recent_steps && currentSession.recent_steps.length > 0 && React.createElement("div", { className: "mt-3 space-y-2" }, React.createElement("div", { className: "text-xs font-semibold text-slate-400" }, "Recent Agent Actions & Tool Executions"), React.createElement("div", { className: "space-y-1.5 max-h-48 overflow-y-auto zfk-scrollbar pr-1" }, currentSession.recent_steps.map((st) => React.createElement("div", {
			key: st.id,
			className: "bg-slate-900/60 border border-slate-800/70 rounded-md p-2 text-xs space-y-1"
		}, React.createElement("div", { className: "flex items-center gap-2" }, React.createElement("span", { className: "text-[0.625rem] font-mono uppercase px-1.5 py-0.5 rounded bg-slate-800 text-indigo-300 border border-slate-700/60" }, st.tool_name ? "tool: " + st.tool_name : st.role), React.createElement("span", { className: "text-[0.6875rem] text-slate-500" }, timeAgo(st.timestamp))), React.createElement("div", { className: "text-[0.6875rem] text-slate-400 font-mono break-all line-clamp-2" }, st.snippet))))), prog && prog.log_tail && isOngoing && React.createElement("details", { className: "mt-3 text-xs" }, React.createElement("summary", { className: "cursor-pointer text-slate-400 hover:text-slate-200 font-medium select-none outline-none py-1" }, "📄 Show Worker Process Log Output"), React.createElement("pre", { className: "mt-2 p-3 bg-black/60 border border-slate-800 rounded-lg text-[0.6875rem] font-mono text-emerald-400/90 whitespace-pre-wrap max-h-56 overflow-y-auto zfk-scrollbar" }, prog.log_tail)));
	})(), React.createElement("div", { className: "p-3.5 rounded-lg bg-slate-950/70 border border-slate-800/90 space-y-3" }, React.createElement("div", { className: "flex items-center justify-between" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "🔗 Task Dependencies & Sequential Relations"), React.createElement("span", { className: "text-[10px] text-slate-500" }, "Parent blockers vs Peer related features")), selectedTask.parents && selectedTask.parents.length > 0 && React.createElement("div", { className: "space-y-1.5" }, React.createElement("span", { className: "text-[11px] font-semibold text-slate-400" }, "Upstream Dependencies:"), React.createElement("div", { className: "flex flex-col gap-1.5" }, selectedTask.parents.map((p) => React.createElement("div", {
		key: p.id,
		className: "flex items-center justify-between p-2 rounded-md bg-slate-900 border border-slate-800 text-xs text-slate-300 gap-2"
	}, React.createElement("div", { className: "flex items-center gap-2 min-w-0 flex-wrap" }, p.link_type === "relates_to" ? React.createElement("span", { className: "px-1.5 py-0.5 rounded text-[10px] font-bold bg-sky-950/80 text-sky-300 border border-sky-800/60" }, "🔵 Relates to") : React.createElement("span", { className: "px-1.5 py-0.5 rounded text-[10px] font-bold bg-rose-950/80 text-rose-300 border border-rose-800/60" }, "🔴 Blocks"), p.repo_alias && React.createElement("span", { className: "px-1.5 py-0.5 rounded text-[10px] font-mono font-semibold bg-slate-800 text-teal-300 border border-slate-700/60" }, "📦 " + p.repo_alias), React.createElement("span", { className: "font-mono font-semibold text-indigo-300" }, "#" + p.id), React.createElement("span", { className: "truncate max-w-[240px]" }, p.title)), React.createElement("div", { className: "flex items-center gap-1.5 shrink-0" }, React.createElement("span", { className: "text-[0.625rem] font-medium capitalize px-1.5 py-0.5 rounded border border-slate-700 bg-slate-800 text-slate-400" }, p.status), React.createElement("button", {
		type: "button",
		className: "text-rose-400 hover:text-rose-300 px-1 text-xs font-semibold cursor-pointer",
		onClick: () => handleRemoveDependency(p.id),
		title: "Remove dependency"
	}, "✕")))))), selectedTask.children && selectedTask.children.length > 0 && React.createElement("div", { className: "space-y-1.5 pt-1" }, React.createElement("span", { className: "text-[11px] font-semibold text-slate-400" }, "Downstream Blocked / Related Tasks:"), React.createElement("div", { className: "flex flex-col gap-1.5" }, selectedTask.children.map((c) => React.createElement("div", {
		key: c.id,
		className: "flex items-center justify-between p-2 rounded-md bg-slate-900 border border-slate-800 text-xs text-slate-300 gap-2"
	}, React.createElement("div", { className: "flex items-center gap-2 min-w-0 flex-wrap" }, c.link_type === "relates_to" ? React.createElement("span", { className: "px-1.5 py-0.5 rounded text-[10px] font-bold bg-sky-950/80 text-sky-300 border border-sky-800/60" }, "🔵 Relates to") : React.createElement("span", { className: "px-1.5 py-0.5 rounded text-[10px] font-bold bg-amber-950/80 text-amber-300 border border-amber-800/60" }, "⏳ Blocked by this"), c.repo_alias && React.createElement("span", { className: "px-1.5 py-0.5 rounded text-[10px] font-mono font-semibold bg-slate-800 text-teal-300 border border-slate-700/60" }, "📦 " + c.repo_alias), React.createElement("span", { className: "font-mono font-semibold text-indigo-300" }, "#" + c.id), React.createElement("span", { className: "truncate max-w-[240px]" }, c.title)), React.createElement("span", { className: "text-[0.625rem] font-medium capitalize px-1.5 py-0.5 rounded border border-slate-700 bg-slate-800 text-slate-400" }, c.status))))), React.createElement("div", { className: "flex items-center gap-2 pt-2 border-t border-slate-800/80 flex-wrap sm:flex-nowrap" }, React.createElement("div", {
		className: "relative flex-1 min-w-[200px] max-w-full",
		ref: depDropdownRef
	}, React.createElement("div", { className: "flex items-center bg-slate-900 border border-slate-800 focus-within:border-indigo-500 rounded px-2.5 py-1.5 text-xs gap-1.5 transition-colors" }, React.createElement("span", { className: "text-slate-500 select-none text-[11px]" }, "🔍"), React.createElement("input", {
		type: "text",
		className: "bg-transparent text-xs text-slate-100 placeholder-slate-500 outline-none w-full min-w-0",
		placeholder: depTaskId ? (() => {
			const t = (tasks || []).find((item) => String(item.id) === String(depTaskId));
			return t ? "#" + t.id + " " + (t.repo_alias ? "[" + t.repo_alias + "] " : "") + t.title : "-- Link to another task --";
		})() : "Search task to link...",
		value: depSearchQuery,
		onFocus: () => setIsDepDropdownOpen(true),
		onChange: (e) => {
			setDepSearchQuery(e.target.value);
			setIsDepDropdownOpen(true);
		}
	}), depTaskId && React.createElement("button", {
		type: "button",
		className: "text-slate-500 hover:text-slate-300 text-xs px-1 cursor-pointer",
		onClick: () => {
			setDepTaskId("");
			setDepSearchQuery("");
		},
		title: "Clear selection"
	}, "✕")), isDepDropdownOpen && React.createElement("div", { className: "absolute left-0 right-0 top-full mt-1 max-h-56 overflow-y-auto bg-slate-900/95 backdrop-blur-md border border-slate-800 rounded-lg shadow-2xl z-30 divide-y divide-slate-800/50" }, (() => {
		const query = depSearchQuery.trim().toLowerCase();
		const filtered = (tasks || []).filter((t) => t.id !== selectedTask.id && (!selectedTask.parents || !selectedTask.parents.some((p) => p.id === t.id))).filter((t) => {
			if (!query) return true;
			const matchId = String(t.id).includes(query);
			const matchTitle = (t.title || "").toLowerCase().includes(query);
			const matchRepo = (t.repo_alias || "").toLowerCase().includes(query);
			const matchStatus = (t.status || "").toLowerCase().includes(query);
			return matchId || matchTitle || matchRepo || matchStatus;
		});
		if (filtered.length === 0) return React.createElement("div", { className: "p-2.5 text-xs text-slate-500 text-center" }, "No matching tasks found");
		return filtered.map((t) => React.createElement("button", {
			key: t.id,
			type: "button",
			className: "w-full text-left px-2.5 py-2 hover:bg-slate-800/80 transition-colors flex items-center justify-between gap-2 text-xs cursor-pointer " + (String(depTaskId) === String(t.id) ? "bg-indigo-950/40 text-indigo-200" : "text-slate-300"),
			onClick: () => {
				setDepTaskId(t.id);
				setDepSearchQuery("");
				setIsDepDropdownOpen(false);
			}
		}, React.createElement("div", { className: "flex items-center gap-1.5 min-w-0 flex-1" }, React.createElement("span", { className: "font-mono font-semibold text-indigo-400 shrink-0" }, "#" + t.id), t.repo_alias && React.createElement("span", { className: "px-1 py-0.5 rounded text-[10px] font-mono bg-slate-800 text-teal-300 border border-slate-700/60 shrink-0" }, t.repo_alias), React.createElement("span", { className: "truncate" }, t.title)), React.createElement("span", { className: "text-[10px] capitalize px-1.5 py-0.5 rounded border border-slate-700/70 bg-slate-800/60 text-slate-400 shrink-0" }, t.status)));
	})())), React.createElement("select", {
		className: "bg-slate-900 border border-slate-800 rounded px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500 cursor-pointer shrink-0",
		value: depLinkType,
		onChange: (e) => setDepLinkType(e.target.value)
	}, React.createElement("option", { value: "blocks" }, "🔴 Blocks (Hard Blocker)"), React.createElement("option", { value: "relates_to" }, "🔵 Relates to (Soft Peer)")), React.createElement("button", {
		type: "button",
		disabled: !depTaskId,
		className: "px-3 py-1.5 rounded text-xs font-medium text-indigo-300 bg-indigo-950/70 hover:bg-indigo-900 border border-indigo-500/40 transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed shrink-0",
		onClick: handleLinkDependency
	}, "+ Link"))), React.createElement("div", { className: "space-y-2" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Discussion & Activity (" + (selectedTask.comments && selectedTask.comments.length || 0) + ")"), React.createElement("div", { className: "space-y-2 max-h-52 overflow-y-auto zfk-scrollbar pr-1" }, !selectedTask.comments || selectedTask.comments.length === 0 ? React.createElement("div", { className: "text-xs text-slate-500 italic py-2" }, "No comments yet.") : selectedTask.comments.map((c) => React.createElement("div", {
		key: c.id,
		className: "bg-slate-950/60 border border-slate-800/80 rounded-lg p-3 space-y-1.5"
	}, React.createElement("div", { className: "flex items-center justify-between text-xs" }, React.createElement("span", { className: "font-semibold text-indigo-400" }, "@" + c.author), React.createElement("span", { className: "text-[0.6875rem] text-slate-500" }, timeAgo(c.created_at))), React.createElement("div", { className: "text-xs text-slate-300 leading-relaxed" }, React.createElement(MarkdownView, { content: c.body }))))), React.createElement("form", {
		onSubmit: handleAddCommentSubmit,
		className: "flex gap-2 mt-2"
	}, React.createElement("input", {
		className: "flex-1 bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors",
		placeholder: "Write a note or comment...",
		value: newCommentText,
		onChange: (e) => setNewCommentText(e.target.value)
	}), React.createElement("button", {
		type: "submit",
		className: "px-3.5 py-2 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 hover:text-white border border-slate-700 transition-colors cursor-pointer"
	}, "Post"))));
}
//#endregion
//#region dashboard/src/modals/NewTaskModal.jsx
function NewTaskModal(props) {
	const { showNewTaskModal, setShowNewTaskModal, newTaskForm, setNewTaskForm, handleCreateTaskSubmit, handleCreateTask, isSubmittingTask, boards, selectedBoard } = props;
	const onSubmitHandler = handleCreateTaskSubmit || handleCreateTask;
	const chosenBoardSlug = newTaskForm.board_slug || (selectedBoard && selectedBoard !== "all" ? selectedBoard : boards[0] ? boards[0].slug : "");
	const activeBoardObj = (boards || []).find((b) => b.slug === chosenBoardSlug);
	const boardRepos = activeBoardObj && activeBoardObj.repositories || [];
	const defaultRepo = boardRepos[0];
	const currentRepoAlias = newTaskForm.repo_alias || (defaultRepo ? defaultRepo.repo_alias : "");
	return React.createElement(Modal, {
		isOpen: showNewTaskModal,
		onClose: () => setShowNewTaskModal(false),
		title: "Create New Zero Factory Task",
		bodyClassName: "p-0 flex flex-col flex-1 overflow-hidden"
	}, React.createElement("form", {
		onSubmit: onSubmitHandler,
		className: "flex flex-col flex-1 overflow-hidden m-0"
	}, React.createElement("div", { className: "p-4 sm:p-6 space-y-4 overflow-y-auto zfk-scrollbar flex-1" }, React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Task Title *"), React.createElement("input", {
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors",
		required: true,
		placeholder: "e.g. Implement caching layer for Redis",
		value: newTaskForm.title,
		onChange: (e) => setNewTaskForm({
			...newTaskForm,
			title: e.target.value
		})
	})), boards && boards.length > 0 && React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Target Board *"), React.createElement("select", {
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors cursor-pointer",
		value: chosenBoardSlug,
		onChange: (e) => {
			const bSlug = e.target.value;
			const bObj = (boards || []).find((x) => x.slug === bSlug);
			const dRepo = (bObj && bObj.repositories || [])[0];
			setNewTaskForm({
				...newTaskForm,
				board_slug: bSlug,
				repo_alias: dRepo ? dRepo.repo_alias : ""
			});
		}
	}, boards.map((b) => React.createElement("option", {
		key: b.slug,
		value: b.slug
	}, b.slug)))), boardRepos.length > 0 && React.createElement("div", { className: "space-y-1.5" }, React.createElement("div", { className: "flex items-center justify-between" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, newTaskForm.status === "triage" && boardRepos.length > 1 ? "Target Repositories (Multi-Repo Triage) *" : "Target Repository (Multi-Repo Architecture) *"), newTaskForm.status === "triage" && boardRepos.length > 1 && React.createElement("div", { className: "flex items-center gap-2" }, React.createElement("button", {
		type: "button",
		className: "text-[11px] text-indigo-400 hover:text-indigo-300 font-medium cursor-pointer transition-colors",
		onClick: () => {
			const all = boardRepos.map((r) => r.repo_alias);
			setNewTaskForm({
				...newTaskForm,
				target_repos: all,
				repo_alias: all[0] || ""
			});
		}
	}, "Select All"), React.createElement("span", { className: "text-slate-600 text-[10px]" }, "•"), React.createElement("button", {
		type: "button",
		className: "text-[11px] text-slate-400 hover:text-slate-300 font-medium cursor-pointer transition-colors",
		onClick: () => {
			const first = boardRepos[0].repo_alias;
			setNewTaskForm({
				...newTaskForm,
				target_repos: [first],
				repo_alias: first
			});
		}
	}, "Reset"))), newTaskForm.status === "triage" && boardRepos.length > 1 ? React.createElement("div", { className: "p-3 bg-slate-950 border border-slate-800 rounded-lg space-y-2.5" }, React.createElement("div", { className: "flex flex-wrap gap-2" }, boardRepos.map((r) => {
		const activeList = newTaskForm.target_repos && newTaskForm.target_repos.length > 0 ? newTaskForm.target_repos : currentRepoAlias ? [currentRepoAlias] : [boardRepos[0].repo_alias];
		const isSelected = activeList.includes(r.repo_alias);
		return React.createElement("button", {
			key: r.repo_alias,
			type: "button",
			onClick: () => {
				let next;
				if (isSelected) {
					if (activeList.length > 1) next = activeList.filter((x) => x !== r.repo_alias);
					else next = activeList;
				} else next = [...activeList, r.repo_alias];
				setNewTaskForm({
					...newTaskForm,
					target_repos: next,
					repo_alias: next[0] || ""
				});
			},
			className: "px-2.5 py-1.5 rounded-md text-xs font-mono font-medium border transition-all cursor-pointer flex items-center gap-1.5 " + (isSelected ? "bg-indigo-950/70 border-indigo-500/60 text-indigo-200 shadow-xs shadow-indigo-950/40" : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-300 hover:border-slate-700")
		}, React.createElement("span", { className: isSelected ? "text-indigo-400 font-bold" : "text-slate-600" }, isSelected ? "✓" : "○"), "📦 " + r.repo_alias, React.createElement("span", { className: "text-[10px] text-slate-500 font-sans" }, `(${r.target_branch || "main"})`));
	})), React.createElement("div", { className: "text-[10px] text-indigo-400/90 font-sans flex items-center gap-1.5" }, React.createElement("span", null, "🔀"), React.createElement("span", null, "Multi-repo triage tasks can be automatically split into individual Todo tasks per repository once triaged."))) : React.createElement("select", {
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors cursor-pointer font-mono",
		value: currentRepoAlias,
		onChange: (e) => setNewTaskForm({
			...newTaskForm,
			repo_alias: e.target.value,
			target_repos: [e.target.value]
		})
	}, boardRepos.map((r) => React.createElement("option", {
		key: r.repo_alias,
		value: r.repo_alias
	}, r.repo_alias + " (" + (r.target_branch || "main") + ")"))), React.createElement("p", { className: "text-[10px] text-slate-500 m-0 font-sans" }, "Repository checked out as writable worktree (task/<id> branch). Sibling repos are checked out side-by-side.")), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-2 gap-4" }, React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Stage & Actor"), (() => {
		const preview = COLUMN_DEFAULT_PREVIEW[newTaskForm.status] || COLUMN_DEFAULT_PREVIEW.triage;
		return React.createElement("div", { className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-300 flex items-center justify-between" }, React.createElement("span", { className: "font-semibold" }, preview.label), React.createElement("span", { className: "font-mono text-[11px] text-slate-400" }, preview.actor));
	})()), React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Priority"), React.createElement("select", {
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors cursor-pointer",
		value: newTaskForm.priority,
		onChange: (e) => setNewTaskForm({
			...newTaskForm,
			priority: e.target.value
		})
	}, React.createElement("option", { value: "P0" }, "P0 - Critical / Blocker"), React.createElement("option", { value: "P1" }, "P1 - High"), React.createElement("option", { value: "P2" }, "P2 - Normal"), React.createElement("option", { value: "P3" }, "P3 - Low")))), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-2 gap-4" }, React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Initial Column"), React.createElement("select", {
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors cursor-pointer",
		value: newTaskForm.status === "triage" ? "human" : newTaskForm.status,
		onChange: (e) => setNewTaskForm({
			...newTaskForm,
			status: e.target.value === "human" ? "triage" : e.target.value
		})
	}, COLUMNS.map((c) => React.createElement("option", {
		key: c.id,
		value: c.id
	}, c.title)))), React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Repository / Tenant"), React.createElement("input", {
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors",
		placeholder: "e.g. zerofactory or git repo path",
		value: newTaskForm.tenant,
		onChange: (e) => setNewTaskForm({
			...newTaskForm,
			tenant: e.target.value
		})
	}))), Boolean(activeBoardObj && activeBoardObj.enabled !== false && activeBoardObj.auto_egm_enabled && newTaskForm.status === "triage") && React.createElement("div", { className: "p-2.5 rounded-lg bg-amber-500/10 border border-amber-500/30 text-amber-200 text-[11px] leading-relaxed flex items-start gap-2" }, React.createElement("span", { className: "shrink-0" }, "⚡"), React.createElement("span", null, "Auto EGM is enabled on ", React.createElement("span", { className: "font-mono font-semibold" }, activeBoardObj.slug), ": new Triage tasks automatically start spec drafting and Goldfish audit (up to 2 concurrent EGM tasks) before parking in Human: spec_approval.")), React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Pull Request URL (Optional)"), React.createElement("input", {
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors font-mono",
		placeholder: "e.g. https://github.com/owner/repo/pull/123",
		value: newTaskForm.pr_url || "",
		onChange: (e) => setNewTaskForm({
			...newTaskForm,
			pr_url: e.target.value
		})
	})), React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Description & Acceptance Criteria"), React.createElement("textarea", {
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors min-h-[100px] resize-y leading-relaxed",
		placeholder: "Provide context, requirements, edge cases, and steps for the agent...",
		value: newTaskForm.description,
		onChange: (e) => setNewTaskForm({
			...newTaskForm,
			description: e.target.value
		})
	}))), React.createElement("div", { className: "flex flex-wrap items-center justify-end gap-2 sm:gap-2.5 px-4 sm:px-6 py-3 sm:py-3.5 border-t border-slate-800 bg-slate-900/50 shrink-0" }, React.createElement("button", {
		type: "button",
		className: "px-3.5 py-1.5 rounded-lg text-xs font-medium text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 border border-slate-700 transition-colors cursor-pointer",
		onClick: () => setShowNewTaskModal(false)
	}, "Cancel"), React.createElement("button", {
		type: "submit",
		disabled: isSubmittingTask,
		className: "px-4 py-1.5 rounded-lg text-xs font-medium text-white bg-indigo-600 hover:bg-indigo-500 transition-colors cursor-pointer shadow-xs shadow-indigo-600/30 disabled:opacity-50"
	}, isSubmittingTask ? "Creating..." : "Create Task"))));
}
//#endregion
//#region dashboard/src/modals/NewBoardModal.jsx
function NewBoardModal(props) {
	const { showNewBoardModal, setShowNewBoardModal, newBoardForm, setNewBoardForm, handleCreateBoard, handleCreateBoardSubmit = handleCreateBoard, isSubmittingBoard, boards = [], setActiveView = () => {}, createBoardError = "", setCreateBoardError = () => {}, isTestingClone = false, handleTestClone = () => {}, cloneTestResult = null, setCloneTestResult = () => {} } = props;
	if (!showNewBoardModal) return null;
	const repos = newBoardForm.repositories && newBoardForm.repositories.length > 0 ? newBoardForm.repositories : [{
		repo_alias: computeGitSlug(newBoardForm.git_url || "") || "main",
		git_url: newBoardForm.git_url || "",
		target_branch: newBoardForm.target_branch || "main",
		additional_reviewer_usernames: newBoardForm.additional_reviewer_usernames || ""
	}];
	const updateRepo = (index, field, value) => {
		const updated = [...repos];
		const current = {
			...updated[index],
			[field]: value
		};
		if (field === "git_url" && (!current.repo_alias || current.repo_alias === "main")) {
			const slug = computeGitSlug(value);
			if (slug) current.repo_alias = slug;
		}
		updated[index] = current;
		const updates = {
			...newBoardForm,
			repositories: updated
		};
		if (field === "git_url" && !newBoardForm.slug) {
			const autoSlug = computeGitSlug(value);
			if (autoSlug) updates.slug = autoSlug;
		}
		if (index === 0) {
			if (field === "git_url") updates.git_url = value;
			if (field === "target_branch") updates.target_branch = value;
			if (field === "additional_reviewer_usernames") updates.additional_reviewer_usernames = value;
		}
		setNewBoardForm(updates);
	};
	const addRepo = () => {
		const updated = [...repos, {
			repo_alias: "",
			git_url: "",
			target_branch: "main",
			additional_reviewer_usernames: ""
		}];
		setNewBoardForm({
			...newBoardForm,
			repositories: updated
		});
	};
	const removeRepo = (index) => {
		if (repos.length <= 1) return;
		const updated = repos.filter((_, idx) => idx !== index);
		const updates = {
			...newBoardForm,
			repositories: updated
		};
		if (index === 0 && updated.length > 0) {
			updates.git_url = updated[0].git_url;
			updates.target_branch = updated[0].target_branch;
			updates.additional_reviewer_usernames = updated[0].additional_reviewer_usernames;
		}
		setNewBoardForm(updates);
	};
	const suggestedSlug = computeGitSlug(repos[0]?.git_url || newBoardForm.git_url || "") || repos[0]?.repo_alias || "";
	const currentSlug = (newBoardForm.slug || "").trim();
	const effectiveSlug = currentSlug || suggestedSlug;
	return React.createElement(Modal, {
		isOpen: showNewBoardModal,
		onClose: boards.length > 0 ? () => setShowNewBoardModal(false) : void 0,
		title: boards.length === 0 ? "Create First Project Board (Required)" : "Create New Project Board",
		subtitle: boards.length === 0 ? "A project board is required to use Zero Factory Kanban" : void 0,
		bodyClassName: "p-0 flex flex-col flex-1 overflow-hidden"
	}, React.createElement("form", {
		onSubmit: handleCreateBoardSubmit,
		className: "flex flex-col flex-1 overflow-hidden m-0"
	}, React.createElement("div", { className: "p-4 sm:p-6 space-y-5 overflow-y-auto zfk-scrollbar flex-1" }, boards.length === 0 && React.createElement("div", { className: "p-3 rounded-lg bg-indigo-950/60 border border-indigo-500/30 text-xs text-indigo-200 leading-relaxed flex items-start gap-2.5" }, React.createElement("span", { className: "text-base leading-none shrink-0 mt-0.5" }, "ℹ️"), React.createElement("div", null, React.createElement("p", { className: "font-semibold mb-0.5 text-white" }, "Initial Board Setup"), React.createElement("p", { className: "text-indigo-200/90" }, "Register a project workspace with one or more repositories to start orchestrating tickets, assigning autonomous agents, and managing side-by-side Git worktrees. You can also review the ", React.createElement("button", {
		type: "button",
		className: "underline text-indigo-300 hover:text-white font-medium cursor-pointer",
		onClick: () => {
			setShowNewBoardModal(false);
			setActiveView("instructions");
		}
	}, "Zero Factory Instructions"), "."))), createBoardError && React.createElement("div", { className: "p-3 rounded-lg bg-rose-950/90 border border-rose-500/60 text-xs text-rose-200 leading-relaxed flex items-start gap-2.5 shadow-sm" }, React.createElement("span", { className: "text-base leading-none shrink-0 mt-0.5" }, "⚠️"), React.createElement("div", null, React.createElement("p", { className: "font-semibold mb-0.5 text-white" }, "Could Not Create Board"), React.createElement("p", { className: "text-rose-200/90 m-0" }, createBoardError))), React.createElement("div", { className: "space-y-1.5 p-3 rounded-lg bg-slate-900/60 border border-slate-800" }, React.createElement("div", { className: "flex items-center justify-between" }, React.createElement("label", { className: "block text-xs font-bold text-slate-200 tracking-wide uppercase" }, "🏷️ Board Slug", React.createElement("span", { className: "text-rose-400 ml-1" }, "*")), suggestedSlug && currentSlug !== suggestedSlug && React.createElement("button", {
		type: "button",
		onClick: () => setNewBoardForm({
			...newBoardForm,
			slug: suggestedSlug
		}),
		className: "text-[11px] text-indigo-400 hover:text-indigo-300 transition-colors cursor-pointer"
	}, "Use suggested: " + suggestedSlug)), React.createElement("input", {
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors font-mono",
		placeholder: suggestedSlug || "e.g. checkout-platform, order-service",
		value: newBoardForm.slug || "",
		onChange: (e) => setNewBoardForm({
			...newBoardForm,
			slug: e.target.value.toLowerCase().replace(/[^a-z0-9_-]/g, "-")
		})
	}), React.createElement("div", { className: "flex items-center justify-between gap-2 text-[10px] text-slate-400" }, React.createElement("span", null, "Unique board identifier for CLI, URLs, and multi-repo task orchestration."), effectiveSlug && React.createElement("span", { className: "font-mono text-slate-500 shrink-0" }, "Slug: ", React.createElement("span", { className: "text-indigo-300 font-semibold" }, effectiveSlug))), effectiveSlug && boards.some((b) => b.slug === effectiveSlug) && React.createElement("div", { className: "p-2 rounded bg-amber-950/60 border border-amber-500/40 text-[11px] text-amber-300 flex items-center gap-1.5" }, React.createElement("span", null, "⚠️"), "A board with slug '", React.createElement("span", { className: "font-mono font-bold text-amber-200" }, effectiveSlug), "' already exists.")), React.createElement("div", { className: "space-y-3" }, React.createElement("div", { className: "flex items-center justify-between" }, React.createElement("label", { className: "block text-xs font-bold text-slate-200 tracking-wide uppercase" }, "📦 Project Repositories (" + repos.length + ")"), React.createElement("button", {
		type: "button",
		onClick: addRepo,
		className: "text-xs font-medium text-indigo-400 hover:text-indigo-300 transition-colors cursor-pointer flex items-center gap-1"
	}, "+ Add Another Repo")), React.createElement("p", { className: "text-[11px] text-slate-400 m-0" }, "All repositories are equal peers with remote URLs, branches, reviewers, and precommit verification. Sibling repositories check out side-by-side in workspaces."), React.createElement("div", { className: "space-y-3 pt-1" }, repos.map((repo, idx) => React.createElement("div", {
		key: idx,
		className: "p-3.5 rounded-lg bg-slate-900/80 border border-slate-800 space-y-3 relative group"
	}, React.createElement("div", { className: "flex items-center justify-between gap-2" }, React.createElement("div", { className: "flex items-center gap-2" }, React.createElement("span", { className: "font-semibold text-xs text-indigo-300 font-mono bg-slate-800 px-2 py-0.5 rounded" }, repo.repo_alias || "Repo #" + (idx + 1))), repos.length > 1 && React.createElement("button", {
		type: "button",
		onClick: () => removeRepo(idx),
		className: "text-rose-400 hover:text-rose-300 text-xs font-medium px-2 py-0.5 rounded hover:bg-rose-950/40 transition-colors cursor-pointer"
	}, "✕ Remove")), React.createElement("div", { className: "space-y-1.5" }, React.createElement("div", { className: "flex items-center justify-between" }, React.createElement("label", { className: "block text-[11px] font-semibold text-slate-300" }, "Remote Git URL *"), React.createElement("button", {
		type: "button",
		disabled: isTestingClone || !repo.git_url,
		onClick: () => handleTestClone(repo.git_url, effectiveSlug, repo.repo_alias || computeGitSlug(repo.git_url)),
		className: "text-[11px] font-medium text-indigo-400 hover:text-indigo-300 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer flex items-center gap-1 transition-colors"
	}, isTestingClone ? "Testing..." : "🧪 Test Clone")), React.createElement("input", {
		className: "w-full bg-slate-950 border border-slate-800 rounded px-2.5 py-1.5 text-xs text-slate-200 placeholder-slate-500 font-mono outline-none focus:border-indigo-500",
		required: true,
		placeholder: "git@github.com:org/repo.git or https://github.com/org/repo.git",
		value: repo.git_url || "",
		onChange: (e) => {
			setCreateBoardError("");
			setCloneTestResult(null);
			updateRepo(idx, "git_url", e.target.value);
		}
	})), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-3 gap-2.5" }, React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-[10px] font-semibold text-slate-400" }, "Repo Alias *"), React.createElement("input", {
		className: "w-full bg-slate-950 border border-slate-800 rounded px-2.5 py-1 text-xs text-slate-200 font-mono placeholder-slate-500 outline-none focus:border-indigo-500",
		required: true,
		placeholder: "e.g. core-api",
		value: repo.repo_alias || "",
		onChange: (e) => updateRepo(idx, "repo_alias", e.target.value)
	})), React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-[10px] font-semibold text-slate-400" }, "Target Branch"), React.createElement("input", {
		className: "w-full bg-slate-950 border border-slate-800 rounded px-2.5 py-1 text-xs text-slate-200 font-mono placeholder-slate-500 outline-none focus:border-indigo-500",
		placeholder: "main",
		value: repo.target_branch || "main",
		onChange: (e) => updateRepo(idx, "target_branch", e.target.value)
	})), React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-[10px] font-semibold text-slate-400" }, "Reviewers (Optional)"), React.createElement("input", {
		className: "w-full bg-slate-950 border border-slate-800 rounded px-2.5 py-1 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500",
		placeholder: "alice, bob",
		value: typeof repo.additional_reviewer_usernames === "string" ? repo.additional_reviewer_usernames : (repo.additional_reviewer_usernames || []).join(", "),
		onChange: (e) => updateRepo(idx, "additional_reviewer_usernames", e.target.value)
	})))))), cloneTestResult && React.createElement("div", { className: `text-[11px] px-2.5 py-1.5 rounded border flex items-start gap-1.5 ${cloneTestResult.ok ? "bg-emerald-950/40 border-emerald-800/60 text-emerald-300" : "bg-rose-950/40 border-rose-800/60 text-rose-300"}` }, React.createElement("span", { className: "shrink-0 font-bold" }, cloneTestResult.ok ? "✓" : "✕"), React.createElement("span", { className: "break-all" }, cloneTestResult.message))), React.createElement("div", { className: "space-y-1.5 pt-2 border-t border-slate-800/80" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-300 tracking-wide" }, "🌐 System Architecture Notes (Optional)"), React.createElement("textarea", {
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors font-mono min-h-[90px] resize-y leading-relaxed",
		placeholder: "# System Architecture & Contracts\n- common-lib: Shared protobuf & business models\n- api-gateway: Reverse proxy routing to order-service\n- order-service: Core transaction handling",
		value: newBoardForm.architecture || "",
		onChange: (e) => setNewBoardForm({
			...newBoardForm,
			architecture: e.target.value
		})
	}), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "High-level service contracts and boundaries injected into agent prompts.")), React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Product Goals & Scope (Optional)"), React.createElement("textarea", {
		rows: 3,
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors resize-y leading-relaxed",
		placeholder: "Target users, product goals, and near-term priorities for this board (optional)",
		value: newBoardForm.description || "",
		onChange: (e) => setNewBoardForm({
			...newBoardForm,
			description: e.target.value
		})
	}), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Scheduled PO Ideation uses this field as its primary product goals when proposing new features.")), React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Max Concurrent Running (Default: 1)"), React.createElement("input", {
		type: "number",
		min: 1,
		step: 1,
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors",
		placeholder: "Max tasks running in parallel on this board (minimum 1)",
		value: newBoardForm.max_concurrent_running ?? 1,
		onChange: (e) => setNewBoardForm({
			...newBoardForm,
			max_concurrent_running: e.target.value
		})
	}), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Caps how many of this board's tasks the dispatcher can run at once.")), React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Quality Mode"), React.createElement("select", {
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors cursor-pointer",
		value: newBoardForm.quality_mode === "thorough" ? "thorough" : "default",
		onChange: (e) => setNewBoardForm({
			...newBoardForm,
			quality_mode: e.target.value
		})
	}, React.createElement("option", { value: "default" }, "Default (profile reasoning, 2 review rounds)"), React.createElement("option", { value: "thorough" }, "Thorough (reasoning floor high, 3 review rounds)")), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Thorough bumps below-high reasoning to high (respecting none and preserving high/xhigh/max/ultra) and allows 3 PR review rounds. Turn limits are configured globally in Settings.")), React.createElement("div", { className: "pt-1 flex items-center justify-between" }, React.createElement("div", null, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "🧠 Auto-Record Memory"), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Capture gotchas & conventions automatically from reviewer feedback.")), React.createElement("input", {
		type: "checkbox",
		className: "h-4 w-4 rounded border-slate-700 bg-slate-950 text-indigo-600 focus:ring-indigo-500 cursor-pointer",
		checked: Boolean(newBoardForm.auto_record_memory !== false),
		onChange: (e) => setNewBoardForm({
			...newBoardForm,
			auto_record_memory: e.target.checked
		})
	})), React.createElement("div", { className: "pt-1 flex items-center justify-between" }, React.createElement("div", null, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "⚡ Auto-Setup Precommit"), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Generate .zerofactory/precommit.sh with automated test, build, and format verification.")), React.createElement("input", {
		type: "checkbox",
		className: "h-4 w-4 rounded border-slate-700 bg-slate-950 text-indigo-600 focus:ring-indigo-500 cursor-pointer",
		checked: Boolean(newBoardForm.auto_setup_precommit !== false),
		onChange: (e) => setNewBoardForm({
			...newBoardForm,
			auto_setup_precommit: e.target.checked
		})
	})), React.createElement("div", { className: "pt-1 flex items-center justify-between" }, React.createElement("div", null, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "🚀 Auto-Setup Pre-Start"), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Generate .zerofactory/prestart.sh to hydrate worktrees and verify tooling before zf-builder and zf-reviewer start.")), React.createElement("input", {
		type: "checkbox",
		className: "h-4 w-4 rounded border-slate-700 bg-slate-950 text-indigo-600 focus:ring-indigo-500 cursor-pointer",
		checked: Boolean(newBoardForm.auto_setup_prestart),
		onChange: (e) => setNewBoardForm({
			...newBoardForm,
			auto_setup_prestart: e.target.checked
		})
	})), React.createElement("div", { className: "pt-2 border-t border-slate-800/60 flex flex-col gap-1.5" }, React.createElement("div", { className: "flex items-center justify-between" }, React.createElement("div", null, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "⚡ Auto-Merge Approved PRs"), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Automatically merge PRs when zf-reviewer approves without human sign-off.")), React.createElement("input", {
		type: "checkbox",
		className: "h-4 w-4 rounded border-slate-700 bg-slate-950 text-indigo-600 focus:ring-indigo-500 cursor-pointer",
		checked: Boolean(newBoardForm.automerge),
		onChange: (e) => setNewBoardForm({
			...newBoardForm,
			automerge: e.target.checked
		})
	})), Boolean(newBoardForm.automerge) && React.createElement("div", { className: "p-2 rounded bg-amber-500/10 border border-amber-500/30 text-amber-300 text-[11px] leading-relaxed" }, "⚠️ Warning: Auto-merge directly merges to target branch once approved. Ensure repository has comprehensive automated tests in .zerofactory/precommit.sh.")), React.createElement("div", { className: "pt-2 border-t border-slate-800/60 flex flex-col gap-1.5" }, React.createElement("div", { className: "flex items-center justify-between" }, React.createElement("div", null, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "🔇 Skip CI on Autonomous Commits ([skip ci])"), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Append [skip ci] to builder commits, branch-sync merges, and squash auto-merges to avoid GitHub Actions spam.")), React.createElement("input", {
		type: "checkbox",
		className: "h-4 w-4 rounded border-slate-700 bg-slate-950 text-indigo-600 focus:ring-indigo-500 cursor-pointer",
		checked: Boolean(newBoardForm.skip_ci_commits),
		onChange: (e) => setNewBoardForm({
			...newBoardForm,
			skip_ci_commits: e.target.checked
		})
	})), Boolean(newBoardForm.skip_ci_commits) && React.createElement("div", { className: "p-2 rounded bg-amber-500/10 border border-amber-500/30 text-amber-300 text-[11px] leading-relaxed" }, "ℹ️ Tip: Pair with a nightly scheduled CI workflow so clean-runner checks still run periodically. Avoid if branch protection requires status checks on every PR.")), React.createElement("div", { className: "pt-2 border-t border-slate-800/60 flex flex-col gap-1.5" }, React.createElement("div", { className: "flex items-center justify-between" }, React.createElement("div", null, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "⚡ Auto EGM (Draft & Audit New Tasks)"), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Route new non-external Triage tasks straight into 2-session spec drafting + Goldfish audit.")), React.createElement("input", {
		type: "checkbox",
		className: "h-4 w-4 rounded border-slate-700 bg-slate-950 text-indigo-600 focus:ring-indigo-500 cursor-pointer",
		checked: Boolean(newBoardForm.auto_egm_enabled),
		onChange: (e) => setNewBoardForm({
			...newBoardForm,
			auto_egm_enabled: e.target.checked
		})
	})), Boolean(newBoardForm.auto_egm_enabled) && React.createElement("div", { className: "p-2 rounded bg-amber-500/10 border border-amber-500/30 text-amber-300 text-[11px] leading-relaxed" }, "⚠️ Auto EGM runs 2 sessions (Elephant draft + Goldfish audit, pinned to default quality, max 2 concurrent EGM tasks per board) and always parks in Human: spec_approval. Synced GitHub issues are never auto-dispatched."))), React.createElement("div", { className: "flex flex-wrap items-center justify-end gap-2 sm:gap-2.5 px-4 sm:px-6 py-3 sm:py-3.5 border-t border-slate-800 bg-slate-900/50 shrink-0" }, boards.length > 0 && React.createElement("button", {
		type: "button",
		className: "px-3.5 py-1.5 rounded-lg text-xs font-medium text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 border border-slate-700 transition-colors cursor-pointer",
		onClick: () => setShowNewBoardModal(false)
	}, "Cancel"), React.createElement("button", {
		type: "submit",
		disabled: isSubmittingBoard,
		className: "px-4 py-1.5 rounded-lg text-xs font-medium text-white bg-indigo-600 hover:bg-indigo-500 transition-colors cursor-pointer shadow-xs shadow-indigo-600/30 disabled:opacity-50 disabled:cursor-not-allowed"
	}, isSubmittingBoard ? "Creating..." : boards.length === 0 ? "Create & Get Started" : "Create Board"))));
}
//#endregion
//#region dashboard/src/modals/EditBoardModal.jsx
function EditBoardModal(props) {
	const { showEditBoardModal, setShowEditBoardModal, editBoardForm, setEditBoardForm, handleUpdateBoard, handleUpdateBoardSubmit = handleUpdateBoard, handleDeleteBoard, isSubmittingBoard, isTestingClone = false, handleTestClone = () => {}, cloneTestResult = null, setCloneTestResult = () => {}, precommitStatuses = {}, precommitStatus = null, isSettingUpPrecommit = false, handleTriggerPrecommitSetup = () => {}, prestartStatuses = {}, prestartStatus = null, isSettingUpPrestart = false, handleTriggerPrestartSetup = () => {}, openwikiStatuses = {}, openwikiStatus = null, isSettingUpOpenwiki = false, handleTriggerOpenwikiSetup = () => {}, ghIssuesStatuses = {}, ghIssuesStatus = null, isSettingUpGhIssues = false, handleTriggerGhIssuesSetup = () => {}, handleAddBoardRepo = () => {}, handleDeleteBoardRepo = () => {}, onOpenCronModal = null } = props;
	const [newRepoAlias, setNewRepoAlias] = React.useState("");
	const [newRepoUrl, setNewRepoUrl] = React.useState("");
	const [newRepoBranch, setNewRepoBranch] = React.useState("main");
	const [newRepoReviewers, setNewRepoReviewers] = React.useState("");
	if (!showEditBoardModal) return null;
	const repos = editBoardForm.repositories || [];
	const updateRepoField = (idx, field, value) => {
		const updated = [...repos];
		updated[idx] = {
			...updated[idx],
			[field]: value
		};
		const updates = {
			...editBoardForm,
			repositories: updated
		};
		if (idx === 0) {
			if (field === "git_url") updates.git_url = value;
			if (field === "target_branch") updates.target_branch = value;
			if (field === "additional_reviewer_usernames") updates.additional_reviewer_usernames = value;
		}
		setEditBoardForm(updates);
	};
	const getRepoPrecommit = (alias) => {
		if (precommitStatuses && precommitStatuses[alias]) return precommitStatuses[alias];
		return precommitStatus;
	};
	const getRepoPrestart = (alias) => {
		if (prestartStatuses && prestartStatuses[alias]) return prestartStatuses[alias];
		return prestartStatus;
	};
	const getRepoOpenwiki = (alias) => {
		if (openwikiStatuses && openwikiStatuses[alias]) return openwikiStatuses[alias];
		return openwikiStatus;
	};
	const getRepoGhIssues = (alias) => {
		if (ghIssuesStatuses && ghIssuesStatuses[alias]) return ghIssuesStatuses[alias];
		return ghIssuesStatus;
	};
	return React.createElement(Modal, {
		isOpen: showEditBoardModal,
		onClose: () => setShowEditBoardModal(false),
		title: "Edit Project Board: " + editBoardForm.slug,
		bodyClassName: "p-0 flex flex-col flex-1 overflow-hidden"
	}, React.createElement("form", {
		onSubmit: handleUpdateBoardSubmit,
		className: "flex flex-col flex-1 overflow-hidden m-0"
	}, React.createElement("div", { className: "p-4 sm:p-6 space-y-5 overflow-y-auto zfk-scrollbar flex-1" }, React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Board Slug (Identifier)"), React.createElement("input", {
		className: "w-full bg-slate-950/60 border border-slate-800/60 rounded-lg px-3 py-2 text-xs text-slate-400 cursor-not-allowed opacity-60 outline-none font-mono",
		disabled: true,
		value: editBoardForm.slug
	})), React.createElement("div", { className: "space-y-3" }, React.createElement("div", { className: "flex flex-wrap items-center justify-between gap-1" }, React.createElement("label", { className: "block text-xs font-bold text-slate-200 tracking-wide uppercase" }, "📦 Linked Repositories (" + repos.length + ")"), React.createElement("span", { className: "text-[11px] text-slate-500" }, "Equal first-class configuration & automations")), React.createElement("div", { className: "space-y-3.5" }, repos.map((r, idx) => {
		const pStatus = getRepoPrecommit(r.repo_alias);
		const psStatus = getRepoPrestart(r.repo_alias);
		const wStatus = getRepoOpenwiki(r.repo_alias);
		const gStatus = getRepoGhIssues(r.repo_alias);
		const reviewersDisplay = Array.isArray(r.additional_reviewer_usernames) ? r.additional_reviewer_usernames.join(", ") : r.additional_reviewer_usernames || "";
		return React.createElement("div", {
			key: r.repo_alias || idx,
			className: "p-4 rounded-lg bg-slate-900/90 border border-slate-800 space-y-3.5"
		}, React.createElement("div", { className: "flex items-center justify-between gap-2 border-b border-slate-800/80 pb-2.5" }, React.createElement("div", { className: "flex items-center gap-2" }, React.createElement("span", { className: "font-mono font-bold text-sm text-indigo-300 bg-slate-800 px-2 py-0.5 rounded" }, r.repo_alias), React.createElement("span", { className: "text-[11px] text-slate-400 bg-slate-800/80 px-2 py-0.5 rounded font-mono" }, "branch: " + (r.target_branch || "main")), r.git_url && typeof r.is_cloned === "boolean" && React.createElement("span", {
			className: "text-[10px] font-semibold px-2 py-0.5 rounded border " + (r.is_cloned ? "bg-emerald-950/80 text-emerald-300 border-emerald-800/60" : "bg-rose-950/80 text-rose-300 border-rose-700/70"),
			title: r.is_cloned ? "Local clone present" + (r.local_path ? " at " + r.local_path : "") : "Repository is not cloned locally yet — tasks cannot be dispatched until cloned"
		}, r.is_cloned ? "Cloned ✓" : "Not Cloned ⚠️")), repos.length > 1 && React.createElement("button", {
			type: "button",
			className: "px-2 py-0.5 rounded text-xs font-medium text-rose-300 bg-rose-950/60 hover:bg-rose-900/60 border border-rose-800/60 transition-colors cursor-pointer",
			onClick: async () => {
				if (props.confirmAction ? await props.confirmAction({
					title: "Remove Repository",
					message: "Remove repository '" + r.repo_alias + "' from this board?",
					confirmLabel: "Remove Repo",
					variant: "danger"
				}) : true) handleDeleteBoardRepo(editBoardForm.slug, r.repo_alias);
			},
			title: "Remove repository from board"
		}, "✕ Remove Repo")), React.createElement("div", { className: "space-y-1" }, React.createElement("div", { className: "flex flex-wrap items-center justify-between gap-1" }, React.createElement("label", { className: "block text-[11px] font-semibold text-slate-300" }, "Remote Git URL"), React.createElement("button", {
			type: "button",
			disabled: isTestingClone || !r.git_url,
			onClick: () => handleTestClone(r.git_url, editBoardForm.slug, r.repo_alias),
			className: "text-[11px] font-medium text-indigo-400 hover:text-indigo-300 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer flex items-center gap-1 transition-colors"
		}, isTestingClone ? r.is_cloned === false ? "Cloning..." : "Testing..." : r.is_cloned === false ? "⬇️ Clone Now" : "🧪 Test Clone")), React.createElement("input", {
			className: "w-full bg-slate-950 border border-slate-800 rounded px-2.5 py-1.5 text-xs text-slate-200 placeholder-slate-500 font-mono outline-none focus:border-indigo-500",
			value: r.git_url || "",
			onChange: (e) => updateRepoField(idx, "git_url", e.target.value)
		})), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-2 gap-3" }, React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-[11px] font-semibold text-slate-400" }, "Target Branch / PR Base"), React.createElement("input", {
			className: "w-full bg-slate-950 border border-slate-800 rounded px-2.5 py-1 text-xs text-slate-200 font-mono placeholder-slate-500 outline-none focus:border-indigo-500",
			value: r.target_branch || "main",
			onChange: (e) => updateRepoField(idx, "target_branch", e.target.value)
		})), React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-[11px] font-semibold text-slate-400" }, "Additional Trusted Reviewers"), React.createElement("input", {
			className: "w-full bg-slate-950 border border-slate-800 rounded px-2.5 py-1 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500",
			placeholder: "alice, bob (GitHub usernames)",
			value: reviewersDisplay,
			onChange: (e) => updateRepoField(idx, "additional_reviewer_usernames", e.target.value.split(",").map((s) => s.trim()).filter(Boolean))
		}))), React.createElement("div", { className: "p-3 rounded-lg bg-slate-950/70 border border-slate-800/80 space-y-2.5" }, React.createElement("span", { className: "block text-[10px] font-bold text-slate-400 uppercase tracking-wider" }, "🛠️ Repository Automations & Verification"), React.createElement("div", { className: "flex items-center justify-between gap-2 text-xs" }, React.createElement("div", { className: "min-w-0 flex items-center gap-2" }, React.createElement("span", { className: "font-medium text-slate-300 text-xs shrink-0" }, "⚡ Precommit:"), React.createElement("span", { className: "px-2 py-0.5 rounded text-[10px] font-semibold " + (pStatus && pStatus.has_precommit ? "bg-emerald-950/80 text-emerald-300 border border-emerald-800/60" : pStatus && pStatus.pending_task_id ? "bg-sky-950/80 text-sky-300 border border-sky-800/60" : "bg-amber-950/80 text-amber-300 border border-amber-800/60") }, pStatus && pStatus.has_precommit ? "Configured ✓" : pStatus && pStatus.pending_task_id ? "Setup in Progress ⏳" : "Not Configured ⚠️")), React.createElement("button", {
			type: "button",
			disabled: isSettingUpPrecommit,
			onClick: () => handleTriggerPrecommitSetup(editBoardForm.slug, r.repo_alias),
			className: "px-2.5 py-1 rounded text-[11px] font-medium text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 border border-slate-700 transition-colors cursor-pointer disabled:opacity-50 shrink-0"
		}, isSettingUpPrecommit ? "Initiating..." : pStatus && pStatus.has_precommit ? "🔄 Regenerate" : "⚡ Setup Precommit")), React.createElement("div", { className: "flex items-center justify-between gap-2 text-xs" }, React.createElement("div", { className: "min-w-0 flex items-center gap-2" }, React.createElement("span", { className: "font-medium text-slate-300 text-xs shrink-0" }, "🚀 Pre-Start:"), React.createElement("span", { className: "px-2 py-0.5 rounded text-[10px] font-semibold " + (psStatus && psStatus.has_prestart ? "bg-emerald-950/80 text-emerald-300 border border-emerald-800/60" : psStatus && psStatus.pending_task_id ? "bg-sky-950/80 text-sky-300 border border-sky-800/60" : "bg-slate-900/90 text-slate-300 border border-slate-700/80") }, psStatus && psStatus.has_prestart ? "Configured ✓" : psStatus && psStatus.pending_task_id ? "Setup in Progress ⏳" : "Not Configured (Optional)")), React.createElement("button", {
			type: "button",
			disabled: isSettingUpPrestart,
			onClick: () => handleTriggerPrestartSetup(editBoardForm.slug, r.repo_alias),
			className: "px-2.5 py-1 rounded text-[11px] font-medium text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 border border-slate-700 transition-colors cursor-pointer disabled:opacity-50 shrink-0"
		}, isSettingUpPrestart ? "Initiating..." : psStatus && psStatus.has_prestart ? "🔄 Regenerate" : "🚀 Setup Prestart")), React.createElement("div", { className: "flex items-center justify-between gap-2 text-xs" }, React.createElement("div", { className: "min-w-0 flex items-center gap-2" }, React.createElement("span", { className: "font-medium text-slate-300 text-xs shrink-0" }, "📖 OpenWiki:"), React.createElement("span", { className: "px-2 py-0.5 rounded text-[10px] font-semibold " + (wStatus && wStatus.has_openwiki ? "bg-emerald-950/80 text-emerald-300 border border-emerald-800/60" : wStatus && wStatus.pending_task_id ? "bg-sky-950/80 text-sky-300 border border-sky-800/60" : "bg-amber-950/80 text-amber-300 border border-amber-800/60") }, wStatus && wStatus.has_openwiki ? "Generated ✓" : wStatus && wStatus.pending_task_id ? "Setup in Progress ⏳" : "Not Generated ⚠️")), React.createElement("button", {
			type: "button",
			disabled: isSettingUpOpenwiki,
			onClick: () => handleTriggerOpenwikiSetup(editBoardForm.slug, r.repo_alias),
			className: "px-2.5 py-1 rounded text-[11px] font-medium text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 border border-slate-700 transition-colors cursor-pointer disabled:opacity-50 shrink-0"
		}, isSettingUpOpenwiki ? "Initiating..." : wStatus && wStatus.has_openwiki ? "🔄 Regenerate" : "📖 Setup OpenWiki")), React.createElement("div", { className: "flex items-center justify-between gap-2 text-xs" }, React.createElement("div", { className: "min-w-0 flex items-center gap-2" }, React.createElement("span", { className: "font-medium text-slate-300 text-xs shrink-0" }, "🏷️ Issue Templates:"), React.createElement("span", { className: "px-2 py-0.5 rounded text-[10px] font-semibold " + (gStatus && gStatus.has_gh_issues ? "bg-emerald-950/80 text-emerald-300 border border-emerald-800/60" : gStatus && gStatus.pending_task_id ? "bg-purple-950/80 text-purple-300 border border-purple-800/60" : "bg-amber-950/80 text-amber-300 border border-amber-800/60") }, gStatus && gStatus.has_gh_issues ? "Configured ✓" : gStatus && gStatus.pending_task_id ? "Setup in Progress ⏳" : "Not Configured ⚠️")), React.createElement("button", {
			type: "button",
			disabled: isSettingUpGhIssues,
			onClick: () => handleTriggerGhIssuesSetup(editBoardForm.slug, r.repo_alias),
			className: "px-2.5 py-1 rounded text-[11px] font-medium text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 border border-slate-700 transition-colors cursor-pointer disabled:opacity-50 shrink-0"
		}, isSettingUpGhIssues ? "Initiating..." : gStatus && gStatus.has_gh_issues ? "🔄 Regenerate" : "🏷️ Setup Issues"))));
	})), cloneTestResult && React.createElement("div", { className: `text-[11px] px-2.5 py-1.5 rounded border flex items-start gap-1.5 ${cloneTestResult.ok ? "bg-emerald-950/40 border-emerald-800/60 text-emerald-300" : "bg-rose-950/40 border-rose-800/60 text-rose-300"}` }, React.createElement("span", { className: "shrink-0 font-bold" }, cloneTestResult.ok ? "✓" : "✕"), React.createElement("span", { className: "break-all" }, cloneTestResult.message)), React.createElement("div", { className: "p-3.5 rounded-lg bg-slate-950/70 border border-slate-800/90 space-y-3" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "+ Add Repository to Board"), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-4 gap-2" }, React.createElement("input", {
		className: "bg-slate-900 border border-slate-800 rounded px-2.5 py-1.5 text-xs text-slate-200 placeholder-slate-500 font-mono outline-none focus:border-indigo-500",
		placeholder: "Alias (e.g. auth-svc)",
		value: newRepoAlias,
		onChange: (e) => setNewRepoAlias(e.target.value)
	}), React.createElement("input", {
		className: "bg-slate-900 border border-slate-800 rounded px-2.5 py-1.5 text-xs text-slate-200 placeholder-slate-500 font-mono outline-none focus:border-indigo-500 sm:col-span-2",
		placeholder: "Git URL (remote or local path)",
		value: newRepoUrl,
		onChange: (e) => {
			setNewRepoUrl(e.target.value);
			if (!newRepoAlias && e.target.value) {
				const slug = computeGitSlug(e.target.value);
				if (slug) setNewRepoAlias(slug);
			}
		}
	}), React.createElement("input", {
		className: "bg-slate-900 border border-slate-800 rounded px-2.5 py-1.5 text-xs text-slate-200 placeholder-slate-500 font-mono outline-none focus:border-indigo-500",
		placeholder: "Branch (main)",
		value: newRepoBranch,
		onChange: (e) => setNewRepoBranch(e.target.value)
	})), React.createElement("div", { className: "flex items-center justify-between gap-2" }, React.createElement("input", {
		className: "bg-slate-900 border border-slate-800 rounded px-2.5 py-1.5 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500 flex-1",
		placeholder: "Additional Reviewers (e.g. alice, bob; optional)",
		value: newRepoReviewers,
		onChange: (e) => setNewRepoReviewers(e.target.value)
	}), React.createElement("button", {
		type: "button",
		disabled: !newRepoUrl || !newRepoAlias,
		className: "px-3 py-1.5 rounded-md text-xs font-medium text-indigo-300 bg-indigo-950/70 hover:bg-indigo-900 border border-indigo-500/40 transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed shrink-0",
		onClick: async () => {
			if (!newRepoUrl || !newRepoAlias) return;
			await handleAddBoardRepo(editBoardForm.slug, {
				repo_alias: newRepoAlias.trim(),
				git_url: newRepoUrl.trim(),
				target_branch: newRepoBranch.trim() || "main",
				additional_reviewer_usernames: newRepoReviewers.split(",").map((x) => x.trim()).filter(Boolean)
			});
			setNewRepoAlias("");
			setNewRepoUrl("");
			setNewRepoBranch("main");
			setNewRepoReviewers("");
		}
	}, "+ Add Repository")))), React.createElement("div", { className: "space-y-1.5 pt-2 border-t border-slate-800/80" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-300 tracking-wide" }, "🌐 System Architecture Notes (architecture)"), React.createElement("textarea", {
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors font-mono min-h-[90px] resize-y leading-relaxed",
		placeholder: "# System Architecture & Contracts\n- common-lib: Shared protobuf & business models\n- api-gateway: Reverse proxy routing to order-service\n- order-service: Core transaction handling",
		value: editBoardForm.architecture || "",
		onChange: (e) => setEditBoardForm({
			...editBoardForm,
			architecture: e.target.value
		})
	}), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "High-level architecture contracts and service topology injected into agent prompts.")), React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Product Goals & Scope (description)"), React.createElement("textarea", {
		rows: 3,
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors resize-y leading-relaxed",
		placeholder: "Target users, core product goals, and near-term priorities for this board",
		value: editBoardForm.description || "",
		onChange: (e) => setEditBoardForm({
			...editBoardForm,
			description: e.target.value
		})
	}), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Scheduled PO Ideation uses this field as its primary product goals when proposing new features.")), React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Max Concurrent Running (Default: 1)"), React.createElement("input", {
		type: "number",
		min: 1,
		step: 1,
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors",
		placeholder: "Max tasks running in parallel on this board (minimum 1)",
		value: editBoardForm.max_concurrent_running ?? 1,
		onChange: (e) => setEditBoardForm({
			...editBoardForm,
			max_concurrent_running: e.target.value
		})
	}), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Caps how many of this board's tasks the dispatcher can run at once.")), React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-400 tracking-wide" }, "Quality Mode"), React.createElement("select", {
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors cursor-pointer",
		value: editBoardForm.quality_mode === "thorough" ? "thorough" : "default",
		onChange: (e) => setEditBoardForm({
			...editBoardForm,
			quality_mode: e.target.value
		})
	}, React.createElement("option", { value: "default" }, "Default (profile reasoning, 2 review rounds)"), React.createElement("option", { value: "thorough" }, "Thorough (reasoning floor high, 3 review rounds)")), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Thorough bumps below-high reasoning to high (respecting none and preserving high/xhigh/max/ultra) and allows 3 PR review rounds. Turn limits are configured globally in Settings.")), React.createElement("div", { className: "pt-2 border-t border-slate-800/60 flex flex-col gap-1.5" }, React.createElement("div", { className: "flex flex-wrap items-center justify-between gap-1" }, React.createElement("div", null, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "▶️ Board Enabled"), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Uncheck to pause all autonomous dispatch, scanners, PO ideation, and OpenWiki sync for this board.")), React.createElement("input", {
		type: "checkbox",
		className: "h-4 w-4 rounded border-slate-700 bg-slate-950 text-indigo-600 focus:ring-indigo-500 cursor-pointer",
		checked: Boolean(editBoardForm.enabled !== false),
		onChange: (e) => setEditBoardForm({
			...editBoardForm,
			enabled: e.target.checked
		})
	})), editBoardForm.enabled === false && React.createElement("div", { className: "p-2 rounded bg-amber-500/10 border border-amber-500/30 text-amber-300 text-[11px] leading-relaxed" }, "⏸ Pausing this board immediately stops any running workers and background scans, and hides its tasks from the All Boards view. Tasks, memories, and settings remain preserved.")), React.createElement("div", { className: "pt-1 flex items-center justify-between" }, React.createElement("div", null, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "🧠 Auto-Record Memory"), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Capture gotchas & conventions automatically from reviewer feedback.")), React.createElement("input", {
		type: "checkbox",
		className: "h-4 w-4 rounded border-slate-700 bg-slate-950 text-indigo-600 focus:ring-indigo-500 cursor-pointer",
		checked: Boolean(editBoardForm.auto_record_memory !== false),
		onChange: (e) => setEditBoardForm({
			...editBoardForm,
			auto_record_memory: e.target.checked
		})
	})), React.createElement("div", { className: "pt-2 border-t border-slate-800/60 flex flex-col gap-1.5" }, React.createElement("div", { className: "flex flex-wrap items-center justify-between gap-1" }, React.createElement("div", null, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "⚡ Auto-Merge Approved PRs"), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Automatically merge PRs when zf-reviewer approves without human sign-off.")), React.createElement("input", {
		type: "checkbox",
		className: "h-4 w-4 rounded border-slate-700 bg-slate-950 text-indigo-600 focus:ring-indigo-500 cursor-pointer",
		checked: Boolean(editBoardForm.automerge),
		onChange: (e) => setEditBoardForm({
			...editBoardForm,
			automerge: e.target.checked
		})
	})), Boolean(editBoardForm.automerge) && React.createElement("div", { className: "p-2 rounded bg-amber-500/10 border border-amber-500/30 text-amber-300 text-[11px] leading-relaxed" }, "⚠️ Warning: Auto-merge directly merges to target branch once approved. Ensure repository has comprehensive automated tests in .zerofactory/precommit.sh.")), React.createElement("div", { className: "pt-2 border-t border-slate-800/60 flex flex-col gap-1.5" }, React.createElement("div", { className: "flex flex-wrap items-center justify-between gap-1" }, React.createElement("div", null, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "🔇 Skip CI on Autonomous Commits ([skip ci])"), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Append [skip ci] to builder commits, branch-sync merges, and squash auto-merges to avoid GitHub Actions spam.")), React.createElement("input", {
		type: "checkbox",
		className: "h-4 w-4 rounded border-slate-700 bg-slate-950 text-indigo-600 focus:ring-indigo-500 cursor-pointer",
		checked: Boolean(editBoardForm.skip_ci_commits),
		onChange: (e) => setEditBoardForm({
			...editBoardForm,
			skip_ci_commits: e.target.checked
		})
	})), Boolean(editBoardForm.skip_ci_commits) && React.createElement("div", { className: "p-2 rounded bg-amber-500/10 border border-amber-500/30 text-amber-300 text-[11px] leading-relaxed" }, "ℹ️ Tip: Pair with a nightly scheduled CI workflow so clean-runner checks still run periodically. Avoid if branch protection requires status checks on every PR.")), React.createElement("div", { className: "pt-2 border-t border-slate-800/60 flex flex-col gap-1.5" }, React.createElement("div", { className: "flex flex-wrap items-center justify-between gap-1" }, React.createElement("div", null, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "⚡ Auto EGM (Draft & Audit New Tasks)"), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Route new non-external Triage tasks straight into 2-session spec drafting + Goldfish audit.")), React.createElement("input", {
		type: "checkbox",
		className: "h-4 w-4 rounded border-slate-700 bg-slate-950 text-indigo-600 focus:ring-indigo-500 cursor-pointer",
		checked: Boolean(editBoardForm.auto_egm_enabled),
		onChange: (e) => setEditBoardForm({
			...editBoardForm,
			auto_egm_enabled: e.target.checked
		})
	})), Boolean(editBoardForm.auto_egm_enabled) && React.createElement("div", { className: "p-2 rounded bg-amber-500/10 border border-amber-500/30 text-amber-300 text-[11px] leading-relaxed" }, "⚠️ Auto EGM runs 2 sessions (Elephant draft + Goldfish audit, pinned to default quality, max 2 concurrent EGM tasks per board) and always parks in Human: spec_approval. Legacy parked cards and synced GitHub issues are never auto-dispatched.")), onOpenCronModal && React.createElement("div", { className: "pt-2 border-t border-slate-800/60 flex flex-wrap items-center justify-between gap-2" }, React.createElement("div", null, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "💡 Scheduled PO Ideation"), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Enable opt-in big-feature proposals and adjust cadence (6–168h) in Cron Automation.")), React.createElement("button", {
		type: "button",
		onClick: () => onOpenCronModal("po_ideation", editBoardForm.slug || ""),
		className: "px-3 py-1.5 rounded-lg text-xs font-semibold text-fuchsia-300 hover:text-white bg-fuchsia-950/60 hover:bg-fuchsia-900/70 border border-fuchsia-800/60 transition-colors cursor-pointer shrink-0"
	}, "⏰ Manage in Cron Jobs →"))), React.createElement("div", { className: "flex flex-wrap items-center justify-end gap-2 sm:gap-2.5 px-4 sm:px-6 py-3 sm:py-3.5 border-t border-slate-800 bg-slate-900/50 shrink-0" }, React.createElement("button", {
		type: "button",
		className: "mr-auto px-3.5 py-1.5 rounded-lg text-xs font-medium text-rose-400 hover:text-rose-300 bg-rose-500/10 hover:bg-rose-500/20 border border-rose-500/30 transition-colors cursor-pointer",
		onClick: handleDeleteBoard,
		title: "Delete this board and its scheduled scanner job"
	}, "🗑️ Remove Board"), React.createElement("button", {
		type: "button",
		className: "px-3.5 py-1.5 rounded-lg text-xs font-medium text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 border border-slate-700 transition-colors cursor-pointer",
		onClick: () => setShowEditBoardModal(false)
	}, "Cancel"), React.createElement("button", {
		type: "submit",
		className: "px-4 py-1.5 rounded-lg text-xs font-medium text-white bg-indigo-600 hover:bg-indigo-500 transition-colors cursor-pointer shadow-xs shadow-indigo-600/30"
	}, "Save Changes"))));
}
//#endregion
//#region dashboard/src/views/SettingsView.jsx
function ToggleSwitch({ checked, onChange, ariaLabel }) {
	return React.createElement("button", {
		type: "button",
		role: "switch",
		"aria-checked": Boolean(checked),
		"aria-label": ariaLabel,
		onClick: () => onChange(!checked),
		className: "relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none focus:ring-2 focus:ring-indigo-500/60 " + (checked ? "bg-indigo-600" : "bg-slate-700")
	}, React.createElement("span", { className: "pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow-md ring-0 transition duration-200 ease-in-out " + (checked ? "translate-x-4" : "translate-x-0") }));
}
function SettingsView(props) {
	const { settingsForm, setSettingsForm, hasUnsavedSettings = false, handleSaveSettings, handleResetSettings, isSavingSettings = false, isSyncingProfiles = false, handleSyncProfiles, syncProfilesResult, syncForce = false, setSyncForce } = props;
	const limitFields = [
		{
			key: "max_active_tasks",
			label: "Max Active Tasks (WIP Limit)",
			min: 1,
			step: 1,
			fallback: 10,
			help: "Caps total tasks allowed in 'running' across all boards combined. Controls how many git worktrees are prepared from 'todo' to prevent queue and disk flooding. Default: 10."
		},
		{
			key: "max_concurrent_llm_workers",
			label: "Global Max Concurrent LLM Workers",
			min: 1,
			step: 1,
			fallback: 10,
			help: "Caps task workers and improvement scans combined across all boards; per-board limits and task WIP still apply. Default: 10."
		},
		{
			key: "max_turns",
			label: "Global Max Turns (All Agents & Cron Jobs)",
			min: 1,
			step: 1,
			fallback: 100,
			help: "Single centralized turn cap passed via --max-turns to every spawned task worker, improvement scanner, and PO ideation run. Default: 100."
		},
		{
			key: "done_archive_days",
			label: "Archive Done Tasks (Days)",
			min: 0,
			step: 1,
			fallback: 7,
			help: "Collapses Done tasks older than N days into an expandable archive without deleting tasks, comments, or PR history. Default: 7 (0 disables)."
		},
		{
			key: "task_timeout_seconds",
			label: "Task Timeout (Seconds)",
			min: 60,
			step: 60,
			fallback: 3600,
			help: "Max wall-clock runtime across all agent workers, sessions, and LLM cron jobs (idle scanner, PO ideation, custom LLM crons) before reaping. Default: 3600 (1 hour)."
		},
		{
			key: "inactivity_timeout_seconds",
			label: "Inactivity Timeout (Seconds)",
			min: 60,
			step: 60,
			fallback: 900,
			help: "Max idle time with no log output or session update across all agent workers, sessions, and LLM cron jobs before reaping. Default: 900 (15 minutes)."
		},
		{
			key: "precommit_timeout_seconds",
			label: "Precommit Timeout (Seconds)",
			min: 30,
			step: 30,
			fallback: 300,
			help: "Max execution time for deterministic .zerofactory/precommit.sh gate runs before timing out (overridable via ZEROFACTORY_PRECOMMIT_TIMEOUT_SECONDS). Default: 300 (5 minutes)."
		}
	];
	const automationToggles = [
		{
			key: "auto_record_memory",
			icon: "🧠",
			label: "Auto-Record Repository Memory",
			checked: Boolean(settingsForm.auto_record_memory !== false),
			desc: "Automatically extract and persist gotchas, conventions, and rules when tasks complete or receive review feedback."
		},
		{
			key: "auto_start_dispatcher",
			icon: "🚀",
			label: "Auto-Start Dispatcher on Load",
			checked: Boolean(settingsForm.auto_start_dispatcher),
			desc: "Automatically start the background dispatcher polling loop when Hermes loads the Zero Factory plugin."
		},
		{
			key: "auto_create_github_issues",
			icon: "🐙",
			label: "Auto-Create GitHub Issues (Defects & Feature Requests)",
			checked: Boolean(settingsForm.auto_create_github_issues),
			desc: "Automatically publish sanitized bug reports (on platform defects) and feature requests (from AI Session Analytics platform findings) to hotcode-dev/zerofactory."
		}
	];
	const renderActionButtons = () => React.createElement("div", { className: "flex items-center gap-2 shrink-0 flex-wrap justify-end" }, hasUnsavedSettings && React.createElement("span", { className: "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-amber-950/70 text-amber-300 border border-amber-700/60" }, React.createElement("span", { className: "w-1.5 h-1.5 rounded-full bg-amber-400" }), "Unsaved changes"), React.createElement("button", {
		type: "button",
		disabled: !hasUnsavedSettings || isSavingSettings,
		onClick: handleResetSettings,
		className: "px-3 py-1.5 rounded-lg text-xs font-semibold text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 border border-slate-700 transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
	}, "Reset"), React.createElement("button", {
		type: "submit",
		disabled: !hasUnsavedSettings || isSavingSettings,
		className: "px-4 py-1.5 rounded-lg text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-500 transition-colors cursor-pointer shadow-xs shadow-indigo-600/30 disabled:opacity-40 disabled:cursor-not-allowed"
	}, isSavingSettings ? "Saving..." : "Save Changes"));
	return React.createElement("form", {
		onSubmit: handleSaveSettings,
		className: "max-w-5xl mx-auto space-y-5 pb-12"
	}, React.createElement("div", { className: "bg-slate-900/90 border border-slate-800 rounded-2xl px-4 sm:px-6 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 shadow-lg" }, React.createElement("div", { className: "flex items-center gap-3 min-w-0" }, React.createElement("div", { className: "w-9 h-9 rounded-xl bg-gradient-to-br from-indigo-500 to-indigo-700 flex items-center justify-center text-white text-base shadow-md shrink-0" }, "⚙️"), React.createElement("div", { className: "min-w-0" }, React.createElement("h2", { className: "text-sm sm:text-base font-bold text-white tracking-tight m-0" }, "Zero Factory Global Settings"), React.createElement("p", { className: "text-[11px] sm:text-xs text-slate-400 m-0 mt-0.5" }, "System-wide orchestration limits, automation defaults, profile sync, and observability"))), renderActionButtons()), React.createElement("section", { className: "bg-slate-900/75 border border-slate-800 rounded-2xl overflow-hidden shadow-lg" }, React.createElement("div", { className: "px-4 sm:px-6 py-3.5 border-b border-slate-800 bg-slate-900/60" }, React.createElement("h3", { className: "text-xs sm:text-sm font-bold text-white m-0 flex items-center gap-2" }, React.createElement("span", null, "⚡"), "Orchestration Limits & Timeouts"), React.createElement("p", { className: "text-[11px] text-slate-400 m-0 mt-0.5" }, "Concurrency caps, turn budgets, reaper watchdogs, and archive retention applied across all boards.")), React.createElement("div", { className: "p-4 sm:p-6 grid grid-cols-1 md:grid-cols-2 gap-4 sm:gap-5" }, limitFields.map((field) => React.createElement("div", {
		key: field.key,
		className: "space-y-1.5 bg-slate-950/50 border border-slate-800/80 rounded-xl p-3.5"
	}, React.createElement("label", {
		htmlFor: "zf-setting-" + field.key,
		className: "block text-xs font-semibold text-slate-200 tracking-wide"
	}, field.label), React.createElement("input", {
		id: "zf-setting-" + field.key,
		type: "number",
		min: field.min,
		step: field.step,
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-100 placeholder-slate-500 outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 transition-colors",
		value: settingsForm[field.key] ?? field.fallback,
		onChange: (e) => setSettingsForm({
			...settingsForm,
			[field.key]: e.target.value
		})
	}), React.createElement("p", { className: "text-[11px] text-slate-400 m-0 leading-relaxed" }, field.help))))), React.createElement("section", { className: "bg-slate-900/75 border border-slate-800 rounded-2xl overflow-hidden shadow-lg" }, React.createElement("div", { className: "px-4 sm:px-6 py-3.5 border-b border-slate-800 bg-slate-900/60" }, React.createElement("h3", { className: "text-xs sm:text-sm font-bold text-white m-0 flex items-center gap-2" }, React.createElement("span", null, "🎛️"), "Automation & Defaults"), React.createElement("p", { className: "text-[11px] text-slate-400 m-0 mt-0.5" }, "System-wide toggles for memory extraction, dispatcher autostart, and defect reporting.")), React.createElement("div", { className: "divide-y divide-slate-800/80" }, automationToggles.map((item) => React.createElement("div", {
		key: item.key,
		className: "px-4 sm:px-6 py-4 flex items-center justify-between gap-4"
	}, React.createElement("div", { className: "min-w-0" }, React.createElement("div", { className: "flex items-center gap-1.5" }, React.createElement("span", { className: "text-sm" }, item.icon), React.createElement("span", { className: "text-xs font-semibold text-slate-200 tracking-wide" }, item.label)), React.createElement("p", { className: "text-[11px] text-slate-400 m-0 leading-relaxed mt-0.5" }, item.desc)), React.createElement(ToggleSwitch, {
		checked: item.checked,
		ariaLabel: item.label,
		onChange: (nextVal) => setSettingsForm({
			...settingsForm,
			[item.key]: nextVal
		})
	}))))), React.createElement("section", { className: "bg-slate-900/75 border border-slate-800 rounded-2xl overflow-hidden shadow-lg" }, React.createElement("div", { className: "px-4 sm:px-6 py-3.5 border-b border-slate-800 bg-slate-900/60 flex flex-col sm:flex-row sm:items-center justify-between gap-3" }, React.createElement("div", null, React.createElement("h3", { className: "text-xs sm:text-sm font-bold text-white m-0 flex items-center gap-2" }, React.createElement("span", null, "🤖"), "Agent Profiles & Skills"), React.createElement("p", { className: "text-[11px] text-slate-400 m-0 mt-0.5" }, "Synchronize SOUL.md prompts, skills, and non-secret root model/providers/reasoning settings across zf-orchestrator, zf-goldfish, zf-builder, and zf-reviewer.")), React.createElement("button", {
		type: "button",
		disabled: isSyncingProfiles,
		onClick: handleSyncProfiles,
		className: "px-3.5 py-1.5 rounded-lg bg-indigo-600/90 hover:bg-indigo-600 text-white font-semibold text-xs border border-indigo-500/30 inline-flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50 shrink-0 self-start sm:self-auto shadow-xs shadow-indigo-600/20"
	}, isSyncingProfiles ? React.createElement("span", { className: "zfk-spinning text-xs inline-block" }, "⏳") : React.createElement("span", { className: "text-xs" }, "🔄"), isSyncingProfiles ? "Syncing..." : "Sync Profiles")), React.createElement("div", { className: "p-4 sm:p-6 space-y-3" }, React.createElement("p", { className: "text-[11px] text-slate-400 m-0 leading-relaxed" }, "Updates isolated profile templates under ~/.hermes/profiles/ while preserving profile plugins, MCP servers, toolsets, and .env secrets."), React.createElement("div", { className: "flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-[11px] text-slate-300" }, React.createElement("label", { className: "inline-flex items-center gap-2 cursor-pointer hover:text-white transition-colors" }, React.createElement("input", {
		type: "checkbox",
		className: "h-3.5 w-3.5 rounded border-slate-700 bg-slate-950 text-indigo-600 focus:ring-indigo-500 cursor-pointer",
		checked: Boolean(syncForce),
		onChange: (e) => setSyncForce(e.target.checked)
	}), React.createElement("span", null, "Force overwrite config.yaml with defaults")), React.createElement("span", { className: "text-[10px] text-slate-400 font-mono bg-slate-950 border border-slate-800 px-2.5 py-1 rounded-md self-start sm:self-auto" }, "hermes zerofactory sync-profiles")), syncProfilesResult && React.createElement("div", { className: "text-[11px] px-3 py-2 rounded-lg border " + (syncProfilesResult.ok ? "bg-emerald-950/40 border-emerald-800/60 text-emerald-300" : "bg-rose-950/40 border-rose-800/60 text-rose-300") }, (syncProfilesResult.ok ? "✓ " : "✕ ") + syncProfilesResult.message))), React.createElement("div", { className: "bg-slate-900/80 border border-slate-800 rounded-2xl px-4 sm:px-6 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3" }, React.createElement("p", { className: "text-[11px] text-slate-400 m-0" }, hasUnsavedSettings ? "You have unsaved changes. Click Save Changes to apply them across the dispatcher and agent profiles." : "All global settings are saved and active."), renderActionButtons()));
}
//#endregion
//#region dashboard/src/views/CronView.jsx
function CronView(props) {
	const { cronJobs = [], boards = [], cronSchedulerEnabled = true, loadingCron = false, cronFilterTab = "all", setCronFilterTab = () => {}, cronSearchQuery = "", setCronSearchQuery = () => {}, runningCronId, handleTriggerCron, handleRunCronJob = handleTriggerCron || (() => {}), editingCronId, setEditingCronId = () => {}, cronEditForms = {}, setCronEditForms = () => {}, handleSaveCronEdit, handleSaveCronJob = handleSaveCronEdit || (() => {}), handleToggleCron, handleToggleCronJob = handleToggleCron || (() => {}), handleToggleScheduler, handleToggleCronScheduler = handleToggleScheduler || (() => {}), handleResetCronJob = () => {}, handleCreateCustomCron = null, handleDeleteCustomCron = null, handleLoadCronRuns = null, onOpenGuide = null, loadCronJobs = () => {}, cronSummary = null, setCronSummary = () => {}, isSummarizingCron = false, handleSummarizeCron = () => {} } = props;
	const DEFAULT_CREATE_FORM = {
		name: "",
		id: "",
		description: "",
		board_slug: "",
		kind: "both",
		schedule_kind: "interval",
		interval_minutes: 60,
		cron_expr: "0 9 * * *",
		script: "",
		prompt: "",
		profile: "zf-orchestrator",
		workdir: "",
		script_timeout_seconds: 120,
		max_turns: "",
		enabled: true
	};
	const [showCreateModal, setShowCreateModal] = React.useState(false);
	const [createForm, setCreateForm] = React.useState(DEFAULT_CREATE_FORM);
	const [creatingCron, setCreatingCron] = React.useState(false);
	const [createError, setCreateError] = React.useState("");
	const [logsOpenJobId, setLogsOpenJobId] = React.useState(null);
	const [logsLoading, setLogsLoading] = React.useState(false);
	const [logsDataByJob, setLogsDataByJob] = React.useState({});
	const openCreateModal = () => {
		setCreateForm({ ...DEFAULT_CREATE_FORM });
		setCreateError("");
		setShowCreateModal(true);
	};
	const submitCreateCustomCron = async (e) => {
		if (e && e.preventDefault) e.preventDefault();
		if (!handleCreateCustomCron) return;
		const name = (createForm.name || "").trim();
		if (!name) {
			setCreateError("Name is required.");
			return;
		}
		if ((createForm.kind === "script" || createForm.kind === "both") && !(createForm.script || "").trim()) {
			setCreateError("Script command is required for Script and Script-Gated LLM modes.");
			return;
		}
		if ((createForm.kind === "llm" || createForm.kind === "both") && !(createForm.prompt || "").trim()) {
			setCreateError("LLM prompt is required for LLM and Script-Gated LLM modes.");
			return;
		}
		if (createForm.schedule_kind === "cron" && !(createForm.cron_expr || "").trim()) {
			setCreateError("5-field cron expression is required.");
			return;
		}
		setCreatingCron(true);
		setCreateError("");
		try {
			const payload = {
				id: (createForm.id || "").trim() || null,
				name,
				description: (createForm.description || "").trim(),
				board_slug: (createForm.board_slug || "").trim() || null,
				kind: createForm.kind,
				schedule_kind: createForm.schedule_kind,
				interval_minutes: createForm.schedule_kind === "interval" ? Math.max(1, parseInt(createForm.interval_minutes, 10) || 60) : null,
				cron_expr: createForm.schedule_kind === "cron" ? (createForm.cron_expr || "").trim() : null,
				script: createForm.script || "",
				prompt: createForm.prompt || "",
				profile: createForm.profile || "zf-orchestrator",
				workdir: (createForm.workdir || "").trim(),
				script_timeout_seconds: Math.max(5, Math.min(1800, parseInt(createForm.script_timeout_seconds, 10) || 120)),
				max_turns: createForm.max_turns !== "" && createForm.max_turns !== null ? parseInt(createForm.max_turns, 10) : null,
				enabled: Boolean(createForm.enabled),
				created_by: "user"
			};
			const res = await handleCreateCustomCron(payload);
			if (res && res.ok) {
				setShowCreateModal(false);
				setCreateForm({ ...DEFAULT_CREATE_FORM });
			} else setCreateError(res && res.error || "Failed to create custom cron.");
		} finally {
			setCreatingCron(false);
		}
	};
	const toggleLogsDrawer = async (jobId) => {
		if (logsOpenJobId === jobId) {
			setLogsOpenJobId(null);
			return;
		}
		setLogsOpenJobId(jobId);
		if (!handleLoadCronRuns) return;
		setLogsLoading(true);
		try {
			const data = await handleLoadCronRuns(jobId);
			setLogsDataByJob((prev) => ({
				...prev,
				[jobId]: data
			}));
		} finally {
			setLogsLoading(false);
		}
	};
	const refreshLogsDrawer = async (jobId) => {
		if (!handleLoadCronRuns) return;
		setLogsLoading(true);
		try {
			const data = await handleLoadCronRuns(jobId);
			setLogsDataByJob((prev) => ({
				...prev,
				[jobId]: data
			}));
		} finally {
			setLogsLoading(false);
		}
	};
	const getJobCategory = (job) => {
		if (job && job.category) return job.category;
		const jid = job && job.id || "";
		if (job && job.is_custom || jid.startsWith("custom-")) return "custom";
		if (jid.startsWith("zero-factory-po-ideation-")) return "po_ideation";
		if (jid.startsWith("zero-factory-improvement-scanner-")) return "scanner";
		if (jid.startsWith("zero-factory-openwiki-update-")) return "openwiki";
		if (jid.startsWith("zero-factory-memory-reflect-")) return "memory";
		if (jid.startsWith("zero-factory-session-analytics-")) return "session_analytics";
		return "core";
	};
	const getCustomKindLabel = (kind) => {
		if (kind === "both") return "Script + LLM";
		if (kind === "llm") return "LLM";
		return "Script";
	};
	const categoryToTab = (cat) => cat === "scanner" ? "scanners" : cat;
	const getBoardSlug = (job, cat) => job && job.board_slug || (cat === "scanner" ? job.id.replace("zero-factory-improvement-scanner-", "") : cat === "po_ideation" ? job.id.replace("zero-factory-po-ideation-", "") : cat === "openwiki" ? job.id.replace("zero-factory-openwiki-update-", "") : cat === "memory" ? job.id.replace("zero-factory-memory-reflect-", "") : cat === "session_analytics" ? job.id.replace("zero-factory-session-analytics-", "") : null);
	const formatLocalTimestamp = (val) => {
		if (!val) return null;
		const d = typeof val === "number" ? new Date(val > 0xe8d4a51000 ? val : val * 1e3) : new Date(val);
		if (Number.isNaN(d.getTime())) return null;
		const pad = (n) => String(n).padStart(2, "0");
		return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
	};
	const getStatusPill = (job, cat) => {
		const poStatusMap = {
			filed: {
				label: "💡 Filed",
				cls: "bg-emerald-950/60 text-emerald-300 border-emerald-800/60"
			},
			no_proposal: {
				label: "✓ No Proposal",
				cls: "bg-sky-950/60 text-sky-300 border-sky-800/60"
			},
			timed_out: {
				label: "⏱ Timed Out",
				cls: "bg-rose-950/60 text-rose-300 border-rose-800/60"
			},
			failed: {
				label: "✕ Failed",
				cls: "bg-rose-950/60 text-rose-300 border-rose-800/60"
			}
		};
		const scannerStatusMap = {
			filed: {
				label: "✓ Filed",
				cls: "bg-emerald-950/60 text-emerald-300 border-emerald-800/60"
			},
			no_finding: {
				label: "✓ No Finding",
				cls: "bg-sky-950/60 text-sky-300 border-sky-800/60"
			},
			timed_out: {
				label: "⏱ Timed Out",
				cls: "bg-rose-950/60 text-rose-300 border-rose-800/60"
			},
			failed: {
				label: "✕ Failed",
				cls: "bg-rose-950/60 text-rose-300 border-rose-800/60"
			}
		};
		const openwikiStatusMap = {
			synced: {
				label: "✓ Synced",
				cls: "bg-emerald-950/60 text-emerald-300 border-emerald-800/60"
			},
			queued: {
				label: "📋 Queued",
				cls: "bg-sky-950/60 text-sky-300 border-sky-800/60"
			},
			running: {
				label: "⚡ Running",
				cls: "bg-indigo-950/60 text-indigo-300 border-indigo-800/60"
			},
			failed: {
				label: "✕ Blocked",
				cls: "bg-rose-950/60 text-rose-300 border-rose-800/60"
			}
		};
		const analyticsStatusMap = {
			ok: {
				label: "✓ Analyzed",
				cls: "bg-emerald-950/60 text-emerald-300 border-emerald-800/60"
			},
			queued: {
				label: "📋 Queued",
				cls: "bg-sky-950/60 text-sky-300 border-sky-800/60"
			},
			running: {
				label: "⚡ Analyzing",
				cls: "bg-indigo-950/60 text-indigo-300 border-indigo-800/60"
			},
			failed: {
				label: "✕ Failed",
				cls: "bg-rose-950/60 text-rose-300 border-rose-800/60"
			}
		};
		if (!job.enabled) return {
			label: "⏸ Paused",
			cls: "bg-amber-950/60 text-amber-300 border-amber-800/60"
		};
		if (job.last_status === "running") return {
			label: "⚡ Running",
			cls: "bg-indigo-950/60 text-indigo-300 border-indigo-800/60"
		};
		if (cat === "po_ideation" && poStatusMap[job.last_status]) return poStatusMap[job.last_status];
		if (cat === "scanner" && scannerStatusMap[job.last_status]) return scannerStatusMap[job.last_status];
		if (cat === "openwiki" && openwikiStatusMap[job.last_status]) return openwikiStatusMap[job.last_status];
		if (cat === "session_analytics" && analyticsStatusMap[job.last_status]) return analyticsStatusMap[job.last_status];
		if (job.last_status === "ok") return {
			label: "✓ OK",
			cls: "bg-emerald-950/60 text-emerald-300 border-emerald-800/60"
		};
		if (job.last_status === "skipped") return {
			label: "⏭ Skipped",
			cls: "bg-sky-950/60 text-sky-300 border-sky-800/60"
		};
		if (job.last_status === "timed_out") return {
			label: "⏱ Timed Out",
			cls: "bg-rose-950/60 text-rose-300 border-rose-800/60"
		};
		if (job.last_status === "error" || job.last_status === "failed") return {
			label: "✕ Failed",
			cls: "bg-rose-950/60 text-rose-300 border-rose-800/60"
		};
		return {
			label: "⏳ Scheduled",
			cls: "bg-slate-950 text-slate-300 border-slate-800"
		};
	};
	const watchdogJob = (cronJobs || []).find((j) => j.id === "zero-factory-task-queue-check");
	const watchdogLastMs = watchdogJob && watchdogJob.last_run_at ? typeof watchdogJob.last_run_at === "number" ? watchdogJob.last_run_at > 0xe8d4a51000 ? watchdogJob.last_run_at : watchdogJob.last_run_at * 1e3 : new Date(watchdogJob.last_run_at).getTime() : 0;
	const isWatchdogStale = Boolean(!loadingCron && cronSchedulerEnabled && watchdogJob && watchdogJob.enabled && (!watchdogLastMs || Number.isNaN(watchdogLastMs) || Date.now() - watchdogLastMs > 12e4));
	const filteredCronJobs = React.useMemo(() => {
		return (cronJobs || []).filter((job) => {
			const cat = getJobCategory(job);
			if (cronFilterTab === "core" && cat !== "core") return false;
			if (cronFilterTab === "scanners" && cat !== "scanner") return false;
			if (cronFilterTab === "po_ideation" && cat !== "po_ideation") return false;
			if (cronFilterTab === "openwiki" && cat !== "openwiki") return false;
			if (cronFilterTab === "memory" && cat !== "memory") return false;
			if (cronFilterTab === "session_analytics" && cat !== "session_analytics") return false;
			if (cronFilterTab === "custom" && cat !== "custom") return false;
			if (cronSearchQuery && cronSearchQuery.trim()) {
				const q = cronSearchQuery.toLowerCase().trim();
				const matchesName = (job.name || "").toLowerCase().includes(q);
				const matchesId = (job.id || "").toLowerCase().includes(q);
				const matchesWorkdir = (job.workdir || "").toLowerCase().includes(q);
				const matchesBoard = (job.board_slug || "").toLowerCase().includes(q);
				const matchesKind = (job.kind || "").toLowerCase().includes(q);
				return Boolean(matchesName || matchesId || matchesWorkdir || matchesBoard || matchesKind);
			}
			return true;
		});
	}, [
		cronJobs,
		cronFilterTab,
		cronSearchQuery
	]);
	return React.createElement("section", { className: "bg-slate-900/60 border border-slate-800/80 rounded-2xl overflow-hidden shadow-xl flex flex-col" }, React.createElement("div", { className: "px-4 sm:px-6 py-4 bg-slate-900/90 border-b border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-3" }, React.createElement("div", { className: "flex items-center gap-3 min-w-0" }, React.createElement("div", { className: "w-9 h-9 rounded-xl bg-gradient-to-br from-amber-500 to-indigo-600 flex items-center justify-center text-base shadow-md shrink-0" }, "⏰"), React.createElement("div", { className: "min-w-0" }, React.createElement("h2", { className: "text-sm sm:text-base font-bold text-white tracking-tight m-0" }, "Zero Factory Cron Automation"), React.createElement("p", { className: "text-[11px] sm:text-xs text-slate-400 m-0 mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5" }, React.createElement("span", null, "Manage periodic health checks, scanners, PO ideation, OpenWiki, analytics, and custom crons."), onOpenGuide && React.createElement("button", {
		type: "button",
		onClick: onOpenGuide,
		className: "text-indigo-300 hover:text-indigo-200 underline underline-offset-2 font-medium cursor-pointer bg-transparent border-0 p-0 text-[11px] sm:text-xs",
		title: "Open Guide -> Scheduled Automation to learn how each cron works"
	}, "How each cron works →")))), React.createElement("div", { className: "flex items-center flex-wrap gap-2 shrink-0 self-end sm:self-auto" }, handleCreateCustomCron && React.createElement("button", {
		type: "button",
		className: "inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1.5 rounded-lg text-xs font-semibold bg-emerald-600/90 hover:bg-emerald-600 text-white border border-emerald-500/40 transition-colors cursor-pointer whitespace-nowrap",
		onClick: openCreateModal,
		title: "Create a custom cron job (script, LLM, or script-gated LLM)"
	}, "+ New Custom Cron"), onOpenGuide && React.createElement("button", {
		type: "button",
		className: "inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-800/90 hover:bg-slate-700 text-indigo-200 border border-indigo-500/40 transition-colors cursor-pointer whitespace-nowrap",
		onClick: onOpenGuide,
		title: "Open the Scheduled Automation guide explaining how each cron works"
	}, "📖 Scheduled Automation"), React.createElement("button", {
		type: "button",
		disabled: isSummarizingCron || loadingCron,
		className: "inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600/90 hover:bg-indigo-600 text-white border border-indigo-500/40 transition-colors cursor-pointer whitespace-nowrap disabled:opacity-50",
		onClick: handleSummarizeCron,
		title: "Run an on-demand AI summary of all cron statuses and wake-gates"
	}, isSummarizingCron ? React.createElement("span", { className: "zfk-spinning inline-block" }, "⏳") : "✨", isSummarizingCron ? " Summarizing..." : " AI Summary"), React.createElement("button", {
		type: "button",
		className: "inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition-colors cursor-pointer whitespace-nowrap",
		onClick: loadCronJobs,
		title: "Refresh cron job statuses"
	}, "↻ Refresh"))), React.createElement("div", { className: "px-4 sm:px-6 py-3 sm:py-3.5 bg-slate-950/70 border-b border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-3 shrink-0" }, React.createElement("div", { className: "flex items-center gap-3" }, React.createElement("div", { className: "w-8 h-8 rounded-lg flex items-center justify-center text-sm font-bold " + (cronSchedulerEnabled ? "bg-emerald-500/10 text-emerald-400 border border-emerald-500/30" : "bg-rose-500/10 text-rose-400 border border-rose-500/30") }, cronSchedulerEnabled ? "⚡" : "⏸"), React.createElement("div", null, React.createElement("div", { className: "flex items-center gap-2" }, React.createElement("span", { className: "text-xs font-bold text-white tracking-wide" }, "Periodic Cron Scheduler Engine"), React.createElement("span", { className: "px-2 py-0.5 rounded-full text-[10px] font-bold " + (cronSchedulerEnabled ? "bg-emerald-950 text-emerald-300 border border-emerald-800/60" : "bg-rose-950 text-rose-300 border border-rose-800/60") }, cronSchedulerEnabled ? "Running (30s Ticks)" : "Disabled / Paused")), React.createElement("p", { className: "text-[11px] text-slate-400 m-0 mt-0.5" }, cronSchedulerEnabled ? "Background daemon actively ticks due jobs and spawns idle improvement scanners." : "Master cron scheduler is disabled. All background ticking and autonomous scans are halted."))), React.createElement("div", { className: "flex items-center gap-2.5 shrink-0 self-end sm:self-auto" }, React.createElement("span", { className: "text-xs font-semibold " + (cronSchedulerEnabled ? "text-emerald-400" : "text-slate-500") }, cronSchedulerEnabled ? "Active" : "Disabled"), React.createElement("button", {
		type: "button",
		role: "switch",
		"aria-checked": cronSchedulerEnabled,
		onClick: () => handleToggleCronScheduler(cronSchedulerEnabled),
		className: "relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none " + (cronSchedulerEnabled ? "bg-emerald-600" : "bg-slate-700")
	}, React.createElement("span", { className: "pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow-md ring-0 transition duration-200 ease-in-out " + (cronSchedulerEnabled ? "translate-x-4" : "translate-x-0") })))), isWatchdogStale && React.createElement("div", { className: "px-4 sm:px-6 py-2.5 bg-amber-950/40 border-b border-amber-800/60 flex items-center justify-between gap-2 text-xs text-amber-200 shrink-0" }, React.createElement("span", null, "⚠️ Task queue watchdog has not recorded a tick in over 2 minutes — run ", React.createElement("code", { className: "px-1.5 py-0.5 rounded bg-amber-950/80 border border-amber-800/60 font-mono text-[11px] text-amber-100" }, "hermes gateway restart"), " if you updated plugin code.")), React.createElement("div", { className: "px-4 sm:px-6 py-3 border-b border-slate-800/80 bg-slate-950/40 flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-2.5 sm:gap-3 shrink-0" }, React.createElement("div", { className: "flex items-center gap-1.5 bg-slate-900 p-1 rounded-lg border border-slate-800 text-xs overflow-x-auto zfk-scrollbar" }, React.createElement("button", {
		className: "px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer whitespace-nowrap shrink-0 " + (cronFilterTab === "all" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-400 hover:text-slate-200"),
		onClick: () => setCronFilterTab("all")
	}, "Overview (" + cronJobs.length + ")"), React.createElement("button", {
		className: "px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer whitespace-nowrap shrink-0 " + (cronFilterTab === "core" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-400 hover:text-slate-200"),
		onClick: () => setCronFilterTab("core")
	}, "Core (" + cronJobs.filter((j) => getJobCategory(j) === "core").length + ")"), React.createElement("button", {
		className: "px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer whitespace-nowrap shrink-0 " + (cronFilterTab === "scanners" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-400 hover:text-slate-200"),
		onClick: () => setCronFilterTab("scanners")
	}, "Scanners (" + cronJobs.filter((j) => getJobCategory(j) === "scanner").length + ")"), React.createElement("button", {
		className: "px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer whitespace-nowrap shrink-0 " + (cronFilterTab === "po_ideation" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-400 hover:text-slate-200"),
		onClick: () => setCronFilterTab("po_ideation")
	}, "PO Ideation (" + cronJobs.filter((j) => getJobCategory(j) === "po_ideation").length + ")"), React.createElement("button", {
		className: "px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer whitespace-nowrap shrink-0 " + (cronFilterTab === "openwiki" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-400 hover:text-slate-200"),
		onClick: () => setCronFilterTab("openwiki")
	}, "OpenWiki (" + cronJobs.filter((j) => getJobCategory(j) === "openwiki").length + ")"), React.createElement("button", {
		className: "px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer whitespace-nowrap shrink-0 " + (cronFilterTab === "memory" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-400 hover:text-slate-200"),
		onClick: () => setCronFilterTab("memory")
	}, "Memory (" + cronJobs.filter((j) => getJobCategory(j) === "memory").length + ")"), React.createElement("button", {
		className: "px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer whitespace-nowrap shrink-0 " + (cronFilterTab === "session_analytics" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-400 hover:text-slate-200"),
		onClick: () => setCronFilterTab("session_analytics")
	}, "Analytics (" + cronJobs.filter((j) => getJobCategory(j) === "session_analytics").length + ")"), React.createElement("button", {
		className: "px-2.5 py-1 rounded-md font-medium transition-colors cursor-pointer whitespace-nowrap shrink-0 " + (cronFilterTab === "custom" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-400 hover:text-slate-200"),
		onClick: () => setCronFilterTab("custom")
	}, "Custom (" + cronJobs.filter((j) => getJobCategory(j) === "custom").length + ")")), React.createElement("input", {
		className: "w-full sm:w-64 bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 placeholder-slate-500 outline-none focus:border-indigo-500 transition-colors",
		placeholder: "Search jobs by name or ID...",
		value: cronSearchQuery,
		onChange: (e) => setCronSearchQuery(e.target.value)
	})), React.createElement("div", { className: "p-4 sm:p-6 space-y-4 bg-slate-950/20" }, cronSummary && cronSummary.summary && React.createElement("div", { className: "rounded-xl bg-indigo-950/30 border border-indigo-800/60 p-4 space-y-2" }, React.createElement("div", { className: "flex items-center justify-between gap-2" }, React.createElement("div", { className: "flex items-center gap-2 text-xs font-semibold text-indigo-200" }, React.createElement("span", null, "✨ AI Cron Summary"), cronSummary.model && React.createElement("span", { className: "px-1.5 py-0.5 rounded bg-slate-900/80 border border-slate-700/80 font-mono text-[10px] text-slate-400" }, cronSummary.model)), React.createElement("button", {
		type: "button",
		className: "text-xs text-slate-400 hover:text-white px-1.5 py-0.5 rounded cursor-pointer",
		onClick: () => setCronSummary(null),
		title: "Dismiss summary"
	}, "✕")), React.createElement("div", { className: "text-xs text-slate-200 whitespace-pre-wrap leading-relaxed" }, cronSummary.summary)), loadingCron && React.createElement("div", { className: "text-center py-12 text-slate-400 text-xs" }, React.createElement("span", { className: "zfk-spinning inline-block mr-2" }, "⏳"), "Loading cron schedules..."), !loadingCron && filteredCronJobs.length === 0 && (cronFilterTab === "custom" ? React.createElement("div", { className: "text-center py-10 px-4 rounded-xl border border-dashed border-slate-700/80 bg-slate-900/50 space-y-3" }, React.createElement("div", { className: "text-2xl" }, "⚙️"), React.createElement("div", { className: "text-sm font-semibold text-slate-200" }, "No custom crons configured yet"), React.createElement("p", { className: "text-xs text-slate-400 max-w-lg mx-auto m-0 leading-relaxed" }, "Add per-board or global scheduled automation running deterministic scripts (0 tokens), LLM passes, or script-gated LLM pipelines — via UI or ", React.createElement("code", { className: "px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 text-emerald-300 font-mono text-[11px]" }, "hermes zerofactory cron create"), "."), React.createElement("div", { className: "flex items-center justify-center gap-2 pt-1 flex-wrap" }, handleCreateCustomCron && React.createElement("button", {
		type: "button",
		onClick: openCreateModal,
		className: "px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white cursor-pointer transition-colors"
	}, "+ New Custom Cron"), onOpenGuide && React.createElement("button", {
		type: "button",
		onClick: onOpenGuide,
		className: "px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-indigo-200 border border-slate-700 cursor-pointer transition-colors"
	}, "📖 Scheduled Automation Guide"))) : React.createElement("div", { className: "text-center py-12 text-slate-500 text-xs" }, "No cron jobs match the selected filter.")), !loadingCron && filteredCronJobs.length > 0 && cronFilterTab === "all" && React.createElement("div", { className: "overflow-x-auto rounded-xl border border-slate-800/80 bg-slate-900/70" }, React.createElement("table", { className: "w-full text-left border-collapse text-xs" }, React.createElement("thead", null, React.createElement("tr", { className: "border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400 bg-slate-950/60" }, React.createElement("th", { className: "py-2.5 px-3 font-semibold" }, "Job"), React.createElement("th", { className: "py-2.5 px-3 font-semibold" }, "Board"), React.createElement("th", { className: "py-2.5 px-3 font-semibold" }, "Status / Last Run"), React.createElement("th", { className: "py-2.5 px-3 font-semibold" }, "Wake-Gate"), React.createElement("th", { className: "py-2.5 px-3 font-semibold text-right" }, "Action"))), React.createElement("tbody", { className: "divide-y divide-slate-800/70" }, filteredCronJobs.map((job) => {
		const cat = getJobCategory(job);
		const boardSlug = getBoardSlug(job, cat);
		const statusPill = getStatusPill(job, cat);
		const localTs = formatLocalTimestamp(job.last_run_at);
		const isRunning = runningCronId === job.id;
		const wakeText = job.suppression_reason ? job.suppression_reason : job.last_error ? job.last_error : job.enabled && job.last_status !== "running" ? "due" : "—";
		const wakeCls = job.last_error && !job.suppression_reason ? "text-rose-300" : job.suppression_reason ? "text-amber-300" : wakeText === "due" ? "text-emerald-300" : "text-slate-500";
		return React.createElement("tr", {
			key: job.id,
			className: "hover:bg-slate-800/40 transition-colors cursor-pointer " + (job.enabled ? "" : "opacity-70"),
			onClick: () => setCronFilterTab(categoryToTab(cat))
		}, React.createElement("td", { className: "py-2.5 px-3 font-medium text-slate-100 whitespace-nowrap" }, React.createElement("span", { className: "inline-block px-1.5 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider mr-2 " + (cat === "po_ideation" ? "bg-fuchsia-950/80 text-fuchsia-300 border border-fuchsia-800/60" : cat === "scanner" ? "bg-purple-950/80 text-purple-300 border border-purple-800/60" : cat === "openwiki" ? "bg-sky-950/80 text-sky-300 border border-sky-800/60" : cat === "memory" ? "bg-emerald-950/80 text-emerald-300 border border-emerald-800/60" : cat === "session_analytics" ? "bg-cyan-950/80 text-cyan-300 border border-cyan-800/60" : cat === "custom" ? "bg-amber-950/80 text-amber-300 border border-amber-800/60" : "bg-indigo-950/80 text-indigo-300 border border-indigo-800/60") }, cat === "po_ideation" ? "PO" : cat === "scanner" ? "Scanner" : cat === "openwiki" ? "OpenWiki" : cat === "memory" ? "Memory" : cat === "session_analytics" ? "Analytics" : cat === "custom" ? "Custom: " + getCustomKindLabel(job.kind) : "Core"), job.name), React.createElement("td", { className: "py-2.5 px-3 font-mono text-[11px] text-amber-300/90 whitespace-nowrap" }, boardSlug || (cat === "custom" ? "global" : "—")), React.createElement("td", { className: "py-2.5 px-3 whitespace-nowrap" }, React.createElement("span", { className: "px-2 py-0.5 rounded-md text-[11px] font-medium border " + statusPill.cls }, statusPill.label), localTs && React.createElement("span", { className: "ml-2 font-mono text-[11px] text-slate-400" }, localTs)), React.createElement("td", {
			className: "py-2.5 px-3 font-mono text-[11px] max-w-xs truncate " + wakeCls,
			title: wakeText
		}, wakeText), React.createElement("td", {
			className: "py-2.5 px-3 text-right whitespace-nowrap",
			onClick: (e) => e.stopPropagation()
		}, React.createElement("button", {
			type: "button",
			disabled: isRunning,
			onClick: () => handleRunCronJob(job.id),
			className: "inline-flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-semibold bg-emerald-600/90 hover:bg-emerald-600 text-white transition-colors cursor-pointer disabled:opacity-50",
			title: "Run this job immediately"
		}, isRunning ? "⏳" : "▶ Run")));
	})))), !loadingCron && cronFilterTab !== "all" && filteredCronJobs.map((job) => {
		const isEditing = editingCronId === job.id;
		const form = cronEditForms[job.id] || {};
		const cat = getJobCategory(job);
		const isScanner = cat === "scanner";
		const isPoIdeation = cat === "po_ideation";
		const isOpenWiki = cat === "openwiki";
		const isMemory = cat === "memory";
		const isAnalytics = cat === "session_analytics";
		const isCustom = cat === "custom";
		const boardSlug = getBoardSlug(job, cat);
		const isRunning = runningCronId === job.id;
		const statusPill = getStatusPill(job, cat);
		const isLogsOpen = logsOpenJobId === job.id;
		const logsData = logsDataByJob[job.id] || null;
		return React.createElement("div", {
			key: job.id,
			className: "bg-slate-900/90 border " + (job.enabled ? "border-slate-700/80 shadow-sm" : "border-slate-800/50 opacity-75") + " rounded-xl p-4 transition-all duration-150"
		}, React.createElement("div", { className: "flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-slate-800/80" }, React.createElement("div", { className: "flex items-start gap-2.5" }, React.createElement("span", { className: "px-2 py-0.5 rounded-md text-[10px] font-bold uppercase tracking-wider shrink-0 mt-0.5 " + (isPoIdeation ? "bg-fuchsia-950/80 text-fuchsia-300 border border-fuchsia-800/60" : isScanner ? "bg-purple-950/80 text-purple-300 border border-purple-800/60" : isOpenWiki ? "bg-sky-950/80 text-sky-300 border border-sky-800/60" : isMemory ? "bg-emerald-950/80 text-emerald-300 border border-emerald-800/60" : isAnalytics ? "bg-cyan-950/80 text-cyan-300 border border-cyan-800/60" : isCustom ? "bg-amber-950/80 text-amber-300 border border-amber-800/60" : "bg-indigo-950/80 text-indigo-300 border border-indigo-800/60") }, isPoIdeation ? "PO Ideation" : isScanner ? "Scanner" : isOpenWiki ? "OpenWiki" : isMemory ? "Memory" : isAnalytics ? "Analytics" : isCustom ? "Custom • " + getCustomKindLabel(job.kind) : "Core"), React.createElement("div", null, React.createElement("h3", { className: "text-sm font-semibold text-white m-0" }, job.name), (isPoIdeation || isScanner) && React.createElement("p", { className: "text-[11px] text-slate-400 m-0 mt-0.5" }, isPoIdeation ? "PO Ideation (Big Features -> Human: triage)" : "Improvement Scanner (Tech Debt -> Todo)"), isCustom && job.description && React.createElement("p", { className: "text-[11px] text-slate-400 m-0 mt-0.5" }, job.description), React.createElement("div", { className: "flex flex-wrap items-center gap-2 mt-1 text-[11px] text-slate-400" }, React.createElement("span", { className: "text-[10px] text-slate-400 bg-slate-950/80 px-1.5 py-0.5 rounded border border-slate-800 font-mono" }, job.id), boardSlug ? React.createElement("span", { className: "text-amber-400/90 font-medium" }, "Board: " + boardSlug) : isCustom && React.createElement("span", { className: "text-indigo-300/90 font-medium" }, "Scope: Global"), isCustom && job.kind !== "script" && job.profile && React.createElement("span", { className: "text-[10px] px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 text-emerald-300 font-mono" }, job.profile), isCustom && job.created_by && React.createElement("span", { className: "text-[10px] px-1.5 py-0.5 rounded border font-mono " + (job.created_by === "session_analytics" ? "bg-cyan-950/70 text-cyan-300 border-cyan-800/60" : "bg-slate-950 text-slate-400 border-slate-800") }, (job.created_by === "session_analytics" ? "🤖 " : "by ") + job.created_by), job.workdir && React.createElement("span", { className: "truncate max-w-xs text-slate-400 font-mono text-[10px]" }, "📁 " + job.workdir)))), React.createElement("div", { className: "flex items-center gap-2.5 shrink-0 self-end sm:self-auto" }, React.createElement("span", { className: "text-xs font-semibold " + (job.enabled ? "text-emerald-400" : "text-slate-500") }, job.enabled ? "Active" : "Paused"), React.createElement("button", {
			type: "button",
			role: "switch",
			"aria-checked": job.enabled,
			onClick: () => handleToggleCronJob(job.id, job.enabled),
			className: "relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none " + (job.enabled ? "bg-emerald-600" : "bg-slate-700")
		}, React.createElement("span", { className: "pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow-md ring-0 transition duration-200 ease-in-out " + (job.enabled ? "translate-x-4" : "translate-x-0") })))), React.createElement("div", { className: "flex flex-wrap items-center justify-between gap-2 pt-3 text-xs" }, React.createElement("div", { className: "flex flex-wrap items-center gap-2" }, React.createElement("span", { className: "px-2 py-0.5 rounded-md bg-slate-950 border border-slate-800 font-mono text-[11px] text-indigo-300 font-medium" }, "⏱️ " + (isPoIdeation ? job.schedule_display || "every " + (job.po_ideation_interval_hours || 24) + "h" : isScanner && (job.scan_on_idle || job.schedule_display === "every 10080m" || job.schedule && job.schedule.minutes === 10080) ? "on idle" : job.schedule_display || "on idle")), React.createElement("span", { className: "px-2 py-0.5 rounded-md text-[11px] font-medium border " + statusPill.cls }, statusPill.label), job.last_run_at && React.createElement("span", { className: "text-slate-400 text-[11px]" }, "Last: " + timeAgo(typeof job.last_run_at === "number" ? job.last_run_at > 0xe8d4a51000 ? job.last_run_at / 1e3 : job.last_run_at : new Date(job.last_run_at).getTime() / 1e3)), job.custom_config && React.createElement("span", { className: "px-1.5 py-0.5 rounded text-[10px] font-semibold bg-sky-950 text-sky-300 border border-sky-800/60" }, "Customized")), React.createElement("div", { className: "flex items-center gap-2 shrink-0 ml-auto" }, React.createElement("button", {
			className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold bg-emerald-600/90 hover:bg-emerald-600 text-white shadow-xs transition-colors cursor-pointer disabled:opacity-50",
			disabled: isRunning,
			onClick: () => handleRunCronJob(job.id),
			title: "Run this job immediately"
		}, isRunning ? React.createElement("span", { className: "zfk-spinning" }, "⏳") : "▶", isRunning ? " Running..." : " Run Now"), React.createElement("button", {
			className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold " + (job.enabled ? "bg-slate-800 hover:bg-rose-950/50 text-slate-300 hover:text-rose-300 border border-slate-700 hover:border-rose-800/60" : "bg-emerald-950/80 hover:bg-emerald-900 text-emerald-300 border border-emerald-700/80") + " transition-colors cursor-pointer",
			onClick: () => handleToggleCronJob(job.id, job.enabled),
			title: job.enabled ? "Pause scheduled automation for this job" : "Resume scheduled automation for this job"
		}, job.enabled ? "⏸ Pause" : "▶ Resume"), handleLoadCronRuns && React.createElement("button", {
			type: "button",
			className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold " + (isLogsOpen ? "bg-indigo-600 text-white border border-indigo-500" : "bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700") + " transition-colors cursor-pointer",
			onClick: () => toggleLogsDrawer(job.id),
			title: "Inspect recent runs and output logs"
		}, isLogsOpen ? "▲ Runs" : "📜 Runs"), React.createElement("button", {
			className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition-colors cursor-pointer",
			onClick: () => setEditingCronId(isEditing ? null : job.id),
			title: isEditing ? "Close configuration editor" : "Edit schedule and parameters"
		}, isEditing ? "▲ Close" : "⚙ Edit"), isCustom && handleDeleteCustomCron && React.createElement("button", {
			type: "button",
			className: "inline-flex items-center gap-1 px-2 py-1 rounded-lg text-xs font-semibold bg-rose-950/50 hover:bg-rose-900/70 text-rose-300 border border-rose-800/60 transition-colors cursor-pointer",
			onClick: () => handleDeleteCustomCron(job.id),
			title: "Permanently delete this custom cron job"
		}, "🗑 Delete"), !isCustom && job.custom_config && React.createElement("button", {
			className: "inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11px] font-semibold text-slate-400 hover:text-amber-300 hover:bg-amber-950/30 border border-transparent hover:border-amber-800/40 transition-colors cursor-pointer",
			onClick: () => handleResetCronJob(job.id),
			title: "Reset schedule and settings to built-in default"
		}, "↺ Reset"))), job.suppression_reason && React.createElement("div", { className: "mt-2.5 p-2 rounded-lg bg-amber-950/30 border border-amber-800/50 text-xs text-amber-300 font-mono break-all" }, "ℹ️ Wake-gate: " + job.suppression_reason), job.last_error && React.createElement("div", { className: "mt-2.5 p-2 rounded-lg bg-rose-950/40 border border-rose-900/60 text-xs text-rose-300 font-mono break-all" }, "⚠️ " + job.last_error), isLogsOpen && React.createElement("div", { className: "mt-3 p-3.5 rounded-xl bg-slate-950/90 border border-slate-800 space-y-3" }, React.createElement("div", { className: "flex items-center justify-between gap-2" }, React.createElement("span", { className: "text-xs font-bold text-indigo-300 uppercase tracking-wider" }, "📜 Recent Runs & Output"), React.createElement("div", { className: "flex items-center gap-2" }, logsData && logsData.log_path && React.createElement("span", { className: "text-[10px] font-mono text-slate-500 hidden sm:inline truncate max-w-xs" }, logsData.log_path), React.createElement("button", {
			type: "button",
			disabled: logsLoading,
			onClick: () => refreshLogsDrawer(job.id),
			className: "px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-[11px] text-slate-200 border border-slate-700 cursor-pointer disabled:opacity-50"
		}, logsLoading ? "Loading..." : "↻ Refresh"))), logsLoading && !logsData && React.createElement("div", { className: "text-xs text-slate-400" }, "Loading recent runs..."), logsData && (logsData.runs && logsData.runs.length > 0 ? React.createElement("div", { className: "max-h-44 overflow-y-auto zfk-scrollbar divide-y divide-slate-800/70 rounded-lg border border-slate-800/80 bg-slate-900/60" }, logsData.runs.map((r) => React.createElement("div", {
			key: r.id,
			className: "px-2.5 py-1.5 flex items-start justify-between gap-2 text-[11px]"
		}, React.createElement("div", { className: "flex items-center gap-2 shrink-0" }, React.createElement("span", { className: "font-mono text-slate-400" }, formatLocalTimestamp(r.started_at) || "—"), React.createElement("span", { className: "px-1.5 py-0.5 rounded text-[10px] font-semibold border " + (r.status === "ok" ? "bg-emerald-950/60 text-emerald-300 border-emerald-800/60" : r.status === "skipped" ? "bg-sky-950/60 text-sky-300 border-sky-800/60" : r.status === "running" ? "bg-indigo-950/60 text-indigo-300 border-indigo-800/60" : "bg-rose-950/60 text-rose-300 border-rose-800/60") }, r.status)), React.createElement("span", { className: "font-mono text-slate-300 break-all text-right" }, r.details || "—")))) : React.createElement("div", { className: "text-xs text-slate-500" }, "No recorded runs yet.")), logsData && (logsData.log_tail || logsData.last_output) && React.createElement("div", { className: "space-y-1" }, React.createElement("div", { className: "text-[10px] font-semibold uppercase tracking-wider text-slate-400" }, "Latest Log / Output Tail"), React.createElement("pre", { className: "m-0 p-2.5 rounded-lg bg-slate-950 border border-slate-800 text-[11px] font-mono text-slate-300 max-h-56 overflow-auto zfk-scrollbar whitespace-pre-wrap break-words" }, logsData.log_tail || logsData.last_output))), isEditing && React.createElement("div", { className: "mt-3.5 pt-3.5 border-t border-slate-800/80 space-y-3.5 bg-slate-950/40 -mx-4 -mb-4 p-4 rounded-b-xl" }, isCustom ? React.createElement(React.Fragment, null, React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-2 gap-3" }, React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-300" }, "Name"), React.createElement("input", {
			type: "text",
			className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
			value: form.name || "",
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					name: e.target.value
				}
			})
		})), React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-300" }, "Board Scope"), React.createElement("select", {
			className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
			value: form.board_slug || "",
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					board_slug: e.target.value
				}
			})
		}, React.createElement("option", { value: "" }, "Global (all boards)"), (boards || []).map((b) => React.createElement("option", {
			key: b.slug,
			value: b.slug
		}, b.slug))))), React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Description"), React.createElement("input", {
			type: "text",
			className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
			value: form.description || "",
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					description: e.target.value
				}
			})
		})), React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "Execution Mode"), React.createElement("div", { className: "flex flex-wrap gap-1.5" }, [
			{
				value: "script",
				label: "⚡ Script Only (0 tokens)"
			},
			{
				value: "both",
				label: "🛡️ Script-Gated LLM (Both)"
			},
			{
				value: "llm",
				label: "🤖 LLM Only"
			}
		].map((opt) => React.createElement("button", {
			key: opt.value,
			type: "button",
			onClick: () => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					kind: opt.value
				}
			}),
			className: "px-2.5 py-1 rounded-md text-xs font-medium border cursor-pointer transition-colors " + ((form.kind || "script") === opt.value ? "bg-amber-600 text-white border-amber-500" : "bg-slate-900 text-slate-300 border-slate-700 hover:bg-slate-800")
		}, opt.label)))), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-2 gap-3" }, React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "Schedule Type"), React.createElement("div", { className: "flex gap-1.5" }, [{
			value: "interval",
			label: "Interval (minutes)"
		}, {
			value: "cron",
			label: "5-Field Cron (local)"
		}].map((opt) => React.createElement("button", {
			key: opt.value,
			type: "button",
			onClick: () => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					schedule_kind: opt.value
				}
			}),
			className: "px-2.5 py-1 rounded-md text-xs font-medium border cursor-pointer transition-colors " + ((form.schedule_kind || "interval") === opt.value ? "bg-indigo-600 text-white border-indigo-500" : "bg-slate-900 text-slate-300 border-slate-700 hover:bg-slate-800")
		}, opt.label)))), form.schedule_kind === "cron" ? React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Cron Expression (min hr dom mon dow)"), React.createElement("input", {
			type: "text",
			placeholder: "0 9 * * 1-5",
			className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-200 outline-none focus:border-indigo-500",
			value: form.cron_expr || "",
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					cron_expr: e.target.value
				}
			})
		})) : React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Interval (Minutes, 1–43200)"), React.createElement("input", {
			type: "number",
			min: 1,
			max: 43200,
			className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
			value: form.interval_minutes ?? form.minutes ?? 60,
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					interval_minutes: e.target.value,
					minutes: e.target.value
				}
			})
		}))), (form.kind === "script" || form.kind === "both") && React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-300" }, "Script Command / Path (bash -lc)"), React.createElement("textarea", {
			rows: 3,
			placeholder: "e.g. .zerofactory/check-deps.sh  or  git status --short",
			className: "w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-[11px] font-mono text-emerald-200 outline-none focus:border-indigo-500 zfk-scrollbar",
			value: form.script || "",
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					script: e.target.value
				}
			})
		}), form.kind === "both" && React.createElement("p", { className: "text-[10px] text-slate-400 m-0" }, "Wake-gate contract: exit 0 + non-empty stdout wakes LLM (<=32 KB stdout injected via {{script_output}} or appended); exit 0 + empty stdout or exit 75 skips at 0 tokens; other non-zero fails without waking LLM.")), (form.kind === "llm" || form.kind === "both") && React.createElement(React.Fragment, null, React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-300" }, "LLM Prompt Instructions"), React.createElement("textarea", {
			rows: 4,
			placeholder: "Describe what the agent should inspect or do...",
			className: "w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-[11px] font-mono text-slate-200 outline-none focus:border-indigo-500 zfk-scrollbar",
			value: form.prompt || "",
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					prompt: e.target.value
				}
			})
		})), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-2 gap-3" }, React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Agent Profile"), React.createElement("select", {
			className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
			value: form.profile || "zf-orchestrator",
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					profile: e.target.value
				}
			})
		}, [
			"zf-orchestrator",
			"zf-goldfish",
			"zf-builder",
			"zf-reviewer"
		].map((p) => React.createElement("option", {
			key: p,
			value: p
		}, p)))), React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Max Turns (optional)"), React.createElement("input", {
			type: "number",
			min: 1,
			max: 500,
			placeholder: "Global default",
			className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
			value: form.max_turns ?? "",
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					max_turns: e.target.value
				}
			})
		}))), React.createElement("p", { className: "text-[11px] text-slate-500" }, "LLM timeouts use the global Task Timeout & Inactivity Timeout settings.")), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-2 gap-3" }, React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Working Directory Override (optional)"), React.createElement("input", {
			type: "text",
			placeholder: "Defaults to board repo or ~/.zerofactory",
			className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-200 outline-none focus:border-indigo-500",
			value: form.workdir || "",
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					workdir: e.target.value
				}
			})
		})), (form.kind === "script" || form.kind === "both") && React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Script Timeout (sec)"), React.createElement("input", {
			type: "number",
			min: 5,
			max: 1800,
			className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
			value: form.script_timeout_seconds ?? 120,
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					script_timeout_seconds: e.target.value
				}
			})
		})))) : job.id === "zero-factory-overview-summary" || job.id === "zero-factory-session-analytics" || isAnalytics ? React.createElement(React.Fragment, null, React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "Window & Cadence Presets"), React.createElement("div", { className: "flex flex-wrap gap-1.5" }, [
			{
				label: "Every 6h",
				hours: 6
			},
			{
				label: "Every 12h",
				hours: 12
			},
			{
				label: "Daily (24h)",
				hours: 24
			},
			{
				label: "Every 48h",
				hours: 48
			},
			{
				label: "Weekly (168h)",
				hours: 168
			}
		].map((preset) => {
			const isSel = parseInt(form.interval_hours ?? job.interval_hours ?? 24, 10) === preset.hours;
			return React.createElement("button", {
				key: preset.hours,
				type: "button",
				className: "px-2.5 py-1 rounded-md text-xs font-medium border transition-colors cursor-pointer " + (isSel ? "bg-indigo-600 text-white border-indigo-500 shadow-xs" : "bg-slate-900 text-slate-300 border-slate-700 hover:bg-slate-800"),
				onClick: () => setCronEditForms({
					...cronEditForms,
					[job.id]: {
						...form,
						interval_hours: preset.hours
					}
				})
			}, preset.label);
		}))), React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Interval & Telemetry Window (Hours, 1–168)"), React.createElement("input", {
			type: "number",
			min: 1,
			max: 168,
			step: 1,
			className: "w-full max-w-xs bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
			value: form.interval_hours ?? job.interval_hours ?? 24,
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					interval_hours: e.target.value
				}
			})
		}))) : isPoIdeation ? React.createElement(React.Fragment, null, React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "PO Ideation Cadence Presets"), React.createElement("div", { className: "flex flex-wrap gap-1.5" }, [
			{
				label: "Every 6h",
				hours: 6
			},
			{
				label: "Every 12h",
				hours: 12
			},
			{
				label: "Daily (24h)",
				hours: 24
			},
			{
				label: "Every 48h",
				hours: 48
			},
			{
				label: "Weekly (168h)",
				hours: 168
			}
		].map((preset) => {
			const isSel = parseInt(form.po_ideation_interval_hours, 10) === preset.hours;
			return React.createElement("button", {
				key: preset.hours,
				type: "button",
				className: "px-2.5 py-1 rounded-md text-xs font-medium border transition-colors cursor-pointer " + (isSel ? "bg-fuchsia-600 text-white border-fuchsia-500 shadow-xs" : "bg-slate-900 text-slate-300 border-slate-700 hover:bg-slate-800"),
				onClick: () => setCronEditForms({
					...cronEditForms,
					[job.id]: {
						...form,
						po_ideation_interval_hours: preset.hours
					}
				})
			}, preset.label);
		}))), React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "PO Ideation Interval (Hours, 6–168)"), React.createElement("input", {
			type: "number",
			min: 6,
			max: 168,
			step: 1,
			className: "w-full max-w-xs bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
			value: form.po_ideation_interval_hours ?? 24,
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					po_ideation_interval_hours: e.target.value
				}
			})
		}), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Minimum interval between scheduled PO proposals. Always parks at most 1 unapproved P3 proposal in Human: triage.")), React.createElement("div", { className: "flex items-center justify-between p-3 rounded-xl bg-slate-900/90 border border-slate-800" }, React.createElement("div", null, React.createElement("span", { className: "text-xs font-semibold text-white block" }, "Schedule Status"), React.createElement("span", { className: "text-[11px] text-slate-400 block mt-0.5" }, form.enabled !== false ? "PO Ideation runs on cadence when wake-gates pass." : "Schedule is paused — PO Ideation will not trigger automatically.")), React.createElement("button", {
			type: "button",
			className: "px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer border " + (form.enabled !== false ? "bg-emerald-950 text-emerald-300 border-emerald-700/80 hover:bg-emerald-900" : "bg-rose-950 text-rose-300 border-rose-700/80 hover:bg-rose-900"),
			onClick: () => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					enabled: form.enabled === false
				}
			})
		}, form.enabled !== false ? "✓ Scheduled (Active)" : "⏸ Paused (Disabled)"))) : React.createElement(React.Fragment, null, React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "Schedule Presets"), React.createElement("div", { className: "flex flex-wrap gap-1.5" }, [
			...isScanner ? [{
				label: "⚡ On Idle",
				kind: "idle"
			}] : [],
			{
				label: "Every 15m",
				kind: "interval",
				minutes: 15
			},
			{
				label: "Every 30m",
				kind: "interval",
				minutes: 30
			},
			{
				label: "Every 60m",
				kind: "interval",
				minutes: 60
			},
			{
				label: "Every 120m",
				kind: "interval",
				minutes: 120
			},
			{
				label: "Daily (24h)",
				kind: "interval",
				minutes: 1440
			},
			{
				label: "Daily 09:00",
				kind: "cron",
				expr: "0 9 * * *"
			},
			{
				label: "Custom Interval",
				kind: "interval",
				custom: true
			},
			{
				label: "Custom Cron",
				kind: "cron",
				custom: true
			},
			{
				label: form.enabled === false ? "⏸ Paused (Selected)" : "⏸ Pause Schedule",
				kind: "pause_toggle"
			}
		].map((preset, pIdx) => {
			const isSel = preset.kind === "pause_toggle" ? form.enabled === false : preset.kind === "idle" ? form.enabled !== false && form.scan_on_idle === true : form.enabled !== false && (!isScanner || form.scan_on_idle !== true) && (preset.custom ? form.schedule_kind === preset.kind && form.is_custom_mode === preset.kind : form.schedule_kind === preset.kind && (preset.kind === "interval" ? parseInt(form.minutes, 10) === preset.minutes : form.cron_expr === preset.expr));
			return React.createElement("button", {
				key: pIdx,
				type: "button",
				className: "px-2.5 py-1 rounded-md text-xs font-medium border transition-colors cursor-pointer " + (isSel ? preset.kind === "pause_toggle" ? "bg-rose-600 text-white border-rose-500 shadow-xs" : preset.kind === "idle" ? "bg-purple-600 text-white border-purple-500 shadow-xs" : "bg-indigo-600 text-white border-indigo-500 shadow-xs" : preset.kind === "pause_toggle" ? "bg-rose-950/40 text-rose-300 border-rose-900/60 hover:bg-rose-900/60" : preset.kind === "idle" ? "bg-purple-950/40 text-purple-300 border-purple-800/60 hover:bg-purple-500/30" : "bg-slate-900 text-slate-300 border-slate-700 hover:bg-slate-800"),
				onClick: () => {
					if (preset.kind === "pause_toggle") setCronEditForms({
						...cronEditForms,
						[job.id]: {
							...form,
							enabled: form.enabled === false
						}
					});
					else if (preset.kind === "idle") setCronEditForms({
						...cronEditForms,
						[job.id]: {
							...form,
							scan_on_idle: true,
							schedule_kind: "idle",
							is_custom_mode: null,
							enabled: true
						}
					});
					else if (preset.custom) setCronEditForms({
						...cronEditForms,
						[job.id]: {
							...form,
							scan_on_idle: false,
							schedule_kind: preset.kind,
							is_custom_mode: preset.kind,
							enabled: true
						}
					});
					else if (preset.kind === "interval") setCronEditForms({
						...cronEditForms,
						[job.id]: {
							...form,
							scan_on_idle: false,
							schedule_kind: "interval",
							minutes: preset.minutes,
							is_custom_mode: null,
							enabled: true
						}
					});
					else setCronEditForms({
						...cronEditForms,
						[job.id]: {
							...form,
							scan_on_idle: false,
							schedule_kind: "cron",
							cron_expr: preset.expr,
							is_custom_mode: null,
							enabled: true
						}
					});
				}
			}, preset.label);
		}))), isScanner && form.scan_on_idle === true ? null : form.schedule_kind === "interval" ? React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Interval (Minutes)"), React.createElement("input", {
			type: "number",
			min: 1,
			max: 10080,
			className: "w-full max-w-xs bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
			value: form.minutes || 60,
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					minutes: e.target.value
				}
			})
		})) : React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Standard Cron Expression (minute hour dom month dow)"), React.createElement("input", {
			type: "text",
			placeholder: "e.g. 0 9 * * *",
			className: "w-full max-w-xs bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-200 outline-none focus:border-indigo-500",
			value: form.cron_expr || "0 9 * * *",
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					cron_expr: e.target.value
				}
			})
		})), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-2 gap-3" }, React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Model Override (optional)"), React.createElement("input", {
			type: "text",
			placeholder: "Inherit environment default",
			className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
			value: form.model || "",
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					model: e.target.value
				}
			})
		})), React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Working Directory (Worktree Root)"), React.createElement("input", {
			type: "text",
			placeholder: "/path/to/workspace",
			className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-200 outline-none focus:border-indigo-500",
			value: form.workdir || "",
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					workdir: e.target.value
				}
			})
		}))), React.createElement("div", { className: "flex items-center justify-between p-3 rounded-xl bg-slate-900/90 border border-slate-800" }, React.createElement("div", null, React.createElement("span", { className: "text-xs font-semibold text-white block" }, "Schedule Status"), React.createElement("span", { className: "text-[11px] text-slate-400 block mt-0.5" }, form.enabled !== false ? "Job runs periodically according to schedule." : "Schedule is paused — job will not trigger automatically.")), React.createElement("button", {
			type: "button",
			className: "px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer border " + (form.enabled !== false ? "bg-emerald-950 text-emerald-300 border-emerald-700/80 hover:bg-emerald-900" : "bg-rose-950 text-rose-300 border-rose-700/80 hover:bg-rose-900"),
			onClick: () => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					enabled: form.enabled === false
				}
			})
		}, form.enabled !== false ? "✓ Scheduled (Active)" : "⏸ Paused (Disabled)")), isScanner && React.createElement("div", { className: "p-3 rounded-xl bg-slate-900/90 border border-slate-800 space-y-3" }, React.createElement("div", { className: "flex items-center justify-between" }, React.createElement("div", null, React.createElement("label", { className: "block text-xs font-semibold text-purple-300" }, "⚡ Capacity-Driven Idle Scanning"), React.createElement("p", { className: "text-[11px] text-slate-400 m-0" }, "Autonomously scan codebase when running agent workers are below board capacity.")), React.createElement("input", {
			type: "checkbox",
			className: "h-4 w-4 rounded border-slate-700 bg-slate-950 text-indigo-600 focus:ring-indigo-500 cursor-pointer",
			checked: Boolean(form.scan_on_idle !== false),
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					scan_on_idle: e.target.checked,
					schedule_kind: e.target.checked ? "idle" : form.schedule_kind === "idle" ? "interval" : form.schedule_kind
				}
			})
		})), form.scan_on_idle !== false && React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1 border-t border-slate-800/80" }, React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-[11px] font-medium text-slate-300" }, "Cooldown (Minutes)"), React.createElement("input", {
			type: "number",
			min: 1,
			step: 1,
			className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
			value: form.idle_scan_cooldown_minutes ?? 60,
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					idle_scan_cooldown_minutes: e.target.value
				}
			})
		}), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Minimum interval between scans.")), React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-[11px] font-medium text-slate-300" }, "Max Todo Limit"), React.createElement("input", {
			type: "number",
			min: 0,
			step: 1,
			className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
			value: form.idle_scan_max_todo ?? 2,
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					idle_scan_max_todo: e.target.value
				}
			})
		}), React.createElement("p", { className: "text-[10px] text-slate-500 m-0" }, "Suppresses scan if todo backlog >= this.")))), React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Task Prompt Instructions"), React.createElement("textarea", {
			rows: 5,
			className: "w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-[11px] font-mono text-slate-300 outline-none focus:border-indigo-500 zfk-scrollbar leading-relaxed",
			value: form.prompt || "",
			onChange: (e) => setCronEditForms({
				...cronEditForms,
				[job.id]: {
					...form,
					prompt: e.target.value
				}
			})
		}))), React.createElement("div", { className: "flex items-center justify-end gap-2 pt-2" }, React.createElement("button", {
			type: "button",
			className: "px-3 py-1.5 rounded-lg text-xs font-medium text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 transition-colors cursor-pointer",
			onClick: () => setEditingCronId(null)
		}, "Cancel"), React.createElement("button", {
			type: "button",
			className: "px-3.5 py-1.5 rounded-lg text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-500 shadow-xs transition-colors cursor-pointer",
			onClick: () => handleSaveCronJob(job.id)
		}, "💾 Save Configuration"))));
	})), showCreateModal && React.createElement("div", {
		className: "fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-xs flex items-center justify-center p-4 overflow-y-auto",
		onClick: () => !creatingCron && setShowCreateModal(false)
	}, React.createElement("form", {
		onSubmit: submitCreateCustomCron,
		onClick: (e) => e.stopPropagation(),
		className: "w-full max-w-2xl bg-slate-900 border border-slate-700 rounded-2xl shadow-2xl overflow-hidden my-auto"
	}, React.createElement("div", { className: "px-5 py-4 bg-slate-950/80 border-b border-slate-800 flex items-center justify-between gap-3" }, React.createElement("div", null, React.createElement("h3", { className: "text-sm font-bold text-white m-0" }, "Create Custom Cron Job"), React.createElement("p", { className: "text-[11px] text-slate-400 m-0 mt-0.5" }, "Runs on the Zero Factory dispatcher using the same zero-token wake-gate standard.")), React.createElement("button", {
		type: "button",
		onClick: () => !creatingCron && setShowCreateModal(false),
		className: "text-slate-400 hover:text-white px-2 py-1 rounded cursor-pointer"
	}, "✕")), React.createElement("div", { className: "p-5 space-y-4 max-h-[75vh] overflow-y-auto zfk-scrollbar" }, createError && React.createElement("div", { className: "p-2.5 rounded-lg bg-rose-950/60 border border-rose-800/80 text-xs text-rose-200" }, "⚠️ " + createError), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-2 gap-3" }, React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "Name *"), React.createElement("input", {
		type: "text",
		required: true,
		placeholder: "e.g. Dependency Drift Check",
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
		value: createForm.name,
		onChange: (e) => setCreateForm({
			...createForm,
			name: e.target.value
		})
	})), React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Custom ID (optional)"), React.createElement("input", {
		type: "text",
		placeholder: "Auto-generated (custom-<slug>)",
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-200 outline-none focus:border-indigo-500",
		value: createForm.id,
		onChange: (e) => setCreateForm({
			...createForm,
			id: e.target.value
		})
	}))), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-2 gap-3" }, React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "Scope"), React.createElement("select", {
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
		value: createForm.board_slug,
		onChange: (e) => setCreateForm({
			...createForm,
			board_slug: e.target.value
		})
	}, React.createElement("option", { value: "" }, "Global (all boards)"), (boards || []).map((b) => React.createElement("option", {
		key: b.slug,
		value: b.slug
	}, "Board: " + b.slug)))), React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Description"), React.createElement("input", {
		type: "text",
		placeholder: "Short explanation of what this cron checks or automates",
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
		value: createForm.description,
		onChange: (e) => setCreateForm({
			...createForm,
			description: e.target.value
		})
	}))), React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "Execution Mode"), React.createElement("div", { className: "flex flex-wrap gap-2" }, [
		{
			value: "script",
			label: "⚡ Script Only (0 tokens)"
		},
		{
			value: "both",
			label: "🛡️ Script-Gated LLM (Both)"
		},
		{
			value: "llm",
			label: "🤖 LLM Only"
		}
	].map((opt) => React.createElement("button", {
		key: opt.value,
		type: "button",
		onClick: () => setCreateForm({
			...createForm,
			kind: opt.value
		}),
		className: "px-3 py-1.5 rounded-lg text-xs font-semibold border cursor-pointer transition-colors " + (createForm.kind === opt.value ? "bg-amber-600 text-white border-amber-500" : "bg-slate-950 text-slate-300 border-slate-800 hover:bg-slate-800")
	}, opt.label)))), React.createElement("div", { className: "space-y-2 p-3 rounded-xl bg-slate-950/70 border border-slate-800" }, React.createElement("div", { className: "flex items-center justify-between flex-wrap gap-2" }, React.createElement("label", { className: "text-xs font-semibold text-slate-300" }, "Schedule"), React.createElement("div", { className: "flex gap-1.5" }, [{
		value: "interval",
		label: "Interval"
	}, {
		value: "cron",
		label: "5-Field Cron (Local Time)"
	}].map((opt) => React.createElement("button", {
		key: opt.value,
		type: "button",
		onClick: () => setCreateForm({
			...createForm,
			schedule_kind: opt.value
		}),
		className: "px-2.5 py-1 rounded-md text-xs font-medium border cursor-pointer transition-colors " + (createForm.schedule_kind === opt.value ? "bg-indigo-600 text-white border-indigo-500" : "bg-slate-900 text-slate-300 border-slate-700 hover:bg-slate-800")
	}, opt.label)))), createForm.schedule_kind === "interval" ? React.createElement("div", { className: "space-y-2" }, React.createElement("div", { className: "flex flex-wrap gap-1.5" }, [
		{
			label: "5m",
			min: 5
		},
		{
			label: "15m",
			min: 15
		},
		{
			label: "30m",
			min: 30
		},
		{
			label: "1h",
			min: 60
		},
		{
			label: "6h",
			min: 360
		},
		{
			label: "24h",
			min: 1440
		}
	].map((p) => React.createElement("button", {
		key: p.min,
		type: "button",
		onClick: () => setCreateForm({
			...createForm,
			interval_minutes: p.min
		}),
		className: "px-2 py-0.5 rounded text-[11px] font-mono border cursor-pointer " + (parseInt(createForm.interval_minutes, 10) === p.min ? "bg-indigo-600 text-white border-indigo-500" : "bg-slate-900 text-slate-300 border-slate-700 hover:bg-slate-800")
	}, p.label))), React.createElement("input", {
		type: "number",
		min: 1,
		max: 43200,
		className: "w-44 bg-slate-900 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
		value: createForm.interval_minutes,
		onChange: (e) => setCreateForm({
			...createForm,
			interval_minutes: e.target.value
		})
	})) : React.createElement("div", { className: "space-y-2" }, React.createElement("div", { className: "flex flex-wrap gap-1.5" }, [
		{
			label: "Hourly",
			expr: "0 * * * *"
		},
		{
			label: "Daily 09:00",
			expr: "0 9 * * *"
		},
		{
			label: "Weekdays 09:00",
			expr: "0 9 * * 1-5"
		},
		{
			label: "Every 30m",
			expr: "*/30 * * * *"
		}
	].map((p) => React.createElement("button", {
		key: p.expr,
		type: "button",
		onClick: () => setCreateForm({
			...createForm,
			cron_expr: p.expr
		}),
		className: "px-2 py-0.5 rounded text-[11px] border cursor-pointer " + (createForm.cron_expr === p.expr ? "bg-indigo-600 text-white border-indigo-500" : "bg-slate-900 text-slate-300 border-slate-700 hover:bg-slate-800")
	}, p.label))), React.createElement("input", {
		type: "text",
		placeholder: "min hour dom month dow (e.g. 0 9 * * 1-5)",
		className: "w-full bg-slate-900 border border-slate-800 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-200 outline-none focus:border-indigo-500",
		value: createForm.cron_expr,
		onChange: (e) => setCreateForm({
			...createForm,
			cron_expr: e.target.value
		})
	}))), (createForm.kind === "script" || createForm.kind === "both") && React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "Script Command / Path (bash -lc) *"), React.createElement("textarea", {
		rows: 3,
		placeholder: "e.g. .zerofactory/check-stale.sh  or  python3 scripts/check.py",
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-[11px] font-mono text-emerald-200 outline-none focus:border-indigo-500",
		value: createForm.script,
		onChange: (e) => setCreateForm({
			...createForm,
			script: e.target.value
		})
	}), createForm.kind === "both" && React.createElement("p", { className: "text-[10px] text-slate-400 m-0" }, "Exit 0 + non-empty stdout wakes LLM (passing <=32 KB stdout); exit 0 + empty stdout or exit 75 skips cleanly at 0 tokens; any other non-zero fails without waking LLM.")), (createForm.kind === "llm" || createForm.kind === "both") && React.createElement(React.Fragment, null, React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-semibold text-slate-300" }, "LLM Prompt Instructions *"), React.createElement("textarea", {
		rows: 4,
		placeholder: "Instructions for the Hermes agent (use {{script_output}} to position script output, or omit to append automatically)...",
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg p-2.5 text-[11px] font-mono text-slate-200 outline-none focus:border-indigo-500",
		value: createForm.prompt,
		onChange: (e) => setCreateForm({
			...createForm,
			prompt: e.target.value
		})
	})), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-2 gap-3" }, React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Agent Profile"), React.createElement("select", {
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
		value: createForm.profile,
		onChange: (e) => setCreateForm({
			...createForm,
			profile: e.target.value
		})
	}, [
		"zf-orchestrator",
		"zf-goldfish",
		"zf-builder",
		"zf-reviewer"
	].map((p) => React.createElement("option", {
		key: p,
		value: p
	}, p)))), React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Max Turns (optional)"), React.createElement("input", {
		type: "number",
		min: 1,
		max: 500,
		placeholder: "Global default",
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
		value: createForm.max_turns,
		onChange: (e) => setCreateForm({
			...createForm,
			max_turns: e.target.value
		})
	}))), React.createElement("p", { className: "text-[11px] text-slate-500" }, "LLM timeouts use the global Task Timeout & Inactivity Timeout settings.")), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-2 gap-3" }, React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Working Directory (optional)"), React.createElement("input", {
		type: "text",
		placeholder: "Defaults to board repo or ~/.zerofactory",
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-200 outline-none focus:border-indigo-500",
		value: createForm.workdir,
		onChange: (e) => setCreateForm({
			...createForm,
			workdir: e.target.value
		})
	})), (createForm.kind === "script" || createForm.kind === "both") && React.createElement("div", { className: "space-y-1" }, React.createElement("label", { className: "block text-xs font-medium text-slate-400" }, "Script Timeout (sec)"), React.createElement("input", {
		type: "number",
		min: 5,
		max: 1800,
		className: "w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-1.5 text-xs text-slate-200 outline-none focus:border-indigo-500",
		value: createForm.script_timeout_seconds,
		onChange: (e) => setCreateForm({
			...createForm,
			script_timeout_seconds: e.target.value
		})
	}))), React.createElement("label", { className: "inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer" }, React.createElement("input", {
		type: "checkbox",
		checked: Boolean(createForm.enabled),
		onChange: (e) => setCreateForm({
			...createForm,
			enabled: e.target.checked
		}),
		className: "h-4 w-4 rounded border-slate-700 bg-slate-950 text-emerald-600 cursor-pointer"
	}), "Start enabled (active immediately)")), React.createElement("div", { className: "px-5 py-3.5 bg-slate-950/80 border-t border-slate-800 flex items-center justify-end gap-2" }, React.createElement("button", {
		type: "button",
		disabled: creatingCron,
		onClick: () => setShowCreateModal(false),
		className: "px-3 py-1.5 rounded-lg text-xs font-medium text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 cursor-pointer disabled:opacity-50"
	}, "Cancel"), React.createElement("button", {
		type: "submit",
		disabled: creatingCron,
		className: "px-4 py-1.5 rounded-lg text-xs font-semibold text-white bg-emerald-600 hover:bg-emerald-500 cursor-pointer disabled:opacity-50"
	}, creatingCron ? "Creating..." : "✓ Create Custom Cron")))));
}
//#endregion
//#region dashboard/src/modals/AddMemoryModal.jsx
function AddMemoryModal(props) {
	const { showAddMemoryModal, setShowAddMemoryModal, newMemoryForm, setNewMemoryForm, handleCreateMemorySubmit, submittingMemory, selectedBoard, boards } = props;
	if (!showAddMemoryModal) return null;
	return React.createElement(Modal, {
		isOpen: showAddMemoryModal,
		onClose: () => setShowAddMemoryModal(false),
		onSubmit: handleCreateMemorySubmit,
		title: "Record Repository Memory",
		subtitle: "Persist decisions, conventions, and gotchas for " + (selectedBoard === "all" ? "all boards" : selectedBoard || "board"),
		icon: "🧠",
		maxWidth: "max-w-xl",
		footer: React.createElement(React.Fragment, null, React.createElement("button", {
			type: "button",
			className: "px-4 py-1.5 rounded-lg text-xs font-medium text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition-colors cursor-pointer",
			onClick: () => setShowAddMemoryModal(false)
		}, "Cancel"), React.createElement("button", {
			type: "submit",
			disabled: submittingMemory,
			className: "inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg text-xs font-medium text-white bg-indigo-600 hover:bg-indigo-500 transition-colors cursor-pointer shadow-xs shadow-indigo-600/30 disabled:opacity-50"
		}, submittingMemory && React.createElement("span", { className: "zfk-spinning" }, "⏳"), "Save Memory"))
	}, (selectedBoard === "all" || !selectedBoard) && boards && boards.length > 0 && React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-medium text-slate-300" }, "Target Board *"), React.createElement("select", {
		className: "w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-indigo-500 cursor-pointer",
		value: newMemoryForm.board_slug || (boards[0] ? boards[0].slug : ""),
		onChange: (e) => setNewMemoryForm({
			...newMemoryForm,
			board_slug: e.target.value
		})
	}, boards.map((b) => React.createElement("option", {
		key: b.slug,
		value: b.slug
	}, b.slug)))), React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-medium text-slate-300" }, "Category"), React.createElement("select", {
		className: "w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-indigo-500 cursor-pointer",
		value: newMemoryForm.category,
		onChange: (e) => setNewMemoryForm({
			...newMemoryForm,
			category: e.target.value
		})
	}, React.createElement("option", { value: "convention" }, "📐 Convention (Architecture / Style / Code Rules)"), React.createElement("option", { value: "gotcha" }, "⚠️ Gotcha (Pitfall / Bug to Avoid)"), React.createElement("option", { value: "decision" }, "💡 Decision (Key Architectural Decision)"), React.createElement("option", { value: "rejected_path" }, "🚫 Rejected Path (Alternative Tried & Discarded)"), React.createElement("option", { value: "general" }, "📝 General Knowledge"))), React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-medium text-slate-300" }, "Memory / Knowledge Content *"), React.createElement("textarea", {
		required: true,
		rows: 4,
		placeholder: "e.g. Always run 'python3 -m unittest test_plugin.py' before marking tasks done, as SQLite cascade triggers are verified there.",
		className: "w-full bg-slate-800 border border-slate-700 rounded-lg p-3 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-indigo-500 resize-none font-sans",
		value: newMemoryForm.content,
		onChange: (e) => setNewMemoryForm({
			...newMemoryForm,
			content: e.target.value
		})
	})), React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-medium text-slate-300" }, "Tags (comma-separated)"), React.createElement("input", {
		type: "text",
		placeholder: "sqlite, tests, git, caching",
		className: "w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-indigo-500",
		value: newMemoryForm.tags,
		onChange: (e) => setNewMemoryForm({
			...newMemoryForm,
			tags: e.target.value
		})
	})), React.createElement("div", { className: "grid grid-cols-1 sm:grid-cols-2 gap-3" }, React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-medium text-slate-300" }, "Author"), React.createElement("input", {
		type: "text",
		placeholder: "user",
		className: "w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-indigo-500",
		value: newMemoryForm.author,
		onChange: (e) => setNewMemoryForm({
			...newMemoryForm,
			author: e.target.value
		})
	})), React.createElement("div", { className: "space-y-1.5" }, React.createElement("label", { className: "block text-xs font-medium text-slate-300" }, "Related Task ID (Optional)"), React.createElement("input", {
		type: "text",
		placeholder: "zf-xxxxxxxx",
		className: "w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-indigo-500 font-mono",
		value: newMemoryForm.task_id || "",
		onChange: (e) => setNewMemoryForm({
			...newMemoryForm,
			task_id: e.target.value
		})
	}))));
}
//#endregion
//#region dashboard/src/App.jsx
var DEFAULT_SETTINGS_FORM = {
	max_active_tasks: 10,
	max_concurrent_llm_workers: 10,
	max_turns: 100,
	done_archive_days: 7,
	task_timeout_seconds: 3600,
	inactivity_timeout_seconds: 900,
	precommit_timeout_seconds: 300,
	auto_record_memory: true,
	auto_create_github_issues: false,
	auto_start_dispatcher: false
};
function extractSettingsForm(src = {}) {
	return {
		max_active_tasks: src.max_active_tasks ?? 10,
		max_concurrent_llm_workers: src.max_concurrent_llm_workers ?? 10,
		max_turns: src.max_turns ?? 100,
		done_archive_days: src.done_archive_days ?? 7,
		task_timeout_seconds: src.task_timeout_seconds ?? 3600,
		inactivity_timeout_seconds: src.inactivity_timeout_seconds ?? 900,
		precommit_timeout_seconds: src.precommit_timeout_seconds ?? 300,
		auto_record_memory: src.auto_record_memory ?? true,
		auto_create_github_issues: Boolean(src.auto_create_github_issues),
		auto_start_dispatcher: Boolean(src.auto_start_dispatcher)
	};
}
function areSettingsEqual(a, b) {
	const numKeys = [
		"max_active_tasks",
		"max_concurrent_llm_workers",
		"max_turns",
		"done_archive_days",
		"task_timeout_seconds",
		"inactivity_timeout_seconds",
		"precommit_timeout_seconds"
	];
	const boolKeys = [
		"auto_record_memory",
		"auto_create_github_issues",
		"auto_start_dispatcher"
	];
	for (const k of numKeys) if (String(a[k] ?? "") !== String(b[k] ?? "")) return false;
	for (const k of boolKeys) if (Boolean(a[k]) !== Boolean(b[k])) return false;
	return true;
}
function ZeroFactoryKanbanApp() {
	const [boards, setBoards] = useState([]);
	const [selectedBoard, setSelectedBoard] = useState("all");
	const boardsRef = useRef(boards);
	boardsRef.current = boards;
	const selectedBoardRef = useRef(selectedBoard);
	selectedBoardRef.current = selectedBoard;
	const [tasks, setTasks] = useState([]);
	const [stats, setStats] = useState(null);
	const [loading, setLoading] = useState(true);
	const [searchQuery, setSearchQuery] = useState("");
	const [assigneeFilter, setAssigneeFilter] = useState("all");
	const [priorityFilter, setPriorityFilter] = useState("all");
	const [prFilter, setPrFilter] = useState("all");
	const [autoRefresh, setAutoRefresh] = useState(true);
	const [isDispatching, setIsDispatching] = useState(false);
	const [dragOverCol, setDragOverCol] = useState(null);
	const [toast, setToast] = useState(null);
	const [selectedTask, setSelectedTask] = useState(null);
	const [showNewTaskModal, setShowNewTaskModal] = useState(false);
	const [showNewBoardModal, setShowNewBoardModal] = useState(false);
	const [showEditBoardModal, setShowEditBoardModal] = useState(false);
	const [settingsForm, setSettingsForm] = useState(DEFAULT_SETTINGS_FORM);
	const [savedSettings, setSavedSettings] = useState(DEFAULT_SETTINGS_FORM);
	const hasUnsavedSettings = useMemo(() => !areSettingsEqual(settingsForm, savedSettings), [settingsForm, savedSettings]);
	const hasUnsavedSettingsRef = useRef(hasUnsavedSettings);
	hasUnsavedSettingsRef.current = hasUnsavedSettings;
	const [isSavingSettings, setIsSavingSettings] = useState(false);
	const [isSyncingProfiles, setIsSyncingProfiles] = useState(false);
	const [syncProfilesResult, setSyncProfilesResult] = useState(null);
	const [syncForce, setSyncForce] = useState(false);
	const [overviewSummaryEnabled, setOverviewSummaryEnabled] = useState(true);
	const [sessionAnalyticsEnabled, setSessionAnalyticsEnabled] = useState(false);
	const [latestOverviewSummary, setLatestOverviewSummary] = useState(null);
	const [overviewSummaryExpanded, setOverviewSummaryExpanded] = useState(false);
	const [analyticsImprovements, setAnalyticsImprovements] = useState(null);
	const [analyticsExpanded, setAnalyticsExpanded] = useState(false);
	const [summaries, setSummaries] = useState([]);
	const [summariesTotal, setSummariesTotal] = useState(0);
	const [summariesLoading, setSummariesLoading] = useState(false);
	const [summaryKindFilter, setSummaryKindFilter] = useState("all");
	const [isRunningOverview, setIsRunningOverview] = useState(false);
	const [isRunningAnalytics, setIsRunningAnalytics] = useState(false);
	const [activeAnalyticsTasks, setActiveAnalyticsTasks] = useState([]);
	const [cronJobs, setCronJobs] = useState([]);
	const [cronSchedulerEnabled, setCronSchedulerEnabled] = useState(true);
	const [loadingCron, setLoadingCron] = useState(false);
	const [cronFilterTab, setCronFilterTab] = useState("all");
	const [runningCronId, setRunningCronId] = useState(null);
	const [editingCronId, setEditingCronId] = useState(null);
	const [cronEditForms, setCronEditForms] = useState({});
	const [cronSearchQuery, setCronSearchQuery] = useState("");
	const [cronSummary, setCronSummary] = useState(null);
	const [isSummarizingCron, setIsSummarizingCron] = useState(false);
	const [newCommentText, setNewCommentText] = useState("");
	const [activeView, setActiveViewState] = useState("board");
	const activeViewRef = useRef(activeView);
	activeViewRef.current = activeView;
	const [previousView, setPreviousView] = useState("board");
	const setActiveView = useCallback((nextView) => {
		const curr = activeViewRef.current;
		const normalizeTab = (v) => v === "sessions" || v === "activities" ? "agents" : v;
		if (nextView === "instructions") {
			if (curr !== "instructions") setPreviousView(normalizeTab(curr));
		} else setPreviousView(normalizeTab(nextView));
		setActiveViewState(nextView);
	}, []);
	const handleToggleGuide = useCallback(() => {
		if (activeViewRef.current === "instructions") setActiveViewState(previousView || "board");
		else setActiveView("instructions");
	}, [previousView, setActiveView]);
	const [instructionTab, setInstructionTab] = useState("overview");
	const handleOpenScheduledAutomationGuide = useCallback(() => {
		setInstructionTab("crons");
		setActiveView("instructions");
	}, [setActiveView]);
	const [selectedSessionIdx, setSelectedSessionIdx] = useState(0);
	const SPECIALIST_IDS = [
		"zf-orchestrator",
		"zf-goldfish",
		"zf-builder",
		"zf-reviewer"
	];
	const [selectedAgent, setSelectedAgent] = useState("all");
	const [sessionsList, setSessionsList] = useState([]);
	const [sessionsLoading, setSessionsLoading] = useState(false);
	const [sessionsStatusFilter, setSessionsStatusFilter] = useState("all");
	const [sessionsSearchQuery, setSessionsSearchQuery] = useState("");
	const [stoppingSessionId, setStoppingSessionId] = useState(null);
	const [agentsList, setAgentsList] = useState([]);
	const [agentsLoading, setAgentsLoading] = useState(false);
	const [agentsSubTab, setAgentsSubTab] = useState("sessions");
	const [boardMemories, setBoardMemories] = useState([]);
	const [memoriesLoading, setMemoriesLoading] = useState(false);
	const [memoriesLoadingMore, setMemoriesLoadingMore] = useState(false);
	const [memoriesTotal, setMemoriesTotal] = useState(0);
	const [memoryCategoryCounts, setMemoryCategoryCounts] = useState(null);
	const [memoryStatusCounts, setMemoryStatusCounts] = useState(null);
	const [memoryStatusFilter, setMemoryStatusFilter] = useState("active");
	const [memoryCategoryFilter, setMemoryCategoryFilter] = useState("all");
	const [memorySearchQuery, setMemorySearchQuery] = useState("");
	const memoryStatusFilterRef = useRef("active");
	memoryStatusFilterRef.current = memoryStatusFilter;
	const memoryCategoryFilterRef = useRef("all");
	memoryCategoryFilterRef.current = memoryCategoryFilter;
	const memorySearchQueryRef = useRef("");
	memorySearchQueryRef.current = memorySearchQuery;
	const [showAddMemoryModal, setShowAddMemoryModal] = useState(false);
	const [newMemoryForm, setNewMemoryForm] = useState({
		category: "general",
		content: "",
		tags: "",
		author: "user",
		task_id: ""
	});
	const [submittingMemory, setSubmittingMemory] = useState(false);
	const [activities, setActivities] = useState([]);
	const [activitiesTotal, setActivitiesTotal] = useState(0);
	const [activitiesStats, setActivitiesStats] = useState(null);
	const [activitiesFilterOptions, setActivitiesFilterOptions] = useState({
		actors: [],
		actions: [],
		boards: [],
		assignees: []
	});
	const [activitiesLoading, setActivitiesLoading] = useState(false);
	const [activityActorFilter, setActivityActorFilter] = useState("all");
	const [activityActionFilter, setActivityActionFilter] = useState("all");
	const [activitySearchQuery, setActivitySearchQuery] = useState("");
	const [activityPage, setActivityPage] = useState(0);
	const [activityLimit] = useState(15);
	const [expandedActivityId, setExpandedActivityId] = useState(null);
	const handleSelectSpecialist = useCallback((agentId, opts = {}) => {
		if (Boolean(opts.exact)) {
			const next = agentId || "all";
			setSelectedAgent(next);
			setActivityActorFilter(next);
			setActivityPage(0);
			return;
		}
		if (agentsSubTab === "memory") {
			setAgentsSubTab("sessions");
			setSelectedAgent(agentId);
			setActivityActorFilter(agentId);
			setActivityPage(0);
			return;
		}
		setSelectedAgent((prev) => {
			const next = prev === agentId ? "all" : agentId;
			setActivityActorFilter(next);
			setActivityPage(0);
			return next;
		});
	}, [agentsSubTab]);
	const handleActivityActorChange = useCallback((actor) => {
		const next = actor || "all";
		setActivityActorFilter(next);
		setActivityPage(0);
		if (next === "all" || SPECIALIST_IDS.includes(next)) setSelectedAgent(next);
		else setSelectedAgent("all");
	}, []);
	const [newTaskForm, setNewTaskForm] = useState({
		title: "",
		description: "",
		status: "triage",
		priority: "P2",
		assignee: "unassigned",
		tenant: "",
		pr_url: "",
		board_slug: "",
		repo_alias: "",
		target_repos: []
	});
	const [newBoardForm, setNewBoardForm] = useState({
		slug: "",
		git_url: "",
		description: "",
		target_branch: "main",
		repositories: [{
			repo_alias: "",
			git_url: "",
			target_branch: "main",
			additional_reviewer_usernames: ""
		}],
		architecture: "",
		max_concurrent_running: 1,
		auto_record_memory: true,
		automerge: false,
		quality_mode: "default",
		auto_egm_enabled: false,
		skip_ci_commits: false,
		enabled: true,
		additional_reviewer_usernames: "",
		auto_setup_precommit: true,
		auto_setup_prestart: false
	});
	const [editBoardForm, setEditBoardForm] = useState({
		slug: "",
		git_url: "",
		description: "",
		target_branch: "main",
		architecture: "",
		repositories: [],
		max_concurrent_running: 1,
		auto_record_memory: true,
		automerge: false,
		quality_mode: "default",
		auto_egm_enabled: false,
		skip_ci_commits: false,
		enabled: true,
		additional_reviewer_usernames: ""
	});
	const [precommitStatus, setPrecommitStatus] = useState(null);
	const [precommitStatuses, setPrecommitStatuses] = useState({});
	const [isLoadingPrecommit, setIsLoadingPrecommit] = useState(false);
	const [isSettingUpPrecommit, setIsSettingUpPrecommit] = useState(false);
	const [prestartStatus, setPrestartStatus] = useState(null);
	const [prestartStatuses, setPrestartStatuses] = useState({});
	const [isLoadingPrestart, setIsLoadingPrestart] = useState(false);
	const [isSettingUpPrestart, setIsSettingUpPrestart] = useState(false);
	const [openwikiStatus, setOpenwikiStatus] = useState(null);
	const [openwikiStatuses, setOpenwikiStatuses] = useState({});
	const [isLoadingOpenwiki, setIsLoadingOpenwiki] = useState(false);
	const [isSettingUpOpenwiki, setIsSettingUpOpenwiki] = useState(false);
	const [ghIssuesStatus, setGhIssuesStatus] = useState(null);
	const [ghIssuesStatuses, setGhIssuesStatuses] = useState({});
	const [isLoadingGhIssues, setIsLoadingGhIssues] = useState(false);
	const [isSettingUpGhIssues, setIsSettingUpGhIssues] = useState(false);
	const [isSyncingIssues, setIsSyncingIssues] = useState(false);
	const [setupStatus, setSetupStatus] = useState(null);
	const [isTogglingDispatcher, setIsTogglingDispatcher] = useState(false);
	const loadSetupStatus = useCallback(async () => {
		try {
			const res = await fetchJSON(API_BASE + "/setup/status");
			if (res && res.ok) setSetupStatus(res);
		} catch (e) {}
	}, [fetchJSON]);
	const [createBoardError, setCreateBoardError] = useState("");
	const [isSubmittingBoard, setIsSubmittingBoard] = useState(false);
	const [isSubmittingTask, setIsSubmittingTask] = useState(false);
	const [isTestingClone, setIsTestingClone] = useState(false);
	const [cloneTestResult, setCloneTestResult] = useState(null);
	const handleOpenNewBoardModal = () => {
		setCreateBoardError("");
		setCloneTestResult(null);
		setNewBoardForm({
			git_url: "",
			description: "",
			target_branch: "",
			max_concurrent_running: 1,
			auto_record_memory: true,
			automerge: false,
			quality_mode: "default",
			additional_reviewer_usernames: "",
			auto_setup_precommit: true,
			auto_setup_prestart: false
		});
		setShowNewBoardModal(true);
	};
	const loadSettings = useCallback(async ({ force = false } = {}) => {
		try {
			const data = await fetchJSON(API_BASE + "/settings");
			if (data && data.settings) {
				const isCronEnabled = data.settings.enable_cron_scheduler ?? true;
				const next = extractSettingsForm(data.settings);
				setSavedSettings(next);
				if (force || !hasUnsavedSettingsRef.current) setSettingsForm(next);
				setCronSchedulerEnabled(isCronEnabled);
			}
		} catch (e) {
			console.error("Failed to load settings", e);
		}
	}, []);
	const handleResetSettings = useCallback(() => {
		setSettingsForm(savedSettings);
	}, [savedSettings]);
	const handleSaveSettings = async (e) => {
		if (e && e.preventDefault) e.preventDefault();
		setIsSavingSettings(true);
		try {
			const payload = {
				max_active_tasks: Math.max(1, parseInt(settingsForm.max_active_tasks, 10) || 10),
				max_concurrent_llm_workers: Math.max(1, parseInt(settingsForm.max_concurrent_llm_workers, 10) || 10),
				max_turns: Math.max(1, parseInt(settingsForm.max_turns, 10) || 100),
				done_archive_days: Math.max(0, Number.isNaN(parseInt(settingsForm.done_archive_days, 10)) ? 7 : parseInt(settingsForm.done_archive_days, 10)),
				task_timeout_seconds: Math.max(1, parseInt(settingsForm.task_timeout_seconds, 10) || 3600),
				inactivity_timeout_seconds: Math.max(1, parseInt(settingsForm.inactivity_timeout_seconds, 10) || 900),
				precommit_timeout_seconds: Math.max(1, parseInt(settingsForm.precommit_timeout_seconds, 10) || 300),
				auto_record_memory: Boolean(settingsForm.auto_record_memory !== false),
				auto_create_github_issues: Boolean(settingsForm.auto_create_github_issues),
				auto_start_dispatcher: Boolean(settingsForm.auto_start_dispatcher)
			};
			const res = await fetchJSON(API_BASE + "/settings", {
				method: "PATCH",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify(payload)
			});
			if (res && res.settings) {
				const next = extractSettingsForm(res.settings);
				setSavedSettings(next);
				setSettingsForm(next);
			}
			loadLatestOverviewSummary(selectedBoardRef.current);
			loadCronJobs();
			showToast("Global settings saved successfully!", "success");
		} catch (err) {
			showToast("Failed to save settings: " + (err.message || String(err)), "error");
		} finally {
			setIsSavingSettings(false);
		}
	};
	const handleSyncProfiles = async () => {
		setIsSyncingProfiles(true);
		setSyncProfilesResult(null);
		try {
			const queryParams = syncForce ? "?force=true" : "";
			const res = await fetchJSON(API_BASE + "/settings/profiles/sync" + queryParams, { method: "POST" });
			if (res && res.ok) {
				const detail = res.result;
				let msg = res.message || "Profiles synced successfully!";
				if (detail) {
					const parts = [];
					if (detail.updated && detail.updated.length) parts.push("Updated: " + detail.updated.join(", "));
					if (detail.created && detail.created.length) parts.push("Created: " + detail.created.join(", "));
					if (detail.existing && detail.existing.length) parts.push("Verified: " + detail.existing.join(", "));
					if (parts.length) msg = parts.join(" | ");
				}
				setSyncProfilesResult({
					ok: true,
					message: msg
				});
				showToast("Agent profiles synchronized successfully!", "success");
				loadSetupStatus();
			} else {
				const errMsg = res && res.error || "Failed to sync profiles";
				setSyncProfilesResult({
					ok: false,
					message: errMsg
				});
				showToast(errMsg, "error");
			}
		} catch (err) {
			const errMsg = err.message || String(err);
			setSyncProfilesResult({
				ok: false,
				message: errMsg
			});
			showToast("Error syncing profiles: " + errMsg, "error");
		} finally {
			setIsSyncingProfiles(false);
		}
	};
	const toastTimerRef = useRef(null);
	const showToast = useCallback((msg, type = "info") => {
		if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
		setToast({
			message: msg,
			msg,
			type
		});
		toastTimerRef.current = setTimeout(() => {
			setToast(null);
			toastTimerRef.current = null;
		}, 3500);
	}, []);
	const loadLatestOverviewSummary = useCallback(async (board = selectedBoardRef.current) => {
		try {
			const q = board && board !== "all" ? "?board=" + encodeURIComponent(board) : "";
			const res = await fetchJSON(API_BASE + "/summaries/latest" + q);
			if (res && res.ok) {
				setOverviewSummaryEnabled(res.enabled !== false);
				setLatestOverviewSummary(res.report || null);
				setAnalyticsImprovements(res.analytics_improvements || null);
			}
		} catch (e) {
			console.error("Failed to load latest overview summary", e);
		}
	}, []);
	const loadSummaries = useCallback(async (board = selectedBoardRef.current) => {
		setSummariesLoading(true);
		try {
			const params = new URLSearchParams({
				kind: "all",
				limit: "30",
				offset: "0"
			});
			if (board && board !== "all") params.set("board", board);
			const res = await fetchJSON(API_BASE + "/summaries?" + params.toString());
			if (res && res.ok) {
				setSummaries(Array.isArray(res.reports) ? res.reports : []);
				setSummariesTotal(typeof res.total === "number" ? res.total : 0);
				setActiveAnalyticsTasks(Array.isArray(res.active_analytics_tasks) ? res.active_analytics_tasks : []);
				if (typeof res.overview_summary_enabled === "boolean") setOverviewSummaryEnabled(res.overview_summary_enabled);
				if (typeof res.session_analytics_enabled === "boolean") setSessionAnalyticsEnabled(res.session_analytics_enabled);
				if (res.latest_overview) setLatestOverviewSummary(res.latest_overview);
			}
		} catch (e) {
			console.error("Failed to load summaries", e);
		} finally {
			setSummariesLoading(false);
		}
	}, []);
	const handleRunOverviewSummary = useCallback(async () => {
		setIsRunningOverview(true);
		try {
			const res = await fetchJSON(API_BASE + "/summaries/overview/run", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({})
			});
			if (res && res.ok) {
				showToast(res.message || "Overview summary updated (0 tokens)", "success");
				await loadLatestOverviewSummary(selectedBoardRef.current);
				await loadSummaries(selectedBoardRef.current);
			} else showToast("Failed to run overview summary", "error");
		} catch (err) {
			showToast("Overview summary failed: " + (err.message || String(err)), "error");
		} finally {
			setIsRunningOverview(false);
		}
	}, [
		loadLatestOverviewSummary,
		loadSummaries,
		showToast
	]);
	const handleRequestFeatureFromFinding = useCallback(async (finding, boardSlug = null) => {
		if (!finding || !finding.title) return;
		const bodyLines = [];
		if (finding.problem) bodyLines.push("**Problem:** " + finding.problem);
		if (finding.evidence) bodyLines.push("**Evidence:** " + finding.evidence);
		if (finding.suggested_fix) bodyLines.push("**Suggested Improvement:** " + finding.suggested_fix);
		try {
			const res = await fetchJSON(API_BASE + "/summaries/analytics/request-feature", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({
					title: finding.title,
					body: bodyLines.join("\n\n") || finding.title,
					board_slug: boardSlug && boardSlug !== "all" ? boardSlug : null,
					create_issue: true
				})
			});
			if (res && res.ok) {
				if (res.issue_url) showToast((res.duplicate ? "Feature already tracked: " : "Feature request filed: ") + res.issue_url, res.duplicate ? "info" : "success");
				else showToast(res.message || "Feature request recorded", "info");
			} else showToast("Feature request failed: " + (res && (res.detail || res.error) || "Unknown error"), "error");
		} catch (err) {
			showToast("Feature request failed: " + (err.message || String(err)), "error");
		}
	}, [showToast]);
	const handleCreateTaskFromFinding = useCallback((finding) => {
		if (!finding) return;
		const activeBoards = (boardsRef.current || []).filter((b) => b.enabled !== false);
		let targetBoard = "";
		if (finding.scope === "board" && finding.board_slug && activeBoards.some((b) => b.slug === finding.board_slug)) targetBoard = finding.board_slug;
		else if (finding.scope === "platform" && activeBoards.some((b) => b.slug === "zerofactory")) targetBoard = "zerofactory";
		else if (selectedBoardRef.current && selectedBoardRef.current !== "all") targetBoard = selectedBoardRef.current;
		else if (activeBoards.length > 0) targetBoard = activeBoards[0].slug;
		const descLines = [];
		if (finding.problem) descLines.push("## Problem\n" + finding.problem);
		if (finding.evidence) descLines.push("## Evidence\n" + finding.evidence);
		if (finding.suggested_fix) descLines.push("## Suggested Fix\n" + finding.suggested_fix);
		if (finding.task_ids && finding.task_ids.length) descLines.push("## Related Tasks\n" + finding.task_ids.map((id) => "- " + id).join("\n"));
		if (finding.session_ids && finding.session_ids.length) descLines.push("## Related Sessions\n" + finding.session_ids.map((id) => "- `" + id + "`").join("\n"));
		setNewTaskForm((prev) => ({
			...prev,
			title: finding.title || "",
			description: descLines.join("\n\n"),
			priority: "P3",
			status: "triage",
			board_slug: targetBoard
		}));
		setShowNewTaskModal(true);
	}, []);
	const handleToggleHeaderSummary = useCallback(() => {
		if (activeViewRef.current === "board") setOverviewSummaryExpanded((prev) => !prev);
		else {
			setActiveView("board");
			setOverviewSummaryExpanded(true);
		}
	}, [setActiveView]);
	const [confirmDialogState, setConfirmDialogState] = useState(null);
	const confirmResolverRef = useRef(null);
	const openDialog = useCallback((opts) => {
		return new Promise((resolve) => {
			confirmResolverRef.current = resolve;
			setConfirmDialogState(opts);
		});
	}, []);
	const confirmAction = useCallback((opts) => openDialog({
		mode: "confirm",
		...opts
	}), [openDialog]);
	const promptAction = useCallback((opts) => openDialog({
		mode: "prompt",
		...opts
	}), [openDialog]);
	const handleResolveDialog = useCallback((result) => {
		const resolve = confirmResolverRef.current;
		confirmResolverRef.current = null;
		setConfirmDialogState(null);
		if (resolve) resolve(result);
	}, []);
	const loadBoards = useCallback(async () => {
		try {
			const data = await fetchJSON(API_BASE + "/boards");
			if (data && data.boards) {
				setBoards(data.boards);
				if (data.boards.length > 0) setSelectedBoard((prev) => {
					if (prev === "all") return "all";
					if (prev && data.boards.some((b) => b.slug === prev)) return prev;
					return "all";
				});
				else {
					setSelectedBoard("");
					setTasks([]);
					setStats(null);
					setShowNewBoardModal(true);
				}
			}
		} catch (err) {
			console.error("Failed to fetch boards:", err);
		}
	}, [fetchJSON]);
	const loadPrecommitStatus = useCallback(async (boardSlug, repoAlias) => {
		const bSlug = typeof boardSlug === "string" && boardSlug ? boardSlug : selectedBoardRef.current;
		if (!bSlug || bSlug === "all") {
			setPrecommitStatus(null);
			return;
		}
		setIsLoadingPrecommit(true);
		try {
			const res = await fetchJSON(repoAlias ? API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/repositories/" + encodeURIComponent(repoAlias) + "/precommit-status" : API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/precommit-status");
			if (res && res.ok) {
				if (!repoAlias) setPrecommitStatus(res);
				const alias = repoAlias || res.repo_alias;
				if (alias) setPrecommitStatuses((prev) => ({
					...prev,
					[alias]: res
				}));
			} else if (!repoAlias) setPrecommitStatus(null);
		} catch (err) {
			if (!repoAlias) setPrecommitStatus(null);
		} finally {
			setIsLoadingPrecommit(false);
		}
	}, [fetchJSON]);
	const handleTriggerPrecommitSetup = async (boardSlug, repoAlias) => {
		const bSlug = typeof boardSlug === "string" && boardSlug ? boardSlug : selectedBoard;
		if (!bSlug || bSlug === "all") return;
		setIsSettingUpPrecommit(true);
		try {
			const res = await fetchJSON(repoAlias ? API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/repositories/" + encodeURIComponent(repoAlias) + "/setup-precommit" : API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/setup-precommit", { method: "POST" });
			if (res && res.ok) {
				showToast(res.message || "Created setup task for .zerofactory/precommit.sh!", "success");
				await Promise.all([loadPrecommitStatus(bSlug, repoAlias), loadTasksAndStats(bSlug)]);
			} else showToast(res && (res.detail || res.error || res.message) || "Failed to trigger precommit setup", "error");
		} catch (err) {
			showToast("Error initiating setup: " + (err.message || String(err)), "error");
		} finally {
			setIsSettingUpPrecommit(false);
		}
	};
	const loadPrestartStatus = useCallback(async (boardSlug, repoAlias) => {
		const bSlug = typeof boardSlug === "string" && boardSlug ? boardSlug : selectedBoardRef.current;
		if (!bSlug || bSlug === "all") {
			setPrestartStatus(null);
			return;
		}
		setIsLoadingPrestart(true);
		try {
			const res = await fetchJSON(repoAlias ? API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/repositories/" + encodeURIComponent(repoAlias) + "/prestart-status" : API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/prestart-status");
			if (res && res.ok) {
				if (!repoAlias) setPrestartStatus(res);
				const alias = repoAlias || res.repo_alias;
				if (alias) setPrestartStatuses((prev) => ({
					...prev,
					[alias]: res
				}));
			} else if (!repoAlias) setPrestartStatus(null);
		} catch (err) {
			if (!repoAlias) setPrestartStatus(null);
		} finally {
			setIsLoadingPrestart(false);
		}
	}, [fetchJSON]);
	const handleTriggerPrestartSetup = async (boardSlug, repoAlias) => {
		const bSlug = typeof boardSlug === "string" && boardSlug ? boardSlug : selectedBoard;
		if (!bSlug || bSlug === "all") return;
		setIsSettingUpPrestart(true);
		try {
			const res = await fetchJSON(repoAlias ? API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/repositories/" + encodeURIComponent(repoAlias) + "/setup-prestart" : API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/setup-prestart", { method: "POST" });
			if (res && res.ok) {
				showToast(res.message || "Created setup task for .zerofactory/prestart.sh!", "success");
				await Promise.all([loadPrestartStatus(bSlug, repoAlias), loadTasksAndStats(bSlug)]);
			} else showToast(res && (res.detail || res.error || res.message) || "Failed to trigger prestart setup", "error");
		} catch (err) {
			showToast("Error initiating setup: " + (err.message || String(err)), "error");
		} finally {
			setIsSettingUpPrestart(false);
		}
	};
	const loadOpenwikiStatus = useCallback(async (boardSlug, repoAlias) => {
		const bSlug = typeof boardSlug === "string" && boardSlug ? boardSlug : selectedBoardRef.current;
		if (!bSlug || bSlug === "all") {
			setOpenwikiStatus(null);
			return;
		}
		setIsLoadingOpenwiki(true);
		try {
			const res = await fetchJSON(repoAlias ? API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/repositories/" + encodeURIComponent(repoAlias) + "/openwiki-status" : API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/openwiki-status");
			if (res && res.ok) {
				if (!repoAlias) setOpenwikiStatus(res);
				const alias = repoAlias || res.repo_alias;
				if (alias) setOpenwikiStatuses((prev) => ({
					...prev,
					[alias]: res
				}));
			} else if (!repoAlias) setOpenwikiStatus(null);
		} catch (err) {
			if (!repoAlias) setOpenwikiStatus(null);
		} finally {
			setIsLoadingOpenwiki(false);
		}
	}, [fetchJSON]);
	const handleTriggerOpenwikiSetup = async (boardSlug, repoAlias) => {
		const bSlug = typeof boardSlug === "string" && boardSlug ? boardSlug : selectedBoard;
		if (!bSlug || bSlug === "all") return;
		setIsSettingUpOpenwiki(true);
		try {
			const res = await fetchJSON(repoAlias ? API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/repositories/" + encodeURIComponent(repoAlias) + "/setup-openwiki" : API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/setup-openwiki", { method: "POST" });
			if (res && res.ok) {
				showToast(res.message || "Created setup task for OpenWiki!", "success");
				await Promise.all([loadOpenwikiStatus(bSlug, repoAlias), loadTasksAndStats(bSlug)]);
			} else showToast(res && (res.detail || res.error || res.message) || "Failed to trigger OpenWiki setup", "error");
		} catch (err) {
			showToast("Error initiating setup: " + (err.message || String(err)), "error");
		} finally {
			setIsSettingUpOpenwiki(false);
		}
	};
	const loadGhIssuesStatus = useCallback(async (boardSlug, repoAlias) => {
		const bSlug = typeof boardSlug === "string" && boardSlug ? boardSlug : selectedBoardRef.current;
		if (!bSlug || bSlug === "all") {
			setGhIssuesStatus(null);
			return;
		}
		setIsLoadingGhIssues(true);
		try {
			const res = await fetchJSON(repoAlias ? API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/repositories/" + encodeURIComponent(repoAlias) + "/gh-issues-status" : API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/gh-issues-status");
			if (res && res.ok) {
				if (!repoAlias) setGhIssuesStatus(res);
				const alias = repoAlias || res.repo_alias;
				if (alias) setGhIssuesStatuses((prev) => ({
					...prev,
					[alias]: res
				}));
			} else if (!repoAlias) setGhIssuesStatus(null);
		} catch (err) {
			if (!repoAlias) setGhIssuesStatus(null);
		} finally {
			setIsLoadingGhIssues(false);
		}
	}, [fetchJSON]);
	const handleTriggerGhIssuesSetup = async (boardSlug, repoAlias) => {
		const bSlug = typeof boardSlug === "string" && boardSlug ? boardSlug : selectedBoard;
		if (!bSlug || bSlug === "all") return;
		setIsSettingUpGhIssues(true);
		try {
			const res = await fetchJSON(repoAlias ? API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/repositories/" + encodeURIComponent(repoAlias) + "/setup-gh-issues" : API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/setup-gh-issues", { method: "POST" });
			if (res && res.ok) {
				showToast(res.message || "Created setup task for GitHub Issue templates & labels!", "success");
				await Promise.all([loadGhIssuesStatus(bSlug, repoAlias), loadTasksAndStats(bSlug)]);
			} else showToast(res && (res.detail || res.error || res.message) || "Failed to trigger GitHub issues setup", "error");
		} catch (err) {
			showToast("Error initiating setup: " + (err.message || String(err)), "error");
		} finally {
			setIsSettingUpGhIssues(false);
		}
	};
	const handleSyncIssues = async (boardSlug) => {
		const bSlug = typeof boardSlug === "string" && boardSlug ? boardSlug : selectedBoard;
		if (!bSlug || bSlug === "all") {
			showToast("Please select a specific board to sync issues", "info");
			return;
		}
		setIsSyncingIssues(true);
		try {
			const res = await fetchJSON(API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/sync-gh-issues", { method: "POST" });
			if (res && res.ok) {
				showToast(res.message || `Synced ${res.imported_count || 0} issues!`, "success");
				await loadTasksAndStats(bSlug);
			} else showToast(res && (res.detail || res.error || res.message) || "Failed to sync GitHub issues", "error");
		} catch (err) {
			showToast("Error syncing issues: " + (err.message || String(err)), "error");
		} finally {
			setIsSyncingIssues(false);
		}
	};
	const loadTasksAndStats = useCallback(async (boardSlug) => {
		const bSlug = typeof boardSlug === "string" && boardSlug ? boardSlug : selectedBoardRef.current;
		if (!bSlug) {
			setLoading(false);
			setTasks([]);
			setStats(null);
			return;
		}
		try {
			const bParam = bSlug && bSlug !== "all" ? "?board=" + encodeURIComponent(bSlug) : "";
			const [tasksData, statsData] = await Promise.all([fetchJSON(API_BASE + "/tasks" + bParam), fetchJSON(API_BASE + "/stats" + bParam)]);
			if (tasksData && tasksData.tasks) setTasks(tasksData.tasks);
			if (statsData) setStats(statsData);
			if (bSlug && bSlug !== "all") {
				loadPrecommitStatus(bSlug);
				loadPrestartStatus(bSlug);
				loadOpenwikiStatus(bSlug);
				loadGhIssuesStatus(bSlug);
			} else {
				setPrecommitStatus(null);
				setPrestartStatus(null);
				setOpenwikiStatus(null);
				setGhIssuesStatus(null);
			}
		} catch (err) {
			console.error("Failed to load kanban data:", err);
		} finally {
			setLoading(false);
		}
	}, [
		fetchJSON,
		loadPrecommitStatus,
		loadPrestartStatus,
		loadOpenwikiStatus
	]);
	const handleRunSessionAnalytics = useCallback(async (board = selectedBoardRef.current) => {
		setIsRunningAnalytics(true);
		try {
			const res = await fetchJSON(API_BASE + "/summaries/analytics/run", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({
					board_slug: board && board !== "all" ? board : null,
					force: true
				})
			});
			if (res && res.ok) {
				if (res.skipped) showToast(res.message || "AI Session Analytics task already active", "warning");
				else showToast(res.message || "Queued AI Session Analytics task!", "success");
				await Promise.all([loadSummaries(selectedBoardRef.current), loadTasksAndStats(selectedBoardRef.current)]);
			} else showToast("AI Session Analytics failed: " + (res && (res.detail || res.error) || "Unknown error"), "error");
		} catch (err) {
			showToast("AI Session Analytics failed: " + (err.message || String(err)), "error");
		} finally {
			setIsRunningAnalytics(false);
		}
	}, [
		loadSummaries,
		loadTasksAndStats,
		showToast
	]);
	const loadCronJobs = useCallback(async () => {
		try {
			setLoadingCron(true);
			const data = await fetchJSON(API_BASE + "/cron");
			if (data) {
				if (typeof data.scheduler_enabled === "boolean") setCronSchedulerEnabled(data.scheduler_enabled);
				if (data.jobs) {
					setCronJobs(data.jobs);
					const forms = {};
					data.jobs.forEach((j) => {
						const sched = j.schedule || {};
						const isScanner = j.category === "scanner" || j.id.startsWith("zero-factory-improvement-scanner-");
						const isPoIdeation = j.category === "po_ideation" || j.id.startsWith("zero-factory-po-ideation-");
						const isCustom = j.category === "custom" || Boolean(j.is_custom) || j.id.startsWith("custom-");
						forms[j.id] = {
							category: j.category || (isCustom ? "custom" : isPoIdeation ? "po_ideation" : isScanner ? "scanner" : "core"),
							is_custom: isCustom,
							kind: j.kind || "script",
							description: j.description || "",
							board_slug: j.board_slug || "",
							minutes: sched.kind === "interval" && sched.minutes && sched.minutes !== 10080 ? sched.minutes : j.interval_minutes || 60,
							interval_minutes: j.interval_minutes || (sched.kind === "interval" ? sched.minutes : 60) || 60,
							cron_expr: sched.kind === "cron" ? sched.expr || j.cron_expr || "0 9 * * *" : j.cron_expr || "0 9 * * *",
							schedule_kind: j.schedule_kind || (sched.kind === "idle" ? "idle" : sched.kind || "interval"),
							script: j.script || "",
							prompt: j.prompt || "",
							profile: j.profile || "zf-orchestrator",
							model: j.model || "",
							workdir: j.workdir || "",
							script_timeout_seconds: j.script_timeout_seconds || 120,
							max_turns: j.max_turns !== void 0 && j.max_turns !== null ? j.max_turns : "",
							created_by: j.created_by || "user",
							name: j.name || "",
							enabled: j.enabled !== false,
							scan_on_idle: isScanner ? j.scan_on_idle !== void 0 ? Boolean(j.scan_on_idle) : true : false,
							idle_scan_cooldown_minutes: j.idle_scan_cooldown_minutes !== void 0 ? j.idle_scan_cooldown_minutes : 60,
							idle_scan_max_todo: j.idle_scan_max_todo !== void 0 ? j.idle_scan_max_todo : 2,
							po_ideation_interval_hours: j.po_ideation_interval_hours !== void 0 ? j.po_ideation_interval_hours : 24,
							interval_hours: j.interval_hours !== void 0 ? j.interval_hours : 24
						};
					});
					setCronEditForms(forms);
				}
			}
		} catch (err) {
			showToast("Failed to load cron automation jobs: " + err.message, "error");
		} finally {
			setLoadingCron(false);
		}
	}, [showToast]);
	const handleToggleCronScheduler = useCallback(async (currentEnabled) => {
		const nextEnabled = !currentEnabled;
		setCronSchedulerEnabled(nextEnabled);
		try {
			const res = await fetchJSON(API_BASE + "/cron/scheduler/toggle", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({ enabled: nextEnabled })
			});
			if (res && res.ok) {
				showToast(nextEnabled ? "Cron scheduler activated" : "Cron scheduler paused", "success");
				await loadCronJobs();
				await loadSettings();
			} else {
				setCronSchedulerEnabled(currentEnabled);
				showToast("Failed to toggle cron scheduler: " + (res.error || "Unknown error"), "error");
			}
		} catch (err) {
			setCronSchedulerEnabled(currentEnabled);
			showToast("Error toggling cron scheduler: " + err.message, "error");
		}
	}, [
		loadCronJobs,
		loadSettings,
		showToast
	]);
	const handleToggleCronJob = useCallback(async (jobId, currentEnabled) => {
		const nextEnabled = !currentEnabled;
		setCronJobs((prev) => prev.map((job) => job.id === jobId ? {
			...job,
			enabled: nextEnabled,
			state: nextEnabled ? job.state === "paused" ? "active" : job.state : "paused"
		} : job));
		try {
			const res = await fetchJSON(API_BASE + `/cron/${encodeURIComponent(jobId)}/toggle`, {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({ enabled: nextEnabled })
			});
			if (res && res.ok) {
				showToast(nextEnabled ? "Cron job activated" : "Cron job paused", "success");
				await loadCronJobs();
				if (jobId === "zero-factory-overview-summary" || jobId === "zero-factory-session-analytics" || jobId.startsWith("zero-factory-session-analytics-")) {
					await loadLatestOverviewSummary(selectedBoardRef.current);
					await loadSummaries(selectedBoardRef.current);
				}
			} else {
				setCronJobs((prev) => prev.map((job) => job.id === jobId ? {
					...job,
					enabled: currentEnabled
				} : job));
				showToast("Failed to toggle cron job: " + (res.error || "Unknown error"), "error");
			}
		} catch (err) {
			setCronJobs((prev) => prev.map((job) => job.id === jobId ? {
				...job,
				enabled: currentEnabled
			} : job));
			showToast("Error toggling cron job: " + err.message, "error");
		}
	}, [loadCronJobs, showToast]);
	const handleSummarizeCron = useCallback(async () => {
		setIsSummarizingCron(true);
		try {
			const res = await fetchJSON(API_BASE + "/cron/summarize", {
				method: "POST",
				timeoutMs: 9e4
			});
			if (res && res.ok && res.summary) setCronSummary(res);
			else showToast("Failed to summarize cron jobs: " + (res && (res.detail || res.error) || "Unknown error"), "error");
		} catch (err) {
			showToast("AI summary failed: " + (err.message || String(err)), "error");
		} finally {
			setIsSummarizingCron(false);
		}
	}, [showToast]);
	const handleRunCronJob = useCallback(async (jobId) => {
		try {
			setRunningCronId(jobId);
			showToast(`Triggering execution for ${jobId}...`, "info");
			const res = await fetchJSON(API_BASE + `/cron/${jobId}/run`, { method: "POST" });
			if (res && res.ok) {
				if (res.skipped && res.message) showToast(res.message, "warning");
				else if (res.message) showToast(res.message, "success");
				else {
					const detail = res.pid ? `PID: ${res.pid}` : "running";
					showToast(`Job completed successfully (${detail})`, "success");
				}
				setTimeout(() => {
					loadCronJobs();
					if (jobId === "zero-factory-overview-summary" || jobId === "zero-factory-session-analytics" || jobId.startsWith("zero-factory-session-analytics-")) {
						loadLatestOverviewSummary(selectedBoardRef.current);
						loadSummaries(selectedBoardRef.current);
						loadTasksAndStats(selectedBoardRef.current);
					}
				}, 1500);
			} else showToast("Failed to run cron job: " + (res.error || res && res.message || "Unknown error"), "error");
		} catch (err) {
			showToast("Error running cron job: " + err.message, "error");
		} finally {
			setRunningCronId(null);
		}
	}, [loadCronJobs, showToast]);
	const handleSaveCronJob = useCallback(async (jobId) => {
		const form = cronEditForms[jobId];
		if (!form) return;
		const isSummaryJob = jobId === "zero-factory-overview-summary" || jobId === "zero-factory-session-analytics" || jobId.startsWith("zero-factory-session-analytics-") || form.category === "session_analytics";
		const isPoIdeation = form.category === "po_ideation" || jobId.startsWith("zero-factory-po-ideation-");
		const isScanner = form.category === "scanner" || jobId.startsWith("zero-factory-improvement-scanner-");
		const isCustom = form.category === "custom" || Boolean(form.is_custom) || jobId.startsWith("custom-");
		try {
			const payload = isCustom ? {
				name: (form.name || "").trim(),
				description: form.description || "",
				board_slug: (form.board_slug || "").trim() || null,
				clear_board: !(form.board_slug || "").trim(),
				kind: form.kind || "script",
				schedule_kind: form.schedule_kind === "cron" ? "cron" : "interval",
				interval_minutes: form.schedule_kind === "cron" ? null : Math.max(1, parseInt(form.interval_minutes || form.minutes, 10) || 60),
				cron_expr: form.schedule_kind === "cron" ? (form.cron_expr || "").trim() : null,
				script: form.script || "",
				prompt: form.prompt || "",
				profile: form.profile || "zf-orchestrator",
				workdir: (form.workdir || "").trim(),
				script_timeout_seconds: Math.max(5, Math.min(1800, parseInt(form.script_timeout_seconds, 10) || 120)),
				max_turns: form.max_turns !== "" && form.max_turns !== null && form.max_turns !== void 0 ? parseInt(form.max_turns, 10) : null,
				clear_max_turns: form.max_turns === "" || form.max_turns === null || form.max_turns === void 0,
				enabled: form.enabled !== false
			} : isSummaryJob ? {
				enabled: form.enabled !== false,
				interval_hours: Math.max(1, Math.min(168, parseInt(form.interval_hours, 10) || 24))
			} : isPoIdeation ? {
				enabled: form.enabled !== false,
				po_ideation_interval_hours: Math.max(6, Math.min(168, parseInt(form.po_ideation_interval_hours, 10) || 24))
			} : {
				name: form.name,
				prompt: form.prompt,
				model: form.model || null,
				workdir: form.workdir || null,
				enabled: form.enabled !== false
			};
			if (!isCustom && !isPoIdeation && !isSummaryJob) {
				if (isScanner) {
					payload.scan_on_idle = Boolean(form.scan_on_idle);
					if (form.idle_scan_cooldown_minutes !== void 0) payload.idle_scan_cooldown_minutes = parseInt(form.idle_scan_cooldown_minutes, 10) || 60;
					if (form.idle_scan_max_todo !== void 0) payload.idle_scan_max_todo = parseInt(form.idle_scan_max_todo, 10) >= 0 ? parseInt(form.idle_scan_max_todo, 10) : 0;
				}
				if (isScanner && form.scan_on_idle) {
					payload.scan_on_idle = true;
					payload.schedule = {
						kind: "idle",
						display: "on idle"
					};
					payload.schedule_display = "on idle";
				} else {
					if (isScanner) payload.scan_on_idle = false;
					if (form.schedule_kind === "interval") payload.minutes = parseInt(form.minutes, 10) || 60;
					else payload.cron_expr = form.cron_expr;
				}
			}
			const res = await fetchJSON(API_BASE + `/cron/${jobId}`, {
				method: "PUT",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify(payload)
			});
			if (res && res.ok) {
				showToast("Cron schedule & configuration saved", "success");
				setEditingCronId(null);
				loadCronJobs();
				if (jobId === "zero-factory-overview-summary" || jobId === "zero-factory-session-analytics" || jobId.startsWith("zero-factory-session-analytics-")) {
					loadLatestOverviewSummary(selectedBoardRef.current);
					loadSummaries(selectedBoardRef.current);
				}
				if (isSummaryJob) {
					loadSettings(true);
					loadLatestOverviewSummary(selectedBoardRef.current);
				}
			} else showToast("Failed to save cron job: " + (res.error || "Unknown error"), "error");
		} catch (err) {
			showToast("Error saving cron job: " + err.message, "error");
		}
	}, [
		cronEditForms,
		loadCronJobs,
		showToast
	]);
	const handleCreateCustomCron = useCallback(async (payload) => {
		try {
			const res = await fetchJSON(API_BASE + "/cron/custom", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify(payload)
			});
			if (res && res.ok) {
				showToast(`Custom cron '${res.job ? res.job.id : payload.name}' created`, "success");
				await loadCronJobs();
				setCronFilterTab("custom");
				return {
					ok: true,
					job: res.job
				};
			}
			const err = res && (res.detail || res.error) || "Unknown error";
			showToast("Failed to create custom cron: " + err, "error");
			return {
				ok: false,
				error: err
			};
		} catch (err) {
			showToast("Failed to create custom cron: " + (err.message || String(err)), "error");
			return {
				ok: false,
				error: err.message || String(err)
			};
		}
	}, [loadCronJobs, showToast]);
	const handleDeleteCustomCron = useCallback(async (jobId) => {
		if (!await confirmAction({
			title: "Delete Custom Cron",
			message: `Permanently delete custom cron '${jobId}'? Any active run will be stopped.`,
			confirmLabel: "Delete Cron",
			variant: "danger"
		})) return;
		try {
			const res = await fetchJSON(API_BASE + `/cron/custom/${encodeURIComponent(jobId)}`, { method: "DELETE" });
			if (res && res.ok) {
				showToast(`Deleted custom cron '${jobId}'`, "success");
				if (editingCronId === jobId) setEditingCronId(null);
				await loadCronJobs();
			} else showToast("Failed to delete custom cron: " + (res && (res.detail || res.error) || "Unknown error"), "error");
		} catch (err) {
			showToast("Error deleting custom cron: " + (err.message || String(err)), "error");
		}
	}, [
		confirmAction,
		editingCronId,
		loadCronJobs,
		showToast
	]);
	const handleLoadCronRuns = useCallback(async (jobId) => {
		try {
			return await fetchJSON(API_BASE + `/cron/${encodeURIComponent(jobId)}/runs?limit=15&tail_lines=80`);
		} catch (err) {
			return {
				ok: false,
				error: err.message || String(err),
				runs: [],
				log_tail: ""
			};
		}
	}, []);
	const handleResetCronJob = useCallback(async (jobId) => {
		if (!await confirmAction({
			title: "Reset Cron Job",
			message: "Reset this cron job configuration back to built-in defaults?",
			confirmLabel: "Reset to Defaults",
			variant: "danger"
		})) return;
		try {
			const res = await fetchJSON(API_BASE + `/cron/${jobId}/reset`, { method: "POST" });
			if (res && res.ok) {
				showToast("Job reset to default configuration", "success");
				setEditingCronId(null);
				loadCronJobs();
				if (jobId === "zero-factory-overview-summary" || jobId === "zero-factory-session-analytics" || jobId.startsWith("zero-factory-session-analytics-")) {
					loadLatestOverviewSummary(selectedBoardRef.current);
					loadSummaries(selectedBoardRef.current);
				}
			} else showToast("Failed to reset cron job: " + (res.error || "Unknown error"), "error");
		} catch (err) {
			showToast("Error resetting cron job: " + err.message, "error");
		}
	}, [loadCronJobs, showToast]);
	const loadActivities = useCallback(async (opts = {}) => {
		try {
			setActivitiesLoading(true);
			const limit = opts.limit !== void 0 ? opts.limit : activityLimit;
			const page = opts.page !== void 0 ? opts.page : activityPage;
			const actor = opts.actor !== void 0 ? opts.actor : activityActorFilter;
			const action = opts.action !== void 0 ? opts.action : activityActionFilter;
			const board = opts.board !== void 0 ? opts.board : selectedBoardRef.current;
			const search = opts.search !== void 0 ? opts.search : activitySearchQuery;
			const params = new URLSearchParams();
			params.set("limit", String(limit));
			params.set("offset", String(page * limit));
			if (actor && actor !== "all") params.set("actor", actor);
			if (action && action !== "all") params.set("action", action);
			if (board && board !== "all") params.set("board_slug", board);
			if (search && search.trim()) params.set("search", search.trim());
			const res = await fetchJSON(API_BASE + "/activities?" + params.toString());
			if (res && res.ok) {
				setActivities(res.activities || []);
				setActivitiesTotal(res.total || 0);
				if (res.stats) setActivitiesStats(res.stats);
				if (res.filter_options) setActivitiesFilterOptions(res.filter_options);
			}
		} catch (err) {
			console.error("Failed to load activities:", err);
		} finally {
			setActivitiesLoading(false);
		}
	}, [
		fetchJSON,
		activityLimit,
		activityPage,
		activityActorFilter,
		activityActionFilter,
		activitySearchQuery
	]);
	const loadSessions = useCallback(async (boardSlug) => {
		const bSlug = typeof boardSlug === "string" && boardSlug ? boardSlug : selectedBoardRef.current;
		try {
			setSessionsLoading(true);
			const query = bSlug && bSlug !== "all" ? "?limit=15&board_slug=" + encodeURIComponent(bSlug) : "?limit=15";
			const res = await fetchJSON(API_BASE + "/sessions" + query);
			if (res && res.ok && res.sessions) setSessionsList(res.sessions);
		} catch (err) {
			console.error("Failed to load AI sessions:", err);
		} finally {
			setSessionsLoading(false);
		}
	}, [fetchJSON]);
	const loadAgents = useCallback(async (boardSlug) => {
		const bSlug = typeof boardSlug === "string" && boardSlug ? boardSlug : selectedBoardRef.current;
		try {
			setAgentsLoading(true);
			const query = bSlug && bSlug !== "all" ? "?board_slug=" + encodeURIComponent(bSlug) : "";
			const res = await fetchJSON(API_BASE + "/agents" + query);
			if (res && res.ok && res.agents) setAgentsList(res.agents);
		} catch (err) {
			console.error("Failed to load agents status:", err);
		} finally {
			setAgentsLoading(false);
		}
	}, [fetchJSON]);
	const MEMORY_PAGE_SIZE = 60;
	const loadMemories = useCallback(async (slug, opts = {}) => {
		const bSlug = typeof slug === "string" && slug ? slug : selectedBoardRef.current;
		if (!bSlug) return;
		const limit = opts.limit || MEMORY_PAGE_SIZE;
		const offset = opts.offset || 0;
		const append = Boolean(opts.append);
		const status = opts.status !== void 0 ? opts.status : memoryStatusFilterRef.current;
		const category = opts.category !== void 0 ? opts.category : memoryCategoryFilterRef.current;
		const q = opts.q !== void 0 ? opts.q : memorySearchQueryRef.current;
		const params = new URLSearchParams();
		params.set("limit", String(limit));
		if (offset > 0) params.set("offset", String(offset));
		if (status && status !== "all") params.set("status", status);
		if (category && category !== "all") params.set("category", category);
		if (q && q.trim()) params.set("q", q.trim());
		const qs = "?" + params.toString();
		try {
			if (append) setMemoriesLoadingMore(true);
			else setMemoriesLoading(true);
			const res = await fetchJSON(bSlug === "all" ? API_BASE + "/boards/all/memories" + qs : API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/memories" + qs);
			if (res && res.ok && Array.isArray(res.memories)) {
				if (append) setBoardMemories((prev) => {
					const seen = new Set(prev.map((m) => m.id));
					const next = [...prev];
					res.memories.forEach((m) => {
						if (!seen.has(m.id)) {
							seen.add(m.id);
							next.push(m);
						}
					});
					return next;
				});
				else setBoardMemories(res.memories);
				setMemoriesTotal(typeof res.total === "number" ? res.total : res.memories.length);
				if (res.category_counts && typeof res.category_counts === "object") setMemoryCategoryCounts(res.category_counts);
				if (res.status_counts && typeof res.status_counts === "object") setMemoryStatusCounts(res.status_counts);
			}
		} catch (err) {
			console.error("Failed to load board memories:", err);
		} finally {
			if (append) setMemoriesLoadingMore(false);
			else setMemoriesLoading(false);
		}
	}, [fetchJSON]);
	const loadMoreMemories = useCallback(() => {
		if (memoriesLoading || memoriesLoadingMore) return;
		if (boardMemories.length >= memoriesTotal) return;
		loadMemories(selectedBoardRef.current, {
			offset: boardMemories.length,
			append: true
		});
	}, [
		boardMemories.length,
		memoriesTotal,
		memoriesLoading,
		memoriesLoadingMore,
		loadMemories
	]);
	const handleDeleteMemory = useCallback(async (memId) => {
		if (!await confirmAction({
			title: "Delete Repository Memory",
			message: "Are you sure you want to delete this repository memory?",
			confirmLabel: "Delete Memory",
			variant: "danger"
		})) return;
		try {
			const res = await fetchJSON(API_BASE + "/memories/" + encodeURIComponent(memId), { method: "DELETE" });
			if (res && res.ok) {
				setBoardMemories((prev) => prev.filter((m) => m.id !== memId));
				setMemoriesTotal((prev) => Math.max(0, prev - 1));
				loadMemories(selectedBoardRef.current);
				showToast("Repository memory deleted", "info");
			}
		} catch (err) {
			console.error("Failed to delete memory:", err);
			showToast("Failed to delete memory: " + (err.message || err), "error");
		}
	}, [
		fetchJSON,
		confirmAction,
		showToast,
		loadMemories
	]);
	const handlePurgeSupersededMemories = useCallback(async () => {
		const bSlug = selectedBoardRef.current || "all";
		const scopeLabel = bSlug === "all" ? "all boards" : `board '${bSlug}'`;
		if (!await confirmAction({
			title: "Purge Superseded Memories",
			message: `Permanently delete all superseded/archived memories for ${scopeLabel}? Active memories will not be affected.`,
			confirmLabel: "Purge Superseded",
			variant: "danger"
		})) return;
		try {
			const res = await fetchJSON(API_BASE + "/boards/" + encodeURIComponent(bSlug) + "/memories/superseded", { method: "DELETE" });
			if (res && res.ok) {
				await loadMemories(bSlug);
				showToast(`Purged ${res.deleted_count || 0} superseded memories`, "success");
			}
		} catch (err) {
			console.error("Failed to purge superseded memories:", err);
			showToast("Failed to purge superseded memories: " + (err.message || err), "error");
		}
	}, [
		fetchJSON,
		confirmAction,
		showToast,
		loadMemories
	]);
	const handleCreateMemorySubmit = useCallback(async (e) => {
		if (e && e.preventDefault) e.preventDefault();
		if (!newMemoryForm.content.trim()) {
			showToast("Memory content is required", "error");
			return;
		}
		try {
			setSubmittingMemory(true);
			const tagList = newMemoryForm.tags ? newMemoryForm.tags.split(",").map((t) => t.trim()).filter(Boolean) : [];
			const payload = {
				category: newMemoryForm.category || "general",
				content: newMemoryForm.content.trim(),
				tags: tagList,
				author: newMemoryForm.author || "user",
				task_id: newMemoryForm.task_id || null
			};
			const targetBoard = selectedBoard && selectedBoard !== "all" ? selectedBoard : newMemoryForm.board_slug || (boards[0] ? boards[0].slug : "");
			const res = await fetchJSON(API_BASE + "/boards/" + encodeURIComponent(targetBoard) + "/memories", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify(payload)
			});
			if (res && res.ok && res.memory) {
				setBoardMemories((prev) => [res.memory, ...prev]);
				setMemoriesTotal((prev) => prev + 1);
				setShowAddMemoryModal(false);
				setNewMemoryForm({
					category: "general",
					content: "",
					tags: "",
					author: "user",
					task_id: "",
					board_slug: ""
				});
				showToast("Repository memory saved", "success");
			}
		} catch (err) {
			console.error("Failed to create memory:", err);
			showToast("Failed to create memory: " + (err.message || err), "error");
		} finally {
			setSubmittingMemory(false);
		}
	}, [
		fetchJSON,
		newMemoryForm,
		selectedBoard,
		boards,
		showToast
	]);
	const initialLoadDone = useRef(false);
	useEffect(() => {
		if (initialLoadDone.current) return;
		initialLoadDone.current = true;
		loadBoards();
		loadTasksAndStats("all");
		loadCronJobs();
		loadSettings();
		loadActivities();
		loadSessions();
		loadAgents();
		loadMemories("all");
		loadLatestOverviewSummary("all");
		loadSummaries("all");
		loadSetupStatus();
	}, [
		loadBoards,
		loadTasksAndStats,
		loadCronJobs,
		loadSettings,
		loadActivities,
		loadSessions,
		loadAgents,
		loadMemories,
		loadLatestOverviewSummary,
		loadSummaries,
		loadSetupStatus
	]);
	const prevSelectedBoard = useRef(selectedBoard);
	useEffect(() => {
		if (prevSelectedBoard.current === selectedBoard) return;
		prevSelectedBoard.current = selectedBoard;
		if (selectedBoard) {
			setActivityPage(0);
			loadTasksAndStats(selectedBoard);
			loadMemories(selectedBoard);
			loadSessions(selectedBoard);
			loadAgents(selectedBoard);
			loadActivities({
				board: selectedBoard,
				page: 0
			});
			loadLatestOverviewSummary(selectedBoard);
			loadSummaries(selectedBoard);
		}
	}, [
		selectedBoard,
		loadTasksAndStats,
		loadMemories,
		loadSessions,
		loadAgents,
		loadActivities,
		loadLatestOverviewSummary,
		loadSummaries
	]);
	const isAgentsView = activeView === "agents" || activeView === "sessions" || activeView === "activities";
	useEffect(() => {
		if (activeView === "cron") loadCronJobs();
		else if (isAgentsView) {
			loadAgents(selectedBoard);
			if (agentsSubTab === "sessions") loadSessions(selectedBoard);
			else if (agentsSubTab === "activity") loadActivities({ board: selectedBoard });
			else if (agentsSubTab === "summaries") loadSummaries(selectedBoard);
			else if (agentsSubTab === "memory") loadMemories(selectedBoard);
		}
	}, [
		activeView,
		isAgentsView,
		agentsSubTab,
		selectedBoard,
		loadAgents,
		loadSessions,
		loadActivities,
		loadSummaries,
		loadMemories,
		loadCronJobs
	]);
	useEffect(() => {
		if (!isAgentsView || agentsSubTab !== "summaries" || activeAnalyticsTasks.length === 0) return;
		const timer = setInterval(() => {
			loadSummaries(selectedBoardRef.current);
		}, 5e3);
		return () => clearInterval(timer);
	}, [
		isAgentsView,
		agentsSubTab,
		activeAnalyticsTasks.length,
		loadSummaries
	]);
	const prevActivityFilters = useRef({
		actor: activityActorFilter,
		action: activityActionFilter,
		page: activityPage,
		search: activitySearchQuery
	});
	useEffect(() => {
		if (prevActivityFilters.current.actor === activityActorFilter && prevActivityFilters.current.action === activityActionFilter && prevActivityFilters.current.page === activityPage && prevActivityFilters.current.search === activitySearchQuery) return;
		const searchChanged = prevActivityFilters.current.search !== activitySearchQuery;
		prevActivityFilters.current = {
			actor: activityActorFilter,
			action: activityActionFilter,
			page: activityPage,
			search: activitySearchQuery
		};
		const delay = searchChanged && activitySearchQuery.trim() ? 200 : 0;
		const timer = setTimeout(() => {
			loadActivities({
				board: selectedBoardRef.current,
				actor: activityActorFilter,
				action: activityActionFilter,
				page: activityPage,
				search: activitySearchQuery
			});
		}, delay);
		return () => clearTimeout(timer);
	}, [
		activityActorFilter,
		activityActionFilter,
		activityPage,
		activitySearchQuery,
		loadActivities
	]);
	const prevMemoryFilters = useRef({
		status: memoryStatusFilter,
		category: memoryCategoryFilter,
		q: memorySearchQuery
	});
	useEffect(() => {
		if (prevMemoryFilters.current.status === memoryStatusFilter && prevMemoryFilters.current.category === memoryCategoryFilter && prevMemoryFilters.current.q === memorySearchQuery) return;
		const qChanged = prevMemoryFilters.current.q !== memorySearchQuery;
		prevMemoryFilters.current = {
			status: memoryStatusFilter,
			category: memoryCategoryFilter,
			q: memorySearchQuery
		};
		const delay = qChanged && memorySearchQuery.trim() ? 200 : 0;
		const timer = setTimeout(() => {
			loadMemories(selectedBoardRef.current, {
				status: memoryStatusFilter,
				category: memoryCategoryFilter,
				q: memorySearchQuery,
				offset: 0,
				append: false
			});
		}, delay);
		return () => clearTimeout(timer);
	}, [
		memoryStatusFilter,
		memoryCategoryFilter,
		memorySearchQuery,
		loadMemories
	]);
	useEffect(() => {
		if (!autoRefresh) return;
		if (activeView === "instructions" || activeView === "settings") return;
		if (isAgentsView && agentsSubTab === "memory") return;
		const timer = setInterval(() => {
			if (activeView === "cron") loadCronJobs();
			else if (isAgentsView) {
				loadAgents(selectedBoard);
				if (agentsSubTab === "sessions") loadSessions(selectedBoard);
				else if (agentsSubTab === "activity") loadActivities({ board: selectedBoard });
			} else loadTasksAndStats(selectedBoard);
		}, isAgentsView && agentsSubTab === "sessions" ? 4e3 : 8e3);
		return () => clearInterval(timer);
	}, [
		autoRefresh,
		activeView,
		isAgentsView,
		agentsSubTab,
		selectedBoard,
		loadTasksAndStats,
		loadActivities,
		loadSessions,
		loadAgents,
		loadCronJobs
	]);
	const hasActiveAgents = useMemo(() => {
		return agentsList.some((a) => a.is_active || a.status === "active" || a.status === "stuck") || sessionsList.some((s) => s.status === "ongoing" || s.is_active) || tasks.some((t) => t.status === "running");
	}, [
		agentsList,
		sessionsList,
		tasks
	]);
	const effectiveActivities = useMemo(() => {
		let list = activities || [];
		if (activityActorFilter && activityActorFilter !== "all") list = list.filter((item) => {
			if (activityActorFilter === "user") return item.actor === "user";
			if (activityActorFilter === "other") return item.actor === "other" || ![
				"zf-orchestrator",
				"zf-goldfish",
				"zf-builder",
				"zf-reviewer",
				"dispatcher",
				"user"
			].includes(item.actor);
			return item.actor === activityActorFilter;
		});
		if (activityActionFilter && activityActionFilter !== "all") list = list.filter((item) => item.action === activityActionFilter);
		if (selectedBoard && selectedBoard !== "all") list = list.filter((item) => !item.board_slug || item.board_slug === selectedBoard);
		if (activitySearchQuery && activitySearchQuery.trim()) {
			const q = activitySearchQuery.toLowerCase().trim();
			list = list.filter((item) => (item.details || "").toLowerCase().includes(q) || (item.task_title || "").toLowerCase().includes(q) || (item.task_id || "").toLowerCase().includes(q) || (item.actor || "").toLowerCase().includes(q) || (item.action || "").toLowerCase().includes(q));
		}
		return list;
	}, [
		activities,
		activityActorFilter,
		activityActionFilter,
		selectedBoard,
		activitySearchQuery
	]);
	const effectiveFilterOptions = useMemo(() => {
		const opts = {
			actors: [
				"zf-orchestrator",
				"zf-goldfish",
				"zf-builder",
				"zf-reviewer",
				"dispatcher",
				"user",
				"other"
			],
			actions: [
				"start",
				"worker_done",
				"pr_opened",
				"merged",
				"scan",
				"comment",
				"move",
				"unblock",
				"promote",
				"approved",
				"changes_requested"
			],
			boards: boards.map((b) => typeof b === "string" ? b : b.slug || b.name).filter(Boolean)
		};
		if (activitiesFilterOptions.actions && activitiesFilterOptions.actions.length > 0) opts.actions = Array.from(/* @__PURE__ */ new Set([...opts.actions, ...activitiesFilterOptions.actions]));
		if (activities && activities.length > 0) activities.forEach((a) => {
			if (a.action && !opts.actions.includes(a.action)) opts.actions.push(a.action);
		});
		return opts;
	}, [
		activitiesFilterOptions,
		boards,
		activities
	]);
	const effectiveStats = useMemo(() => {
		if (activitiesStats && activitiesStats.total_activities !== void 0) return activitiesStats;
		return {
			total_activities: effectiveActivities.length,
			actions_today: effectiveActivities.length,
			action_breakdown: {}
		};
	}, [activitiesStats, effectiveActivities.length]);
	const filteredTasks = useMemo(() => {
		return tasks.filter((t) => {
			if (assigneeFilter !== "all" && t.assignee !== assigneeFilter) return false;
			if (priorityFilter !== "all" && t.priority !== priorityFilter) return false;
			if (prFilter === "has_pr" && (!t.pr_url || !t.pr_url.trim())) return false;
			if (searchQuery.trim()) {
				const q = searchQuery.toLowerCase();
				const matchTitle = (t.title || "").toLowerCase().includes(q);
				const matchDesc = (t.description || "").toLowerCase().includes(q);
				const matchId = (t.id || "").toLowerCase().includes(q);
				const matchPr = (t.pr_url || "").toLowerCase().includes(q);
				const matchBranch = (t.branch_name || "").toLowerCase().includes(q);
				if (!matchTitle && !matchDesc && !matchId && !matchPr && !matchBranch) return false;
			}
			return true;
		});
	}, [
		tasks,
		assigneeFilter,
		priorityFilter,
		prFilter,
		searchQuery
	]);
	useMemo(() => {
		return cronJobs.filter((job) => {
			const cat = job.category || (job.id.startsWith("zero-factory-po-ideation-") ? "po_ideation" : job.id.startsWith("zero-factory-improvement-scanner-") ? "scanner" : job.id.startsWith("zero-factory-openwiki-update-") ? "openwiki" : "core");
			if (cronFilterTab === "core" && cat !== "core") return false;
			if (cronFilterTab === "scanners" && cat !== "scanner") return false;
			if (cronFilterTab === "po_ideation" && cat !== "po_ideation") return false;
			if (cronFilterTab === "openwiki" && cat !== "openwiki") return false;
			if (cronSearchQuery.trim()) {
				const q = cronSearchQuery.toLowerCase();
				const matchName = (job.name || "").toLowerCase().includes(q);
				const matchId = (job.id || "").toLowerCase().includes(q);
				const matchWorkdir = (job.workdir || "").toLowerCase().includes(q);
				if (!matchName && !matchId && !matchWorkdir) return false;
			}
			return true;
		});
	}, [
		cronJobs,
		cronFilterTab,
		cronSearchQuery
	]);
	const tasksByColumn = useMemo(() => {
		const map = {
			human: [],
			todo: [],
			running: [],
			done: []
		};
		const prioOrder = {
			P0: 0,
			P1: 1,
			P2: 2,
			P3: 3
		};
		filteredTasks.forEach((t) => {
			const col = t.ui_column || (t.status === "blocked" || t.status === "triage" && t.assignee === "human" ? "human" : t.status === "triage" ? "todo" : t.status || "human");
			if (map[col]) map[col].push(t);
			else map["human"].push(t);
		});
		map.human.sort((a, b) => {
			const urgA = STAGE_META[a.stage] && STAGE_META[a.stage].urgency !== void 0 ? STAGE_META[a.stage].urgency : 5;
			const urgB = STAGE_META[b.stage] && STAGE_META[b.stage].urgency !== void 0 ? STAGE_META[b.stage].urgency : 5;
			if (urgA !== urgB) return urgA - urgB;
			return (prioOrder[a.priority || "P2"] ?? 2) - (prioOrder[b.priority || "P2"] ?? 2);
		});
		return map;
	}, [filteredTasks]);
	const handleDragStart = (e, task) => {
		e.dataTransfer.setData("text/plain", task.id);
		e.dataTransfer.effectAllowed = "move";
	};
	const handleDragOver = (e, colId) => {
		e.preventDefault();
		e.dataTransfer.dropEffect = "move";
		if (dragOverCol !== colId) setDragOverCol(colId);
	};
	const handleDragLeave = (e) => {
		e.preventDefault();
		setDragOverCol(null);
	};
	const handleDrop = async (e, targetStatus) => {
		e.preventDefault();
		setDragOverCol(null);
		const taskId = e.dataTransfer.getData("text/plain");
		if (!taskId) return;
		const current = tasks.find((t) => t.id === taskId);
		const currentCol = current ? current.ui_column || current.status : null;
		if (current && currentCol === targetStatus) return;
		setTasks((prev) => prev.map((t) => t.id === taskId ? {
			...t,
			ui_column: targetStatus
		} : t));
		try {
			await fetchJSON(API_BASE + "/tasks/" + taskId + "/move", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({
					status: targetStatus,
					actor: "user"
				})
			});
			showToast("Task " + taskId + " moved to " + targetStatus, "success");
			loadTasksAndStats();
		} catch (err) {
			showToast("Failed to move task: " + err.message, "error");
			loadTasksAndStats();
		}
	};
	const handleAdvanceTask = async (task, e) => {
		if (e) e.stopPropagation();
		const nextStatus = NEXT_STATUS_MAP[task.status] || "todo";
		try {
			await fetchJSON(API_BASE + "/tasks/" + task.id + "/move", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({
					status: nextStatus,
					actor: "user"
				})
			});
			showToast("Task " + task.id + " advanced to " + nextStatus, "success");
			loadTasksAndStats();
			if (selectedTask && selectedTask.id === task.id) loadTaskDetails(task.id);
		} catch (err) {
			showToast("Error advancing task: " + err.message, "error");
		}
	};
	const handleTriageTask = async (taskId, mode = "grill", e) => {
		if (e) e.stopPropagation();
		try {
			await fetchJSON(API_BASE + "/tasks/" + taskId + "/triage", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({ mode })
			});
			showToast((mode === "auto_egm" || mode === "auto-egm" ? "⚡ Standalone Auto EGM spec drafting" : mode === "egm" ? "🐘 Sequential EGM spec drafting" : "🧭 Grill-with-Docs triage") + " dispatched to zf-orchestrator", "success");
			loadTasksAndStats();
			if (selectedTask && selectedTask.id === taskId) loadTaskDetails(taskId);
		} catch (err) {
			showToast("Triage dispatch failed: " + err.message, "error");
		}
	};
	const loadTaskDetails = async (taskId) => {
		try {
			const res = await fetchJSON(API_BASE + "/tasks/" + taskId);
			if (res && res.task) {
				setSelectedSessionIdx(0);
				setSelectedTask(res.task);
			}
		} catch (err) {
			showToast("Failed to load task details", "error");
		}
	};
	const refreshSessionProgress = async (taskId) => {
		try {
			let prog = null;
			try {
				const res = await fetchJSON(API_BASE + "/tasks/" + taskId + "/session");
				if (res && res.session_progress) prog = res.session_progress;
			} catch (subErr) {
				const tRes = await fetchJSON(API_BASE + "/tasks/" + taskId);
				if (tRes && tRes.task && tRes.task.session_progress) prog = tRes.task.session_progress;
			}
			if (prog) {
				setSelectedTask((prev) => prev && prev.id === taskId ? {
					...prev,
					session_progress: prog
				} : prev);
				showToast("Session progress updated", "success");
			} else showToast("No active session details found", "info");
		} catch (err) {
			showToast("Failed to refresh session: " + (err.message || err), "error");
		}
	};
	const activeRunningTaskId = selectedTask && selectedTask.status === "running" ? selectedTask.id : null;
	useEffect(() => {
		if (!activeRunningTaskId) return;
		const timer = setInterval(async () => {
			try {
				const res = await fetchJSON(API_BASE + "/tasks/" + activeRunningTaskId + "/session");
				if (res && res.session_progress) setSelectedTask((prev) => prev && prev.id === activeRunningTaskId ? {
					...prev,
					session_progress: res.session_progress
				} : prev);
			} catch (e) {
				try {
					const tRes = await fetchJSON(API_BASE + "/tasks/" + activeRunningTaskId);
					if (tRes && tRes.task && tRes.task.session_progress) setSelectedTask((prev) => prev && prev.id === activeRunningTaskId ? {
						...prev,
						session_progress: tRes.task.session_progress
					} : prev);
				} catch (_) {}
			}
		}, 3500);
		return () => clearInterval(timer);
	}, [activeRunningTaskId]);
	const handleCreateTaskSubmit = async (e) => {
		e.preventDefault();
		if (!newTaskForm.title.trim()) return;
		try {
			setIsSubmittingTask(true);
			const chosenBoard = newTaskForm.board_slug && newTaskForm.board_slug !== "all" ? newTaskForm.board_slug : selectedBoard && selectedBoard !== "all" ? selectedBoard : (boards.find((b) => b.enabled !== false) || boards[0])?.slug || "";
			const chosenBoardObj = (boards || []).find((b) => b.slug === chosenBoard);
			const defaultRepo = (chosenBoardObj && chosenBoardObj.repositories || [])[0];
			const targetRepoAlias = (newTaskForm.repo_alias || (defaultRepo ? defaultRepo.repo_alias : "")).trim() || void 0;
			const payload = {
				...newTaskForm,
				repo_alias: targetRepoAlias,
				target_repos: newTaskForm.target_repos && newTaskForm.target_repos.length > 0 ? newTaskForm.target_repos : targetRepoAlias ? [targetRepoAlias] : void 0,
				pr_url: newTaskForm.pr_url && newTaskForm.pr_url.trim() ? newTaskForm.pr_url.trim() : null,
				board_slug: chosenBoard
			};
			const res = await fetchJSON(API_BASE + "/tasks", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify(payload)
			});
			if (res && res.auto_egm_wip_capped) showToast("Task " + res.id + " created in Human: triage (Auto EGM WIP cap of 2 reached)", "warning");
			else if (res && res.auto_egm_routed) showToast("Task " + res.id + " created and queued for Auto EGM!", "success");
			else showToast("Task " + res.id + " created!", "success");
			setShowNewTaskModal(false);
			setNewTaskForm({
				title: "",
				description: "",
				status: "triage",
				priority: "P2",
				assignee: "unassigned",
				tenant: "",
				pr_url: "",
				board_slug: "",
				repo_alias: "",
				target_repos: []
			});
			loadTasksAndStats();
		} catch (err) {
			showToast("Failed to create task: " + err.message, "error");
		} finally {
			setIsSubmittingTask(false);
		}
	};
	const computeGitSlug = (gitUrl) => {
		if (!gitUrl) return "";
		let cleaned = gitUrl.trim().replace(/\.git$/, "").replace(/\/+$/, "");
		cleaned = cleaned.replace(/^[a-zA-Z]+:\/\//, "");
		if (cleaned.includes("@")) {
			cleaned = cleaned.split("@")[1];
			if (cleaned.includes(":")) cleaned = cleaned.split(":")[1];
			else if (cleaned.includes("/")) cleaned = cleaned.split("/").slice(1).join("/");
		} else if (cleaned.includes("/")) {
			const first = cleaned.split("/")[0];
			if (first.includes(".") || first.includes(":")) cleaned = cleaned.split("/").slice(1).join("/");
		}
		const parts = cleaned.split("/").filter(Boolean);
		let repo = parts.length >= 1 ? parts[parts.length - 1].replace(/[^a-zA-Z0-9_\-.]/g, "") : "";
		let owner = parts.length >= 2 ? parts[parts.length - 2].replace(/[^a-zA-Z0-9_\-.]/g, "") : "";
		if (owner && repo) return (owner + "-" + repo).toLowerCase().replace(/[^a-zA-Z0-9_\-]/g, "-").replace(/^-+|-+$/g, "");
		if (repo) return repo.toLowerCase().replace(/[^a-zA-Z0-9_\-]/g, "-").replace(/^-+|-+$/g, "");
		return "";
	};
	const handleCreateBoardSubmit = async (e) => {
		e.preventDefault();
		const validRepos = (newBoardForm.repositories || []).filter((r) => r.git_url && r.git_url.trim());
		const firstUrl = validRepos[0]?.git_url || (newBoardForm.git_url || "").trim();
		if (!firstUrl && validRepos.length === 0) {
			showToast("Please enter at least one Remote Git URL", "warning");
			return;
		}
		const explicitSlug = (newBoardForm.slug || "").trim().toLowerCase().replace(/[^a-z0-9_-]/g, "-").replace(/-+/g, "-").replace(/^-|-$/g, "");
		const fallbackSlug = computeGitSlug(firstUrl) || (validRepos[0]?.repo_alias || "").trim();
		const targetSlug = explicitSlug || fallbackSlug;
		if (!targetSlug) {
			const msg = "Please enter a valid Board Slug or Git URL.";
			setCreateBoardError(msg);
			showToast(msg, "warning");
			return;
		}
		if (boards.some((b) => b.slug === targetSlug)) {
			const msg = "Board '" + targetSlug + "' already exists. Please choose a different board slug.";
			setCreateBoardError(msg);
			showToast(msg, "warning");
			return;
		}
		setCreateBoardError("");
		setIsSubmittingBoard(true);
		try {
			const formattedRepos = validRepos.map((r) => ({
				repo_alias: (r.repo_alias || computeGitSlug(r.git_url) || "main").trim(),
				git_url: r.git_url.trim(),
				target_branch: (r.target_branch || "main").trim(),
				additional_reviewer_usernames: typeof r.additional_reviewer_usernames === "string" ? r.additional_reviewer_usernames.split(",").map((name) => name.trim()).filter(Boolean) : r.additional_reviewer_usernames || []
			}));
			const res = await fetchJSON(API_BASE + "/boards", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({
					slug: targetSlug,
					description: (newBoardForm.description || "").trim(),
					architecture: (newBoardForm.architecture || "").trim(),
					max_concurrent_running: Math.max(1, parseInt(newBoardForm.max_concurrent_running, 10) || 1),
					auto_record_memory: Boolean(newBoardForm.auto_record_memory !== false),
					automerge: Boolean(newBoardForm.automerge),
					quality_mode: newBoardForm.quality_mode === "thorough" ? "thorough" : "default",
					auto_egm_enabled: Boolean(newBoardForm.auto_egm_enabled),
					skip_ci_commits: Boolean(newBoardForm.skip_ci_commits),
					auto_setup_precommit: Boolean(newBoardForm.auto_setup_precommit !== false),
					auto_setup_prestart: Boolean(newBoardForm.auto_setup_prestart),
					repositories: formattedRepos.length > 0 ? formattedRepos : [{
						repo_alias: targetSlug,
						git_url: firstUrl,
						target_branch: (newBoardForm.target_branch || "main").trim(),
						additional_reviewer_usernames: (newBoardForm.additional_reviewer_usernames || "").split(",").map((name) => name.trim()).filter(Boolean)
					}]
				})
			});
			const createdSlug = res && res.slug ? res.slug : targetSlug;
			if (res && Array.isArray(res.clone_warnings) && res.clone_warnings.length > 0) {
				const warnText = res.clone_warnings.map((w) => (w.repo_alias ? w.repo_alias + ": " : "") + (w.error || "clone failed")).join("; ");
				showToast("Board '" + createdSlug + "' created, but auto-clone failed (" + warnText + "). Click 'Clone Now' to retry.", "warning");
			} else showToast("Board '" + createdSlug + "' created!", "success");
			setShowNewBoardModal(false);
			setNewBoardForm({
				slug: "",
				git_url: "",
				description: "",
				target_branch: "main",
				repositories: [{
					repo_alias: "",
					git_url: "",
					target_branch: "main",
					additional_reviewer_usernames: ""
				}],
				architecture: "",
				max_concurrent_running: 1,
				auto_record_memory: true,
				automerge: false,
				quality_mode: "default",
				auto_egm_enabled: false,
				skip_ci_commits: false,
				additional_reviewer_usernames: "",
				auto_setup_precommit: true,
				auto_setup_prestart: false
			});
			setCreateBoardError("");
			await loadBoards();
			setSelectedBoard(createdSlug);
		} catch (err) {
			const msg = err && err.message ? err.message : "Failed to create board";
			setCreateBoardError(msg);
			showToast("Failed to create board: " + msg, "error");
		} finally {
			setIsSubmittingBoard(false);
		}
	};
	const handleTestClone = async (gitUrl, slug, repoAlias) => {
		const url = (gitUrl || "").trim();
		if (!url) {
			setCloneTestResult({
				ok: false,
				message: "Please enter a Remote Git URL to test"
			});
			return { ok: false };
		}
		setIsTestingClone(true);
		setCloneTestResult(null);
		try {
			const res = await fetchJSON(API_BASE + "/boards/test-clone", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({
					git_url: url,
					slug: slug || void 0,
					repo_alias: repoAlias || void 0
				})
			});
			if (res && res.ok) {
				setCloneTestResult({
					ok: true,
					message: res.message || "Git clone verified successfully!"
				});
				await loadBoards();
				if (slug) try {
					const updatedBoards = await fetchJSON(API_BASE + "/boards");
					if (updatedBoards && updatedBoards.boards) {
						const b = updatedBoards.boards.find((x) => x.slug === slug);
						if (b && editBoardForm.slug === slug) setEditBoardForm((prev) => ({
							...prev,
							repositories: b.repositories || []
						}));
					}
				} catch (_e) {}
				return {
					ok: true,
					message: res.message
				};
			} else {
				const errMsg = res && (res.detail || res.error || res.message) || "Git clone test failed";
				setCloneTestResult({
					ok: false,
					message: errMsg
				});
				return {
					ok: false,
					message: errMsg
				};
			}
		} catch (err) {
			const errMsg = err && (err.detail || err.message) || String(err);
			setCloneTestResult({
				ok: false,
				message: errMsg
			});
			return {
				ok: false,
				message: errMsg
			};
		} finally {
			setIsTestingClone(false);
		}
	};
	const handleCloneBoardRepo = async (gitUrl, slug, repoAlias) => {
		const result = await handleTestClone(gitUrl, slug, repoAlias);
		if (result && result.ok) {
			showToast(result.message || "Cloned repository '" + (repoAlias || slug) + "'", "success");
			if (slug) {
				loadPrecommitStatus(slug);
				loadPrestartStatus(slug);
				loadOpenwikiStatus(slug);
				loadGhIssuesStatus(slug);
			}
			try {
				await fetchJSON(API_BASE + "/dispatch", { method: "POST" });
			} catch (_e) {}
		} else showToast("Clone failed for '" + (repoAlias || slug) + "': " + (result && result.message || "unknown error"), "error");
	};
	const handleOpenEditBoard = (targetSlug) => {
		const slugToEdit = typeof targetSlug === "string" && targetSlug ? targetSlug : selectedBoard;
		if (!slugToEdit || slugToEdit === "all") return;
		const curr = boards.find((b) => b.slug === slugToEdit);
		if (curr) {
			setCloneTestResult(null);
			setEditBoardForm({
				slug: curr.slug || "",
				description: curr.description || "",
				git_url: curr.git_url || "",
				target_branch: curr.target_branch || "main",
				architecture: curr.architecture || "",
				repositories: curr.repositories || [],
				max_concurrent_running: typeof curr.max_concurrent_running === "number" && curr.max_concurrent_running >= 1 ? curr.max_concurrent_running : 1,
				auto_record_memory: curr.auto_record_memory !== false,
				automerge: Boolean(curr.automerge),
				quality_mode: curr.quality_mode === "thorough" ? "thorough" : "default",
				auto_egm_enabled: Boolean(curr.auto_egm_enabled),
				skip_ci_commits: Boolean(curr.skip_ci_commits),
				enabled: curr.enabled !== false,
				additional_reviewer_usernames: Array.isArray(curr.additional_reviewer_usernames) ? curr.additional_reviewer_usernames.join(", ") : ""
			});
			(curr.repositories || []).forEach((r) => {
				loadPrecommitStatus(curr.slug, r.repo_alias);
				loadPrestartStatus(curr.slug, r.repo_alias);
				loadOpenwikiStatus(curr.slug, r.repo_alias);
				loadGhIssuesStatus(curr.slug, r.repo_alias);
			});
			loadPrecommitStatus(curr.slug);
			loadPrestartStatus(curr.slug);
			loadOpenwikiStatus(curr.slug);
			loadGhIssuesStatus(curr.slug);
			setShowEditBoardModal(true);
		}
	};
	const handleUpdateBoardSubmit = async (e) => {
		e.preventDefault();
		if (!editBoardForm.slug) return;
		try {
			const formattedRepos = (editBoardForm.repositories || []).map((r) => ({
				repo_alias: (r.repo_alias || "").trim(),
				git_url: (r.git_url || "").trim(),
				target_branch: (r.target_branch || "main").trim(),
				additional_reviewer_usernames: typeof r.additional_reviewer_usernames === "string" ? r.additional_reviewer_usernames.split(",").map((name) => name.trim()).filter(Boolean) : r.additional_reviewer_usernames || []
			}));
			const updateRes = await fetchJSON(API_BASE + "/boards/" + encodeURIComponent(editBoardForm.slug), {
				method: "PATCH",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({
					description: (editBoardForm.description || "").trim(),
					architecture: (editBoardForm.architecture || "").trim(),
					max_concurrent_running: Math.max(1, parseInt(editBoardForm.max_concurrent_running, 10) || 1),
					auto_record_memory: Boolean(editBoardForm.auto_record_memory !== false),
					automerge: Boolean(editBoardForm.automerge),
					quality_mode: editBoardForm.quality_mode === "thorough" ? "thorough" : "default",
					auto_egm_enabled: Boolean(editBoardForm.auto_egm_enabled),
					skip_ci_commits: Boolean(editBoardForm.skip_ci_commits),
					enabled: Boolean(editBoardForm.enabled !== false),
					repositories: formattedRepos
				})
			});
			if (updateRes && Array.isArray(updateRes.clone_warnings) && updateRes.clone_warnings.length > 0) {
				const warnText = updateRes.clone_warnings.map((w) => (w.repo_alias ? w.repo_alias + ": " : "") + (w.error || "clone failed")).join("; ");
				showToast("Board '" + editBoardForm.slug + "' updated, but auto-clone failed (" + warnText + ").", "warning");
			} else showToast("Board '" + editBoardForm.slug + "' updated!", "success");
			setShowEditBoardModal(false);
			await loadBoards();
			await loadTasksAndStats(selectedBoard);
			await loadCronJobs();
		} catch (err) {
			showToast("Failed to update board: " + err.message, "error");
		}
	};
	const handleAddBoardRepo = async (slug, repoData) => {
		try {
			const addRes = await fetchJSON(API_BASE + "/boards/" + encodeURIComponent(slug) + "/repositories", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify(repoData)
			});
			if (addRes && Array.isArray(addRes.clone_warnings) && addRes.clone_warnings.length > 0) {
				const warnText = addRes.clone_warnings.map((w) => (w.repo_alias ? w.repo_alias + ": " : "") + (w.error || "clone failed")).join("; ");
				showToast("Repository '" + repoData.repo_alias + "' added, but auto-clone failed (" + warnText + ").", "warning");
			} else showToast("Repository '" + repoData.repo_alias + "' added to board", "success");
			await loadBoards();
			const updatedBoards = await fetchJSON(API_BASE + "/boards");
			if (updatedBoards && updatedBoards.boards) {
				const b = updatedBoards.boards.find((x) => x.slug === slug);
				if (b) setEditBoardForm((prev) => ({
					...prev,
					repositories: b.repositories || []
				}));
			}
		} catch (err) {
			showToast("Failed to add repository: " + err.message, "error");
		}
	};
	const handleDeleteBoardRepo = async (slug, repoAlias) => {
		try {
			await fetchJSON(API_BASE + "/boards/" + encodeURIComponent(slug) + "/repositories/" + encodeURIComponent(repoAlias), { method: "DELETE" });
			showToast("Repository '" + repoAlias + "' removed from board", "info");
			await loadBoards();
			const updatedBoards = await fetchJSON(API_BASE + "/boards");
			if (updatedBoards && updatedBoards.boards) {
				const b = updatedBoards.boards.find((x) => x.slug === slug);
				if (b) setEditBoardForm((prev) => ({
					...prev,
					repositories: b.repositories || []
				}));
			}
		} catch (err) {
			showToast("Failed to remove repository: " + err.message, "error");
		}
	};
	const handleDeleteBoard = async () => {
		if (!selectedBoard || selectedBoard === "all") return;
		if (!await confirmAction({
			title: "Delete Board",
			message: "Are you sure you want to delete board \"" + selectedBoard + "\"?\n\nThis will permanently remove the board, all its tasks, and clear its scheduled improvement scanner job.",
			confirmLabel: "Delete Board",
			variant: "danger"
		})) return;
		try {
			await fetchJSON(API_BASE + "/boards/" + encodeURIComponent(selectedBoard), { method: "DELETE" });
			showToast("Board '" + selectedBoard + "' deleted and scanner cron cleared", "info");
			setShowEditBoardModal(false);
			const remaining = boards.filter((b) => b.slug !== selectedBoard);
			setBoards(remaining);
			const nextSlug = remaining.length > 0 ? "all" : "";
			setSelectedBoard(nextSlug);
			if (remaining.length === 0) {
				setTasks([]);
				setStats(null);
				setShowNewBoardModal(true);
			}
			await loadBoards();
		} catch (err) {
			showToast("Failed to delete board: " + err.message, "error");
		}
	};
	const handleAddCommentSubmit = async (e) => {
		e.preventDefault();
		if (!newCommentText.trim() || !selectedTask) return;
		try {
			await fetchJSON(API_BASE + "/tasks/" + selectedTask.id + "/comments", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({
					author: "user",
					body: newCommentText.trim()
				})
			});
			setNewCommentText("");
			loadTaskDetails(selectedTask.id);
			showToast("Comment posted", "success");
		} catch (err) {
			showToast("Failed to post comment: " + err.message, "error");
		}
	};
	const handleDismissTask = async (taskId, reason = "") => {
		try {
			await fetchJSON(API_BASE + "/tasks/" + encodeURIComponent(taskId) + "/dismiss", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({
					reason: reason || "",
					actor: "user"
				})
			});
			showToast("Task " + taskId + " dismissed and recorded as rejected_proposal", "info");
			setSelectedTask(null);
			loadTasksAndStats();
		} catch (err) {
			showToast("Failed to dismiss task: " + err.message, "error");
		}
	};
	const handleDeleteTask = async (taskId) => {
		if (!await confirmAction({
			title: "Delete Task",
			message: "Are you sure you want to delete task " + taskId + "?",
			confirmLabel: "Delete Task",
			variant: "danger"
		})) return;
		try {
			await fetchJSON(API_BASE + "/tasks/" + taskId, { method: "DELETE" });
			showToast("Task " + taskId + " deleted", "info");
			setSelectedTask(null);
			loadTasksAndStats();
		} catch (err) {
			showToast("Failed to delete task: " + err.message, "error");
		}
	};
	const handleStopTaskSession = async (taskId, sessionId) => {
		const targetLabel = taskId ? "Task " + taskId : "Session " + (sessionId ? sessionId.slice(0, 8) + "..." : "");
		if (!await confirmAction({
			title: "Stop AI Session",
			message: "Are you sure you want to stop this running AI session for " + targetLabel + "? The active worker process group will be safely terminated.",
			confirmLabel: "Stop Session",
			variant: "danger"
		})) return;
		setStoppingSessionId(sessionId || taskId);
		try {
			let res;
			if (taskId) res = await fetchJSON(API_BASE + "/tasks/" + encodeURIComponent(taskId) + "/stop", { method: "POST" });
			else if (sessionId) res = await fetchJSON(API_BASE + "/sessions/" + encodeURIComponent(sessionId) + "/stop", { method: "POST" });
			showToast(res?.message || "AI session stopped successfully", "info");
			loadTasksAndStats();
			if (isAgentsView) {
				loadSessions(selectedBoard);
				loadAgents(selectedBoard);
			}
			if (selectedTask && (!taskId || selectedTask.id === taskId)) loadTaskDetails(selectedTask.id);
		} catch (err) {
			showToast("Failed to stop session: " + err.message, "error");
		} finally {
			setStoppingSessionId(null);
		}
	};
	const handleRunDispatcher = async () => {
		setIsDispatching(true);
		try {
			const res = await fetchJSON(API_BASE + "/dispatch/run", { method: "POST" });
			showToast(res.message || "Dispatch cycle finished", "success");
			loadTasksAndStats();
		} catch (err) {
			showToast("Dispatch error: " + err.message, "error");
		} finally {
			setIsDispatching(false);
		}
	};
	const handleStartDispatcher = async () => {
		setIsTogglingDispatcher(true);
		try {
			const res = await fetchJSON(API_BASE + "/dispatch/start", { method: "POST" });
			showToast(res.message || "Background dispatcher started", "success");
			await loadSetupStatus();
			loadTasksAndStats();
		} catch (err) {
			showToast("Failed to start dispatcher: " + err.message, "error");
		} finally {
			setIsTogglingDispatcher(false);
		}
	};
	const handleStopDispatcher = async () => {
		setIsTogglingDispatcher(true);
		try {
			const res = await fetchJSON(API_BASE + "/dispatch/stop", { method: "POST" });
			showToast(res.message || "Background dispatcher stopped", "info");
			await loadSetupStatus();
		} catch (err) {
			showToast("Failed to stop dispatcher: " + err.message, "error");
		} finally {
			setIsTogglingDispatcher(false);
		}
	};
	return React.createElement("div", { className: "zerofactory-root flex flex-col w-full h-full min-h-0 flex-1 overflow-hidden" }, React.createElement("div", { className: "flex-1 min-h-0 overflow-y-auto overflow-x-hidden zfk-scrollbar zfk-scroll-contain" }, React.createElement("div", { className: "max-w-[1600px] mx-auto px-3 pt-2 pb-4 md:p-6 space-y-3 md:space-y-6 text-slate-100 font-sans antialiased" }, React.createElement(Header, {
		activeView,
		setActiveView,
		hasActiveAgents,
		sessionsList,
		agentsList,
		loadSessions,
		loadAgents,
		loadMemories,
		boards,
		selectedBoard,
		setSelectedBoard,
		handleOpenEditBoard,
		handleOpenNewBoardModal,
		loadCronJobs,
		cronSchedulerEnabled,
		cronJobs,
		hasUnsavedSettings,
		handleToggleGuide,
		setShowNewTaskModal,
		setNewTaskForm,
		isDispatching,
		handleRunDispatcher,
		setupStatus,
		isTogglingDispatcher,
		handleStartDispatcher,
		handleStopDispatcher,
		loadBoards,
		loadTasksAndStats,
		overviewSummaryEnabled,
		latestOverviewSummary,
		overviewSummaryExpanded,
		onToggleHeaderSummary: handleToggleHeaderSummary
	}), activeView === "cron" ? React.createElement(CronView, {
		cronJobs,
		boards,
		cronSchedulerEnabled,
		loadingCron,
		cronFilterTab,
		setCronFilterTab,
		cronSearchQuery,
		setCronSearchQuery,
		runningCronId,
		handleRunCronJob,
		editingCronId,
		setEditingCronId,
		cronEditForms,
		setCronEditForms,
		handleSaveCronJob,
		handleToggleCronJob,
		handleToggleCronScheduler,
		handleResetCronJob,
		handleCreateCustomCron,
		handleDeleteCustomCron,
		handleLoadCronRuns,
		onOpenGuide: handleOpenScheduledAutomationGuide,
		loadCronJobs,
		cronSummary,
		setCronSummary,
		isSummarizingCron,
		handleSummarizeCron
	}) : activeView === "settings" ? React.createElement(SettingsView, {
		settingsForm,
		setSettingsForm,
		hasUnsavedSettings,
		handleSaveSettings,
		handleResetSettings,
		isSavingSettings,
		isSyncingProfiles,
		handleSyncProfiles,
		syncProfilesResult,
		syncForce,
		setSyncForce
	}) : activeView === "instructions" ? React.createElement(InstructionsView, {
		instructionTab,
		setInstructionTab,
		setActiveView,
		previousView,
		onBack: () => setActiveView(previousView || "board")
	}) : isAgentsView ? React.createElement(AgentsView, {
		selectedBoard,
		tasks,
		boards,
		agentsList,
		agentsLoading,
		loadAgents,
		agentsSubTab,
		setAgentsSubTab,
		selectedAgent,
		onSelectSpecialist: handleSelectSpecialist,
		sessionsList,
		sessionsLoading,
		sessionsStatusFilter,
		setSessionsStatusFilter,
		sessionsSearchQuery,
		setSessionsSearchQuery,
		stoppingSessionId,
		handleStopTaskSession,
		loadSessions,
		activities,
		activitiesTotal,
		activitiesLoading,
		activityActorFilter,
		setActivityActorFilter: handleActivityActorChange,
		activityActionFilter,
		setActivityActionFilter,
		activitySearchQuery,
		setActivitySearchQuery,
		effectiveActivities,
		effectiveStats,
		effectiveFilterOptions,
		activityPage,
		setActivityPage,
		activityLimit,
		expandedActivityId,
		setExpandedActivityId,
		loadActivities,
		boardMemories,
		memoriesLoading,
		memoriesLoadingMore,
		memoriesTotal,
		memoryCategoryCounts,
		memoryStatusCounts,
		memoryStatusFilter,
		setMemoryStatusFilter,
		memoryCategoryFilter,
		setMemoryCategoryFilter,
		memorySearchQuery,
		setMemorySearchQuery,
		setShowAddMemoryModal,
		handleDeleteMemory,
		handlePurgeSupersededMemories,
		loadMemories,
		loadMoreMemories,
		summaries,
		summariesTotal,
		summariesLoading,
		summaryKindFilter,
		setSummaryKindFilter,
		isRunningOverview,
		isRunningAnalytics,
		activeAnalyticsTasks,
		overviewSummaryEnabled,
		sessionAnalyticsEnabled,
		autoCreateGithubIssues: Boolean(savedSettings.auto_create_github_issues),
		loadSummaries,
		handleRunOverviewSummary,
		handleRunSessionAnalytics,
		handleCreateTaskFromFinding,
		handleRequestFeatureFromFinding,
		autoRefresh,
		setAutoRefresh,
		loadTaskDetails,
		showToast,
		loadBoards
	}) : boards.length === 0 ? React.createElement(EmptyBoardState, {
		onNewBoard: () => setShowNewBoardModal(true),
		onInstructions: () => setActiveView("instructions")
	}) : React.createElement("div", { className: "space-y-6" }, React.createElement(OverviewSummaryStrip, {
		enabled: overviewSummaryEnabled,
		report: latestOverviewSummary,
		expanded: overviewSummaryExpanded,
		setExpanded: setOverviewSummaryExpanded,
		isRunning: isRunningOverview,
		onRunNow: handleRunOverviewSummary,
		onOpenSummariesTab: () => {
			setActiveView("agents");
			setAgentsSubTab("summaries");
			setSummaryKindFilter("all");
			loadSummaries(selectedBoard);
		},
		onOpenTask: loadTaskDetails,
		analyticsImprovements,
		analyticsExpanded,
		setAnalyticsExpanded,
		onOpenAnalyticsTab: () => {
			setActiveView("agents");
			setAgentsSubTab("summaries");
			setSummaryKindFilter("session_analytics");
			loadSummaries(selectedBoard);
		},
		onCreateTaskFromFinding: handleCreateTaskFromFinding,
		onRequestFeatureFromFinding: handleRequestFeatureFromFinding
	}), React.createElement(StatsBar, {
		stats,
		prFilter,
		setPrFilter
	}), React.createElement(FilterBar, {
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
		onSyncIssues: () => handleSyncIssues()
	}), React.createElement(SetupBanners, {
		selectedBoard,
		setupStatus,
		isTogglingDispatcher,
		handleStartDispatcher,
		isSyncingProfiles,
		handleSyncProfiles,
		precommitStatus,
		prestartStatus,
		openwikiStatus,
		ghIssuesStatus,
		isSettingUpPrecommit,
		handleTriggerPrecommitSetup,
		isSettingUpPrestart,
		handleTriggerPrestartSetup,
		isSettingUpOpenwiki,
		handleTriggerOpenwikiSetup,
		isSettingUpGhIssues,
		handleTriggerGhIssuesSetup,
		currentBoard: boards.find((b) => b.slug === selectedBoard) || null,
		isTestingClone,
		handleCloneBoardRepo
	}), React.createElement(KanbanBoard, {
		tasksByColumn,
		doneArchiveDays: settingsForm.done_archive_days ?? 7,
		dragOverCol,
		handleDragOver,
		handleDragLeave,
		handleDrop,
		handleDragStart,
		loadTaskDetails,
		selectedBoard,
		currentBoard: boards.find((b) => b.slug === selectedBoard),
		stoppingSessionId,
		handleStopTaskSession,
		handleAdvanceTask,
		handleTriageTask
	})), React.createElement(TaskDetailModal, {
		selectedTask,
		setSelectedTask,
		boards,
		tasks,
		handleDeleteTask,
		handleDismissTask,
		handleStopTaskSession,
		stoppingSessionId,
		activeRunningTaskId,
		newCommentText,
		setNewCommentText,
		handleAddCommentSubmit,
		loadTasksAndStats,
		loadTaskDetails,
		showToast,
		selectedSessionIdx,
		setSelectedSessionIdx,
		refreshSessionProgress,
		handleAdvanceTask,
		handleTriageTask,
		confirmAction,
		promptAction
	}), React.createElement(NewTaskModal, {
		showNewTaskModal,
		setShowNewTaskModal,
		newTaskForm,
		setNewTaskForm,
		handleCreateTaskSubmit,
		isSubmittingTask,
		boards,
		selectedBoard
	}), React.createElement(NewBoardModal, {
		showNewBoardModal,
		setShowNewBoardModal,
		newBoardForm,
		setNewBoardForm,
		handleCreateBoardSubmit,
		isSubmittingBoard,
		boards,
		setActiveView,
		createBoardError,
		setCreateBoardError,
		isTestingClone,
		handleTestClone,
		cloneTestResult,
		setCloneTestResult
	}), React.createElement(EditBoardModal, {
		showEditBoardModal,
		setShowEditBoardModal,
		editBoardForm,
		setEditBoardForm,
		handleUpdateBoardSubmit,
		handleDeleteBoard,
		isSubmittingBoard,
		selectedBoard,
		isTestingClone,
		handleTestClone,
		cloneTestResult,
		setCloneTestResult,
		precommitStatuses,
		precommitStatus,
		isSettingUpPrecommit,
		handleTriggerPrecommitSetup,
		prestartStatuses,
		prestartStatus,
		isSettingUpPrestart,
		handleTriggerPrestartSetup,
		openwikiStatuses,
		openwikiStatus,
		isSettingUpOpenwiki,
		handleTriggerOpenwikiSetup,
		ghIssuesStatuses,
		ghIssuesStatus,
		isSettingUpGhIssues,
		handleTriggerGhIssuesSetup,
		handleAddBoardRepo,
		handleDeleteBoardRepo,
		confirmAction,
		onOpenCronModal: (tab = "po_ideation", search = "") => {
			setShowEditBoardModal(false);
			setCronFilterTab(tab);
			setCronSearchQuery(search);
			setActiveView("cron");
			loadCronJobs();
		}
	}), React.createElement(AddMemoryModal, {
		showAddMemoryModal,
		setShowAddMemoryModal,
		newMemoryForm,
		setNewMemoryForm,
		handleCreateMemorySubmit,
		submittingMemory,
		selectedBoard,
		boards
	}), React.createElement(ConfirmDialog, {
		dialog: confirmDialogState,
		onResolve: handleResolveDialog
	}), React.createElement(Toast, { toast }))), React.createElement(MobileBottomNav, {
		activeView,
		setActiveView,
		hasActiveAgents,
		sessionsList,
		agentsList,
		loadSessions,
		loadAgents,
		loadMemories,
		loadCronJobs,
		cronSchedulerEnabled,
		cronJobs,
		hasUnsavedSettings,
		selectedBoard
	}));
}
//#endregion
//#region dashboard/dist/style.css?raw
var style_default = "/*! Zero Factory Scoped Stylesheet - Tailwind CSS v4 */\n@keyframes zfk-pulse {\n  0%, 100% {\n    opacity: 1;\n    transform: scale(1);\n    box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.7);\n  }\n  50% {\n    opacity: 0.85;\n    transform: scale(1.2);\n    box-shadow: 0 0 0 6px rgba(16, 185, 129, 0);\n  }\n}\n\n@keyframes zfk-spin {\n  from {\n    transform: rotate(0deg);\n  }\n  to {\n    transform: rotate(360deg);\n  }\n}\n\n@keyframes spin {\n  to {\n    transform: rotate(360deg);\n  }\n}\n\n@keyframes pulse {\n  50% {\n    opacity: 0.5;\n  }\n}\n\n@scope (.zerofactory-root) {\n/*! tailwindcss v4.3.3 | MIT License | https://tailwindcss.com */\n@layer properties;\n:scope, .zerofactory-root {\n  --font-sans: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', 'Noto Sans', Arial,\n    sans-serif, 'Apple Color Emoji', 'Segoe UI Emoji', 'Segoe UI Symbol', 'Noto Color Emoji';\n  --font-serif: ui-serif, Georgia, Cambria, 'Times New Roman', Times, serif;\n  --font-mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, 'Liberation Mono', 'Courier New',\n    monospace;\n  --color-red-300: oklch(80.8% 0.114 19.571);\n  --color-red-500: oklch(63.7% 0.237 25.331);\n  --color-orange-300: oklch(83.7% 0.128 66.29);\n  --color-orange-500: oklch(70.5% 0.213 47.604);\n  --color-amber-200: oklch(92.4% 0.12 95.746);\n  --color-amber-300: oklch(87.9% 0.169 91.605);\n  --color-amber-400: oklch(82.8% 0.189 84.429);\n  --color-amber-500: oklch(76.9% 0.188 70.08);\n  --color-amber-600: oklch(66.6% 0.179 58.318);\n  --color-amber-700: oklch(55.5% 0.163 48.998);\n  --color-amber-800: oklch(47.3% 0.137 46.201);\n  --color-amber-900: oklch(41.4% 0.112 45.904);\n  --color-amber-950: oklch(27.9% 0.077 45.635);\n  --color-emerald-100: oklch(95% 0.052 163.051);\n  --color-emerald-200: oklch(90.5% 0.093 164.15);\n  --color-emerald-300: oklch(84.5% 0.143 164.978);\n  --color-emerald-400: oklch(76.5% 0.177 163.223);\n  --color-emerald-500: oklch(69.6% 0.17 162.48);\n  --color-emerald-600: oklch(59.6% 0.145 163.225);\n  --color-emerald-700: oklch(50.8% 0.118 165.612);\n  --color-emerald-800: oklch(43.2% 0.095 166.913);\n  --color-emerald-900: oklch(37.8% 0.077 168.94);\n  --color-emerald-950: oklch(26.2% 0.051 172.552);\n  --color-teal-200: oklch(91% 0.096 180.426);\n  --color-teal-300: oklch(85.5% 0.138 181.071);\n  --color-teal-400: oklch(77.7% 0.152 181.912);\n  --color-teal-500: oklch(70.4% 0.14 182.503);\n  --color-teal-800: oklch(43.7% 0.078 188.216);\n  --color-teal-900: oklch(38.6% 0.063 188.416);\n  --color-teal-950: oklch(27.7% 0.046 192.524);\n  --color-cyan-300: oklch(86.5% 0.127 207.078);\n  --color-cyan-400: oklch(78.9% 0.154 211.53);\n  --color-cyan-500: oklch(71.5% 0.143 215.221);\n  --color-cyan-800: oklch(45% 0.085 224.283);\n  --color-cyan-900: oklch(39.8% 0.07 227.392);\n  --color-cyan-950: oklch(30.2% 0.056 229.695);\n  --color-sky-200: oklch(90.1% 0.058 230.902);\n  --color-sky-300: oklch(82.8% 0.111 230.318);\n  --color-sky-400: oklch(74.6% 0.16 232.661);\n  --color-sky-500: oklch(68.5% 0.169 237.323);\n  --color-sky-800: oklch(44.3% 0.11 240.79);\n  --color-sky-900: oklch(39.1% 0.09 240.876);\n  --color-sky-950: oklch(29.3% 0.066 243.157);\n  --color-blue-300: oklch(80.9% 0.105 251.813);\n  --color-blue-500: oklch(62.3% 0.214 259.815);\n  --color-indigo-100: oklch(93% 0.034 272.788);\n  --color-indigo-200: oklch(87% 0.065 274.039);\n  --color-indigo-300: oklch(78.5% 0.115 274.713);\n  --color-indigo-400: oklch(67.3% 0.182 276.935);\n  --color-indigo-500: oklch(58.5% 0.233 277.117);\n  --color-indigo-600: oklch(51.1% 0.262 276.966);\n  --color-indigo-700: oklch(45.7% 0.24 277.023);\n  --color-indigo-800: oklch(39.8% 0.195 277.366);\n  --color-indigo-900: oklch(35.9% 0.144 278.697);\n  --color-indigo-950: oklch(25.7% 0.09 281.288);\n  --color-violet-100: oklch(94.3% 0.029 294.588);\n  --color-violet-300: oklch(81.1% 0.111 293.571);\n  --color-violet-400: oklch(70.2% 0.183 293.541);\n  --color-violet-500: oklch(60.6% 0.25 292.717);\n  --color-violet-800: oklch(43.2% 0.232 292.759);\n  --color-violet-900: oklch(38% 0.189 293.745);\n  --color-violet-950: oklch(28.3% 0.141 291.089);\n  --color-purple-100: oklch(94.6% 0.033 307.174);\n  --color-purple-200: oklch(90.2% 0.063 306.703);\n  --color-purple-300: oklch(82.7% 0.119 306.383);\n  --color-purple-400: oklch(71.4% 0.203 305.504);\n  --color-purple-500: oklch(62.7% 0.265 303.9);\n  --color-purple-600: oklch(55.8% 0.288 302.321);\n  --color-purple-700: oklch(49.6% 0.265 301.924);\n  --color-purple-800: oklch(43.8% 0.218 303.724);\n  --color-purple-900: oklch(38.1% 0.176 304.987);\n  --color-purple-950: oklch(29.1% 0.149 302.717);\n  --color-fuchsia-300: oklch(83.3% 0.145 321.434);\n  --color-fuchsia-500: oklch(66.7% 0.295 322.15);\n  --color-fuchsia-800: oklch(45.2% 0.211 324.591);\n  --color-fuchsia-900: oklch(40.1% 0.17 325.612);\n  --color-fuchsia-950: oklch(29.3% 0.136 325.661);\n  --color-rose-200: oklch(89.2% 0.058 10.001);\n  --color-rose-300: oklch(81% 0.117 11.638);\n  --color-rose-400: oklch(71.2% 0.194 13.428);\n  --color-rose-500: oklch(64.5% 0.246 16.439);\n  --color-rose-600: oklch(58.6% 0.253 17.585);\n  --color-rose-700: oklch(51.4% 0.222 16.935);\n  --color-rose-800: oklch(45.5% 0.188 13.697);\n  --color-rose-900: oklch(41% 0.159 10.272);\n  --color-rose-950: oklch(27.1% 0.105 12.094);\n  --color-slate-100: oklch(96.8% 0.007 247.896);\n  --color-slate-200: oklch(92.9% 0.013 255.508);\n  --color-slate-300: oklch(86.9% 0.022 252.894);\n  --color-slate-400: oklch(70.4% 0.04 256.788);\n  --color-slate-500: oklch(55.4% 0.046 257.417);\n  --color-slate-600: oklch(44.6% 0.043 257.281);\n  --color-slate-700: oklch(37.2% 0.044 257.287);\n  --color-slate-800: oklch(27.9% 0.041 260.031);\n  --color-slate-900: oklch(20.8% 0.042 265.755);\n  --color-slate-950: oklch(12.9% 0.042 264.695);\n  --color-black: #000;\n  --color-white: #fff;\n  --spacing: 0.25rem;\n  --container-xs: 20rem;\n  --container-sm: 24rem;\n  --container-md: 28rem;\n  --container-lg: 32rem;\n  --container-2xl: 42rem;\n  --container-4xl: 56rem;\n  --text-xs: 0.75rem;\n  --text-xs--line-height: calc(1 / 0.75);\n  --text-sm: 0.875rem;\n  --text-sm--line-height: calc(1.25 / 0.875);\n  --text-base: 1rem;\n  --text-base--line-height: calc(1.5 / 1);\n  --text-lg: 1.125rem;\n  --text-lg--line-height: calc(1.75 / 1.125);\n  --text-xl: 1.25rem;\n  --text-xl--line-height: calc(1.75 / 1.25);\n  --text-2xl: 1.5rem;\n  --text-2xl--line-height: calc(2 / 1.5);\n  --text-3xl: 1.875rem;\n  --text-3xl--line-height: calc(2.25 / 1.875);\n  --text-4xl: 2.25rem;\n  --text-4xl--line-height: calc(2.5 / 2.25);\n  --font-weight-normal: 400;\n  --font-weight-medium: 500;\n  --font-weight-semibold: 600;\n  --font-weight-bold: 700;\n  --font-weight-extrabold: 800;\n  --tracking-tight: -0.025em;\n  --tracking-wide: 0.025em;\n  --tracking-wider: 0.05em;\n  --leading-tight: 1.25;\n  --leading-snug: 1.375;\n  --leading-relaxed: 1.625;\n  --radius-sm: 0.25rem;\n  --radius-md: 0.375rem;\n  --radius-lg: 0.5rem;\n  --radius-xl: 0.75rem;\n  --radius-2xl: 1rem;\n  --ease-in-out: cubic-bezier(0.4, 0, 0.2, 1);\n  --animate-spin: spin 1s linear infinite;\n  --animate-pulse: pulse 2s cubic-bezier(0.4, 0, 0.6, 1) infinite;\n  --blur-xs: 4px;\n  --blur-sm: 8px;\n  --blur-md: 12px;\n  --blur-lg: 16px;\n  --blur-xl: 24px;\n  --default-transition-duration: 150ms;\n  --default-transition-timing-function: cubic-bezier(0.4, 0, 0.2, 1);\n}\n.pointer-events-auto {\n  pointer-events: auto;\n}\n.pointer-events-none {\n  pointer-events: none;\n}\n.sr-only {\n  position: absolute;\n  width: 1px;\n  height: 1px;\n  padding: 0;\n  margin: -1px;\n  overflow: hidden;\n  clip-path: inset(50%);\n  white-space: nowrap;\n  border-width: 0;\n}\n.absolute {\n  position: absolute;\n}\n.fixed {\n  position: fixed;\n}\n.relative {\n  position: relative;\n}\n.static {\n  position: static;\n}\n.sticky {\n  position: sticky;\n}\n.inset-0 {\n  inset: 0px;\n}\n.inset-x-0 {\n  inset-inline: 0px;\n}\n.top-0 {\n  top: 0px;\n}\n.top-1\\.5 {\n  top: calc(var(--spacing) * 1.5);\n}\n.top-2 {\n  top: calc(var(--spacing) * 2);\n}\n.top-3\\.5 {\n  top: calc(var(--spacing) * 3.5);\n}\n.top-full {\n  top: 100%;\n}\n.right-0 {\n  right: 0px;\n}\n.right-2 {\n  right: calc(var(--spacing) * 2);\n}\n.right-2\\.5 {\n  right: calc(var(--spacing) * 2.5);\n}\n.right-3 {\n  right: calc(var(--spacing) * 3);\n}\n.right-4 {\n  right: calc(var(--spacing) * 4);\n}\n.bottom-0 {\n  bottom: 0px;\n}\n.-left-\\[31px\\] {\n  left: calc(31px * -1);\n}\n.left-0 {\n  left: 0px;\n}\n.left-2\\.5 {\n  left: calc(var(--spacing) * 2.5);\n}\n.left-4 {\n  left: calc(var(--spacing) * 4);\n}\n.isolate {\n  isolation: isolate;\n}\n.z-20 {\n  z-index: 20;\n}\n.z-30 {\n  z-index: 30;\n}\n.z-50 {\n  z-index: 50;\n}\n.m-0 {\n  margin: 0px;\n}\n.-mx-1 {\n  margin-inline: calc(var(--spacing) * -1);\n}\n.-mx-4 {\n  margin-inline: calc(var(--spacing) * -4);\n}\n.mx-0\\.5 {\n  margin-inline: calc(var(--spacing) * 0.5);\n}\n.mx-auto {\n  margin-inline: auto;\n}\n.my-1 {\n  margin-block: var(--spacing);\n}\n.my-1\\.5 {\n  margin-block: calc(var(--spacing) * 1.5);\n}\n.my-8 {\n  margin-block: calc(var(--spacing) * 8);\n}\n.my-auto {\n  margin-block: auto;\n}\n.mt-0\\.5 {\n  margin-top: calc(var(--spacing) * 0.5);\n}\n.mt-1 {\n  margin-top: var(--spacing);\n}\n.mt-2 {\n  margin-top: calc(var(--spacing) * 2);\n}\n.mt-2\\.5 {\n  margin-top: calc(var(--spacing) * 2.5);\n}\n.mt-3 {\n  margin-top: calc(var(--spacing) * 3);\n}\n.mt-3\\.5 {\n  margin-top: calc(var(--spacing) * 3.5);\n}\n.mr-1 {\n  margin-right: var(--spacing);\n}\n.mr-2 {\n  margin-right: calc(var(--spacing) * 2);\n}\n.-mb-4 {\n  margin-bottom: calc(var(--spacing) * -4);\n}\n.mb-0\\.5 {\n  margin-bottom: calc(var(--spacing) * 0.5);\n}\n.mb-1 {\n  margin-bottom: var(--spacing);\n}\n.mb-2 {\n  margin-bottom: calc(var(--spacing) * 2);\n}\n.mb-3 {\n  margin-bottom: calc(var(--spacing) * 3);\n}\n.mb-3\\.5 {\n  margin-bottom: calc(var(--spacing) * 3.5);\n}\n.ml-2 {\n  margin-left: calc(var(--spacing) * 2);\n}\n.ml-3 {\n  margin-left: calc(var(--spacing) * 3);\n}\n.line-clamp-1 {\n  overflow: hidden;\n  display: -webkit-box;\n  -webkit-box-orient: vertical;\n  -webkit-line-clamp: 1;\n}\n.line-clamp-2 {\n  overflow: hidden;\n  display: -webkit-box;\n  -webkit-box-orient: vertical;\n  -webkit-line-clamp: 2;\n}\n.block {\n  display: block;\n}\n.flex {\n  display: flex;\n}\n.grid {\n  display: grid;\n}\n.hidden {\n  display: none;\n}\n.inline-block {\n  display: inline-block;\n}\n.inline-flex {\n  display: inline-flex;\n}\n.h-1\\.5 {\n  height: calc(var(--spacing) * 1.5);\n}\n.h-2 {\n  height: calc(var(--spacing) * 2);\n}\n.h-2\\.5 {\n  height: calc(var(--spacing) * 2.5);\n}\n.h-3 {\n  height: calc(var(--spacing) * 3);\n}\n.h-3\\.5 {\n  height: calc(var(--spacing) * 3.5);\n}\n.h-4 {\n  height: calc(var(--spacing) * 4);\n}\n.h-5 {\n  height: calc(var(--spacing) * 5);\n}\n.h-6 {\n  height: calc(var(--spacing) * 6);\n}\n.h-7 {\n  height: calc(var(--spacing) * 7);\n}\n.h-8 {\n  height: calc(var(--spacing) * 8);\n}\n.h-9 {\n  height: calc(var(--spacing) * 9);\n}\n.h-10 {\n  height: calc(var(--spacing) * 10);\n}\n.h-12 {\n  height: calc(var(--spacing) * 12);\n}\n.h-20 {\n  height: calc(var(--spacing) * 20);\n}\n.h-auto {\n  height: auto;\n}\n.h-full {\n  height: 100%;\n}\n.max-h-20 {\n  max-height: calc(var(--spacing) * 20);\n}\n.max-h-48 {\n  max-height: calc(var(--spacing) * 48);\n}\n.max-h-52 {\n  max-height: calc(var(--spacing) * 52);\n}\n.max-h-56 {\n  max-height: calc(var(--spacing) * 56);\n}\n.max-h-\\[70dvh\\] {\n  max-height: 70dvh;\n}\n.max-h-\\[75vh\\] {\n  max-height: 75vh;\n}\n.max-h-\\[90dvh\\] {\n  max-height: 90dvh;\n}\n.max-h-\\[92dvh\\] {\n  max-height: 92dvh;\n}\n.min-h-0 {\n  min-height: 0px;\n}\n.min-h-\\[40px\\] {\n  min-height: 40px;\n}\n.min-h-\\[44px\\] {\n  min-height: 44px;\n}\n.min-h-\\[60px\\] {\n  min-height: 60px;\n}\n.min-h-\\[90px\\] {\n  min-height: 90px;\n}\n.min-h-\\[100px\\] {\n  min-height: 100px;\n}\n.min-h-\\[120px\\] {\n  min-height: 120px;\n}\n.w-1\\.5 {\n  width: calc(var(--spacing) * 1.5);\n}\n.w-2 {\n  width: calc(var(--spacing) * 2);\n}\n.w-2\\.5 {\n  width: calc(var(--spacing) * 2.5);\n}\n.w-3 {\n  width: calc(var(--spacing) * 3);\n}\n.w-3\\.5 {\n  width: calc(var(--spacing) * 3.5);\n}\n.w-4 {\n  width: calc(var(--spacing) * 4);\n}\n.w-5 {\n  width: calc(var(--spacing) * 5);\n}\n.w-6 {\n  width: calc(var(--spacing) * 6);\n}\n.w-7 {\n  width: calc(var(--spacing) * 7);\n}\n.w-8 {\n  width: calc(var(--spacing) * 8);\n}\n.w-9 {\n  width: calc(var(--spacing) * 9);\n}\n.w-12 {\n  width: calc(var(--spacing) * 12);\n}\n.w-20 {\n  width: calc(var(--spacing) * 20);\n}\n.w-full {\n  width: 100%;\n}\n.max-w-2xl {\n  max-width: var(--container-2xl);\n}\n.max-w-4xl {\n  max-width: var(--container-4xl);\n}\n.max-w-\\[120px\\] {\n  max-width: 120px;\n}\n.max-w-\\[130px\\] {\n  max-width: 130px;\n}\n.max-w-\\[140px\\] {\n  max-width: 140px;\n}\n.max-w-\\[150px\\] {\n  max-width: 150px;\n}\n.max-w-\\[160px\\] {\n  max-width: 160px;\n}\n.max-w-\\[260px\\] {\n  max-width: 260px;\n}\n.max-w-\\[1400px\\] {\n  max-width: 1400px;\n}\n.max-w-full {\n  max-width: 100%;\n}\n.max-w-lg {\n  max-width: var(--container-lg);\n}\n.max-w-md {\n  max-width: var(--container-md);\n}\n.max-w-sm {\n  max-width: var(--container-sm);\n}\n.max-w-xs {\n  max-width: var(--container-xs);\n}\n.min-w-0 {\n  min-width: 0px;\n}\n.min-w-\\[136px\\] {\n  min-width: 136px;\n}\n.min-w-\\[200px\\] {\n  min-width: 200px;\n}\n.min-w-\\[920px\\] {\n  min-width: 920px;\n}\n.flex-1 {\n  flex: 1;\n}\n.shrink-0 {\n  flex-shrink: 0;\n}\n.border-collapse {\n  border-collapse: collapse;\n}\n.translate-x-0 {\n  --tw-translate-x: 0px;\n  translate: var(--tw-translate-x) var(--tw-translate-y);\n}\n.translate-y-0 {\n  --tw-translate-y: 0px;\n  translate: var(--tw-translate-x) var(--tw-translate-y);\n}\n.rotate-180 {\n  rotate: 180deg;\n}\n.transform {\n  transform: var(--tw-rotate-x,) var(--tw-rotate-y,) var(--tw-rotate-z,) var(--tw-skew-x,) var(--tw-skew-y,);\n}\n.animate-pulse {\n  animation: var(--animate-pulse);\n}\n.animate-spin {\n  animation: var(--animate-spin);\n}\n.cursor-default {\n  cursor: default;\n}\n.cursor-not-allowed {\n  cursor: not-allowed;\n}\n.cursor-pointer {\n  cursor: pointer;\n}\n.cursor-wait {\n  cursor: wait;\n}\n.resize-none {\n  resize: none;\n}\n.resize-y {\n  resize: vertical;\n}\n.snap-x {\n  scroll-snap-type: x var(--tw-scroll-snap-strictness);\n}\n.snap-mandatory {\n  --tw-scroll-snap-strictness: mandatory;\n}\n.snap-start {\n  scroll-snap-align: start;\n}\n.list-inside {\n  list-style-position: inside;\n}\n.list-outside {\n  list-style-position: outside;\n}\n.list-none {\n  list-style-type: none;\n}\n.grid-cols-1 {\n  grid-template-columns: repeat(1, minmax(0, 1fr));\n}\n.grid-cols-2 {\n  grid-template-columns: repeat(2, minmax(0, 1fr));\n}\n.grid-cols-3 {\n  grid-template-columns: repeat(3, minmax(0, 1fr));\n}\n.grid-cols-4 {\n  grid-template-columns: repeat(4, minmax(0, 1fr));\n}\n.flex-col {\n  flex-direction: column;\n}\n.flex-wrap {\n  flex-wrap: wrap;\n}\n.items-baseline {\n  align-items: baseline;\n}\n.items-center {\n  align-items: center;\n}\n.items-end {\n  align-items: flex-end;\n}\n.items-start {\n  align-items: flex-start;\n}\n.items-stretch {\n  align-items: stretch;\n}\n.justify-between {\n  justify-content: space-between;\n}\n.justify-center {\n  justify-content: center;\n}\n.justify-end {\n  justify-content: flex-end;\n}\n.gap-0\\.5 {\n  gap: calc(var(--spacing) * 0.5);\n}\n.gap-1 {\n  gap: var(--spacing);\n}\n.gap-1\\.5 {\n  gap: calc(var(--spacing) * 1.5);\n}\n.gap-2 {\n  gap: calc(var(--spacing) * 2);\n}\n.gap-2\\.5 {\n  gap: calc(var(--spacing) * 2.5);\n}\n.gap-3 {\n  gap: calc(var(--spacing) * 3);\n}\n.gap-3\\.5 {\n  gap: calc(var(--spacing) * 3.5);\n}\n.gap-4 {\n  gap: calc(var(--spacing) * 4);\n}\n.gap-6 {\n  gap: calc(var(--spacing) * 6);\n}\n:where(.space-y-1 > :not(:last-child)) {\n  --tw-space-y-reverse: 0;\n  margin-block-start: calc(var(--spacing) * var(--tw-space-y-reverse));\n  margin-block-end: calc(var(--spacing) * calc(1 - var(--tw-space-y-reverse)));\n}\n:where(.space-y-1\\.5 > :not(:last-child)) {\n  --tw-space-y-reverse: 0;\n  margin-block-start: calc(calc(var(--spacing) * 1.5) * var(--tw-space-y-reverse));\n  margin-block-end: calc(calc(var(--spacing) * 1.5) * calc(1 - var(--tw-space-y-reverse)));\n}\n:where(.space-y-2 > :not(:last-child)) {\n  --tw-space-y-reverse: 0;\n  margin-block-start: calc(calc(var(--spacing) * 2) * var(--tw-space-y-reverse));\n  margin-block-end: calc(calc(var(--spacing) * 2) * calc(1 - var(--tw-space-y-reverse)));\n}\n:where(.space-y-2\\.5 > :not(:last-child)) {\n  --tw-space-y-reverse: 0;\n  margin-block-start: calc(calc(var(--spacing) * 2.5) * var(--tw-space-y-reverse));\n  margin-block-end: calc(calc(var(--spacing) * 2.5) * calc(1 - var(--tw-space-y-reverse)));\n}\n:where(.space-y-3 > :not(:last-child)) {\n  --tw-space-y-reverse: 0;\n  margin-block-start: calc(calc(var(--spacing) * 3) * var(--tw-space-y-reverse));\n  margin-block-end: calc(calc(var(--spacing) * 3) * calc(1 - var(--tw-space-y-reverse)));\n}\n:where(.space-y-3\\.5 > :not(:last-child)) {\n  --tw-space-y-reverse: 0;\n  margin-block-start: calc(calc(var(--spacing) * 3.5) * var(--tw-space-y-reverse));\n  margin-block-end: calc(calc(var(--spacing) * 3.5) * calc(1 - var(--tw-space-y-reverse)));\n}\n:where(.space-y-4 > :not(:last-child)) {\n  --tw-space-y-reverse: 0;\n  margin-block-start: calc(calc(var(--spacing) * 4) * var(--tw-space-y-reverse));\n  margin-block-end: calc(calc(var(--spacing) * 4) * calc(1 - var(--tw-space-y-reverse)));\n}\n:where(.space-y-5 > :not(:last-child)) {\n  --tw-space-y-reverse: 0;\n  margin-block-start: calc(calc(var(--spacing) * 5) * var(--tw-space-y-reverse));\n  margin-block-end: calc(calc(var(--spacing) * 5) * calc(1 - var(--tw-space-y-reverse)));\n}\n:where(.space-y-6 > :not(:last-child)) {\n  --tw-space-y-reverse: 0;\n  margin-block-start: calc(calc(var(--spacing) * 6) * var(--tw-space-y-reverse));\n  margin-block-end: calc(calc(var(--spacing) * 6) * calc(1 - var(--tw-space-y-reverse)));\n}\n.gap-x-2 {\n  column-gap: calc(var(--spacing) * 2);\n}\n:where(.divide-y > :not(:last-child)) {\n  --tw-divide-y-reverse: 0;\n  border-bottom-style: var(--tw-border-style);\n  border-top-style: var(--tw-border-style);\n  border-top-width: calc(1px * var(--tw-divide-y-reverse));\n  border-bottom-width: calc(1px * calc(1 - var(--tw-divide-y-reverse)));\n}\n:where(.divide-slate-800\\/70 > :not(:last-child)) {\n  border-color: color-mix(in srgb, oklch(27.9% 0.041 260.031) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-slate-800) 70%, transparent);\n  }\n}\n.self-end {\n  align-self: flex-end;\n}\n.self-start {\n  align-self: flex-start;\n}\n.truncate {\n  overflow: hidden;\n  text-overflow: ellipsis;\n  white-space: nowrap;\n}\n.overflow-auto {\n  overflow: auto;\n}\n.overflow-hidden {\n  overflow: hidden;\n}\n.overflow-x-auto {\n  overflow-x: auto;\n}\n.overflow-x-hidden {\n  overflow-x: hidden;\n}\n.overflow-y-auto {\n  overflow-y: auto;\n}\n.rounded {\n  border-radius: 0.25rem;\n}\n.rounded-2xl {\n  border-radius: var(--radius-2xl);\n}\n.rounded-full {\n  border-radius: calc(infinity * 1px);\n}\n.rounded-lg {\n  border-radius: var(--radius-lg);\n}\n.rounded-md {\n  border-radius: var(--radius-md);\n}\n.rounded-sm {\n  border-radius: var(--radius-sm);\n}\n.rounded-xl {\n  border-radius: var(--radius-xl);\n}\n.rounded-t-2xl {\n  border-top-left-radius: var(--radius-2xl);\n  border-top-right-radius: var(--radius-2xl);\n}\n.border {\n  border-style: var(--tw-border-style);\n  border-width: 1px;\n}\n.border-0 {\n  border-style: var(--tw-border-style);\n  border-width: 0px;\n}\n.border-2 {\n  border-style: var(--tw-border-style);\n  border-width: 2px;\n}\n.border-t {\n  border-top-style: var(--tw-border-style);\n  border-top-width: 1px;\n}\n.border-b {\n  border-bottom-style: var(--tw-border-style);\n  border-bottom-width: 1px;\n}\n.border-l-2 {\n  border-left-style: var(--tw-border-style);\n  border-left-width: 2px;\n}\n.border-dashed {\n  --tw-border-style: dashed;\n  border-style: dashed;\n}\n.border-amber-500\\/20 {\n  border-color: color-mix(in srgb, oklch(76.9% 0.188 70.08) 20%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-amber-500) 20%, transparent);\n  }\n}\n.border-amber-500\\/25 {\n  border-color: color-mix(in srgb, oklch(76.9% 0.188 70.08) 25%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-amber-500) 25%, transparent);\n  }\n}\n.border-amber-500\\/30 {\n  border-color: color-mix(in srgb, oklch(76.9% 0.188 70.08) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-amber-500) 30%, transparent);\n  }\n}\n.border-amber-500\\/35 {\n  border-color: color-mix(in srgb, oklch(76.9% 0.188 70.08) 35%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-amber-500) 35%, transparent);\n  }\n}\n.border-amber-500\\/40 {\n  border-color: color-mix(in srgb, oklch(76.9% 0.188 70.08) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-amber-500) 40%, transparent);\n  }\n}\n.border-amber-500\\/60 {\n  border-color: color-mix(in srgb, oklch(76.9% 0.188 70.08) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-amber-500) 60%, transparent);\n  }\n}\n.border-amber-600\\/70 {\n  border-color: color-mix(in srgb, oklch(66.6% 0.179 58.318) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-amber-600) 70%, transparent);\n  }\n}\n.border-amber-700\\/60 {\n  border-color: color-mix(in srgb, oklch(55.5% 0.163 48.998) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-amber-700) 60%, transparent);\n  }\n}\n.border-amber-800\\/50 {\n  border-color: color-mix(in srgb, oklch(47.3% 0.137 46.201) 50%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-amber-800) 50%, transparent);\n  }\n}\n.border-amber-800\\/60 {\n  border-color: color-mix(in srgb, oklch(47.3% 0.137 46.201) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-amber-800) 60%, transparent);\n  }\n}\n.border-amber-900\\/40 {\n  border-color: color-mix(in srgb, oklch(41.4% 0.112 45.904) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-amber-900) 40%, transparent);\n  }\n}\n.border-blue-500\\/30 {\n  border-color: color-mix(in srgb, oklch(62.3% 0.214 259.815) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-blue-500) 30%, transparent);\n  }\n}\n.border-cyan-500\\/25 {\n  border-color: color-mix(in srgb, oklch(71.5% 0.143 215.221) 25%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-cyan-500) 25%, transparent);\n  }\n}\n.border-cyan-500\\/30 {\n  border-color: color-mix(in srgb, oklch(71.5% 0.143 215.221) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-cyan-500) 30%, transparent);\n  }\n}\n.border-cyan-800\\/60 {\n  border-color: color-mix(in srgb, oklch(45% 0.085 224.283) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-cyan-800) 60%, transparent);\n  }\n}\n.border-emerald-500\\/20 {\n  border-color: color-mix(in srgb, oklch(69.6% 0.17 162.48) 20%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-emerald-500) 20%, transparent);\n  }\n}\n.border-emerald-500\\/25 {\n  border-color: color-mix(in srgb, oklch(69.6% 0.17 162.48) 25%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-emerald-500) 25%, transparent);\n  }\n}\n.border-emerald-500\\/30 {\n  border-color: color-mix(in srgb, oklch(69.6% 0.17 162.48) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-emerald-500) 30%, transparent);\n  }\n}\n.border-emerald-500\\/35 {\n  border-color: color-mix(in srgb, oklch(69.6% 0.17 162.48) 35%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-emerald-500) 35%, transparent);\n  }\n}\n.border-emerald-500\\/40 {\n  border-color: color-mix(in srgb, oklch(69.6% 0.17 162.48) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-emerald-500) 40%, transparent);\n  }\n}\n.border-emerald-500\\/60 {\n  border-color: color-mix(in srgb, oklch(69.6% 0.17 162.48) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-emerald-500) 60%, transparent);\n  }\n}\n.border-emerald-500\\/70 {\n  border-color: color-mix(in srgb, oklch(69.6% 0.17 162.48) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-emerald-500) 70%, transparent);\n  }\n}\n.border-emerald-700 {\n  border-color: var(--color-emerald-700);\n}\n.border-emerald-700\\/60 {\n  border-color: color-mix(in srgb, oklch(50.8% 0.118 165.612) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-emerald-700) 60%, transparent);\n  }\n}\n.border-emerald-700\\/80 {\n  border-color: color-mix(in srgb, oklch(50.8% 0.118 165.612) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-emerald-700) 80%, transparent);\n  }\n}\n.border-emerald-800\\/60 {\n  border-color: color-mix(in srgb, oklch(43.2% 0.095 166.913) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-emerald-800) 60%, transparent);\n  }\n}\n.border-emerald-800\\/70 {\n  border-color: color-mix(in srgb, oklch(43.2% 0.095 166.913) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-emerald-800) 70%, transparent);\n  }\n}\n.border-fuchsia-500 {\n  border-color: var(--color-fuchsia-500);\n}\n.border-fuchsia-800\\/60 {\n  border-color: color-mix(in srgb, oklch(45.2% 0.211 324.591) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-fuchsia-800) 60%, transparent);\n  }\n}\n.border-indigo-400 {\n  border-color: var(--color-indigo-400);\n}\n.border-indigo-400\\/60 {\n  border-color: color-mix(in srgb, oklch(67.3% 0.182 276.935) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-indigo-400) 60%, transparent);\n  }\n}\n.border-indigo-500 {\n  border-color: var(--color-indigo-500);\n}\n.border-indigo-500\\/20 {\n  border-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 20%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-indigo-500) 20%, transparent);\n  }\n}\n.border-indigo-500\\/25 {\n  border-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 25%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-indigo-500) 25%, transparent);\n  }\n}\n.border-indigo-500\\/30 {\n  border-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-indigo-500) 30%, transparent);\n  }\n}\n.border-indigo-500\\/35 {\n  border-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 35%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-indigo-500) 35%, transparent);\n  }\n}\n.border-indigo-500\\/40 {\n  border-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-indigo-500) 40%, transparent);\n  }\n}\n.border-indigo-500\\/50 {\n  border-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 50%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-indigo-500) 50%, transparent);\n  }\n}\n.border-indigo-500\\/60 {\n  border-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-indigo-500) 60%, transparent);\n  }\n}\n.border-indigo-500\\/70 {\n  border-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-indigo-500) 70%, transparent);\n  }\n}\n.border-indigo-600\\/60 {\n  border-color: color-mix(in srgb, oklch(51.1% 0.262 276.966) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-indigo-600) 60%, transparent);\n  }\n}\n.border-indigo-700 {\n  border-color: var(--color-indigo-700);\n}\n.border-indigo-700\\/50 {\n  border-color: color-mix(in srgb, oklch(45.7% 0.24 277.023) 50%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-indigo-700) 50%, transparent);\n  }\n}\n.border-indigo-700\\/60 {\n  border-color: color-mix(in srgb, oklch(45.7% 0.24 277.023) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-indigo-700) 60%, transparent);\n  }\n}\n.border-indigo-700\\/70 {\n  border-color: color-mix(in srgb, oklch(45.7% 0.24 277.023) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-indigo-700) 70%, transparent);\n  }\n}\n.border-indigo-800\\/60 {\n  border-color: color-mix(in srgb, oklch(39.8% 0.195 277.366) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-indigo-800) 60%, transparent);\n  }\n}\n.border-indigo-900\\/40 {\n  border-color: color-mix(in srgb, oklch(35.9% 0.144 278.697) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-indigo-900) 40%, transparent);\n  }\n}\n.border-orange-500\\/30 {\n  border-color: color-mix(in srgb, oklch(70.5% 0.213 47.604) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-orange-500) 30%, transparent);\n  }\n}\n.border-purple-500 {\n  border-color: var(--color-purple-500);\n}\n.border-purple-500\\/20 {\n  border-color: color-mix(in srgb, oklch(62.7% 0.265 303.9) 20%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-purple-500) 20%, transparent);\n  }\n}\n.border-purple-500\\/25 {\n  border-color: color-mix(in srgb, oklch(62.7% 0.265 303.9) 25%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-purple-500) 25%, transparent);\n  }\n}\n.border-purple-500\\/30 {\n  border-color: color-mix(in srgb, oklch(62.7% 0.265 303.9) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-purple-500) 30%, transparent);\n  }\n}\n.border-purple-500\\/35 {\n  border-color: color-mix(in srgb, oklch(62.7% 0.265 303.9) 35%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-purple-500) 35%, transparent);\n  }\n}\n.border-purple-500\\/40 {\n  border-color: color-mix(in srgb, oklch(62.7% 0.265 303.9) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-purple-500) 40%, transparent);\n  }\n}\n.border-purple-500\\/50 {\n  border-color: color-mix(in srgb, oklch(62.7% 0.265 303.9) 50%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-purple-500) 50%, transparent);\n  }\n}\n.border-purple-500\\/60 {\n  border-color: color-mix(in srgb, oklch(62.7% 0.265 303.9) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-purple-500) 60%, transparent);\n  }\n}\n.border-purple-500\\/70 {\n  border-color: color-mix(in srgb, oklch(62.7% 0.265 303.9) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-purple-500) 70%, transparent);\n  }\n}\n.border-purple-600\\/70 {\n  border-color: color-mix(in srgb, oklch(55.8% 0.288 302.321) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-purple-600) 70%, transparent);\n  }\n}\n.border-purple-700\\/60 {\n  border-color: color-mix(in srgb, oklch(49.6% 0.265 301.924) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-purple-700) 60%, transparent);\n  }\n}\n.border-purple-800\\/50 {\n  border-color: color-mix(in srgb, oklch(43.8% 0.218 303.724) 50%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-purple-800) 50%, transparent);\n  }\n}\n.border-purple-800\\/60 {\n  border-color: color-mix(in srgb, oklch(43.8% 0.218 303.724) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-purple-800) 60%, transparent);\n  }\n}\n.border-purple-900\\/40 {\n  border-color: color-mix(in srgb, oklch(38.1% 0.176 304.987) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-purple-900) 40%, transparent);\n  }\n}\n.border-red-500\\/30 {\n  border-color: color-mix(in srgb, oklch(63.7% 0.237 25.331) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-red-500) 30%, transparent);\n  }\n}\n.border-rose-500 {\n  border-color: var(--color-rose-500);\n}\n.border-rose-500\\/30 {\n  border-color: color-mix(in srgb, oklch(64.5% 0.246 16.439) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-rose-500) 30%, transparent);\n  }\n}\n.border-rose-500\\/35 {\n  border-color: color-mix(in srgb, oklch(64.5% 0.246 16.439) 35%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-rose-500) 35%, transparent);\n  }\n}\n.border-rose-500\\/40 {\n  border-color: color-mix(in srgb, oklch(64.5% 0.246 16.439) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-rose-500) 40%, transparent);\n  }\n}\n.border-rose-500\\/45 {\n  border-color: color-mix(in srgb, oklch(64.5% 0.246 16.439) 45%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-rose-500) 45%, transparent);\n  }\n}\n.border-rose-500\\/60 {\n  border-color: color-mix(in srgb, oklch(64.5% 0.246 16.439) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-rose-500) 60%, transparent);\n  }\n}\n.border-rose-500\\/70 {\n  border-color: color-mix(in srgb, oklch(64.5% 0.246 16.439) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-rose-500) 70%, transparent);\n  }\n}\n.border-rose-700 {\n  border-color: var(--color-rose-700);\n}\n.border-rose-700\\/70 {\n  border-color: color-mix(in srgb, oklch(51.4% 0.222 16.935) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-rose-700) 70%, transparent);\n  }\n}\n.border-rose-700\\/80 {\n  border-color: color-mix(in srgb, oklch(51.4% 0.222 16.935) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-rose-700) 80%, transparent);\n  }\n}\n.border-rose-800\\/60 {\n  border-color: color-mix(in srgb, oklch(45.5% 0.188 13.697) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-rose-800) 60%, transparent);\n  }\n}\n.border-rose-800\\/70 {\n  border-color: color-mix(in srgb, oklch(45.5% 0.188 13.697) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-rose-800) 70%, transparent);\n  }\n}\n.border-rose-800\\/80 {\n  border-color: color-mix(in srgb, oklch(45.5% 0.188 13.697) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-rose-800) 80%, transparent);\n  }\n}\n.border-rose-900\\/60 {\n  border-color: color-mix(in srgb, oklch(41% 0.159 10.272) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-rose-900) 60%, transparent);\n  }\n}\n.border-sky-500\\/25 {\n  border-color: color-mix(in srgb, oklch(68.5% 0.169 237.323) 25%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-sky-500) 25%, transparent);\n  }\n}\n.border-sky-500\\/30 {\n  border-color: color-mix(in srgb, oklch(68.5% 0.169 237.323) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-sky-500) 30%, transparent);\n  }\n}\n.border-sky-500\\/35 {\n  border-color: color-mix(in srgb, oklch(68.5% 0.169 237.323) 35%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-sky-500) 35%, transparent);\n  }\n}\n.border-sky-500\\/40 {\n  border-color: color-mix(in srgb, oklch(68.5% 0.169 237.323) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-sky-500) 40%, transparent);\n  }\n}\n.border-sky-500\\/60 {\n  border-color: color-mix(in srgb, oklch(68.5% 0.169 237.323) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-sky-500) 60%, transparent);\n  }\n}\n.border-sky-500\\/70 {\n  border-color: color-mix(in srgb, oklch(68.5% 0.169 237.323) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-sky-500) 70%, transparent);\n  }\n}\n.border-sky-800\\/50 {\n  border-color: color-mix(in srgb, oklch(44.3% 0.11 240.79) 50%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-sky-800) 50%, transparent);\n  }\n}\n.border-sky-800\\/60 {\n  border-color: color-mix(in srgb, oklch(44.3% 0.11 240.79) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-sky-800) 60%, transparent);\n  }\n}\n.border-slate-500\\/30 {\n  border-color: color-mix(in srgb, oklch(55.4% 0.046 257.417) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-slate-500) 30%, transparent);\n  }\n}\n.border-slate-600 {\n  border-color: var(--color-slate-600);\n}\n.border-slate-600\\/30 {\n  border-color: color-mix(in srgb, oklch(44.6% 0.043 257.281) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-slate-600) 30%, transparent);\n  }\n}\n.border-slate-600\\/40 {\n  border-color: color-mix(in srgb, oklch(44.6% 0.043 257.281) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-slate-600) 40%, transparent);\n  }\n}\n.border-slate-600\\/80 {\n  border-color: color-mix(in srgb, oklch(44.6% 0.043 257.281) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-slate-600) 80%, transparent);\n  }\n}\n.border-slate-700 {\n  border-color: var(--color-slate-700);\n}\n.border-slate-700\\/40 {\n  border-color: color-mix(in srgb, oklch(37.2% 0.044 257.287) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-slate-700) 40%, transparent);\n  }\n}\n.border-slate-700\\/60 {\n  border-color: color-mix(in srgb, oklch(37.2% 0.044 257.287) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-slate-700) 60%, transparent);\n  }\n}\n.border-slate-700\\/70 {\n  border-color: color-mix(in srgb, oklch(37.2% 0.044 257.287) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-slate-700) 70%, transparent);\n  }\n}\n.border-slate-700\\/80 {\n  border-color: color-mix(in srgb, oklch(37.2% 0.044 257.287) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-slate-700) 80%, transparent);\n  }\n}\n.border-slate-700\\/90 {\n  border-color: color-mix(in srgb, oklch(37.2% 0.044 257.287) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-slate-700) 90%, transparent);\n  }\n}\n.border-slate-800 {\n  border-color: var(--color-slate-800);\n}\n.border-slate-800\\/60 {\n  border-color: color-mix(in srgb, oklch(27.9% 0.041 260.031) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-slate-800) 60%, transparent);\n  }\n}\n.border-slate-800\\/70 {\n  border-color: color-mix(in srgb, oklch(27.9% 0.041 260.031) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-slate-800) 70%, transparent);\n  }\n}\n.border-slate-800\\/80 {\n  border-color: color-mix(in srgb, oklch(27.9% 0.041 260.031) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-slate-800) 80%, transparent);\n  }\n}\n.border-slate-800\\/90 {\n  border-color: color-mix(in srgb, oklch(27.9% 0.041 260.031) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-slate-800) 90%, transparent);\n  }\n}\n.border-teal-500\\/30 {\n  border-color: color-mix(in srgb, oklch(70.4% 0.14 182.503) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-teal-500) 30%, transparent);\n  }\n}\n.border-teal-500\\/40 {\n  border-color: color-mix(in srgb, oklch(70.4% 0.14 182.503) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-teal-500) 40%, transparent);\n  }\n}\n.border-teal-500\\/60 {\n  border-color: color-mix(in srgb, oklch(70.4% 0.14 182.503) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-teal-500) 60%, transparent);\n  }\n}\n.border-teal-800\\/60 {\n  border-color: color-mix(in srgb, oklch(43.7% 0.078 188.216) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-teal-800) 60%, transparent);\n  }\n}\n.border-transparent {\n  border-color: transparent;\n}\n.border-violet-500\\/25 {\n  border-color: color-mix(in srgb, oklch(60.6% 0.25 292.717) 25%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-violet-500) 25%, transparent);\n  }\n}\n.border-violet-500\\/30 {\n  border-color: color-mix(in srgb, oklch(60.6% 0.25 292.717) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-violet-500) 30%, transparent);\n  }\n}\n.border-violet-500\\/70 {\n  border-color: color-mix(in srgb, oklch(60.6% 0.25 292.717) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-violet-500) 70%, transparent);\n  }\n}\n.border-violet-800\\/60 {\n  border-color: color-mix(in srgb, oklch(43.2% 0.232 292.759) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-violet-800) 60%, transparent);\n  }\n}\n.border-white\\/10 {\n  border-color: color-mix(in srgb, #fff 10%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-white) 10%, transparent);\n  }\n}\n.bg-amber-400 {\n  background-color: var(--color-amber-400);\n}\n.bg-amber-500\\/10 {\n  background-color: color-mix(in srgb, oklch(76.9% 0.188 70.08) 10%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-amber-500) 10%, transparent);\n  }\n}\n.bg-amber-500\\/15 {\n  background-color: color-mix(in srgb, oklch(76.9% 0.188 70.08) 15%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-amber-500) 15%, transparent);\n  }\n}\n.bg-amber-500\\/20 {\n  background-color: color-mix(in srgb, oklch(76.9% 0.188 70.08) 20%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-amber-500) 20%, transparent);\n  }\n}\n.bg-amber-600 {\n  background-color: var(--color-amber-600);\n}\n.bg-amber-600\\/80 {\n  background-color: color-mix(in srgb, oklch(66.6% 0.179 58.318) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-amber-600) 80%, transparent);\n  }\n}\n.bg-amber-600\\/90 {\n  background-color: color-mix(in srgb, oklch(66.6% 0.179 58.318) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-amber-600) 90%, transparent);\n  }\n}\n.bg-amber-950\\/20 {\n  background-color: color-mix(in srgb, oklch(27.9% 0.077 45.635) 20%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-amber-950) 20%, transparent);\n  }\n}\n.bg-amber-950\\/25 {\n  background-color: color-mix(in srgb, oklch(27.9% 0.077 45.635) 25%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-amber-950) 25%, transparent);\n  }\n}\n.bg-amber-950\\/30 {\n  background-color: color-mix(in srgb, oklch(27.9% 0.077 45.635) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-amber-950) 30%, transparent);\n  }\n}\n.bg-amber-950\\/40 {\n  background-color: color-mix(in srgb, oklch(27.9% 0.077 45.635) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-amber-950) 40%, transparent);\n  }\n}\n.bg-amber-950\\/50 {\n  background-color: color-mix(in srgb, oklch(27.9% 0.077 45.635) 50%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-amber-950) 50%, transparent);\n  }\n}\n.bg-amber-950\\/60 {\n  background-color: color-mix(in srgb, oklch(27.9% 0.077 45.635) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-amber-950) 60%, transparent);\n  }\n}\n.bg-amber-950\\/70 {\n  background-color: color-mix(in srgb, oklch(27.9% 0.077 45.635) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-amber-950) 70%, transparent);\n  }\n}\n.bg-amber-950\\/80 {\n  background-color: color-mix(in srgb, oklch(27.9% 0.077 45.635) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-amber-950) 80%, transparent);\n  }\n}\n.bg-black\\/40 {\n  background-color: color-mix(in srgb, #000 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-black) 40%, transparent);\n  }\n}\n.bg-black\\/60 {\n  background-color: color-mix(in srgb, #000 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-black) 60%, transparent);\n  }\n}\n.bg-black\\/75 {\n  background-color: color-mix(in srgb, #000 75%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-black) 75%, transparent);\n  }\n}\n.bg-blue-500\\/15 {\n  background-color: color-mix(in srgb, oklch(62.3% 0.214 259.815) 15%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-blue-500) 15%, transparent);\n  }\n}\n.bg-cyan-400 {\n  background-color: var(--color-cyan-400);\n}\n.bg-cyan-500\\/10 {\n  background-color: color-mix(in srgb, oklch(71.5% 0.143 215.221) 10%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-cyan-500) 10%, transparent);\n  }\n}\n.bg-cyan-500\\/15 {\n  background-color: color-mix(in srgb, oklch(71.5% 0.143 215.221) 15%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-cyan-500) 15%, transparent);\n  }\n}\n.bg-cyan-900\\/90 {\n  background-color: color-mix(in srgb, oklch(39.8% 0.07 227.392) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-cyan-900) 90%, transparent);\n  }\n}\n.bg-cyan-950\\/60 {\n  background-color: color-mix(in srgb, oklch(30.2% 0.056 229.695) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-cyan-950) 60%, transparent);\n  }\n}\n.bg-cyan-950\\/80 {\n  background-color: color-mix(in srgb, oklch(30.2% 0.056 229.695) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-cyan-950) 80%, transparent);\n  }\n}\n.bg-emerald-400 {\n  background-color: var(--color-emerald-400);\n}\n.bg-emerald-500\\/10 {\n  background-color: color-mix(in srgb, oklch(69.6% 0.17 162.48) 10%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-emerald-500) 10%, transparent);\n  }\n}\n.bg-emerald-500\\/15 {\n  background-color: color-mix(in srgb, oklch(69.6% 0.17 162.48) 15%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-emerald-500) 15%, transparent);\n  }\n}\n.bg-emerald-500\\/80 {\n  background-color: color-mix(in srgb, oklch(69.6% 0.17 162.48) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-emerald-500) 80%, transparent);\n  }\n}\n.bg-emerald-600 {\n  background-color: var(--color-emerald-600);\n}\n.bg-emerald-600\\/90 {\n  background-color: color-mix(in srgb, oklch(59.6% 0.145 163.225) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-emerald-600) 90%, transparent);\n  }\n}\n.bg-emerald-700 {\n  background-color: var(--color-emerald-700);\n}\n.bg-emerald-900\\/80 {\n  background-color: color-mix(in srgb, oklch(37.8% 0.077 168.94) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-emerald-900) 80%, transparent);\n  }\n}\n.bg-emerald-900\\/90 {\n  background-color: color-mix(in srgb, oklch(37.8% 0.077 168.94) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-emerald-900) 90%, transparent);\n  }\n}\n.bg-emerald-950\\/20 {\n  background-color: color-mix(in srgb, oklch(26.2% 0.051 172.552) 20%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-emerald-950) 20%, transparent);\n  }\n}\n.bg-emerald-950\\/30 {\n  background-color: color-mix(in srgb, oklch(26.2% 0.051 172.552) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-emerald-950) 30%, transparent);\n  }\n}\n.bg-emerald-950\\/40 {\n  background-color: color-mix(in srgb, oklch(26.2% 0.051 172.552) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-emerald-950) 40%, transparent);\n  }\n}\n.bg-emerald-950\\/50 {\n  background-color: color-mix(in srgb, oklch(26.2% 0.051 172.552) 50%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-emerald-950) 50%, transparent);\n  }\n}\n.bg-emerald-950\\/60 {\n  background-color: color-mix(in srgb, oklch(26.2% 0.051 172.552) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-emerald-950) 60%, transparent);\n  }\n}\n.bg-emerald-950\\/70 {\n  background-color: color-mix(in srgb, oklch(26.2% 0.051 172.552) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-emerald-950) 70%, transparent);\n  }\n}\n.bg-emerald-950\\/80 {\n  background-color: color-mix(in srgb, oklch(26.2% 0.051 172.552) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-emerald-950) 80%, transparent);\n  }\n}\n.bg-emerald-950\\/95 {\n  background-color: color-mix(in srgb, oklch(26.2% 0.051 172.552) 95%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-emerald-950) 95%, transparent);\n  }\n}\n.bg-fuchsia-950\\/60 {\n  background-color: color-mix(in srgb, oklch(29.3% 0.136 325.661) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-fuchsia-950) 60%, transparent);\n  }\n}\n.bg-fuchsia-950\\/80 {\n  background-color: color-mix(in srgb, oklch(29.3% 0.136 325.661) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-fuchsia-950) 80%, transparent);\n  }\n}\n.bg-indigo-400 {\n  background-color: var(--color-indigo-400);\n}\n.bg-indigo-500\\/10 {\n  background-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 10%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-500) 10%, transparent);\n  }\n}\n.bg-indigo-500\\/15 {\n  background-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 15%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-500) 15%, transparent);\n  }\n}\n.bg-indigo-500\\/20 {\n  background-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 20%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-500) 20%, transparent);\n  }\n}\n.bg-indigo-500\\/25 {\n  background-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 25%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-500) 25%, transparent);\n  }\n}\n.bg-indigo-600 {\n  background-color: var(--color-indigo-600);\n}\n.bg-indigo-600\\/15 {\n  background-color: color-mix(in srgb, oklch(51.1% 0.262 276.966) 15%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-600) 15%, transparent);\n  }\n}\n.bg-indigo-600\\/20 {\n  background-color: color-mix(in srgb, oklch(51.1% 0.262 276.966) 20%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-600) 20%, transparent);\n  }\n}\n.bg-indigo-600\\/25 {\n  background-color: color-mix(in srgb, oklch(51.1% 0.262 276.966) 25%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-600) 25%, transparent);\n  }\n}\n.bg-indigo-600\\/90 {\n  background-color: color-mix(in srgb, oklch(51.1% 0.262 276.966) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-600) 90%, transparent);\n  }\n}\n.bg-indigo-700 {\n  background-color: var(--color-indigo-700);\n}\n.bg-indigo-800\\/80 {\n  background-color: color-mix(in srgb, oklch(39.8% 0.195 277.366) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-800) 80%, transparent);\n  }\n}\n.bg-indigo-900\\/60 {\n  background-color: color-mix(in srgb, oklch(35.9% 0.144 278.697) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-900) 60%, transparent);\n  }\n}\n.bg-indigo-900\\/80 {\n  background-color: color-mix(in srgb, oklch(35.9% 0.144 278.697) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-900) 80%, transparent);\n  }\n}\n.bg-indigo-900\\/90 {\n  background-color: color-mix(in srgb, oklch(35.9% 0.144 278.697) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-900) 90%, transparent);\n  }\n}\n.bg-indigo-950\\/20 {\n  background-color: color-mix(in srgb, oklch(25.7% 0.09 281.288) 20%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-950) 20%, transparent);\n  }\n}\n.bg-indigo-950\\/25 {\n  background-color: color-mix(in srgb, oklch(25.7% 0.09 281.288) 25%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-950) 25%, transparent);\n  }\n}\n.bg-indigo-950\\/30 {\n  background-color: color-mix(in srgb, oklch(25.7% 0.09 281.288) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-950) 30%, transparent);\n  }\n}\n.bg-indigo-950\\/40 {\n  background-color: color-mix(in srgb, oklch(25.7% 0.09 281.288) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-950) 40%, transparent);\n  }\n}\n.bg-indigo-950\\/60 {\n  background-color: color-mix(in srgb, oklch(25.7% 0.09 281.288) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-950) 60%, transparent);\n  }\n}\n.bg-indigo-950\\/70 {\n  background-color: color-mix(in srgb, oklch(25.7% 0.09 281.288) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-950) 70%, transparent);\n  }\n}\n.bg-indigo-950\\/80 {\n  background-color: color-mix(in srgb, oklch(25.7% 0.09 281.288) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-950) 80%, transparent);\n  }\n}\n.bg-indigo-950\\/95 {\n  background-color: color-mix(in srgb, oklch(25.7% 0.09 281.288) 95%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-indigo-950) 95%, transparent);\n  }\n}\n.bg-orange-500\\/15 {\n  background-color: color-mix(in srgb, oklch(70.5% 0.213 47.604) 15%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-orange-500) 15%, transparent);\n  }\n}\n.bg-purple-400 {\n  background-color: var(--color-purple-400);\n}\n.bg-purple-500\\/10 {\n  background-color: color-mix(in srgb, oklch(62.7% 0.265 303.9) 10%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-purple-500) 10%, transparent);\n  }\n}\n.bg-purple-500\\/15 {\n  background-color: color-mix(in srgb, oklch(62.7% 0.265 303.9) 15%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-purple-500) 15%, transparent);\n  }\n}\n.bg-purple-500\\/20 {\n  background-color: color-mix(in srgb, oklch(62.7% 0.265 303.9) 20%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-purple-500) 20%, transparent);\n  }\n}\n.bg-purple-600 {\n  background-color: var(--color-purple-600);\n}\n.bg-purple-900\\/60 {\n  background-color: color-mix(in srgb, oklch(38.1% 0.176 304.987) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-purple-900) 60%, transparent);\n  }\n}\n.bg-purple-900\\/80 {\n  background-color: color-mix(in srgb, oklch(38.1% 0.176 304.987) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-purple-900) 80%, transparent);\n  }\n}\n.bg-purple-900\\/90 {\n  background-color: color-mix(in srgb, oklch(38.1% 0.176 304.987) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-purple-900) 90%, transparent);\n  }\n}\n.bg-purple-950\\/20 {\n  background-color: color-mix(in srgb, oklch(29.1% 0.149 302.717) 20%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-purple-950) 20%, transparent);\n  }\n}\n.bg-purple-950\\/40 {\n  background-color: color-mix(in srgb, oklch(29.1% 0.149 302.717) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-purple-950) 40%, transparent);\n  }\n}\n.bg-purple-950\\/50 {\n  background-color: color-mix(in srgb, oklch(29.1% 0.149 302.717) 50%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-purple-950) 50%, transparent);\n  }\n}\n.bg-purple-950\\/60 {\n  background-color: color-mix(in srgb, oklch(29.1% 0.149 302.717) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-purple-950) 60%, transparent);\n  }\n}\n.bg-purple-950\\/70 {\n  background-color: color-mix(in srgb, oklch(29.1% 0.149 302.717) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-purple-950) 70%, transparent);\n  }\n}\n.bg-purple-950\\/80 {\n  background-color: color-mix(in srgb, oklch(29.1% 0.149 302.717) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-purple-950) 80%, transparent);\n  }\n}\n.bg-red-500\\/15 {\n  background-color: color-mix(in srgb, oklch(63.7% 0.237 25.331) 15%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-red-500) 15%, transparent);\n  }\n}\n.bg-rose-400 {\n  background-color: var(--color-rose-400);\n}\n.bg-rose-500\\/10 {\n  background-color: color-mix(in srgb, oklch(64.5% 0.246 16.439) 10%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-rose-500) 10%, transparent);\n  }\n}\n.bg-rose-500\\/15 {\n  background-color: color-mix(in srgb, oklch(64.5% 0.246 16.439) 15%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-rose-500) 15%, transparent);\n  }\n}\n.bg-rose-500\\/80 {\n  background-color: color-mix(in srgb, oklch(64.5% 0.246 16.439) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-rose-500) 80%, transparent);\n  }\n}\n.bg-rose-600 {\n  background-color: var(--color-rose-600);\n}\n.bg-rose-950\\/30 {\n  background-color: color-mix(in srgb, oklch(27.1% 0.105 12.094) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-rose-950) 30%, transparent);\n  }\n}\n.bg-rose-950\\/40 {\n  background-color: color-mix(in srgb, oklch(27.1% 0.105 12.094) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-rose-950) 40%, transparent);\n  }\n}\n.bg-rose-950\\/50 {\n  background-color: color-mix(in srgb, oklch(27.1% 0.105 12.094) 50%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-rose-950) 50%, transparent);\n  }\n}\n.bg-rose-950\\/60 {\n  background-color: color-mix(in srgb, oklch(27.1% 0.105 12.094) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-rose-950) 60%, transparent);\n  }\n}\n.bg-rose-950\\/70 {\n  background-color: color-mix(in srgb, oklch(27.1% 0.105 12.094) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-rose-950) 70%, transparent);\n  }\n}\n.bg-rose-950\\/80 {\n  background-color: color-mix(in srgb, oklch(27.1% 0.105 12.094) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-rose-950) 80%, transparent);\n  }\n}\n.bg-rose-950\\/90 {\n  background-color: color-mix(in srgb, oklch(27.1% 0.105 12.094) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-rose-950) 90%, transparent);\n  }\n}\n.bg-rose-950\\/95 {\n  background-color: color-mix(in srgb, oklch(27.1% 0.105 12.094) 95%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-rose-950) 95%, transparent);\n  }\n}\n.bg-sky-400 {\n  background-color: var(--color-sky-400);\n}\n.bg-sky-500\\/10 {\n  background-color: color-mix(in srgb, oklch(68.5% 0.169 237.323) 10%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-sky-500) 10%, transparent);\n  }\n}\n.bg-sky-500\\/15 {\n  background-color: color-mix(in srgb, oklch(68.5% 0.169 237.323) 15%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-sky-500) 15%, transparent);\n  }\n}\n.bg-sky-500\\/80 {\n  background-color: color-mix(in srgb, oklch(68.5% 0.169 237.323) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-sky-500) 80%, transparent);\n  }\n}\n.bg-sky-900\\/90 {\n  background-color: color-mix(in srgb, oklch(39.1% 0.09 240.876) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-sky-900) 90%, transparent);\n  }\n}\n.bg-sky-950 {\n  background-color: var(--color-sky-950);\n}\n.bg-sky-950\\/20 {\n  background-color: color-mix(in srgb, oklch(29.3% 0.066 243.157) 20%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-sky-950) 20%, transparent);\n  }\n}\n.bg-sky-950\\/50 {\n  background-color: color-mix(in srgb, oklch(29.3% 0.066 243.157) 50%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-sky-950) 50%, transparent);\n  }\n}\n.bg-sky-950\\/60 {\n  background-color: color-mix(in srgb, oklch(29.3% 0.066 243.157) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-sky-950) 60%, transparent);\n  }\n}\n.bg-sky-950\\/80 {\n  background-color: color-mix(in srgb, oklch(29.3% 0.066 243.157) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-sky-950) 80%, transparent);\n  }\n}\n.bg-slate-400 {\n  background-color: var(--color-slate-400);\n}\n.bg-slate-500 {\n  background-color: var(--color-slate-500);\n}\n.bg-slate-500\\/15 {\n  background-color: color-mix(in srgb, oklch(55.4% 0.046 257.417) 15%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-500) 15%, transparent);\n  }\n}\n.bg-slate-700 {\n  background-color: var(--color-slate-700);\n}\n.bg-slate-700\\/30 {\n  background-color: color-mix(in srgb, oklch(37.2% 0.044 257.287) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-700) 30%, transparent);\n  }\n}\n.bg-slate-700\\/40 {\n  background-color: color-mix(in srgb, oklch(37.2% 0.044 257.287) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-700) 40%, transparent);\n  }\n}\n.bg-slate-700\\/50 {\n  background-color: color-mix(in srgb, oklch(37.2% 0.044 257.287) 50%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-700) 50%, transparent);\n  }\n}\n.bg-slate-700\\/60 {\n  background-color: color-mix(in srgb, oklch(37.2% 0.044 257.287) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-700) 60%, transparent);\n  }\n}\n.bg-slate-800 {\n  background-color: var(--color-slate-800);\n}\n.bg-slate-800\\/60 {\n  background-color: color-mix(in srgb, oklch(27.9% 0.041 260.031) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-800) 60%, transparent);\n  }\n}\n.bg-slate-800\\/70 {\n  background-color: color-mix(in srgb, oklch(27.9% 0.041 260.031) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-800) 70%, transparent);\n  }\n}\n.bg-slate-800\\/80 {\n  background-color: color-mix(in srgb, oklch(27.9% 0.041 260.031) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-800) 80%, transparent);\n  }\n}\n.bg-slate-800\\/90 {\n  background-color: color-mix(in srgb, oklch(27.9% 0.041 260.031) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-800) 90%, transparent);\n  }\n}\n.bg-slate-900 {\n  background-color: var(--color-slate-900);\n}\n.bg-slate-900\\/20 {\n  background-color: color-mix(in srgb, oklch(20.8% 0.042 265.755) 20%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-900) 20%, transparent);\n  }\n}\n.bg-slate-900\\/30 {\n  background-color: color-mix(in srgb, oklch(20.8% 0.042 265.755) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-900) 30%, transparent);\n  }\n}\n.bg-slate-900\\/40 {\n  background-color: color-mix(in srgb, oklch(20.8% 0.042 265.755) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-900) 40%, transparent);\n  }\n}\n.bg-slate-900\\/50 {\n  background-color: color-mix(in srgb, oklch(20.8% 0.042 265.755) 50%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-900) 50%, transparent);\n  }\n}\n.bg-slate-900\\/60 {\n  background-color: color-mix(in srgb, oklch(20.8% 0.042 265.755) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-900) 60%, transparent);\n  }\n}\n.bg-slate-900\\/70 {\n  background-color: color-mix(in srgb, oklch(20.8% 0.042 265.755) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-900) 70%, transparent);\n  }\n}\n.bg-slate-900\\/75 {\n  background-color: color-mix(in srgb, oklch(20.8% 0.042 265.755) 75%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-900) 75%, transparent);\n  }\n}\n.bg-slate-900\\/80 {\n  background-color: color-mix(in srgb, oklch(20.8% 0.042 265.755) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-900) 80%, transparent);\n  }\n}\n.bg-slate-900\\/90 {\n  background-color: color-mix(in srgb, oklch(20.8% 0.042 265.755) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-900) 90%, transparent);\n  }\n}\n.bg-slate-900\\/95 {\n  background-color: color-mix(in srgb, oklch(20.8% 0.042 265.755) 95%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-900) 95%, transparent);\n  }\n}\n.bg-slate-950 {\n  background-color: var(--color-slate-950);\n}\n.bg-slate-950\\/35 {\n  background-color: color-mix(in srgb, oklch(12.9% 0.042 264.695) 35%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-950) 35%, transparent);\n  }\n}\n.bg-slate-950\\/40 {\n  background-color: color-mix(in srgb, oklch(12.9% 0.042 264.695) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-950) 40%, transparent);\n  }\n}\n.bg-slate-950\\/45 {\n  background-color: color-mix(in srgb, oklch(12.9% 0.042 264.695) 45%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-950) 45%, transparent);\n  }\n}\n.bg-slate-950\\/50 {\n  background-color: color-mix(in srgb, oklch(12.9% 0.042 264.695) 50%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-950) 50%, transparent);\n  }\n}\n.bg-slate-950\\/60 {\n  background-color: color-mix(in srgb, oklch(12.9% 0.042 264.695) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-950) 60%, transparent);\n  }\n}\n.bg-slate-950\\/70 {\n  background-color: color-mix(in srgb, oklch(12.9% 0.042 264.695) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-950) 70%, transparent);\n  }\n}\n.bg-slate-950\\/75 {\n  background-color: color-mix(in srgb, oklch(12.9% 0.042 264.695) 75%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-950) 75%, transparent);\n  }\n}\n.bg-slate-950\\/80 {\n  background-color: color-mix(in srgb, oklch(12.9% 0.042 264.695) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-950) 80%, transparent);\n  }\n}\n.bg-slate-950\\/90 {\n  background-color: color-mix(in srgb, oklch(12.9% 0.042 264.695) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-950) 90%, transparent);\n  }\n}\n.bg-slate-950\\/95 {\n  background-color: color-mix(in srgb, oklch(12.9% 0.042 264.695) 95%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-slate-950) 95%, transparent);\n  }\n}\n.bg-teal-400 {\n  background-color: var(--color-teal-400);\n}\n.bg-teal-500\\/15 {\n  background-color: color-mix(in srgb, oklch(70.4% 0.14 182.503) 15%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-teal-500) 15%, transparent);\n  }\n}\n.bg-teal-900\\/90 {\n  background-color: color-mix(in srgb, oklch(38.6% 0.063 188.416) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-teal-900) 90%, transparent);\n  }\n}\n.bg-teal-950\\/60 {\n  background-color: color-mix(in srgb, oklch(27.7% 0.046 192.524) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-teal-950) 60%, transparent);\n  }\n}\n.bg-teal-950\\/70 {\n  background-color: color-mix(in srgb, oklch(27.7% 0.046 192.524) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-teal-950) 70%, transparent);\n  }\n}\n.bg-teal-950\\/80 {\n  background-color: color-mix(in srgb, oklch(27.7% 0.046 192.524) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-teal-950) 80%, transparent);\n  }\n}\n.bg-transparent {\n  background-color: transparent;\n}\n.bg-violet-400 {\n  background-color: var(--color-violet-400);\n}\n.bg-violet-500\\/10 {\n  background-color: color-mix(in srgb, oklch(60.6% 0.25 292.717) 10%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-violet-500) 10%, transparent);\n  }\n}\n.bg-violet-500\\/15 {\n  background-color: color-mix(in srgb, oklch(60.6% 0.25 292.717) 15%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-violet-500) 15%, transparent);\n  }\n}\n.bg-violet-500\\/80 {\n  background-color: color-mix(in srgb, oklch(60.6% 0.25 292.717) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-violet-500) 80%, transparent);\n  }\n}\n.bg-violet-950\\/60 {\n  background-color: color-mix(in srgb, oklch(28.3% 0.141 291.089) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-violet-950) 60%, transparent);\n  }\n}\n.bg-violet-950\\/80 {\n  background-color: color-mix(in srgb, oklch(28.3% 0.141 291.089) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    background-color: color-mix(in oklab, var(--color-violet-950) 80%, transparent);\n  }\n}\n.bg-white {\n  background-color: var(--color-white);\n}\n.bg-gradient-to-br {\n  --tw-gradient-position: to bottom right in oklab;\n  background-image: linear-gradient(var(--tw-gradient-stops));\n}\n.bg-gradient-to-t {\n  --tw-gradient-position: to top in oklab;\n  background-image: linear-gradient(var(--tw-gradient-stops));\n}\n.from-amber-500 {\n  --tw-gradient-from: var(--color-amber-500);\n  --tw-gradient-stops: var(--tw-gradient-via-stops, var(--tw-gradient-position), var(--tw-gradient-from) var(--tw-gradient-from-position), var(--tw-gradient-to) var(--tw-gradient-to-position));\n}\n.from-indigo-500 {\n  --tw-gradient-from: var(--color-indigo-500);\n  --tw-gradient-stops: var(--tw-gradient-via-stops, var(--tw-gradient-position), var(--tw-gradient-from) var(--tw-gradient-from-position), var(--tw-gradient-to) var(--tw-gradient-to-position));\n}\n.from-indigo-500\\/20 {\n  --tw-gradient-from: color-mix(in srgb, oklch(58.5% 0.233 277.117) 20%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-gradient-from: color-mix(in oklab, var(--color-indigo-500) 20%, transparent);\n  }\n  --tw-gradient-stops: var(--tw-gradient-via-stops, var(--tw-gradient-position), var(--tw-gradient-from) var(--tw-gradient-from-position), var(--tw-gradient-to) var(--tw-gradient-to-position));\n}\n.from-indigo-950\\/70 {\n  --tw-gradient-from: color-mix(in srgb, oklch(25.7% 0.09 281.288) 70%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-gradient-from: color-mix(in oklab, var(--color-indigo-950) 70%, transparent);\n  }\n  --tw-gradient-stops: var(--tw-gradient-via-stops, var(--tw-gradient-position), var(--tw-gradient-from) var(--tw-gradient-from-position), var(--tw-gradient-to) var(--tw-gradient-to-position));\n}\n.from-purple-950\\/50 {\n  --tw-gradient-from: color-mix(in srgb, oklch(29.1% 0.149 302.717) 50%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-gradient-from: color-mix(in oklab, var(--color-purple-950) 50%, transparent);\n  }\n  --tw-gradient-stops: var(--tw-gradient-via-stops, var(--tw-gradient-position), var(--tw-gradient-from) var(--tw-gradient-from-position), var(--tw-gradient-to) var(--tw-gradient-to-position));\n}\n.from-rose-600 {\n  --tw-gradient-from: var(--color-rose-600);\n  --tw-gradient-stops: var(--tw-gradient-via-stops, var(--tw-gradient-position), var(--tw-gradient-from) var(--tw-gradient-from-position), var(--tw-gradient-to) var(--tw-gradient-to-position));\n}\n.from-slate-950 {\n  --tw-gradient-from: var(--color-slate-950);\n  --tw-gradient-stops: var(--tw-gradient-via-stops, var(--tw-gradient-position), var(--tw-gradient-from) var(--tw-gradient-from-position), var(--tw-gradient-to) var(--tw-gradient-to-position));\n}\n.via-slate-900\\/80 {\n  --tw-gradient-via: color-mix(in srgb, oklch(20.8% 0.042 265.755) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-gradient-via: color-mix(in oklab, var(--color-slate-900) 80%, transparent);\n  }\n  --tw-gradient-via-stops: var(--tw-gradient-position), var(--tw-gradient-from) var(--tw-gradient-from-position), var(--tw-gradient-via) var(--tw-gradient-via-position), var(--tw-gradient-to) var(--tw-gradient-to-position);\n  --tw-gradient-stops: var(--tw-gradient-via-stops);\n}\n.via-slate-900\\/90 {\n  --tw-gradient-via: color-mix(in srgb, oklch(20.8% 0.042 265.755) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-gradient-via: color-mix(in oklab, var(--color-slate-900) 90%, transparent);\n  }\n  --tw-gradient-via-stops: var(--tw-gradient-position), var(--tw-gradient-from) var(--tw-gradient-from-position), var(--tw-gradient-via) var(--tw-gradient-via-position), var(--tw-gradient-to) var(--tw-gradient-to-position);\n  --tw-gradient-stops: var(--tw-gradient-via-stops);\n}\n.to-indigo-600 {\n  --tw-gradient-to: var(--color-indigo-600);\n  --tw-gradient-stops: var(--tw-gradient-via-stops, var(--tw-gradient-position), var(--tw-gradient-from) var(--tw-gradient-from-position), var(--tw-gradient-to) var(--tw-gradient-to-position));\n}\n.to-indigo-700 {\n  --tw-gradient-to: var(--color-indigo-700);\n  --tw-gradient-stops: var(--tw-gradient-via-stops, var(--tw-gradient-position), var(--tw-gradient-from) var(--tw-gradient-from-position), var(--tw-gradient-to) var(--tw-gradient-to-position));\n}\n.to-purple-500\\/20 {\n  --tw-gradient-to: color-mix(in srgb, oklch(62.7% 0.265 303.9) 20%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-gradient-to: color-mix(in oklab, var(--color-purple-500) 20%, transparent);\n  }\n  --tw-gradient-stops: var(--tw-gradient-via-stops, var(--tw-gradient-position), var(--tw-gradient-from) var(--tw-gradient-from-position), var(--tw-gradient-to) var(--tw-gradient-to-position));\n}\n.to-purple-950\\/60 {\n  --tw-gradient-to: color-mix(in srgb, oklch(29.1% 0.149 302.717) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-gradient-to: color-mix(in oklab, var(--color-purple-950) 60%, transparent);\n  }\n  --tw-gradient-stops: var(--tw-gradient-via-stops, var(--tw-gradient-position), var(--tw-gradient-from) var(--tw-gradient-from-position), var(--tw-gradient-to) var(--tw-gradient-to-position));\n}\n.to-rose-800 {\n  --tw-gradient-to: var(--color-rose-800);\n  --tw-gradient-stops: var(--tw-gradient-via-stops, var(--tw-gradient-position), var(--tw-gradient-from) var(--tw-gradient-from-position), var(--tw-gradient-to) var(--tw-gradient-to-position));\n}\n.to-slate-900\\/80 {\n  --tw-gradient-to: color-mix(in srgb, oklch(20.8% 0.042 265.755) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-gradient-to: color-mix(in oklab, var(--color-slate-900) 80%, transparent);\n  }\n  --tw-gradient-stops: var(--tw-gradient-via-stops, var(--tw-gradient-position), var(--tw-gradient-from) var(--tw-gradient-from-position), var(--tw-gradient-to) var(--tw-gradient-to-position));\n}\n.to-transparent {\n  --tw-gradient-to: transparent;\n  --tw-gradient-stops: var(--tw-gradient-via-stops, var(--tw-gradient-position), var(--tw-gradient-from) var(--tw-gradient-from-position), var(--tw-gradient-to) var(--tw-gradient-to-position));\n}\n.p-0 {\n  padding: 0px;\n}\n.p-0\\.5 {\n  padding: calc(var(--spacing) * 0.5);\n}\n.p-1 {\n  padding: var(--spacing);\n}\n.p-1\\.5 {\n  padding: calc(var(--spacing) * 1.5);\n}\n.p-2 {\n  padding: calc(var(--spacing) * 2);\n}\n.p-2\\.5 {\n  padding: calc(var(--spacing) * 2.5);\n}\n.p-3 {\n  padding: calc(var(--spacing) * 3);\n}\n.p-3\\.5 {\n  padding: calc(var(--spacing) * 3.5);\n}\n.p-4 {\n  padding: calc(var(--spacing) * 4);\n}\n.p-4\\.5 {\n  padding: calc(var(--spacing) * 4.5);\n}\n.p-5 {\n  padding: calc(var(--spacing) * 5);\n}\n.p-6 {\n  padding: calc(var(--spacing) * 6);\n}\n.p-10 {\n  padding: calc(var(--spacing) * 10);\n}\n.p-12 {\n  padding: calc(var(--spacing) * 12);\n}\n.px-1 {\n  padding-inline: var(--spacing);\n}\n.px-1\\.5 {\n  padding-inline: calc(var(--spacing) * 1.5);\n}\n.px-2 {\n  padding-inline: calc(var(--spacing) * 2);\n}\n.px-2\\.5 {\n  padding-inline: calc(var(--spacing) * 2.5);\n}\n.px-3 {\n  padding-inline: calc(var(--spacing) * 3);\n}\n.px-3\\.5 {\n  padding-inline: calc(var(--spacing) * 3.5);\n}\n.px-4 {\n  padding-inline: calc(var(--spacing) * 4);\n}\n.px-5 {\n  padding-inline: calc(var(--spacing) * 5);\n}\n.px-6 {\n  padding-inline: calc(var(--spacing) * 6);\n}\n.py-0\\.5 {\n  padding-block: calc(var(--spacing) * 0.5);\n}\n.py-1 {\n  padding-block: var(--spacing);\n}\n.py-1\\.5 {\n  padding-block: calc(var(--spacing) * 1.5);\n}\n.py-2 {\n  padding-block: calc(var(--spacing) * 2);\n}\n.py-2\\.5 {\n  padding-block: calc(var(--spacing) * 2.5);\n}\n.py-3 {\n  padding-block: calc(var(--spacing) * 3);\n}\n.py-3\\.5 {\n  padding-block: calc(var(--spacing) * 3.5);\n}\n.py-4 {\n  padding-block: calc(var(--spacing) * 4);\n}\n.py-6 {\n  padding-block: calc(var(--spacing) * 6);\n}\n.py-10 {\n  padding-block: calc(var(--spacing) * 10);\n}\n.py-12 {\n  padding-block: calc(var(--spacing) * 12);\n}\n.py-20 {\n  padding-block: calc(var(--spacing) * 20);\n}\n.pt-0\\.5 {\n  padding-top: calc(var(--spacing) * 0.5);\n}\n.pt-1 {\n  padding-top: var(--spacing);\n}\n.pt-1\\.5 {\n  padding-top: calc(var(--spacing) * 1.5);\n}\n.pt-2 {\n  padding-top: calc(var(--spacing) * 2);\n}\n.pt-3 {\n  padding-top: calc(var(--spacing) * 3);\n}\n.pt-3\\.5 {\n  padding-top: calc(var(--spacing) * 3.5);\n}\n.pr-2 {\n  padding-right: calc(var(--spacing) * 2);\n}\n.pr-7 {\n  padding-right: calc(var(--spacing) * 7);\n}\n.pb-1 {\n  padding-bottom: var(--spacing);\n}\n.pb-2 {\n  padding-bottom: calc(var(--spacing) * 2);\n}\n.pb-3 {\n  padding-bottom: calc(var(--spacing) * 3);\n}\n.pb-4 {\n  padding-bottom: calc(var(--spacing) * 4);\n}\n.pb-12 {\n  padding-bottom: calc(var(--spacing) * 12);\n}\n.pl-4 {\n  padding-left: calc(var(--spacing) * 4);\n}\n.pl-6 {\n  padding-left: calc(var(--spacing) * 6);\n}\n.pl-8 {\n  padding-left: calc(var(--spacing) * 8);\n}\n.text-center {\n  text-align: center;\n}\n.text-left {\n  text-align: left;\n}\n.text-right {\n  text-align: right;\n}\n.font-mono {\n  font-family: var(--font-mono);\n}\n.font-sans {\n  font-family: var(--font-sans);\n}\n.font-serif {\n  font-family: var(--font-serif);\n}\n.text-2xl {\n  font-size: var(--text-2xl);\n  line-height: var(--tw-leading, var(--text-2xl--line-height));\n}\n.text-4xl {\n  font-size: var(--text-4xl);\n  line-height: var(--tw-leading, var(--text-4xl--line-height));\n}\n.text-base {\n  font-size: var(--text-base);\n  line-height: var(--tw-leading, var(--text-base--line-height));\n}\n.text-lg {\n  font-size: var(--text-lg);\n  line-height: var(--tw-leading, var(--text-lg--line-height));\n}\n.text-sm {\n  font-size: var(--text-sm);\n  line-height: var(--tw-leading, var(--text-sm--line-height));\n}\n.text-xl {\n  font-size: var(--text-xl);\n  line-height: var(--tw-leading, var(--text-xl--line-height));\n}\n.text-xs {\n  font-size: var(--text-xs);\n  line-height: var(--tw-leading, var(--text-xs--line-height));\n}\n.text-\\[0\\.625rem\\] {\n  font-size: 0.625rem;\n}\n.text-\\[0\\.6875rem\\] {\n  font-size: 0.6875rem;\n}\n.text-\\[9px\\] {\n  font-size: 9px;\n}\n.text-\\[10px\\] {\n  font-size: 10px;\n}\n.text-\\[11px\\] {\n  font-size: 11px;\n}\n.text-\\[13px\\] {\n  font-size: 13px;\n}\n.leading-none {\n  --tw-leading: 1;\n  line-height: 1;\n}\n.leading-relaxed {\n  --tw-leading: var(--leading-relaxed);\n  line-height: var(--leading-relaxed);\n}\n.leading-snug {\n  --tw-leading: var(--leading-snug);\n  line-height: var(--leading-snug);\n}\n.leading-tight {\n  --tw-leading: var(--leading-tight);\n  line-height: var(--leading-tight);\n}\n.font-bold {\n  --tw-font-weight: var(--font-weight-bold);\n  font-weight: var(--font-weight-bold);\n}\n.font-extrabold {\n  --tw-font-weight: var(--font-weight-extrabold);\n  font-weight: var(--font-weight-extrabold);\n}\n.font-medium {\n  --tw-font-weight: var(--font-weight-medium);\n  font-weight: var(--font-weight-medium);\n}\n.font-normal {\n  --tw-font-weight: var(--font-weight-normal);\n  font-weight: var(--font-weight-normal);\n}\n.font-semibold {\n  --tw-font-weight: var(--font-weight-semibold);\n  font-weight: var(--font-weight-semibold);\n}\n.tracking-tight {\n  --tw-tracking: var(--tracking-tight);\n  letter-spacing: var(--tracking-tight);\n}\n.tracking-wide {\n  --tw-tracking: var(--tracking-wide);\n  letter-spacing: var(--tracking-wide);\n}\n.tracking-wider {\n  --tw-tracking: var(--tracking-wider);\n  letter-spacing: var(--tracking-wider);\n}\n.break-words {\n  overflow-wrap: break-word;\n}\n.break-all {\n  word-break: break-all;\n}\n.whitespace-nowrap {\n  white-space: nowrap;\n}\n.whitespace-pre-line {\n  white-space: pre-line;\n}\n.whitespace-pre-wrap {\n  white-space: pre-wrap;\n}\n.text-amber-200 {\n  color: var(--color-amber-200);\n}\n.text-amber-300 {\n  color: var(--color-amber-300);\n}\n.text-amber-300\\/90 {\n  color: color-mix(in srgb, oklch(87.9% 0.169 91.605) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    color: color-mix(in oklab, var(--color-amber-300) 90%, transparent);\n  }\n}\n.text-amber-400 {\n  color: var(--color-amber-400);\n}\n.text-blue-300 {\n  color: var(--color-blue-300);\n}\n.text-cyan-300 {\n  color: var(--color-cyan-300);\n}\n.text-emerald-100 {\n  color: var(--color-emerald-100);\n}\n.text-emerald-200 {\n  color: var(--color-emerald-200);\n}\n.text-emerald-300 {\n  color: var(--color-emerald-300);\n}\n.text-emerald-300\\/90 {\n  color: color-mix(in srgb, oklch(84.5% 0.143 164.978) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    color: color-mix(in oklab, var(--color-emerald-300) 90%, transparent);\n  }\n}\n.text-emerald-400 {\n  color: var(--color-emerald-400);\n}\n.text-emerald-400\\/90 {\n  color: color-mix(in srgb, oklch(76.5% 0.177 163.223) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    color: color-mix(in oklab, var(--color-emerald-400) 90%, transparent);\n  }\n}\n.text-emerald-600 {\n  color: var(--color-emerald-600);\n}\n.text-fuchsia-300 {\n  color: var(--color-fuchsia-300);\n}\n.text-indigo-100 {\n  color: var(--color-indigo-100);\n}\n.text-indigo-200 {\n  color: var(--color-indigo-200);\n}\n.text-indigo-300 {\n  color: var(--color-indigo-300);\n}\n.text-indigo-400 {\n  color: var(--color-indigo-400);\n}\n.text-indigo-400\\/90 {\n  color: color-mix(in srgb, oklch(67.3% 0.182 276.935) 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    color: color-mix(in oklab, var(--color-indigo-400) 90%, transparent);\n  }\n}\n.text-indigo-600 {\n  color: var(--color-indigo-600);\n}\n.text-orange-300 {\n  color: var(--color-orange-300);\n}\n.text-purple-100 {\n  color: var(--color-purple-100);\n}\n.text-purple-200 {\n  color: var(--color-purple-200);\n}\n.text-purple-300 {\n  color: var(--color-purple-300);\n}\n.text-purple-400 {\n  color: var(--color-purple-400);\n}\n.text-red-300 {\n  color: var(--color-red-300);\n}\n.text-rose-200 {\n  color: var(--color-rose-200);\n}\n.text-rose-300 {\n  color: var(--color-rose-300);\n}\n.text-rose-400 {\n  color: var(--color-rose-400);\n}\n.text-sky-200 {\n  color: var(--color-sky-200);\n}\n.text-sky-300 {\n  color: var(--color-sky-300);\n}\n.text-sky-400 {\n  color: var(--color-sky-400);\n}\n.text-slate-100 {\n  color: var(--color-slate-100);\n}\n.text-slate-200 {\n  color: var(--color-slate-200);\n}\n.text-slate-300 {\n  color: var(--color-slate-300);\n}\n.text-slate-400 {\n  color: var(--color-slate-400);\n}\n.text-slate-500 {\n  color: var(--color-slate-500);\n}\n.text-teal-200 {\n  color: var(--color-teal-200);\n}\n.text-teal-300 {\n  color: var(--color-teal-300);\n}\n.text-teal-400 {\n  color: var(--color-teal-400);\n}\n.text-violet-300 {\n  color: var(--color-violet-300);\n}\n.text-white {\n  color: var(--color-white);\n}\n.capitalize {\n  text-transform: capitalize;\n}\n.uppercase {\n  text-transform: uppercase;\n}\n.italic {\n  font-style: italic;\n}\n.tabular-nums {\n  --tw-numeric-spacing: tabular-nums;\n  font-variant-numeric: var(--tw-ordinal,) var(--tw-slashed-zero,) var(--tw-numeric-figure,) var(--tw-numeric-spacing,) var(--tw-numeric-fraction,);\n}\n.no-underline {\n  text-decoration-line: none;\n}\n.underline {\n  text-decoration-line: underline;\n}\n.decoration-purple-500\\/50 {\n  text-decoration-color: color-mix(in srgb, oklch(62.7% 0.265 303.9) 50%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    text-decoration-color: color-mix(in oklab, var(--color-purple-500) 50%, transparent);\n  }\n}\n.underline-offset-2 {\n  text-underline-offset: 2px;\n}\n.placeholder-slate-400::placeholder {\n  color: var(--color-slate-400);\n}\n.placeholder-slate-500::placeholder {\n  color: var(--color-slate-500);\n}\n.opacity-60 {\n  opacity: 60%;\n}\n.opacity-65 {\n  opacity: 65%;\n}\n.opacity-70 {\n  opacity: 70%;\n}\n.opacity-90 {\n  opacity: 90%;\n}\n.shadow-2xl {\n  --tw-shadow: 0 25px 50px -12px var(--tw-shadow-color, rgb(0 0 0 / 0.25));\n  box-shadow: var(--tw-inset-shadow), var(--tw-inset-ring-shadow), var(--tw-ring-offset-shadow), var(--tw-ring-shadow), var(--tw-shadow);\n}\n.shadow-2xs {\n  --tw-shadow: 0 1px var(--tw-shadow-color, rgb(0 0 0 / 0.05));\n  box-shadow: var(--tw-inset-shadow), var(--tw-inset-ring-shadow), var(--tw-ring-offset-shadow), var(--tw-ring-shadow), var(--tw-shadow);\n}\n.shadow-inner {\n  --tw-shadow: inset 0 2px 4px 0 var(--tw-shadow-color, rgb(0 0 0 / 0.05));\n  box-shadow: var(--tw-inset-shadow), var(--tw-inset-ring-shadow), var(--tw-ring-offset-shadow), var(--tw-ring-shadow), var(--tw-shadow);\n}\n.shadow-lg {\n  --tw-shadow: 0 10px 15px -3px var(--tw-shadow-color, rgb(0 0 0 / 0.1)), 0 4px 6px -4px var(--tw-shadow-color, rgb(0 0 0 / 0.1));\n  box-shadow: var(--tw-inset-shadow), var(--tw-inset-ring-shadow), var(--tw-ring-offset-shadow), var(--tw-ring-shadow), var(--tw-shadow);\n}\n.shadow-md {\n  --tw-shadow: 0 4px 6px -1px var(--tw-shadow-color, rgb(0 0 0 / 0.1)), 0 2px 4px -2px var(--tw-shadow-color, rgb(0 0 0 / 0.1));\n  box-shadow: var(--tw-inset-shadow), var(--tw-inset-ring-shadow), var(--tw-ring-offset-shadow), var(--tw-ring-shadow), var(--tw-shadow);\n}\n.shadow-sm {\n  --tw-shadow: 0 1px 3px 0 var(--tw-shadow-color, rgb(0 0 0 / 0.1)), 0 1px 2px -1px var(--tw-shadow-color, rgb(0 0 0 / 0.1));\n  box-shadow: var(--tw-inset-shadow), var(--tw-inset-ring-shadow), var(--tw-ring-offset-shadow), var(--tw-ring-shadow), var(--tw-shadow);\n}\n.shadow-xl {\n  --tw-shadow: 0 20px 25px -5px var(--tw-shadow-color, rgb(0 0 0 / 0.1)), 0 8px 10px -6px var(--tw-shadow-color, rgb(0 0 0 / 0.1));\n  box-shadow: var(--tw-inset-shadow), var(--tw-inset-ring-shadow), var(--tw-ring-offset-shadow), var(--tw-ring-shadow), var(--tw-shadow);\n}\n.shadow-xs {\n  --tw-shadow: 0 1px 2px 0 var(--tw-shadow-color, rgb(0 0 0 / 0.05));\n  box-shadow: var(--tw-inset-shadow), var(--tw-inset-ring-shadow), var(--tw-ring-offset-shadow), var(--tw-ring-shadow), var(--tw-shadow);\n}\n.ring-0 {\n  --tw-ring-shadow: var(--tw-ring-inset,) 0 0 0 calc(0px + var(--tw-ring-offset-width)) var(--tw-ring-color, currentcolor);\n  box-shadow: var(--tw-inset-shadow), var(--tw-inset-ring-shadow), var(--tw-ring-offset-shadow), var(--tw-ring-shadow), var(--tw-shadow);\n}\n.ring-1 {\n  --tw-ring-shadow: var(--tw-ring-inset,) 0 0 0 calc(1px + var(--tw-ring-offset-width)) var(--tw-ring-color, currentcolor);\n  box-shadow: var(--tw-inset-shadow), var(--tw-inset-ring-shadow), var(--tw-ring-offset-shadow), var(--tw-ring-shadow), var(--tw-shadow);\n}\n.ring-2 {\n  --tw-ring-shadow: var(--tw-ring-inset,) 0 0 0 calc(2px + var(--tw-ring-offset-width)) var(--tw-ring-color, currentcolor);\n  box-shadow: var(--tw-inset-shadow), var(--tw-inset-ring-shadow), var(--tw-ring-offset-shadow), var(--tw-ring-shadow), var(--tw-shadow);\n}\n.shadow-amber-600\\/30 {\n  --tw-shadow-color: color-mix(in srgb, oklch(66.6% 0.179 58.318) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-shadow-color: color-mix(in oklab, color-mix(in oklab, var(--color-amber-600) 30%, transparent) var(--tw-shadow-alpha), transparent);\n  }\n}\n.shadow-black\\/90 {\n  --tw-shadow-color: color-mix(in srgb, #000 90%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-shadow-color: color-mix(in oklab, color-mix(in oklab, var(--color-black) 90%, transparent) var(--tw-shadow-alpha), transparent);\n  }\n}\n.shadow-emerald-950\\/80 {\n  --tw-shadow-color: color-mix(in srgb, oklch(26.2% 0.051 172.552) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-shadow-color: color-mix(in oklab, color-mix(in oklab, var(--color-emerald-950) 80%, transparent) var(--tw-shadow-alpha), transparent);\n  }\n}\n.shadow-indigo-500\\/10 {\n  --tw-shadow-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 10%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-shadow-color: color-mix(in oklab, color-mix(in oklab, var(--color-indigo-500) 10%, transparent) var(--tw-shadow-alpha), transparent);\n  }\n}\n.shadow-indigo-600\\/30 {\n  --tw-shadow-color: color-mix(in srgb, oklch(51.1% 0.262 276.966) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-shadow-color: color-mix(in oklab, color-mix(in oklab, var(--color-indigo-600) 30%, transparent) var(--tw-shadow-alpha), transparent);\n  }\n}\n.shadow-indigo-950\\/80 {\n  --tw-shadow-color: color-mix(in srgb, oklch(25.7% 0.09 281.288) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-shadow-color: color-mix(in oklab, color-mix(in oklab, var(--color-indigo-950) 80%, transparent) var(--tw-shadow-alpha), transparent);\n  }\n}\n.shadow-purple-600\\/20 {\n  --tw-shadow-color: color-mix(in srgb, oklch(55.8% 0.288 302.321) 20%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-shadow-color: color-mix(in oklab, color-mix(in oklab, var(--color-purple-600) 20%, transparent) var(--tw-shadow-alpha), transparent);\n  }\n}\n.shadow-purple-600\\/30 {\n  --tw-shadow-color: color-mix(in srgb, oklch(55.8% 0.288 302.321) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-shadow-color: color-mix(in oklab, color-mix(in oklab, var(--color-purple-600) 30%, transparent) var(--tw-shadow-alpha), transparent);\n  }\n}\n.shadow-rose-600\\/30 {\n  --tw-shadow-color: color-mix(in srgb, oklch(58.6% 0.253 17.585) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-shadow-color: color-mix(in oklab, color-mix(in oklab, var(--color-rose-600) 30%, transparent) var(--tw-shadow-alpha), transparent);\n  }\n}\n.shadow-rose-950\\/80 {\n  --tw-shadow-color: color-mix(in srgb, oklch(27.1% 0.105 12.094) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-shadow-color: color-mix(in oklab, color-mix(in oklab, var(--color-rose-950) 80%, transparent) var(--tw-shadow-alpha), transparent);\n  }\n}\n.ring-emerald-500\\/20 {\n  --tw-ring-color: color-mix(in srgb, oklch(69.6% 0.17 162.48) 20%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-ring-color: color-mix(in oklab, var(--color-emerald-500) 20%, transparent);\n  }\n}\n.ring-indigo-500\\/30 {\n  --tw-ring-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-ring-color: color-mix(in oklab, var(--color-indigo-500) 30%, transparent);\n  }\n}\n.ring-indigo-500\\/40 {\n  --tw-ring-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-ring-color: color-mix(in oklab, var(--color-indigo-500) 40%, transparent);\n  }\n}\n.ring-purple-500\\/50 {\n  --tw-ring-color: color-mix(in srgb, oklch(62.7% 0.265 303.9) 50%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-ring-color: color-mix(in oklab, var(--color-purple-500) 50%, transparent);\n  }\n}\n.ring-rose-500\\/30 {\n  --tw-ring-color: color-mix(in srgb, oklch(64.5% 0.246 16.439) 30%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-ring-color: color-mix(in oklab, var(--color-rose-500) 30%, transparent);\n  }\n}\n.filter {\n  filter: var(--tw-blur,) var(--tw-brightness,) var(--tw-contrast,) var(--tw-grayscale,) var(--tw-hue-rotate,) var(--tw-invert,) var(--tw-saturate,) var(--tw-sepia,) var(--tw-drop-shadow,);\n}\n.backdrop-blur-lg {\n  --tw-backdrop-blur: blur(var(--blur-lg));\n  -webkit-backdrop-filter: var(--tw-backdrop-blur,) var(--tw-backdrop-brightness,) var(--tw-backdrop-contrast,) var(--tw-backdrop-grayscale,) var(--tw-backdrop-hue-rotate,) var(--tw-backdrop-invert,) var(--tw-backdrop-opacity,) var(--tw-backdrop-saturate,) var(--tw-backdrop-sepia,);\n  backdrop-filter: var(--tw-backdrop-blur,) var(--tw-backdrop-brightness,) var(--tw-backdrop-contrast,) var(--tw-backdrop-grayscale,) var(--tw-backdrop-hue-rotate,) var(--tw-backdrop-invert,) var(--tw-backdrop-opacity,) var(--tw-backdrop-saturate,) var(--tw-backdrop-sepia,);\n}\n.backdrop-blur-md {\n  --tw-backdrop-blur: blur(var(--blur-md));\n  -webkit-backdrop-filter: var(--tw-backdrop-blur,) var(--tw-backdrop-brightness,) var(--tw-backdrop-contrast,) var(--tw-backdrop-grayscale,) var(--tw-backdrop-hue-rotate,) var(--tw-backdrop-invert,) var(--tw-backdrop-opacity,) var(--tw-backdrop-saturate,) var(--tw-backdrop-sepia,);\n  backdrop-filter: var(--tw-backdrop-blur,) var(--tw-backdrop-brightness,) var(--tw-backdrop-contrast,) var(--tw-backdrop-grayscale,) var(--tw-backdrop-hue-rotate,) var(--tw-backdrop-invert,) var(--tw-backdrop-opacity,) var(--tw-backdrop-saturate,) var(--tw-backdrop-sepia,);\n}\n.backdrop-blur-sm {\n  --tw-backdrop-blur: blur(var(--blur-sm));\n  -webkit-backdrop-filter: var(--tw-backdrop-blur,) var(--tw-backdrop-brightness,) var(--tw-backdrop-contrast,) var(--tw-backdrop-grayscale,) var(--tw-backdrop-hue-rotate,) var(--tw-backdrop-invert,) var(--tw-backdrop-opacity,) var(--tw-backdrop-saturate,) var(--tw-backdrop-sepia,);\n  backdrop-filter: var(--tw-backdrop-blur,) var(--tw-backdrop-brightness,) var(--tw-backdrop-contrast,) var(--tw-backdrop-grayscale,) var(--tw-backdrop-hue-rotate,) var(--tw-backdrop-invert,) var(--tw-backdrop-opacity,) var(--tw-backdrop-saturate,) var(--tw-backdrop-sepia,);\n}\n.backdrop-blur-xl {\n  --tw-backdrop-blur: blur(var(--blur-xl));\n  -webkit-backdrop-filter: var(--tw-backdrop-blur,) var(--tw-backdrop-brightness,) var(--tw-backdrop-contrast,) var(--tw-backdrop-grayscale,) var(--tw-backdrop-hue-rotate,) var(--tw-backdrop-invert,) var(--tw-backdrop-opacity,) var(--tw-backdrop-saturate,) var(--tw-backdrop-sepia,);\n  backdrop-filter: var(--tw-backdrop-blur,) var(--tw-backdrop-brightness,) var(--tw-backdrop-contrast,) var(--tw-backdrop-grayscale,) var(--tw-backdrop-hue-rotate,) var(--tw-backdrop-invert,) var(--tw-backdrop-opacity,) var(--tw-backdrop-saturate,) var(--tw-backdrop-sepia,);\n}\n.backdrop-blur-xs {\n  --tw-backdrop-blur: blur(var(--blur-xs));\n  -webkit-backdrop-filter: var(--tw-backdrop-blur,) var(--tw-backdrop-brightness,) var(--tw-backdrop-contrast,) var(--tw-backdrop-grayscale,) var(--tw-backdrop-hue-rotate,) var(--tw-backdrop-invert,) var(--tw-backdrop-opacity,) var(--tw-backdrop-saturate,) var(--tw-backdrop-sepia,);\n  backdrop-filter: var(--tw-backdrop-blur,) var(--tw-backdrop-brightness,) var(--tw-backdrop-contrast,) var(--tw-backdrop-grayscale,) var(--tw-backdrop-hue-rotate,) var(--tw-backdrop-invert,) var(--tw-backdrop-opacity,) var(--tw-backdrop-saturate,) var(--tw-backdrop-sepia,);\n}\n.transition {\n  transition-property: color, background-color, border-color, outline-color, text-decoration-color, fill, stroke, --tw-gradient-from, --tw-gradient-via, --tw-gradient-to, opacity, box-shadow, transform, translate, scale, rotate, filter, -webkit-backdrop-filter, backdrop-filter, display, content-visibility, overlay, pointer-events;\n  transition-timing-function: var(--tw-ease, var(--default-transition-timing-function));\n  transition-duration: var(--tw-duration, var(--default-transition-duration));\n}\n.transition-all {\n  transition-property: all;\n  transition-timing-function: var(--tw-ease, var(--default-transition-timing-function));\n  transition-duration: var(--tw-duration, var(--default-transition-duration));\n}\n.transition-colors {\n  transition-property: color, background-color, border-color, outline-color, text-decoration-color, fill, stroke, --tw-gradient-from, --tw-gradient-via, --tw-gradient-to;\n  transition-timing-function: var(--tw-ease, var(--default-transition-timing-function));\n  transition-duration: var(--tw-duration, var(--default-transition-duration));\n}\n.transition-transform {\n  transition-property: transform, translate, scale, rotate;\n  transition-timing-function: var(--tw-ease, var(--default-transition-timing-function));\n  transition-duration: var(--tw-duration, var(--default-transition-duration));\n}\n.duration-150 {\n  --tw-duration: 150ms;\n  transition-duration: 150ms;\n}\n.duration-200 {\n  --tw-duration: 200ms;\n  transition-duration: 200ms;\n}\n.ease-in-out {\n  --tw-ease: var(--ease-in-out);\n  transition-timing-function: var(--ease-in-out);\n}\n.outline-none {\n  --tw-outline-style: none;\n  outline-style: none;\n}\n.select-all {\n  -webkit-user-select: all;\n  user-select: all;\n}\n.select-none {\n  -webkit-user-select: none;\n  user-select: none;\n}\n.select-text {\n  -webkit-user-select: text;\n  user-select: text;\n}\n@media (hover: hover) {\n  .group-hover\\:text-slate-200:is(:where(.group):hover *) {\n    color: var(--color-slate-200);\n  }\n  .group-hover\\:text-white:is(:where(.group):hover *) {\n    color: var(--color-white);\n  }\n  .group-hover\\/item\\:text-white:is(:where(.group\\/item):hover *) {\n    color: var(--color-white);\n  }\n  .group-hover\\/item\\:opacity-100:is(:where(.group\\/item):hover *) {\n    opacity: 100%;\n  }\n}\n.focus-within\\:border-indigo-500:focus-within {\n  border-color: var(--color-indigo-500);\n}\n.focus-within\\:border-indigo-500\\/80:focus-within {\n  border-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 80%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    border-color: color-mix(in oklab, var(--color-indigo-500) 80%, transparent);\n  }\n}\n.focus-within\\:ring-1:focus-within {\n  --tw-ring-shadow: var(--tw-ring-inset,) 0 0 0 calc(1px + var(--tw-ring-offset-width)) var(--tw-ring-color, currentcolor);\n  box-shadow: var(--tw-inset-shadow), var(--tw-inset-ring-shadow), var(--tw-ring-offset-shadow), var(--tw-ring-shadow), var(--tw-shadow);\n}\n.focus-within\\:ring-indigo-500\\/40:focus-within {\n  --tw-ring-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 40%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-ring-color: color-mix(in oklab, var(--color-indigo-500) 40%, transparent);\n  }\n}\n@media (hover: hover) {\n  .hover\\:border-amber-700:hover {\n    border-color: var(--color-amber-700);\n  }\n  .hover\\:border-amber-800\\/40:hover {\n    border-color: color-mix(in srgb, oklch(47.3% 0.137 46.201) 40%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:border-amber-800\\/40:hover {\n      border-color: color-mix(in oklab, var(--color-amber-800) 40%, transparent);\n    }\n  }\n  .hover\\:border-emerald-600\\/80:hover {\n    border-color: color-mix(in srgb, oklch(59.6% 0.145 163.225) 80%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:border-emerald-600\\/80:hover {\n      border-color: color-mix(in oklab, var(--color-emerald-600) 80%, transparent);\n    }\n  }\n  .hover\\:border-indigo-400\\/80:hover {\n    border-color: color-mix(in srgb, oklch(67.3% 0.182 276.935) 80%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:border-indigo-400\\/80:hover {\n      border-color: color-mix(in oklab, var(--color-indigo-400) 80%, transparent);\n    }\n  }\n  .hover\\:border-rose-700\\/70:hover {\n    border-color: color-mix(in srgb, oklch(51.4% 0.222 16.935) 70%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:border-rose-700\\/70:hover {\n      border-color: color-mix(in oklab, var(--color-rose-700) 70%, transparent);\n    }\n  }\n  .hover\\:border-rose-800\\/60:hover {\n    border-color: color-mix(in srgb, oklch(45.5% 0.188 13.697) 60%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:border-rose-800\\/60:hover {\n      border-color: color-mix(in oklab, var(--color-rose-800) 60%, transparent);\n    }\n  }\n  .hover\\:border-slate-500:hover {\n    border-color: var(--color-slate-500);\n  }\n  .hover\\:border-slate-600:hover {\n    border-color: var(--color-slate-600);\n  }\n  .hover\\:border-slate-700:hover {\n    border-color: var(--color-slate-700);\n  }\n  .hover\\:border-slate-700\\/80:hover {\n    border-color: color-mix(in srgb, oklch(37.2% 0.044 257.287) 80%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:border-slate-700\\/80:hover {\n      border-color: color-mix(in oklab, var(--color-slate-700) 80%, transparent);\n    }\n  }\n  .hover\\:bg-amber-500:hover {\n    background-color: var(--color-amber-500);\n  }\n  .hover\\:bg-amber-500\\/20:hover {\n    background-color: color-mix(in srgb, oklch(76.9% 0.188 70.08) 20%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-amber-500\\/20:hover {\n      background-color: color-mix(in oklab, var(--color-amber-500) 20%, transparent);\n    }\n  }\n  .hover\\:bg-amber-600:hover {\n    background-color: var(--color-amber-600);\n  }\n  .hover\\:bg-amber-900:hover {\n    background-color: var(--color-amber-900);\n  }\n  .hover\\:bg-amber-900\\/60:hover {\n    background-color: color-mix(in srgb, oklch(41.4% 0.112 45.904) 60%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-amber-900\\/60:hover {\n      background-color: color-mix(in oklab, var(--color-amber-900) 60%, transparent);\n    }\n  }\n  .hover\\:bg-amber-900\\/70:hover {\n    background-color: color-mix(in srgb, oklch(41.4% 0.112 45.904) 70%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-amber-900\\/70:hover {\n      background-color: color-mix(in oklab, var(--color-amber-900) 70%, transparent);\n    }\n  }\n  .hover\\:bg-amber-950\\/30:hover {\n    background-color: color-mix(in srgb, oklch(27.9% 0.077 45.635) 30%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-amber-950\\/30:hover {\n      background-color: color-mix(in oklab, var(--color-amber-950) 30%, transparent);\n    }\n  }\n  .hover\\:bg-emerald-500:hover {\n    background-color: var(--color-emerald-500);\n  }\n  .hover\\:bg-emerald-500\\/30:hover {\n    background-color: color-mix(in srgb, oklch(69.6% 0.17 162.48) 30%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-emerald-500\\/30:hover {\n      background-color: color-mix(in oklab, var(--color-emerald-500) 30%, transparent);\n    }\n  }\n  .hover\\:bg-emerald-600:hover {\n    background-color: var(--color-emerald-600);\n  }\n  .hover\\:bg-emerald-700\\/80:hover {\n    background-color: color-mix(in srgb, oklch(50.8% 0.118 165.612) 80%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-emerald-700\\/80:hover {\n      background-color: color-mix(in oklab, var(--color-emerald-700) 80%, transparent);\n    }\n  }\n  .hover\\:bg-emerald-900:hover {\n    background-color: var(--color-emerald-900);\n  }\n  .hover\\:bg-fuchsia-900\\/70:hover {\n    background-color: color-mix(in srgb, oklch(40.1% 0.17 325.612) 70%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-fuchsia-900\\/70:hover {\n      background-color: color-mix(in oklab, var(--color-fuchsia-900) 70%, transparent);\n    }\n  }\n  .hover\\:bg-indigo-500:hover {\n    background-color: var(--color-indigo-500);\n  }\n  .hover\\:bg-indigo-500\\/25:hover {\n    background-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 25%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-indigo-500\\/25:hover {\n      background-color: color-mix(in oklab, var(--color-indigo-500) 25%, transparent);\n    }\n  }\n  .hover\\:bg-indigo-500\\/30:hover {\n    background-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 30%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-indigo-500\\/30:hover {\n      background-color: color-mix(in oklab, var(--color-indigo-500) 30%, transparent);\n    }\n  }\n  .hover\\:bg-indigo-600:hover {\n    background-color: var(--color-indigo-600);\n  }\n  .hover\\:bg-indigo-600\\/35:hover {\n    background-color: color-mix(in srgb, oklch(51.1% 0.262 276.966) 35%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-indigo-600\\/35:hover {\n      background-color: color-mix(in oklab, var(--color-indigo-600) 35%, transparent);\n    }\n  }\n  .hover\\:bg-indigo-600\\/40:hover {\n    background-color: color-mix(in srgb, oklch(51.1% 0.262 276.966) 40%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-indigo-600\\/40:hover {\n      background-color: color-mix(in oklab, var(--color-indigo-600) 40%, transparent);\n    }\n  }\n  .hover\\:bg-indigo-900:hover {\n    background-color: var(--color-indigo-900);\n  }\n  .hover\\:bg-indigo-900\\/50:hover {\n    background-color: color-mix(in srgb, oklch(35.9% 0.144 278.697) 50%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-indigo-900\\/50:hover {\n      background-color: color-mix(in oklab, var(--color-indigo-900) 50%, transparent);\n    }\n  }\n  .hover\\:bg-purple-500:hover {\n    background-color: var(--color-purple-500);\n  }\n  .hover\\:bg-purple-500\\/30:hover {\n    background-color: color-mix(in srgb, oklch(62.7% 0.265 303.9) 30%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-purple-500\\/30:hover {\n      background-color: color-mix(in oklab, var(--color-purple-500) 30%, transparent);\n    }\n  }\n  .hover\\:bg-purple-800:hover {\n    background-color: var(--color-purple-800);\n  }\n  .hover\\:bg-purple-900:hover {\n    background-color: var(--color-purple-900);\n  }\n  .hover\\:bg-rose-500:hover {\n    background-color: var(--color-rose-500);\n  }\n  .hover\\:bg-rose-500\\/20:hover {\n    background-color: color-mix(in srgb, oklch(64.5% 0.246 16.439) 20%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-rose-500\\/20:hover {\n      background-color: color-mix(in oklab, var(--color-rose-500) 20%, transparent);\n    }\n  }\n  .hover\\:bg-rose-900:hover {\n    background-color: var(--color-rose-900);\n  }\n  .hover\\:bg-rose-900\\/60:hover {\n    background-color: color-mix(in srgb, oklch(41% 0.159 10.272) 60%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-rose-900\\/60:hover {\n      background-color: color-mix(in oklab, var(--color-rose-900) 60%, transparent);\n    }\n  }\n  .hover\\:bg-rose-900\\/70:hover {\n    background-color: color-mix(in srgb, oklch(41% 0.159 10.272) 70%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-rose-900\\/70:hover {\n      background-color: color-mix(in oklab, var(--color-rose-900) 70%, transparent);\n    }\n  }\n  .hover\\:bg-rose-950\\/30:hover {\n    background-color: color-mix(in srgb, oklch(27.1% 0.105 12.094) 30%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-rose-950\\/30:hover {\n      background-color: color-mix(in oklab, var(--color-rose-950) 30%, transparent);\n    }\n  }\n  .hover\\:bg-rose-950\\/40:hover {\n    background-color: color-mix(in srgb, oklch(27.1% 0.105 12.094) 40%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-rose-950\\/40:hover {\n      background-color: color-mix(in oklab, var(--color-rose-950) 40%, transparent);\n    }\n  }\n  .hover\\:bg-rose-950\\/50:hover {\n    background-color: color-mix(in srgb, oklch(27.1% 0.105 12.094) 50%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-rose-950\\/50:hover {\n      background-color: color-mix(in oklab, var(--color-rose-950) 50%, transparent);\n    }\n  }\n  .hover\\:bg-rose-950\\/70:hover {\n    background-color: color-mix(in srgb, oklch(27.1% 0.105 12.094) 70%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-rose-950\\/70:hover {\n      background-color: color-mix(in oklab, var(--color-rose-950) 70%, transparent);\n    }\n  }\n  .hover\\:bg-sky-500\\/25:hover {\n    background-color: color-mix(in srgb, oklch(68.5% 0.169 237.323) 25%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-sky-500\\/25:hover {\n      background-color: color-mix(in oklab, var(--color-sky-500) 25%, transparent);\n    }\n  }\n  .hover\\:bg-sky-500\\/30:hover {\n    background-color: color-mix(in srgb, oklch(68.5% 0.169 237.323) 30%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-sky-500\\/30:hover {\n      background-color: color-mix(in oklab, var(--color-sky-500) 30%, transparent);\n    }\n  }\n  .hover\\:bg-slate-700:hover {\n    background-color: var(--color-slate-700);\n  }\n  .hover\\:bg-slate-700\\/80:hover {\n    background-color: color-mix(in srgb, oklch(37.2% 0.044 257.287) 80%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-slate-700\\/80:hover {\n      background-color: color-mix(in oklab, var(--color-slate-700) 80%, transparent);\n    }\n  }\n  .hover\\:bg-slate-700\\/90:hover {\n    background-color: color-mix(in srgb, oklch(37.2% 0.044 257.287) 90%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-slate-700\\/90:hover {\n      background-color: color-mix(in oklab, var(--color-slate-700) 90%, transparent);\n    }\n  }\n  .hover\\:bg-slate-800:hover {\n    background-color: var(--color-slate-800);\n  }\n  .hover\\:bg-slate-800\\/30:hover {\n    background-color: color-mix(in srgb, oklch(27.9% 0.041 260.031) 30%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-slate-800\\/30:hover {\n      background-color: color-mix(in oklab, var(--color-slate-800) 30%, transparent);\n    }\n  }\n  .hover\\:bg-slate-800\\/60:hover {\n    background-color: color-mix(in srgb, oklch(27.9% 0.041 260.031) 60%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-slate-800\\/60:hover {\n      background-color: color-mix(in oklab, var(--color-slate-800) 60%, transparent);\n    }\n  }\n  .hover\\:bg-slate-800\\/70:hover {\n    background-color: color-mix(in srgb, oklch(27.9% 0.041 260.031) 70%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-slate-800\\/70:hover {\n      background-color: color-mix(in oklab, var(--color-slate-800) 70%, transparent);\n    }\n  }\n  .hover\\:bg-slate-800\\/80:hover {\n    background-color: color-mix(in srgb, oklch(27.9% 0.041 260.031) 80%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-slate-800\\/80:hover {\n      background-color: color-mix(in oklab, var(--color-slate-800) 80%, transparent);\n    }\n  }\n  .hover\\:bg-slate-800\\/90:hover {\n    background-color: color-mix(in srgb, oklch(27.9% 0.041 260.031) 90%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-slate-800\\/90:hover {\n      background-color: color-mix(in oklab, var(--color-slate-800) 90%, transparent);\n    }\n  }\n  .hover\\:bg-slate-800\\/95:hover {\n    background-color: color-mix(in srgb, oklch(27.9% 0.041 260.031) 95%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-slate-800\\/95:hover {\n      background-color: color-mix(in oklab, var(--color-slate-800) 95%, transparent);\n    }\n  }\n  .hover\\:bg-teal-900:hover {\n    background-color: var(--color-teal-900);\n  }\n  .hover\\:bg-violet-900\\/60:hover {\n    background-color: color-mix(in srgb, oklch(38% 0.189 293.745) 60%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-violet-900\\/60:hover {\n      background-color: color-mix(in oklab, var(--color-violet-900) 60%, transparent);\n    }\n  }\n  .hover\\:bg-violet-900\\/80:hover {\n    background-color: color-mix(in srgb, oklch(38% 0.189 293.745) 80%, transparent);\n  }\n  @supports (color: color-mix(in lab, red, red)) {\n    .hover\\:bg-violet-900\\/80:hover {\n      background-color: color-mix(in oklab, var(--color-violet-900) 80%, transparent);\n    }\n  }\n  .hover\\:text-amber-200:hover {\n    color: var(--color-amber-200);\n  }\n  .hover\\:text-amber-300:hover {\n    color: var(--color-amber-300);\n  }\n  .hover\\:text-indigo-200:hover {\n    color: var(--color-indigo-200);\n  }\n  .hover\\:text-indigo-300:hover {\n    color: var(--color-indigo-300);\n  }\n  .hover\\:text-purple-100:hover {\n    color: var(--color-purple-100);\n  }\n  .hover\\:text-purple-200:hover {\n    color: var(--color-purple-200);\n  }\n  .hover\\:text-purple-300:hover {\n    color: var(--color-purple-300);\n  }\n  .hover\\:text-rose-200:hover {\n    color: var(--color-rose-200);\n  }\n  .hover\\:text-rose-300:hover {\n    color: var(--color-rose-300);\n  }\n  .hover\\:text-slate-100:hover {\n    color: var(--color-slate-100);\n  }\n  .hover\\:text-slate-200:hover {\n    color: var(--color-slate-200);\n  }\n  .hover\\:text-slate-300:hover {\n    color: var(--color-slate-300);\n  }\n  .hover\\:text-violet-100:hover {\n    color: var(--color-violet-100);\n  }\n  .hover\\:text-white:hover {\n    color: var(--color-white);\n  }\n  .hover\\:underline:hover {\n    text-decoration-line: underline;\n  }\n  .hover\\:decoration-purple-300:hover {\n    text-decoration-color: var(--color-purple-300);\n  }\n  .hover\\:opacity-100:hover {\n    opacity: 100%;\n  }\n  .hover\\:shadow-md:hover {\n    --tw-shadow: 0 4px 6px -1px var(--tw-shadow-color, rgb(0 0 0 / 0.1)), 0 2px 4px -2px var(--tw-shadow-color, rgb(0 0 0 / 0.1));\n    box-shadow: var(--tw-inset-shadow), var(--tw-inset-ring-shadow), var(--tw-ring-offset-shadow), var(--tw-ring-shadow), var(--tw-shadow);\n  }\n}\n.focus\\:border-indigo-500:focus {\n  border-color: var(--color-indigo-500);\n}\n.focus\\:border-purple-500:focus {\n  border-color: var(--color-purple-500);\n}\n.focus\\:ring-0:focus {\n  --tw-ring-shadow: var(--tw-ring-inset,) 0 0 0 calc(0px + var(--tw-ring-offset-width)) var(--tw-ring-color, currentcolor);\n  box-shadow: var(--tw-inset-shadow), var(--tw-inset-ring-shadow), var(--tw-ring-offset-shadow), var(--tw-ring-shadow), var(--tw-shadow);\n}\n.focus\\:ring-1:focus {\n  --tw-ring-shadow: var(--tw-ring-inset,) 0 0 0 calc(1px + var(--tw-ring-offset-width)) var(--tw-ring-color, currentcolor);\n  box-shadow: var(--tw-inset-shadow), var(--tw-inset-ring-shadow), var(--tw-ring-offset-shadow), var(--tw-ring-shadow), var(--tw-shadow);\n}\n.focus\\:ring-2:focus {\n  --tw-ring-shadow: var(--tw-ring-inset,) 0 0 0 calc(2px + var(--tw-ring-offset-width)) var(--tw-ring-color, currentcolor);\n  box-shadow: var(--tw-inset-shadow), var(--tw-inset-ring-shadow), var(--tw-ring-offset-shadow), var(--tw-ring-shadow), var(--tw-shadow);\n}\n.focus\\:ring-indigo-500:focus {\n  --tw-ring-color: var(--color-indigo-500);\n}\n.focus\\:ring-indigo-500\\/60:focus {\n  --tw-ring-color: color-mix(in srgb, oklch(58.5% 0.233 277.117) 60%, transparent);\n  @supports (color: color-mix(in lab, red, red)) {\n    --tw-ring-color: color-mix(in oklab, var(--color-indigo-500) 60%, transparent);\n  }\n}\n.focus\\:ring-purple-500:focus {\n  --tw-ring-color: var(--color-purple-500);\n}\n.focus\\:ring-offset-0:focus {\n  --tw-ring-offset-width: 0px;\n  --tw-ring-offset-shadow: var(--tw-ring-inset,) 0 0 0 var(--tw-ring-offset-width) var(--tw-ring-offset-color);\n}\n.focus\\:outline-none:focus {\n  --tw-outline-style: none;\n  outline-style: none;\n}\n.focus-visible\\:ring-2:focus-visible {\n  --tw-ring-shadow: var(--tw-ring-inset,) 0 0 0 calc(2px + var(--tw-ring-offset-width)) var(--tw-ring-color, currentcolor);\n  box-shadow: var(--tw-inset-shadow), var(--tw-inset-ring-shadow), var(--tw-ring-offset-shadow), var(--tw-ring-shadow), var(--tw-shadow);\n}\n.focus-visible\\:ring-indigo-500:focus-visible {\n  --tw-ring-color: var(--color-indigo-500);\n}\n.focus-visible\\:ring-rose-500:focus-visible {\n  --tw-ring-color: var(--color-rose-500);\n}\n.focus-visible\\:outline-none:focus-visible {\n  --tw-outline-style: none;\n  outline-style: none;\n}\n.active\\:bg-indigo-700:active {\n  background-color: var(--color-indigo-700);\n}\n.active\\:bg-slate-800:active {\n  background-color: var(--color-slate-800);\n}\n.disabled\\:cursor-not-allowed:disabled {\n  cursor: not-allowed;\n}\n.disabled\\:opacity-40:disabled {\n  opacity: 40%;\n}\n.disabled\\:opacity-50:disabled {\n  opacity: 50%;\n}\n@media (width >= 40rem) {\n  .sm\\:-left-\\[39px\\] {\n    left: calc(39px * -1);\n  }\n  .sm\\:mx-0 {\n    margin-inline: 0px;\n  }\n  .sm\\:grid {\n    display: grid;\n  }\n  .sm\\:inline {\n    display: inline;\n  }\n  .sm\\:h-8 {\n    height: calc(var(--spacing) * 8);\n  }\n  .sm\\:h-11 {\n    height: calc(var(--spacing) * 11);\n  }\n  .sm\\:max-h-\\[92dvh\\] {\n    max-height: 92dvh;\n  }\n  .sm\\:max-h-\\[460px\\] {\n    max-height: 460px;\n  }\n  .sm\\:min-h-0 {\n    min-height: 0px;\n  }\n  .sm\\:w-8 {\n    width: calc(var(--spacing) * 8);\n  }\n  .sm\\:w-11 {\n    width: calc(var(--spacing) * 11);\n  }\n  .sm\\:w-56 {\n    width: calc(var(--spacing) * 56);\n  }\n  .sm\\:w-64 {\n    width: calc(var(--spacing) * 64);\n  }\n  .sm\\:w-auto {\n    width: auto;\n  }\n  .sm\\:max-w-\\[320px\\] {\n    max-width: 320px;\n  }\n  .sm\\:min-w-0 {\n    min-width: 0px;\n  }\n  .sm\\:grid-cols-2 {\n    grid-template-columns: repeat(2, minmax(0, 1fr));\n  }\n  .sm\\:grid-cols-3 {\n    grid-template-columns: repeat(3, minmax(0, 1fr));\n  }\n  .sm\\:grid-cols-4 {\n    grid-template-columns: repeat(4, minmax(0, 1fr));\n  }\n  .sm\\:flex-row {\n    flex-direction: row;\n  }\n  .sm\\:items-center {\n    align-items: center;\n  }\n  .sm\\:gap-2\\.5 {\n    gap: calc(var(--spacing) * 2.5);\n  }\n  .sm\\:gap-3 {\n    gap: calc(var(--spacing) * 3);\n  }\n  .sm\\:self-auto {\n    align-self: auto;\n  }\n  .sm\\:self-center {\n    align-self: center;\n  }\n  .sm\\:rounded-2xl {\n    border-radius: var(--radius-2xl);\n  }\n  .sm\\:p-4 {\n    padding: calc(var(--spacing) * 4);\n  }\n  .sm\\:p-5 {\n    padding: calc(var(--spacing) * 5);\n  }\n  .sm\\:p-6 {\n    padding: calc(var(--spacing) * 6);\n  }\n  .sm\\:px-0 {\n    padding-inline: 0px;\n  }\n  .sm\\:px-3 {\n    padding-inline: calc(var(--spacing) * 3);\n  }\n  .sm\\:px-4 {\n    padding-inline: calc(var(--spacing) * 4);\n  }\n  .sm\\:px-6 {\n    padding-inline: calc(var(--spacing) * 6);\n  }\n  .sm\\:py-2\\.5 {\n    padding-block: calc(var(--spacing) * 2.5);\n  }\n  .sm\\:py-3\\.5 {\n    padding-block: calc(var(--spacing) * 3.5);\n  }\n  .sm\\:py-4 {\n    padding-block: calc(var(--spacing) * 4);\n  }\n  .sm\\:pb-0 {\n    padding-bottom: 0px;\n  }\n  .sm\\:pl-8 {\n    padding-left: calc(var(--spacing) * 8);\n  }\n  .sm\\:text-2xl {\n    font-size: var(--text-2xl);\n    line-height: var(--tw-leading, var(--text-2xl--line-height));\n  }\n  .sm\\:text-base {\n    font-size: var(--text-base);\n    line-height: var(--tw-leading, var(--text-base--line-height));\n  }\n  .sm\\:text-sm {\n    font-size: var(--text-sm);\n    line-height: var(--tw-leading, var(--text-sm--line-height));\n  }\n  .sm\\:text-xs {\n    font-size: var(--text-xs);\n    line-height: var(--tw-leading, var(--text-xs--line-height));\n  }\n}\n@media (width >= 48rem) {\n  .md\\:flex {\n    display: flex;\n  }\n  .md\\:hidden {\n    display: none;\n  }\n  .md\\:inline {\n    display: inline;\n  }\n  .md\\:inline-flex {\n    display: inline-flex;\n  }\n  .md\\:min-h-0 {\n    min-height: 0px;\n  }\n  .md\\:w-80 {\n    width: calc(var(--spacing) * 80);\n  }\n  .md\\:w-auto {\n    width: auto;\n  }\n  .md\\:flex-1 {\n    flex: 1;\n  }\n  .md\\:flex-initial {\n    flex: 0 auto;\n  }\n  .md\\:grid-cols-2 {\n    grid-template-columns: repeat(2, minmax(0, 1fr));\n  }\n  .md\\:grid-cols-3 {\n    grid-template-columns: repeat(3, minmax(0, 1fr));\n  }\n  .md\\:flex-row {\n    flex-direction: row;\n  }\n  .md\\:flex-wrap {\n    flex-wrap: wrap;\n  }\n  .md\\:items-center {\n    align-items: center;\n  }\n  .md\\:justify-end {\n    justify-content: flex-end;\n  }\n  .md\\:justify-start {\n    justify-content: flex-start;\n  }\n  .md\\:gap-4 {\n    gap: calc(var(--spacing) * 4);\n  }\n  :where(.md\\:space-y-4 > :not(:last-child)) {\n    --tw-space-y-reverse: 0;\n    margin-block-start: calc(calc(var(--spacing) * 4) * var(--tw-space-y-reverse));\n    margin-block-end: calc(calc(var(--spacing) * 4) * calc(1 - var(--tw-space-y-reverse)));\n  }\n  :where(.md\\:space-y-6 > :not(:last-child)) {\n    --tw-space-y-reverse: 0;\n    margin-block-start: calc(calc(var(--spacing) * 6) * var(--tw-space-y-reverse));\n    margin-block-end: calc(calc(var(--spacing) * 6) * calc(1 - var(--tw-space-y-reverse)));\n  }\n  .md\\:p-6 {\n    padding: calc(var(--spacing) * 6);\n  }\n  .md\\:p-8 {\n    padding: calc(var(--spacing) * 8);\n  }\n  .md\\:py-1 {\n    padding-block: var(--spacing);\n  }\n  .md\\:pb-0 {\n    padding-bottom: 0px;\n  }\n  .md\\:pb-5 {\n    padding-bottom: calc(var(--spacing) * 5);\n  }\n  .md\\:text-3xl {\n    font-size: var(--text-3xl);\n    line-height: var(--tw-leading, var(--text-3xl--line-height));\n  }\n  .md\\:text-sm {\n    font-size: var(--text-sm);\n    line-height: var(--tw-leading, var(--text-sm--line-height));\n  }\n}\n@media (width >= 64rem) {\n  .lg\\:right-6 {\n    right: calc(var(--spacing) * 6);\n  }\n  .lg\\:left-auto {\n    left: auto;\n  }\n  .lg\\:ml-auto {\n    margin-left: auto;\n  }\n  .lg\\:flex {\n    display: flex;\n  }\n  .lg\\:hidden {\n    display: none;\n  }\n  .lg\\:h-7 {\n    height: calc(var(--spacing) * 7);\n  }\n  .lg\\:min-h-\\[520px\\] {\n    min-height: 520px;\n  }\n  .lg\\:w-64 {\n    width: calc(var(--spacing) * 64);\n  }\n  .lg\\:cursor-grab {\n    cursor: grab;\n  }\n  .lg\\:grid-cols-2 {\n    grid-template-columns: repeat(2, minmax(0, 1fr));\n  }\n  .lg\\:grid-cols-3 {\n    grid-template-columns: repeat(3, minmax(0, 1fr));\n  }\n  .lg\\:grid-cols-4 {\n    grid-template-columns: repeat(4, minmax(0, 1fr));\n  }\n  .lg\\:grid-cols-5 {\n    grid-template-columns: repeat(5, minmax(0, 1fr));\n  }\n  .lg\\:grid-cols-6 {\n    grid-template-columns: repeat(6, minmax(0, 1fr));\n  }\n  .lg\\:flex-row {\n    flex-direction: row;\n  }\n  .lg\\:items-center {\n    align-items: center;\n  }\n  .lg\\:text-xs {\n    font-size: var(--text-xs);\n    line-height: var(--tw-leading, var(--text-xs--line-height));\n  }\n  .lg\\:text-\\[10px\\] {\n    font-size: 10px;\n  }\n  .lg\\:active\\:cursor-grabbing:active {\n    cursor: grabbing;\n  }\n}\n@media (width >= 80rem) {\n  .xl\\:inline {\n    display: inline;\n  }\n  .xl\\:grid-cols-3 {\n    grid-template-columns: repeat(3, minmax(0, 1fr));\n  }\n  .xl\\:grid-cols-4 {\n    grid-template-columns: repeat(4, minmax(0, 1fr));\n  }\n}\n:scope, .zerofactory-root {\n  --font-sans: var(--theme-font-sans, -apple-system, BlinkMacSystemFont, \"Segoe UI\", Roboto, sans-serif);\n  -webkit-user-select: text;\n  user-select: text;\n}\n*, *::before, *::after {\n  box-sizing: border-box;\n}\n@layer base {\n  :where(.zerofactory-root) {\n    -webkit-tap-highlight-color: transparent;\n    -webkit-text-size-adjust: 100%;\n    overscroll-behavior-y: contain;\n  }\n  :where(.zerofactory-root button) {\n    background-color: transparent;\n    border: 0;\n    color: inherit;\n    font: inherit;\n    touch-action: manipulation;\n    user-select: none;\n    -webkit-user-select: none;\n    -webkit-touch-callout: none;\n  }\n  :where(.zerofactory-root a), :where(.zerofactory-root [role=\"button\"]) {\n    touch-action: manipulation;\n  }\n  :where(.zerofactory-root [role=\"button\"]) {\n    -webkit-touch-callout: none;\n  }\n  :where(.zerofactory-root input:not([type=\"checkbox\"]):not([type=\"radio\"])), :where(.zerofactory-root textarea), :where(.zerofactory-root select) {\n    color: inherit;\n    font: inherit;\n    border: 0;\n  }\n}\n@media (pointer: coarse) {\n  :where(.zerofactory-root input:not([type=\"checkbox\"]):not([type=\"radio\"])), :where(.zerofactory-root textarea), :where(.zerofactory-root select) {\n    font-size: 16px;\n  }\n}\n:where(.zerofactory-root button:not(:disabled)):active {\n  transform: scale(0.98);\n}\n:where(.zerofactory-root button):focus-visible, :where(.zerofactory-root a):focus-visible, :where(.zerofactory-root [role=\"button\"]):focus-visible, :where(.zerofactory-root input):focus-visible, :where(.zerofactory-root select):focus-visible, :where(.zerofactory-root textarea):focus-visible {\n  outline: 2px solid #818cf8;\n  outline-offset: 2px;\n}\n.zfk-safe-bottom {\n  padding-bottom: max(0.5rem, env(safe-area-inset-bottom, 0px));\n}\n.zfk-safe-bottom-lg {\n  padding-bottom: max(0.75rem, env(safe-area-inset-bottom, 0px));\n}\n.zfk-scroll-contain {\n  overscroll-behavior: contain;\n}\n.zfk-no-scrollbar {\n  scrollbar-width: none;\n  -ms-overflow-style: none;\n}\n.zfk-no-scrollbar::-webkit-scrollbar {\n  display: none;\n}\n\n.zfk-pulse-active {\n  animation: zfk-pulse 2s cubic-bezier(0.4, 0, 0.6, 1) infinite;\n}\n\n.zfk-spinning {\n  display: inline-block;\n  animation: zfk-spin 1s linear infinite;\n}\n.zfk-scrollbar::-webkit-scrollbar {\n  width: 6px;\n  height: 6px;\n}\n.zfk-scrollbar::-webkit-scrollbar-track {\n  background: rgba(15, 23, 42, 0.5);\n}\n.zfk-scrollbar::-webkit-scrollbar-thumb {\n  background: rgba(71, 85, 105, 0.6);\n  border-radius: 9999px;\n}\n.zfk-scrollbar::-webkit-scrollbar-thumb:hover {\n  background: rgba(100, 116, 139, 0.8);\n}\n.zfk-card-dragging {\n  opacity: 0.4;\n  transform: scale(0.98);\n}\n@media (prefers-reduced-motion: reduce) {\n  .zfk-pulse-active, .zfk-spinning {\n    animation: none !important;\n  }\n}\n@property --tw-translate-x {\n  syntax: \"*\";\n  inherits: false;\n  initial-value: 0;\n}\n@property --tw-translate-y {\n  syntax: \"*\";\n  inherits: false;\n  initial-value: 0;\n}\n@property --tw-translate-z {\n  syntax: \"*\";\n  inherits: false;\n  initial-value: 0;\n}\n@property --tw-rotate-x {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-rotate-y {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-rotate-z {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-skew-x {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-skew-y {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-scroll-snap-strictness {\n  syntax: \"*\";\n  inherits: false;\n  initial-value: proximity;\n}\n@property --tw-space-y-reverse {\n  syntax: \"*\";\n  inherits: false;\n  initial-value: 0;\n}\n@property --tw-divide-y-reverse {\n  syntax: \"*\";\n  inherits: false;\n  initial-value: 0;\n}\n@property --tw-border-style {\n  syntax: \"*\";\n  inherits: false;\n  initial-value: solid;\n}\n@property --tw-gradient-position {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-gradient-from {\n  syntax: \"<color>\";\n  inherits: false;\n  initial-value: #0000;\n}\n@property --tw-gradient-via {\n  syntax: \"<color>\";\n  inherits: false;\n  initial-value: #0000;\n}\n@property --tw-gradient-to {\n  syntax: \"<color>\";\n  inherits: false;\n  initial-value: #0000;\n}\n@property --tw-gradient-stops {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-gradient-via-stops {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-gradient-from-position {\n  syntax: \"<length-percentage>\";\n  inherits: false;\n  initial-value: 0%;\n}\n@property --tw-gradient-via-position {\n  syntax: \"<length-percentage>\";\n  inherits: false;\n  initial-value: 50%;\n}\n@property --tw-gradient-to-position {\n  syntax: \"<length-percentage>\";\n  inherits: false;\n  initial-value: 100%;\n}\n@property --tw-leading {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-font-weight {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-tracking {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-ordinal {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-slashed-zero {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-numeric-figure {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-numeric-spacing {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-numeric-fraction {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-shadow {\n  syntax: \"*\";\n  inherits: false;\n  initial-value: 0 0 #0000;\n}\n@property --tw-shadow-color {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-shadow-alpha {\n  syntax: \"<percentage>\";\n  inherits: false;\n  initial-value: 100%;\n}\n@property --tw-inset-shadow {\n  syntax: \"*\";\n  inherits: false;\n  initial-value: 0 0 #0000;\n}\n@property --tw-inset-shadow-color {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-inset-shadow-alpha {\n  syntax: \"<percentage>\";\n  inherits: false;\n  initial-value: 100%;\n}\n@property --tw-ring-color {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-ring-shadow {\n  syntax: \"*\";\n  inherits: false;\n  initial-value: 0 0 #0000;\n}\n@property --tw-inset-ring-color {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-inset-ring-shadow {\n  syntax: \"*\";\n  inherits: false;\n  initial-value: 0 0 #0000;\n}\n@property --tw-ring-inset {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-ring-offset-width {\n  syntax: \"<length>\";\n  inherits: false;\n  initial-value: 0px;\n}\n@property --tw-ring-offset-color {\n  syntax: \"*\";\n  inherits: false;\n  initial-value: #fff;\n}\n@property --tw-ring-offset-shadow {\n  syntax: \"*\";\n  inherits: false;\n  initial-value: 0 0 #0000;\n}\n@property --tw-blur {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-brightness {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-contrast {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-grayscale {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-hue-rotate {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-invert {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-opacity {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-saturate {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-sepia {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-drop-shadow {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-drop-shadow-color {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-drop-shadow-alpha {\n  syntax: \"<percentage>\";\n  inherits: false;\n  initial-value: 100%;\n}\n@property --tw-drop-shadow-size {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-backdrop-blur {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-backdrop-brightness {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-backdrop-contrast {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-backdrop-grayscale {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-backdrop-hue-rotate {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-backdrop-invert {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-backdrop-opacity {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-backdrop-saturate {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-backdrop-sepia {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-duration {\n  syntax: \"*\";\n  inherits: false;\n}\n@property --tw-ease {\n  syntax: \"*\";\n  inherits: false;\n}\n\n\n@layer properties {\n  @supports ((-webkit-hyphens: none) and (not (margin-trim: inline))) or ((-moz-orient: inline) and (not (color:rgb(from red r g b)))) {\n    *, ::before, ::after, ::backdrop {\n      --tw-translate-x: 0;\n      --tw-translate-y: 0;\n      --tw-translate-z: 0;\n      --tw-rotate-x: initial;\n      --tw-rotate-y: initial;\n      --tw-rotate-z: initial;\n      --tw-skew-x: initial;\n      --tw-skew-y: initial;\n      --tw-scroll-snap-strictness: proximity;\n      --tw-space-y-reverse: 0;\n      --tw-divide-y-reverse: 0;\n      --tw-border-style: solid;\n      --tw-gradient-position: initial;\n      --tw-gradient-from: #0000;\n      --tw-gradient-via: #0000;\n      --tw-gradient-to: #0000;\n      --tw-gradient-stops: initial;\n      --tw-gradient-via-stops: initial;\n      --tw-gradient-from-position: 0%;\n      --tw-gradient-via-position: 50%;\n      --tw-gradient-to-position: 100%;\n      --tw-leading: initial;\n      --tw-font-weight: initial;\n      --tw-tracking: initial;\n      --tw-ordinal: initial;\n      --tw-slashed-zero: initial;\n      --tw-numeric-figure: initial;\n      --tw-numeric-spacing: initial;\n      --tw-numeric-fraction: initial;\n      --tw-shadow: 0 0 #0000;\n      --tw-shadow-color: initial;\n      --tw-shadow-alpha: 100%;\n      --tw-inset-shadow: 0 0 #0000;\n      --tw-inset-shadow-color: initial;\n      --tw-inset-shadow-alpha: 100%;\n      --tw-ring-color: initial;\n      --tw-ring-shadow: 0 0 #0000;\n      --tw-inset-ring-color: initial;\n      --tw-inset-ring-shadow: 0 0 #0000;\n      --tw-ring-inset: initial;\n      --tw-ring-offset-width: 0px;\n      --tw-ring-offset-color: #fff;\n      --tw-ring-offset-shadow: 0 0 #0000;\n      --tw-blur: initial;\n      --tw-brightness: initial;\n      --tw-contrast: initial;\n      --tw-grayscale: initial;\n      --tw-hue-rotate: initial;\n      --tw-invert: initial;\n      --tw-opacity: initial;\n      --tw-saturate: initial;\n      --tw-sepia: initial;\n      --tw-drop-shadow: initial;\n      --tw-drop-shadow-color: initial;\n      --tw-drop-shadow-alpha: 100%;\n      --tw-drop-shadow-size: initial;\n      --tw-backdrop-blur: initial;\n      --tw-backdrop-brightness: initial;\n      --tw-backdrop-contrast: initial;\n      --tw-backdrop-grayscale: initial;\n      --tw-backdrop-hue-rotate: initial;\n      --tw-backdrop-invert: initial;\n      --tw-backdrop-opacity: initial;\n      --tw-backdrop-saturate: initial;\n      --tw-backdrop-sepia: initial;\n      --tw-duration: initial;\n      --tw-ease: initial;\n    }\n  }\n}\n}\n";
//#endregion
//#region dashboard/src/desktop-entry.jsx
var STYLE_ATTR = "data-zerofactory-desktop-styles";
function ZeroFactoryDesktopPage() {
	return React.createElement("div", {
		className: "zerofactory-root",
		style: {
			height: "100%",
			width: "100%",
			display: "flex",
			flexDirection: "column",
			overflow: "hidden",
			backgroundColor: "#020617",
			color: "#f1f5f9",
			padding: 0,
			boxSizing: "border-box"
		}
	}, React.createElement(ZeroFactoryKanbanApp, null));
}
var desktop_entry_default = {
	id: "zerofactory",
	name: "Zero Factory",
	register(ctx) {
		setRestClient(ctx.rest);
		setHostNavigator(host && typeof host.navigate === "function" ? host.navigate : null);
		const existing = document.head.querySelector(`style[${STYLE_ATTR}]`);
		if (existing) existing.remove();
		const styleEl = document.createElement("style");
		styleEl.setAttribute(STYLE_ATTR, "true");
		styleEl.textContent = style_default;
		document.head.appendChild(styleEl);
		ctx.onDispose(() => {
			styleEl.remove();
			setRestClient(null);
			setHostNavigator(null);
		});
		ctx.registerMany([
			{
				id: "page",
				area: ROUTES_AREA,
				data: { path: "/zerofactory" },
				render: () => React.createElement(ZeroFactoryDesktopPage, null)
			},
			{
				id: "nav",
				area: SIDEBAR_NAV_AREA,
				data: {
					path: "/zerofactory",
					label: "Zero Factory",
					codicon: "project"
				}
			},
			{
				id: "open",
				area: PALETTE_AREA,
				data: {
					id: "zerofactory.open",
					label: "Open Zero Factory",
					keywords: [
						"zerofactory",
						"kanban",
						"tasks",
						"factory"
					],
					run: () => host.navigate("/zerofactory")
				}
			}
		]);
	}
};
//#endregion
export { desktop_entry_default as default };

import React from "react";
import { getHermesHref, navigateHermes } from "../sdk.js";

export function SetupBanners(props) {
  const {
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
    currentBoard = null,
    isTestingClone = false,
    handleCloneBoardRepo = null
  } = props;

  const [dismissedUpdateVersion, setDismissedUpdateVersion] = React.useState(null);

  const unclonedRepos =
    selectedBoard &&
    selectedBoard !== "all" &&
    currentBoard &&
    Array.isArray(currentBoard.repositories)
      ? currentBoard.repositories.filter(
          (r) => Boolean((r.git_url || "").trim()) && r.is_cloned === false
        )
      : [];

  const outdatedProfiles =
    setupStatus && setupStatus.profiles_ready && Array.isArray(setupStatus.outdated_profiles)
      ? setupStatus.outdated_profiles
      : [];

  const profilesMissingLlmAuth =
    setupStatus && setupStatus.profiles_ready && Array.isArray(setupStatus.profiles_missing_llm_auth)
      ? setupStatus.profiles_missing_llm_auth
      : [];
  const showMissingLlmAuthBanner = profilesMissingLlmAuth.length > 0;

  const showPluginUpdateBanner = Boolean(
    setupStatus &&
      setupStatus.plugin_update_available &&
      setupStatus.latest_plugin_version &&
      dismissedUpdateVersion !== setupStatus.latest_plugin_version
  );

  const missingSetupSteps = [];
  if (setupStatus && !setupStatus.profiles_ready) {
    missingSetupSteps.push({
      id: "profiles",
      label: "Initialize Zero Factory profiles",
      cmd: "hermes zerofactory setup"
    });
  }
  if (setupStatus && !setupStatus.gh_authenticated) {
    missingSetupSteps.push({
      id: "gh",
      label: "Authenticate GitHub CLI",
      cmd: "gh auth login"
    });
  }
  if (setupStatus && !setupStatus.dispatcher_running) {
    missingSetupSteps.push({
      id: "dispatcher",
      label: "Start the dispatcher",
      cmd: "hermes zerofactory start"
    });
  }

  return React.createElement(
    React.Fragment,
    null,
                    showPluginUpdateBanner &&
                    React.createElement(
                      "div",
                      {
                        className: "mb-3.5 px-4 py-2.5 rounded-xl border border-indigo-500/35 bg-indigo-950/25 backdrop-blur-md flex flex-wrap items-center justify-between gap-3 text-xs"
                      },
                      React.createElement(
                        "div",
                        { className: "flex items-center gap-2.5 text-indigo-200" },
                        React.createElement("span", { className: "text-base" }, "⬆️"),
                        React.createElement(
                          "div",
                          null,
                          React.createElement(
                            "div",
                            { className: "font-semibold text-slate-100 flex flex-wrap items-center gap-1.5" },
                            "Zero Factory Plugin Update Available",
                            React.createElement(
                              "span",
                              { className: "px-1.5 py-0.5 rounded-full text-[10px] font-mono bg-indigo-950/80 text-indigo-300 border border-indigo-700/60" },
                              "v" + (setupStatus.plugin_version || "?") + " → v" + setupStatus.latest_plugin_version
                            )
                          ),
                          React.createElement(
                            "div",
                            { className: "text-slate-400 text-[11px]" },
                            "A newer version of Zero Factory is available. Update the plugin, then sync profiles if prompted."
                          )
                        )
                      ),
                      React.createElement(
                        "div",
                        { className: "flex items-center gap-2" },
                        React.createElement(
                          "code",
                          { className: "hidden sm:inline font-mono text-[11px] text-indigo-300 bg-slate-950/70 px-2 py-1 rounded border border-slate-800 select-all" },
                          "hermes plugins update zerofactory"
                        ),
                        React.createElement(
                          "a",
                          {
                            href: getHermesHref("plugins"),
                            onClick: (e) => navigateHermes(e, "plugins"),
                            className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold text-xs bg-indigo-600 hover:bg-indigo-500 text-white shadow-sm transition-all duration-150 cursor-pointer no-underline"
                          },
                          "🧩 Open Hermes Marketplace"
                        ),
                        React.createElement(
                          "button",
                          {
                            type: "button",
                            title: "Dismiss update notice for this session",
                            onClick: () => setDismissedUpdateVersion(setupStatus.latest_plugin_version),
                            className: "px-2 py-1 rounded-md text-[11px] text-slate-400 hover:text-slate-100 hover:bg-slate-800/70 transition-colors cursor-pointer"
                          },
                          "✕"
                        )
                      )
                    ),
                    missingSetupSteps.length > 0 &&
                    React.createElement(
                      "div",
                      {
                        className: "mb-3.5 px-4 py-3 rounded-xl border border-indigo-500/30 bg-indigo-950/25 backdrop-blur-md text-xs"
                      },
                      React.createElement(
                        "div",
                        { className: "font-semibold text-slate-100 mb-1" },
                        "Zero Factory Setup Checklist"
                      ),
                      React.createElement(
                        "div",
                        { className: "text-slate-400 text-[11px] mb-2" },
                        "Run the following CLI commands to complete setup:"
                      ),
                      React.createElement(
                        "div",
                        { className: "flex flex-col gap-1.5" },
                        missingSetupSteps.map((step) =>
                          React.createElement(
                            "div",
                            {
                              key: step.cmd,
                              className: "flex flex-wrap items-center justify-between gap-2 bg-slate-900/60 px-2.5 py-1.5 rounded-lg border border-slate-800/80"
                            },
                            React.createElement("span", { className: "text-slate-300" }, step.label),
                            React.createElement(
                              "div",
                              { className: "flex items-center gap-2" },
                              React.createElement(
                                "code",
                                { className: "font-mono text-[11px] text-indigo-300 select-all" },
                                step.cmd
                              ),
                              step.id === "dispatcher" && handleStartDispatcher &&
                              React.createElement(
                                "button",
                                {
                                  type: "button",
                                  onClick: handleStartDispatcher,
                                  disabled: Boolean(isTogglingDispatcher) || !setupStatus.profiles_ready,
                                  title: !setupStatus.profiles_ready
                                    ? "Run 'hermes zerofactory setup' first to initialize profiles"
                                    : "Start the background dispatcher loop in this dashboard server",
                                  className: "px-2.5 py-1 rounded-md text-[11px] font-semibold bg-emerald-600 hover:bg-emerald-500 text-white transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                                },
                                isTogglingDispatcher ? "Starting..." : "▶ Start Dispatcher"
                              )
                            )
                          )
                        )
                      )
                    ),
                    outdatedProfiles.length > 0 &&
                    React.createElement(
                      "div",
                      {
                        className: "mb-3.5 px-4 py-2.5 rounded-xl border border-amber-500/35 bg-amber-950/25 backdrop-blur-md flex flex-wrap items-center justify-between gap-3 text-xs"
                      },
                      React.createElement(
                        "div",
                        { className: "flex items-center gap-2.5 text-amber-200" },
                        React.createElement("span", { className: "text-base" }, "⚠️"),
                        React.createElement(
                          "div",
                          null,
                          React.createElement(
                            "div",
                            { className: "font-semibold text-slate-100 flex flex-wrap items-center gap-1.5" },
                            "Agent Profiles Out of Sync",
                            React.createElement(
                              "span",
                              { className: "px-1.5 py-0.5 rounded-full text-[10px] font-mono bg-amber-950/80 text-amber-300 border border-amber-700/60" },
                              outdatedProfiles.join(", ")
                            )
                          ),
                          React.createElement(
                            "div",
                            { className: "text-slate-400 text-[11px]" },
                            "Installed SOUL.md prompts in ~/.hermes/profiles/ differ from the latest plugin templates. Sync refreshes SOUL.md and syncs non-secret root model/providers/reasoning settings (preserves profile plugins, MCP servers, toolsets, and .env)."
                          )
                        )
                      ),
                      React.createElement(
                        "div",
                        { className: "flex items-center gap-2" },
                        React.createElement(
                          "code",
                          { className: "hidden sm:inline font-mono text-[11px] text-amber-300/90 bg-slate-950/70 px-2 py-1 rounded border border-slate-800 select-all" },
                          "hermes zerofactory sync-profiles"
                        ),
                        handleSyncProfiles &&
                        React.createElement(
                          "button",
                          {
                            type: "button",
                            disabled: Boolean(isSyncingProfiles),
                            onClick: handleSyncProfiles,
                            className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold text-xs bg-amber-600 hover:bg-amber-500 text-white shadow-sm transition-all duration-150 cursor-pointer disabled:opacity-50"
                          },
                          isSyncingProfiles ? "⏳ Syncing..." : "🔄 Sync Profiles"
                        )
                      )
                    ),
                    showMissingLlmAuthBanner &&
                    React.createElement(
                      "div",
                      {
                        className: "mb-3.5 px-4 py-2.5 rounded-xl border border-amber-500/35 bg-amber-950/25 backdrop-blur-md flex flex-wrap items-center justify-between gap-3 text-xs"
                      },
                      React.createElement(
                        "div",
                        { className: "flex items-center gap-2.5 text-amber-200" },
                        React.createElement("span", { className: "text-base" }, "🔑"),
                        React.createElement(
                          "div",
                          null,
                          React.createElement(
                            "div",
                            { className: "font-semibold text-slate-100 flex flex-wrap items-center gap-1.5" },
                            "Worker Profile LLM Credentials Needed",
                            React.createElement(
                              "span",
                              { className: "px-1.5 py-0.5 rounded-full text-[10px] font-mono bg-amber-950/80 text-amber-300 border border-amber-700/60" },
                              profilesMissingLlmAuth.length + " profile" + (profilesMissingLlmAuth.length === 1 ? "" : "s")
                            )
                          ),
                          React.createElement(
                            "div",
                            { className: "text-slate-400 text-[11px]" },
                            "Workers cannot run until LLM credentials are configured in each profile's own scope (root secrets are never copied). Open each profile's Hermes LLM settings to configure its API key or provider login:"
                          )
                        )
                      ),
                      React.createElement(
                        "div",
                        { className: "flex flex-wrap items-center gap-1.5" },
                        profilesMissingLlmAuth.map((role) =>
                          React.createElement(
                            "a",
                            {
                              key: role,
                              href: getHermesHref("profile_llm", { profile: role }),
                              onClick: (e) => navigateHermes(e, "profile_llm", { profile: role }),
                              title: "Open Hermes Provider & API Key settings for " + role,
                              className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg font-mono text-[11px] font-semibold bg-amber-600/90 hover:bg-amber-500 text-white shadow-sm transition-colors cursor-pointer no-underline"
                            },
                            "⚙️ " + role
                          )
                        ),
                        React.createElement(
                          "a",
                          {
                            href: getHermesHref("profiles"),
                            onClick: (e) => navigateHermes(e, "profiles"),
                            title: "Open Hermes Profiles page",
                            className: "inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-medium bg-slate-800/80 hover:bg-slate-700 text-slate-200 border border-slate-700/80 transition-colors cursor-pointer no-underline"
                          },
                          "👥 Profiles"
                        )
                      )
                    ),
                    unclonedRepos.length > 0 &&
                    React.createElement(
                      "div",
                      {
                        className: "mb-3.5 px-4 py-2.5 rounded-xl border border-rose-500/45 bg-rose-950/30 backdrop-blur-md flex flex-wrap items-center justify-between gap-3 text-xs"
                      },
                      React.createElement(
                        "div",
                        { className: "flex items-center gap-2.5 text-rose-200" },
                        React.createElement("span", { className: "text-base" }, "⚠️"),
                        React.createElement(
                          "div",
                          null,
                          React.createElement(
                            "div",
                            { className: "font-semibold text-slate-100 flex flex-wrap items-center gap-1.5" },
                            "Repository Not Cloned Locally",
                            React.createElement(
                              "span",
                              { className: "px-1.5 py-0.5 rounded-full text-[10px] font-mono bg-rose-950/90 text-rose-200 border border-rose-700/70" },
                              unclonedRepos.map((r) => r.repo_alias).join(", ")
                            )
                          ),
                          React.createElement(
                            "div",
                            { className: "text-slate-300 text-[11px]" },
                            "Tasks on this board cannot be dispatched from Todo to Running until the repository is cloned into ~/.zerofactory/workspaces/" +
                              (currentBoard && currentBoard.slug ? currentBoard.slug : selectedBoard) +
                              "/repos/."
                          )
                        )
                      ),
                      handleCloneBoardRepo &&
                      React.createElement(
                        "div",
                        { className: "flex flex-wrap items-center gap-1.5" },
                        unclonedRepos.map((r) =>
                          React.createElement(
                            "button",
                            {
                              key: r.repo_alias,
                              type: "button",
                              disabled: Boolean(isTestingClone),
                              onClick: () =>
                                handleCloneBoardRepo(
                                  r.git_url,
                                  currentBoard.slug,
                                  r.repo_alias
                                ),
                              className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold text-xs bg-rose-600 hover:bg-rose-500 text-white shadow-sm transition-all duration-150 cursor-pointer disabled:opacity-50"
                            },
                            isTestingClone
                              ? "⏳ Cloning..."
                              : unclonedRepos.length > 1
                              ? "⬇️ Clone " + r.repo_alias
                              : "⬇️ Clone Now"
                          )
                        )
                      )
                    ),
                    Boolean(selectedBoard && selectedBoard !== "all" && precommitStatus && !precommitStatus.has_precommit) &&
                    React.createElement(
                      "div",
                      {
                        className: "mb-3.5 px-4 py-2.5 rounded-xl border border-amber-500/30 bg-amber-950/20 backdrop-blur-md flex flex-wrap items-center justify-between gap-3 text-xs"
                      },
                      React.createElement(
                        "div",
                        { className: "flex items-center gap-2.5 text-amber-200" },
                        React.createElement("span", { className: "text-base" }, precommitStatus.pending_task_id ? "⚡" : "⚠️"),
                        React.createElement(
                          "div",
                          null,
                          React.createElement(
                            "div",
                            { className: "font-semibold text-slate-100" },
                            precommitStatus.pending_task_id
                              ? "Precommit Setup Task in Progress"
                              : "Precommit Verification Not Configured"
                          ),
                          React.createElement(
                            "div",
                            { className: "text-slate-400 text-[11px]" },
                            precommitStatus.pending_task_id
                              ? ("Task " + precommitStatus.pending_task_id + " (" + precommitStatus.pending_task_status + ") is generating .zerofactory/precommit.sh")
                              : "This board lacks .zerofactory/precommit.sh. Set up standard automated test, build, and format verification for commits."
                          )
                        )
                      ),
                      !precommitStatus.pending_task_id &&
                      React.createElement(
                        "button",
                        {
                          type: "button",
                          className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold text-xs bg-indigo-600 hover:bg-indigo-500 text-white shadow-sm transition-all duration-150 cursor-pointer disabled:opacity-50",
                          disabled: isSettingUpPrecommit,
                          onClick: () => handleTriggerPrecommitSetup(selectedBoard)
                        },
                        isSettingUpPrecommit ? "Initiating Setup..." : "⚡ Setup Repo for Zero Factory"
                      )
                    ),

                    // Opt-In Worktree Pre-Start Script Recommendation Banner
                    Boolean(selectedBoard && selectedBoard !== "all" && prestartStatus && !prestartStatus.has_prestart) &&
                    React.createElement(
                      "div",
                      {
                        className: "mb-3.5 px-4 py-2.5 rounded-xl border border-emerald-500/30 bg-emerald-950/20 backdrop-blur-md flex flex-wrap items-center justify-between gap-3 text-xs"
                      },
                      React.createElement(
                        "div",
                        { className: "flex items-center gap-2.5 text-emerald-200" },
                        React.createElement("span", { className: "text-base" }, prestartStatus.pending_task_id ? "⏳" : "🚀"),
                        React.createElement(
                          "div",
                          null,
                          React.createElement(
                            "div",
                            { className: "font-semibold text-slate-100 flex items-center gap-1.5" },
                            prestartStatus.pending_task_id
                              ? "Pre-Start Setup Task in Progress"
                              : "Recommended: Worktree Pre-Start Script Not Configured",
                            React.createElement(
                              "span",
                              { className: "px-1.5 py-0.5 rounded-full text-[9px] font-bold bg-emerald-950/80 text-emerald-300 border border-emerald-800/60" },
                              "Worktree Bootstrap"
                            )
                          ),
                          React.createElement(
                            "div",
                            { className: "text-slate-400 text-[11px]" },
                            prestartStatus.pending_task_id
                              ? ("Task " + prestartStatus.pending_task_id + " (" + prestartStatus.pending_task_status + ") is generating .zerofactory/prestart.sh")
                              : "Add .zerofactory/prestart.sh to hydrate dependencies, verify tooling, and inject worktree context before zf-builder and zf-reviewer start (0 LLM tokens)."
                          )
                        )
                      ),
                      !prestartStatus.pending_task_id &&
                      React.createElement(
                        "button",
                        {
                          type: "button",
                          className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold text-xs bg-indigo-600 hover:bg-indigo-500 text-white shadow-sm transition-all duration-150 cursor-pointer disabled:opacity-50",
                          disabled: isSettingUpPrestart,
                          onClick: () => handleTriggerPrestartSetup(selectedBoard)
                        },
                        isSettingUpPrestart ? "Initiating Setup..." : "🚀 Setup Prestart"
                      )
                    ),

                    // Smart OpenWiki Recommendation Banner
                    Boolean(selectedBoard && selectedBoard !== "all" && openwikiStatus && !openwikiStatus.has_openwiki) &&
                    React.createElement(
                      "div",
                      {
                        className: "mb-3.5 px-4 py-2.5 rounded-xl border border-sky-500/30 bg-sky-950/20 backdrop-blur-md flex flex-wrap items-center justify-between gap-3 text-xs"
                      },
                      React.createElement(
                        "div",
                        { className: "flex items-center gap-2.5 text-sky-200" },
                        React.createElement("span", { className: "text-base" }, openwikiStatus.pending_task_id ? "⏳" : "📖"),
                        React.createElement(
                          "div",
                          null,
                          React.createElement(
                            "div",
                            { className: "font-semibold text-slate-100 flex items-center gap-1.5" },
                            openwikiStatus.pending_task_id
                              ? "OpenWiki Setup Task in Progress"
                              : "Recommended: OpenWiki Architecture Docs Not Generated",
                            React.createElement(
                              "span",
                              { className: "px-1.5 py-0.5 rounded-full text-[9px] font-bold bg-sky-950/80 text-sky-300 border border-sky-800/60" },
                              "Context Optimization"
                            )
                          ),
                          React.createElement(
                            "div",
                            { className: "text-slate-400 text-[11px]" },
                            openwikiStatus.pending_task_id
                              ? ("Task " + openwikiStatus.pending_task_id + " (" + openwikiStatus.pending_task_status + ") is generating openwiki/ documentation.")
                              : "Generate a machine-readable architecture wiki (openwiki/) to cut exploratory agent tool calls and token bloat by 30–40%."
                          )
                        )
                      ),
                      !openwikiStatus.pending_task_id &&
                      React.createElement(
                        "button",
                        {
                          type: "button",
                          className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold text-xs bg-indigo-600 hover:bg-indigo-500 text-white shadow-sm transition-all duration-150 cursor-pointer disabled:opacity-50",
                          disabled: isSettingUpOpenwiki,
                          onClick: () => handleTriggerOpenwikiSetup(selectedBoard)
                        },
                        isSettingUpOpenwiki ? "Initiating Setup..." : "📖 Setup OpenWiki"
                      )
                    ),

                    // Smart GitHub Issues & AI Triage Labels Recommendation Banner
                    Boolean(selectedBoard && selectedBoard !== "all" && ghIssuesStatus && !ghIssuesStatus.has_gh_issues) &&
                    React.createElement(
                      "div",
                      {
                        className: "mb-3.5 px-4 py-2.5 rounded-xl border border-purple-500/30 bg-purple-950/20 backdrop-blur-md flex flex-wrap items-center justify-between gap-3 text-xs"
                      },
                      React.createElement(
                        "div",
                        { className: "flex items-center gap-2.5 text-purple-200" },
                        React.createElement("span", { className: "text-base" }, ghIssuesStatus.pending_task_id ? "⏳" : "🏷️"),
                        React.createElement(
                          "div",
                          null,
                          React.createElement(
                            "div",
                            { className: "font-semibold text-slate-100 flex items-center gap-1.5" },
                            ghIssuesStatus.pending_task_id
                              ? "GitHub Issues Setup Task in Progress"
                              : "Recommended: GitHub Issue Templates & AI Labels Not Configured",
                            React.createElement(
                              "span",
                              { className: "px-1.5 py-0.5 rounded-full text-[9px] font-bold bg-purple-950/80 text-purple-300 border border-purple-800/60" },
                              "AI Triage & Classification"
                            )
                          ),
                          React.createElement(
                            "div",
                            { className: "text-slate-400 text-[11px]" },
                            ghIssuesStatus.pending_task_id
                              ? ("Task " + ghIssuesStatus.pending_task_id + " (" + ghIssuesStatus.pending_task_status + ") is generating .github/ISSUE_TEMPLATE/ and triage labels.")
                              : "Set up standardized GitHub Issue templates (Bug Report, Feature Request) with 'zerofactory' human investigation labels."
                          )
                        )
                      ),
                      !ghIssuesStatus.pending_task_id &&
                      React.createElement(
                        "button",
                        {
                          type: "button",
                          className: "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-semibold text-xs bg-indigo-600 hover:bg-indigo-500 text-white shadow-sm transition-all duration-150 cursor-pointer disabled:opacity-50",
                          disabled: isSettingUpGhIssues,
                          onClick: () => handleTriggerGhIssuesSetup(selectedBoard)
                        },
                        isSettingUpGhIssues ? "Initiating Setup..." : "🏷️ Setup GitHub Issues"
                      )
                    )
  );
}

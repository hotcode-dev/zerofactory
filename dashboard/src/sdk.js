import { API_BASE } from "./constants.js";

export const SDK = (typeof window !== "undefined" && window.__HERMES_PLUGIN_SDK__) || {
  React: {},
  hooks: {},
  fetchJSON: () => Promise.resolve({}),
  utils: {},
};

let desktopRestClient = null;
let desktopNavigator = null;

/**
 * Bind the Hermes Desktop / Webapp plugin `ctx.rest` transport so all
 * `fetchJSON(API_BASE + "/...")` calls route through `/api/plugins/zerofactory`
 * with gateway auth and active-profile scoping.
 */
export function setRestClient(restFn) {
  desktopRestClient = typeof restFn === "function" ? restFn : null;
}

/**
 * Bind the Hermes Desktop / Webapp `host.navigate` function so links to
 * host pages (Settings/Providers, Profiles, Plugins) use HashRouter / SPA
 * navigation instead of broken legacy BrowserRouter paths.
 */
export function setHostNavigator(navFn) {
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
    return (
      "/settings?panel=settings&tab=providers" +
      (role ? "&agentProfile=" + encodeURIComponent(role) : "")
    );
  }
  if (target === "profiles") {
    return "/profiles";
  }
  if (target === "plugins") {
    return "/capabilities?tab=plugins";
  }
  return "/";
}

function getLegacyRoute(target, params) {
  const base = getLegacyBasePath();
  if (target === "profile_llm") {
    const role = params && params.profile ? String(params.profile) : "";
    return base + "/models" + (role ? "?profile=" + encodeURIComponent(role) : "");
  }
  if (target === "profiles") {
    return base + "/profiles";
  }
  if (target === "plugins") {
    return base + "/plugins";
  }
  return base || "/";
}

export function getHermesHref(target, params) {
  if (desktopNavigator) {
    return "#" + getDesktopRoute(target, params);
  }
  return getLegacyRoute(target, params);
}

export function navigateHermes(event, target, params) {
  if (!desktopNavigator) {
    return;
  }
  if (
    event &&
    (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0)
  ) {
    return;
  }
  if (event && typeof event.preventDefault === "function") {
    event.preventDefault();
  }
  desktopNavigator(getDesktopRoute(target, params));
}

export function fetchJSON(url, options) {
  if (desktopRestClient) {
    let relPath = String(url || "");
    if (relPath.startsWith(API_BASE)) {
      relPath = relPath.slice(API_BASE.length) || "/";
    }
    if (!relPath.startsWith("/")) {
      relPath = "/" + relPath;
    }

    const restOpts = {};
    if (options && options.method) {
      restOpts.method = options.method;
    }
    if (options && options.body !== undefined) {
      if (typeof options.body === "string") {
        try {
          restOpts.body = JSON.parse(options.body);
        } catch {
          restOpts.body = options.body;
        }
      } else {
        restOpts.body = options.body;
      }
    }
    if (options && typeof options.timeoutMs === "number") {
      restOpts.timeoutMs = options.timeoutMs;
    }
    return desktopRestClient(relPath, restOpts);
  }
  return SDK.fetchJSON(url, options);
}

export const utils = SDK.utils || {};

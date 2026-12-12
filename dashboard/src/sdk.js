import { API_BASE } from "./constants.js";

export const SDK = (typeof window !== "undefined" && window.__HERMES_PLUGIN_SDK__) || {
  React: {},
  hooks: {},
  fetchJSON: () => Promise.resolve({}),
  utils: {},
};

let desktopRestClient = null;

/**
 * Bind the Hermes Desktop / Webapp plugin `ctx.rest` transport so all
 * `fetchJSON(API_BASE + "/...")` calls route through `/api/plugins/zerofactory`
 * with gateway auth and active-profile scoping.
 */
export function setRestClient(restFn) {
  desktopRestClient = typeof restFn === "function" ? restFn : null;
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
    return desktopRestClient(relPath, restOpts);
  }
  return SDK.fetchJSON(url, options);
}

export const utils = SDK.utils || {};

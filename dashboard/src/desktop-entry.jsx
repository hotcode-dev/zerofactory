import React from "react";
import {
  ROUTES_AREA,
  SIDEBAR_NAV_AREA,
  PALETTE_AREA,
  host,
} from "@hermes/plugin-sdk";
import { ZeroFactoryKanbanApp } from "./App.jsx";
import { setRestClient, setHostNavigator } from "./sdk.js";
import scopedStyles from "../dist/style.css?raw";

const STYLE_ATTR = "data-zerofactory-desktop-styles";

function ZeroFactoryDesktopPage() {
  return React.createElement(
    "div",
    {
      className: "zerofactory-root",
      style: {
        height: "100%",
        minHeight: "100dvh",
        width: "100%",
        overflowY: "auto",
        overflowX: "hidden",
        overscrollBehavior: "contain",
        backgroundColor: "#020617",
        color: "#f1f5f9",
        padding: "clamp(12px, 2.5vw, 16px)",
        boxSizing: "border-box",
      },
    },
    React.createElement(ZeroFactoryKanbanApp, null)
  );
}

export default {
  id: "zerofactory",
  name: "Zero Factory",
  register(ctx) {
    setRestClient(ctx.rest);
    setHostNavigator(host && typeof host.navigate === "function" ? host.navigate : null);

    const existing = document.head.querySelector(`style[${STYLE_ATTR}]`);
    if (existing) {
      existing.remove();
    }
    const styleEl = document.createElement("style");
    styleEl.setAttribute(STYLE_ATTR, "true");
    styleEl.textContent = scopedStyles;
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
        render: () => React.createElement(ZeroFactoryDesktopPage, null),
      },
      {
        id: "nav",
        area: SIDEBAR_NAV_AREA,
        data: {
          path: "/zerofactory",
          label: "Zero Factory",
          codicon: "project",
        },
      },
      {
        id: "open",
        area: PALETTE_AREA,
        data: {
          id: "zerofactory.open",
          label: "Open Zero Factory",
          keywords: ["zerofactory", "kanban", "tasks", "factory"],
          run: () => host.navigate("/zerofactory"),
        },
      },
    ]);
  },
};

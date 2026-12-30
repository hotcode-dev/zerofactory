import React from "react";
import { resolveTaskSource } from "../constants.js";

export function TaskSourceBadge({ metadata, variant = "card" }) {
  const source = resolveTaskSource(metadata);
  if (!source) return null;

  const isModal = variant === "modal";
  const baseClass = isModal
    ? "inline-flex items-center gap-1 font-mono text-xs font-semibold px-2 py-0.5 rounded border shadow-xs shrink-0 " +
      source.modalClass
    : "inline-flex items-center gap-1 font-mono text-[0.625rem] px-1.5 py-0.5 rounded border truncate max-w-[140px] shadow-xs " +
      source.cardClass;

  const content = source.icon + " " + source.label;

  if (source.url) {
    const hoverClass = isModal ? source.hoverModalClass : source.hoverCardClass;
    return React.createElement(
      "a",
      {
        href: source.url,
        target: "_blank",
        rel: "noopener noreferrer",
        onClick: (e) => e.stopPropagation(),
        className:
          baseClass +
          (hoverClass ? " " + hoverClass : "") +
          " transition-colors duration-150 cursor-pointer",
        title: source.title + " — " + source.url,
        "data-task-source": source.key
      },
      content
    );
  }

  return React.createElement(
    "span",
    {
      className: baseClass,
      title: source.title,
      "data-task-source": source.key
    },
    content
  );
}

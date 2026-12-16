import React, { useEffect } from "react";
import { SDK } from "../sdk.js";

/**
 * Standard reusable Modal dialog for Zero Factory Dashboard.
 * Enforces uniform responsive sizing, backdrop, mobile padding, and Escape-key listener.
 * Uses the host SDK Dialog portal when available so overlays sit above the Hermes
 * mobile menubar and sidebar stacking context.
 */
export function Modal(props) {
  const {
    isOpen = true,
    onClose,
    title,
    subtitle,
    icon,
    iconBg,
    header,
    headerExtra,
    subHeader,
    footer,
    maxWidth = "max-w-4xl",
    children,
    className = "",
    bodyClassName = "p-4 sm:p-6 space-y-4 overflow-y-auto zfk-scrollbar zfk-scroll-contain flex-1",
    footerClassName = "flex flex-wrap items-center justify-end gap-2 sm:gap-3 px-4 sm:px-6 py-3 sm:py-4 border-t border-slate-800 bg-slate-900/50 shrink-0 zfk-safe-bottom-lg",
    onSubmit
  } = props;

  const { Dialog, DialogContent, DialogTitle } = SDK.components || {};
  const useHostDialog = Boolean(Dialog && DialogContent);

  useEffect(() => {
    if (!isOpen || useHostDialog) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const handleKeyDown = (e) => {
      if (e.key === "Escape" && onClose) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [isOpen, onClose, useHostDialog]);

  if (!isOpen) return null;

  const headerNode =
    header !== undefined
      ? header
      : (title || onClose
          ? React.createElement(
              "div",
              { className: "flex items-center justify-between gap-2 px-4 sm:px-6 py-3.5 sm:py-4 border-b border-slate-800 shrink-0 bg-slate-900/60" },
              React.createElement(
                "div",
                { className: "flex items-center gap-3 min-w-0 pr-2" },
                icon && React.createElement(
                  "div",
                  {
                    className: `w-9 h-9 rounded-xl ${iconBg || "bg-gradient-to-br from-indigo-500 to-indigo-700"} flex items-center justify-center font-bold text-white shadow-md text-base shrink-0`
                  },
                  icon
                ),
                React.createElement(
                  "div",
                  { className: "min-w-0" },
                  typeof title === "string"
                    ? React.createElement("h2", { className: "text-sm sm:text-base font-bold text-white leading-snug line-clamp-2 m-0" }, title)
                    : title,
                  subtitle && React.createElement("p", { className: "text-xs text-slate-400 font-medium m-0 truncate" }, subtitle)
                )
              ),
              React.createElement(
                "div",
                { className: "flex items-center gap-2 shrink-0" },
                headerExtra,
                onClose && React.createElement(
                  "button",
                  {
                    type: "button",
                    "aria-label": "Close dialog",
                    className: "text-slate-300 hover:text-white p-1.5 rounded-lg hover:bg-slate-800 transition-colors text-base leading-none cursor-pointer w-9 h-9 sm:w-8 sm:h-8 flex items-center justify-center",
                    onClick: onClose,
                    title: "Close"
                  },
                  "✕"
                )
              )
            )
          : null);

  const innerContent = React.createElement(
    React.Fragment,
    null,
    headerNode,
    subHeader,
    React.createElement(
      "div",
      { className: bodyClassName },
      children
    ),
    footer && React.createElement(
      "div",
      { className: footerClassName },
      footer
    )
  );

  if (useHostDialog) {
    return React.createElement(
      Dialog,
      {
        open: isOpen,
        onOpenChange: (open) => {
          if (!open && onClose) onClose();
        }
      },
      React.createElement(
        DialogContent,
        {
          showCloseButton: false,
          "aria-describedby": undefined,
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
        },
        DialogTitle && React.createElement(
          DialogTitle,
          { className: "sr-only" },
          typeof title === "string" ? title : "Dialog"
        ),
        React.createElement(
          onSubmit ? "form" : "div",
          {
            onSubmit,
            style: { pointerEvents: "auto" },
            className: `bg-slate-900 border border-slate-800 rounded-2xl shadow-2xl w-full ${maxWidth} max-h-[92dvh] flex flex-col overflow-hidden text-slate-100 m-0 ${className}`,
            onClick: (e) => e.stopPropagation()
          },
          innerContent
        )
      )
    );
  }

  return React.createElement(
    "div",
    {
      className: "fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/75 backdrop-blur-xs p-0 sm:p-4 overflow-y-auto",
      onClick: () => onClose && onClose()
    },
    React.createElement(
      onSubmit ? "form" : "div",
      {
        role: "dialog",
        "aria-modal": "true",
        "aria-label": typeof title === "string" ? title : "Dialog",
        onSubmit: onSubmit,
        className: `bg-slate-900 border border-slate-800 rounded-t-2xl sm:rounded-2xl shadow-2xl w-full ${maxWidth} max-h-[90dvh] sm:max-h-[92dvh] flex flex-col overflow-hidden text-slate-100 ${className}`,
        onClick: (e) => e.stopPropagation()
      },
      innerContent
    )
  );
}

import { el } from "../../core/dom.js";

export interface StatusIndicatorOptions {
  label: string;
  muted?: boolean;
  title?: string;
}

export function statusIndicator(options: StatusIndicatorOptions): HTMLElement {
  return el(
    "span",
    {
      className: `pf-status${options.muted ? " is-muted" : ""}`,
      attrs: { title: options.title },
    },
    el("span", { className: "pf-status-dot", attrs: { "aria-hidden": "true" } }),
    el("span", { text: options.label }),
  );
}

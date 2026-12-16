import { el } from "../../core/dom.js";

export function loadingState(text: string): HTMLElement {
  return el(
    "div",
    { className: "pf-loading", attrs: { role: "status", "aria-live": "polite" } },
    el("span", { className: "pf-spinner", attrs: { "aria-hidden": "true" } }),
    el("span", { text }),
  );
}

import { el } from "../../core/dom.js";
export function statusIndicator(options) {
    return el("span", {
        className: `pf-status${options.muted ? " is-muted" : ""}`,
        attrs: { title: options.title },
    }, el("span", { className: "pf-status-dot", attrs: { "aria-hidden": "true" } }), el("span", { text: options.label }));
}

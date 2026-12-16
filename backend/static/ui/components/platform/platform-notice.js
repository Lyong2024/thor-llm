import { el, icon } from "../../core/dom.js";
export function platformNotice(options) {
    const tone = options.tone ?? "neutral";
    return el("div", { className: `pf-notice pf-notice-${tone}`, attrs: { role: "note" } }, icon(options.icon ?? "info", { size: 15 }), el("span", { className: "pf-notice-text", text: options.text }));
}

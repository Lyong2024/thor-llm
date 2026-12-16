import { el } from "../core/dom.js";
export function badge(options) {
    return el("span", {
        className: `badge badge-${options.tone ?? "neutral"}`,
        text: options.text,
    });
}

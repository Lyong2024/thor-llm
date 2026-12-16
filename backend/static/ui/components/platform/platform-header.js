import { el } from "../../core/dom.js";
import { button } from "../button.js";
export function platformHeader(options) {
    const titleRow = el("div", { className: "pf-title-row" });
    titleRow.appendChild(el("h1", { className: "pf-title", text: options.title }));
    if (options.badge)
        titleRow.appendChild(options.badge);
    const text = el("div", { className: "pf-head-text" }, titleRow);
    if (options.subtitle) {
        text.appendChild(el("p", { className: "pf-subtitle", text: options.subtitle }));
    }
    const actions = el("div", { className: "pf-head-actions" });
    for (const action of options.actions ?? []) {
        if (action === null || action === undefined || action === false)
            continue;
        if (action instanceof Node)
            actions.appendChild(action);
        else
            actions.appendChild(document.createTextNode(String(action)));
    }
    if (!actions.childNodes.length)
        return el("header", { className: "pf-page-head" }, text);
    return el("header", { className: "pf-page-head" }, text, actions);
}
export function primaryAction(options) {
    const node = button({ variant: "primary", ...options });
    node.classList.add("pf-btn-primary");
    return node;
}
export function secondaryAction(options) {
    const node = button({ variant: "secondary", ...options });
    node.classList.add("pf-btn-secondary");
    return node;
}
export function scopeBadge(text) {
    return el("span", { className: "pf-scope-badge", text });
}

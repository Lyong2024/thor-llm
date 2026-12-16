import { el, icon } from "../core/dom.js";
function append(parent, content) {
    if (content === null || content === undefined || content === false)
        return;
    if (Array.isArray(content)) {
        for (const item of content)
            append(parent, item);
    }
    else if (content instanceof Node) {
        parent.appendChild(content);
    }
    else {
        parent.appendChild(document.createTextNode(String(content)));
    }
}
export function card(options) {
    const node = el("section", { className: `card${options.className ? ` ${options.className}` : ""}` });
    if (options.title || options.subtitle || options.actions) {
        const head = el("header", { className: "card-head" });
        const titles = el("div", { className: "card-titles" });
        if (options.title)
            titles.appendChild(el("h3", { className: "card-title", text: options.title }));
        if (options.subtitle)
            titles.appendChild(el("p", { className: "card-subtitle", text: options.subtitle }));
        head.appendChild(titles);
        if (options.actions) {
            const actions = el("div", { className: "card-actions" });
            append(actions, options.actions);
            head.appendChild(actions);
        }
        node.appendChild(head);
    }
    if (options.body !== undefined) {
        const body = el("div", { className: "card-body" });
        append(body, options.body);
        node.appendChild(body);
    }
    return node;
}
export function statCard(options) {
    const tone = options.tone ?? "accent";
    const node = el("article", { className: "stat-card" });
    if (options.icon) {
        const badgeNode = el("div", { className: `stat-icon tone-${tone}` });
        badgeNode.appendChild(icon(options.icon, { size: 18 }));
        node.appendChild(badgeNode);
    }
    const body = el("div", { className: "stat-body" });
    body.appendChild(el("div", { className: "stat-label", text: options.label }));
    body.appendChild(el("div", { className: "stat-value", text: String(options.value) }));
    if (options.hint)
        body.appendChild(el("div", { className: "stat-hint", text: options.hint }));
    node.appendChild(body);
    return node;
}
export function pageHeader(options) {
    const node = el("header", { className: "page-header" });
    const text = el("div", { className: "page-header-text" });
    text.appendChild(el("h1", { className: "page-title", text: options.title }));
    if (options.description) {
        text.appendChild(el("p", { className: "page-description", text: options.description }));
    }
    node.appendChild(text);
    if (options.actions) {
        const actions = el("div", { className: "page-actions" });
        append(actions, options.actions);
        node.appendChild(actions);
    }
    return node;
}

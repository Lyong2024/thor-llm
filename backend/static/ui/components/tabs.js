import { el } from "../core/dom.js";
export function tabs(options) {
    const root = el("nav", { className: "tabs", attrs: { role: "tablist" } });
    let active = options.active ?? options.items[0]?.id ?? "";
    const buttons = [];
    function setActive(id, notify) {
        active = id;
        for (const item of buttons) {
            const selected = item.id === active;
            item.node.classList.toggle("is-active", selected);
            item.node.setAttribute("aria-selected", selected ? "true" : "false");
            item.node.tabIndex = selected ? 0 : -1;
        }
        if (notify)
            options.onChange?.(active);
    }
    for (const item of options.items) {
        const node = el("button", {
            className: "tab",
            attrs: { type: "button", role: "tab" },
        });
        node.appendChild(el("span", { text: item.label }));
        if (item.badge !== undefined) {
            node.appendChild(el("span", { className: "tab-badge", text: String(item.badge) }));
        }
        node.addEventListener("click", () => setActive(item.id, true));
        node.addEventListener("keydown", (event) => {
            if (event.key !== "ArrowRight" && event.key !== "ArrowLeft")
                return;
            event.preventDefault();
            const index = buttons.findIndex((entry) => entry.id === active);
            const delta = event.key === "ArrowRight" ? 1 : -1;
            const next = buttons[(index + delta + buttons.length) % buttons.length];
            if (next) {
                setActive(next.id, true);
                next.node.focus();
            }
        });
        root.appendChild(node);
        buttons.push({ id: item.id, node });
    }
    setActive(active, false);
    return root;
}

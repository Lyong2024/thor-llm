import { el, icon } from "../core/dom.js";
export function dropdown(options) {
    const root = el("div", { className: "dropdown" });
    const trigger = options.trigger;
    trigger.setAttribute("aria-haspopup", "menu");
    trigger.setAttribute("aria-expanded", "false");
    const menu = el("div", {
        className: `dropdown-menu dropdown-${options.align ?? "right"}`,
        attrs: { role: "menu" },
    });
    menu.hidden = true;
    function setOpen(open) {
        menu.hidden = !open;
        trigger.setAttribute("aria-expanded", open ? "true" : "false");
        root.classList.toggle("is-open", open);
    }
    function close() {
        setOpen(false);
    }
    trigger.addEventListener("click", (event) => {
        event.preventDefault();
        event.stopPropagation();
        setOpen(menu.hidden);
    });
    for (const item of options.items) {
        if (item.separator) {
            menu.appendChild(el("div", { className: "dropdown-separator", attrs: { role: "separator" } }));
            continue;
        }
        const className = `dropdown-item${item.danger ? " is-danger" : ""}`;
        let node;
        if (item.href) {
            node = el("a", { className, attrs: { href: item.href, role: "menuitem" } });
        }
        else {
            node = el("button", {
                className,
                attrs: { type: "button", role: "menuitem", disabled: item.disabled },
            });
        }
        if (item.icon)
            node.appendChild(icon(item.icon, { size: 16 }));
        if (item.label)
            node.appendChild(el("span", { text: item.label }));
        node.addEventListener("click", () => {
            close();
            item.onSelect?.();
        });
        menu.appendChild(node);
    }
    root.append(trigger, menu);
    document.addEventListener("click", (event) => {
        if (!root.contains(event.target))
            close();
    });
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && !menu.hidden) {
            close();
            trigger.focus();
        }
    });
    return root;
}

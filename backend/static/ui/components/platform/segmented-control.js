import { el } from "../../core/dom.js";
export function segmentedControl(options) {
    let current = options.value;
    const root = el("div", {
        className: "pf-segmented",
        attrs: { role: "tablist", "aria-label": options.ariaLabel },
    });
    const buttons = [];
    function sync() {
        buttons.forEach((buttonNode, index) => {
            const item = options.items[index];
            if (!item)
                return;
            const selected = item.value === current;
            buttonNode.classList.toggle("is-active", selected);
            buttonNode.setAttribute("aria-selected", selected ? "true" : "false");
            buttonNode.tabIndex = selected ? 0 : -1;
        });
    }
    options.items.forEach((item) => {
        const buttonNode = el("button", {
            className: "pf-segmented-item",
            text: item.label,
            attrs: { type: "button", role: "tab" },
        });
        buttonNode.addEventListener("click", () => {
            if (current === item.value)
                return;
            current = item.value;
            sync();
            options.onChange?.(item.value);
        });
        buttons.push(buttonNode);
        root.appendChild(buttonNode);
    });
    root.addEventListener("keydown", (event) => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight")
            return;
        const index = options.items.findIndex((item) => item.value === current);
        if (index < 0)
            return;
        const offset = event.key === "ArrowRight" ? 1 : -1;
        const nextIndex = (index + offset + options.items.length) % options.items.length;
        const next = options.items[nextIndex];
        if (!next)
            return;
        event.preventDefault();
        current = next.value;
        sync();
        buttons[nextIndex]?.focus();
        options.onChange?.(next.value);
    });
    sync();
    return {
        node: root,
        value: () => current,
        setValue(next) {
            if (next === current)
                return;
            current = next;
            sync();
        },
    };
}

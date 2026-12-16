import { el, icon } from "../core/dom.js";
export function button(options) {
    const variant = options.variant ?? "secondary";
    const size = options.size ?? "md";
    const node = el("button", {
        className: `btn btn-${variant}${size === "sm" ? " btn-sm" : ""}${options.label ? "" : " btn-square"}`,
        attrs: {
            type: options.type ?? "button",
            title: options.title,
        },
    });
    if (options.disabled)
        node.disabled = true;
    if (options.icon)
        node.appendChild(icon(options.icon, { size: size === "sm" ? 14 : 16 }));
    if (options.label)
        node.appendChild(el("span", { text: options.label }));
    if (!options.label) {
        node.setAttribute("aria-label", options.ariaLabel ?? options.title ?? options.icon ?? "button");
    }
    if (options.onClick)
        node.addEventListener("click", options.onClick);
    return node;
}
export function iconButton(options) {
    return button({
        icon: options.icon,
        ariaLabel: options.label,
        title: options.label,
        variant: options.variant ?? "ghost",
        size: options.size ?? "md",
        onClick: options.onClick,
        disabled: options.disabled,
    });
}

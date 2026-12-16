import { el, icon, type IconName } from "../core/dom.js";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger" | "outline";
export type ControlSize = "sm" | "md";

export interface ButtonOptions {
  label?: string;
  variant?: ButtonVariant;
  size?: ControlSize;
  icon?: IconName;
  onClick?: (event: MouseEvent) => void;
  disabled?: boolean;
  type?: "button" | "submit" | "reset";
  title?: string;
  ariaLabel?: string;
}

export function button(options: ButtonOptions): HTMLButtonElement {
  const variant = options.variant ?? "secondary";
  const size = options.size ?? "md";
  const node = el("button", {
    className: `btn btn-${variant}${size === "sm" ? " btn-sm" : ""}${
      options.label ? "" : " btn-square"
    }`,
    attrs: {
      type: options.type ?? "button",
      title: options.title,
    },
  });
  if (options.disabled) node.disabled = true;
  if (options.icon) node.appendChild(icon(options.icon, { size: size === "sm" ? 14 : 16 }));
  if (options.label) node.appendChild(el("span", { text: options.label }));
  if (!options.label) {
    node.setAttribute("aria-label", options.ariaLabel ?? options.title ?? options.icon ?? "button");
  }
  if (options.onClick) node.addEventListener("click", options.onClick);
  return node;
}

export interface IconButtonOptions {
  icon: IconName;
  label: string;
  onClick?: (event: MouseEvent) => void;
  variant?: ButtonVariant;
  size?: ControlSize;
  disabled?: boolean;
}

export function iconButton(options: IconButtonOptions): HTMLButtonElement {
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

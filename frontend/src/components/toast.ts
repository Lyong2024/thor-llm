import { el, icon, type IconName } from "../core/dom.js";

export type ToastTone = "info" | "success" | "warning" | "danger";

const TOAST_ICONS: Record<ToastTone, IconName> = {
  info: "activity",
  success: "check",
  warning: "alert",
  danger: "alert",
};

function container(): HTMLElement {
  let node = document.getElementById("toasts");
  if (!node) {
    node = el("div", {
      className: "toasts",
      attrs: { id: "toasts", role: "status", "aria-live": "polite" },
    });
    document.body.appendChild(node);
  }
  return node;
}

export function toast(message: string, tone: ToastTone = "info", duration = 4000): void {
  const host = container();
  const node = el("div", { className: `toast toast-${tone}`, attrs: { role: "status" } });
  node.appendChild(icon(TOAST_ICONS[tone], { size: 16 }));
  node.appendChild(el("span", { className: "toast-message", text: message }));
  host.appendChild(node);

  window.setTimeout(() => {
    node.classList.add("is-leaving");
    window.setTimeout(() => node.remove(), 180);
  }, duration);
}

import { el, icon, type IconName } from "../core/dom.js";

export interface EmptyStateOptions {
  title: string;
  hint?: string;
  action?: Node;
  icon?: IconName;
}

export function emptyState(options: EmptyStateOptions): HTMLElement {
  const root = el("div", { className: "empty-state" });
  const mark = el("div", { className: "empty-icon" });
  mark.appendChild(icon(options.icon ?? "book", { size: 22 }));
  root.appendChild(mark);
  root.appendChild(el("h3", { className: "empty-title", text: options.title }));
  if (options.hint) root.appendChild(el("p", { className: "empty-hint", text: options.hint }));
  if (options.action) {
    const actions = el("div", { className: "empty-actions" });
    actions.appendChild(options.action);
    root.appendChild(actions);
  }
  return root;
}

export interface SkeletonOptions {
  height?: number;
  width?: string;
  radius?: number;
}

export function skeleton(options: SkeletonOptions = {}): HTMLElement {
  const node = el("div", { className: "skeleton" });
  node.style.height = `${options.height ?? 16}px`;
  node.style.width = options.width ?? "100%";
  if (options.radius !== undefined) node.style.borderRadius = `${options.radius}px`;
  return node;
}

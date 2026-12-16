import { el, icon, type Child, type IconName } from "../core/dom.js";

export interface CardOptions {
  title?: string;
  subtitle?: string;
  actions?: Node | Node[];
  body?: Child;
  className?: string;
}

function append(parent: HTMLElement, content: Node | Node[] | Child): void {
  if (content === null || content === undefined || content === false) return;
  if (Array.isArray(content)) {
    for (const item of content) append(parent, item as Child);
  } else if (content instanceof Node) {
    parent.appendChild(content);
  } else {
    parent.appendChild(document.createTextNode(String(content)));
  }
}

export function card(options: CardOptions): HTMLElement {
  const node = el("section", { className: `card${options.className ? ` ${options.className}` : ""}` });
  if (options.title || options.subtitle || options.actions) {
    const head = el("header", { className: "card-head" });
    const titles = el("div", { className: "card-titles" });
    if (options.title) titles.appendChild(el("h3", { className: "card-title", text: options.title }));
    if (options.subtitle) titles.appendChild(el("p", { className: "card-subtitle", text: options.subtitle }));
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

export type StatTone = "accent" | "success" | "warning" | "danger" | "neutral";

export interface StatCardOptions {
  label: string;
  value: string | number;
  hint?: string;
  icon?: IconName;
  tone?: StatTone;
}

export function statCard(options: StatCardOptions): HTMLElement {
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
  if (options.hint) body.appendChild(el("div", { className: "stat-hint", text: options.hint }));
  node.appendChild(body);
  return node;
}

export interface PageHeaderOptions {
  title: string;
  description?: string;
  actions?: Node | Node[];
}

export function pageHeader(options: PageHeaderOptions): HTMLElement {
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

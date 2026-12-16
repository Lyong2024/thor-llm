import { el, type Child } from "../core/dom.js";
import { button, iconButton } from "./button.js";

export interface DialogOptions {
  title?: string;
  description?: string;
  body?: Child;
  actions?: Node | Node[] | Child;
  size?: "sm" | "md" | "lg";
  dismissible?: boolean;
  modal?: boolean;
  container?: HTMLElement;
  onClose?: () => void;
}

export interface DialogHandle {
  root: HTMLDialogElement;
  open(): void;
  close(): void;
}

function appendContent(parent: HTMLElement, content: Node | Node[] | Child): void {
  if (content === null || content === undefined || content === false) return;
  if (Array.isArray(content)) {
    for (const item of content) appendContent(parent, item as Child);
  } else if (content instanceof Node) {
    parent.appendChild(content);
  } else {
    parent.appendChild(document.createTextNode(String(content)));
  }
}

export function dialog(options: DialogOptions): DialogHandle {
  const root = el("dialog", { className: `dialog dialog-${options.size ?? "md"}` });
  const panel = el("div", { className: "dialog-panel" });

  const head = el("header", { className: "dialog-head" });
  const titles = el("div", { className: "dialog-titles" });
  if (options.title) titles.appendChild(el("h2", { className: "dialog-title", text: options.title }));
  if (options.description) {
    titles.appendChild(el("p", { className: "dialog-description", text: options.description }));
  }
  const dismissible = options.dismissible !== false;
  head.appendChild(titles);
  if (dismissible) {
    head.appendChild(iconButton({ icon: "x", label: "关闭", onClick: () => close() }));
  }
  panel.appendChild(head);

  if (options.body !== undefined) {
    const body = el("div", { className: "dialog-body" });
    appendContent(body, options.body);
    panel.appendChild(body);
  }

  if (options.actions !== undefined) {
    const footer = el("footer", { className: "dialog-actions" });
    appendContent(footer, options.actions);
    panel.appendChild(footer);
  }

  root.appendChild(panel);

  let attached = false;
  let previousFocus: HTMLElement | null = null;

  function attach(): void {
    if (!attached) {
      (options.container ?? document.body).appendChild(root);
      attached = true;
    }
  }

  function close(): void {
    if (root.open) root.close();
    else finalize();
  }

  function finalize(): void {
    if (!attached) return;
    attached = false;
    root.remove();
    if (previousFocus && document.contains(previousFocus)) previousFocus.focus();
    previousFocus = null;
    options.onClose?.();
  }

  function open(): void {
    attach();
    if (root.open) return;
    previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    if (options.modal === false) root.show();
    else root.showModal();
    const focusable = root.querySelector<HTMLElement>(
      "input, select, textarea, button:not([aria-hidden='true'])",
    );
    focusable?.focus();
  }

  root.addEventListener("cancel", (event) => {
    event.preventDefault();
    if (dismissible) close();
  });
  root.addEventListener("close", finalize);
  root.addEventListener("click", (event) => {
    if (event.target === root && dismissible) close();
  });

  return { root, open, close };
}

export interface ConfirmOptions {
  title: string;
  description?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
}

export function confirmDialog(options: ConfirmOptions): Promise<boolean> {
  let resolve!: (value: boolean) => void;
  const promise = new Promise<boolean>((done) => {
    resolve = done;
  });
  let confirmed = false;
  let settled = false;
  const finish = (): void => {
    if (settled) return;
    settled = true;
    resolve(confirmed);
  };

  const cancelButton = button({
    label: options.cancelLabel ?? "取消",
    variant: "secondary",
    onClick: () => handle.close(),
  });
  const confirmButton = button({
    label: options.confirmLabel ?? "确认",
    variant: options.danger ? "danger" : "primary",
    onClick: () => {
      confirmed = true;
      handle.close();
    },
  });

  const handle = dialog({
    title: options.title,
    description: options.description,
    actions: [cancelButton, confirmButton],
    size: "sm",
    onClose: finish,
  });
  handle.open();
  return promise;
}

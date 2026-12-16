import { el, icon } from "../../core/dom.js";
import { renderMarkdown } from "../../core/markdown.js";
import { chatActionIcon } from "./message-icons.js";

/** Display text preparation for model reasoning (DSH `reasoningText`). */
export function reasoningText(text: string): string {
  if (text[0] !== "<") return text;
  const opening = "<signature>";
  const closing = "</signature>";
  let current = text;
  let stripped = false;
  while (true) {
    if (opening.startsWith(current)) return "";
    if (!current.startsWith(opening)) return stripped ? current : text;
    const end = current.indexOf(closing, opening.length);
    if (end === -1) return "";
    let start = end + closing.length;
    if (current[start] === "\n") start += 1;
    else if (current[start] === "\r" && current[start + 1] === "\n") start += 2;
    current = current.slice(start);
    stripped = true;
  }
}

function latestCompletedParagraphFirstLine(text: string): string {
  let summary = "";
  let paragraphStart = 0;
  const separator = /\r?\n(?:[\t ]*\r?\n)+/g;
  while (true) {
    const nextParagraph = separator.exec(text);
    const paragraphEnd =
      nextParagraph === null ? text.length : nextParagraph.index + nextParagraph[0].indexOf("\n");
    const newline = text.indexOf("\n", paragraphStart);
    if (newline !== -1 && newline <= paragraphEnd) {
      const candidate = text.slice(paragraphStart, newline).trim();
      if (candidate !== "") summary = candidate;
    }
    if (nextParagraph === null) return summary;
    paragraphStart = nextParagraph.index + nextParagraph[0].length;
  }
}

/** Collapsed summary preview: latest completed paragraph first line while running, first line when settled. */
export function reasoningSummary(text: string, running: boolean): string {
  const newline = text.indexOf("\n");
  const source = running
    ? latestCompletedParagraphFirstLine(text)
    : newline === -1
      ? text
      : text.slice(0, newline);
  return source.replaceAll("**", "");
}

export interface ReasoningRowOptions {
  /** Complete or streaming reasoning text (may include signature blocks). */
  text: string;
  /** Whether this block is still streaming. */
  running: boolean;
  /** Controlled open state. */
  open: boolean;
  onToggle: (open: boolean) => void;
  /** Render expanded body as Markdown instead of plain text. */
  renderThinkingAsMarkdown: boolean;
}

export interface ReasoningRowHandle {
  /** Stable disclosure root; streaming updates mutate its contents in place. */
  root: HTMLElement;
  /** Update the visible reasoning and running state without replacing DOM nodes. */
  update(text: string, running: boolean): void;
}

/**
 * Stable DSH-style reasoning disclosure. The DOM row and click listeners are
 * created once; live deltas update title/summary/body in place so clicking and
 * reading reasoning while it streams never races full transcript re-renders.
 * Returns a hidden placeholder when there is no displayable reasoning yet.
 */
export function createReasoningRow(options: ReasoningRowOptions): ReasoningRowHandle {
  let open = options.open;
  let running = options.running;
  let sourceText = options.text ?? "";

  const root = el("div", { className: "chat-reasoning" });
  const header = el("div", {
    className: "chat-disclosure-header",
    attrs: { "data-disclosure-header": "" },
  });
  const row = el("div", {
    className: "chat-disclosure-row",
    attrs: {
      "data-disclosure-row": "",
      role: "button",
      "aria-expanded": open ? "true" : "false",
    },
  });
  row.tabIndex = 0;

  const leading = el("span", { className: "chat-disclosure-leading" });
  const idle = el("span", { className: "chat-disclosure-icon-idle" });
  idle.appendChild(icon("brain", { size: 14 }));
  const chevron = el("span", { className: "chat-disclosure-chevron-hover" });
  leading.append(idle, chevron);

  const content = el("span", { className: "chat-disclosure-content" });
  const title = el("span", { className: "chat-disclosure-title" });
  const separator = el("span", {
    className: "chat-disclosure-separator",
    attrs: { "aria-hidden": "true" },
  });
  const summaryText = el("span", { className: "chat-disclosure-summary-text" });
  const summary = el("span", { className: "chat-disclosure-summary" }, summaryText);
  content.append(title, separator, summary);
  row.append(leading, content);
  header.appendChild(row);

  const body = el("div", { className: "chat-think-body" });
  root.append(header, body);

  function paint(): void {
    const displayText = reasoningText(sourceText);
    const hasContent = displayText.trim() !== "";
    const preview = hasContent && !open ? reasoningSummary(displayText, running) : "";

    root.hidden = !hasContent;
    root.setAttribute("data-state", running ? "running" : "ok");
    root.toggleAttribute("data-expanded", open);
    root.toggleAttribute("data-preview", preview !== "");

    title.textContent = running ? "思考中" : "已思考";
    row.setAttribute("aria-expanded", open ? "true" : "false");
    chevron.replaceChildren(chatActionIcon(open ? "chevronUp" : "chevronDown", 14));
    summaryText.textContent = preview;

    body.hidden = !open || !hasContent;
    body.classList.toggle("md", options.renderThinkingAsMarkdown);
    if (open && hasContent) {
      if (options.renderThinkingAsMarkdown) body.innerHTML = renderMarkdown(displayText);
      else body.textContent = displayText;
    } else {
      body.replaceChildren();
    }
  }

  function toggle(next?: boolean): void {
    open = typeof next === "boolean" ? next : !open;
    options.onToggle(open);
    paint();
  }

  row.addEventListener("click", () => toggle());
  row.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    toggle();
  });

  paint();
  return {
    root,
    update(text: string, nextRunning: boolean): void {
      sourceText = text ?? "";
      running = nextRunning;
      paint();
    },
  };
}

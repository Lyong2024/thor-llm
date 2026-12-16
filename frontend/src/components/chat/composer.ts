import { el, icon, type IconName } from "../../core/dom.js";
import type { Attachment, ChatState } from "./types.js";

export interface ComposerContext {
  state: ChatState;
  siteName: () => string;
  isGuest: () => boolean;
  isAuthOpen: () => boolean;
  openLogin: () => void;
  toggleSetting: (key: "thinking" | "search_enabled") => Promise<void>;
  send: (raw: string) => Promise<void>;
}

export function autoGrow(area: HTMLTextAreaElement): void {
  area.style.height = "auto";
  area.style.height = `${Math.min(area.scrollHeight, 200)}px`;
}

function composerPlaceholder(ctx: ComposerContext): string {
  if (ctx.isGuest()) return "登录后即可对话";
  const name = ctx.siteName();
  return ctx.state.settings.send_on_enter
    ? `给 ${name} 发消息… Enter 发送，Shift+Enter 换行`
    : `给 ${name} 发消息… Ctrl+Enter 发送，Shift+Enter 换行`;
}

export function fillComposer(state: ChatState, text: string): void {
  state.draft = text;
  const input = document.querySelector(".composer textarea") as HTMLTextAreaElement | null;
  if (!input) return;
  input.value = text;
  autoGrow(input);
  input.focus();
  input.setSelectionRange(text.length, text.length);
}

export function clearComposerInputs(): void {
  const input = document.querySelector(".composer textarea") as HTMLTextAreaElement | null;
  if (input) {
    input.value = "";
    input.style.height = "auto";
  }
  const chips = document.querySelector(".attach-chips");
  if (chips instanceof HTMLElement) {
    chips.replaceChildren();
    chips.hidden = true;
  }
  const count = document.querySelector(".composer-count");
  if (count instanceof HTMLElement) count.textContent = "0 字";
}

export function updateBusyUi(state: ChatState): void {
  const sendBtn = document.querySelector(".composer .send") as HTMLButtonElement | null;
  if (sendBtn) sendBtn.disabled = state.busy;
}

export function flashNotice(message: string): void {
  const line = document.querySelector(".compose-notice");
  if (!(line instanceof HTMLElement)) return;
  line.textContent = message;
  window.setTimeout(() => {
    if (line.textContent === message) line.textContent = "";
  }, 4000);
}

const TEXT_FILE =
  /\.(txt|md|markdown|json|csv|tsv|log|ya?ml|toml|ini|cfg|conf|py|js|ts|tsx|jsx|sh|bash|c|h|cpp|hpp|rs|go|java|kt|swift|sql|html|css|xml|tex)$/i;

interface PdfModule {
  GlobalWorkerOptions: { workerSrc: string };
  getDocument(options: { data: Uint8Array }): {
    promise: Promise<{
      numPages: number;
      getPage(index: number): Promise<{
        getTextContent(): Promise<{ items: { str?: string }[] }>;
      }>;
    }>;
  };
}

async function pdfText(file: File): Promise<string> {
  // Dynamic import keeps the large PDF.js runtime lazy and resolves the browser-only
  // /ui/vendor path that TypeScript cannot statically type-check.
  // @ts-expect-error browser asset loaded at runtime without TypeScript declarations
  const pdfjs = (await import("/ui/vendor/pdfjs/pdf.min.mjs")) as PdfModule;
  pdfjs.GlobalWorkerOptions.workerSrc = "/ui/vendor/pdfjs/pdf.worker.min.mjs";
  const data = new Uint8Array(await file.arrayBuffer());
  const doc = await pdfjs.getDocument({ data }).promise;
  const pages: string[] = [];
  for (let index = 1; index <= doc.numPages; index += 1) {
    const page = await doc.getPage(index);
    const content = await page.getTextContent();
    pages.push(content.items.map((item) => item.str ?? "").join(" "));
  }
  return pages.join("\n\n");
}

async function readAttachment(file: File): Promise<Attachment | null> {
  if (file.type.startsWith("image/")) {
    flashNotice("当前模型是纯文本，不能读取图片");
    return null;
  }
  const isPdf = file.type === "application/pdf" || /\.pdf$/i.test(file.name);
  let body = "";
  try {
    if (isPdf) body = await pdfText(file);
    else if (TEXT_FILE.test(file.name) || file.type.startsWith("text/")) body = await file.text();
    else {
      flashNotice("只支持文本类文件与 PDF");
      return null;
    }
  } catch (error) {
    flashNotice(error instanceof Error ? error.message : "附件读取失败");
    return null;
  }
  if (!body.trim()) {
    flashNotice("附件没有可读取的文本");
    return null;
  }
  return { name: file.name, text: body };
}

export function withAttachments(state: ChatState, text: string): string {
  if (state.attachments.length === 0) return text;
  let budget = 120_000;
  const blocks: string[] = [];
  for (const item of state.attachments) {
    let body = item.text;
    if (body.length > budget) body = `${body.slice(0, budget)}\n…（已截断）`;
    budget -= body.length;
    blocks.push(`【附件：${item.name}】\n${body}\n【附件结束】`);
    if (budget <= 0) break;
  }
  state.attachments = [];
  return `${blocks.join("\n\n")}\n\n${text}`.trim();
}

function toolToggle(
  ctx: ComposerContext,
  key: "thinking" | "search_enabled",
  label: string,
  iconName: IconName,
): HTMLButtonElement {
  const { state } = ctx;
  const active = Boolean(state.settings[key]);
  const disabled = key === "search_enabled" && !ctx.isGuest() && !state.searchReady;
  const btn = el("button", {
    className: `tool-toggle${active ? " active" : ""}${disabled ? " is-disabled" : ""}`,
    attrs: {
      type: "button",
      "aria-pressed": active ? "true" : "false",
      "data-toggle": key,
      title: disabled ? "请先在「网络搜索」中配置并启用至少一个有效的搜索源" : label,
    },
  }) as HTMLButtonElement;
  btn.disabled = disabled;
  btn.append(icon(iconName, { size: 15 }), el("span", { text: label }));
  btn.addEventListener("click", () => {
    if (disabled) return;
    void ctx.toggleSetting(key);
  });
  return btn;
}

export function createComposer(ctx: ComposerContext): HTMLElement {
  const { state } = ctx;
  const wrap = el("div", { className: "chat-compose" });
  const box = el("div", { className: "composer" });
  const input = el("textarea", {
    attrs: { placeholder: composerPlaceholder(ctx), rows: "1", "aria-label": "输入消息" },
  }) as HTMLTextAreaElement;
  input.value = state.draft;

  const chips = el("div", { className: "attach-chips" });
  const noticeLine = el("div", { className: "compose-notice" });
  const count = el("span", { className: "composer-count", text: `${state.draft.length} 字` });

  const picker = el("input", {
    attrs: {
      type: "file",
      multiple: "multiple",
      accept:
        ".txt,.md,.markdown,.json,.csv,.tsv,.log,.yml,.yaml,.toml,.ini,.cfg,.conf,.py,.js,.ts,.tsx,.jsx,.sh,.bash,.c,.h,.cpp,.hpp,.rs,.go,.java,.kt,.swift,.sql,.html,.css,.xml,.tex,.pdf,text/*,application/pdf",
    },
  }) as HTMLInputElement;
  picker.hidden = true;

  function paintAttachments(): void {
    if (state.attachments.length === 0) {
      chips.replaceChildren();
      chips.hidden = true;
      return;
    }
    chips.hidden = false;
    chips.replaceChildren(
      ...state.attachments.map((item, index) => {
        const chip = el("span", { className: "attach-chip" });
        chip.append(el("span", { text: item.name }));
        const remove = el("button", {
          className: "chip-x",
          attrs: { type: "button", "aria-label": `移除附件 ${item.name}` },
          text: "×",
        });
        remove.addEventListener("click", () => {
          state.attachments.splice(index, 1);
          paintAttachments();
        });
        chip.appendChild(remove);
        return chip;
      }),
    );
  }
  paintAttachments();

  picker.addEventListener("change", () => {
    const files = [...(picker.files ?? [])];
    picker.value = "";
    if (!files.length) return;
    void (async () => {
      for (const file of files) {
        const attachment = await readAttachment(file);
        if (attachment) state.attachments.push(attachment);
        paintAttachments();
      }
    })();
  });

  input.addEventListener("input", () => {
    state.draft = input.value;
    autoGrow(input);
    count.textContent = `${state.draft.length} 字`;
  });

  input.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
    const wantsSend = state.settings.send_on_enter || event.ctrlKey || event.metaKey;
    if (!wantsSend) return;
    event.preventDefault();
    void ctx.send(input.value);
  });

  input.addEventListener("paste", (event) => {
    const limit = Number(state.settings.paste_long_text_to_file_len ?? 0);
    if (!(limit > 0)) return;
    const text = event.clipboardData?.getData("text/plain") ?? "";
    if (text.length <= limit) return;
    event.preventDefault();
    const stamp = new Date()
      .toLocaleTimeString("zh-CN", { hour12: false })
      .replace(/:/g, "");
    state.attachments.push({ name: `粘贴文本-${stamp}.txt`, text });
    paintAttachments();
  });

  const bar = el("div", { className: "bar" });
  const clip = el("button", {
    className: "clip",
    attrs: { type: "button", "aria-label": "添加附件", title: "添加文本或 PDF 附件" },
  });
  clip.appendChild(icon("paperclip", { size: 16 }));
  clip.addEventListener("click", () => {
    if (ctx.isGuest()) {
      ctx.openLogin();
      return;
    }
    picker.click();
  });

  const thinkingBtn = toolToggle(ctx, "thinking", "深度思考", "brain");
  const searchBtn = toolToggle(ctx, "search_enabled", "联网搜索", "globe");

  const sendBtn = el("button", {
    className: "send",
    attrs: { type: "button", "aria-label": "发送", title: "发送" },
  }) as HTMLButtonElement;
  sendBtn.appendChild(icon("arrowUp", { size: 18 }));
  sendBtn.disabled = state.busy;
  sendBtn.addEventListener("click", () => void ctx.send(input.value));

  bar.append(clip, picker, thinkingBtn, searchBtn, el("div", { className: "spacer" }), count, sendBtn);
  box.append(chips, input, bar, noticeLine);
  wrap.appendChild(box);

  if (ctx.isGuest()) {
    wrap.appendChild(
      el("div", {
        className: "compose-hint",
        text: "点击输入框或左下角头像登录；管理员可在控制台决定是否开放注册。",
      }),
    );
    input.addEventListener("focus", () => {
      if (ctx.isAuthOpen() || document.querySelector(".auth-overlay")) {
        input.blur();
        return;
      }
      input.blur();
      ctx.openLogin();
    });
    box.addEventListener("click", () => {
      if (document.querySelector(".auth-overlay")) return;
      ctx.openLogin();
    });
  }

  return wrap;
}

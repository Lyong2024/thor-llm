import { el, frag } from "../../../core/dom.js";
import { currentTheme, setTheme, type Theme } from "../../../core/theme.js";
import {
  fieldControl,
  group,
  numberField,
  sectionHead,
  selectField,
  toggleRow,
} from "../controls.js";
import type { SettingsContext } from "../types.js";

export function buildGeneralSection(ctx: SettingsContext): Node {
  const themeSelect = selectField(
    ctx,
    "主题",
    [
      { value: "system", label: "跟随系统" },
      { value: "light", label: "浅色" },
      { value: "dark", label: "深色" },
    ],
    () => currentTheme(),
    (value) => {
      const next: Theme = value === "light" || value === "dark" ? value : "system";
      setTheme(next);
    },
    "仅保存在当前浏览器，切换后立即生效。",
  );

  const prompt = el("textarea", {
    className: "control",
    attrs: { rows: "5", placeholder: "给模型的固定系统指令，可留空" },
  });
  prompt.value = ctx.draft.system_prompt;
  prompt.addEventListener("input", () => {
    ctx.draft.system_prompt = prompt.value;
    ctx.refreshDirty();
  });
  ctx.syncers.push(() => {
    prompt.value = ctx.draft.system_prompt;
  });

  return frag(
    sectionHead("通用", "基础交互、系统提示词与输入方式。"),
    group(
      "外观与提示词",
      null,
      themeSelect.wrapper,
      fieldControl("系统提示词", prompt, "作为每个新对话开头的系统消息。"),
      toggleRow(ctx, "显示系统提示词", "show_system_message", "在对话流顶部显示当前系统提示词。"),
    ),
    group(
      "输入",
      null,
      numberField(ctx, "粘贴长文本转附件阈值", "paste_long_text_to_file_len", {
        integer: true,
        min: 0,
        step: 1,
        hint: "粘贴文本超过该字符数时自动转为附件，0 表示禁用。",
      }),
      toggleRow(ctx, "回车发送", "send_on_enter", "关闭后使用 Ctrl / Cmd + Enter 发送消息。"),
    ),
  );
}

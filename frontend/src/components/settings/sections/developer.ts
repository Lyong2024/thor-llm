import { el, frag } from "../../../core/dom.js";
import { fieldControl, group, sectionHead, selectField } from "../controls.js";
import { validateCustomJson } from "../shared.js";
import type { SettingsContext } from "../types.js";

export function buildDeveloperSection(ctx: SettingsContext): Node {
  const jsonTa = el("textarea", {
    className: "control sm-textarea-mono",
    attrs: {
      rows: "7",
      spellcheck: "false",
      placeholder: '{"chat_template_kwargs": {"enable_thinking": true}}',
    },
  });
  jsonTa.value = ctx.draft.custom_json;
  const jsonErrorEl = el("p", { className: "sm-inline-error", attrs: { role: "alert" } });
  jsonErrorEl.hidden = true;
  ctx.customJsonInput = jsonTa;
  ctx.customJsonErrorEl = jsonErrorEl;
  jsonTa.addEventListener("input", () => {
    ctx.draft.custom_json = jsonTa.value;
    ctx.customJsonError = validateCustomJson(jsonTa.value);
    ctx.paintCustomJsonError();
    ctx.refreshDirty();
  });
  ctx.syncers.push(() => {
    jsonTa.value = ctx.draft.custom_json;
  });

  const cssTa = el("textarea", {
    className: "control sm-textarea-mono",
    attrs: {
      rows: "6",
      spellcheck: "false",
      placeholder: "/* 例如：.chat-thread { max-width: 900px; } */",
    },
  });
  cssTa.value = ctx.draft.custom_css;
  cssTa.addEventListener("input", () => {
    ctx.draft.custom_css = cssTa.value;
    ctx.previewCustomCss();
    ctx.refreshDirty();
  });
  ctx.syncers.push(() => {
    cssTa.value = ctx.draft.custom_css;
  });

  const providerOptions = ctx.providers.map((item) => ({
    value: String(item.id),
    label: `${item.name}${item.model ? ` · ${item.model}` : ""}${item.enabled ? "" : "（已停用）"}`,
  }));
  if (!ctx.providers.some((item) => item.id === ctx.draft.provider_id)) {
    providerOptions.unshift({
      value: String(ctx.draft.provider_id),
      label: ctx.draft.provider_id === 0 ? "本地引擎" : `引擎 #${ctx.draft.provider_id}`,
    });
  }
  const providerSelect = selectField(
    ctx,
    "对话引擎",
    providerOptions,
    () => String(ctx.draft.provider_id),
    (value) => {
      ctx.draft.provider_id = Number(value) || 0;
    },
    ctx.providersError
      ? `引擎列表加载失败：${ctx.providersError}，仍保留当前选择。`
      : "新对话默认调用的 OpenAI 兼容端点。",
  );

  return frag(
    sectionHead("开发者", "高级请求参数、自定义样式与对话引擎。"),
    group(
      "自定义参数",
      null,
      fieldControl(
        "自定义 JSON",
        jsonTa,
        "非空时必须是 JSON 对象；发送请求时合并进引擎参数，不会覆盖 model / messages / stream。",
      ),
      jsonErrorEl,
    ),
    group(
      "自定义样式",
      null,
      fieldControl("自定义 CSS", cssTa, "输入时立即预览；保存后持久生效，关闭未保存会还原。"),
    ),
    group("对话引擎", null, providerSelect.wrapper),
  );
}

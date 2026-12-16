import { el, icon } from "../../../core/dom.js";
import { iconButton } from "../../button.js";
import { dialog, type DialogHandle } from "../../dialog.js";
import { toast } from "../../toast.js";
import { copyText, selectNodeText } from "../clipboard.js";
import { primaryAction, secondaryAction } from "../platform-header.js";

export interface KeyRevealOptions {
  name: string;
  key: string;
  model: string;
  endpoint?: string;
}

function endpointOrigin(): string {
  const origin = window.location.origin;
  if (origin && origin !== "null") return origin;
  return "http://192.168.50.88";
}

export function showKeyRevealDialog(options: KeyRevealOptions): void {
  const keyCode = el("code", { className: "mono", text: options.key });
  const endpoint = options.endpoint ?? `${endpointOrigin()}/v1/chat/completions`;
  const curl = [
    `curl ${endpoint} \\`,
    `  -H 'Authorization: Bearer ${options.key}' \\`,
    `  -H 'Content-Type: application/json' \\`,
    `  -d '{"model":"${options.model}","messages":[{"role":"user","content":"hi"}]}'`,
  ].join("\n");
  const curlBlock = el("pre", { className: "pf-reveal-code mono", text: curl });

  async function copyKey(): Promise<void> {
    const ok = await copyText(options.key);
    if (ok) {
      toast("密钥已复制", "success");
      return;
    }
    selectNodeText(keyCode);
    toast("已选中密钥，请手动复制", "warning");
  }

  const keyBlock = el(
    "div",
    { className: "pf-reveal-key" },
    keyCode,
    (() => {
      const copy = iconButton({
        icon: "copy",
        label: "复制密钥",
        size: "sm",
        variant: "ghost",
        onClick: () => {
          void copyKey();
        },
      });
      copy.classList.add("pf-reveal-copy");
      return copy;
    })(),
  );

  const body = el(
    "div",
    { className: "pf-reveal" },
    el(
      "div",
      { className: "pf-reveal-warning" },
      icon("lock", { size: 15 }),
      el("span", { text: "只显示一次，关闭后无法再次查看完整密钥。" }),
    ),
    el(
      "div",
      { className: "pf-reveal-field" },
      el("div", { className: "pf-reveal-label", text: "API key" }),
      keyBlock,
    ),
    el(
      "div",
      { className: "pf-reveal-field" },
      el("div", { className: "pf-reveal-label", text: "调用示例" }),
      curlBlock,
    ),
    el("p", {
      className: "pf-reveal-hint",
      text: "请立即复制并妥善保存，不要分享或提交到公开仓库。",
    }),
  );

  let handle: DialogHandle | null = null;
  const copyButton = primaryAction({
    label: "复制密钥",
    icon: "copy",
    onClick: () => {
      void copyKey();
    },
  });
  const closeButton = secondaryAction({
    label: "我已保存",
    onClick: () => handle?.close(),
  });

  handle = dialog({
    title: "API 密钥已创建",
    description: `「${options.name}」的完整密钥仅显示这一次。`,
    size: "lg",
    body,
    actions: [closeButton, copyButton],
  });
  handle.root.classList.add("pf-dialog", "pf-reveal-dialog");
  handle.open();
}

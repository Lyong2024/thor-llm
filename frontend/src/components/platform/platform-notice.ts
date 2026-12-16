import { el, icon, type IconName } from "../../core/dom.js";

export type NoticeTone = "neutral" | "warning";

export interface PlatformNoticeOptions {
  text: string;
  icon?: IconName;
  tone?: NoticeTone;
}

export function platformNotice(options: PlatformNoticeOptions): HTMLElement {
  const tone = options.tone ?? "neutral";
  return el(
    "div",
    { className: `pf-notice pf-notice-${tone}`, attrs: { role: "note" } },
    icon(options.icon ?? "info", { size: 15 }),
    el("span", { className: "pf-notice-text", text: options.text }),
  );
}

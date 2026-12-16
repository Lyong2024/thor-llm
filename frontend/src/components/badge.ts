import { el } from "../core/dom.js";

export type BadgeTone = "neutral" | "accent" | "success" | "warning" | "danger";

export interface BadgeOptions {
  text: string;
  tone?: BadgeTone;
}

export function badge(options: BadgeOptions): HTMLElement {
  return el("span", {
    className: `badge badge-${options.tone ?? "neutral"}`,
    text: options.text,
  });
}

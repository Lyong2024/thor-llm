import { el, fmtNumber } from "../../../core/dom.js";
import type { KeyRow } from "./key-types.js";

export interface KeySummaryStats {
  total: number;
  active: number;
  revoked: number;
  requests: number;
}

export function computeKeyStats(keys: readonly KeyRow[]): KeySummaryStats {
  let active = 0;
  let requests = 0;
  for (const key of keys) {
    if (!key.revoked_at) active += 1;
    requests += key.request_count;
  }
  return { total: keys.length, active, revoked: keys.length - active, requests };
}

function statItem(label: string, value: string, hint?: string): HTMLElement {
  const node = el(
    "div",
    { className: "pf-strip-item" },
    el("div", { className: "pf-strip-label", text: label }),
    el("div", { className: "pf-strip-value", text: value }),
  );
  if (hint) node.appendChild(el("div", { className: "pf-strip-hint", text: hint }));
  return node;
}

export function keySummary(stats: KeySummaryStats): HTMLElement {
  return el(
    "div",
    { className: "pf-strip is-compact", attrs: { "aria-label": "密钥概览" } },
    statItem("总数", fmtNumber(stats.total)),
    statItem("有效", fmtNumber(stats.active)),
    statItem("已撤销", fmtNumber(stats.revoked)),
    statItem("请求次数", fmtNumber(stats.requests), "近 30 天保留"),
  );
}

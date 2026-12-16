import { el, fmtNumber } from "../../../core/dom.js";
import { successRatePercent, type UsageTotals } from "./usage-types.js";

function metricItem(label: string, value: string, hint: string): HTMLElement {
  return el(
    "div",
    { className: "pf-strip-item" },
    el("div", { className: "pf-strip-label", text: label }),
    el("div", { className: "pf-strip-value", text: value }),
    el("div", { className: "pf-strip-hint", text: hint }),
  );
}

export function usageSummary(totals: UsageTotals): HTMLElement {
  const failed = Math.max(0, totals.requests - totals.success);
  return el(
    "div",
    { className: "pf-strip", attrs: { "aria-label": "用量概览" } },
    metricItem(
      "请求总数",
      fmtNumber(totals.requests),
      `今日 ${fmtNumber(totals.today)}`,
    ),
    metricItem(
      "成功率",
      `${successRatePercent(totals)}%`,
      `失败 ${fmtNumber(failed)}`,
    ),
    metricItem(
      "平均耗时",
      `${fmtNumber(totals.avg_ms)} ms`,
      "仅统计 /v1",
    ),
    metricItem(
      "有效密钥",
      `${fmtNumber(totals.active_keys)} / ${fmtNumber(totals.total_keys)}`,
      "活跃 / 总数",
    ),
  );
}

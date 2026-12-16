import { chart } from "../../chart.js";
import { el, fmtNumber } from "../../../core/dom.js";
import { segmentedControl } from "../segmented-control.js";
import type { UsageMetric, UsagePayload } from "./usage-types.js";

const REQUEST_COLOR = "#4d6bfe";
const SUCCESS_COLOR = "#16a34a";
const AVG_COLOR = "#4d6bfe";

export interface UsageChartCard {
  node: HTMLElement;
  setData(data: UsagePayload, days: number): void;
}

function legendItem(label: string, color: string): HTMLElement {
  const dot = el("span", { className: "pf-legend-dot", attrs: { "aria-hidden": "true" } });
  dot.style.backgroundColor = color;
  return el("span", { className: "pf-legend-item" }, dot, el("span", { text: label }));
}

export function usageChartCard(): UsageChartCard {
  let metric: UsageMetric = "requests";
  let current: UsagePayload | null = null;
  let currentDays = 14;

  const subtitle = el("p", { className: "pf-section-subtitle", text: "按日统计 /v1 调用" });
  const titles = el(
    "div",
    { className: "pf-card-titles" },
    el("h2", { className: "pf-section-title", text: "调用趋势" }),
    subtitle,
  );

  const metricSwitch = segmentedControl<UsageMetric>({
    items: [
      { value: "requests", label: "请求数" },
      { value: "avg_ms", label: "平均耗时" },
    ],
    value: metric,
    ariaLabel: "图表指标",
    onChange: (next) => {
      metric = next;
      paint();
    },
  });

  const legendHost = el("div", { className: "pf-chart-legend" });
  const chartHost = el("div", { className: "pf-chart-host" });
  const node = el(
    "section",
    { className: "pf-card pf-chart-card" },
    el("div", { className: "pf-card-head" }, titles, metricSwitch.node),
    el("div", { className: "pf-card-body" }, legendHost, chartHost),
  );

  function paint(): void {
    const data = current;
    if (!data) {
      legendHost.replaceChildren();
      chartHost.replaceChildren();
      return;
    }
    subtitle.textContent = `近 ${currentDays} 天按日统计`;
    if (metric === "requests") {
      legendHost.replaceChildren(
        legendItem("请求数", REQUEST_COLOR),
        legendItem("成功数", SUCCESS_COLOR),
      );
      chartHost.replaceChildren(
        chart({
          type: "line",
          series: [
            {
              name: "请求数",
              color: REQUEST_COLOR,
              points: data.series.map((point) => ({ x: point.date, y: point.requests })),
            },
            {
              name: "成功数",
              color: SUCCESS_COLOR,
              points: data.series.map((point) => ({ x: point.date, y: point.success })),
            },
          ],
          height: 260,
          yFormat: (value) => fmtNumber(value),
          ariaLabel: `近 ${currentDays} 天 API 请求数与成功数`,
        }),
      );
      return;
    }
    legendHost.replaceChildren(legendItem("平均耗时 (ms)", AVG_COLOR));
    chartHost.replaceChildren(
      chart({
        type: "line",
        series: [
          {
            name: "平均耗时",
            color: AVG_COLOR,
            points: data.series.map((point) => ({ x: point.date, y: point.avg_ms })),
          },
        ],
        height: 260,
        yFormat: (value) => fmtNumber(value),
        ariaLabel: `近 ${currentDays} 天平均耗时（毫秒）`,
      }),
    );
  }

  return {
    node,
    setData(data: UsagePayload, days: number): void {
      current = data;
      currentDays = days;
      paint();
    },
  };
}

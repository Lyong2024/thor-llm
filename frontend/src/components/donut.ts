import { el } from "../core/dom.js";

export type DonutSegment = { label: string; value: number; color?: string };
export type DonutOptions = {
  segments: DonutSegment[];
  size?: number;
  centerLabel?: string;
  centerValue?: string;
  ariaLabel?: string;
};

const SVG_NS = "http://www.w3.org/2000/svg";
const DEFAULT_COLORS = ["#4d6bfe", "#16a34a", "#d97706", "#d1242f", "#7c3aed"];
const GAP = 2;

function svgEl(tag: string): SVGElement {
  return document.createElementNS(SVG_NS, tag);
}

function colorAt(index: number): string {
  return DEFAULT_COLORS[index % DEFAULT_COLORS.length] ?? "#4d6bfe";
}

export function donut(options: DonutOptions): HTMLElement {
  const { segments, size, centerLabel, centerValue, ariaLabel } = options;
  const side = size ?? 140;
  const strokeWidth = 14;
  const radius = side / 2 - 10;
  const cx = side / 2;
  const cy = side / 2;
  const circumference = 2 * Math.PI * radius;

  const wrapper = el("div", { className: "donut" });
  const svgContainer = el("div", { className: "donut-svg-container" });
  const svg = svgEl("svg") as SVGSVGElement;
  svg.setAttribute("viewBox", `0 0 ${side} ${side}`);
  svg.setAttribute("width", String(side));
  svg.setAttribute("height", String(side));
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", ariaLabel ?? "环形图");

  const total = segments.reduce((sum, segment) => sum + segment.value, 0);
  if (total === 0) {
    const circle = svgEl("circle") as SVGCircleElement;
    circle.setAttribute("cx", String(cx));
    circle.setAttribute("cy", String(cy));
    circle.setAttribute("r", String(radius));
    circle.setAttribute("fill", "none");
    circle.setAttribute("stroke", "var(--border)");
    circle.setAttribute("stroke-width", String(strokeWidth));
    svg.appendChild(circle);
  } else {
    let accumulated = 0;
    segments.forEach((segment, index) => {
      const segLen = (segment.value / total) * circumference;
      const drawLen = Math.max(0, segLen - GAP);
      const circle = svgEl("circle") as SVGCircleElement;
      circle.setAttribute("cx", String(cx));
      circle.setAttribute("cy", String(cy));
      circle.setAttribute("r", String(radius));
      circle.setAttribute("fill", "none");
      circle.setAttribute("stroke", segment.color ?? colorAt(index));
      circle.setAttribute("stroke-width", String(strokeWidth));
      circle.setAttribute("stroke-dasharray", `${drawLen} ${circumference - drawLen}`);
      circle.setAttribute("stroke-dashoffset", String(-accumulated));
      circle.setAttribute("transform", `rotate(-90 ${cx} ${cy})`);
      svg.appendChild(circle);
      accumulated += segLen;
    });
  }

  svgContainer.appendChild(svg);

  if (centerValue || centerLabel) {
    const center = el("div", { className: "donut-center" });
    if (centerValue) {
      const value = el("div", { className: "donut-center-value" });
      value.textContent = centerValue;
      center.appendChild(value);
    }
    if (centerLabel) {
      const label = el("div", { className: "donut-center-label" });
      label.textContent = centerLabel;
      center.appendChild(label);
    }
    svgContainer.appendChild(center);
  }
  wrapper.appendChild(svgContainer);

  if (segments.length > 0) {
    const legend = el("div", { className: "donut-legend" });
    segments.forEach((segment, index) => {
      const row = el("div", { className: "donut-legend-item" });
      const dot = el("span", { className: "donut-legend-dot" });
      dot.style.backgroundColor = segment.color ?? colorAt(index);
      const label = el("span", { className: "donut-legend-label" });
      label.textContent = segment.label;
      const value = el("span", { className: "donut-legend-value" });
      value.textContent = String(segment.value);
      row.appendChild(dot);
      row.appendChild(label);
      row.appendChild(value);
      legend.appendChild(row);
    });
    wrapper.appendChild(legend);
  }

  return wrapper;
}

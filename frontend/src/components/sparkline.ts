import { el } from "../core/dom.js";

export type SparklineOptions = {
  values: number[];
  height?: number;
  color?: string;
  ariaLabel?: string;
};

const SVG_NS = "http://www.w3.org/2000/svg";

function svgEl(tag: string): SVGElement {
  return document.createElementNS(SVG_NS, tag);
}

export function sparkline(options: SparklineOptions): HTMLElement {
  const { values, height, color, ariaLabel } = options;
  const h = height ?? 40;
  const stroke = color ?? "#4d6bfe";

  if (values.length === 0) {
    const wrapper = el("div", { className: "sparkline is-empty" });
    wrapper.style.height = `${h}px`;
    return wrapper;
  }

  const wrapper = el("div", { className: "sparkline" });
  wrapper.style.height = `${h}px`;

  const svg = svgEl("svg") as SVGSVGElement;
  svg.setAttribute("viewBox", `0 0 160 ${h}`);
  svg.setAttribute("width", "100%");
  svg.setAttribute("height", String(h));
  svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", ariaLabel ?? "趋势");

  if (values.length < 2) {
    const circle = svgEl("circle") as SVGCircleElement;
    circle.setAttribute("cx", "80");
    circle.setAttribute("cy", String(h / 2));
    circle.setAttribute("r", "2");
    circle.setAttribute("fill", stroke);
    svg.appendChild(circle);
  } else {
    const min = Math.min(...values);
    const max = Math.max(...values);
    const range = max - min;
    const points = values.map((value, index) => {
      const x = (index / (values.length - 1)) * 160;
      const y = range === 0 ? h / 2 : h - ((value - min) / range) * h;
      return `${x},${y}`;
    });
    const polyline = svgEl("polyline") as SVGPolylineElement;
    polyline.setAttribute("points", points.join(" "));
    polyline.setAttribute("stroke", stroke);
    polyline.setAttribute("stroke-width", "1.6");
    polyline.setAttribute("fill", "none");
    svg.appendChild(polyline);
  }

  wrapper.appendChild(svg);
  return wrapper;
}

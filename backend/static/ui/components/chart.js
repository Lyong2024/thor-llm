import { el } from "../core/dom.js";
const NS = "http://www.w3.org/2000/svg";
const DEFAULT_COLORS = ["#4d6bfe", "#16a34a", "#d97706", "#d1242f", "#7c3aed"];
const VB_W = 720;
const PAD_L = 50;
const PAD_R = 18;
const PAD_T = 10;
const PAD_B = 30;
const GRID_LINES = 4;
function svgEl(tag) {
    return document.createElementNS(NS, tag);
}
function colorAt(index) {
    return DEFAULT_COLORS[index % DEFAULT_COLORS.length] ?? "#4d6bfe";
}
function niceMax(v) {
    if (v <= 0)
        return 1;
    const mag = Math.pow(10, Math.floor(Math.log10(v)));
    const norm = v / mag;
    if (norm <= 1)
        return mag;
    if (norm <= 2)
        return 2 * mag;
    if (norm <= 5)
        return 5 * mag;
    return 10 * mag;
}
function formatY(n, fmt) {
    if (fmt)
        return fmt(n);
    const r = Math.round(n * 10) / 10;
    return r % 1 === 0 ? String(Math.round(r)) : r.toFixed(1);
}
export function chart(options) {
    const h = options.height ?? 220;
    const wrapper = el("div", { className: "chart" });
    const svg = svgEl("svg");
    svg.setAttribute("viewBox", `0 0 ${VB_W} ${h}`);
    svg.setAttribute("width", "100%");
    svg.setAttribute("height", String(h));
    svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", options.ariaLabel ?? "图表");
    svg.style.width = "100%";
    const hasData = options.series.some((s) => s.points.length > 0);
    if (!hasData) {
        const txt = svgEl("text");
        txt.setAttribute("x", String(VB_W / 2));
        txt.setAttribute("y", String(h / 2));
        txt.setAttribute("text-anchor", "middle");
        txt.setAttribute("dominant-baseline", "central");
        txt.setAttribute("fill", "currentColor");
        txt.setAttribute("font-size", "14");
        txt.textContent = "暂无数据";
        svg.appendChild(txt);
        wrapper.appendChild(svg);
        return wrapper;
    }
    const allX = [];
    const xSet = new Set();
    for (const s of options.series) {
        for (const p of s.points) {
            const key = String(p.x);
            if (!xSet.has(key)) {
                xSet.add(key);
                allX.push(key);
            }
        }
    }
    let maxVal = 0;
    for (const s of options.series) {
        for (const p of s.points) {
            if (p.y > maxVal)
                maxVal = p.y;
        }
    }
    const yMax = niceMax(maxVal);
    const plotL = PAD_L;
    const plotR = VB_W - PAD_R;
    const plotT = PAD_T;
    const plotB = h - PAD_B;
    const plotW = plotR - plotL;
    const plotH = plotB - plotT;
    const yPos = (v) => plotB - (v / yMax) * plotH;
    const integerCounts = maxVal <= 10 &&
        options.series.every((series) => series.points.every((point) => Number.isInteger(point.y)));
    const tickCount = integerCounts
        ? Math.max(1, Math.round(yMax))
        : yMax <= GRID_LINES
            ? Math.max(1, Math.round(yMax))
            : GRID_LINES;
    for (let i = 0; i <= tickCount; i++) {
        const val = (yMax / tickCount) * i;
        const y = yPos(val);
        const line = svgEl("line");
        line.setAttribute("x1", String(plotL));
        line.setAttribute("y1", String(y));
        line.setAttribute("x2", String(plotR));
        line.setAttribute("y2", String(y));
        line.setAttribute("stroke", "currentColor");
        line.setAttribute("stroke-opacity", "0.15");
        svg.appendChild(line);
        const label = svgEl("text");
        label.setAttribute("x", String(plotL - 4));
        label.setAttribute("y", String(y));
        label.setAttribute("text-anchor", "end");
        label.setAttribute("dominant-baseline", "central");
        label.setAttribute("fill", "currentColor");
        label.setAttribute("font-size", "11");
        label.textContent = formatY(val, options.yFormat);
        svg.appendChild(label);
    }
    const catCount = allX.length;
    const xLabelIndices = new Set();
    xLabelIndices.add(0);
    if (catCount > 1)
        xLabelIndices.add(Math.floor((catCount - 1) / 2));
    xLabelIndices.add(catCount - 1);
    const xForCat = (idx) => catCount === 1 ? plotL + plotW / 2 : plotL + (idx / (catCount - 1)) * plotW;
    for (const idx of xLabelIndices) {
        const text = allX[idx];
        if (text === undefined)
            continue;
        const label = svgEl("text");
        label.setAttribute("x", String(xForCat(idx)));
        label.setAttribute("y", String(plotB + 16));
        const anchor = idx === 0 ? "start" : idx === catCount - 1 ? "end" : "middle";
        label.setAttribute("text-anchor", anchor);
        label.setAttribute("fill", "currentColor");
        label.setAttribute("font-size", "11");
        label.textContent = text;
        svg.appendChild(label);
    }
    const activeSeries = options.series.filter((s) => s.points.length > 0);
    if (options.type === "line") {
        for (let si = 0; si < activeSeries.length; si++) {
            const s = activeSeries[si];
            if (!s)
                continue;
            const color = s.color ?? colorAt(si);
            const pts = [];
            for (const p of s.points) {
                const xi = allX.indexOf(String(p.x));
                if (xi === -1)
                    continue;
                pts.push(`${xForCat(xi)},${yPos(p.y)}`);
            }
            if (pts.length === 0)
                continue;
            const polyline = svgEl("polyline");
            polyline.setAttribute("points", pts.join(" "));
            polyline.setAttribute("fill", "none");
            polyline.setAttribute("stroke", color);
            polyline.setAttribute("stroke-width", "2");
            polyline.setAttribute("stroke-linejoin", "round");
            svg.appendChild(polyline);
        }
    }
    else {
        const numSeries = activeSeries.length;
        const groupW = catCount > 0 ? plotW / catCount : plotW;
        const barGap = 2;
        const barW = Math.max(1, (groupW - barGap * (numSeries + 1)) / Math.max(1, numSeries));
        for (let ci = 0; ci < catCount; ci++) {
            const category = allX[ci];
            if (category === undefined)
                continue;
            const groupX = plotL + ci * groupW;
            for (let si = 0; si < numSeries; si++) {
                const s = activeSeries[si];
                if (!s)
                    continue;
                const color = s.color ?? colorAt(si);
                const pt = s.points.find((p) => String(p.x) === category);
                if (!pt)
                    continue;
                const rect = svgEl("rect");
                rect.setAttribute("x", String(groupX + barGap * (si + 1) + barW * si));
                rect.setAttribute("y", String(yPos(pt.y)));
                rect.setAttribute("width", String(barW));
                rect.setAttribute("height", String(Math.max(0, plotB - yPos(pt.y))));
                rect.setAttribute("fill", color);
                svg.appendChild(rect);
            }
        }
    }
    wrapper.appendChild(svg);
    if (options.series.length > 1) {
        const legend = el("div", { className: "chart-legend" });
        for (let si = 0; si < options.series.length; si++) {
            const s = options.series[si];
            if (!s)
                continue;
            const item = el("div", { className: "chart-legend-item" });
            const dot = el("span", { className: "chart-legend-dot" });
            dot.style.backgroundColor = s.color ?? colorAt(si);
            const name = el("span", { className: "chart-legend-name" });
            name.textContent = s.name;
            item.appendChild(dot);
            item.appendChild(name);
            legend.appendChild(item);
        }
        wrapper.appendChild(legend);
    }
    return wrapper;
}

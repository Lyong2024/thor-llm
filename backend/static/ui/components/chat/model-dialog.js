import { el, fmtNumber } from "../../core/dom.js";
import { dialog } from "../dialog.js";
function basename(path) {
    if (!path)
        return "";
    const parts = path.split("/");
    return parts[parts.length - 1] || path;
}
export function modelLabel(state) {
    const model = state.model;
    if (!model)
        return "未加载";
    if (model.model)
        return model.model;
    return basename(model.path) || "未加载";
}
function formatUptime(seconds) {
    const total = Math.max(0, Math.round(Number(seconds ?? 0)));
    if (!total)
        return "—";
    const days = Math.floor(total / 86400);
    const hours = Math.floor((total % 86400) / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const parts = [];
    if (days)
        parts.push(`${days} 天`);
    if (hours)
        parts.push(`${hours} 小时`);
    if (minutes || !parts.length)
        parts.push(`${minutes} 分钟`);
    return parts.join(" ");
}
export function openModelDialog(state) {
    const model = state.model;
    if (!model)
        return;
    const settings = state.settings;
    const rows = [];
    const displayModel = settings.show_raw_model_names
        ? model.model || basename(model.path) || "—"
        : basename(model.path) || model.model || "—";
    rows.push(["状态", model.up ? "运行中" : "离线"]);
    rows.push(["模型", displayModel]);
    rows.push(["路径", model.path || "—"]);
    rows.push(["上下文", model.context ? fmtNumber(model.context) : "—"]);
    rows.push(["并发槽位", model.slots ? String(model.slots) : "—"]);
    if (settings.show_model_quantization) {
        rows.push(["KV 精度", model.kv_dtype || "—"]);
        rows.push(["权重精度", model.dense_dtype || "—"]);
    }
    if (settings.show_model_tags) {
        rows.push(["视觉", model.vision ? "支持" : "不支持"]);
        rows.push(["推理", model.reasoning ? "支持" : "不支持"]);
    }
    rows.push(["GPU", model.gpu || "—"]);
    rows.push(["CUDA", model.cuda || "—"]);
    if (settings.show_build_version)
        rows.push(["版本", model.version || "—"]);
    rows.push(["解码速度", model.decode_tps ? `${model.decode_tps.toFixed(1)} tok/s` : "—"]);
    rows.push(["运行时长", formatUptime(model.uptime_seconds)]);
    const grid = el("dl", { className: "model-info-grid" });
    for (const [label, value] of rows) {
        const row = el("div", { className: "model-info-row" });
        row.append(el("dt", { text: label }), el("dd", { text: value }));
        grid.appendChild(row);
    }
    let handle;
    const closeBtn = el("button", {
        className: "btn btn-secondary",
        text: "关闭",
        attrs: { type: "button" },
    });
    closeBtn.addEventListener("click", () => handle.close());
    handle = dialog({
        title: "模型信息",
        size: "md",
        body: grid,
        actions: closeBtn,
    });
    handle.open();
}

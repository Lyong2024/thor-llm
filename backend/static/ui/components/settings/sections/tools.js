import { api } from "../../../core/api.js";
import { el, frag } from "../../../core/dom.js";
import { button } from "../../button.js";
import { toast } from "../../toast.js";
import { group, sectionHead, selectField } from "../controls.js";
import { errorText } from "../shared.js";
import { buildSearchRow } from "./tools-search-row.js";
export function buildToolsSection(ctx) {
    const rowPainters = [];
    const gatePainters = [];
    function applyProviders(list) {
        for (const incoming of list) {
            const existing = ctx.searchProviders.find((item) => item.provider === incoming.provider);
            if (existing)
                Object.assign(existing, incoming);
            else
                ctx.searchProviders.push({ ...incoming });
        }
        for (const paint of rowPainters)
            paint();
        for (const paint of gatePainters)
            paint();
    }
    function applyState(state) {
        applyProviders(state.providers);
        if (!state.enabled && ctx.draft.search_enabled) {
            ctx.draft.search_enabled = false;
            ctx.refreshDirty();
        }
        if (typeof window !== "undefined") {
            window.dispatchEvent(new Event("thor:search-changed"));
        }
    }
    async function reloadSearchConfig(trigger) {
        trigger.disabled = true;
        try {
            const state = await api("/api/ui/search");
            ctx.searchProviders = state.providers.map((item) => ({ ...item }));
            if (!state.enabled && ctx.draft.search_enabled) {
                ctx.draft.search_enabled = false;
                ctx.refreshDirty();
            }
            ctx.searchError = "";
            ctx.rerenderTools();
            if (typeof window !== "undefined") {
                window.dispatchEvent(new Event("thor:search-changed"));
            }
            toast("搜索配置已重新加载", "success");
        }
        catch (error) {
            ctx.searchError = errorText(error);
            ctx.rerenderTools();
            toast(`加载失败：${ctx.searchError}`, "danger");
        }
    }
    const gateHint = el("span", { className: "field-hint" });
    const gateSwitch = el("button", {
        className: "switch",
        attrs: { type: "button", role: "switch", "aria-label": "启用联网搜索" },
    });
    gateSwitch.appendChild(el("span", { className: "switch-knob" }));
    const paintGate = () => {
        const validCount = ctx.searchProviders.filter((item) => item.active && item.usable).length;
        const canEnable = validCount > 0;
        if (!canEnable && ctx.draft.search_enabled) {
            ctx.draft.search_enabled = false;
            ctx.refreshDirty();
        }
        const on = canEnable && ctx.draft.search_enabled;
        gateSwitch.classList.toggle("is-on", on);
        gateSwitch.setAttribute("aria-checked", on ? "true" : "false");
        gateSwitch.disabled = !canEnable;
        gateHint.textContent = canEnable
            ? `当前有效搜索源 ${validCount} 个；可在对话页输入框切换「联网搜索」。`
            : "未检测到有效搜索源，无法开启联网搜索；请先保存并启用至少一个有效 API Key / MCP 地址。";
    };
    gateSwitch.addEventListener("click", () => {
        if (!ctx.draft.search_enabled && !ctx.searchProviders.some((item) => item.active && item.usable)) {
            toast("请先保存并启用至少一个有效搜索源", "warning");
            return;
        }
        ctx.draft.search_enabled = !ctx.draft.search_enabled;
        ctx.refreshDirty();
        paintGate();
    });
    ctx.syncers.push(paintGate);
    gatePainters.push(paintGate);
    const enableRow = el("div", { className: "sm-toggle" }, el("div", { className: "sm-toggle-text" }, el("span", { className: "sm-toggle-label", text: "启用联网搜索" }), gateHint), gateSwitch);
    const modeField = selectField(ctx, "多搜索源使用策略", [
        { value: "random", label: "随机使用（每次随机选一个，失败自动切换）" },
        { value: "merge", label: "合并使用（并发查询所有有效源并合并去重）" },
    ], () => ctx.draft.search_mode, (value) => {
        ctx.draft.search_mode = value === "merge" ? "merge" : "random";
    }, "同时启用多个有效搜索源时生效；只有一个有效源时直接使用该源。");
    const parts = [
        sectionHead("工具", "配置联网搜索与 MCP 搜索源；可同时启用多个有效搜索源，并按策略随机或合并使用。"),
        group("联网搜索", null, enableRow, modeField.wrapper),
    ];
    if (ctx.searchError) {
        const retryBtn = button({ label: "重试", icon: "refresh", variant: "secondary", size: "sm" });
        retryBtn.addEventListener("click", () => void reloadSearchConfig(retryBtn));
        parts.push(el("div", { className: "sm-error-box" }, el("span", { text: `搜索配置加载失败：${ctx.searchError}` }), retryBtn));
    }
    else {
        const runtime = {
            registerRowPainter(paint) {
                rowPainters.push(paint);
            },
            applyState,
        };
        const list = el("div", { className: "sm-search-list" });
        if (ctx.searchProviders.length === 0) {
            list.appendChild(el("p", { className: "sm-inline-note", text: "没有可配置的搜索源。" }));
        }
        for (const state of ctx.searchProviders)
            list.appendChild(buildSearchRow(ctx, state, runtime));
        parts.push(group("搜索源 / MCP", "每个搜索源独立保存；可同时启用多个有效搜索源，未配置有效密钥 / 地址的搜索源无法启用。", list));
    }
    paintGate();
    return frag(...parts);
}

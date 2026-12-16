import { api } from "../../../core/api.js";
import { el } from "../../../core/dom.js";
import { emptyState } from "../../empty.js";
import { toast } from "../../toast.js";
import { errorMessage, isAbortError } from "../errors.js";
import { loadingState } from "../loading-state.js";
import { platformHeader, scopeBadge, secondaryAction, } from "../platform-header.js";
import { segmentedControl } from "../segmented-control.js";
import { usageChartCard } from "./usage-chart-card.js";
import { usageSummary } from "./usage-summary.js";
import { usageTables } from "./usage-tables.js";
import { daysForRange, USAGE_RANGES, } from "./usage-types.js";
export function renderUsage(ctx) {
    const root = el("div", { className: "pf-page pf-usage-page" });
    const isAdmin = (ctx.me.permissions ?? []).includes("users.read");
    const badge = scopeBadge(isAdmin ? "全站" : "个人");
    const summaryHost = el("div");
    const tablesHost = el("div");
    const chartCard = usageChartCard();
    const contentHost = el("div", { className: "pf-usage-content" });
    const progress = el("div", {
        className: "pf-progress",
        attrs: { "aria-hidden": "true" },
    });
    let range = "14";
    let payload = null;
    let controller = null;
    let sequence = 0;
    const rangeControl = segmentedControl({
        items: USAGE_RANGES.map((item) => ({ value: item.value, label: item.label })),
        value: range,
        ariaLabel: "统计时间范围",
        onChange: (next) => {
            range = next;
            void load();
        },
    });
    const refreshButton = secondaryAction({
        icon: "refresh",
        ariaLabel: "刷新",
        title: "刷新",
        onClick: () => {
            void load();
        },
    });
    refreshButton.classList.add("pf-refresh-btn");
    const header = platformHeader({
        title: "用量统计",
        subtitle: "统计 /v1 API 调用量、成功率与耗时，只读展示。",
        badge,
        actions: [rangeControl.node, refreshButton],
    });
    root.append(header, progress, contentHost);
    contentHost.appendChild(loadingState("正在加载用量统计…"));
    void load();
    return root;
    function setLoading(loading) {
        root.classList.toggle("is-loading", loading);
        if (loading)
            root.setAttribute("aria-busy", "true");
        else
            root.removeAttribute("aria-busy");
        refreshButton.disabled = loading;
    }
    function renderError(message) {
        const retryButton = secondaryAction({
            label: "重试",
            icon: "refresh",
            onClick: () => {
                void load();
            },
        });
        contentHost.replaceChildren(el("section", { className: "pf-card pf-error-card" }, emptyState({
            title: "无法加载用量",
            hint: message || "请稍后重试。",
            icon: "alert",
            action: retryButton,
        })));
    }
    function paintContent(data) {
        summaryHost.replaceChildren(usageSummary(data.totals));
        chartCard.setData(data, daysForRange(range));
        tablesHost.replaceChildren(usageTables(data));
        contentHost.replaceChildren(summaryHost, chartCard.node, tablesHost);
    }
    async function load() {
        controller?.abort();
        const ac = new AbortController();
        controller = ac;
        const requestId = ++sequence;
        const abortHandler = () => ac.abort();
        if (ctx.signal.aborted)
            ac.abort();
        else
            ctx.signal.addEventListener("abort", abortHandler, { once: true });
        setLoading(true);
        if (!payload)
            contentHost.replaceChildren(loadingState("正在加载用量统计…"));
        try {
            const days = daysForRange(range);
            const data = await api(`/api/ui/usage?days=${days}`, {
                signal: ac.signal,
            });
            if (ac.signal.aborted || requestId !== sequence || ctx.signal.aborted)
                return;
            payload = data;
            badge.textContent = data.scope === "admin" ? "全站" : "个人";
            paintContent(data);
        }
        catch (error) {
            if (ac.signal.aborted ||
                requestId !== sequence ||
                isAbortError(error) ||
                ctx.signal.aborted) {
                return;
            }
            const message = errorMessage(error, "使用量加载失败");
            toast(message, "danger");
            renderError(message);
        }
        finally {
            ctx.signal.removeEventListener("abort", abortHandler);
            if (requestId === sequence)
                setLoading(false);
        }
    }
}

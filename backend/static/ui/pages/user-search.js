import { api } from "../core/api.js";
import { clear, el } from "../core/dom.js";
import { formatSearchError } from "../core/search-errors.js";
import { badge } from "../components/badge.js";
import { button } from "../components/button.js";
import { card, pageHeader } from "../components/card.js";
import { emptyState } from "../components/empty.js";
import { input, select, switchControl } from "../components/input.js";
import { tabs } from "../components/tabs.js";
import { toast } from "../components/toast.js";
const PROVIDER_LABELS = {
    tavily: "Tavily",
    brave: "Brave",
    exa: "Exa",
    bocha: "博查",
    custom: "自定义 MCP",
};
function errorText(error) {
    const message = error instanceof Error ? error.message : "未知错误";
    return formatSearchError(message);
}
function labelOf(provider) {
    return PROVIDER_LABELS[provider] ?? provider;
}
export async function render(ctx) {
    const signal = ctx.signal;
    const bodyHost = el("div");
    let providers = [];
    let validCount = 0;
    let searchEnabled = false;
    let searchMode = "random";
    let active = "tavily";
    function applyState(state) {
        providers = state.providers.map((item) => ({ ...item }));
        validCount = state.valid_count;
        searchEnabled = Boolean(state.enabled) && validCount > 0;
        searchMode = state.mode === "merge" ? "merge" : "random";
        if (typeof window !== "undefined") {
            window.dispatchEvent(new Event("thor:search-changed"));
        }
    }
    async function putSearch(body) {
        const state = await api("/api/ui/search", { method: "PUT", body, signal });
        applyState(state);
    }
    async function saveSetting(patch) {
        await api("/api/ui/settings", { method: "PUT", body: patch, signal });
    }
    async function toggleEnabled(checked) {
        if (checked && validCount === 0) {
            toast("请先保存并启用至少一个有效搜索源", "warning");
            paint();
            return;
        }
        try {
            await saveSetting({ search_enabled: checked });
            searchEnabled = checked;
            toast(checked ? "已启用联网搜索" : "已关闭联网搜索", "success");
        }
        catch (error) {
            if (signal.aborted)
                return;
            toast(`保存失败：${errorText(error)}`, "danger");
        }
        paint();
    }
    async function changeMode(value) {
        const next = value === "merge" ? "merge" : "random";
        const previous = searchMode;
        searchMode = next;
        try {
            await saveSetting({ search_mode: next });
            toast(next === "merge" ? "多搜索源策略：合并使用" : "多搜索源策略：随机使用", "success");
        }
        catch (error) {
            if (signal.aborted)
                return;
            searchMode = previous;
            toast(`保存失败：${errorText(error)}`, "danger");
            paint();
        }
    }
    async function setActive(provider, checked) {
        if (checked && !provider.usable) {
            toast("请先填写并保存有效的密钥 / 地址后才能启用", "warning");
            paint();
            return;
        }
        const wasEnabled = searchEnabled;
        try {
            await putSearch({ provider: provider.provider, active: checked });
            if (signal.aborted)
                return;
            const autoDisabled = wasEnabled && !searchEnabled;
            toast(autoDisabled
                ? `已停用 ${labelOf(provider.provider)}；没有有效搜索源，联网搜索已自动关闭`
                : checked
                    ? `已启用 ${labelOf(provider.provider)}`
                    : `已停用 ${labelOf(provider.provider)}`, autoDisabled ? "warning" : "success");
        }
        catch (error) {
            if (signal.aborted)
                return;
            toast(`切换失败：${errorText(error)}`, "danger");
        }
        paint();
    }
    async function testProvider(provider, queryControl, resultHost, testButton) {
        const query = queryControl.value.trim();
        if (!query) {
            toast("请输入测试关键词", "warning");
            queryControl.focus();
            return;
        }
        testButton.disabled = true;
        clear(resultHost);
        resultHost.appendChild(el("p", { className: "muted", text: "测试中…", style: { margin: "0" } }));
        try {
            const response = await api("/api/ui/search/test", {
                method: "POST",
                body: { provider: provider.provider, query },
                signal,
            });
            if (signal.aborted)
                return;
            clear(resultHost);
            if (response.error) {
                resultHost.appendChild(el("p", {
                    text: formatSearchError(response.error),
                    style: { margin: "0", color: "var(--danger)" },
                }));
                return;
            }
            const results = response.results ?? [];
            if (results.length === 0) {
                resultHost.appendChild(el("p", { className: "muted", text: "没有搜索结果", style: { margin: "0" } }));
                return;
            }
            for (const result of results) {
                const item = el("div", { className: "col", style: { gap: "2px" } });
                const link = el("a", {
                    text: result.title || result.url,
                    attrs: { href: result.url, target: "_blank", rel: "noopener noreferrer" },
                    style: { fontWeight: "600" },
                });
                item.appendChild(link);
                if (result.snippet) {
                    item.appendChild(el("p", {
                        text: result.snippet,
                        style: { margin: "0", color: "var(--muted)", fontSize: "13px" },
                    }));
                }
                resultHost.appendChild(item);
            }
        }
        catch (error) {
            if (signal.aborted)
                return;
            clear(resultHost);
            resultHost.appendChild(el("p", {
                text: `测试失败：${errorText(error)}`,
                style: { margin: "0", color: "var(--danger)" },
            }));
        }
        finally {
            testButton.disabled = false;
        }
    }
    function renderControlCard() {
        const canEnable = validCount > 0;
        const status = el("div", { className: "row" });
        status.append(badge({
            text: `${validCount} 个有效搜索源`,
            tone: validCount > 0 ? "success" : "neutral",
        }), badge({ text: searchEnabled ? "联网搜索已启用" : "联网搜索未启用", tone: searchEnabled ? "accent" : "neutral" }));
        const enableSwitch = switchControl({
            label: "启用联网搜索",
            checked: searchEnabled,
            disabled: !canEnable && !searchEnabled,
            onChange: (checked) => void toggleEnabled(checked),
        });
        const enableRow = el("div", { className: "row", style: { justifyContent: "space-between", gap: "12px", flexWrap: "wrap" } }, el("div", { className: "col", style: { gap: "4px", flex: "1 1 260px" } }, el("strong", { text: "启用联网搜索" }), el("span", {
            className: "muted",
            text: canEnable
                ? "可在对话页输入框切换联网搜索；多个有效搜索源会按下方策略工作。"
                : "没有任何有效搜索源时无法开启联网搜索；请先在下方填写并保存有效的 API Key / MCP 地址，再启用对应搜索源。",
        })), enableSwitch);
        const modeField = select({
            label: "多搜索源使用策略",
            name: "search-mode",
            value: searchMode,
            options: [
                { value: "random", label: "随机使用（每次随机选一个，失败自动切换）" },
                { value: "merge", label: "合并使用（并发查询所有有效源并合并去重）" },
            ],
            hint: "多个有效搜索源同时启用时生效；只有一个有效源时直接使用该源。",
            onChange: (value) => void changeMode(value),
        });
        return card({
            title: "联网搜索设置",
            subtitle: "搜索源可同时启用多个；策略可按随机或合并方式使用。",
            body: el("div", { className: "col", style: { gap: "14px" } }, status, enableRow, modeField),
        });
    }
    function providerForm(provider) {
        const isCustom = provider.provider === "custom";
        const form = el("div", { className: "stack" });
        const head = el("div", {
            className: "row",
            style: { justifyContent: "space-between", alignItems: "center", flexWrap: "wrap" },
        });
        const identity = el("div", { className: "row" });
        identity.append(el("strong", { text: labelOf(provider.provider) }));
        const configured = isCustom ? Boolean(provider.mcp_url.trim()) : provider.has_key;
        identity.appendChild(badge({
            text: isCustom
                ? configured
                    ? "已配置 MCP 地址"
                    : "未配置 MCP 地址"
                : configured
                    ? "已配置密钥"
                    : "未配置密钥",
            tone: configured ? "success" : "neutral",
        }));
        identity.appendChild(badge({
            text: provider.usable ? "有效" : "不可用",
            tone: provider.usable ? "success" : "neutral",
        }));
        if (provider.active)
            identity.appendChild(badge({ text: "已启用", tone: "accent" }));
        head.append(identity, switchControl({
            label: "启用",
            checked: provider.active,
            disabled: !provider.usable,
            onChange: (checked) => void setActive(provider, checked),
        }));
        form.appendChild(head);
        if (!provider.usable) {
            form.appendChild(el("p", {
                className: "muted",
                text: isCustom
                    ? "请填写有效的 MCP 地址（以 http:// 或 https:// 开头）并保存后再启用。"
                    : "请填写并保存有效 API Key 后再启用。",
                style: { margin: "0", fontSize: "13px" },
            }));
        }
        const fields = el("div", { className: "form-grid" });
        const keyField = input({
            label: "API Key",
            name: `${provider.provider}-key`,
            type: "password",
            value: provider.api_key ?? "",
            placeholder: "请输入 API Key",
            autocomplete: "off",
            hint: "密钥默认隐藏，点击眼睛按钮显示/隐藏；清空后保存将移除已保存密钥。",
        });
        fields.appendChild(keyField);
        let mcpField = null;
        let toolField = null;
        if (isCustom) {
            mcpField = input({
                label: "MCP 地址",
                name: "custom-mcp-url",
                placeholder: "https://example.com/mcp",
                value: provider.mcp_url,
                autocomplete: "off",
                hint: "需以 http:// 或 https:// 开头。",
            });
            toolField = input({
                label: "工具名称",
                name: "custom-tool-name",
                placeholder: "可选，留空自动发现",
                value: provider.tool_name,
                autocomplete: "off",
            });
            fields.append(mcpField, toolField);
        }
        form.appendChild(fields);
        const saveButton = button({ label: "保存", variant: "primary" });
        const actions = el("div", { className: "row" }, saveButton);
        form.appendChild(actions);
        saveButton.addEventListener("click", () => {
            void (async () => {
                const body = { provider: provider.provider, active: provider.active };
                const key = keyField.control.value.trim();
                body.api_key = key;
                if (mcpField)
                    body.mcp_url = mcpField.control.value.trim();
                if (toolField)
                    body.tool_name = toolField.control.value.trim();
                const mcpUrl = mcpField ? mcpField.control.value.trim() : provider.mcp_url.trim();
                const usable = isCustom ? /^https?:\/\//i.test(mcpUrl) : Boolean(key);
                if (!usable)
                    body.active = false;
                saveButton.disabled = true;
                try {
                    await putSearch(body);
                    if (signal.aborted)
                        return;
                    toast("搜索配置已保存", "success");
                    paint();
                }
                catch (error) {
                    if (signal.aborted)
                        return;
                    toast(`保存失败：${errorText(error)}`, "danger");
                }
                finally {
                    saveButton.disabled = false;
                }
            })();
        });
        const testSection = el("div", {
            className: "stack",
            style: { borderTop: "1px solid var(--border)", paddingTop: "16px" },
        });
        const testQuery = input({
            label: "测试关键词",
            name: `${provider.provider}-query`,
            value: "thor-llm",
            placeholder: "输入一个查询词",
        });
        const resultHost = el("div", { className: "col" });
        const testButton = button({ label: "测试", icon: "search", variant: "secondary" });
        testButton.addEventListener("click", () => {
            void testProvider(provider, testQuery.control, resultHost, testButton);
        });
        testSection.append(el("div", { className: "row", style: { alignItems: "flex-end" } }, testQuery, testButton), resultHost);
        form.appendChild(testSection);
        return form;
    }
    function renderProvider(host) {
        clear(host);
        const provider = providers.find((item) => item.provider === active);
        if (!provider) {
            host.appendChild(emptyState({ title: "请选择搜索源", icon: "search" }));
            return;
        }
        host.appendChild(providerForm(provider));
    }
    function paint() {
        clear(bodyHost);
        if (providers.length === 0) {
            bodyHost.appendChild(renderControlCard());
            bodyHost.appendChild(emptyState({ title: "没有可配置的搜索源", hint: "请稍后重试。", icon: "search" }));
            return;
        }
        if (!providers.some((provider) => provider.provider === active)) {
            active = providers[0]?.provider ?? "";
        }
        const providerHost = el("div");
        const body = el("div", { className: "col", style: { gap: "16px" } });
        body.append(tabs({
            items: providers.map((provider) => ({
                id: provider.provider,
                label: labelOf(provider.provider),
                badge: provider.active ? "启用" : undefined,
            })),
            active,
            onChange: (id) => {
                active = id;
                renderProvider(providerHost);
            },
        }), providerHost);
        bodyHost.append(renderControlCard(), card({
            title: "搜索源",
            subtitle: "每个搜索源独立保存，可同时启用多个有效搜索源；可直接测试各搜索源可用性。",
            body,
        }));
        renderProvider(providerHost);
    }
    async function load(manual) {
        try {
            const state = await api("/api/ui/search", { signal });
            if (signal.aborted)
                return;
            applyState(state);
            paint();
            if (manual)
                toast("搜索源已刷新", "success");
        }
        catch (error) {
            if (signal.aborted)
                return;
            toast(`搜索源加载失败：${errorText(error)}`, "danger");
            if (providers.length === 0) {
                clear(bodyHost);
                bodyHost.appendChild(emptyState({ title: "无法加载搜索源", hint: "请稍后重试。", icon: "search" }));
            }
        }
    }
    const root = el("div", { className: "stack" });
    root.appendChild(pageHeader({
        title: "网络搜索",
        description: "配置多个搜索服务商与 API Key，让对话可以联网检索；无有效搜索源时无法开启搜索。",
        actions: button({
            label: "刷新",
            icon: "refresh",
            variant: "secondary",
            onClick: () => void load(true),
        }),
    }));
    root.appendChild(bodyHost);
    await load(false);
    return root;
}

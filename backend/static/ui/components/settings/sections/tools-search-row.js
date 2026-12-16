import { api } from "../../../core/api.js";
import { clear, el } from "../../../core/dom.js";
import { button } from "../../button.js";
import { toast } from "../../toast.js";
import { fieldControl } from "../controls.js";
import { withSecretToggle } from "../../input.js";
import { formatSearchError } from "../../../core/search-errors.js";
import { errorText, providerLabel } from "../shared.js";
export function buildSearchRow(ctx, state, runtime) {
    const card = el("div", { className: "sm-search-card" });
    const badges = el("div", { className: "sm-badges" });
    const checkbox = el("input", { attrs: { type: "checkbox" } });
    checkbox.checked = state.active;
    const enableLabel = el("label", { className: "checkbox" }, checkbox, el("span", { text: "启用" }));
    enableLabel.title = state.usable ? "启用该搜索源（可同时启用多个）" : "请先填写并保存有效的密钥 / 地址后才能启用";
    const identity = el("div", { className: "sm-search-identity" }, el("span", { className: "sm-search-name", text: providerLabel(state.provider) }), badges);
    card.appendChild(el("div", { className: "sm-search-head" }, identity, enableLabel));
    const keyInput = el("input", {
        className: "control",
        attrs: {
            type: "password",
            autocomplete: "off",
            placeholder: "请输入 API Key",
        },
    });
    keyInput.value = state.api_key ?? "";
    let keyDirty = false;
    keyInput.addEventListener("input", () => {
        keyDirty = true;
    });
    let mcpInput = null;
    let toolInput = null;
    if (state.provider === "custom") {
        mcpInput = el("input", {
            className: "control",
            attrs: { type: "url", placeholder: "https://example.com/mcp", autocomplete: "off" },
        });
        mcpInput.value = state.mcp_url;
        toolInput = el("input", {
            className: "control",
            attrs: { type: "text", placeholder: "可选，留空自动发现", autocomplete: "off" },
        });
        toolInput.value = state.tool_name;
    }
    const fields = el("div", { className: "sm-search-fields" }, fieldControl("API Key", withSecretToggle(keyInput, "API Key"), "密钥默认隐藏，点击眼睛按钮显示/隐藏；清空后保存将移除已保存密钥。"));
    if (mcpInput && toolInput) {
        fields.appendChild(el("div", { className: "sm-field-row" }, fieldControl("MCP 地址", mcpInput), fieldControl("工具名称", toolInput)));
    }
    card.appendChild(fields);
    const saveBtn = button({ label: "保存配置", variant: "secondary", size: "sm" });
    card.appendChild(el("div", { className: "sm-search-actions" }, saveBtn));
    function paintBadges() {
        clear(badges);
        const configured = state.provider === "custom" ? Boolean(state.mcp_url.trim()) : state.has_key;
        badges.appendChild(el("span", {
            className: `sm-badge ${configured ? "sm-badge-success" : "sm-badge-muted"}`,
            text: state.provider === "custom"
                ? configured
                    ? "已配置地址"
                    : "未配置地址"
                : configured
                    ? "已配置密钥"
                    : "未配置密钥",
        }));
        badges.appendChild(el("span", {
            className: `sm-badge ${state.usable ? "sm-badge-success" : "sm-badge-muted"}`,
            text: state.usable ? "有效" : "不可用",
        }));
        if (state.active) {
            badges.appendChild(el("span", { className: "sm-badge sm-badge-accent", text: "已启用" }));
        }
    }
    function paintRow() {
        checkbox.checked = state.active;
        checkbox.disabled = !state.usable;
        const tip = state.usable ? "启用该搜索源（可同时启用多个）" : "请先填写并保存有效的密钥 / 地址后才能启用";
        checkbox.title = tip;
        enableLabel.title = tip;
        keyInput.placeholder = "请输入 API Key";
        if (!keyDirty)
            keyInput.value = state.api_key ?? "";
        paintBadges();
    }
    runtime.registerRowPainter(paintRow);
    paintRow();
    checkbox.addEventListener("change", () => {
        void (async () => {
            if (!state.usable) {
                checkbox.checked = state.active;
                toast("请先填写并保存有效的密钥 / 地址后才能启用", "warning");
                return;
            }
            const next = checkbox.checked;
            const wasSearchEnabled = ctx.draft.search_enabled;
            checkbox.disabled = true;
            try {
                const result = await api("/api/ui/search", {
                    method: "PUT",
                    body: { provider: state.provider, active: next },
                });
                runtime.applyState(result);
                const autoDisabled = wasSearchEnabled && !result.enabled;
                toast(autoDisabled
                    ? `已停用 ${providerLabel(state.provider)}；没有有效搜索源，联网搜索已自动关闭`
                    : next
                        ? `已启用 ${providerLabel(state.provider)}`
                        : `已停用 ${providerLabel(state.provider)}`, autoDisabled ? "warning" : "success");
            }
            catch (error) {
                checkbox.checked = state.active;
                toast(`切换失败：${errorText(error)}`, "danger");
            }
            finally {
                checkbox.disabled = !state.usable;
            }
        })();
    });
    async function saveRow() {
        const body = { provider: state.provider, active: state.active };
        const key = keyInput.value.trim();
        body.api_key = key;
        const mcpUrl = mcpInput ? mcpInput.value.trim() : state.mcp_url.trim();
        if (mcpInput)
            body.mcp_url = mcpUrl;
        if (toolInput)
            body.tool_name = toolInput.value.trim();
        const usable = state.provider === "custom" ? /^https?:\/\//i.test(mcpUrl) : Boolean(key);
        if (!usable)
            body.active = false;
        saveBtn.disabled = true;
        try {
            const result = await api("/api/ui/search", { method: "PUT", body });
            keyDirty = false;
            runtime.applyState(result);
            keyInput.value = state.api_key ?? "";
            toast(`${providerLabel(state.provider)} 配置已保存`, "success");
        }
        catch (error) {
            toast(`保存失败：${errorText(error)}`, "danger");
        }
        finally {
            saveBtn.disabled = false;
        }
    }
    saveBtn.addEventListener("click", () => void saveRow());
    keyInput.addEventListener("keydown", (event) => {
        if (event.key === "Enter") {
            event.preventDefault();
            void saveRow();
        }
    });
    const queryInput = el("input", {
        className: "control",
        attrs: { type: "text", placeholder: "输入测试关键词", autocomplete: "off" },
    });
    queryInput.value = "thor-llm";
    const testBtn = button({ label: "测试", icon: "search", variant: "secondary", size: "sm" });
    const resultHost = el("div", { className: "sm-search-results" });
    async function runTest() {
        const query = queryInput.value.trim();
        if (!query) {
            toast("请输入测试关键词", "warning");
            queryInput.focus();
            return;
        }
        testBtn.disabled = true;
        clear(resultHost);
        resultHost.appendChild(el("p", { className: "sm-inline-note", text: "测试中…" }));
        try {
            const response = await api("/api/ui/search/test", {
                method: "POST",
                body: { provider: state.provider, query },
            });
            clear(resultHost);
            if (response.error) {
                resultHost.appendChild(el("p", {
                    className: "sm-inline-error",
                    text: formatSearchError(response.error),
                }));
                return;
            }
            const results = response.results ?? [];
            if (results.length === 0) {
                resultHost.appendChild(el("p", { className: "sm-inline-note", text: "没有搜索结果" }));
                return;
            }
            for (const result of results) {
                const item = el("div", { className: "sm-search-result" });
                item.appendChild(el("a", {
                    text: result.title || result.url,
                    attrs: { href: result.url, target: "_blank", rel: "noopener noreferrer" },
                }));
                if (result.snippet)
                    item.appendChild(el("p", { text: result.snippet }));
                resultHost.appendChild(item);
            }
        }
        catch (error) {
            clear(resultHost);
            resultHost.appendChild(el("p", { className: "sm-inline-error", text: `测试失败：${errorText(error)}` }));
        }
        finally {
            testBtn.disabled = false;
        }
    }
    testBtn.addEventListener("click", () => void runTest());
    queryInput.addEventListener("keydown", (event) => {
        if (event.key === "Enter") {
            event.preventDefault();
            void runTest();
        }
    });
    card.append(el("div", { className: "sm-search-test" }, fieldControl("测试查询", queryInput), testBtn), resultHost);
    return card;
}

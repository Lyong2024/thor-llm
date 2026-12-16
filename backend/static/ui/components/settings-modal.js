import { api } from "../core/api.js";
import { clear, el, icon } from "../core/dom.js";
import { applyCustomCss, loadSettings, normalizeSettings, saveSettings, } from "../core/settings.js";
import { button, iconButton } from "./button.js";
import { toast } from "./toast.js";
import { buildDeveloperSection } from "./settings/sections/developer.js";
import { buildDisplaySection } from "./settings/sections/display.js";
import { buildGeneralSection } from "./settings/sections/general.js";
import { buildImportExportSection } from "./settings/sections/io.js";
import { buildSamplingSection } from "./settings/sections/sampling.js";
import { buildToolsSection } from "./settings/sections/tools.js";
import { SETTING_KEYS, cloneSettings, errorText, sameValue, validateCustomJson, } from "./settings/shared.js";
const SECTIONS = [
    { id: "general", label: "通用", icon: "settings" },
    { id: "display", label: "显示", icon: "monitor" },
    { id: "sampling", label: "采样与惩罚", icon: "sliders" },
    { id: "tools", label: "工具", icon: "wrench" },
    { id: "developer", label: "开发者", icon: "code" },
    { id: "io", label: "导入导出", icon: "download" },
];
function ensureStylesheet() {
    if (typeof document === "undefined")
        return;
    const existing = document.querySelector('link[rel="stylesheet"][href*="styles/settings.css"]');
    if (existing)
        return;
    document.head.appendChild(el("link", { attrs: { rel: "stylesheet", href: "/ui/styles/settings.css" } }));
}
export function openSettingsModal(options = {}) {
    ensureStylesheet();
    let closed = false;
    let saved = false;
    let saving = false;
    let original = normalizeSettings(null);
    let draft = normalizeSettings(null);
    let cssPreviewed = false;
    const sectionEls = {};
    const tabEntries = new Map();
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const overlay = el("div", { className: "sm-overlay" });
    const dialogPanel = el("div", {
        className: "sm-panel",
        attrs: {
            role: "dialog",
            "aria-modal": "true",
            "aria-labelledby": "sm-title",
            tabindex: "-1",
        },
    });
    const closeTop = iconButton({ icon: "x", label: "关闭设置", onClick: close });
    closeTop.classList.add("sm-close");
    const navHost = el("nav", {
        className: "sm-nav",
        attrs: {
            role: "tablist",
            "aria-orientation": "vertical",
            "aria-label": "设置分区",
        },
    });
    const side = el("aside", { className: "sm-side" }, el("div", { className: "sm-side-head" }, el("h2", { className: "sm-title", text: "设置", attrs: { id: "sm-title" } }), el("p", { className: "sm-subtitle", text: "管理对话、模型与界面偏好。" })), navHost);
    const contentHostEl = el("div", { className: "sm-content" }, el("div", { className: "sm-loading" }, el("span", { className: "sm-spinner" }), el("span", { text: "正在加载设置…" })));
    const dirtyHint = el("span", { className: "sm-dirty" });
    const closeFootBtn = button({ label: "关闭", variant: "secondary", onClick: close });
    const saveBtn = button({ label: "保存", variant: "primary" });
    saveBtn.disabled = true;
    saveBtn.addEventListener("click", () => void handleSave());
    const foot = el("footer", { className: "sm-foot" }, dirtyHint, el("div", { className: "sm-foot-actions" }, closeFootBtn, saveBtn));
    const main = el("div", { className: "sm-main" }, closeTop, contentHostEl, foot);
    dialogPanel.append(side, main);
    overlay.appendChild(dialogPanel);
    overlay.addEventListener("click", (event) => {
        if (event.target === overlay)
            close();
    });
    document.body.appendChild(overlay);
    document.addEventListener("keydown", onKeydown);
    window.setTimeout(() => {
        if (!closed)
            dialogPanel.focus();
    }, 0);
    const ctx = {
        get draft() {
            return draft;
        },
        set draft(value) {
            draft = value;
        },
        syncers: [],
        refreshDirty,
        syncAll() {
            for (const sync of ctx.syncers)
                sync();
        },
        providers: [],
        providersError: "",
        searchProviders: [],
        searchError: "",
        conversations: [],
        convError: "",
        customJsonError: "",
        customJsonInput: null,
        customJsonErrorEl: null,
        paintCustomJsonError() {
            if (ctx.customJsonErrorEl) {
                ctx.customJsonErrorEl.textContent = ctx.customJsonError;
                ctx.customJsonErrorEl.hidden = !ctx.customJsonError;
            }
            if (ctx.customJsonInput) {
                ctx.customJsonInput.classList.toggle("is-invalid", Boolean(ctx.customJsonError));
            }
        },
        previewCustomCss() {
            applyCustomCss(draft);
            cssPreviewed = true;
        },
        rerenderTools() {
            const panel = sectionEls.tools;
            if (!panel)
                return;
            clear(panel);
            panel.appendChild(buildToolsSection(ctx));
        },
    };
    void (async () => {
        const [loaded, loadedProviders, loadedSearch, loadedConversations] = await Promise.all([
            loadSettings(),
            api("/api/ui/providers").catch(() => null),
            api("/api/ui/search").catch(() => null),
            api("/api/ui/conversations").catch(() => null),
        ]);
        if (closed)
            return;
        original = cloneSettings(loaded);
        draft = cloneSettings(loaded);
        ctx.providers = loadedProviders ?? [];
        ctx.providersError = loadedProviders ? "" : "请求失败";
        ctx.searchProviders = (loadedSearch?.providers ?? []).map((item) => ({ ...item }));
        ctx.searchError = loadedSearch ? "" : "请求失败";
        if (loadedSearch) {
            draft.search_mode = loadedSearch.mode;
            original.search_mode = loadedSearch.mode;
            if (!loadedSearch.enabled) {
                draft.search_enabled = false;
                original.search_enabled = false;
            }
        }
        ctx.conversations = loadedConversations ?? [];
        ctx.convError = loadedConversations ? "" : "请求失败";
        ctx.customJsonError = validateCustomJson(draft.custom_json);
        renderModal();
    })();
    function onKeydown(event) {
        if (event.key === "Escape" && !event.defaultPrevented) {
            event.preventDefault();
            close();
        }
    }
    function close() {
        if (closed)
            return;
        closed = true;
        document.removeEventListener("keydown", onKeydown);
        if (cssPreviewed && !saved)
            applyCustomCss(original);
        overlay.remove();
        document.body.style.overflow = previousOverflow;
    }
    function refreshDirty() {
        const dirty = SETTING_KEYS.some((key) => !sameValue(key, original, draft));
        dirtyHint.textContent = dirty ? "有未保存的修改" : "";
        dirtyHint.classList.toggle("is-dirty", dirty);
    }
    function changedPatch() {
        const patch = {};
        const mutable = patch;
        for (const key of SETTING_KEYS) {
            if (!sameValue(key, original, draft))
                mutable[key] = draft[key];
        }
        return patch;
    }
    function renderModal() {
        clear(navHost);
        clear(contentHostEl);
        const builders = {
            general: () => buildGeneralSection(ctx),
            display: () => buildDisplaySection(ctx),
            sampling: () => buildSamplingSection(ctx),
            tools: () => buildToolsSection(ctx),
            developer: () => buildDeveloperSection(ctx),
            io: () => buildImportExportSection(ctx),
        };
        for (const meta of SECTIONS) {
            const tab = el("button", {
                className: "sm-tab",
                attrs: {
                    type: "button",
                    role: "tab",
                    id: `sm-tab-${meta.id}`,
                    "aria-controls": `sm-panel-${meta.id}`,
                    "aria-selected": "false",
                    tabindex: "-1",
                },
            }, icon(meta.icon, { size: 16 }), el("span", { text: meta.label }));
            tab.addEventListener("click", () => showSection(meta.id));
            const sectionPanel = el("section", {
                className: "sm-section",
                attrs: {
                    role: "tabpanel",
                    id: `sm-panel-${meta.id}`,
                    "aria-labelledby": `sm-tab-${meta.id}`,
                    "data-section": meta.id,
                },
            });
            sectionEls[meta.id] = sectionPanel;
            sectionPanel.appendChild(builders[meta.id]());
            tabEntries.set(meta.id, { tab, panel: sectionPanel });
            navHost.appendChild(tab);
            contentHostEl.appendChild(sectionPanel);
        }
        showSection("general");
        saveBtn.disabled = false;
        ctx.paintCustomJsonError();
        refreshDirty();
    }
    function showSection(id) {
        for (const [sid, entry] of tabEntries) {
            const on = sid === id;
            entry.tab.classList.toggle("is-active", on);
            entry.tab.setAttribute("aria-selected", on ? "true" : "false");
            entry.tab.tabIndex = on ? 0 : -1;
            entry.panel.hidden = !on;
        }
        contentHostEl.scrollTop = 0;
    }
    async function handleSave() {
        if (saving)
            return;
        ctx.customJsonError = validateCustomJson(draft.custom_json);
        ctx.paintCustomJsonError();
        if (ctx.customJsonError) {
            showSection("developer");
            ctx.customJsonInput?.focus();
            toast("自定义 JSON 无效，请先修正", "warning");
            return;
        }
        const patch = changedPatch();
        saving = true;
        saveBtn.disabled = true;
        try {
            const savedSettings = await saveSettings(patch);
            saved = true;
            original = cloneSettings(savedSettings);
            draft = cloneSettings(savedSettings);
            options.onSaved?.(savedSettings);
            toast("设置已保存", "success");
            close();
        }
        catch (error) {
            toast(`保存失败：${errorText(error)}`, "danger");
        }
        finally {
            saving = false;
            saveBtn.disabled = false;
        }
    }
    return { close };
}

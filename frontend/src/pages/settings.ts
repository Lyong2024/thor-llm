import { api } from "../core/api.js";
import { el, icon, type IconName } from "../core/dom.js";
import { can } from "../core/store.js";
import { effectiveTheme, toggleTheme } from "../core/theme.js";
import type { Ctx } from "../core/types.js";
import { badge } from "../components/badge.js";
import { button } from "../components/button.js";
import { card, pageHeader } from "../components/card.js";
import { input, select, switchControl, type InputField } from "../components/input.js";
import { toast } from "../components/toast.js";
interface Provider {
    id: number;
    name: string;
    base_url: string;
    model: string;
    enabled: boolean;
    has_key: boolean;
    builtin: boolean;
}

interface SettingsSection {
    id: string;
    label: string;
    description: string;
    icon: IconName;
    cards: HTMLElement[];
}
interface AdminConfig {
    site_name: string;
    registration_open: boolean;
    docs_enabled: boolean;
    test_enabled: boolean;
    api_enabled: boolean;
    gateway_version?: string;
}
interface BrandingPreset {
    id: string;
    label: string;
    color: string;
}
interface BrandingInfoAdmin {
    preset: string;
    label: string;
    site_name: string;
    version: string;
    logo_url: string;
    icon_url: string;
    presets: BrandingPreset[];
    custom_logo: boolean;
    custom_icon: boolean;
    max_bytes: number;
    allowed_mimes: string[];
}
interface BrandingUploadPayload {
    mime: string;
    data: string;
}
interface BrandingFormState {
    preset: string;
    logo: BrandingUploadPayload | null;
    icon: BrandingUploadPayload | null;
    logoPreview: string;
    iconPreview: string;
    logoName: string;
    iconName: string;
}
interface BrandingPutBody {
    preset: string;
    site_name: string;
    logo?: BrandingUploadPayload;
    icon?: BrandingUploadPayload;
}
const LOGO_MIMES = ["image/svg+xml", "image/png", "image/jpeg", "image/webp"];
const ICON_MIMES = [...LOGO_MIMES, "image/x-icon", "image/vnd.microsoft.icon"];
function errorText(error: unknown): string {
    return error instanceof Error ? error.message : "未知错误";
}
function kvRow(label: string, value: string | Node): HTMLElement {
    return el("div", { className: "row", style: { justifyContent: "space-between", gap: "12px" } }, el("span", { className: "muted", text: label }), typeof value === "string" ? el("span", { text: value }) : value);
}
function resolveBrandMime(file: File, allowed: readonly string[]): string {
    let mime = (file.type || "").toLowerCase();
    if (!mime) {
        const name = file.name.toLowerCase();
        if (name.endsWith(".svg"))
            mime = "image/svg+xml";
        else if (name.endsWith(".png"))
            mime = "image/png";
        else if (name.endsWith(".jpg") || name.endsWith(".jpeg"))
            mime = "image/jpeg";
        else if (name.endsWith(".webp"))
            mime = "image/webp";
        else if (name.endsWith(".ico"))
            mime = "image/x-icon";
    }
    if (!allowed.includes(mime)) {
        throw new Error("不支持的文件类型，请选择 " + allowed.join(" / "));
    }
    return mime;
}
async function readBrandFile(file: File, allowed: readonly string[], maxBytes: number): Promise<BrandingUploadPayload> {
    const mime = resolveBrandMime(file, allowed);
    if (file.size > maxBytes) {
        throw new Error(`文件过大，单个文件上限 ${Math.floor(maxBytes / 1024)} KB`);
    }
    const bytes = new Uint8Array(await file.arrayBuffer());
    let binary = "";
    const chunk = 0x8000;
    for (let index = 0; index < bytes.length; index += chunk) {
        binary += String.fromCharCode(...bytes.subarray(index, index + chunk));
    }
    return { mime, data: window.btoa(binary) };
}
function renderBrandingCard(initial: BrandingInfoAdmin, signal: AbortSignal): HTMLElement {
    let info = initial;
    const state: BrandingFormState = {
        preset: initial.preset,
        logo: null,
        icon: null,
        logoPreview: "",
        iconPreview: "",
        logoName: "",
        iconName: "",
    };
    const titleField = input({
        label: "品牌标题",
        name: "brand-title",
        value: initial.site_name,
        placeholder: "Thor LLM",
        hint: "显示在 Logo 右侧、登录弹窗与浏览器标题；保存后刷新页面生效，重启后端仍保持。",
    });
    titleField.control.maxLength = 64;
    const previewHost = el("div", { className: "brand-preview" });
    const presetGrid = el("div", { className: "brand-presets" });
    const presetButtons = new Map<string, HTMLButtonElement>();
    const note = el("p", { className: "brand-note muted" });
    const customButton = el("button", {
        className: "brand-preset brand-preset-custom",
        attrs: { type: "button" },
    });
    customButton.append(el("span", { className: "brand-custom-plus", text: "+" }), el("span", { text: "自定义" }));
    const logoInput = el("input", {
        attrs: { id: "brand-logo-input", type: "file", accept: LOGO_MIMES.join(",") },
    });
    logoInput.hidden = true;
    const iconInput = el("input", {
        attrs: { id: "brand-icon-input", type: "file", accept: ICON_MIMES.join(",") },
    });
    iconInput.hidden = true;
    const logoPick = button({ label: "选择 Logo 文件", icon: "upload", onClick: () => logoInput.click() });
    const iconPick = button({ label: "选择图标文件", icon: "upload", onClick: () => iconInput.click() });
    const uploadStatus = el("span", { className: "muted" });
    function presetPreview(kind: "logo" | "icon"): string | null {
        if (state.preset === "custom") {
            if (kind === "logo") {
                if (state.logoPreview)
                    return state.logoPreview;
                return info.custom_logo ? info.logo_url : null;
            }
            if (state.iconPreview)
                return state.iconPreview;
            if (info.custom_icon)
                return info.icon_url;
            if (state.logoPreview)
                return state.logoPreview;
            return info.custom_logo ? info.icon_url : null;
        }
        const preset = info.presets.find((item) => item.id === state.preset);
        if (!preset)
            return null;
        return `/brand/preset/${encodeURIComponent(preset.id)}/${kind}.svg`;
    }
    function tile(label: string, src: string | null): HTMLElement {
        const node = el("div", { className: "brand-preview-tile" });
        if (src) {
            node.appendChild(el("img", { attrs: { src, alt: label } }));
        }
        else {
            node.appendChild(el("span", { className: "brand-preview-empty", text: "未设置" }));
        }
        node.appendChild(el("span", { className: "brand-preview-label", text: label }));
        return node;
    }
    function paint() {
        previewHost.replaceChildren(tile("对话页 Logo", presetPreview("logo")), tile("浏览器图标 (favicon)", presetPreview("icon")));
        presetButtons.forEach((btn, id) => {
            btn.classList.toggle("is-active", state.preset === id);
        });
        customButton.classList.toggle("is-active", state.preset === "custom");
        const names = [];
        if (state.logoName)
            names.push(`Logo：${state.logoName}`);
        if (state.iconName)
            names.push(`图标：${state.iconName}`);
        uploadStatus.textContent = names.length ? names.join(" · ") : "未选择新文件";
    }
    for (const preset of initial.presets) {
        const presetButton = el("button", {
            className: "brand-preset",
            attrs: { type: "button" },
        });
        presetButton.append(el("img", {
            attrs: {
                src: `/brand/preset/${encodeURIComponent(preset.id)}/logo.svg`,
                alt: preset.label,
            },
        }), el("span", { text: preset.label }));
        presetButton.addEventListener("click", () => {
            state.preset = preset.id;
            state.logo = null;
            state.icon = null;
            state.logoPreview = "";
            state.iconPreview = "";
            state.logoName = "";
            state.iconName = "";
            paint();
        });
        presetButtons.set(preset.id, presetButton);
        presetGrid.appendChild(presetButton);
    }
    presetGrid.appendChild(customButton);
    customButton.addEventListener("click", () => {
        if (!state.logo && !info.custom_logo) {
            logoInput.click();
            return;
        }
        state.preset = "custom";
        paint();
    });
    logoInput.addEventListener("change", () => {
        void (async () => {
            const file = logoInput.files?.[0];
            if (!file)
                return;
            try {
                const payload = await readBrandFile(file, LOGO_MIMES, info.max_bytes);
                state.logo = payload;
                state.logoPreview = `data:${payload.mime};base64,${payload.data}`;
                state.logoName = file.name;
                state.preset = "custom";
                paint();
            }
            catch (error) {
                toast(errorText(error), "warning");
            }
            finally {
                logoInput.value = "";
            }
        })();
    });
    iconInput.addEventListener("change", () => {
        void (async () => {
            const file = iconInput.files?.[0];
            if (!file)
                return;
            try {
                const payload = await readBrandFile(file, ICON_MIMES, info.max_bytes);
                state.icon = payload;
                state.iconPreview = `data:${payload.mime};base64,${payload.data}`;
                state.iconName = file.name;
                state.preset = "custom";
                paint();
            }
            catch (error) {
                toast(errorText(error), "warning");
            }
            finally {
                iconInput.value = "";
            }
        })();
    });
    note.textContent =
        `支持 SVG / PNG / JPEG / WebP，图标另支持 ICO；单个文件不超过 ${Math.floor(info.max_bytes / 1024)} KB。` +
            "自定义图标可留空（沿用自定义 Logo）。保存后页面会自动刷新，重启服务后仍保持标题与所选标识。";
    const saveButton = button({ label: "保存品牌设置", variant: "primary", icon: "check" });
    saveButton.addEventListener("click", () => {
        void (async () => {
            const title = titleField.control.value.trim();
            if (!title) {
                toast("品牌标题不能为空", "warning");
                titleField.control.focus();
                return;
            }
            if (title.length > 64) {
                toast("品牌标题不能超过 64 个字符", "warning");
                titleField.control.focus();
                return;
            }
            if (!state.logo && !state.icon && state.preset === "custom" && !info.custom_logo) {
                toast("请先上传自定义 Logo 文件", "warning");
                logoInput.click();
                return;
            }
            const body: BrandingPutBody = { preset: state.preset, site_name: title };
            if (state.logo || state.icon) {
                body.preset = "custom";
                if (state.logo)
                    body.logo = state.logo;
                if (state.icon)
                    body.icon = state.icon;
            }
            saveButton.disabled = true;
            try {
                const updated = await api<BrandingInfoAdmin>("/api/ui/branding", {
                    method: "PUT",
                    body,
                    signal,
                });
                if (signal.aborted)
                    return;
                info = updated;
                const iconLink = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
                if (iconLink)
                    iconLink.href = updated.icon_url;
                toast("品牌设置已保存，正在刷新页面…", "success");
                window.setTimeout(() => window.location.reload(), 700);
            }
            catch (error) {
                if (signal.aborted)
                    return;
                toast(`保存失败：${errorText(error)}`, "danger");
                saveButton.disabled = false;
            }
        })();
    });
    paint();
    return card({
        title: "品牌标题、Logo 与图标",
        subtitle: "管理员可设置 Logo 右侧的品牌标题，切换主流模型标识，或上传自定义 Logo / favicon 图标。",
        body: el("div", { className: "col" }, titleField, previewHost, el("div", { className: "field" }, el("span", { className: "field-label", text: "内置标识预设" }), presetGrid), el("div", { className: "brand-upload-row" }, logoPick, iconPick, uploadStatus, logoInput, iconInput), note, el("div", { className: "row" }, saveButton)),
    });
}
export async function render(ctx: Ctx): Promise<HTMLElement> {
    const signal = ctx.signal;
    let adminConfig: AdminConfig | null = null;
    let brandingInfo: BrandingInfoAdmin | null = null;
    let chatSettings: Record<string, unknown> | null = null;
    let providerList: Provider[] = [];
    if (can("settings.write") || can("users.write")) {
        try {
            providerList = await api<Provider[]>("/api/ui/providers", { signal });
        }
        catch (error) {
            if (!signal.aborted)
                toast(`引擎列表加载失败：${errorText(error)}`, "danger");
        }
    }
    if (can("settings.write")) {
        try {
            chatSettings = await api<Record<string, unknown>>("/api/ui/settings", { signal });
        }
        catch (error) {
            if (!signal.aborted)
                toast(`生成参数加载失败：${errorText(error)}`, "danger");
        }
    }
    if (can("users.write")) {
        try {
            adminConfig = await api<AdminConfig>("/api/ui/config", { signal });
        }
        catch (error) {
            if (!signal.aborted)
                toast(`站点配置加载失败：${errorText(error)}`, "danger");
        }
        try {
            brandingInfo = await api<BrandingInfoAdmin>("/api/ui/branding", { signal });
        }
        catch (error) {
            if (!signal.aborted)
                toast(`品牌标识加载失败：${errorText(error)}`, "danger");
        }
    }
    if (signal.aborted)
        return el("div");
    const root = el("div", { className: "stack" });
    root.appendChild(pageHeader({
        title: "设置",
        description: "按类别管理对话与生成、外观与品牌、账号安全及站点功能。",
    }));
    const passwordCard = (() => {
        const currentField = input({
            label: "当前密码",
            name: "current-password",
            type: "password",
            autocomplete: "current-password",
            required: true,
        });
        const newField = input({
            label: "新密码",
            name: "new-password",
            type: "password",
            autocomplete: "new-password",
            required: true,
            minLength: 8,
            hint: "至少 8 位字符。",
        });
        const confirmField = input({
            label: "确认新密码",
            name: "confirm-password",
            type: "password",
            autocomplete: "new-password",
            required: true,
            minLength: 8,
        });
        const submitButton = button({ label: "修改密码", variant: "primary" });
        async function submit() {
            const current = currentField.control.value;
            const next = newField.control.value;
            const confirm = confirmField.control.value;
            if (!current) {
                toast("请输入当前密码", "warning");
                currentField.control.focus();
                return;
            }
            if (next.length < 8) {
                toast("新密码至少 8 位", "warning");
                newField.control.focus();
                return;
            }
            if (next !== confirm) {
                toast("两次输入的新密码不一致", "warning");
                confirmField.control.focus();
                return;
            }
            submitButton.disabled = true;
            try {
                await api("/api/ui/me/password", {
                    method: "POST",
                    body: { current_password: current, new_password: next },
                    signal,
                });
                if (signal.aborted)
                    return;
                toast("密码已修改", "success");
                currentField.control.value = "";
                newField.control.value = "";
                confirmField.control.value = "";
            }
            catch (error) {
                if (signal.aborted)
                    return;
                toast(`修改失败：${errorText(error)}`, "danger");
            }
            finally {
                submitButton.disabled = false;
            }
        }
        submitButton.addEventListener("click", () => void submit());
        return card({
            title: "修改密码",
            subtitle: "修改后其他设备的登录会话将失效。",
            body: el("div", { className: "form-grid" }, currentField, newField, confirmField, el("div", { className: "row" }, submitButton)),
        });
    })();
    const appearanceCard = (() => {
        const themeLabel = el("span", { className: "muted" });
        const lightButton = button({ label: "浅色", icon: "sun" });
        const darkButton = button({ label: "深色", icon: "moon" });
        function paint() {
            const dark = effectiveTheme() === "dark";
            themeLabel.textContent = `当前：${dark ? "深色" : "浅色"}`;
            lightButton.className = `btn ${dark ? "btn-secondary" : "btn-primary"}`;
            darkButton.className = `btn ${dark ? "btn-primary" : "btn-secondary"}`;
            lightButton.setAttribute("aria-pressed", dark ? "false" : "true");
            darkButton.setAttribute("aria-pressed", dark ? "true" : "false");
        }
        lightButton.addEventListener("click", () => {
            if (effectiveTheme() !== "light")
                toggleTheme();
            paint();
        });
        darkButton.addEventListener("click", () => {
            if (effectiveTheme() !== "dark")
                toggleTheme();
            paint();
        });
        paint();
        return card({
            title: "外观",
            subtitle: "选择控制台主题，偏好保存在当前浏览器。",
            body: el("div", { className: "col" }, el("div", { className: "row" }, lightButton, darkButton, themeLabel)),
        });
    })();
    const accountCard = card({
        title: "账号",
        subtitle: "当前登录身份",
        body: el("div", { className: "col" }, kvRow("用户名", ctx.me.username), kvRow("角色", ctx.me.rbac_role || ctx.me.role), el("div", { className: "row" }, button({
            label: "退出登录",
            icon: "logout",
            variant: "danger",
            onClick: () => {
                void (async () => {
                    try {
                        await api("/api/ui/logout", { method: "POST", signal });
                    }
                    catch (error) {
                        if (!signal.aborted)
                            toast(`退出失败：${errorText(error)}`, "danger");
                    }
                    window.location.replace("/");
                })();
            },
        }))),
    });
    const providerCards = (() => {
        const cards: HTMLElement[] = [];
        const list = providerList;
        if (can("settings.write")) {
            const current = typeof chatSettings?.provider_id === "number" ? chatSettings.provider_id : 0;
            const picker = select({
                label: "对话走的引擎",
                name: "provider",
                options: list.filter((item) => item.enabled).map((item) => ({
                    value: String(item.id),
                    label: `${item.name}${item.model ? ` · ${item.model}` : ""}`,
                })),
                value: String(current),
                hint: "本地引擎由网关托管；其他为 OpenAI 兼容上游。",
            });
            const save = button({ label: "保存引擎选择", variant: "primary" });
            save.addEventListener("click", () => {
                void (async () => {
                    save.disabled = true;
                    try {
                        await api("/api/ui/settings", {
                            method: "PUT",
                            body: { provider_id: Number(picker.control.value) || 0 },
                            signal,
                        });
                        if (signal.aborted)
                            return;
                        toast("对话引擎已切换", "success");
                    }
                    catch (error) {
                        if (signal.aborted)
                            return;
                        toast(`切换失败：${errorText(error)}`, "danger");
                    }
                    finally {
                        save.disabled = false;
                    }
                })();
            });
            cards.push(card({
                title: "对话引擎",
                subtitle: "选择新对话默认调用的 OpenAI 兼容端点。",
                body: el("div", { className: "form-grid" }, picker, el("div", { className: "row" }, save)),
            }));
        }
        if (can("users.write")) {
            const name = input({ label: "名称", name: "provider-name", placeholder: "例如 LM Studio" });
            const baseUrl = input({
                label: "Base URL",
                name: "provider-base",
                placeholder: "http://192.168.1.20:1234",
                hint: "不要带 /v1，网关会追加。",
            });
            const model = input({ label: "模型名（可选）", name: "provider-model", placeholder: "留空用上游默认" });
            const apiKey = input({ label: "API Key（可选）", name: "provider-key", type: "password" });
            const save = button({ label: "添加上游", variant: "primary" });
            const rows = el("div", { className: "stack-tight" });
            function paintRows() {
                const custom = list.filter((item) => !item.builtin);
                if (custom.length === 0) {
                    rows.replaceChildren(el("div", { className: "muted", text: "还没有自定义上游。" }));
                    return;
                }
                rows.replaceChildren(...custom.map((item) => {
                    const row = el("div", { className: "row", style: { justifyContent: "space-between" } });
                    const label = el("span", {
                        text: `${item.name} · ${item.base_url}${item.model ? ` · ${item.model}` : ""}${item.has_key ? " · 带 Key" : ""}`,
                    });
                    const del = button({
                        label: "删除",
                        variant: "danger",
                        onClick: () => {
                            void (async () => {
                                try {
                                    await api(`/api/ui/providers/${item.id}`, { method: "DELETE", signal });
                                    list.splice(list.indexOf(item), 1);
                                    paintRows();
                                    toast("已删除", "success");
                                }
                                catch (error) {
                                    if (!signal.aborted)
                                        toast(`删除失败：${errorText(error)}`, "danger");
                                }
                            })();
                        },
                    });
                    row.append(label, del);
                    return row;
                }));
            }
            paintRows();
            save.addEventListener("click", () => {
                void (async () => {
                    const providerName = name.control.value.trim();
                    const url = baseUrl.control.value.trim();
                    if (!providerName || !url) {
                        toast("名称与 Base URL 必填", "warning");
                        return;
                    }
                    save.disabled = true;
                    try {
                        const created = await api<Provider>("/api/ui/providers", {
                            method: "POST",
                            body: {
                                name: providerName,
                                base_url: url,
                                model: model.control.value.trim(),
                                api_key: apiKey.control.value.trim(),
                            },
                            signal,
                        });
                        if (signal.aborted)
                            return;
                        list.push(created);
                        paintRows();
                        name.control.value = "";
                        baseUrl.control.value = "";
                        model.control.value = "";
                        apiKey.control.value = "";
                        toast("上游已添加，刷新后可在引擎列表选择", "success");
                    }
                    catch (error) {
                        if (signal.aborted)
                            return;
                        toast(`添加失败：${errorText(error)}`, "danger");
                    }
                    finally {
                        save.disabled = false;
                    }
                })();
            });
            cards.push(card({
                title: "上游 provider",
                subtitle: "任意 OpenAI 兼容端点，管理员可增删。",
                body: el("div", { className: "form-grid" }, name, baseUrl, pair2(model, apiKey), el("div", { className: "row" }, save), el("div", { className: "settings-subgroup" }, el("h4", { className: "settings-subgroup-title", text: "已添加的上游" }), rows)),
            }));
        }
        return cards;
    })();
    function pair2(a: HTMLElement, b: HTMLElement): HTMLElement {
        return el("div", { className: "grid grid-2" }, a, b);
    }
    const generationCard = (() => {
        const source = chatSettings ?? {};
        const num = (key: string, fallback: number): number => {
            const value = source[key];
            return typeof value === "number" ? value : fallback;
        };
        const text = (key: string, fallback: string): string => {
            const value = source[key];
            return typeof value === "string" ? value : fallback;
        };
        const systemPrompt = el("textarea", {
            className: "control",
            attrs: { rows: "3", placeholder: "给模型的固定指令，可留空" },
        });
        systemPrompt.value = text("system_prompt", "");
        const temperature = input({
            label: "Temperature",
            name: "temperature",
            type: "number",
            value: num("temperature", 0.6),
            hint: "越高越随机，0 = 确定性输出。",
        });
        const topP = input({ label: "Top P", name: "top_p", type: "number", value: num("top_p", 0.95) });
        const topK = input({ label: "Top K", name: "top_k", type: "number", value: num("top_k", 40) });
        const minP = input({ label: "Min P", name: "min_p", type: "number", value: num("min_p", 0) });
        const repeatPenalty = input({
            label: "重复惩罚",
            name: "repeat_penalty",
            type: "number",
            value: num("repeat_penalty", 1.05),
        });
        const repeatLastN = input({
            label: "惩罚窗口",
            name: "repeat_last_n",
            type: "number",
            value: num("repeat_last_n", 64),
        });
        const maxTokens = input({
            label: "最大输出 token",
            name: "max_tokens",
            type: "number",
            value: num("max_tokens", 4096),
        });
        const seed = input({ label: "随机种子", name: "seed", type: "number", value: num("seed", -1) });
        const presence = input({
            label: "存在惩罚",
            name: "presence_penalty",
            type: "number",
            value: num("presence_penalty", 0),
        });
        const frequency = input({
            label: "频率惩罚",
            name: "frequency_penalty",
            type: "number",
            value: num("frequency_penalty", 0),
        });
        const stopWords: string[] = Array.isArray(source.stop)
            ? source.stop.map((item: unknown) => String(item)).filter(Boolean)
            : [];
        const stopList = el("div", { className: "stop-chips" });
        const stopInput = el("input", {
            className: "control",
            attrs: { placeholder: "输入停止词后回车", "aria-label": "添加停止词" },
        });
        function paintStops() {
            if (stopWords.length === 0) {
                stopList.replaceChildren(el("span", { className: "muted", text: "未设置" }));
                return;
            }
            stopList.replaceChildren(...stopWords.map((word: string, index: number) => {
                const chip = el("span", { className: "stop-chip" });
                chip.append(el("code", { text: word }));
                const remove = el("button", {
                    className: "chip-x",
                    attrs: { type: "button", "aria-label": `移除 ${word}` },
                    text: "×",
                });
                remove.addEventListener("click", () => {
                    stopWords.splice(index, 1);
                    paintStops();
                });
                chip.appendChild(remove);
                return chip;
            }));
        }
        function addStop() {
            const value = stopInput.value.trim();
            if (!value)
                return;
            if (stopWords.length >= 8) {
                toast("最多 8 个停止词", "warning");
                return;
            }
            if (!stopWords.includes(value)) {
                stopWords.push(value);
                paintStops();
            }
            stopInput.value = "";
        }
        stopInput.addEventListener("keydown", (event) => {
            if (event.key === "Enter") {
                event.preventDefault();
                addStop();
            }
        });
        paintStops();
        const thinking = switchControl({
            label: "启用思考",
            checked: source.thinking === true,
        });
        const effort = select({
            label: "思考强度",
            name: "reasoning_effort",
            options: [
                { value: "low", label: "low" },
                { value: "high", label: "high" },
                { value: "xhigh", label: "xhigh" },
            ],
            value: text("reasoning_effort", "high"),
        });
        const saveButton = button({ label: "保存生成参数", variant: "primary" });
        const readNumber = (field: InputField, fallback: number): number => {
            const parsed = Number(field.control.value);
            return Number.isFinite(parsed) ? parsed : fallback;
        };
        saveButton.addEventListener("click", () => {
            void (async () => {
                saveButton.disabled = true;
                try {
                    await api("/api/ui/settings", {
                        method: "PUT",
                        body: {
                            system_prompt: systemPrompt.value,
                            temperature: readNumber(temperature, 0.6),
                            top_p: readNumber(topP, 0.95),
                            top_k: Math.round(readNumber(topK, 40)),
                            min_p: readNumber(minP, 0),
                            repeat_penalty: readNumber(repeatPenalty, 1.05),
                            repeat_last_n: Math.round(readNumber(repeatLastN, 64)),
                            max_tokens: Math.round(readNumber(maxTokens, 4096)),
                            seed: Math.round(readNumber(seed, -1)),
                            presence_penalty: readNumber(presence, 0),
                            frequency_penalty: readNumber(frequency, 0),
                            stop: stopWords.slice(0, 8),
                            thinking: thinking.control.getAttribute("aria-checked") === "true",
                            reasoning_effort: effort.control.value,
                        },
                        signal,
                    });
                    if (signal.aborted)
                        return;
                    toast("生成参数已保存", "success");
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
        const PRESETS = [
            {
                name: "精确",
                hint: "低温度、窄采样，适合代码与事实问答",
                values: { temperature: 0.2, top_p: 0.9, top_k: 20, min_p: 0.05, repeat_penalty: 1.05, presence_penalty: 0, frequency_penalty: 0 },
            },
            {
                name: "平衡",
                hint: "默认设置，日常对话",
                values: { temperature: 0.6, top_p: 0.95, top_k: 40, min_p: 0, repeat_penalty: 1.05, presence_penalty: 0, frequency_penalty: 0 },
            },
            {
                name: "创造",
                hint: "高温度、宽采样，适合写作与头脑风暴",
                values: { temperature: 0.9, top_p: 0.98, top_k: 80, min_p: 0.02, repeat_penalty: 1.1, presence_penalty: 0.3, frequency_penalty: 0.2 },
            },
        ];
        const presetRow = el("div", { className: "row" });
        const presetNote = el("span", { className: "muted", text: "" });
        const fieldsByName: Record<string, InputField> = {
            temperature,
            top_p: topP,
            top_k: topK,
            min_p: minP,
            repeat_penalty: repeatPenalty,
            presence_penalty: presence,
            frequency_penalty: frequency,
        };
        for (const preset of PRESETS) {
            const buttonNode = button({ label: preset.name, variant: "secondary" });
            buttonNode.addEventListener("click", () => {
                for (const [key, value] of Object.entries(preset.values)) {
                    const field = fieldsByName[key];
                    if (field)
                        field.control.value = String(value);
                }
                presetNote.textContent = `${preset.name}：${preset.hint}`;
            });
            buttonNode.setAttribute("title", preset.hint);
            presetRow.appendChild(buttonNode);
        }
        const resetButton = button({ label: "恢复默认", variant: "ghost" });
        resetButton.addEventListener("click", () => {
            temperature.control.value = "0.6";
            topP.control.value = "0.95";
            topK.control.value = "40";
            minP.control.value = "0";
            repeatPenalty.control.value = "1.05";
            repeatLastN.control.value = "64";
            maxTokens.control.value = "4096";
            seed.control.value = "-1";
            presence.control.value = "0";
            frequency.control.value = "0";
            stopWords.splice(0, stopWords.length);
            paintStops();
            presetNote.textContent = "已恢复默认数值，保存后生效";
        });
        presetRow.append(presetNote, resetButton);
        const pair = (a: HTMLElement, b: HTMLElement): HTMLElement =>
            el("div", { className: "grid grid-2" }, a, b);
        const triple = (a: HTMLElement, b: HTMLElement, c: HTMLElement): HTMLElement =>
            el("div", { className: "grid grid-3" }, a, b, c);
        return card({
            title: "生成参数",
            subtitle: "对话与本地模型的采样设置，保存后下一条消息生效。",
            body: el(
                "div",
                { className: "form-grid" },
                el(
                    "div",
                    { className: "settings-subgroup" },
                    el("h4", { className: "settings-subgroup-title", text: "提示词与预设" }),
                    el("label", { className: "field" }, el("span", { className: "field-label", text: "系统提示" }), systemPrompt),
                    el("div", { className: "field" }, el("span", { className: "field-label", text: "采样预设" }), presetRow),
                ),
                el(
                    "div",
                    { className: "settings-subgroup" },
                    el("h4", { className: "settings-subgroup-title", text: "采样参数" }),
                    pair(temperature, topP),
                    triple(topK, minP, repeatPenalty),
                    triple(repeatLastN, presence, frequency),
                ),
                el(
                    "div",
                    { className: "settings-subgroup" },
                    el("h4", { className: "settings-subgroup-title", text: "输出与停止词" }),
                    pair(maxTokens, seed),
                    el("div", { className: "field" }, el("span", { className: "field-label", text: "停止词" }), stopList, el("div", { className: "row" }, stopInput, button({ label: "添加", onClick: addStop }))),
                ),
                el(
                    "div",
                    { className: "settings-subgroup" },
                    el("h4", { className: "settings-subgroup-title", text: "思考模式" }),
                    pair(effort, thinking),
                ),
                el("div", { className: "settings-actions" }, saveButton),
            ),
        });
    })();
    const brandingCard = brandingInfo && can("users.write")
        ? renderBrandingCard(brandingInfo, signal)
        : null;

    const siteCard = (() => {
        if (!can("users.write"))
            return null;
        let registrationOpen = adminConfig?.registration_open ?? false;
        let docsEnabled = adminConfig?.docs_enabled ?? true;
        let testEnabled = adminConfig?.test_enabled ?? true;
        let apiEnabled = adminConfig?.api_enabled ?? true;
        const registrationSwitch = switchControl({
            ariaLabel: "开放注册",
            checked: registrationOpen,
            onChange: (checked) => {
                registrationOpen = checked;
            },
        });
        const docsSwitch = switchControl({
            ariaLabel: "API 文档",
            checked: docsEnabled,
            onChange: (checked) => {
                docsEnabled = checked;
            },
        });
        const testSwitch = switchControl({
            ariaLabel: "测试页",
            checked: testEnabled,
            onChange: (checked) => {
                testEnabled = checked;
            },
        });
        const apiSwitch = switchControl({
            ariaLabel: "推理 API",
            checked: apiEnabled,
            onChange: (checked) => {
                apiEnabled = checked;
            },
        });
        const featureRow = (title: string, hint: string, control: HTMLElement): HTMLElement =>
            el(
                "div",
                {
                    className: "row",
                    style: { justifyContent: "space-between", alignItems: "center", gap: "12px" },
                },
                el(
                    "div",
                    { style: { display: "grid", gap: "2px", minWidth: "0" } },
                    el("span", { className: "switch-label", text: title }),
                    el("span", { className: "field-hint", text: hint }),
                ),
                control,
            );
        const versionNode = el("span", { className: "muted", text: "" });
        if (adminConfig?.gateway_version) {
            versionNode.textContent = `网关版本 ${adminConfig.gateway_version}`;
        }
        const saveButton = button({ label: "保存", variant: "primary" });
        saveButton.addEventListener("click", () => {
            void (async () => {
                saveButton.disabled = true;
                try {
                    const updated = await api<AdminConfig>("/api/ui/config", {
                        method: "PUT",
                        body: {
                            registration_open: registrationOpen,
                            docs_enabled: docsEnabled,
                            test_enabled: testEnabled,
                            api_enabled: apiEnabled,
                        },
                        signal,
                    });
                    if (signal.aborted)
                        return;
                    registrationOpen = updated.registration_open;
                    docsEnabled = updated.docs_enabled;
                    testEnabled = updated.test_enabled;
                    apiEnabled = updated.api_enabled;
                    versionNode.textContent = updated.gateway_version
                        ? `网关版本 ${updated.gateway_version}`
                        : "";
                    toast("站点与功能开关已保存", "success");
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
        const versionBadge = adminConfig?.gateway_version
            ? badge({ text: `v${adminConfig.gateway_version}`, tone: "neutral" })
            : null;
        return card({
            title: "站点与功能开关",
            subtitle: "控制注册入口、文档、测试页与推理 API；保存后立即生效并在重启后保持。",
            actions: versionBadge ?? undefined,
            body: el(
                "div",
                { className: "form-grid" },
                el(
                    "div",
                    { className: "settings-subgroup" },
                    el("h4", { className: "settings-subgroup-title", text: "账号与访问" }),
                    featureRow("开放注册", "允许访客在登录 Modal 中自行注册账号。", registrationSwitch),
                ),
                el(
                    "div",
                    { className: "settings-subgroup" },
                    el("h4", { className: "settings-subgroup-title", text: "功能入口" }),
                    featureRow("API 文档 /docs", "开放 Swagger UI 与 /openapi.json。", docsSwitch),
                    featureRow("测试页 /test", "开放 /test/ 监控测速页、/monitor/ 与 /test/api/* 遥测接口。", testSwitch),
                    featureRow("推理 API /v1", "开放 OpenAI 兼容接口 /v1/*（关闭不影响网页对话与后台管理）。", apiSwitch),
                ),
                el(
                    "div",
                    { className: "row settings-card-footer", style: { justifyContent: "space-between", alignItems: "center" } },
                    versionNode,
                    saveButton,
                ),
            ),
        });
    })();

    const sections: SettingsSection[] = [];
    const chatCards: HTMLElement[] = [];
    if (can("settings.write")) {
        chatCards.push(generationCard);
    }
    if (providerCards.length === 1) {
        chatCards.push(providerCards[0]!);
    }
    else if (providerCards.length > 1) {
        chatCards.push(el("div", { className: "grid grid-2 settings-provider-grid" }, ...providerCards));
    }
    if (chatCards.length) {
        sections.push({
            id: "chat",
            label: "对话与生成",
            description: "默认对话引擎、上游端点与生成参数；保存后下一条消息生效。",
            icon: "sliders",
            cards: chatCards,
        });
    }

    const appearanceCards: HTMLElement[] = [appearanceCard];
    if (brandingCard) {
        appearanceCards.push(brandingCard);
    }
    sections.push({
        id: "appearance",
        label: "外观与品牌",
        description: "控制台主题，以及品牌标题、Logo 与浏览器图标。",
        icon: "monitor",
        cards: appearanceCards,
    });

    sections.push({
        id: "account",
        label: "账号与安全",
        description: "当前登录身份、修改密码与退出登录。",
        icon: "user",
        cards: [
            el(
                "div",
                { className: "grid grid-2 settings-account-grid" },
                accountCard,
                passwordCard,
            ),
        ],
    });

    if (siteCard) {
        sections.push({
            id: "site",
            label: "站点与功能",
            description: "管理注册入口、API 文档、测试页与推理 API 开关。",
            icon: "shield",
            cards: [siteCard],
        });
    }

    const layout = el("div", { className: "settings-layout" });
    const nav = el("div", {
        className: "settings-nav",
        attrs: { role: "tablist", "aria-label": "设置分类" },
    });
    const panel = el("div", {
        className: "settings-panel",
        attrs: { role: "tabpanel", id: "settings-panel" },
    });
    layout.append(nav, panel);
    root.appendChild(layout);

    const buttons = new Map<string, HTMLButtonElement>();
    let activeId = "";

    function requestedSectionId(): string {
        const hash = window.location.hash;
        const queryIndex = hash.indexOf("?");
        if (queryIndex < 0)
            return "";
        return new URLSearchParams(hash.slice(queryIndex + 1)).get("section") ?? "";
    }

    function selectSection(id: string, updateUrl: boolean): void {
        const section = sections.find((item) => item.id === id) ?? sections[0];
        if (!section)
            return;
        activeId = section.id;
        buttons.forEach((buttonNode, sectionId) => {
            const selected = sectionId === activeId;
            buttonNode.setAttribute("aria-selected", selected ? "true" : "false");
            buttonNode.tabIndex = selected ? 0 : -1;
            buttonNode.classList.toggle("is-active", selected);
        });
        panel.setAttribute("aria-labelledby", `settings-tab-${section.id}`);
        panel.replaceChildren(
            el(
                "header",
                { className: "settings-section-head" },
                el("span", { className: "settings-section-icon", attrs: { "aria-hidden": "true" } }, icon(section.icon, { size: 18 })),
                el(
                    "div",
                    { className: "settings-section-copy" },
                    el("h2", { className: "settings-section-title", text: section.label }),
                    el("p", { className: "settings-section-desc", text: section.description }),
                ),
            ),
            el("div", { className: "settings-section-cards" }, ...section.cards),
        );
        if (updateUrl) {
            history.replaceState(null, "", `#/settings?section=${encodeURIComponent(section.id)}`);
        }
    }

    sections.forEach((section) => {
        const tab = el("button", {
            className: "settings-nav-btn",
            attrs: {
                type: "button",
                role: "tab",
                id: `settings-tab-${section.id}`,
                "aria-controls": "settings-panel",
                "aria-selected": "false",
                tabindex: "-1",
            },
        });
        tab.append(icon(section.icon, { size: 17 }), el("span", { text: section.label }));
        tab.addEventListener("click", () => selectSection(section.id, true));
        tab.addEventListener("keydown", (event: KeyboardEvent) => {
            const index = sections.findIndex((item) => item.id === activeId);
            let nextIndex = -1;
            if (event.key === "ArrowDown" || event.key === "ArrowRight")
                nextIndex = (index + 1) % sections.length;
            else if (event.key === "ArrowUp" || event.key === "ArrowLeft")
                nextIndex = (index - 1 + sections.length) % sections.length;
            else if (event.key === "Home")
                nextIndex = 0;
            else if (event.key === "End")
                nextIndex = sections.length - 1;
            else
                return;
            event.preventDefault();
            const next = sections[nextIndex];
            if (!next)
                return;
            selectSection(next.id, true);
            buttons.get(next.id)?.focus();
        });
        buttons.set(section.id, tab);
        nav.appendChild(tab);
    });

    const requested = requestedSectionId();
    const initialSection = sections.find((item) => item.id === requested)?.id ?? sections[0]?.id ?? "";
    if (initialSection) {
        selectSection(initialSection, false);
    }

    return root;
}

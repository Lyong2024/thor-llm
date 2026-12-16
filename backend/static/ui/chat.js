import { ApiError, api } from "./core/api.js";
import { initBranding } from "./core/brand.js";
import { el, icon } from "./core/dom.js";
import { registerServiceWorker } from "./core/pwa.js";
import { effectiveTheme, initTheme } from "./core/theme.js";
import { SETTINGS_EVENT, applyCustomCss, loadSettings, normalizeSettings, saveSettings, } from "./core/settings.js";
import { openAuthDialog } from "./components/auth-dialog.js";
import { autoGrow, clearComposerInputs, createComposer, fillComposer, flashNotice, updateBusyUi, withAttachments, } from "./components/chat/composer.js";
import { createTranscript, patchStreamingAssistant, } from "./components/chat/message-view.js";
import { modelLabel, openModelDialog } from "./components/chat/model-dialog.js";
import { conversationIdFromPath, syncConversationUrl } from "./components/chat/conversation-routing.js";
import { closeConversationMenus, createSidebar, refreshList, } from "./components/chat/sidebar.js";
import { normalizeSearchResults } from "./components/chat/web-search-block.js";
const PRODUCT = "Thor LLM";
const state = {
    me: null,
    config: { site_name: PRODUCT, registration_open: false },
    setupNeeded: false,
    conversations: [],
    currentId: null,
    busy: false,
    model: null,
    messages: [],
    openReasoning: new Set(),
    search: "",
    searchResults: null,
    searching: false,
    searchError: null,
    variant: new Map(),
    attachments: [],
    settings: normalizeSettings(null),
    searchReady: false,
    draft: "",
    sidebarCollapsed: false,
    drawerOpen: false,
};
const root = document.getElementById("chat-root");
let localKeySeq = 0;
function nextLocalKey() {
    localKeySeq += 1;
    return `${Date.now().toString(36)}-${localKeySeq}`;
}
const SIDEBAR_KEY = "thor.sidebarCollapsed";
function readSidebarCollapsed() {
    try {
        return window.localStorage.getItem(SIDEBAR_KEY) === "1";
    }
    catch {
        return false;
    }
}
function persistSidebarCollapsed(collapsed) {
    try {
        window.localStorage.setItem(SIDEBAR_KEY, collapsed ? "1" : "0");
    }
    catch {
        /* storage unavailable */
    }
}
function setSidebarCollapsed(collapsed) {
    state.sidebarCollapsed = collapsed;
    persistSidebarCollapsed(collapsed);
    const shell = root.querySelector(".chat");
    if (!shell)
        return;
    shell.classList.toggle("sidebar-collapsed", collapsed);
    const drawer = shell.querySelector(".chat-drawer-btn");
    if (drawer) {
        drawer.setAttribute("aria-expanded", collapsed ? "false" : "true");
        drawer.setAttribute("title", collapsed ? "展开侧边栏" : "侧边栏");
    }
}
function goHome() {
    if (state.busy) {
        flashNotice("请等待当前回复完成后再返回首页");
        return;
    }
    resetSearch();
    state.currentId = null;
    state.messages = [];
    resetConversationViewState();
    syncConversationUrl(null);
    state.drawerOpen = false;
    render();
}
let authOpen = false;
let pendingNotice = null;
function noticeAfterRender(message) {
    pendingNotice = message;
}
function flushPendingNotice() {
    const message = pendingNotice;
    if (!message)
        return;
    pendingNotice = null;
    requestAnimationFrame(() => flashNotice(message));
}
function siteName() {
    return (state.config.site_name || PRODUCT).trim() || PRODUCT;
}
function isGuest() {
    return state.me === null;
}
function openLogin() {
    authOpen = true;
    openAuthDialog({
        mode: state.setupNeeded ? "setup" : "login",
        siteName: siteName(),
        registrationOpen: Boolean(state.config.registration_open),
        onSuccess: () => {
            void handleAuthSuccess();
        },
        onClose: () => {
            authOpen = false;
        },
    });
}
function currentConversation() {
    return state.conversations.find((item) => item.id === state.currentId) ?? null;
}
function conversationHash(conv) {
    return conv?.hash_id ?? null;
}
function conversationFromRef(ref) {
    const needle = ref.toLowerCase();
    return (state.conversations.find((item) => (item.hash_id ?? "").toLowerCase() === needle) ??
        state.conversations.find((item) => String(item.id) === ref) ??
        null);
}
const sidebarContext = {
    state,
    root,
    siteName,
    isGuest,
    openLogin,
    loadMessages,
    loadConversations,
    newConversation,
    selectConversation,
    deleteConversation,
    goHome,
    collapseSidebar: () => setSidebarCollapsed(true),
    expandSidebar: () => setSidebarCollapsed(false),
    setSearch,
    render,
};
const composerContext = {
    state,
    siteName,
    isGuest,
    isAuthOpen: () => authOpen,
    openLogin,
    toggleSetting,
    send,
};
const messageViewContext = {
    state,
    isGuest,
    openLogin,
    fillComposer: (text) => fillComposer(state, text),
    renderThreadOnly,
    branchFrom,
    regenerate,
};
/* ------------------------------------------------------------------ */
/* theme sync (DSH alias tokens switch on body[data-ds-dark-theme])    */
/* ------------------------------------------------------------------ */
function syncDsDark() {
    document.body.toggleAttribute("data-ds-dark-theme", effectiveTheme() === "dark");
}
let themeObserver = null;
function initThemeSync() {
    syncDsDark();
    if (!themeObserver) {
        themeObserver = new MutationObserver(syncDsDark);
        themeObserver.observe(document.documentElement, {
            attributes: true,
            attributeFilter: ["data-theme"],
        });
    }
    if (typeof window.matchMedia === "function") {
        const media = window.matchMedia("(prefers-color-scheme: dark)");
        media.addEventListener("change", syncDsDark);
    }
}
/* ------------------------------------------------------------------ */
/* settings events                                                     */
/* ------------------------------------------------------------------ */
function onSettingsEvent(event) {
    const detail = event.detail;
    if (!detail)
        return;
    state.settings = normalizeSettings(detail);
    render();
}
async function toggleSetting(key) {
    if (isGuest()) {
        openLogin();
        return;
    }
    if (key === "search_enabled" && !state.settings.search_enabled && !state.searchReady) {
        flashNotice("请先在「网络搜索」中配置并启用至少一个有效的搜索源");
        return;
    }
    const previous = state.settings[key];
    const next = !previous;
    state.settings = { ...state.settings, [key]: next };
    paintSettingToggles();
    try {
        const saved = await saveSettings({ [key]: next });
        state.settings = normalizeSettings(saved);
        paintSettingToggles();
    }
    catch (error) {
        state.settings = { ...state.settings, [key]: previous };
        paintSettingToggles();
        flashNotice(error instanceof Error ? error.message : "设置保存失败");
    }
}
function paintSettingToggles() {
    const searchReady = isGuest() || state.searchReady;
    document.querySelectorAll(".tool-toggle[data-toggle]").forEach((btn) => {
        const key = btn.dataset["toggle"];
        if (key !== "thinking" && key !== "search_enabled")
            return;
        const active = Boolean(state.settings[key]);
        btn.classList.toggle("active", active);
        btn.setAttribute("aria-pressed", active ? "true" : "false");
        if (key === "search_enabled") {
            btn.classList.toggle("is-disabled", !searchReady);
            btn.disabled = !searchReady;
            btn.title = searchReady ? "联网搜索" : "请先在「网络搜索」中配置并启用至少一个有效的搜索源";
        }
    });
}
/* ------------------------------------------------------------------ */
/* main                                                                */
/* ------------------------------------------------------------------ */
function mainPanel() {
    const main = el("main", { className: "chat-main" });
    const top = el("header", { className: "chat-top" });
    const drawer = el("button", {
        className: "chat-drawer-btn",
        attrs: {
            type: "button",
            "aria-label": "打开或收起侧边栏",
            "aria-controls": "chat-sidebar",
            "aria-expanded": state.sidebarCollapsed ? "false" : "true",
            title: state.sidebarCollapsed ? "展开侧边栏" : "侧边栏",
        },
    });
    drawer.appendChild(icon("sidebar", { size: 18 }));
    drawer.addEventListener("click", () => {
        if (window.innerWidth > 900) {
            setSidebarCollapsed(!state.sidebarCollapsed);
            return;
        }
        state.drawerOpen = !state.drawerOpen;
        root.querySelector(".chat")?.classList.toggle("drawer-open", state.drawerOpen);
    });
    const name = el("div", {
        className: "name",
        text: currentConversation()?.title || (isGuest() ? siteName() : "新对话"),
    });
    top.append(drawer, name, el("div", { className: "spacer" }));
    if (!isGuest() && state.model) {
        const pill = el("button", {
            className: "model-pill",
            attrs: { type: "button", title: "模型信息", "aria-label": "模型信息" },
        });
        pill.append(el("span", { className: `dot${state.model.up ? "" : " off"}` }), el("span", { text: modelLabel(state) }));
        pill.addEventListener("click", () => openModelDialog(state));
        top.appendChild(pill);
    }
    if (!isGuest()) {
        const exportButton = el("button", {
            className: "chat-export",
            attrs: { type: "button", title: "导出当前对话", "aria-label": "导出当前对话" },
        });
        exportButton.appendChild(icon("download", { size: 17 }));
        exportButton.addEventListener("click", () => void exportConversation());
        top.appendChild(exportButton);
    }
    const scroll = el("div", { className: "chat-scroll" });
    const thread = el("div", {
        className: `chat-thread${state.settings.full_height_code_blocks ? " full-height-code" : ""}`,
    });
    scroll.appendChild(thread);
    main.append(top, scroll);
    main.appendChild(createComposer(composerContext));
    return main;
}
async function exportConversation() {
    const convId = state.currentId;
    if (!convId) {
        window.alert("先选择一个对话");
        return;
    }
    try {
        const data = await api(`/api/ui/conversations/${convId}`);
        const payload = {
            title: data.title,
            exported_at: new Date().toISOString(),
            messages: (data.messages ?? []).map((msg) => ({ role: msg.role, content: msg.content })),
        };
        const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = `${(data.title || PRODUCT).replace(/[\\/:*?"<>|]/g, "_")}.json`;
        link.style.display = "none";
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 2000);
    }
    catch (error) {
        window.alert(error instanceof Error ? error.message : "导出失败");
    }
}
/* ------------------------------------------------------------------ */
/* data + streaming                                                    */
/* ------------------------------------------------------------------ */
async function loadMe() {
    try {
        return await api("/api/ui/me");
    }
    catch (error) {
        if (error instanceof ApiError && error.status === 401)
            return null;
        throw error;
    }
}
async function loadConfig() {
    try {
        const config = await api("/api/ui/config/public");
        return {
            site_name: (config?.site_name || PRODUCT).trim(),
            registration_open: Boolean(config?.registration_open),
        };
    }
    catch {
        return { site_name: PRODUCT, registration_open: false };
    }
}
async function loadSetup() {
    try {
        const data = await api("/api/ui/setup");
        return Boolean(data?.needed);
    }
    catch {
        return false;
    }
}
let searchTimer;
let searchSeq = 0;
async function runConversationSearch(needle) {
    const seq = ++searchSeq;
    state.searching = true;
    state.searchError = null;
    refreshList(sidebarContext);
    try {
        const results = await api(`/api/ui/conversations?q=${encodeURIComponent(needle)}`);
        if (seq !== searchSeq || state.search.trim() !== needle)
            return;
        state.searchResults = results;
    }
    catch (error) {
        if (seq !== searchSeq || state.search.trim() !== needle)
            return;
        state.searchResults = [];
        state.searchError = error instanceof Error ? error.message : "搜索失败";
    }
    finally {
        if (seq === searchSeq && state.search.trim() === needle) {
            state.searching = false;
            refreshList(sidebarContext);
        }
    }
}
function resetSearch() {
    window.clearTimeout(searchTimer);
    searchSeq += 1;
    state.search = "";
    state.searchResults = null;
    state.searching = false;
    state.searchError = null;
}
function setSearch(value) {
    state.search = value;
    window.clearTimeout(searchTimer);
    const needle = value.trim();
    const seq = ++searchSeq;
    if (!needle) {
        state.searchResults = null;
        state.searching = false;
        state.searchError = null;
        refreshList(sidebarContext);
        return;
    }
    state.searchResults = null;
    state.searching = true;
    state.searchError = null;
    refreshList(sidebarContext);
    searchTimer = window.setTimeout(() => {
        if (seq !== searchSeq || state.search.trim() !== needle)
            return;
        void runConversationSearch(needle);
    }, 180);
}
async function loadConversations() {
    if (isGuest()) {
        state.conversations = [];
        state.searchResults = null;
        state.searching = false;
        state.searchError = null;
        return;
    }
    state.conversations = await api("/api/ui/conversations");
    const needle = state.search.trim();
    if (needle) {
        await runConversationSearch(needle);
    }
    else {
        state.searchResults = null;
        state.searching = false;
        state.searchError = null;
    }
}
function parseSystemSearch(msg) {
    if (msg.search_json === null || msg.search_json === undefined)
        return null;
    let raw = msg.search_json;
    if (typeof raw === "string") {
        try {
            raw = JSON.parse(raw);
        }
        catch {
            raw = null;
        }
    }
    const legacyMatch = /^Web search \(([^)]+)\):/.exec(msg.content ?? "");
    const legacyProvider = legacyMatch?.[1]?.trim() || undefined;
    if (Array.isArray(raw)) {
        return {
            kind: "web_search",
            ...(legacyProvider ? { provider: legacyProvider } : {}),
            results: normalizeSearchResults(raw),
        };
    }
    if (raw && typeof raw === "object") {
        const record = raw;
        const provider = typeof record.provider === "string" && record.provider.trim()
            ? record.provider
            : legacyProvider;
        const query = typeof record.query === "string" && record.query.trim() ? record.query : undefined;
        const kind = typeof record.kind === "string" && record.kind.trim() ? record.kind : "web_search";
        return {
            kind,
            ...(query ? { query } : {}),
            ...(provider ? { provider } : {}),
            results: normalizeSearchResults(record.results),
            ...(record.truncated === true ? { truncated: true } : {}),
        };
    }
    return {
        kind: "web_search",
        ...(legacyProvider ? { provider: legacyProvider } : {}),
        results: [],
    };
}
async function loadMessages() {
    state.messages = [];
    if (!state.currentId)
        return;
    const data = await api(`/api/ui/conversations/${state.currentId}`);
    const source = data.messages.filter((msg) => msg.role === "user" || msg.role === "assistant" || msg.role === "system");
    const messages = [];
    let pendingSearch = null;
    for (const msg of source) {
        if (msg.role === "system") {
            const search = parseSystemSearch(msg);
            if (search) {
                pendingSearch = search;
                continue;
            }
            messages.push(msg);
            continue;
        }
        if (msg.role === "assistant") {
            const next = { ...msg };
            if (pendingSearch) {
                next.search = pendingSearch;
                pendingSearch = null;
            }
            if (msg.search_json && typeof msg.search_json === "object" && !Array.isArray(msg.search_json)) {
                const stored = msg.search_json;
                const reasoning = typeof stored.reasoning_content === "string" ? stored.reasoning_content : undefined;
                const timings = stored.timings && typeof stored.timings === "object"
                    ? stored.timings
                    : undefined;
                if (reasoning)
                    next.reasoning = reasoning;
                if (timings)
                    next.timings = timings;
            }
            messages.push(next);
            continue;
        }
        messages.push(msg);
    }
    state.messages = messages;
}
async function loadModel() {
    if (isGuest()) {
        state.model = null;
        return;
    }
    try {
        state.model = await api("/api/ui/model");
    }
    catch {
        state.model = null;
    }
}
async function loadSearchStatus() {
    if (isGuest()) {
        state.searchReady = false;
        return;
    }
    try {
        const status = await api("/api/ui/search");
        state.searchReady = Number(status?.valid_count ?? 0) > 0;
    }
    catch {
        state.searchReady = false;
    }
}
function resetConversationViewState() {
    state.variant.clear();
    state.openReasoning.clear();
    state.attachments = [];
    state.draft = "";
}
async function createConversationRecord(title) {
    const created = await api("/api/ui/conversations", {
        method: "POST",
        body: { title },
    });
    state.conversations = [created, ...state.conversations.filter((item) => item.id !== created.id)];
    return created;
}
async function newConversation() {
    if (isGuest()) {
        openLogin();
        return;
    }
    if (state.busy) {
        flashNotice("请等待当前回复完成后再新建对话");
        return;
    }
    resetSearch();
    state.drawerOpen = false;
    const current = currentConversation();
    if (state.currentId !== null && current && state.messages.length === 0) {
        syncConversationUrl(current.hash_id, { replace: true });
        render();
        return;
    }
    try {
        const created = await createConversationRecord("新对话");
        state.currentId = created.id;
        state.messages = [];
        resetConversationViewState();
        syncConversationUrl(created.hash_id);
        render();
    }
    catch (error) {
        flashNotice(error instanceof Error ? error.message : "新建对话失败");
    }
}
async function selectConversation(id, options = {}) {
    if (isGuest())
        return;
    const conv = state.conversations.find((item) => item.id === id) ?? null;
    const hashId = conv?.hash_id ?? null;
    if (state.busy) {
        flashNotice("请等待当前回复完成后再切换对话");
        const currentHash = conversationHash(currentConversation()) ?? hashId;
        if (currentHash)
            syncConversationUrl(currentHash, { replace: true });
        return;
    }
    if (state.currentId === id && state.messages.length > 0) {
        if (!options.fromHistory && hashId)
            syncConversationUrl(hashId, { replace: true });
        return;
    }
    state.currentId = id;
    resetConversationViewState();
    state.drawerOpen = false;
    if (!options.fromHistory && hashId)
        syncConversationUrl(hashId);
    try {
        await loadMessages();
    }
    catch (error) {
        state.messages = [];
        if (error instanceof ApiError && (error.status === 404 || error.status === 403)) {
            state.currentId = null;
            syncConversationUrl(null, { replace: true });
            noticeAfterRender("对话不存在或无权访问");
        }
        else {
            noticeAfterRender(error instanceof Error ? error.message : "加载对话失败");
        }
    }
    render();
}
async function deleteConversation(convId) {
    await api(`/api/ui/conversations/${convId}`, { method: "DELETE" });
    if (state.currentId === convId) {
        state.currentId = null;
        state.messages = [];
        resetConversationViewState();
        syncConversationUrl(null, { replace: true });
    }
    await loadConversations();
    render();
}
async function restoreConversationFromLocation() {
    const wanted = conversationIdFromPath();
    if (wanted === null) {
        state.currentId = null;
        state.messages = [];
        return;
    }
    const match = conversationFromRef(wanted);
    if (!match) {
        state.currentId = null;
        state.messages = [];
        syncConversationUrl(null, { replace: true });
        noticeAfterRender("对话不存在或无权访问");
        return;
    }
    state.currentId = match.id;
    syncConversationUrl(match.hash_id, { replace: true });
    try {
        await loadMessages();
    }
    catch (error) {
        state.currentId = null;
        state.messages = [];
        syncConversationUrl(null, { replace: true });
        noticeAfterRender(error instanceof Error ? error.message : "加载对话失败");
    }
}
async function ensureConversation(first) {
    if (state.currentId)
        return state.currentId;
    const created = await createConversationRecord(first.slice(0, 40) || "新对话");
    state.currentId = created.id;
    syncConversationUrl(created.hash_id);
    return created.id;
}
function parseSse(buffer) {
    const events = [];
    let rest = buffer;
    let index = rest.indexOf("\n\n");
    while (index >= 0) {
        const block = rest.slice(0, index);
        rest = rest.slice(index + 2);
        let name = "message";
        const data = [];
        for (const line of block.split("\n")) {
            if (line.startsWith("event:"))
                name = line.slice(6).trim();
            else if (line.startsWith("data:"))
                data.push(line.slice(5).trimStart());
        }
        if (data.length)
            events.push({ event: name, data: data.join("\n") });
        index = rest.indexOf("\n\n");
    }
    return { events, rest };
}
function decode(raw) {
    try {
        return JSON.parse(raw);
    }
    catch {
        return raw;
    }
}
async function streamAnswer(convId, text) {
    const response = await fetch(`/api/ui/conversations/${convId}/messages`, {
        method: "POST",
        credentials: "same-origin",
        headers: { "content-type": "application/json", accept: "text/event-stream" },
        body: JSON.stringify({ content: text }),
    });
    if (!response.ok || !response.body) {
        let detail = `请求失败（${response.status}）`;
        try {
            const payload = (await response.json());
            if (typeof payload.detail === "string")
                detail = payload.detail;
        }
        catch {
            /* keep default */
        }
        state.messages.push({ role: "error", content: detail });
        renderThreadOnly();
        return;
    }
    const assistant = {
        role: "assistant",
        localKey: nextLocalKey(),
        content: "",
        reasoning: "",
        pending: true,
    };
    state.messages.push(assistant);
    renderThreadOnly();
    await consumeStream(response, assistant);
}
function lastUserText() {
    for (let index = state.messages.length - 1; index >= 0; index -= 1) {
        const msg = state.messages[index];
        if (msg?.role === "user") {
            const text = msg.content.trim();
            if (text)
                return text;
        }
    }
    return undefined;
}
async function consumeStream(response, assistant) {
    if (!response.body)
        return;
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let streaming = true;
    while (streaming) {
        const chunk = await reader.read();
        if (chunk.done)
            break;
        buffer += decoder.decode(chunk.value, { stream: true });
        const parsed = parseSse(buffer);
        buffer = parsed.rest;
        for (const event of parsed.events) {
            if (event.event === "delta") {
                const piece = decode(event.data);
                if (piece && typeof piece.reasoning_content === "string") {
                    assistant.reasoning = (assistant.reasoning ?? "") + piece.reasoning_content;
                }
                if (piece && typeof piece.content === "string")
                    assistant.content += piece.content;
                if (patchStreamingAssistant(assistant))
                    scrollThreadBottom();
                else
                    renderThreadOnly();
            }
            else if (event.event === "stats") {
                const payload = decode(event.data);
                if (payload && typeof payload.tokens === "number") {
                    assistant.liveStats = {
                        tokens: payload.tokens,
                        tok_s: Number(payload.tok_s ?? 0),
                        elapsed_ms: Number(payload.elapsed_ms ?? 0),
                        phase: typeof payload.phase === "string" ? payload.phase : undefined,
                    };
                    if (patchStreamingAssistant(assistant))
                        scrollThreadBottom();
                }
            }
            else if (event.event === "search") {
                const payload = decode(event.data);
                if (payload && typeof payload === "object") {
                    const provider = typeof payload.provider === "string" && payload.provider.trim()
                        ? payload.provider
                        : undefined;
                    const query = typeof payload.query === "string" && payload.query.trim()
                        ? payload.query
                        : lastUserText();
                    assistant.search = {
                        kind: "web_search",
                        ...(provider ? { provider } : {}),
                        ...(query ? { query } : {}),
                        results: normalizeSearchResults(payload.results),
                        ...(payload.truncated === true ? { truncated: true } : {}),
                    };
                    renderThreadOnly();
                }
            }
            else if (event.event === "reset") {
                assistant.content = "";
                assistant.reasoning = "";
                assistant.liveStats = undefined;
                assistant.pending = true;
                renderThreadOnly();
            }
            else if (event.event === "error") {
                const payload = decode(event.data);
                if (payload?.scope === "search") {
                    const notice = {
                        role: "notice",
                        content: "联网搜索不可用",
                    };
                    const idx = state.messages.indexOf(assistant);
                    if (idx >= 0)
                        state.messages.splice(idx, 0, notice);
                    else
                        state.messages.push(notice);
                }
                else {
                    state.messages.push({ role: "error", content: payload?.message ?? "生成失败" });
                }
                renderThreadOnly();
            }
            else if (event.event === "done") {
                const payload = decode(event.data);
                if (payload && typeof payload.id === "number")
                    assistant.id = payload.id;
                if (payload && typeof payload.user_message_id === "number") {
                    for (let i = state.messages.length - 1; i >= 0; i -= 1) {
                        const msg = state.messages[i];
                        if (msg?.role === "user") {
                            msg.id = payload.user_message_id;
                            break;
                        }
                    }
                }
                if (payload && typeof payload.content === "string" && payload.content) {
                    assistant.content = payload.content;
                }
                if (payload && typeof payload.reasoning_content === "string" && payload.reasoning_content) {
                    assistant.reasoning = payload.reasoning_content;
                }
                if (payload && payload.timings)
                    assistant.timings = payload.timings;
                assistant.liveStats = undefined;
                assistant.pending = false;
                streaming = false;
            }
        }
    }
    assistant.pending = false;
    renderThreadOnly();
}
async function regenerate() {
    const convId = state.currentId;
    if (!convId || state.busy)
        return;
    state.busy = true;
    updateBusyUi(state);
    const assistant = {
        role: "assistant",
        localKey: nextLocalKey(),
        content: "",
        reasoning: "",
        pending: true,
    };
    state.messages.push(assistant);
    renderThreadOnly();
    try {
        const response = await fetch(`/api/ui/conversations/${convId}/regenerate`, {
            method: "POST",
            credentials: "same-origin",
            headers: { accept: "text/event-stream" },
        });
        if (!response.ok) {
            let detail = `重新生成失败（${response.status}）`;
            try {
                const payload = (await response.json());
                if (typeof payload.detail === "string")
                    detail = payload.detail;
            }
            catch {
                /* keep default */
            }
            assistant.pending = false;
            assistant.role = "error";
            assistant.content = detail;
            renderThreadOnly();
            return;
        }
        await consumeStream(response, assistant);
        await loadConversations();
        refreshList(sidebarContext);
    }
    catch (error) {
        assistant.pending = false;
        assistant.role = "error";
        assistant.content = error instanceof Error ? error.message : "重新生成失败";
        renderThreadOnly();
    }
    finally {
        state.busy = false;
        updateBusyUi(state);
    }
}
async function branchFrom(msg, content) {
    if (!state.currentId || !msg.id)
        return;
    try {
        const created = await api(`/api/ui/conversations/${state.currentId}/branch`, {
            method: "POST",
            body: { message_id: msg.id, content },
        });
        state.currentId = created.id;
        state.variant.clear();
        state.openReasoning.clear();
        syncConversationUrl(created.hash_id);
        await loadConversations();
        await loadMessages();
        render();
        await regenerate();
    }
    catch (error) {
        window.alert(error instanceof Error ? error.message : "分支失败");
    }
}
async function send(raw) {
    if (state.busy)
        return;
    if (isGuest()) {
        openLogin();
        return;
    }
    const typed = raw.trim();
    if (!typed && state.attachments.length === 0)
        return;
    const text = withAttachments(state, typed);
    state.draft = "";
    clearComposerInputs();
    state.busy = true;
    updateBusyUi(state);
    state.messages.push({ role: "user", localKey: nextLocalKey(), content: text });
    renderThreadOnly();
    try {
        const convId = await ensureConversation(typed || "附件对话");
        await streamAnswer(convId, text);
        await loadConversations();
        refreshList(sidebarContext);
    }
    catch (error) {
        const message = error instanceof Error ? error.message : "发送失败";
        state.messages.push({ role: "error", content: message });
        renderThreadOnly();
    }
    finally {
        state.busy = false;
        updateBusyUi(state);
    }
}
/* ------------------------------------------------------------------ */
/* render                                                              */
/* ------------------------------------------------------------------ */
let renderQueued = false;
function scrollThreadBottom() {
    if (state.settings.disable_auto_scroll)
        return;
    const scroll = document.querySelector(".chat-scroll");
    if (scroll instanceof HTMLElement)
        scroll.scrollTop = scroll.scrollHeight;
}
function renderThreadOnly() {
    if (renderQueued)
        return;
    renderQueued = true;
    requestAnimationFrame(() => {
        renderQueued = false;
        const scroll = document.querySelector(".chat-scroll");
        const thread = scroll?.querySelector(".chat-thread");
        if (!thread) {
            render();
            return;
        }
        thread.replaceChildren(createTranscript(messageViewContext));
        scrollThreadBottom();
    });
}
function render() {
    document.title = siteName();
    closeConversationMenus();
    const classes = ["chat"];
    if (state.sidebarCollapsed)
        classes.push("sidebar-collapsed");
    if (state.drawerOpen)
        classes.push("drawer-open");
    const shell = el("div", { className: classes.join(" ") });
    const backdrop = el("div", { className: "chat-drawer-backdrop" });
    backdrop.addEventListener("click", () => {
        state.drawerOpen = false;
        shell.classList.remove("drawer-open");
    });
    shell.append(backdrop, createSidebar(sidebarContext), mainPanel());
    root.replaceChildren(shell);
    const thread = shell.querySelector(".chat-thread");
    if (thread)
        thread.replaceChildren(createTranscript(messageViewContext));
    const scroll = shell.querySelector(".chat-scroll");
    if (scroll && !state.settings.disable_auto_scroll)
        scroll.scrollTop = scroll.scrollHeight;
    const area = shell.querySelector(".composer textarea");
    if (area)
        autoGrow(area);
    flushPendingNotice();
}
async function handleAuthSuccess() {
    state.setupNeeded = false;
    try {
        state.me = await loadMe();
    }
    catch {
        state.me = null;
    }
    if (state.me) {
        state.settings = await loadSettings();
        applyCustomCss(state.settings);
        await loadSearchStatus();
        try {
            await loadConversations();
        }
        catch {
            state.conversations = [];
        }
        await restoreConversationFromLocation();
        await loadModel();
    }
    render();
}
async function boot() {
    initTheme();
    initThemeSync();
    state.sidebarCollapsed = readSidebarCollapsed();
    registerServiceWorker();
    await initBranding();
    window.addEventListener(SETTINGS_EVENT, onSettingsEvent);
    window.addEventListener("thor:search-changed", () => {
        void (async () => {
            await loadSearchStatus();
            state.settings = await loadSettings();
            paintSettingToggles();
        })();
    });
    document.addEventListener("click", () => {
        document.querySelectorAll(".chat-menu.open").forEach((node) => {
            node.classList.remove("open");
            node.closest(".chat-user")?.querySelector(".chat-user-btn")?.setAttribute("aria-expanded", "false");
        });
        closeConversationMenus();
    });
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape")
            closeConversationMenus();
    });
    document.addEventListener("scroll", closeConversationMenus, true);
    window.addEventListener("resize", closeConversationMenus);
    window.addEventListener("popstate", () => {
        if (isGuest())
            return;
        const wanted = conversationIdFromPath();
        if (wanted !== null) {
            const match = conversationFromRef(wanted);
            if (match) {
                void selectConversation(match.id, { fromHistory: true });
                return;
            }
            if (state.busy) {
                flashNotice("请等待当前回复完成后再切换对话");
                const currentHash = conversationHash(currentConversation());
                if (currentHash)
                    syncConversationUrl(currentHash, { replace: true });
                return;
            }
            state.currentId = null;
            state.messages = [];
            resetConversationViewState();
            state.drawerOpen = false;
            syncConversationUrl(null, { replace: true });
            noticeAfterRender("对话不存在或无权访问");
            render();
            return;
        }
        if (state.busy) {
            flashNotice("请等待当前回复完成后再切换对话");
            const currentHash = conversationHash(currentConversation());
            if (currentHash)
                syncConversationUrl(currentHash, { replace: true });
            return;
        }
        state.currentId = null;
        state.messages = [];
        resetConversationViewState();
        state.drawerOpen = false;
        render();
    });
    state.settings = await loadSettings();
    applyCustomCss(state.settings);
    state.config = await loadConfig();
    state.setupNeeded = await loadSetup();
    state.me = await loadMe();
    if (state.me) {
        await loadSearchStatus();
        await loadConversations();
        await restoreConversationFromLocation();
        await loadModel();
    }
    render();
    if (state.setupNeeded || !state.me) {
        openLogin();
    }
}
void boot();
// exported for tests / debugging
export { parseSse };

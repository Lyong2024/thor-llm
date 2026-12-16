import { api } from "../../core/api.js";
import { brandLogo } from "../../core/brand.js";
import { el, icon } from "../../core/dom.js";
import { applyCustomCss, normalizeSettings } from "../../core/settings.js";
import { confirmDialog } from "../dialog.js";
import { openSettingsModal } from "../settings-modal.js";
import { toast } from "../toast.js";
function initials(name) {
    return name.slice(0, 1).toUpperCase() || "T";
}
function isDesktopRail() {
    return window.innerWidth > 900;
}
function historyCountText(state) {
    const needle = state.search.trim();
    if (!needle)
        return String(state.conversations.length);
    if (state.searching)
        return "搜索中";
    return `${state.searchResults?.length ?? 0} 条`;
}
function focusSidebarSearch() {
    window.requestAnimationFrame(() => {
        const input = document.querySelector(".chat-search");
        if (!input)
            return;
        input.focus();
        input.select();
    });
}
/** Close any open per-conversation action menu (it lives on body to escape overflow clipping). */
export function closeConversationMenus() {
    document.querySelectorAll(".chat-item-menu").forEach((node) => node.remove());
    document
        .querySelectorAll(".chat-item-more[aria-expanded='true']")
        .forEach((node) => node.setAttribute("aria-expanded", "false"));
}
function appendHighlighted(parent, text, needle) {
    const target = needle.toLowerCase();
    if (!target) {
        parent.appendChild(document.createTextNode(text));
        return;
    }
    const lower = text.toLowerCase();
    let cursor = 0;
    while (cursor < text.length) {
        const found = lower.indexOf(target, cursor);
        if (found < 0)
            break;
        if (found > cursor)
            parent.appendChild(document.createTextNode(text.slice(cursor, found)));
        parent.appendChild(el("mark", { className: "chat-hit", text: text.slice(found, found + target.length) }));
        cursor = found + target.length;
    }
    if (cursor < text.length)
        parent.appendChild(document.createTextNode(text.slice(cursor)));
}
function dayStart(date) {
    return new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
}
function conversationBucket(updatedAt) {
    const date = new Date(updatedAt);
    if (Number.isNaN(date.getTime()))
        return "更早";
    const days = Math.floor((dayStart(new Date()) - dayStart(date)) / 86_400_000);
    if (days <= 0)
        return "今天";
    if (days === 1)
        return "昨天";
    if (days <= 7)
        return "7 天内";
    if (days <= 30)
        return "30 天内";
    return "更早";
}
function emptyNode(text, className = "") {
    return el("div", { className: `empty${className ? ` ${className}` : ""}`, text });
}
export function createSidebar(ctx) {
    const { state } = ctx;
    const side = el("aside", { className: "chat-sidebar" });
    const brand = el("div", { className: "chat-brand" });
    const home = el("button", {
        className: "chat-brand-home",
        attrs: {
            type: "button",
            "aria-label": "返回对话首页",
            title: "返回对话首页",
        },
    });
    const mark = el("span", { className: "brand-mark" });
    mark.appendChild(brandLogo({ size: 24 }));
    home.append(mark, el("span", { className: "brand-name", text: ctx.siteName() }));
    home.addEventListener("click", () => {
        closeConversationMenus();
        ctx.goHome();
    });
    const collapse = el("button", {
        className: "chat-collapse",
        attrs: {
            type: "button",
            "aria-label": "收起侧边栏",
            title: "收起侧边栏",
            "aria-expanded": "true",
            "aria-controls": "chat-sidebar",
        },
    });
    collapse.appendChild(icon("sidebar", { size: 17 }));
    collapse.addEventListener("click", () => ctx.collapseSidebar());
    const expand = el("button", {
        className: "chat-expand",
        attrs: {
            type: "button",
            "aria-label": "展开侧边栏",
            title: "展开侧边栏",
            "aria-expanded": "false",
            "aria-controls": "chat-sidebar",
        },
    });
    expand.appendChild(icon("sidebar", { size: 17 }));
    expand.addEventListener("click", () => ctx.expandSidebar());
    brand.append(home, collapse, expand);
    side.id = "chat-sidebar";
    side.appendChild(brand);
    const newBtn = el("button", {
        className: "chat-new",
        attrs: { type: "button", "aria-label": "开启新对话", title: "开启新对话" },
    });
    newBtn.append(icon("plus", { size: 18 }), el("span", { className: "chat-new-label", text: "开启新对话" }));
    newBtn.addEventListener("click", () => {
        closeConversationMenus();
        if (ctx.isGuest()) {
            ctx.openLogin();
            return;
        }
        void ctx.newConversation().catch((error) => {
            toast(error instanceof Error ? error.message : "新建对话失败", "danger");
        });
    });
    side.appendChild(newBtn);
    if (!ctx.isGuest()) {
        const railSearch = el("button", {
            className: "chat-rail-search",
            attrs: { type: "button", "aria-label": "搜索历史对话", title: "搜索历史对话" },
        });
        railSearch.appendChild(icon("search", { size: 18 }));
        railSearch.addEventListener("click", () => {
            ctx.expandSidebar();
            focusSidebarSearch();
        });
        side.appendChild(railSearch);
        const historyHead = el("div", { className: "chat-history-head" });
        historyHead.append(el("span", { className: "chat-history-title", text: "历史对话" }), el("span", {
            className: "chat-history-count",
            text: historyCountText(state),
            attrs: { "aria-live": "polite" },
        }));
        side.appendChild(historyHead);
        const searchBox = el("div", { className: "chat-search-box" });
        const searchIcon = el("span", { className: "chat-search-icon" });
        searchIcon.appendChild(icon("search", { size: 15 }));
        const search = el("input", {
            className: "chat-search",
            attrs: {
                type: "search",
                placeholder: "搜索历史对话",
                "aria-label": "搜索历史对话",
                autocomplete: "off",
                spellcheck: "false",
            },
        });
        search.value = state.search;
        const clear = el("button", {
            className: "chat-search-clear",
            attrs: { type: "button", "aria-label": "清除搜索", title: "清除搜索" },
        });
        clear.appendChild(icon("x", { size: 14 }));
        clear.hidden = !search.value;
        const syncClear = () => {
            clear.hidden = !search.value;
        };
        search.addEventListener("input", () => {
            ctx.setSearch(search.value);
            syncClear();
        });
        search.addEventListener("keydown", (event) => {
            if (event.key === "Escape" && search.value) {
                event.preventDefault();
                search.value = "";
                ctx.setSearch("");
                syncClear();
            }
        });
        clear.addEventListener("click", () => {
            search.value = "";
            ctx.setSearch("");
            syncClear();
            search.focus();
        });
        searchBox.append(searchIcon, search, clear);
        side.appendChild(searchBox);
    }
    const list = el("div", {
        className: "chat-list",
        attrs: { id: "chat-history-list", role: "list", "aria-label": "历史对话" },
    });
    list.replaceChildren(...conversationNodes(ctx));
    side.appendChild(list);
    side.appendChild(userBlock(ctx));
    return side;
}
function visibleConversations(state) {
    if (!state.search.trim())
        return state.conversations;
    return state.searchResults ?? [];
}
function conversationNodes(ctx) {
    const { state } = ctx;
    if (ctx.isGuest()) {
        return [emptyNode("登录后这里会列出你的历史对话。")];
    }
    const needle = state.search.trim();
    if (!needle && state.conversations.length === 0) {
        return [emptyNode("还没有历史对话，点击「开启新对话」开始。")];
    }
    if (needle && state.searching && state.searchResults === null) {
        return [emptyNode("正在搜索历史对话…", "chat-empty-searching")];
    }
    if (needle && state.searchError) {
        return [emptyNode(`搜索失败：${state.searchError}`)];
    }
    const visible = visibleConversations(state);
    if (visible.length === 0) {
        const clipped = needle.length > 32 ? `${needle.slice(0, 32)}…` : needle;
        return [emptyNode(needle ? `没有找到与“${clipped}”相关的历史对话。` : "还没有历史对话。")];
    }
    if (needle) {
        return visible.map((conv) => conversationRow(ctx, conv, needle));
    }
    const nodes = [];
    let bucket = "";
    for (const conv of visible) {
        const nextBucket = conversationBucket(conv.updated_at);
        if (nextBucket !== bucket) {
            bucket = nextBucket;
            nodes.push(el("div", { className: "chat-group-label", text: bucket }));
        }
        nodes.push(conversationRow(ctx, conv, ""));
    }
    return nodes;
}
function conversationRow(ctx, conv, needle) {
    const { state } = ctx;
    const row = el("div", {
        className: `chat-item${conv.id === state.currentId ? " on" : ""}`,
        attrs: { "data-conversation-id": String(conv.id), role: "listitem" },
    });
    const title = el("button", {
        className: "title",
        attrs: { type: "button", title: conv.title || "新对话" },
    });
    const titleText = el("span", { className: "chat-item-title-text" });
    appendHighlighted(titleText, conv.title || "新对话", needle);
    title.appendChild(titleText);
    const snippetText = needle ? (conv.match_snippet || "").replace(/\s+/g, " ").trim() : "";
    if (snippetText && !(conv.title || "").toLowerCase().includes(needle.toLowerCase())) {
        const snippet = el("span", { className: "chat-item-snippet" });
        appendHighlighted(snippet, snippetText, needle);
        title.appendChild(snippet);
    }
    title.addEventListener("click", () => {
        closeConversationMenus();
        void ctx.selectConversation(conv.id).catch((error) => {
            toast(error instanceof Error ? error.message : "加载对话失败", "danger");
        });
    });
    const more = el("button", {
        className: "chat-item-more",
        attrs: {
            type: "button",
            "aria-label": "对话操作",
            title: "对话操作",
            "aria-haspopup": "menu",
            "aria-expanded": "false",
        },
    });
    more.appendChild(icon("more", { size: 16 }));
    more.addEventListener("click", (event) => {
        event.stopPropagation();
        const wasOpen = more.getAttribute("aria-expanded") === "true";
        closeConversationMenus();
        if (!wasOpen)
            openConversationMenu(more, ctx, conv);
    });
    row.append(title, more);
    return row;
}
function openConversationMenu(anchor, ctx, conv) {
    closeConversationMenus();
    anchor.setAttribute("aria-expanded", "true");
    const menu = el("div", { className: "chat-item-menu", attrs: { role: "menu", "aria-label": "对话操作" } });
    const rename = el("button", {
        attrs: { type: "button", role: "menuitem", "data-action": "rename" },
    });
    rename.append(icon("pencil", { size: 14 }), el("span", { text: "重命名" }));
    rename.addEventListener("click", (event) => {
        event.stopPropagation();
        closeConversationMenus();
        startRename(ctx, conv);
    });
    const remove = el("button", {
        className: "danger",
        attrs: { type: "button", role: "menuitem", "data-action": "delete" },
    });
    remove.append(icon("trash", { size: 14 }), el("span", { text: "删除" }));
    remove.addEventListener("click", (event) => {
        event.stopPropagation();
        closeConversationMenus();
        void deleteConversationWithConfirm(ctx, conv);
    });
    menu.append(rename, remove);
    document.body.appendChild(menu);
    const rect = anchor.getBoundingClientRect();
    const menuRect = menu.getBoundingClientRect();
    let left = rect.right + 6;
    if (left + menuRect.width > window.innerWidth - 8) {
        left = Math.max(8, rect.right - menuRect.width);
    }
    let top = rect.top;
    if (top + menuRect.height > window.innerHeight - 8) {
        top = Math.max(8, window.innerHeight - menuRect.height - 8);
    }
    menu.style.left = `${Math.round(left)}px`;
    menu.style.top = `${Math.round(top)}px`;
    rename.focus();
}
function startRename(ctx, conv) {
    const row = document.querySelector(`.chat-item[data-conversation-id="${conv.id}"]`);
    if (!row) {
        ctx.render();
        return;
    }
    const input = el("input", {
        className: "conv-rename",
        attrs: { type: "text", "aria-label": "重命名对话", maxlength: 200 },
    });
    input.value = conv.title || "";
    row.classList.add("renaming");
    row.replaceChildren(input);
    input.focus();
    input.select();
    let settled = false;
    const finish = async (save) => {
        if (settled)
            return;
        settled = true;
        const next = input.value.trim();
        if (save && !next) {
            toast("标题不能为空", "warning");
            ctx.render();
            return;
        }
        if (save && next && next !== conv.title) {
            input.disabled = true;
            try {
                await api(`/api/ui/conversations/${conv.id}`, {
                    method: "PATCH",
                    body: { title: next },
                });
                await ctx.loadConversations();
                toast("已重命名对话", "success");
            }
            catch (error) {
                toast(error instanceof Error ? error.message : "重命名失败", "danger");
            }
        }
        ctx.render();
    };
    input.addEventListener("keydown", (event) => {
        if (event.key === "Enter")
            void finish(true);
        if (event.key === "Escape")
            void finish(false);
    });
    input.addEventListener("blur", () => void finish(true));
}
async function deleteConversationWithConfirm(ctx, conv) {
    const confirmed = await confirmDialog({
        title: "删除对话",
        description: `确定要删除“${conv.title || "新对话"}”吗？删除后无法恢复。`,
        confirmLabel: "删除",
        cancelLabel: "取消",
        danger: true,
    });
    if (!confirmed)
        return;
    try {
        await ctx.deleteConversation(conv.id);
        toast("已删除对话", "success");
    }
    catch (error) {
        toast(error instanceof Error ? error.message : "删除失败", "danger");
    }
}
function updateHistoryMeta(ctx) {
    const { state } = ctx;
    const count = document.querySelector(".chat-history-count");
    if (count)
        count.textContent = historyCountText(state);
    const list = document.querySelector(".chat-list");
    if (list)
        list.setAttribute("aria-busy", state.searching ? "true" : "false");
    const search = document.querySelector(".chat-search");
    const clear = document.querySelector(".chat-search-clear");
    if (search && clear)
        clear.hidden = !search.value;
}
export function refreshList(ctx) {
    closeConversationMenus();
    const list = document.querySelector(".chat-list");
    if (!list) {
        ctx.render();
        return;
    }
    list.replaceChildren(...conversationNodes(ctx));
    updateHistoryMeta(ctx);
    const { state } = ctx;
    const current = state.conversations.find((item) => item.id === state.currentId) ?? null;
    const titleNode = document.querySelector(".chat-top .name");
    if (titleNode) {
        titleNode.textContent = current?.title || (ctx.isGuest() ? ctx.siteName() : "新对话");
    }
    document.querySelectorAll(".chat-item").forEach((node) => {
        node.classList.toggle("on", node.dataset.conversationId === String(state.currentId ?? ""));
    });
}
function userBlock(ctx) {
    const { state } = ctx;
    const wrap = el("div", { className: "chat-user" });
    const trigger = el("button", {
        className: "chat-user-btn",
        attrs: { type: "button", "aria-haspopup": "menu", "aria-expanded": "false" },
    });
    const avatar = el("span", {
        className: "avatar",
        text: state.me ? initials(state.me.username) : "?",
    });
    const who = el("span", { className: "who" });
    who.append(el("b", { text: state.me ? state.me.username : "未登录" }), el("span", {
        text: state.me ? state.me.rbac_role || state.me.role : "点击登录或注册",
    }));
    const chev = el("span", { className: "chev" });
    chev.appendChild(icon("chevronDown", { size: 14 }));
    trigger.append(avatar, who, chev);
    const menu = el("div", { className: "chat-menu", attrs: { role: "menu" } });
    if (ctx.isGuest()) {
        const login = el("button", { attrs: { type: "button" } });
        login.append(icon("key", { size: 15 }), el("span", { text: state.setupNeeded ? "系统初始化" : "登录 / 注册" }));
        login.addEventListener("click", () => {
            menu.classList.remove("open");
            trigger.setAttribute("aria-expanded", "false");
            ctx.openLogin();
        });
        menu.appendChild(login);
        menu.appendChild(el("div", { className: "hint", text: "注册开关由管理员控制" }));
    }
    else {
        const settings = el("button", { attrs: { type: "button" } });
        settings.append(icon("settings", { size: 15 }), el("span", { text: "设置" }));
        settings.addEventListener("click", () => {
            menu.classList.remove("open");
            trigger.setAttribute("aria-expanded", "false");
            openSettingsModal({
                onSaved: (saved) => {
                    state.settings = normalizeSettings(saved);
                    applyCustomCss(state.settings);
                    ctx.render();
                },
            });
        });
        const dashboard = el("button", { attrs: { type: "button" } });
        dashboard.append(icon("dashboard", { size: 15 }), el("span", { text: "控制台" }));
        dashboard.addEventListener("click", () => {
            window.location.href = "/dashboard";
        });
        const docs = el("button", { attrs: { type: "button" } });
        docs.append(icon("book", { size: 15 }), el("span", { text: "接口文档" }));
        docs.addEventListener("click", () => {
            window.open("/docs", "_blank", "noopener");
        });
        menu.append(settings, dashboard, docs);
        menu.appendChild(el("div", { className: "sep" }));
        const logout = el("button", { className: "danger", attrs: { type: "button" } });
        logout.append(icon("logout", { size: 15 }), el("span", { text: "退出登录" }));
        logout.addEventListener("click", async () => {
            try {
                await api("/api/ui/logout", { method: "POST" });
            }
            finally {
                window.location.reload();
            }
        });
        menu.appendChild(logout);
    }
    trigger.addEventListener("click", (event) => {
        event.stopPropagation();
        if (state.sidebarCollapsed && isDesktopRail()) {
            ctx.expandSidebar();
            window.requestAnimationFrame(() => {
                document.querySelectorAll(".chat-menu.open").forEach((node) => node.classList.remove("open"));
                menu.classList.add("open");
                trigger.setAttribute("aria-expanded", "true");
            });
            return;
        }
        const willOpen = !menu.classList.contains("open");
        document.querySelectorAll(".chat-menu.open").forEach((node) => node.classList.remove("open"));
        menu.classList.toggle("open", willOpen);
        trigger.setAttribute("aria-expanded", willOpen ? "true" : "false");
    });
    wrap.append(trigger, menu);
    return wrap;
}

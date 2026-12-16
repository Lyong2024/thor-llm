import { ApiError, api } from "../core/api.js";
import { el, fmtDate, fmtNumber, timeAgo } from "../core/dom.js";
import { can } from "../core/store.js";
import { badge } from "../components/badge.js";
import { button } from "../components/button.js";
import { pageHeader, statCard } from "../components/card.js";
import { confirmDialog, dialog } from "../components/dialog.js";
import { emptyState } from "../components/empty.js";
import { input, select } from "../components/input.js";
import { showKeyReveal } from "../components/key-reveal.js";
import { table } from "../components/table.js";
import { toast } from "../components/toast.js";
function isAbort(error) {
    return error instanceof DOMException && error.name === "AbortError";
}
function messageOf(error) {
    if (error instanceof Error && error.message)
        return error.message;
    return "操作失败，请稍后重试";
}
function errorLine() {
    const node = el("span", {
        className: "field-hint",
        attrs: { role: "alert" },
        style: { color: "var(--danger)" },
    });
    node.hidden = true;
    return node;
}
function setError(node, message) {
    node.textContent = message;
    node.hidden = !message;
}
function statusBadge(status) {
    return badge({
        text: status === "active" ? "启用" : "已禁用",
        tone: status === "active" ? "success" : "danger",
    });
}
async function fetchRoles(signal) {
    return api("/api/ui/roles", { signal });
}
export async function render(ctx) {
    const canWrite = can("users.write");
    let users = [];
    let roles = [];
    const statsHost = el("div", { className: "grid grid-4" });
    const tableHost = el("div");
    const countLabel = el("span", { className: "muted", text: "" });
    const searchField = input({
        type: "search",
        placeholder: "搜索用户名",
        onInput: () => paint(),
    });
    searchField.style.width = "220px";
    searchField.control.setAttribute("aria-label", "搜索用户名");
    const roleFilter = select({ options: [{ value: "", label: "全部角色" }] });
    roleFilter.style.width = "160px";
    roleFilter.control.setAttribute("aria-label", "按角色筛选");
    roleFilter.control.addEventListener("change", () => paint());
    const statusFilter = select({
        options: [
            { value: "", label: "全部状态" },
            { value: "active", label: "启用" },
            { value: "disabled", label: "已禁用" },
        ],
    });
    statusFilter.style.width = "140px";
    statusFilter.control.setAttribute("aria-label", "按状态筛选");
    statusFilter.control.addEventListener("change", () => paint());
    const toolbar = el("div", { className: "toolbar" }, searchField, roleFilter, statusFilter, countLabel);
    const headerActions = canWrite
        ? button({
            label: "新增用户",
            variant: "primary",
            icon: "plus",
            onClick: () => {
                void openCreate();
            },
        })
        : undefined;
    const page = el("div", { className: "stack" }, pageHeader({
        title: "用户",
        description: "账号、角色、状态、密钥与使用情况。",
        actions: headerActions,
    }), statsHost, toolbar, tableHost);
    await load();
    return page;
    async function load() {
        users = await api("/api/ui/users", { signal: ctx.signal });
        if (canWrite)
            roles = await fetchRoles(ctx.signal);
        rebuildRoleFilter();
        paint();
    }
    async function reload() {
        try {
            users = await api("/api/ui/users", { signal: ctx.signal });
            rebuildRoleFilter();
            paint();
        }
        catch (error) {
            if (!isAbort(error))
                toast(messageOf(error), "danger");
        }
    }
    function rebuildRoleFilter() {
        const previous = roleFilter.control.value;
        const names = new Set();
        for (const user of users) {
            if (user.rbac_role)
                names.add(user.rbac_role);
        }
        roleFilter.control.replaceChildren(el("option", { text: "全部角色", attrs: { value: "" } }));
        for (const name of [...names].sort((a, b) => a.localeCompare(b, "zh-CN"))) {
            roleFilter.control.appendChild(el("option", { text: name, attrs: { value: name } }));
        }
        roleFilter.control.value = names.has(previous) ? previous : "";
    }
    function paint() {
        const active = users.filter((user) => user.status === "active").length;
        const requests = users.reduce((sum, user) => sum + user.request_count, 0);
        statsHost.replaceChildren(statCard({ label: "用户总数", value: fmtNumber(users.length), icon: "users", tone: "accent" }), statCard({ label: "启用", value: fmtNumber(active), icon: "check", tone: "success" }), statCard({
            label: "已禁用",
            value: fmtNumber(users.length - active),
            icon: "alert",
            tone: users.length - active > 0 ? "danger" : "neutral",
        }), statCard({
            label: "API 请求",
            value: fmtNumber(requests),
            hint: "近 30 天保留",
            icon: "activity",
            tone: "neutral",
        }));
        const query = searchField.control.value.trim().toLowerCase();
        const role = roleFilter.control.value;
        const status = statusFilter.control.value;
        const filtered = users.filter((user) => {
            if (query && !user.username.toLowerCase().includes(query))
                return false;
            if (role && user.rbac_role !== role)
                return false;
            if (status && user.status !== status)
                return false;
            return true;
        });
        countLabel.textContent =
            filtered.length === users.length
                ? `共 ${users.length} 位用户`
                : `显示 ${filtered.length} / ${users.length} 位用户`;
        tableHost.replaceChildren(table({
            columns: [
                {
                    label: "用户",
                    render: (user) => el("div", { className: "col", style: { gap: "2px" } }, el("strong", { className: "truncate", text: user.username }), el("span", { className: "muted", text: `#${user.id}` })),
                },
                {
                    label: "角色",
                    render: (user) => {
                        const wrap = el("div", { className: "row" });
                        wrap.appendChild(badge({
                            text: user.role,
                            tone: user.role === "admin" ? "accent" : "neutral",
                        }));
                        if (user.rbac_role) {
                            wrap.appendChild(badge({ text: user.rbac_role, tone: "neutral" }));
                        }
                        return wrap;
                    },
                },
                { label: "状态", render: (user) => statusBadge(user.status) },
                {
                    label: "密钥 / 会话",
                    align: "right",
                    render: (user) => el("span", { text: `${fmtNumber(user.key_count)} / ${fmtNumber(user.conversation_count)}` }),
                },
                {
                    label: "请求",
                    align: "right",
                    render: (user) => fmtNumber(user.request_count),
                },
                {
                    label: "最近活动",
                    render: (user) => el("div", { className: "col", style: { gap: "2px" } }, el("span", { text: `登录 ${timeAgo(user.last_login_at)}` }), el("span", { className: "muted", text: `调用 ${timeAgo(user.last_used_at)}` })),
                },
                { label: "创建时间", render: (user) => fmtDate(user.created_at) },
                {
                    label: "操作",
                    width: "360px",
                    render: (user) => rowActions(user),
                },
            ],
            rows: filtered,
            rowKey: "id",
            empty: users.length === 0
                ? emptyState({
                    title: "暂无用户",
                    hint: canWrite ? "点击右上角“新增用户”创建第一个账号。" : "系统中还没有用户。",
                    icon: "users",
                })
                : emptyState({
                    title: "没有匹配的用户",
                    hint: "调整搜索、角色或状态筛选。",
                    icon: "search",
                }),
        }));
    }
    function rowActions(user) {
        const wrap = el("div", { className: "row" });
        wrap.appendChild(button({
            label: "密钥",
            variant: "ghost",
            size: "sm",
            onClick: () => openKeys(user),
        }));
        if (!canWrite)
            return wrap;
        wrap.appendChild(button({
            label: "编辑",
            variant: "ghost",
            size: "sm",
            onClick: () => {
                void openEdit(user);
            },
        }));
        wrap.appendChild(button({
            label: "重置密码",
            variant: "ghost",
            size: "sm",
            onClick: () => openPassword(user),
        }));
        wrap.appendChild(button({
            label: user.status === "active" ? "禁用" : "启用",
            variant: "ghost",
            size: "sm",
            onClick: () => {
                void toggleStatus(user);
            },
        }));
        wrap.appendChild(button({
            label: "删除",
            variant: "danger",
            size: "sm",
            onClick: () => {
                void removeUser(user);
            },
        }));
        return wrap;
    }
    async function openCreate() {
        let available;
        try {
            available = roles.length > 0 ? roles : await fetchRoles(ctx.signal);
        }
        catch (error) {
            if (!isAbort(error))
                toast(messageOf(error), "danger");
            return;
        }
        if (available.length === 0) {
            toast("没有可用角色，请先在角色页创建角色", "danger");
            return;
        }
        const defaultRole = available.some((role) => role.name === "user")
            ? "user"
            : (available[0]?.name ?? "user");
        const nameField = input({
            label: "用户名",
            name: "username",
            required: true,
            autocomplete: "off",
            placeholder: "例如 alice",
        });
        nameField.control.maxLength = 64;
        const nameError = errorLine();
        nameField.appendChild(nameError);
        const passwordField = input({
            label: "密码",
            name: "password",
            type: "password",
            required: true,
            minLength: 8,
            autocomplete: "new-password",
            hint: "至少 8 个字符",
        });
        const passwordError = errorLine();
        passwordField.appendChild(passwordError);
        const roleField = select({
            label: "角色",
            name: "role",
            options: available.map((role) => ({
                value: role.name,
                label: role.built_in ? `${role.name}（内置）` : role.name,
            })),
            value: defaultRole,
        });
        const formError = errorLine();
        const body = el("div", { className: "form-grid" }, nameField, passwordField, roleField, formError);
        let handle = null;
        let busy = false;
        const submitButton = button({
            label: "创建用户",
            variant: "primary",
            type: "submit",
            onClick: () => {
                void submit();
            },
        });
        handle = dialog({
            title: "新增用户",
            description: "创建账号并分配一个角色。",
            body,
            actions: [
                button({ label: "取消", variant: "secondary", onClick: () => handle?.close() }),
                submitButton,
            ],
            size: "sm",
        });
        handle.open();
        async function submit() {
            if (busy)
                return;
            setError(nameError, "");
            setError(passwordError, "");
            setError(formError, "");
            const username = nameField.control.value.trim();
            const password = passwordField.control.value;
            if (!username) {
                setError(nameError, "请输入用户名");
                return;
            }
            if (password.length < 8) {
                setError(passwordError, "密码至少需要 8 个字符");
                return;
            }
            busy = true;
            submitButton.disabled = true;
            try {
                await api("/api/ui/users", {
                    method: "POST",
                    body: { username, password, role: roleField.control.value },
                    signal: ctx.signal,
                });
                handle?.close();
                toast("用户已创建", "success");
                await reload();
            }
            catch (error) {
                if (isAbort(error))
                    return;
                if (error instanceof ApiError && error.status === 409) {
                    setError(nameError, "用户名已被使用");
                }
                else if (error instanceof ApiError && error.message === "unknown role") {
                    setError(formError, "所选角色不存在");
                }
                else {
                    setError(formError, messageOf(error));
                }
            }
            finally {
                busy = false;
                submitButton.disabled = false;
            }
        }
    }
    async function openEdit(user) {
        const nameField = input({
            label: "用户名",
            name: "username",
            value: user.username,
            required: true,
            autocomplete: "off",
        });
        nameField.control.maxLength = 64;
        const nameError = errorLine();
        nameField.appendChild(nameError);
        const roleField = select({
            label: "角色",
            name: "role",
            options: roles.map((role) => ({
                value: role.name,
                label: role.built_in ? `${role.name}（内置）` : role.name,
            })),
            value: user.rbac_role ?? user.role,
        });
        const statusField = select({
            label: "状态",
            name: "status",
            options: [
                { value: "active", label: "启用" },
                { value: "disabled", label: "禁用（立即踢出所有会话）" },
            ],
            value: user.status,
        });
        const formError = errorLine();
        const body = el("div", { className: "form-grid" }, nameField, roleField, statusField, formError);
        let handle = null;
        let busy = false;
        const submitButton = button({
            label: "保存",
            variant: "primary",
            type: "submit",
            onClick: () => {
                void submit();
            },
        });
        handle = dialog({
            title: `编辑 · ${user.username}`,
            description: "修改用户名、角色或启用状态。",
            body,
            actions: [
                button({ label: "取消", variant: "secondary", onClick: () => handle?.close() }),
                submitButton,
            ],
            size: "sm",
        });
        handle.open();
        async function submit() {
            if (busy)
                return;
            setError(nameError, "");
            setError(formError, "");
            const username = nameField.control.value.trim();
            if (!username) {
                setError(nameError, "请输入用户名");
                return;
            }
            busy = true;
            submitButton.disabled = true;
            try {
                await api(`/api/ui/users/${user.id}`, {
                    method: "PATCH",
                    body: {
                        username,
                        role: roleField.control.value,
                        status: statusField.control.value,
                    },
                    signal: ctx.signal,
                });
                handle?.close();
                toast("用户已更新", "success");
                await reload();
            }
            catch (error) {
                if (isAbort(error))
                    return;
                if (error instanceof ApiError && error.status === 409) {
                    if (error.message.includes("管理员"))
                        setError(formError, error.message);
                    else
                        setError(nameError, "用户名已被使用");
                }
                else {
                    setError(formError, messageOf(error));
                }
            }
            finally {
                busy = false;
                submitButton.disabled = false;
            }
        }
    }
    async function toggleStatus(user) {
        const next = user.status === "active" ? "disabled" : "active";
        const confirmed = await confirmDialog({
            title: next === "disabled" ? "禁用用户" : "启用用户",
            description: next === "disabled"
                ? `禁用「${user.username}」后，其登录会话和 API 密钥会立即失效。`
                : `恢复「${user.username}」的登录和 API 访问。`,
            confirmLabel: next === "disabled" ? "禁用" : "启用",
            danger: next === "disabled",
        });
        if (!confirmed)
            return;
        try {
            await api(`/api/ui/users/${user.id}`, {
                method: "PATCH",
                body: { status: next },
                signal: ctx.signal,
            });
            toast(next === "disabled" ? "用户已禁用" : "用户已启用", "success");
            await reload();
        }
        catch (error) {
            if (isAbort(error))
                return;
            toast(messageOf(error), "danger");
        }
    }
    function openPassword(user) {
        const passwordField = input({
            label: "新密码",
            name: "password",
            type: "password",
            required: true,
            minLength: 8,
            autocomplete: "new-password",
            hint: "至少 8 个字符",
        });
        const passwordError = errorLine();
        passwordField.appendChild(passwordError);
        const confirmField = input({
            label: "确认新密码",
            name: "confirm",
            type: "password",
            required: true,
            minLength: 8,
            autocomplete: "new-password",
        });
        const confirmError = errorLine();
        confirmField.appendChild(confirmError);
        const formError = errorLine();
        const body = el("div", { className: "form-grid" }, passwordField, confirmField, formError);
        let handle = null;
        let busy = false;
        const submitButton = button({
            label: "重置密码",
            variant: "primary",
            type: "submit",
            onClick: () => {
                void submit();
            },
        });
        handle = dialog({
            title: `重置密码 · ${user.username}`,
            description: "重置后该用户的所有登录会话都会失效。",
            body,
            actions: [
                button({ label: "取消", variant: "secondary", onClick: () => handle?.close() }),
                submitButton,
            ],
            size: "sm",
        });
        handle.open();
        async function submit() {
            if (busy)
                return;
            setError(passwordError, "");
            setError(confirmError, "");
            setError(formError, "");
            const password = passwordField.control.value;
            if (password.length < 8) {
                setError(passwordError, "密码至少需要 8 个字符");
                return;
            }
            if (confirmField.control.value !== password) {
                setError(confirmError, "两次输入的密码不一致");
                return;
            }
            busy = true;
            submitButton.disabled = true;
            try {
                await api(`/api/ui/users/${user.id}/password`, {
                    method: "POST",
                    body: { password },
                    signal: ctx.signal,
                });
                handle?.close();
                toast("密码已重置", "success");
                await reload();
            }
            catch (error) {
                if (isAbort(error))
                    return;
                setError(formError, messageOf(error));
            }
            finally {
                busy = false;
                submitButton.disabled = false;
            }
        }
    }
    async function removeUser(user) {
        const confirmed = await confirmDialog({
            title: "删除用户",
            description: `确定删除「${user.username}」吗？该用户的密钥与会话数据将一并移除，且无法恢复。`,
            confirmLabel: "删除",
            danger: true,
        });
        if (!confirmed)
            return;
        try {
            await api(`/api/ui/users/${user.id}`, { method: "DELETE", signal: ctx.signal });
            toast("用户已删除", "success");
            await reload();
        }
        catch (error) {
            if (isAbort(error))
                return;
            toast(messageOf(error), "danger");
        }
    }
    function openKeys(user) {
        const keysHost = el("div");
        const nameField = input({
            name: "key-name",
            placeholder: "新密钥名称，例如 pi-omp",
            autocomplete: "off",
        });
        nameField.style.flex = "1";
        const createButton = button({
            label: "创建密钥",
            icon: "plus",
            variant: "primary",
            onClick: () => {
                void createKey();
            },
        });
        const createRow = el("div", { className: "row", style: { marginBottom: "12px" } }, nameField, createButton);
        let handle = null;
        handle = dialog({
            title: `密钥 · ${user.username}`,
            description: "完整密钥只在创建时显示一次；这里可撤销。",
            body: el("div", { className: "stack" }, canWrite ? createRow : el("div"), keysHost),
            actions: button({
                label: "关闭",
                variant: "secondary",
                onClick: () => handle?.close(),
            }),
            size: "lg",
        });
        async function refresh() {
            keysHost.replaceChildren(el("p", { className: "muted", text: "加载中…" }));
            try {
                const rows = await api(`/api/ui/users/${user.id}/keys`, {
                    signal: ctx.signal,
                });
                keysHost.replaceChildren(renderKeys(rows));
            }
            catch (error) {
                if (isAbort(error))
                    return;
                keysHost.replaceChildren(emptyState({ title: "密钥加载失败", hint: messageOf(error), icon: "alert" }));
            }
        }
        async function createKey() {
            const name = nameField.control.value.trim();
            if (!name) {
                toast("请输入密钥名称", "warning");
                nameField.control.focus();
                return;
            }
            createButton.disabled = true;
            try {
                const created = await api(`/api/ui/users/${user.id}/keys`, {
                    method: "POST",
                    body: { name },
                    signal: ctx.signal,
                });
                nameField.control.value = "";
                if (created.key) {
                    let model = "qwen4-35b-a3b";
                    try {
                        const info = await api("/api/ui/model", { signal: ctx.signal });
                        model = info.model || model;
                    }
                    catch {
                        /* keep fallback */
                    }
                    showKeyReveal({ name: created.name, key: created.key, model });
                }
                toast("密钥已创建", "success");
                await refresh();
                await reload();
            }
            catch (error) {
                if (isAbort(error))
                    return;
                toast(messageOf(error), "danger");
            }
            finally {
                createButton.disabled = false;
            }
        }
        function renderKeys(rows) {
            return table({
                columns: [
                    { label: "名称", render: (row) => row.name },
                    {
                        label: "前缀",
                        render: (row) => el("span", { className: "mono", text: row.prefix }),
                    },
                    { label: "创建时间", render: (row) => fmtDate(row.created_at) },
                    {
                        label: "最后使用",
                        render: (row) => timeAgo(row.last_used_at),
                    },
                    {
                        label: "请求",
                        align: "right",
                        render: (row) => fmtNumber(row.request_count),
                    },
                    {
                        label: "状态",
                        render: (row) => badge({
                            text: row.revoked_at ? "已撤销" : "有效",
                            tone: row.revoked_at ? "neutral" : "success",
                        }),
                    },
                    {
                        label: "操作",
                        width: "90px",
                        render: (row) => {
                            if (!canWrite || row.revoked_at) {
                                return el("span", { className: "muted", text: "—" });
                            }
                            return button({
                                label: "撤销",
                                variant: "ghost",
                                size: "sm",
                                onClick: () => {
                                    void revokeKey(row);
                                },
                            });
                        },
                    },
                ],
                rows,
                rowKey: "id",
                empty: emptyState({
                    title: "暂无密钥",
                    hint: canWrite ? "在上方输入名称后创建。" : "该用户还没有 API 密钥。",
                    icon: "key",
                }),
            });
        }
        async function revokeKey(key) {
            const confirmed = await confirmDialog({
                title: "撤销密钥",
                description: `确定撤销「${key.name}」吗？使用该密钥的请求会立即失败，且无法恢复。`,
                confirmLabel: "撤销",
                danger: true,
            });
            if (!confirmed)
                return;
            try {
                await api(`/api/ui/users/${user.id}/keys/${key.id}`, {
                    method: "DELETE",
                    signal: ctx.signal,
                });
                toast("密钥已撤销", "success");
                await refresh();
                await reload();
            }
            catch (error) {
                if (isAbort(error))
                    return;
                toast(messageOf(error), "danger");
            }
        }
        handle.open();
        void refresh();
    }
}

import { ApiError, api } from "../core/api.js";
import { el } from "../core/dom.js";
import { can } from "../core/store.js";
import { badge } from "../components/badge.js";
import { button } from "../components/button.js";
import { pageHeader } from "../components/card.js";
import { confirmDialog, dialog } from "../components/dialog.js";
import { emptyState } from "../components/empty.js";
import { checkbox, input } from "../components/input.js";
import { table } from "../components/table.js";
import { toast } from "../components/toast.js";
const PERMISSIONS = [
    "chat.use",
    "settings.write",
    "keys.self",
    "search.self",
    "users.read",
    "users.write",
    "roles.manage",
];
const PERMISSION_LABELS = {
    "chat.use": "对话",
    "settings.write": "个人设置",
    "keys.self": "自己的密钥",
    "search.self": "搜索",
    "users.read": "查看用户",
    "users.write": "管理用户",
    "roles.manage": "管理角色",
};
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
function createPermissionPicker(initial) {
    const boxes = new Map();
    const list = el("div", { className: "col" });
    for (const permission of PERMISSIONS) {
        const field = checkbox({
            label: PERMISSION_LABELS[permission] ?? permission,
            checked: permission === "chat.use" || initial.has(permission),
            disabled: permission === "chat.use",
        });
        boxes.set(permission, field);
        list.appendChild(field);
    }
    const node = el("div", { className: "col" }, el("span", { className: "field-label", text: "权限" }), list, el("span", { className: "field-hint", text: "至少需要“对话”权限。" }));
    return {
        node,
        selected() {
            const result = [];
            for (const [permission, field] of boxes) {
                if (permission === "chat.use" || field.control.checked)
                    result.push(permission);
            }
            return result;
        },
    };
}
function permissionChips(permissions) {
    const set = new Set(permissions);
    const known = new Set(PERMISSIONS);
    const ordered = PERMISSIONS.filter((permission) => set.has(permission));
    for (const permission of permissions) {
        if (!known.has(permission))
            ordered.push(permission);
    }
    if (ordered.length === 0) {
        return el("span", { className: "muted", text: "无权限" });
    }
    const wrap = el("div", { className: "row", style: { flexWrap: "wrap" } });
    for (const permission of ordered) {
        const elevated = permission === "users.write" || permission === "roles.manage";
        wrap.appendChild(badge({
            text: PERMISSION_LABELS[permission] ?? permission,
            tone: elevated ? "accent" : "neutral",
        }));
    }
    return wrap;
}
export async function render(ctx) {
    const canManage = can("roles.manage");
    let roles = [];
    const tableHost = el("div");
    const page = el("div", { className: "stack" }, pageHeader({
        title: "角色",
        description: "定义角色与权限，控制每位用户可访问的控制台功能。",
        actions: canManage
            ? button({
                label: "新建角色",
                variant: "primary",
                icon: "plus",
                onClick: () => {
                    openCreate();
                },
            })
            : undefined,
    }), tableHost);
    await load();
    return page;
    async function load() {
        roles = await api("/api/ui/roles", { signal: ctx.signal });
        paint();
    }
    async function reload() {
        try {
            roles = await api("/api/ui/roles", { signal: ctx.signal });
            paint();
        }
        catch (error) {
            if (!isAbort(error))
                toast(messageOf(error), "danger");
        }
    }
    function paint() {
        const columns = [
            {
                label: "名称",
                render: (role) => el("strong", { text: role.name }),
            },
            {
                label: "类型",
                render: (role) => badge({
                    text: role.built_in ? "内置" : "自定义",
                    tone: role.built_in ? "accent" : "neutral",
                }),
            },
            {
                label: "权限",
                render: (role) => permissionChips(role.permissions),
            },
        ];
        if (canManage) {
            columns.push({
                label: "操作",
                width: "150px",
                render: (role) => {
                    const wrap = el("div", { className: "row" });
                    const editButton = button({
                        label: "编辑",
                        variant: "ghost",
                        size: "sm",
                        disabled: role.built_in,
                        title: role.built_in ? "内置角色不可修改" : undefined,
                        onClick: () => {
                            openEdit(role);
                        },
                    });
                    const deleteButton = button({
                        label: "删除",
                        variant: "danger",
                        size: "sm",
                        disabled: role.built_in,
                        title: role.built_in ? "内置角色不可删除" : undefined,
                        onClick: () => {
                            void removeRole(role);
                        },
                    });
                    wrap.append(editButton, deleteButton);
                    return wrap;
                },
            });
        }
        tableHost.replaceChildren(table({
            columns,
            rows: roles,
            rowKey: "id",
            empty: emptyState({
                title: "暂无角色",
                hint: "点击右上角“新建角色”添加一个角色。",
                icon: "shield",
            }),
        }));
    }
    function openCreate() {
        const nameField = input({
            label: "角色名称",
            name: "name",
            required: true,
            autocomplete: "off",
            placeholder: "例如 ops",
        });
        nameField.control.maxLength = 64;
        const nameError = errorLine();
        nameField.appendChild(nameError);
        const picker = createPermissionPicker(new Set());
        const formError = errorLine();
        const body = el("div", { className: "form-grid" }, nameField, picker.node, formError);
        let handle = null;
        let busy = false;
        const cancelButton = button({
            label: "取消",
            variant: "secondary",
            onClick: () => {
                handle?.close();
            },
        });
        const submitButton = button({
            label: "创建角色",
            variant: "primary",
            type: "submit",
            onClick: () => {
                void submit();
            },
        });
        handle = dialog({
            title: "新建角色",
            description: "角色名称创建后不可修改，权限可以随时调整。",
            body,
            actions: [cancelButton, submitButton],
            size: "md",
        });
        handle.open();
        async function submit() {
            if (busy)
                return;
            setError(nameError, "");
            setError(formError, "");
            const name = nameField.control.value.trim();
            if (!name) {
                setError(nameError, "请输入角色名称");
                return;
            }
            if (name.length > 64) {
                setError(nameError, "角色名称最多 64 个字符");
                return;
            }
            const permissions = picker.selected();
            busy = true;
            submitButton.disabled = true;
            try {
                await api("/api/ui/roles", {
                    method: "POST",
                    body: { name, permissions },
                    signal: ctx.signal,
                });
                handle?.close();
                toast("角色已创建", "success");
                await reload();
            }
            catch (error) {
                if (isAbort(error))
                    return;
                if (error instanceof ApiError && error.status === 409) {
                    setError(nameError, "角色名称已存在");
                }
                else if (error instanceof ApiError && error.message === "invalid role name") {
                    setError(nameError, "角色名称无效或与内置角色重名");
                }
                else if (error instanceof ApiError && error.message === "unknown permission") {
                    setError(formError, "包含未知权限");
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
    function openEdit(role) {
        const picker = createPermissionPicker(new Set(role.permissions));
        const formError = errorLine();
        const body = el("div", { className: "form-grid" }, picker.node, formError);
        let handle = null;
        let busy = false;
        const cancelButton = button({
            label: "取消",
            variant: "secondary",
            onClick: () => {
                handle?.close();
            },
        });
        const submitButton = button({
            label: "保存权限",
            variant: "primary",
            type: "submit",
            onClick: () => {
                void submit();
            },
        });
        handle = dialog({
            title: `编辑角色 · ${role.name}`,
            description: "角色名称不可修改，只能调整权限。",
            body,
            actions: [cancelButton, submitButton],
            size: "md",
        });
        handle.open();
        async function submit() {
            if (busy)
                return;
            setError(formError, "");
            const permissions = picker.selected();
            busy = true;
            submitButton.disabled = true;
            try {
                await api(`/api/ui/roles/${role.id}`, {
                    method: "PUT",
                    body: { permissions },
                    signal: ctx.signal,
                });
                handle?.close();
                toast("角色权限已更新", "success");
                await reload();
            }
            catch (error) {
                if (isAbort(error))
                    return;
                if (error instanceof ApiError && error.status === 409) {
                    setError(formError, "内置角色不可修改");
                }
                else if (error instanceof ApiError && error.message === "unknown permission") {
                    setError(formError, "包含未知权限");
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
    async function removeRole(role) {
        const confirmed = await confirmDialog({
            title: "删除角色",
            description: `确定删除角色「${role.name}」吗？内置角色或仍被分配的角色无法删除。`,
            confirmLabel: "删除",
            danger: true,
        });
        if (!confirmed)
            return;
        try {
            await api(`/api/ui/roles/${role.id}`, { method: "DELETE", signal: ctx.signal });
            toast("角色已删除", "success");
            await reload();
        }
        catch (error) {
            if (isAbort(error))
                return;
            if (error instanceof ApiError && error.status === 409) {
                toast(error.message, "danger");
            }
            else {
                toast(messageOf(error), "danger");
            }
        }
    }
}

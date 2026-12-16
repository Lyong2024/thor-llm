import { api } from "../../../core/api.js";
import { el } from "../../../core/dom.js";
import { confirmDialog } from "../../dialog.js";
import { emptyState } from "../../empty.js";
import { showKeyReveal } from "../../key-reveal.js";
import { toast } from "../../toast.js";
import { copyText } from "../clipboard.js";
import { loadingState } from "../loading-state.js";
import { platformHeader, primaryAction, secondaryAction, } from "../platform-header.js";
import { platformNotice } from "../platform-notice.js";
import { openCreateKeyDialog } from "./create-key-dialog.js";
import { computeKeyStats, keySummary } from "./key-summary.js";
import { keyTable } from "./key-table.js";
import { keyToolbar } from "./key-toolbar.js";
import { errorMessage, isAbortError } from "../errors.js";
import { filterKeys, maskedPrefix, } from "./key-types.js";
const NOTICE_TEXT = "API Key 只在创建时完整显示一次，请妥善保管，不要分享或提交到公开仓库。";
async function resolveModel(signal) {
    const fallback = "qwen4-35b-a3b";
    try {
        const info = await api("/api/ui/model", { signal });
        return info.model || fallback;
    }
    catch {
        return fallback;
    }
}
export async function renderKeys(ctx, scope) {
    const isAdmin = scope === "admin";
    const canWrite = isAdmin
        ? (ctx.me.permissions ?? []).includes("users.write")
        : true;
    let keys = [];
    let users = [];
    let loaded = false;
    let controller = null;
    let sequence = 0;
    const root = el("div", { className: "pf-page pf-keys-page" });
    const summaryHost = el("div");
    const tableHost = el("div");
    const tableCard = el("section", { className: "pf-card pf-table-card" }, tableHost);
    if (isAdmin) {
        tableCard.classList.add("pf-keys-table-admin");
    }
    const toolbar = keyToolbar({
        scope,
        onChange: () => {
            if (loaded)
                paint();
        },
        onRefresh: () => {
            void load(false);
        },
    });
    const actions = [
        secondaryAction({
            label: "查看用量",
            icon: "activity",
            onClick: () => ctx.navigate("#/usage"),
        }),
    ];
    let createButton = null;
    if (canWrite) {
        createButton = primaryAction({
            label: "创建 API key",
            icon: "plus",
            onClick: () => openCreate(),
        });
        if (isAdmin)
            createButton.disabled = true;
        actions.push(createButton);
    }
    const header = platformHeader({
        title: "API keys",
        subtitle: isAdmin
            ? "管理全部用户的 API 密钥与调用情况。"
            : "管理用于访问网关的 API 密钥，查看调用量与最后使用时间。",
        actions,
    });
    const progress = el("div", {
        className: "pf-progress",
        attrs: { "aria-hidden": "true" },
    });
    root.append(header, progress, platformNotice({ icon: "lock", text: NOTICE_TEXT }), summaryHost, toolbar.node, tableCard);
    void load(true);
    return root;
    function paint() {
        summaryHost.replaceChildren(keySummary(computeKeyStats(keys)));
        const filtered = filterKeys(keys, {
            query: toolbar.query(),
            userId: toolbar.userId(),
            status: toolbar.status(),
        });
        toolbar.setCount(filtered.length === keys.length
            ? `共 ${keys.length} 条密钥`
            : `显示 ${filtered.length} / ${keys.length} 条密钥`);
        tableHost.replaceChildren(keyTable({
            rows: filtered,
            totalCount: keys.length,
            scope,
            canWrite,
            onCopyPrefix: (key) => {
                void copyPrefix(key);
            },
            onRevoke: (key) => {
                void revoke(key);
            },
        }));
    }
    async function copyPrefix(key) {
        const ok = await copyText(key.prefix);
        if (ok)
            toast(`已复制前缀 ${maskedPrefix(key.prefix)}`, "success");
        else
            toast("复制失败，请手动复制", "warning");
    }
    async function load(initial) {
        controller?.abort();
        const ac = new AbortController();
        controller = ac;
        const requestId = ++sequence;
        const abortHandler = () => ac.abort();
        if (ctx.signal.aborted)
            ac.abort();
        else
            ctx.signal.addEventListener("abort", abortHandler, { once: true });
        root.classList.add("is-loading");
        root.setAttribute("aria-busy", "true");
        toolbar.setLoading(true);
        if (initial)
            tableHost.replaceChildren(loadingState("正在加载密钥…"));
        try {
            const keysRequest = api(isAdmin ? "/api/ui/keys/all" : "/api/ui/keys", {
                signal: ac.signal,
            });
            const usersRequest = isAdmin
                ? api("/api/ui/users", { signal: ac.signal })
                : Promise.resolve([]);
            const [nextKeys, nextUsers] = await Promise.all([keysRequest, usersRequest]);
            if (ac.signal.aborted || requestId !== sequence || ctx.signal.aborted)
                return;
            keys = nextKeys;
            users = nextUsers;
            if (isAdmin)
                toolbar.setUsers(users);
            if (createButton)
                createButton.disabled = false;
            loaded = true;
            paint();
        }
        catch (error) {
            if (ac.signal.aborted ||
                requestId !== sequence ||
                isAbortError(error) ||
                ctx.signal.aborted) {
                return;
            }
            const message = errorMessage(error, "密钥列表加载失败");
            toast(`密钥列表加载失败：${message}`, "danger");
            tableHost.replaceChildren(emptyState({
                title: "无法加载密钥",
                hint: message || "请稍后重试。",
                icon: "alert",
                action: secondaryAction({
                    label: "重试",
                    icon: "refresh",
                    onClick: () => {
                        void load(true);
                    },
                }),
            }));
        }
        finally {
            ctx.signal.removeEventListener("abort", abortHandler);
            if (requestId === sequence) {
                root.classList.remove("is-loading");
                root.removeAttribute("aria-busy");
                toolbar.setLoading(false);
            }
        }
    }
    function openCreate() {
        openCreateKeyDialog({
            scope,
            users,
            defaultUserId: ctx.me.id,
            signal: ctx.signal,
            onCreated: async (created) => {
                const model = await resolveModel(ctx.signal);
                showKeyReveal({ name: created.name, key: created.key, model });
                toast("密钥已创建", "success");
                await load(false);
            },
        });
    }
    async function revoke(key) {
        const owner = key.username ?? `用户 #${key.user_id}`;
        const confirmed = await confirmDialog({
            title: "撤销 API 密钥",
            description: isAdmin
                ? `确定撤销「${key.name}」（${owner}）吗？使用该密钥的请求会立即失败，且无法恢复。`
                : `撤销后「${key.name}」将立即失效，且无法恢复。`,
            confirmLabel: "撤销",
            danger: true,
        });
        if (!confirmed || ctx.signal.aborted)
            return;
        try {
            const path = isAdmin
                ? `/api/ui/users/${key.user_id}/keys/${key.id}`
                : `/api/ui/keys/${key.id}`;
            await api(path, { method: "DELETE", signal: ctx.signal });
            if (ctx.signal.aborted)
                return;
            toast("密钥已撤销", "success");
            await load(false);
        }
        catch (error) {
            if (isAbortError(error) || ctx.signal.aborted)
                return;
            toast(`撤销失败：${errorMessage(error)}`, "danger");
        }
    }
}

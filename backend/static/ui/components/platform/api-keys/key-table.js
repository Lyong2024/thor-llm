import { el, fmtDate, fmtNumber, timeAgo } from "../../../core/dom.js";
import { button, iconButton } from "../../button.js";
import { emptyState } from "../../empty.js";
import { table } from "../../table.js";
import { statusIndicator } from "../status-indicator.js";
import { maskedPrefix } from "./key-types.js";
function keyCell(key) {
    return el("div", { className: "pf-key-cell" }, el("strong", { className: "pf-key-name", text: key.name }), el("span", { className: "pf-key-prefix mono", text: maskedPrefix(key.prefix) }));
}
function lastUsedCell(key) {
    return el("span", {
        text: timeAgo(key.last_used_at),
        attrs: { title: key.last_used_at ? fmtDate(key.last_used_at) : undefined },
    });
}
function emptyContent(options) {
    if (options.totalCount > 0) {
        return emptyState({
            title: "没有匹配的密钥",
            hint: "调整搜索或筛选条件后再试。",
            icon: "key",
        });
    }
    if (options.scope === "admin") {
        return emptyState({
            title: "暂无 API 密钥",
            hint: options.canWrite
                ? "点击右上角“创建 API key”为任意用户生成密钥。"
                : "用户创建 API 密钥后会显示在这里。",
            icon: "key",
        });
    }
    return emptyState({
        title: "还没有 API 密钥",
        hint: "点击右上角“创建 API key”生成第一把。",
        icon: "key",
    });
}
export function keyTable(options) {
    const columns = [
        {
            label: "名称",
            render: (key) => keyCell(key),
        },
        ...(options.scope === "admin"
            ? [
                {
                    label: "用户",
                    render: (key) => el("span", {
                        className: "pf-user-cell",
                        text: key.username ?? `用户 #${key.user_id}`,
                    }),
                },
            ]
            : []),
        { label: "创建时间", render: (key) => fmtDate(key.created_at) },
        { label: "最后使用", render: (key) => lastUsedCell(key) },
        {
            label: "请求",
            align: "right",
            render: (key) => fmtNumber(key.request_count),
        },
        {
            label: "状态",
            render: (key) => statusIndicator({
                label: key.revoked_at ? "已撤销" : "有效",
                muted: Boolean(key.revoked_at),
                title: key.revoked_at ? `撤销于 ${fmtDate(key.revoked_at)}` : "可用",
            }),
        },
        {
            label: "操作",
            align: "right",
            width: "112px",
            render: (key) => {
                const actions = el("div", { className: "pf-row-actions" });
                const copyButton = iconButton({
                    icon: "copy",
                    label: "复制前缀",
                    size: "sm",
                    variant: "ghost",
                    onClick: () => options.onCopyPrefix(key),
                });
                copyButton.classList.add("pf-icon-btn");
                actions.appendChild(copyButton);
                if (options.canWrite && !key.revoked_at) {
                    const revokeButton = button({
                        label: "撤销",
                        icon: "trash",
                        size: "sm",
                        variant: "ghost",
                        onClick: () => options.onRevoke(key),
                    });
                    revokeButton.classList.add("pf-danger-btn");
                    actions.appendChild(revokeButton);
                }
                return actions;
            },
        },
    ];
    const node = table({
        columns,
        rows: options.rows,
        rowKey: "id",
        empty: emptyContent(options),
    });
    node.classList.add("pf-table-wrap");
    return node;
}

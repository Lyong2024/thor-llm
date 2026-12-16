import { copyText } from "../../core/clipboard.js";
import { el } from "../../core/dom.js";
import { toast } from "../toast.js";
import { chatActionIcon } from "./message-icons.js";
function actionButton(options) {
    const button = el("button", {
        className: "msg-action",
        attrs: {
            type: "button",
            "aria-label": options.label,
            title: options.title ?? options.label,
            ...(options.action ? { "data-action": options.action } : {}),
        },
    });
    button.appendChild(chatActionIcon(options.icon, 16));
    if (options.disabled)
        button.disabled = true;
    button.addEventListener("click", (event) => {
        event.stopPropagation();
        void options.onClick();
    });
    return button;
}
function createCopyButton(content, label) {
    const button = actionButton({
        icon: "copy",
        label,
        title: "复制",
        action: "copy",
        onClick: async () => {
            const copied = await copyText(content);
            if (!copied) {
                toast("复制失败，请手动选择文本复制", "warning");
                return;
            }
            button.classList.add("is-copied");
            button.replaceChildren(chatActionIcon("check", 16));
            button.setAttribute("title", "已复制");
            button.setAttribute("aria-label", "已复制");
            window.setTimeout(() => {
                if (!button.isConnected)
                    return;
                button.classList.remove("is-copied");
                button.replaceChildren(chatActionIcon("copy", 16));
                button.setAttribute("title", "复制");
                button.setAttribute("aria-label", label);
            }, 1500);
        },
    });
    return button;
}
/** Copy / regenerate / statistics icons for a settled assistant message. */
export function createAssistantActions(options) {
    const actions = el("div", { className: "msg-actions assistant-actions" });
    if (options.stats) {
        actions.appendChild(el("span", { className: "stats", text: options.stats }));
    }
    const group = el("div", {
        className: "msg-action-group",
        attrs: { role: "group", "aria-label": "回答操作" },
    });
    group.appendChild(createCopyButton(options.content, "复制回答"));
    if (options.showRegenerate) {
        group.appendChild(actionButton({
            icon: "refresh",
            label: "重新生成",
            title: options.busy ? "正在生成…" : "重新生成",
            action: "regenerate",
            disabled: Boolean(options.busy),
            onClick: () => options.onRegenerate(),
        }));
    }
    actions.appendChild(group);
    return actions;
}
/** Hover-revealed copy / edit icons for a user message. */
export function createUserActions(options) {
    const actions = el("div", { className: "msg-actions user-actions" });
    const group = el("div", {
        className: "msg-action-group",
        attrs: { role: "group", "aria-label": "消息操作" },
    });
    group.appendChild(createCopyButton(options.content, "复制提问"));
    group.appendChild(actionButton({
        icon: "edit",
        label: "编辑",
        title: options.canEdit ? "编辑并重发（保留原对话）" : "生成完成后可编辑",
        action: "edit",
        disabled: !options.canEdit,
        onClick: () => options.onEdit(),
    }));
    actions.appendChild(group);
    return actions;
}

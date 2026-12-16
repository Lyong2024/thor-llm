import { brandLogo } from "../../core/brand.js";
import { el } from "../../core/dom.js";
import { renderMarkdown } from "../../core/markdown.js";
import { createAssistantActions, createUserActions } from "./message-actions.js";
import { createReasoningRow } from "./reasoning-row.js";
import { createWebSearchBlock } from "./web-search-block.js";
const assistantViews = new WeakMap();
const SUGGESTIONS = [
    "介绍一下这台车机上的本地模型",
    "帮我写一个 Python 脚本整理日志",
    "解释一下 KV Cache 的作用",
    "把这段文字润色得更简洁",
];
function messageKey(msg, index) {
    if (msg.localKey)
        return `local:${msg.localKey}`;
    if (typeof msg.id === "number")
        return `id:${msg.id}`;
    return `idx:${index}`;
}
/** Update the active streaming assistant node in place without replacing DOM. */
export function patchStreamingAssistant(msg) {
    const view = assistantViews.get(msg);
    if (!view)
        return false;
    view.reasoning?.update(msg.reasoning ?? "", Boolean(msg.pending));
    if (msg.content) {
        if (!view.body) {
            view.body = el("div", { className: "body md" });
            view.node.insertBefore(view.body, view.liveStats ?? null);
            view.content = "";
        }
        if (view.content !== msg.content) {
            view.body.innerHTML = renderMarkdown(msg.content);
            view.content = msg.content;
        }
    }
    if (view.liveStats) {
        const text = liveStatistics(msg.liveStats);
        if (view.liveStats.textContent !== text)
            view.liveStats.textContent = text;
    }
    return true;
}
export function createTranscript(ctx) {
    const { state } = ctx;
    const wrap = el("div", { className: "chat-thread-inner" });
    if (!ctx.isGuest() && state.settings.show_system_message && state.settings.system_prompt.trim()) {
        const card = el("div", { className: "system-prompt-card" });
        card.append(el("div", { className: "system-prompt-label", text: "系统提示词" }), el("div", { className: "system-prompt-body", text: state.settings.system_prompt }));
        wrap.appendChild(card);
    }
    if (ctx.isGuest()) {
        const hero = el("div", { className: "hero" });
        const logo = el("div", { className: "hero-logo" });
        logo.appendChild(brandLogo({ size: 56 }));
        hero.append(logo, el("h1", { text: "有什么可以帮您？" }), el("p", {
            text: state.setupNeeded
                ? "首次使用需要创建管理员账号，完成后即可开始对话。"
                : "登录后开始对话，对话记录与模型配置都保存在车机上。",
        }));
        const chips = el("div", { className: "chips" });
        const cta = el("button", {
            className: "chip hero-cta",
            text: state.setupNeeded ? "开始初始化" : "登录 / 注册",
            attrs: { type: "button" },
        });
        cta.addEventListener("click", ctx.openLogin);
        chips.appendChild(cta);
        hero.appendChild(chips);
        wrap.appendChild(hero);
        return wrap;
    }
    const messages = state.messages;
    if (messages.length === 0) {
        const hero = el("div", { className: "hero" });
        const logo = el("div", { className: "hero-logo" });
        logo.appendChild(brandLogo({ size: 56 }));
        hero.append(logo, el("h1", { text: "有什么可以帮您？" }), el("p", { text: "模型在本机运行；提问、代码与文件都不会离开这台车机。" }));
        const chips = el("div", { className: "chips" });
        for (const text of SUGGESTIONS) {
            const chip = el("button", { className: "chip", text, attrs: { type: "button" } });
            chip.addEventListener("click", () => ctx.fillComposer(text));
            chips.appendChild(chip);
        }
        hero.appendChild(chips);
        wrap.appendChild(hero);
        return wrap;
    }
    const groups = [];
    messages.forEach((msg, index) => {
        const last = groups[groups.length - 1];
        if (msg.role === "assistant" && last && last.msgs[last.msgs.length - 1]?.role === "assistant") {
            last.msgs.push(msg);
            return;
        }
        groups.push({ msgs: [msg], start: index });
    });
    let lastAssistantGroup = -1;
    groups.forEach((group, groupIndex) => {
        if (group.msgs[0]?.role === "assistant")
            lastAssistantGroup = groupIndex;
    });
    groups.forEach((group, groupIndex) => {
        const isLast = groupIndex === lastAssistantGroup;
        const index = group.start;
        if (group.msgs.length > 1) {
            const chosen = Math.min(state.variant.get(index) ?? group.msgs.length - 1, group.msgs.length - 1);
            const node = messageNode(ctx, group.msgs[chosen] ?? group.msgs[0], index, isLast);
            const bar = el("div", { className: "msg-variants" });
            const prev = el("button", {
                className: "mini",
                text: "‹",
                attrs: { type: "button", "aria-label": "上一版" },
            });
            const next = el("button", {
                className: "mini",
                text: "›",
                attrs: { type: "button", "aria-label": "下一版" },
            });
            prev.disabled = chosen === 0;
            next.disabled = chosen === group.msgs.length - 1;
            prev.addEventListener("click", () => {
                state.variant.set(index, chosen - 1);
                ctx.renderThreadOnly();
            });
            next.addEventListener("click", () => {
                state.variant.set(index, chosen + 1);
                ctx.renderThreadOnly();
            });
            bar.append(prev, el("span", { text: `${chosen + 1} / ${group.msgs.length}` }), next);
            node.appendChild(bar);
            wrap.appendChild(node);
            return;
        }
        wrap.appendChild(messageNode(ctx, group.msgs[0], index, isLast));
    });
    return wrap;
}
function messageNode(ctx, msg, index, isLastTurn = false) {
    const { state } = ctx;
    const isError = msg.role === "error";
    const node = el("div", { className: `msg ${msg.role}${isError ? " error" : ""}` });
    if (msg.role === "assistant" && msg.search) {
        node.appendChild(createWebSearchBlock(msg.search));
    }
    let reasoningHandle = null;
    if (msg.role === "assistant" && (msg.pending || msg.reasoning)) {
        const showReasoning = !msg.pending || state.settings.show_thought_in_progress;
        if (showReasoning) {
            const key = messageKey(msg, index);
            reasoningHandle = createReasoningRow({
                text: msg.reasoning ?? "",
                running: Boolean(msg.pending),
                open: state.openReasoning.has(key),
                onToggle: (open) => {
                    if (open)
                        state.openReasoning.add(key);
                    else
                        state.openReasoning.delete(key);
                },
                renderThinkingAsMarkdown: state.settings.render_thinking_as_markdown,
            });
            node.appendChild(reasoningHandle.root);
        }
    }
    let bodyNode = null;
    if (msg.content) {
        const body = el("div", { className: "body" });
        if (msg.role === "assistant") {
            body.classList.add("md");
            body.innerHTML = renderMarkdown(msg.content);
        }
        else if (msg.role === "user") {
            if (state.settings.render_user_content_as_markdown) {
                body.classList.add("md");
                body.innerHTML = renderMarkdown(msg.content);
            }
            else {
                body.classList.add("plain");
                body.textContent = msg.content;
            }
        }
        else {
            body.textContent = msg.content;
        }
        node.appendChild(body);
        bodyNode = body;
    }
    if (msg.role === "user") {
        node.appendChild(createUserActions({
            content: msg.content,
            canEdit: Boolean(msg.id),
            onEdit: () => startBranchEdit(ctx, node, msg),
        }));
    }
    let liveStatsNode = null;
    if (msg.role === "assistant" && msg.pending && state.settings.show_message_stats) {
        liveStatsNode = el("div", {
            className: "msg-live-stats",
            text: liveStatistics(msg.liveStats),
            attrs: { role: "status", "aria-live": "polite" },
        });
        node.appendChild(liveStatsNode);
    }
    if (msg.role === "assistant") {
        if (!msg.pending) {
            node.appendChild(createAssistantActions({
                content: msg.content,
                stats: state.settings.show_message_stats ? statistics(msg.timings) : "",
                showRegenerate: isLastTurn,
                busy: state.busy,
                onRegenerate: () => void ctx.regenerate(),
            }));
        }
        assistantViews.set(msg, {
            node,
            reasoning: reasoningHandle,
            body: bodyNode,
            liveStats: liveStatsNode,
            content: msg.content ?? "",
        });
    }
    return node;
}
function startBranchEdit(ctx, node, msg) {
    const editor = el("div", { className: "branch-edit" });
    const area = el("textarea", { className: "control", attrs: { rows: "3" } });
    area.value = msg.content;
    const row = el("div", { className: "row" });
    const save = el("button", {
        className: "btn btn-primary",
        text: "保存并重发",
        attrs: { type: "button" },
    });
    const cancel = el("button", {
        className: "btn btn-secondary",
        text: "取消",
        attrs: { type: "button" },
    });
    row.append(save, cancel);
    editor.append(area, row);
    node.replaceChildren(editor);
    area.focus();
    area.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
            event.preventDefault();
            ctx.renderThreadOnly();
        }
    });
    cancel.addEventListener("click", () => ctx.renderThreadOnly());
    save.addEventListener("click", () => {
        const content = area.value.trim();
        if (!content)
            return;
        void ctx.branchFrom(msg, content);
    });
}
function liveStatistics(stats) {
    const tokens = Number(stats?.tokens ?? 0);
    const tps = Number(stats?.tok_s ?? 0);
    if (!stats || tokens <= 0)
        return "正在生成…";
    const parts = ["生成中"];
    if (tps > 0)
        parts.push(`${tps.toFixed(1)} tok/s`);
    parts.push(`${tokens} tok`);
    return parts.join(" · ");
}
function statistics(timings) {
    if (!timings)
        return "";
    const parts = [];
    const predicted = Number(timings.predicted_n ?? 0);
    const ms = Number(timings.predicted_ms ?? 0);
    if (predicted > 0 && ms > 0) {
        parts.push(`${(predicted / (ms / 1000)).toFixed(1)} tok/s`);
        parts.push(`${predicted} tok`);
    }
    const promptTokens = Number(timings.prompt_n ?? 0);
    if (promptTokens > 0)
        parts.push(`prompt ${promptTokens}`);
    return parts.join(" · ");
}

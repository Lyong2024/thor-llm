import { el, frag } from "../../../core/dom.js";
import { DEFAULT_SETTINGS } from "../../../core/settings.js";
import { button } from "../../button.js";
import { fieldControl, group, numberField, sectionHead, selectField, setNum, toggleRow, } from "../controls.js";
import { PRESETS } from "../shared.js";
import { buildStopWordsEditor } from "../stop-words.js";
export function buildSamplingSection(ctx) {
    const presetNote = el("span", {
        className: "sm-preset-note",
        text: "预设只填入参数，点击保存后生效。",
    });
    const presetActions = el("div", { className: "sm-preset-actions" });
    for (const preset of PRESETS) {
        const presetBtn = button({
            label: preset.name,
            variant: "secondary",
            size: "sm",
            title: preset.hint,
        });
        presetBtn.addEventListener("click", () => {
            for (const [key, value] of Object.entries(preset.values)) {
                if (typeof value === "number")
                    setNum(ctx, key, value);
            }
            ctx.syncAll();
            presetNote.textContent = `${preset.name}：${preset.hint}`;
            ctx.refreshDirty();
        });
        presetActions.appendChild(presetBtn);
    }
    const resetBtn = button({
        label: "恢复默认",
        variant: "ghost",
        size: "sm",
        title: "恢复本节全部参数为默认值",
    });
    resetBtn.addEventListener("click", () => {
        ctx.draft = {
            ...ctx.draft,
            temperature: DEFAULT_SETTINGS.temperature,
            top_p: DEFAULT_SETTINGS.top_p,
            top_k: DEFAULT_SETTINGS.top_k,
            min_p: DEFAULT_SETTINGS.min_p,
            repeat_penalty: DEFAULT_SETTINGS.repeat_penalty,
            repeat_last_n: DEFAULT_SETTINGS.repeat_last_n,
            presence_penalty: DEFAULT_SETTINGS.presence_penalty,
            frequency_penalty: DEFAULT_SETTINGS.frequency_penalty,
            dynatemp_range: DEFAULT_SETTINGS.dynatemp_range,
            dynatemp_exponent: DEFAULT_SETTINGS.dynatemp_exponent,
            xtc_probability: DEFAULT_SETTINGS.xtc_probability,
            xtc_threshold: DEFAULT_SETTINGS.xtc_threshold,
            typ_p: DEFAULT_SETTINGS.typ_p,
            dry_multiplier: DEFAULT_SETTINGS.dry_multiplier,
            dry_base: DEFAULT_SETTINGS.dry_base,
            dry_allowed_length: DEFAULT_SETTINGS.dry_allowed_length,
            dry_penalty_last_n: DEFAULT_SETTINGS.dry_penalty_last_n,
            max_tokens: DEFAULT_SETTINGS.max_tokens,
            seed: DEFAULT_SETTINGS.seed,
            stop: [...DEFAULT_SETTINGS.stop],
            samplers: DEFAULT_SETTINGS.samplers,
            backend_sampling: DEFAULT_SETTINGS.backend_sampling,
            thinking: DEFAULT_SETTINGS.thinking,
            reasoning_effort: DEFAULT_SETTINGS.reasoning_effort,
        };
        ctx.syncAll();
        presetNote.textContent = "已恢复默认采样参数，点击保存后生效。";
        ctx.refreshDirty();
    });
    presetActions.appendChild(resetBtn);
    const basicGrid = el("div", { className: "sm-grid" }, numberField(ctx, "Temperature", "temperature", {
        step: 0.01,
        min: 0,
        hint: "越高越随机；0 为确定性输出。",
    }), numberField(ctx, "Top P", "top_p", { step: 0.01, min: 0, max: 1, hint: "核采样累积概率阈值。" }), numberField(ctx, "Top K", "top_k", {
        integer: true,
        min: 0,
        max: 1000,
        hint: "每步仅从概率最高的 K 个 token 采样。",
    }), numberField(ctx, "Min P", "min_p", {
        step: 0.01,
        min: 0,
        max: 1,
        hint: "低于最大概率该比例的 token 被过滤。",
    }), numberField(ctx, "重复惩罚", "repeat_penalty", {
        step: 0.01,
        min: 0.5,
        max: 2,
        hint: "大于 1 会降低已出现 token 的概率。",
    }), numberField(ctx, "惩罚窗口", "repeat_last_n", {
        integer: true,
        min: 0,
        max: 4096,
        hint: "重复惩罚回看的 token 数，0 表示禁用。",
    }), numberField(ctx, "Presence Penalty", "presence_penalty", {
        step: 0.01,
        hint: "出现过的 token 一概施加惩罚。",
    }), numberField(ctx, "Frequency Penalty", "frequency_penalty", {
        step: 0.01,
        hint: "按出现频率施加惩罚。",
    }), numberField(ctx, "最大输出 token", "max_tokens", {
        integer: true,
        min: 0,
        hint: "单次回复最大生成 token 数。",
    }), numberField(ctx, "Seed", "seed", {
        integer: true,
        min: -1,
        hint: "-1 表示每次随机。",
    }));
    const samplersControl = el("input", {
        className: "control sm-textarea-mono",
        attrs: {
            type: "text",
            name: "samplers",
            placeholder: "top_k;typ_p;top_p;min_p;temperature",
            autocomplete: "off",
            spellcheck: "false",
        },
    });
    samplersControl.value = ctx.draft.samplers;
    samplersControl.addEventListener("input", () => {
        ctx.draft.samplers = samplersControl.value;
        ctx.refreshDirty();
    });
    ctx.syncers.push(() => {
        samplersControl.value = ctx.draft.samplers;
    });
    const samplersField = fieldControl("Samplers（采样器顺序）", samplersControl, "用分号分隔的采样器链。");
    samplersField.classList.add("sm-span-all");
    const advancedGrid = el("div", { className: "sm-grid" }, numberField(ctx, "Dynamic Temp Range", "dynatemp_range", {
        step: 0.01,
        min: 0,
        hint: "动态温度范围，0 表示关闭。",
    }), numberField(ctx, "Dynamic Temp Exponent", "dynatemp_exponent", {
        step: 0.01,
        min: 0,
        hint: "动态温度曲线的指数。",
    }), numberField(ctx, "XTC Probability", "xtc_probability", {
        step: 0.01,
        min: 0,
        max: 1,
        hint: "XTC 触发概率，0 表示关闭。",
    }), numberField(ctx, "XTC Threshold", "xtc_threshold", {
        step: 0.01,
        min: 0,
        max: 1,
        hint: "低于该概率的 token 会被移除。",
    }), numberField(ctx, "Typical P", "typ_p", {
        step: 0.01,
        min: 0,
        max: 1,
        hint: "Typical 采样阈值，1 表示关闭。",
    }), numberField(ctx, "DRY Multiplier", "dry_multiplier", {
        step: 0.01,
        min: 0,
        hint: "DRY 重复惩罚强度，0 表示关闭。",
    }), numberField(ctx, "DRY Base", "dry_base", {
        step: 0.01,
        min: 1,
        hint: "DRY 重复序列指数增长的底数。",
    }), numberField(ctx, "DRY Allowed Length", "dry_allowed_length", {
        integer: true,
        min: 0,
        hint: "允许重复的序列长度上限。",
    }), numberField(ctx, "DRY Penalty Last N", "dry_penalty_last_n", {
        integer: true,
        min: 0,
        max: 4096,
        hint: "DRY 惩罚作用的最近 token 数（0–4096），默认 4096。",
    }), samplersField);
    const effortSelect = selectField(ctx, "推理强度", [
        { value: "low", label: "低（low）" },
        { value: "high", label: "高（high）" },
        { value: "xhigh", label: "极高（xhigh）" },
    ], () => ctx.draft.reasoning_effort, (value) => {
        ctx.draft.reasoning_effort = value === "low" || value === "xhigh" ? value : "high";
    }, "控制模型思考的深度与 token 预算。");
    return frag(sectionHead("采样与惩罚", "本地引擎的生成参数；保存后下一条消息生效。"), group("预设", "快速填入一组常用采样参数。", el("div", { className: "sm-presets" }, presetNote, presetActions)), group("基础采样", null, basicGrid), group("高级采样", "Dynamic Temperature、XTC、Typical P 与 DRY 重复惩罚。", advancedGrid), group("思考与停止", null, el("div", { className: "sm-toggle-list" }, toggleRow(ctx, "启用深度思考", "thinking", "关闭后模型不输出思考过程。"), toggleRow(ctx, "后端采样", "backend_sampling", "由后端引擎执行采样链（需引擎支持）。")), effortSelect.wrapper, buildStopWordsEditor(ctx)));
}

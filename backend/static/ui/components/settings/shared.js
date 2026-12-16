import { DEFAULT_SETTINGS, normalizeSettings } from "../../core/settings.js";
export const SETTING_KEYS = Object.keys(DEFAULT_SETTINGS);
export const PROVIDER_LABELS = {
    tavily: "Tavily",
    brave: "Brave",
    exa: "Exa",
    bocha: "博查",
    custom: "自定义 MCP",
};
export const PRESETS = [
    {
        name: "精确",
        hint: "低温度、窄采样，适合代码与事实问答",
        values: {
            temperature: 0.2,
            top_p: 0.9,
            top_k: 20,
            min_p: 0.05,
            repeat_penalty: 1.05,
            presence_penalty: 0,
            frequency_penalty: 0,
        },
    },
    {
        name: "平衡",
        hint: "默认设置，日常对话",
        values: {
            temperature: 0.6,
            top_p: 0.95,
            top_k: 40,
            min_p: 0,
            repeat_penalty: 1.05,
            presence_penalty: 0,
            frequency_penalty: 0,
        },
    },
    {
        name: "创造",
        hint: "高温度、宽采样，适合写作与头脑风暴",
        values: {
            temperature: 0.9,
            top_p: 0.98,
            top_k: 80,
            min_p: 0.02,
            repeat_penalty: 1.1,
            presence_penalty: 0.3,
            frequency_penalty: 0.2,
        },
    },
];
export function providerLabel(provider) {
    return PROVIDER_LABELS[provider] ?? provider;
}
export function errorText(error) {
    return error instanceof Error ? error.message : "未知错误";
}
export function cloneSettings(settings) {
    return { ...settings, stop: [...settings.stop] };
}
export function sameValue(key, a, b) {
    if (key === "stop") {
        return a.stop.length === b.stop.length && a.stop.every((item, index) => item === b.stop[index]);
    }
    const av = a[key];
    const bv = b[key];
    return av === bv;
}
export function validateCustomJson(text) {
    const trimmed = text.trim();
    if (!trimmed)
        return "";
    let parsed;
    try {
        parsed = JSON.parse(trimmed);
    }
    catch {
        return "不是合法的 JSON";
    }
    if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
        return "必须是 JSON 对象（{ ... }）";
    }
    return "";
}
export function mergeSettings(base, raw) {
    const defaults = DEFAULT_SETTINGS;
    const picked = {};
    for (const key of SETTING_KEYS) {
        if (!(key in raw))
            continue;
        const value = raw[key];
        if (key === "stop") {
            if (Array.isArray(value)) {
                picked.stop = value
                    .filter((item) => typeof item === "string")
                    .map((item) => item.trim())
                    .filter(Boolean)
                    .slice(0, 8);
            }
            continue;
        }
        if (key === "reasoning_effort") {
            if (value === "low" || value === "high" || value === "xhigh")
                picked.reasoning_effort = value;
            continue;
        }
        if (typeof value === typeof defaults[key])
            picked[key] = value;
    }
    return normalizeSettings({ ...base, ...picked });
}

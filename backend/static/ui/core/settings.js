import { api } from "./api.js";
export const DEFAULT_SETTINGS = {
    system_prompt: "",
    temperature: 0.6,
    top_p: 0.95,
    top_k: 40,
    min_p: 0.0,
    repeat_penalty: 1.05,
    repeat_last_n: 64,
    max_tokens: 4096,
    seed: -1,
    stop: [],
    provider_id: 0,
    presence_penalty: 0.0,
    frequency_penalty: 0.0,
    thinking: true,
    reasoning_effort: "high",
    stream: true,
    search_enabled: false,
    search_mode: "random",
    dynatemp_range: 0.0,
    dynatemp_exponent: 1.0,
    xtc_probability: 0.0,
    xtc_threshold: 0.1,
    typ_p: 1.0,
    dry_multiplier: 0.0,
    dry_base: 1.75,
    dry_allowed_length: 2,
    dry_penalty_last_n: 4096,
    samplers: "top_k;typ_p;top_p;min_p;temperature",
    backend_sampling: false,
    custom_json: "",
    show_system_message: true,
    paste_long_text_to_file_len: 2500,
    send_on_enter: true,
    show_message_stats: true,
    show_thought_in_progress: true,
    render_user_content_as_markdown: true,
    render_thinking_as_markdown: true,
    full_height_code_blocks: false,
    disable_auto_scroll: false,
    always_show_sidebar_on_desktop: false,
    show_raw_model_names: false,
    show_model_quantization: true,
    show_model_tags: true,
    show_build_version: false,
    custom_css: "",
};
export const SETTINGS_EVENT = "thor:settings-changed";
export function normalizeSettings(raw) {
    const merged = { ...DEFAULT_SETTINGS, ...(raw ?? {}) };
    merged.stop = Array.isArray(merged.stop) ? merged.stop.map((item) => String(item)).filter(Boolean) : [];
    if (merged.reasoning_effort !== "low" && merged.reasoning_effort !== "high" && merged.reasoning_effort !== "xhigh") {
        merged.reasoning_effort = "high";
    }
    if (merged.search_mode !== "random" && merged.search_mode !== "merge") {
        merged.search_mode = "random";
    }
    const dryLast = Number(merged.dry_penalty_last_n);
    merged.dry_penalty_last_n =
        Number.isFinite(dryLast) && dryLast >= 0 && dryLast <= 4096 ? Math.trunc(dryLast) : 4096;
    return merged;
}
export async function loadSettings() {
    try {
        const raw = await api("/api/ui/settings");
        return normalizeSettings(raw);
    }
    catch {
        return normalizeSettings(null);
    }
}
export async function saveSettings(patch) {
    const saved = normalizeSettings(await api("/api/ui/settings", { method: "PUT", body: patch }));
    applyCustomCss(saved);
    if (typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent(SETTINGS_EVENT, { detail: saved }));
    }
    return saved;
}
export function dispatchSettings(settings) {
    applyCustomCss(settings);
    if (typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent(SETTINGS_EVENT, { detail: settings }));
    }
}
/** Inject the user's custom CSS as a single <style> element. */
export function applyCustomCss(settings) {
    if (typeof document === "undefined")
        return;
    let node = document.getElementById("thor-custom-css");
    const css = (settings.custom_css ?? "").trim();
    if (!css) {
        node?.remove();
        return;
    }
    if (!node) {
        node = document.createElement("style");
        node.id = "thor-custom-css";
        document.head.appendChild(node);
    }
    node.textContent = css;
}

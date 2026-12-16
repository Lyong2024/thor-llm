const STORAGE_KEY = "thor-llm.theme";
const DARK_QUERY = "(prefers-color-scheme: dark)";
let preference = "system";
let mediaQuery = null;
function isTheme(value) {
    return value === "light" || value === "dark" || value === "system";
}
function resolve() {
    if (preference === "system") {
        return typeof window.matchMedia === "function" && window.matchMedia(DARK_QUERY).matches
            ? "dark"
            : "light";
    }
    return preference;
}
function apply() {
    const theme = resolve();
    document.documentElement.dataset["theme"] = theme;
    document.documentElement.style.colorScheme = theme;
}
export function initTheme() {
    let stored = null;
    try {
        stored = localStorage.getItem(STORAGE_KEY);
    }
    catch {
        stored = null;
    }
    preference = isTheme(stored) ? stored : "system";
    if (!mediaQuery && typeof window.matchMedia === "function") {
        mediaQuery = window.matchMedia(DARK_QUERY);
        mediaQuery.addEventListener("change", () => {
            if (preference === "system")
                apply();
        });
    }
    apply();
}
export function currentTheme() {
    return preference;
}
export function effectiveTheme() {
    return resolve();
}
export function setTheme(next) {
    preference = isTheme(next) ? next : "system";
    try {
        localStorage.setItem(STORAGE_KEY, preference);
    }
    catch {
        /* storage unavailable, keep session preference */
    }
    apply();
    return preference;
}
export function toggleTheme() {
    preference = resolve() === "dark" ? "light" : "dark";
    try {
        localStorage.setItem(STORAGE_KEY, preference);
    }
    catch {
        /* storage unavailable, keep session preference */
    }
    apply();
    return preference;
}

export type Theme = "light" | "dark" | "system";

const STORAGE_KEY = "thor-llm.theme";
const DARK_QUERY = "(prefers-color-scheme: dark)";

let preference: Theme = "system";
let mediaQuery: MediaQueryList | null = null;

function isTheme(value: string | null): value is Theme {
  return value === "light" || value === "dark" || value === "system";
}

function resolve(): "light" | "dark" {
  if (preference === "system") {
    return typeof window.matchMedia === "function" && window.matchMedia(DARK_QUERY).matches
      ? "dark"
      : "light";
  }
  return preference;
}

function apply(): void {
  const theme = resolve();
  document.documentElement.dataset["theme"] = theme;
  document.documentElement.style.colorScheme = theme;
}

export function initTheme(): void {
  let stored: string | null = null;
  try {
    stored = localStorage.getItem(STORAGE_KEY);
  } catch {
    stored = null;
  }
  preference = isTheme(stored) ? stored : "system";

  if (!mediaQuery && typeof window.matchMedia === "function") {
    mediaQuery = window.matchMedia(DARK_QUERY);
    mediaQuery.addEventListener("change", () => {
      if (preference === "system") apply();
    });
  }
  apply();
}

export function currentTheme(): Theme {
  return preference;
}

export function effectiveTheme(): "light" | "dark" {
  return resolve();
}

export function setTheme(next: Theme): Theme {
  preference = isTheme(next) ? next : "system";
  try {
    localStorage.setItem(STORAGE_KEY, preference);
  } catch {
    /* storage unavailable, keep session preference */
  }
  apply();
  return preference;
}

export function toggleTheme(): Theme {
  preference = resolve() === "dark" ? "light" : "dark";
  try {
    localStorage.setItem(STORAGE_KEY, preference);
  } catch {
    /* storage unavailable, keep session preference */
  }
  apply();
  return preference;
}

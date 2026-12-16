const FALLBACK = {
    preset: "deepseek",
    label: "DeepSeek",
    version: "default",
    logo_url: "/brand/logo",
    icon_url: "/brand/icon",
};
let current = { ...FALLBACK };
let loading = null;
export function branding() {
    return current;
}
function syncIconLink() {
    let link = document.querySelector('link[rel="icon"]');
    if (!link) {
        link = document.createElement("link");
        link.rel = "icon";
        document.head.appendChild(link);
    }
    link.removeAttribute("type");
    link.href = current.icon_url;
}
export async function initBranding() {
    if (!loading) {
        loading = (async () => {
            try {
                const response = await fetch("/api/branding", {
                    credentials: "same-origin",
                    cache: "no-store",
                });
                if (response.ok) {
                    const data = (await response.json());
                    if (typeof data.logo_url === "string" && typeof data.icon_url === "string") {
                        current = {
                            ...FALLBACK,
                            ...data,
                            preset: String(data.preset ?? FALLBACK.preset),
                            label: String(data.label ?? FALLBACK.label),
                            version: String(data.version ?? "default"),
                        };
                    }
                }
            }
            catch {
                /* keep fallback; backend still serves /brand/logo and /brand/icon */
            }
            syncIconLink();
            return current;
        })();
    }
    return loading;
}
export function refreshBranding() {
    loading = null;
    return initBranding();
}
/** Render the administrator-configured logo (preset SVG or uploaded image). */
export function brandLogo(options = {}) {
    const size = options.size ?? 24;
    const img = document.createElement("img");
    img.className = `brand-logo${options.className ? ` ${options.className}` : ""}`;
    img.src = current.logo_url;
    img.alt = options.alt ?? current.label;
    img.draggable = false;
    img.loading = "eager";
    img.decoding = "async";
    img.style.height = `${size}px`;
    img.style.width = "auto";
    img.style.maxWidth = `${Math.max(size * 2, 32)}px`;
    img.style.objectFit = "contain";
    return img;
}
export function brandLockup(size = 22) {
    const wrap = document.createElement("span");
    wrap.className = "brand-lockup";
    wrap.append(brandLogo({ size }));
    const name = document.createElement("span");
    name.className = "brand-lockup-name";
    wrap.append(name);
    return wrap;
}
/** Backward-compatible alias used by older call sites. */
export const whaleLogo = brandLogo;

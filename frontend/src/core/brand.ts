export interface BrandingInfo {
  preset: string;
  label: string;
  version: string;
  logo_url: string;
  icon_url: string;
  updated_at?: string | null;
}

const FALLBACK: BrandingInfo = {
  preset: "deepseek",
  label: "DeepSeek",
  version: "default",
  logo_url: "/brand/logo",
  icon_url: "/brand/icon",
};

let current: BrandingInfo = { ...FALLBACK };
let loading: Promise<BrandingInfo> | null = null;

export function branding(): BrandingInfo {
  return current;
}

function syncIconLink(): void {
  let link = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
  if (!link) {
    link = document.createElement("link");
    link.rel = "icon";
    document.head.appendChild(link);
  }
  link.removeAttribute("type");
  link.href = current.icon_url;
}

export async function initBranding(): Promise<BrandingInfo> {
  if (!loading) {
    loading = (async () => {
      try {
        const response = await fetch("/api/branding", {
          credentials: "same-origin",
          cache: "no-store",
        });
        if (response.ok) {
          const data = (await response.json()) as Partial<BrandingInfo>;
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
      } catch {
        /* keep fallback; backend still serves /brand/logo and /brand/icon */
      }
      syncIconLink();
      return current;
    })();
  }
  return loading;
}

export function refreshBranding(): Promise<BrandingInfo> {
  loading = null;
  return initBranding();
}

export interface BrandLogoOptions {
  size?: number;
  className?: string;
  alt?: string;
}

/** Render the administrator-configured logo (preset SVG or uploaded image). */
export function brandLogo(options: BrandLogoOptions = {}): HTMLImageElement {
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

export function brandLockup(size = 22): HTMLElement {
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

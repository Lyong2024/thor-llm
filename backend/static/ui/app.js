import { ApiError, api, setUnauthorizedHandler } from "./core/api.js";
import { clear, el, icon } from "./core/dom.js";
import { can, getConfig, getMe, setConfig, setMe } from "./core/store.js";
import { registerServiceWorker } from "./core/pwa.js";
import { initTheme } from "./core/theme.js";
import { initBranding } from "./core/brand.js";
import { button } from "./components/button.js";
import { emptyState, skeleton } from "./components/empty.js";
import { toast } from "./components/toast.js";
import { mountShell } from "./shell.js";
import routes from "./routes.js";
const root = (() => {
    const node = document.getElementById("app");
    if (!node)
        throw new Error("missing #app element");
    return node;
})();
const routeList = routes;
let shell = null;
let controller = null;
let renderToken = 0;
let activeRoute = null;
function normalize(path) {
    return path.replace(/^#?\/*/, "").replace(/\/+$/, "").split("?")[0] ?? "";
}
function firstAllowed() {
    return routeList.find((route) => can(route.permission));
}
function navigate(path, options = {}) {
    const target = `#/${normalize(path)}`;
    if (options.replace) {
        history.replaceState(null, "", target);
        void render();
        return;
    }
    if (window.location.hash === target) {
        void render();
        return;
    }
    window.location.hash = target;
}
async function render() {
    if (!shell)
        return;
    const outlet = shell.outlet;
    const token = ++renderToken;
    controller?.abort();
    const local = new AbortController();
    controller = local;
    let requested = normalize(window.location.hash).split("?")[0] ?? "";
    let route = routeList.find((item) => normalize(item.path) === requested);
    if (!route) {
        const fallback = firstAllowed();
        if (!fallback) {
            activeRoute = null;
            clear(outlet);
            outlet.appendChild(emptyState({
                title: "暂无可用页面",
                hint: "当前账号没有可访问的控制台栏目。",
                icon: "shield",
            }));
            return;
        }
        if (!requested) {
            navigate(fallback.path, { replace: true });
            return;
        }
        route = fallback;
        history.replaceState(null, "", `#/${normalize(fallback.path)}`);
    }
    else if (!can(route.permission)) {
        toast("没有访问该页面的权限", "danger");
        const fallback = firstAllowed();
        if (!fallback) {
            clear(outlet);
            outlet.appendChild(emptyState({ title: "无权访问", hint: "请联系管理员分配权限。", icon: "shield" }));
            return;
        }
        if (normalize(fallback.path) === normalize(route.path))
            return;
        route = fallback;
        history.replaceState(null, "", `#/${normalize(fallback.path)}`);
    }
    activeRoute = route;
    const currentRoute = route;
    const config = getConfig() ?? { site_name: "Thor LLM", registration_open: false };
    const me = getMe();
    if (!me) {
        window.location.replace("/");
        return;
    }
    shell.setActive(currentRoute.path);
    document.title = `${currentRoute.label} · ${config.site_name}`;
    clear(outlet);
    const loading = el("div", { className: "page-loading" });
    loading.append(skeleton({ height: 26, width: "220px" }), skeleton({ height: 96 }), skeleton({ height: 280 }));
    outlet.appendChild(loading);
    const ctx = {
        me,
        config,
        route: currentRoute,
        outlet,
        signal: local.signal,
        navigate,
        refresh: render,
    };
    try {
        const result = await currentRoute.render(ctx);
        if (token !== renderToken || local.signal.aborted)
            return;
        if (result instanceof Node) {
            clear(outlet);
            outlet.appendChild(result);
        }
        else {
            loading.remove();
            const first = outlet.firstElementChild;
            if (!first)
                outlet.appendChild(emptyState({ title: "页面为空", hint: "该栏目尚未实现。" }));
        }
    }
    catch (error) {
        if (local.signal.aborted)
            return;
        if (token !== renderToken)
            return;
        const message = error instanceof Error ? error.message : "未知错误";
        clear(outlet);
        const failure = el("div", { className: "page-error" });
        failure.appendChild(icon("alert", { size: 24 }));
        failure.appendChild(el("h2", { text: "页面加载失败" }));
        failure.appendChild(el("p", { text: message }));
        failure.appendChild(button({
            label: "重试",
            icon: "refresh",
            variant: "secondary",
            onClick: () => void render(),
        }));
        outlet.appendChild(failure);
    }
}
async function logout() {
    try {
        await api("/api/ui/logout", { method: "POST" });
    }
    catch {
        /* session already gone */
    }
    window.location.replace("/");
}
async function boot() {
    initTheme();
    registerServiceWorker();
    await initBranding();
    setUnauthorizedHandler(() => {
        window.location.replace("/");
    });
    let me;
    try {
        me = await api("/api/ui/me");
    }
    catch (error) {
        if (error instanceof ApiError && error.status === 401) {
            window.location.replace("/");
            return;
        }
        const message = error instanceof Error ? error.message : "无法加载账号信息";
        clear(root);
        root.appendChild(el("div", { className: "page-error", text: message }));
        return;
    }
    let config;
    try {
        config = await api("/api/ui/config/public");
    }
    catch (error) {
        if (error instanceof ApiError && error.status === 401) {
            window.location.replace("/");
            return;
        }
        config = { site_name: "Thor LLM", registration_open: false };
    }
    setMe(me);
    setConfig(config);
    shell = mountShell(root, { me, routes: routeList, onNavigate: navigate, onLogout: logout });
    window.addEventListener("hashchange", () => void render());
    await render();
}
void boot();

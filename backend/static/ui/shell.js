import { brandLogo } from "./core/brand.js";
import { clear, el, icon } from "./core/dom.js";
import { can, getConfig, setMe as setStoreMe } from "./core/store.js";
import { effectiveTheme, toggleTheme } from "./core/theme.js";
import { dropdown } from "./components/dropdown.js";
import { iconButton } from "./components/button.js";
function normalize(path) {
    return path.replace(/^#?\/*/, "").replace(/\/+$/, "");
}
export function mountShell(root, options) {
    clear(root);
    setStoreMe(options.me);
    const siteName = getConfig()?.site_name || "Thor LLM";
    let activePath = "";
    const entries = [];
    const shell = el("div", { className: "shell" });
    const backdrop = el("div", { className: "shell-backdrop" });
    const sidebar = el("aside", { className: "sidebar" });
    const brand = el("a", {
        className: "brand brand-lockup",
        attrs: {
            href: "/",
            "aria-label": `${siteName} 返回对话首页`,
            title: "返回对话首页",
        },
    });
    brand.append(brandLogo({ size: 22 }), el("span", { className: "brand-lockup-name", text: siteName }));
    brand.addEventListener("click", (event) => {
        event.preventDefault();
        closeDrawer();
        window.location.href = "/";
    });
    sidebar.appendChild(brand);
    const nav = el("nav", { className: "nav", attrs: { "aria-label": "控制台导航" } });
    sidebar.appendChild(nav);
    const version = getConfig()?.gateway_version;
    if (version) {
        sidebar.appendChild(el("div", { className: "sidebar-foot", text: `v${version}` }));
    }
    const main = el("div", { className: "main" });
    const topbar = el("header", { className: "topbar" });
    const menuButton = iconButton({
        icon: "menu",
        label: "打开菜单",
        onClick: () => shell.classList.toggle("drawer-open"),
    });
    menuButton.classList.add("menu-button");
    const crumb = el("div", { className: "breadcrumb" });
    crumb.appendChild(el("span", { className: "breadcrumb-root", text: "控制台" }));
    crumb.appendChild(el("span", { className: "breadcrumb-sep", attrs: { "aria-hidden": "true" } }, "/"));
    const crumbCurrent = el("strong", { className: "breadcrumb-current", text: "" });
    crumb.appendChild(crumbCurrent);
    const topActions = el("div", { className: "top-actions" });
    const themeButton = el("button", {
        className: "btn btn-ghost btn-square top-icon",
        attrs: { type: "button" },
    });
    function paintThemeButton() {
        clear(themeButton);
        const dark = effectiveTheme() === "dark";
        themeButton.appendChild(icon(dark ? "sun" : "moon", { size: 16 }));
        const label = dark ? "切换到浅色主题" : "切换到深色主题";
        themeButton.setAttribute("aria-label", label);
        themeButton.setAttribute("title", label);
    }
    paintThemeButton();
    themeButton.addEventListener("click", () => {
        toggleTheme();
        paintThemeButton();
    });
    topActions.appendChild(themeButton);
    const userTrigger = el("button", { className: "user-trigger", attrs: { type: "button" } });
    const avatar = el("span", { className: "avatar", text: "" });
    const userName = el("span", { className: "user-name", text: "" });
    userTrigger.append(avatar, userName, icon("chevronDown", { size: 14 }));
    const userMenu = dropdown({
        trigger: userTrigger,
        align: "left",
        items: [
            {
                label: "对话",
                icon: "chat",
                onSelect: () => {
                    window.location.href = "/";
                },
            },
            {
                label: "设置",
                icon: "settings",
                onSelect: () => {
                    window.location.href = "/dashboard#/settings";
                },
            },
            { separator: true },
            { label: "退出", icon: "logout", danger: true, onSelect: () => options.onLogout() },
        ],
    });
    const userFoot = el("div", { className: "sidebar-user" });
    userFoot.appendChild(userMenu);
    sidebar.appendChild(userFoot);
    topbar.append(menuButton, crumb, el("div", { className: "spacer" }), topActions);
    const outlet = el("main", { className: "outlet" });
    main.append(topbar, outlet);
    shell.append(backdrop, sidebar, main);
    root.appendChild(shell);
    backdrop.addEventListener("click", () => shell.classList.remove("drawer-open"));
    function closeDrawer() {
        shell.classList.remove("drawer-open");
    }
    function paintUser(me) {
        avatar.textContent = (me.username[0] ?? "?").toUpperCase();
        userName.textContent = me.username;
        userTrigger.setAttribute("aria-label", `${me.username} 菜单`);
    }
    function buildNav() {
        clear(nav);
        entries.length = 0;
        const groups = new Map();
        for (const route of options.routes) {
            if (!can(route.permission))
                continue;
            const key = route.group ?? "";
            const list = groups.get(key);
            if (list)
                list.push(route);
            else
                groups.set(key, [route]);
        }
        for (const [groupName, routes] of groups) {
            const section = el("div", { className: "nav-group" });
            if (groupName)
                section.appendChild(el("div", { className: "nav-title", text: groupName }));
            for (const route of routes) {
                const path = normalize(route.path);
                const link = el("a", {
                    className: "nav-item",
                    attrs: { href: `#/${path}`, "data-path": path },
                });
                link.appendChild(icon(route.icon, { size: 18 }));
                link.appendChild(el("span", { text: route.label }));
                link.addEventListener("click", (event) => {
                    event.preventDefault();
                    closeDrawer();
                    options.onNavigate(path);
                });
                section.appendChild(link);
                entries.push({ path, node: link });
            }
            nav.appendChild(section);
        }
    }
    function setActive(path) {
        activePath = normalize(path);
        for (const entry of entries) {
            const active = entry.path === activePath;
            entry.node.classList.toggle("is-active", active);
            if (active)
                entry.node.setAttribute("aria-current", "page");
            else
                entry.node.removeAttribute("aria-current");
        }
        const route = options.routes.find((item) => normalize(item.path) === activePath);
        crumbCurrent.textContent = route?.label ?? "";
    }
    function setMe(me) {
        setStoreMe(me);
        options.me = me;
        paintUser(me);
        buildNav();
        setActive(activePath);
    }
    paintUser(options.me);
    buildNav();
    setActive(activePath);
    return { outlet, setActive, setMe };
}

import { can } from "./core/store.js";
import { render as adminKeys } from "./pages/admin-keys.js";
import { render as adminModel } from "./pages/admin-model.js";
import { render as adminOverview } from "./pages/admin-overview.js";
import { render as adminRoles } from "./pages/admin-roles.js";
import { render as adminUsers } from "./pages/admin-users.js";
import { render as settings } from "./pages/settings.js";
import { render as usage } from "./pages/usage.js";
import { render as userKeys } from "./pages/user-keys.js";
import { render as userModel } from "./pages/user-model.js";
import { render as userOverview } from "./pages/user-overview.js";
import { render as userSearch } from "./pages/user-search.js";
const routes = [
    {
        path: "#/overview",
        label: "概览",
        icon: "dashboard",
        group: "总览",
        render: (ctx) => (can("users.read") ? adminOverview(ctx) : userOverview(ctx)),
    },
    {
        path: "#/usage",
        label: "使用量",
        icon: "activity",
        group: "总览",
        render: usage,
    },
    {
        path: "#/users",
        label: "用户",
        icon: "users",
        group: "管理",
        permission: "users.read",
        render: adminUsers,
    },
    {
        path: "#/roles",
        label: "角色",
        icon: "shield",
        group: "管理",
        permission: "roles.manage",
        render: adminRoles,
    },
    {
        path: "#/keys",
        label: "API 密钥",
        icon: "key",
        group: "账号",
        render: (ctx) => (can("users.read") ? adminKeys(ctx) : userKeys(ctx)),
    },
    {
        path: "#/model",
        label: "本地模型",
        icon: "cpu",
        group: "模型与搜索",
        render: (ctx) => (can("users.read") ? adminModel(ctx) : userModel(ctx)),
    },
    {
        path: "#/search",
        label: "网络搜索",
        icon: "search",
        group: "模型与搜索",
        permission: "search.self",
        render: userSearch,
    },
    {
        path: "#/settings",
        label: "设置",
        icon: "settings",
        group: "账号",
        render: settings,
    },
];
export default routes;

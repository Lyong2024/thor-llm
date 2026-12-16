/** Human-readable Chinese messages for search provider failures. */
const EXACT = {
    "missing api key": "未配置 API Key",
    "empty query": "请输入查询词",
    "missing mcp url": "请填写有效的 MCP 地址（需以 http:// 或 https:// 开头）",
    "unknown provider": "未知搜索源",
    "mcp request failed": "MCP 搜索连接失败，请检查网络、MCP 地址或工具配置",
    "no valid search provider configured": "请先配置并启用至少一个有效的搜索源",
    "search_mode must be random or merge": "搜索使用策略只能是随机或合并",
    "timeout": "搜索请求超时，请稍后重试",
};
function hostList(message) {
    const hosts = [];
    for (const match of message.matchAll(/\(([a-z0-9*.-]+\.[a-z0-9.-]+)\)/gi)) {
        const host = match[1];
        if (host && !hosts.includes(host))
            hosts.push(host);
    }
    return hosts.length ? `（${hosts.join("、")}）` : "";
}
export function formatSearchError(raw) {
    const message = typeof raw === "string" ? raw : raw instanceof Error ? raw.message : String(raw ?? "");
    const text = message.trim();
    if (!text)
        return "搜索请求失败，请检查搜索源配置";
    if (EXACT[text])
        return EXACT[text];
    const where = hostList(text);
    if (/TLS handshake failed|SSLEOFError|UNEXPECTED_EOF|SSL:/i.test(text)) {
        return `搜索服务连接失败：TLS 握手被中断${where}。当前网络无法访问该搜索域名，请检查网络或代理，或改用可访问的搜索源（如博查、自有 MCP）`;
    }
    if (/DNS lookup failed|Name or service not known/i.test(text)) {
        return `搜索服务 DNS 解析失败${where}，请检查网络或域名配置`;
    }
    if (/request timeout|timed out/i.test(text)) {
        return `搜索服务请求超时${where}，请稍后重试`;
    }
    if (/connection refused/i.test(text)) {
        return `搜索服务连接被拒绝${where}，请检查 MCP 地址或服务是否启动`;
    }
    if (/HTTP (401|403)\b/i.test(text)) {
        return `搜索服务鉴权失败（HTTP 401/403）${where}，请检查 API Key 或权限`;
    }
    if (/HTTP 429\b/i.test(text)) {
        return `搜索服务请求过于频繁或额度不足（HTTP 429）${where}`;
    }
    if (/HTTP 5\d\d\b/i.test(text)) {
        return `搜索服务暂时不可用（HTTP 5xx）${where}，请稍后重试`;
    }
    if (/HTTP 4\d\d\b/i.test(text)) {
        return `搜索服务请求被拒绝（HTTP 4xx）${where}，请检查配置`;
    }
    if (/invalid mcp response|invalid json|empty mcp result/i.test(text)) {
        return `搜索服务返回格式无效${where}，请检查 MCP 地址或工具配置`;
    }
    if (/no search tool/i.test(text)) {
        return `MCP 服务未提供搜索工具${where}，请填写正确的工具名`;
    }
    if (/MCP error/i.test(text)) {
        return `MCP 服务返回错误${where}，请检查 MCP 地址、工具名或权限`;
    }
    if (/connect failed|protocol error|request failed/i.test(text)) {
        return `搜索服务连接失败${where}，请检查网络或搜索源配置`;
    }
    if (/bocha code|bocha error/i.test(text)) {
        return `博查搜索返回错误${where}，请检查 API Key 与额度`;
    }
    return text;
}

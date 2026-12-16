export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export interface ApiOptions {
  method?: string;
  body?: unknown;
  signal?: AbortSignal;
}

type UnauthorizedHandler = () => void;

let unauthorizedHandler: UnauthorizedHandler | null = null;

export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  unauthorizedHandler = handler;
}

const DETAIL_TRANSLATIONS: Record<string, string> = {
  "account disabled": "账号已被禁用，请联系管理员",
  "already set up": "系统已完成初始化",
  "cross-site request blocked": "已阻止跨站请求",
  "too many login attempts, try again later": "登录尝试过于频繁，请稍后再试",
  "too many signup attempts, try again later": "注册请求过于频繁，请稍后再试",
  "too many failed attempts, try again later": "失败次数过多，请稍后再试",
  "password must be at most 256 characters": "密码长度不能超过 256 个字符",
  "ubatch_size must be <= batch_size": "UBatch Size 不能大于 Batch Size",
  "alias has an invalid format": "模型别名只能包含 1-64 位字母、数字或 . _ : -",
  "alias must be 1-64 characters": "模型别名长度必须为 1-64 个字符",
  "built-in role cannot be deleted": "内置角色不可删除",
  "built-in role cannot be modified": "内置角色不可修改",
  "cannot delete the last admin": "不能删除最后一个管理员",
  "cannot disable the last admin": "不能禁用最后一个管理员",
  "cannot remove the last admin": "不能移除最后一个管理员",
  "cannot revoke this key": "无法撤销该密钥",
  "chat is starting": "对话服务正在启动，请稍后重试",
  "conversation not found": "对话不存在",
  "current password is incorrect": "当前密码不正确",
  forbidden: "没有权限",
  "no valid search provider configured": "请先在「网络搜索」中配置并启用至少一个有效的搜索源(填写有效 API Key 或 MCP 地址)",
  "search_mode must be random or merge": "搜索使用策略只能是随机或合并",
  "missing api key": "未配置 API Key",
  "missing mcp url": "请填写有效的 MCP 地址(需以 http:// 或 https:// 开头)",
  "invalid role name": "角色名无效",
  "invalid site name": "站点名称无效",
  "invalid status": "状态无效",
  "invalid username or password": "用户名或密码错误",
  "invalid username": "用户名无效",
  "key not found": "密钥不存在",
  "login required": "请先登录",
  "name required": "请输入名称",
  "password must be at least 8 characters": "密码至少需要 8 个字符",
  "password required": "请输入密码",
  "registration is closed": "注册未开放",
  "role exists": "角色已存在",
  "role is still assigned": "角色仍被分配，无法删除",
  "role not found": "角色不存在",
  "unknown permission": "未知权限",
  "unknown provider": "未知搜索源",
  "unknown role": "未知角色",
  "user not found": "用户不存在",
  "username taken": "用户名已存在",
};

function translateDetail(message: string): string {
  return DETAIL_TRANSLATIONS[message] ?? message;
}

function errorMessage(status: number, data: unknown, statusText: string): string {
  if (data && typeof data === "object") {
    const record = data as Record<string, unknown>;
    const detail = record["detail"] ?? record["message"] ?? record["error"];
    if (typeof detail === "string" && detail) return translateDetail(detail);
    if (Array.isArray(detail) && detail.length > 0) {
      const first = detail[0] as Record<string, unknown> | string;
      if (typeof first === "string") return translateDetail(first);
      if (first && typeof first["msg"] === "string") return translateDetail(first["msg"]);
    }
  }
  if (typeof data === "string" && data && !data.startsWith("<")) return data;
  return statusText || `Request failed with status ${status}`;
}

export async function api<T = unknown>(path: string, options: ApiOptions = {}): Promise<T> {
  const headers: Record<string, string> = { accept: "application/json" };
  const init: RequestInit = {
    method: options.method ?? "GET",
    credentials: "same-origin",
    headers,
  };
  if (options.signal) init.signal = options.signal;
  if (options.body !== undefined) {
    headers["content-type"] = "application/json";
    init.body = JSON.stringify(options.body);
  }

  let response: Response;
  try {
    response = await fetch(path, init);
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, "Network error");
  }

  if (response.status === 401) unauthorizedHandler?.();

  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  if (!response.ok) {
    throw new ApiError(response.status, errorMessage(response.status, data, response.statusText));
  }
  return data as T;
}

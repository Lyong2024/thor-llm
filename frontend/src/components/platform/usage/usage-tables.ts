import { el, fmtDate, fmtNumber, timeAgo } from "../../../core/dom.js";
import { emptyState } from "../../empty.js";
import { table, type TableColumn, type TableOptions } from "../../table.js";
import { maskedPrefix } from "../api-keys/key-types.js";
import { statusIndicator } from "../status-indicator.js";
import {
  lastUsedOf,
  requestsOf,
  type KeyUsage,
  type RecentRequest,
  type UsagePayload,
  type UserUsage,
} from "./usage-types.js";

function platformTable<T>(options: TableOptions<T>): HTMLElement {
  const wrap = table<T>(options);
  wrap.classList.add("pf-table-wrap");
  return wrap;
}

function tableCard(title: string, subtitle: string, body: HTMLElement): HTMLElement {
  return el(
    "section",
    { className: "pf-card pf-table-card" },
    el(
      "div",
      { className: "pf-card-head" },
      el(
        "div",
        { className: "pf-card-titles" },
        el("h2", { className: "pf-section-title", text: title }),
        el("p", { className: "pf-section-subtitle", text: subtitle }),
      ),
    ),
    body,
  );
}

function keyCell(row: KeyUsage): HTMLElement {
  return el(
    "div",
    { className: "pf-key-cell" },
    el("strong", { className: "pf-key-name", text: row.name }),
    el("span", { className: "pf-key-prefix mono", text: maskedPrefix(row.prefix) }),
  );
}

function keyTableCard(data: UsagePayload, isAdmin: boolean): HTMLElement {
  const columns: TableColumn<KeyUsage>[] = [
    { label: "名称", render: (row) => keyCell(row) },
    ...(isAdmin
      ? [
          {
            label: "用户",
            render: (row: KeyUsage) =>
              el("span", { className: "pf-user-cell", text: row.username ?? "—" }),
          } satisfies TableColumn<KeyUsage>,
        ]
      : []),
    {
      label: "请求",
      align: "right",
      render: (row) => fmtNumber(requestsOf(row)),
    },
    {
      label: "最后使用",
      render: (row) => el("span", { text: timeAgo(lastUsedOf(row)) }),
    },
    {
      label: "状态",
      render: (row) =>
        statusIndicator({
          label: row.revoked_at ? "已撤销" : "有效",
          muted: Boolean(row.revoked_at),
          title: row.revoked_at ? `撤销于 ${fmtDate(row.revoked_at)}` : "可用",
        }),
    },
  ];

  return tableCard(
    "按密钥",
    `${data.by_key.length} 个密钥`,
    platformTable<KeyUsage>({
      columns,
      rows: data.by_key,
      rowKey: "id",
      empty: emptyState({
        title: "暂无密钥调用记录",
        hint: "所选时间范围内没有密钥调用。",
        icon: "key",
      }),
    }),
  );
}

function userTableCard(data: UsagePayload): HTMLElement {
  const columns: TableColumn<UserUsage>[] = [
    {
      label: "用户",
      render: (row) => el("span", { className: "pf-user-cell", text: row.username }),
    },
    {
      label: "状态",
      render: (row) =>
        statusIndicator({
          label: row.status === "active" ? "启用" : "已禁用",
          muted: row.status !== "active",
        }),
    },
    { label: "请求", align: "right", render: (row) => fmtNumber(row.requests) },
    { label: "成功", align: "right", render: (row) => fmtNumber(row.success) },
    { label: "最后调用", render: (row) => el("span", { text: timeAgo(row.last_used_at) }) },
  ];

  return tableCard(
    "按用户",
    `${data.by_user.length} 位用户`,
    platformTable<UserUsage>({
      columns,
      rows: data.by_user,
      rowKey: "id",
      empty: emptyState({
        title: "暂无用户调用记录",
        hint: "所选时间范围内没有用户调用。",
        icon: "users",
      }),
    }),
  );
}

function recentTableCard(data: UsagePayload, isAdmin: boolean): HTMLElement {
  const columns: TableColumn<RecentRequest>[] = [
    { label: "时间", render: (row) => fmtDate(row.created_at) },
    ...(isAdmin
      ? [
          {
            label: "用户",
            render: (row: RecentRequest) =>
              el("span", { className: "pf-user-cell", text: row.username ?? "—" }),
          } satisfies TableColumn<RecentRequest>,
        ]
      : []),
    { label: "密钥", render: (row) => row.key_name ?? "—" },
    {
      label: "路径",
      render: (row) =>
        el("span", {
          className: "mono pf-path",
          text: row.path,
          attrs: { title: row.path },
        }),
    },
    {
      label: "状态",
      render: (row) =>
        statusIndicator({
          label: String(row.status),
          muted: row.status >= 400,
          title: row.status < 400 ? "成功" : "失败",
        }),
    },
    {
      label: "耗时",
      align: "right",
      render: (row) => `${fmtNumber(row.duration_ms)} ms`,
    },
  ];

  return tableCard(
    "最近请求",
    `${data.recent.length} 条记录`,
    platformTable<RecentRequest>({
      columns,
      rows: data.recent,
      rowKey: (row) => `${row.created_at}-${row.path}-${row.status}`,
      empty: emptyState({
        title: "暂无请求记录",
        hint: "所选时间范围内还没有 /v1 请求。",
        icon: "activity",
      }),
    }),
  );
}

export function usageTables(data: UsagePayload): HTMLElement {
  const isAdmin = data.scope === "admin";
  const root = el("div", { className: "pf-tables" }, keyTableCard(data, isAdmin));
  if (isAdmin) root.appendChild(userTableCard(data));
  root.appendChild(recentTableCard(data, isAdmin));
  return root;
}

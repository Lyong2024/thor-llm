import { api } from "../core/api.js";
import { el, fmtDate, fmtNumber, timeAgo } from "../core/dom.js";
import { badge } from "../components/badge.js";
import { button } from "../components/button.js";
import { card, pageHeader, statCard } from "../components/card.js";
import { chart } from "../components/chart.js";
import { emptyState } from "../components/empty.js";
import { sparkline } from "../components/sparkline.js";
import { table } from "../components/table.js";
import type { Ctx } from "../core/types.js";

interface Totals {
  users: number;
  admins: number;
  conversations: number;
  messages: number;
  api_keys: number;
  active_keys: number;
}

interface Today {
  conversations: number;
  messages: number;
  new_users: number;
}

interface ActivityPoint {
  date: string;
  conversations: number;
  messages: number;
}

interface TopUser {
  id: number;
  username: string;
  role: string;
  conversations: number;
  messages: number;
}

interface RecentUser {
  id: number;
  username: string;
  role: string;
  created_at: string;
}

interface RequestLogEntry {
  id: number;
  user_id: number;
  username: string;
  path: string;
  status: number;
  duration_ms: number;
  created_at: string;
}

interface OverviewStats {
  totals: Totals;
  today: Today;
  series: ActivityPoint[];
  top_users: TopUser[];
  recent_users: RecentUser[];
  request_log: RequestLogEntry[];
}

interface ModelSample {
  ts: string;
  in_flight: number;
  prompt_tokens: number;
  generation_tokens: number;
  decode_tps: number;
}

interface ModelInfo {
  up: boolean;
  model: string | null;
  path: string | null;
  context: number | null;
  decode_tps: number;
  in_flight: number;
  waiting: number;
  series: ModelSample[];
}

type StatusTone = "neutral" | "accent" | "success" | "warning" | "danger";

function statusTone(status: number): StatusTone {
  if (status >= 500) return "danger";
  if (status >= 400) return "warning";
  if (status >= 200 && status < 300) return "success";
  return "neutral";
}

function metric(title: string, value: string): HTMLElement {
  const node = el("div", { className: "col" });
  node.style.gap = "2px";
  node.appendChild(el("span", { className: "muted", text: title }));
  node.appendChild(el("strong", { text: value }));
  return node;
}

export function render(ctx: Ctx): Node | Promise<Node> {
  return (async (): Promise<Node> => {
    const [stats, model] = await Promise.all([
      api<OverviewStats>("/api/ui/stats/overview", { signal: ctx.signal }),
      api<ModelInfo>("/api/ui/model", { signal: ctx.signal }),
    ]);

    const refresh = button({
      icon: "refresh",
      variant: "secondary",
      label: "刷新",
      onClick: () => {
        void ctx.refresh();
      },
    });

    const root = el("div");
    root.appendChild(
      pageHeader({
        title: "概览",
        description: "全站用户、对话、密钥与模型运行情况",
        actions: refresh,
      }),
    );

    const content = el("div", { className: "stack" });

    const kpis = el("div", { className: "grid grid-3" });
    kpis.append(
      statCard({
        label: "用户",
        value: fmtNumber(stats.totals.users),
        hint: `管理员 ${fmtNumber(stats.totals.admins)}`,
        icon: "users",
        tone: "accent",
      }),
      statCard({
        label: "会话总数",
        value: fmtNumber(stats.totals.conversations),
        hint: `今日新增 ${fmtNumber(stats.today.conversations)}`,
        icon: "chat",
        tone: "accent",
      }),
      statCard({
        label: "消息总数",
        value: fmtNumber(stats.totals.messages),
        icon: "activity",
        tone: "accent",
      }),
      statCard({
        label: "API 密钥",
        value: `${fmtNumber(stats.totals.active_keys)} / ${fmtNumber(stats.totals.api_keys)}`,
        hint: "活跃 / 总数",
        icon: "key",
        tone: "accent",
      }),
      statCard({
        label: "今日消息",
        value: fmtNumber(stats.today.messages),
        hint: `今日会话 ${fmtNumber(stats.today.conversations)}`,
        icon: "activity",
        tone: "success",
      }),
      statCard({
        label: "模型 tok/s",
        value: fmtNumber(model.decode_tps),
        hint: model.up ? model.model ?? "本地模型" : "离线",
        icon: "cpu",
        tone: model.up ? "success" : "danger",
      }),
    );
    content.appendChild(kpis);

    const activityChart = chart({
      type: "line",
      series: [
        {
          name: "会话",
          points: stats.series.map((point) => ({ x: point.date, y: point.conversations })),
        },
        {
          name: "消息",
          points: stats.series.map((point) => ({ x: point.date, y: point.messages })),
        },
      ],
      height: 240,
      yFormat: (value) => fmtNumber(value),
      ariaLabel: "近 14 天会话与消息趋势",
    });

    const modelBody = el("div", { className: "col" });
    const modelHead = el("div", { className: "row" });
    modelHead.append(
      badge({ text: model.up ? "在线" : "离线", tone: model.up ? "success" : "danger" }),
      el("strong", { text: model.model ?? "未知模型" }),
    );
    modelBody.appendChild(modelHead);

    const modelMetrics = el("div", { className: "grid grid-3" });
    modelMetrics.append(
      metric("上下文", model.context === null ? "—" : fmtNumber(model.context)),
      metric("tok/s", fmtNumber(model.decode_tps)),
      metric("in-flight", fmtNumber(model.in_flight)),
    );
    modelBody.appendChild(modelMetrics);

    modelBody.appendChild(
      el("span", { className: "muted", text: "decode 速度趋势" }),
    );
    if (model.series.length > 0) {
      modelBody.appendChild(
        sparkline({
          values: model.series.map((sample) => sample.decode_tps),
          height: 48,
          ariaLabel: "decode tok/s 趋势",
        }),
      );
    } else {
      modelBody.appendChild(el("p", { className: "muted", text: "暂无采样数据" }));
    }

    const openChat = button({
      label: "打开对话",
      variant: "primary",
      icon: "chat",
      onClick: () => {
        window.location.href = "/enter";
      },
    });
    modelBody.appendChild(openChat);

    const topUsersTable = table<TopUser>({
      columns: [
        { key: "username", label: "用户" },
        {
          label: "角色",
          render: (row) =>
            badge({
              text: row.role === "admin" ? "管理员" : "用户",
              tone: row.role === "admin" ? "accent" : "neutral",
            }),
        },
        {
          key: "conversations",
          label: "会话",
          align: "right",
          render: (row) => fmtNumber(row.conversations),
        },
        {
          key: "messages",
          label: "消息",
          align: "right",
          render: (row) => fmtNumber(row.messages),
        },
      ],
      rows: stats.top_users,
      rowKey: "id",
      empty: "暂无活跃用户",
    });

    const recentUsers = el("div", { className: "col" });
    if (stats.recent_users.length === 0) {
      recentUsers.appendChild(el("p", { className: "muted", text: "暂无用户" }));
    } else {
      for (const user of stats.recent_users) {
        const row = el("div", { className: "row" });
        row.style.justifyContent = "space-between";
        const left = el("div", { className: "row" });
        left.append(
          el("span", { text: user.username }),
          badge({
            text: user.role === "admin" ? "管理员" : "用户",
            tone: user.role === "admin" ? "accent" : "neutral",
          }),
        );
        row.append(left, el("span", { className: "muted", text: timeAgo(user.created_at) }));
        recentUsers.appendChild(row);
      }
    }

    const split = el("div", { className: "grid grid-2" });
    split.append(
      card({
        title: "近 14 天活动",
        subtitle: "全站会话与消息量",
        body: activityChart,
      }),
      card({
        title: "模型状态",
        subtitle: model.up ? "本地引擎运行中" : "本地引擎不可达",
        body: modelBody,
      }),
    );
    content.appendChild(split);

    const lower = el("div", { className: "grid grid-2" });
    lower.append(
      card({
        title: "Top 用户",
        subtitle: "按会话数排序的前 5 位",
        body: topUsersTable,
      }),
      card({
        title: "最近注册",
        subtitle: "最新创建的用户",
        body: recentUsers,
      }),
    );
    content.appendChild(lower);

    const requestTable = table<RequestLogEntry>({
      columns: [
        {
          key: "created_at",
          label: "时间",
          render: (row) => fmtDate(row.created_at),
        },
        {
          label: "用户",
          render: (row) => row.username || `#${fmtNumber(row.user_id)}`,
        },
        {
          key: "path",
          label: "路径",
        },
        {
          label: "状态码",
          render: (row) =>
            badge({ text: String(row.status), tone: statusTone(row.status) }),
        },
        {
          label: "耗时",
          align: "right",
          render: (row) => `${fmtNumber(row.duration_ms)} ms`,
        },
      ],
      rows: stats.request_log,
      rowKey: "id",
      empty: emptyState({
        title: "暂无 /v1 请求",
        hint: "最近没有经过网关的 API 调用记录。",
        icon: "activity",
      }),
    });

    content.appendChild(
      card({
        title: "最近 /v1 请求",
        subtitle: "最新 10 条 API 调用",
        body: requestTable,
      }),
    );

    root.appendChild(content);
    return root;
  })();
}

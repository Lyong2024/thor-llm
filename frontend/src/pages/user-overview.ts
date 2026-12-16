import { api } from "../core/api.js";
import { el, fmtNumber } from "../core/dom.js";
import type { Ctx } from "../core/types.js";
import { badge } from "../components/badge.js";
import { button } from "../components/button.js";
import { card, pageHeader, statCard } from "../components/card.js";
import { chart } from "../components/chart.js";
import { toast } from "../components/toast.js";

interface StatsMe {
  totals: { conversations: number; messages: number; api_keys: number };
  series: Array<{ date: string; conversations: number; messages: number }>;
}

interface ModelInfo {
  up: boolean;
  model: string;
  context: number;
  slots: number;
  decode_tps: number;
}

function kv(label: string, value: string): HTMLElement {
  const row = el("div", { className: "row", style: { justifyContent: "space-between", gap: "12px" } });
  row.append(el("span", { className: "muted", text: label }), el("span", { text: value }));
  return row;
}

function greeting(): string {
  const hour = new Date().getHours();
  if (hour < 6) return "夜深了";
  if (hour < 12) return "早上好";
  if (hour < 18) return "下午好";
  return "晚上好";
}

export async function render(ctx: Ctx): Promise<Node> {
  const [statsResult, modelResult] = await Promise.allSettled([
    api<StatsMe>("/api/ui/stats/me", { signal: ctx.signal }),
    api<ModelInfo>("/api/ui/model", { signal: ctx.signal }),
  ]);
  if (ctx.signal.aborted) return el("div");

  const stats = statsResult.status === "fulfilled" ? statsResult.value : null;
  const model = modelResult.status === "fulfilled" ? modelResult.value : null;
  if (statsResult.status === "rejected") toast("统计加载失败", "danger");
  if (modelResult.status === "rejected") toast("模型状态加载失败", "warning");

  const root = el("div", { className: "stack" });
  root.appendChild(
    pageHeader({
      title: `${greeting()}，${ctx.me.username}`,
      description: "这是你的 Thor LLM 使用概览。",
    }),
  );

  const statsGrid = el("div", { className: "grid grid-3" });
  statsGrid.append(
    statCard({
      label: "我的会话",
      value: fmtNumber(stats?.totals.conversations),
      hint: "累计对话数量",
      icon: "chat",
      tone: "accent",
    }),
    statCard({
      label: "我的消息",
      value: fmtNumber(stats?.totals.messages),
      hint: "累计消息数量",
      icon: "activity",
      tone: "success",
    }),
    statCard({
      label: "我的密钥",
      value: fmtNumber(stats?.totals.api_keys),
      hint: "可用于 /v1 的 API Key",
      icon: "key",
      tone: "warning",
    }),
  );
  root.appendChild(statsGrid);

  const series = stats?.series ?? [];
  const activityCard = card({
    title: "最近 14 天活动",
    subtitle: "你的会话与消息数量",
    body: chart({
      type: "line",
      height: 240,
      ariaLabel: "最近 14 天会话与消息趋势",
      series: [
        {
          name: "会话",
          color: "#4d6bfe",
          points: series.map((item) => ({ x: item.date.slice(5), y: item.conversations })),
        },
        {
          name: "消息",
          color: "#16a34a",
          points: series.map((item) => ({ x: item.date.slice(5), y: item.messages })),
        },
      ],
    }),
  });

  const modelDetails = el("div", { className: "grid grid-2" });
  modelDetails.append(
    kv("状态", model ? (model.up ? "运行中" : "离线") : "—"),
    kv("模型", model?.model || "—"),
    kv("解码速度", model ? `${model.decode_tps.toFixed(1)} tok/s` : "—"),
    kv("上下文", model ? fmtNumber(model.context) : "—"),
  );
  const modelCard = card({
    title: "本地模型",
    subtitle: "当前推理引擎状态",
    actions: badge({
      text: model ? (model.up ? "运行中" : "离线") : "未知",
      tone: model ? (model.up ? "success" : "danger") : "neutral",
    }),
    body: [
      modelDetails,
      el(
        "div",
        { className: "row", style: { marginTop: "16px" } },
        button({
          label: "开始对话",
          icon: "chat",
          variant: "primary",
          onClick: () => {
            window.location.href = "/enter";
          },
        }),
      ),
    ],
  });

  const lower = el("div", { className: "grid grid-2" });
  lower.append(activityCard, modelCard);
  root.appendChild(lower);

  return root;
}

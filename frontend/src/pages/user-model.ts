import { api } from "../core/api.js";
import { clear, el, fmtNumber, icon } from "../core/dom.js";
import type { Ctx } from "../core/types.js";
import { button } from "../components/button.js";
import { card, pageHeader, statCard } from "../components/card.js";
import { emptyState } from "../components/empty.js";
import { sparkline } from "../components/sparkline.js";
import { toast } from "../components/toast.js";

interface MetricSample {
  ts: string;
  in_flight: number;
  prompt_tokens: number;
  generation_tokens: number;
  decode_tps: number;
}

interface ModelInfo {
  up: boolean;
  model: string;
  path: string;
  context: number;
  slots: number;
  kv_dtype: string;
  dense_dtype: string;
  vision: boolean;
  tools: boolean;
  reasoning: boolean;
  gpu: string;
  cuda: string;
  version: string;
  uptime_seconds: number;
  in_flight: number;
  waiting: number;
  prompt_tokens: number;
  generation_tokens: number;
  decode_tps: number;
  ttft_ms: number;
  series: MetricSample[];
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : "未知错误";
}

function formatUptime(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return "—";
  const total = Math.floor(seconds);
  const days = Math.floor(total / 86400);
  const hours = Math.floor((total % 86400) / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  if (days > 0) return `${days} 天 ${hours} 小时`;
  if (hours > 0) return `${hours} 小时 ${minutes} 分`;
  return `${minutes} 分 ${total % 60} 秒`;
}

function kv(label: string, value: string): HTMLElement {
  return el(
    "div",
    { className: "row", style: { justifyContent: "space-between", gap: "12px" } },
    el("span", { className: "muted", text: label }),
    el("span", { text: value }),
  );
}

function linkButton(
  label: string,
  href: string,
  external: boolean,
  iconName: "book" | "external" | "key",
): HTMLAnchorElement {
  const link = el("a", {
    className: "btn btn-secondary",
    attrs: { href, ...(external ? { target: "_blank", rel: "noopener noreferrer" } : {}) },
  });
  link.append(icon(iconName, { size: 16 }), el("span", { text: label }));
  return link;
}

export async function render(ctx: Ctx): Promise<Node> {
  const signal = ctx.signal;
  const content = el("div", { className: "stack" });
  let model: ModelInfo | null = null;

  function paint(): void {
    clear(content);
    if (!model) {
      content.appendChild(
        emptyState({ title: "无法获取模型状态", hint: "引擎可能尚未启动。", icon: "cpu" }),
      );
      return;
    }
    const current = model;

    const stats = el("div", { className: "grid grid-3" });
    stats.append(
      statCard({
        label: "运行状态",
        value: current.up ? "运行中" : "离线",
        hint: "引擎健康状态",
        icon: "activity",
        tone: current.up ? "success" : "danger",
      }),
      statCard({
        label: "模型",
        value: current.model || "—",
        hint: "当前加载的模型",
        icon: "cpu",
        tone: "accent",
      }),
      statCard({
        label: "解码速度",
        value: `${current.decode_tps.toFixed(1)} tok/s`,
        hint: "最近一次采样",
        icon: "activity",
        tone: "success",
      }),
      statCard({
        label: "上下文",
        value: fmtNumber(current.context),
        hint: "最大上下文长度",
        icon: "book",
        tone: "accent",
      }),
      statCard({
        label: "并发槽位",
        value: fmtNumber(current.slots),
        hint: "最大并行请求数",
        icon: "dashboard",
        tone: "neutral",
      }),
      statCard({
        label: "运行时长",
        value: formatUptime(current.uptime_seconds),
        hint: "引擎持续运行时间",
        icon: "refresh",
        tone: "warning",
      }),
    );
    content.appendChild(stats);

    const details = el("div", { className: "grid grid-2" });
    details.append(
      kv("模型路径", current.path || "—"),
      kv("GPU", current.gpu || "—"),
      kv("CUDA", current.cuda || "—"),
      kv("版本", current.version || "—"),
      kv("KV 量化", current.kv_dtype || "—"),
      kv("权重精度", current.dense_dtype || "—"),
      kv("视觉支持", current.vision ? "是" : "否"),
      kv("工具调用", current.tools ? "是" : "否"),
      kv("推理模式", current.reasoning ? "支持" : "不支持"),
      kv("当前请求", fmtNumber(current.in_flight)),
      kv("等待队列", fmtNumber(current.waiting)),
      kv("TTFT", current.ttft_ms > 0 ? `${current.ttft_ms.toFixed(1)} ms` : "—"),
      kv("提示 tokens", fmtNumber(current.prompt_tokens)),
      kv("生成 tokens", fmtNumber(current.generation_tokens)),
    );
    const detailCard = card({ title: "引擎详情", subtitle: "运行参数与累计指标", body: details });

    const decodeValues = current.series.map((sample) => sample.decode_tps);
    const sparkCard = card({
      title: "解码速度趋势",
      subtitle: "最近 2 小时采样",
      body: el(
        "div",
        { className: "col" },
        sparkline({ values: decodeValues, height: 88, ariaLabel: "解码速度趋势" }),
        el("span", {
          className: "muted",
          text: decodeValues.length > 0 ? `当前 ${current.decode_tps.toFixed(1)} tok/s` : "暂无采样数据",
        }),
      ),
    });

    const row = el("div", { className: "grid grid-2" });
    row.append(detailCard, sparkCard);
    content.appendChild(row);

    const payload = JSON.stringify({
      model: current.model || "qwen4-35b-a3b",
      messages: [{ role: "user", content: "hi" }],
    });
    const curl = `curl http://192.168.50.88/v1/chat/completions -H 'Authorization: Bearer <your-api-key>' -H 'Content-Type: application/json' -d '${payload}'`;
    const curlCard = card({
      title: "调用方式",
      subtitle: "使用 API Key 通过 /v1 调用本地模型",
      body: el(
        "div",
        { className: "col" },
        el("pre", {
          className: "mono",
          text: curl,
          style: {
            margin: "0",
            padding: "12px 14px",
            background: "var(--surface)",
            border: "1px solid var(--border)",
            borderRadius: "8px",
            whiteSpace: "pre-wrap",
            wordBreak: "break-all",
            fontSize: "12.5px",
            lineHeight: "1.55",
          },
        }),
        el(
          "div",
          { className: "row" },
          linkButton("创建 API 密钥", "#/keys", false, "key"),
          el("span", { className: "muted", text: "将 <your-api-key> 替换为你的密钥。" }),
        ),
      ),
    });
    content.appendChild(curlCard);
  }

  async function load(manual: boolean): Promise<void> {
    try {
      model = await api<ModelInfo>("/api/ui/model", { signal });
      if (signal.aborted) return;
      paint();
      if (manual) toast("模型状态已刷新", "success");
    } catch (error) {
      if (signal.aborted) return;
      toast(`模型状态加载失败：${errorText(error)}`, "danger");
      if (!model) paint();
    }
  }

  const root = el("div", { className: "stack" });
  root.appendChild(
    pageHeader({
      title: "本地模型",
      description: "查看推理引擎状态与调用方式。",
      actions: [
        button({
          label: "刷新",
          icon: "refresh",
          variant: "secondary",
          onClick: () => void load(true),
        }),
        linkButton("测试", "/test", true, "external"),
        linkButton("文档", "/docs", true, "book"),
      ],
    }),
  );
  root.appendChild(content);

  await load(false);
  return root;
}

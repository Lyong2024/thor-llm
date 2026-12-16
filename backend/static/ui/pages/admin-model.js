import { api } from "../core/api.js";
import { copyText } from "../core/clipboard.js";
import { el, fmtNumber, icon } from "../core/dom.js";
import { badge } from "../components/badge.js";
import { button } from "../components/button.js";
import { card, pageHeader, statCard } from "../components/card.js";
import { chart } from "../components/chart.js";
import { emptyState } from "../components/empty.js";
import { sparkline } from "../components/sparkline.js";
import { table } from "../components/table.js";
import { toast } from "../components/toast.js";
import { createEngineSettings, } from "../components/model/engine-settings.js";
function formatUptime(seconds) {
    if (!Number.isFinite(seconds) || seconds <= 0)
        return "0 分钟";
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    if (hours > 0)
        return minutes > 0 ? `${hours} 小时 ${minutes} 分` : `${hours} 小时`;
    if (minutes > 0)
        return `${minutes} 分钟`;
    return `${Math.floor(seconds)} 秒`;
}
function timeLabel(value) {
    const date = new Date(value);
    if (Number.isNaN(date.getTime()))
        return value;
    const pad = (part) => String(part).padStart(2, "0");
    return `${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
function boolText(value) {
    if (value === null)
        return "—";
    return value ? "是" : "否";
}
function text(value) {
    return value ?? "—";
}
function resolveEngine(row) {
    const engine = (row.engine ?? "").trim();
    if (engine)
        return engine;
    if (row.kind === "nvfp4")
        return "pico";
    if (row.kind === "gguf")
        return "llama_cpp";
    return "";
}
function engineLabel(row) {
    const engine = resolveEngine(row);
    if (engine === "pico")
        return "pico-qwen4 (NVFP4+DFlash2)";
    if (engine === "llama_cpp")
        return "llama.cpp (GGUF+MTP)";
    return row.format || row.kind || "—";
}
function engineBadge(row) {
    const engine = resolveEngine(row);
    if (engine === "pico")
        return badge({ text: "Pico NVFP4", tone: "accent" });
    if (engine === "llama_cpp")
        return badge({ text: "llama.cpp GGUF", tone: "neutral" });
    return badge({ text: row.format || row.kind || "未知", tone: "neutral" });
}
function profileSummary(row) {
    const profile = row.profile ?? {};
    const runtime = profile.runtime ?? {};
    const options = profile.model_options ?? {};
    if (!Object.keys(runtime).length && !Object.keys(options).length)
        return "—";
    const parts = [];
    const add = (label, value) => {
        if (value === undefined || value === null || value === "")
            return;
        if (typeof value === "boolean") {
            parts.push(`${label} ${value ? "是" : "否"}`);
            return;
        }
        parts.push(`${label} ${String(value)}`);
    };
    add("ctx", runtime.max_context);
    add("slots", runtime.max_slots);
    const engine = resolveEngine(row);
    if (engine === "pico") {
        add("dense", runtime.dense_dtype);
        add("kv", runtime.kv_dtype);
        add("ple缓存MB", runtime.ple_cache_mb);
        add("dflash2", options.dflash2);
    }
    else if (engine === "llama_cpp") {
        add("ngl", runtime.gpu_layers);
        add("fa", runtime.flash_attn);
        const cacheK = runtime.cache_type_k;
        const cacheV = runtime.cache_type_v;
        if (cacheK || cacheV)
            parts.push(`cache ${String(cacheK ?? "—")}/${String(cacheV ?? "—")}`);
        add("mtp", options.mtp);
        if (options.mtp)
            add("draft", options.mtp_n_max);
    }
    else {
        add("dense", runtime.dense_dtype);
        add("kv", runtime.kv_dtype);
    }
    return parts.length ? parts.join(" · ") : "—";
}
function externalLink(label, href) {
    const link = el("a", {
        className: "btn btn-secondary",
        attrs: { href, target: "_blank", rel: "noopener" },
    });
    link.appendChild(icon("external", { size: 16 }));
    link.appendChild(el("span", { text: label }));
    return link;
}
export function render(ctx) {
    return (async () => {
        const model = await api("/api/ui/model", { signal: ctx.signal });
        const engineConfig = await api("/api/ui/engine/config", {
            signal: ctx.signal,
        }).catch(() => null);
        const refresh = button({
            icon: "refresh",
            variant: "secondary",
            label: "刷新",
            onClick: () => {
                void ctx.refresh();
            },
        });
        const root = el("div");
        root.appendChild(pageHeader({
            title: "本地模型",
            description: "qwen4 引擎与运行时指标",
            actions: refresh,
        }));
        const content = el("div", { className: "stack" });
        const library = await api("/api/ui/models", { signal: ctx.signal });
        const libraryBody = el("div", { className: "stack" });
        if (!library.models.length) {
            libraryBody.appendChild(emptyState({
                title: "模型目录为空",
                hint: `把 GGUF 放到 /zeekr_map/models、/zeekr_data/models，或把原生 NVFP4 模型目录放到 /zeekr_data/pico-models（可直接放文件或按 <模型名>/ 子目录分片）；刷新后模型会写入 SQLite 记录库。`,
                icon: "cpu",
            }));
        }
        else {
            libraryBody.appendChild(table({
                rowKey: (row) => row.path,
                columns: [
                    {
                        header: "模型",
                        render: (row) => el("div", { className: "model-cell" }, el("span", { text: row.name }), engineBadge(row)),
                    },
                    {
                        header: "引擎",
                        render: (row) => el("div", { className: "model-cell" }, el("span", { text: engineLabel(row) }), el("span", {
                            className: "profile-summary mono",
                            text: `Profile: ${profileSummary(row)}`,
                        })),
                    },
                    {
                        header: "路径",
                        className: "model-path-col",
                        render: (row) => {
                            const cell = el("div", { className: "model-path-cell" });
                            const path = el("code", {
                                className: "model-path-value mono",
                                text: row.path,
                                attrs: {
                                    title: row.entry && row.entry !== row.path
                                        ? `${row.path}\n入口: ${row.entry}`
                                        : row.path,
                                },
                            });
                            const copy = button({
                                icon: "copy",
                                variant: "ghost",
                                size: "sm",
                                title: "复制模型路径",
                                ariaLabel: "复制模型路径",
                                onClick: () => {
                                    void (async () => {
                                        const ok = await copyText(row.path);
                                        toast(ok ? "模型路径已复制" : "复制失败，请手动复制", ok ? "success" : "warning");
                                    })();
                                },
                            });
                            copy.classList.add("model-path-copy");
                            cell.append(path, copy);
                            return cell;
                        },
                    },
                    {
                        header: "大小",
                        align: "right",
                        render: (row) => `${(row.size / 1024 / 1024 / 1024).toFixed(1)} GB${row.shards > 1 ? ` · ${row.shards} 片` : ""}`,
                    },
                    {
                        header: "状态",
                        render: (row) => {
                            const tags = [];
                            if (row.path === library.default)
                                tags.push("已选择");
                            if (library.running.startsWith(row.path) || library.running.startsWith(row.entry))
                                tags.push("运行中");
                            return tags.length ? tags.join(" · ") : "—";
                        },
                    },
                    {
                        header: "操作",
                        align: "right",
                        render: (row) => button({
                            label: row.path === library.default ? "当前选择" : "运行此模型",
                            variant: row.path === library.default ? "secondary" : "primary",
                            disabled: row.path === library.default,
                            onClick: () => {
                                void (async () => {
                                    try {
                                        await api("/api/ui/models/default", {
                                            method: "PUT",
                                            body: { path: row.path, kind: row.kind },
                                        });
                                        toast("已选择模型并写入 SQLite 记录，模型正在加载…", "success");
                                        void (async () => {
                                            const deadline = Date.now() + 240_000;
                                            while (!ctx.signal.aborted && Date.now() < deadline) {
                                                await new Promise((resolve) => window.setTimeout(resolve, 3000));
                                                try {
                                                    const current = await api("/api/ui/model");
                                                    const readyPath = current?.path || "";
                                                    if (current?.up && (readyPath === row.path || readyPath.includes(row.name))) {
                                                        toast(`模型已就绪：${row.name}`, "success");
                                                        if (!ctx.signal.aborted)
                                                            await ctx.refresh();
                                                        return;
                                                    }
                                                }
                                                catch {
                                                    // Engine is restarting; keep polling.
                                                }
                                            }
                                            if (!ctx.signal.aborted) {
                                                toast("模型仍在加载，可稍后刷新查看", "warning");
                                                await ctx.refresh();
                                            }
                                        })();
                                    }
                                    catch (error) {
                                        toast(error instanceof Error ? error.message : "切换失败", "danger");
                                    }
                                })();
                            },
                        }),
                    },
                ],
                rows: library.models,
            }));
        }
        content.appendChild(card({
            title: "模型库",
            subtitle: `模型所在目录：${library.root} · SQLite 保存模型记录，管理员选择后切换默认模型并重启引擎（文件缺失的记录自动隐藏）`,
            body: libraryBody,
        }));
        if (engineConfig) {
            let latestConfig = engineConfig;
            content.appendChild(card({
                title: "引擎设置",
                subtitle: "上下文大小、并发槽位、批处理、缓存与精度；保存后写入配置文件并重启引擎生效。",
                body: createEngineSettings({
                    payload: latestConfig,
                    modelContext: model.context,
                    modelSlots: model.slots,
                    onSave: async (values) => {
                        const updated = await api("/api/ui/engine/config", {
                            method: "PUT",
                            body: values,
                        });
                        latestConfig = updated;
                        window.setTimeout(() => {
                            if (!ctx.signal.aborted)
                                void ctx.refresh();
                        }, 2500);
                        return updated;
                    },
                }),
            }));
        }
        else {
            content.appendChild(card({
                title: "引擎设置",
                subtitle: "无法读取引擎配置",
                body: emptyState({
                    title: "引擎配置不可用",
                    hint: "请检查后端权限或刷新重试。",
                    icon: "alert",
                    action: button({
                        label: "刷新",
                        variant: "secondary",
                        icon: "refresh",
                        onClick: () => void ctx.refresh(),
                    }),
                }),
            }));
        }
        if (!model.up) {
            content.appendChild(card({
                title: "引擎状态",
                body: emptyState({
                    title: "本地模型离线",
                    hint: "无法访问 qwen4 引擎，以下指标均按 0 展示。请检查引擎进程或稍后重试。",
                    icon: "alert",
                    action: button({
                        label: "重新检查",
                        variant: "secondary",
                        icon: "refresh",
                        onClick: () => {
                            void ctx.refresh();
                        },
                    }),
                }),
            }));
        }
        const kpis = el("div", { className: "grid grid-3" });
        kpis.append(statCard({
            label: "状态",
            value: model.up ? "在线" : "离线",
            hint: model.up ? `等待队列 ${fmtNumber(model.waiting)}` : "引擎不可达",
            icon: "activity",
            tone: model.up ? "success" : "danger",
        }), statCard({
            label: "模型",
            value: text(model.model),
            hint: model.path ? text(model.path) : undefined,
            icon: "cpu",
            tone: "accent",
        }), statCard({
            label: "生成速度",
            value: `${fmtNumber(model.decode_tps)} tok/s`,
            hint: "decode 速度",
            icon: "activity",
            tone: "accent",
        }), statCard({
            label: "运行时长",
            value: formatUptime(model.uptime_seconds),
            icon: "dashboard",
            tone: "accent",
        }), statCard({
            label: "in-flight",
            value: fmtNumber(model.in_flight),
            hint: `等待 ${fmtNumber(model.waiting)}`,
            icon: "activity",
            tone: "accent",
        }), statCard({
            label: "TTFT",
            value: `${fmtNumber(model.ttft_ms)} ms`,
            hint: "首 token 延迟",
            icon: "activity",
            tone: "accent",
        }));
        content.appendChild(kpis);
        const detailRows = [
            { field: "模型路径", value: text(model.path) },
            { field: "上下文长度", value: model.context === null ? "—" : fmtNumber(model.context) },
            { field: "并发槽位", value: model.slots === null ? "—" : fmtNumber(model.slots) },
            { field: "KV 量化", value: text(model.kv_dtype) },
            { field: "Dense 量化", value: text(model.dense_dtype) },
            { field: "视觉能力", value: boolText(model.vision) },
            { field: "工具调用", value: boolText(model.tools) },
            { field: "推理模式", value: boolText(model.reasoning) },
            { field: "GPU", value: text(model.gpu) },
            { field: "CUDA", value: text(model.cuda) },
            { field: "引擎版本", value: text(model.version) },
            { field: "累计 prompt token", value: fmtNumber(model.prompt_tokens) },
            { field: "累计生成 token", value: fmtNumber(model.generation_tokens) },
        ];
        const detailTable = table({
            columns: [
                { key: "field", label: "项目" },
                {
                    key: "value",
                    label: "值",
                    render: (row) => el("span", { className: "mono", text: row.value }),
                },
            ],
            rows: detailRows,
            rowKey: "field",
        });
        content.appendChild(card({
            title: "运行时详情",
            subtitle: "引擎上报的模型与量化信息",
            body: detailTable,
        }));
        const sparkCard = card({
            title: "生成速度",
            subtitle: "decode tok/s 采样趋势",
            body: model.series.length > 0
                ? sparkline({
                    values: model.series.map((sample) => sample.decode_tps),
                    height: 64,
                    ariaLabel: "decode tok/s 采样趋势",
                })
                : emptyState({ title: "暂无采样", hint: "采样器尚未写入指标。", icon: "activity" }),
        });
        const concurrencyChart = chart({
            type: "line",
            series: [
                {
                    name: "in-flight",
                    points: model.series.map((sample) => ({
                        x: timeLabel(sample.ts),
                        y: sample.in_flight,
                    })),
                },
            ],
            height: 220,
            yFormat: (value) => fmtNumber(value),
            ariaLabel: "最近两小时并发请求数",
        });
        const charts = el("div", { className: "grid grid-2" });
        charts.append(sparkCard, card({
            title: "并发请求",
            subtitle: "最近两小时 in-flight 变化",
            body: concurrencyChart,
        }));
        content.appendChild(charts);
        const links = el("div", { className: "toolbar" });
        links.append(externalLink("打开 /test", "/test"), externalLink("打开 /docs", "/docs"));
        content.appendChild(card({
            title: "引擎工具",
            subtitle: "引擎自带的测试页与 API 文档",
            body: links,
        }));
        root.appendChild(content);
        return root;
    })();
}

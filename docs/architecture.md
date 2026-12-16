# thor-llm 架构

日期：2026-12-15。范围：单台 NVIDIA DRIVE Thor（`192.168.50.88`）。

## 目标

- 一个项目目录承载引擎、FastAPI 后端、TypeScript 前端（对话页与控制台）。
- 对外只有一个入口 `:80`；引擎只监听回环。
- 管理员进入 `/dashboard` 即看到全部管理内容；普通用户只看到个人资源，后端强制 403。
- 前端全 TypeScript；后端 RBAC 与 API Key 是唯一权限来源。
- `pico-thor-qwen4` 上游代码已同步至 **v0.10.0**（NVFP4 + DFlash2-Agent），vendored `backend/engine/src` 与最新上游逐字节一致；只读参考副本在 `temp/pico-thor-qwen4-latest/`（不含 `.git`），差异仅限部署包装脚本/README。引擎、监控台与部署边界按 thor-llm 集成；`pico-qwen4`（NVFP4+DFlash2）与 llama.cpp `thor-engine`（GGUF+PLE+MTP）双引擎并存，按选中模型及其持久化 profile 自动选择。

## 非目标

- 不重写 CUDA 内核，不做多机推理。
- 不做模型热切换；单模型常驻。
- 不运行 DeepSeek Harness 进程；没有 3080 端口与工作区概念。

## 目录

```text
thor-llm/
  backend/           # FastAPI 应用 + 引擎 + 部署脚本
    engine/          # pico-thor-qwen4 v0.10.0 CUDA 引擎源码 + Web 监控/测速台 + serve.sh（双引擎/模型 profile 消费；src/ 与上游一致）
    deploy/
      units/         # 两个 systemd 单元：thor-engine / thor-llm（后端直接监听 :80）
      persist/       # 冷启动恢复与备份
      install.sh
      rollback.sh
    templates/       # 前端构建产物：chat.html、dashboard.html（不手改）
    static/ui/       # 前端构建产物：JS/CSS/vendor/图标/manifest/sw（不手改）
    tests/           # 后端、RBAC、遥测、LoRA 融合（test_lora_merge.py）、模型 profile（test_model_profiles.py）测试
    scripts/         # dev.py / fake_engine / package.sh / reset_password.py / merge_lora_nvfp4.py / bench_fable_models.py
  temp/              # 本地临时文件；pico-thor-qwen4-latest/ 为最新上游只读参考副本（不含 .git）
  frontend/          # TypeScript 前端工程
    src/             # 对话页、控制台、core/、components/、styles/、模板
    build.mjs        # tsc + 复制模板/样式/vendor
    package.json     # typecheck / build
  docs/
```

## 请求链路

```text
client
  | :80 (直接进入 FastAPI，无 Caddy/反向代理进程)
  v
thor-llm backend (FastAPI, backend/app.py，监听 0.0.0.0:80)
  |-- /                    chat UI（渲染 backend/templates/chat.html；未登录弹居中 modal）
  |-- /dashboard           admin console（渲染 backend/templates/dashboard.html）
  |-- /ui/*                static assets（backend/static/ui，源码在 frontend/src）
  |-- /api/ui/*            RBAC / users / roles / keys / usage / settings / conversations
  |-- /v1/*                Bearer key -> engine, strip Authorization（api_enabled 可开关，关闭 404）
  |-- /docs                Swagger + /openapi.json（docs_enabled 可开关，关闭 404）
  |-- /test/               engine Web dashboard + telemetry（test_enabled 可开关，关闭 404）
  |
  +--> 127.0.0.1:8091 thor-engine（仅回环内部调用）
```

引擎的 `PICO_*` 变量是上游引擎原生契约；对外部署变量统一 `THOR_*`，由 `backend/engine/serve.sh` 映射。

### 双引擎、模型库与每模型 Profile

- **模型产物**：`/zeekr_data/pico-models/Qwen4-35B-A3B-NVFP4`（只读基座）、`Qwen4-35B-A3B-Fable-5-NVFP4`（Fable LoRA 融合稀疏覆盖目录）、`Qwen4-35B-A3B-DFlash2-Agent`（草稿）；`/zeekr_map/models` 存放 Fable Q8_0 GGUF 与 engram 伴随文件。融合目录由 `backend/scripts/merge_lora_nvfp4.py` 生成：250 个 BF16 LoRA 目标权重按 `W' = W + (alpha/rank) * (lora_B @ lora_A)`（FP32 累加 → BF16 nearest-even）写入 `aaa-fable-lora-merged-dense.safetensors`，重写 `model.safetensors.index.json`，生成 `fable_lora_manifest.json`，原 11 个 shard 硬链接复用，基座文件不变。上游 `SafetensorsRepo::open` 按 shard 文件名排序解析并 `emplace`（同名首次插入生效），`aaa-` 前缀使融合权重覆盖旧张量；`--verify-only` 模拟该规则校验完整性，上游 C++/CUDA 源码不修改。
- **发现**：`backend/model_registry.py` 扫描 GGUF 根 `/zeekr_map/models`、`/zeekr_data/models`，并扫描 NVFP4 根 `/zeekr_data/pico-models`（可由 `THOR_MODEL_ROOTS`/`THOR_NATIVE_MODEL_ROOTS` 配置）下满足 `config.json` 为 `Qwen4MoeForConditionalGeneration` / 带 `quantization_config` 且有 safetensors index 或文件目录；排除 `DFlash2DraftModel` 等草稿目录。文件消失的记录保留在 SQLite 但接口/界面不显示。
- **SQLite profile**：`model_records` 增加 `engine`（`pico` / `llama_cpp`）与 `profile_json`（`{"engine", "runtime": {...}, "model_options": {...}}`），幂等 `ALTER TABLE` 迁移。默认 profile 由 `default_profile(record)` 生成并持久化，历史自定义字段优先保留：Fable NVFP4 为 `dense_dtype/kv_dtype=fp8`、`max_context=262144`、`max_slots=1`、`ple_cache_mb=2048`、`kv_ram_cache_gb=0`、`dflash2=auto`；Fable GGUF 为 `max_context=262144`、`max_slots=1`、`gpu_layers=999`、`flash_attn=on`、`cache_type_k/v=q4_0`、`threads=8`、`batch_size/ubatch_size=512`、`ple=<engram>`、`mtp=true`、`mtp_n_max=2`、`load_mode=mmap`、`lazy_mode=on`、`override_tensor=per_layer_token_embd=CPU`。
- **model.env 与优先级**：选择模型写 `model_selection` 与 `/zeekr_data/thor-llm/config/model.env`（legacy `default.path` + `THOR_SELECTED_ENGINE/KIND/MODEL/ENTRY/DFLASH2_DIR` 及全部 `THOR_SELECTED_*` runtime/选项键）。`serve.sh` 优先级为 `THOR_SELECTED_*`（profile）> `THOR_*`/`PICO_*`（`config/engine.env`/unit）> 内置默认；`THOR_SELECTED_ENGINE` 选择引擎，缺省兼容旧 kind 判定（nvfp4→pico，gguf→llama_cpp），`THOR_FORCE_GGUF=1` 可强制 GGUF。`ensure_hugepages.sh` 读取同一 `model.env`（`THOR_MODEL_SELECTION`）：GGUF 目标 0，pico 为 `THOR_HUGEPAGES`/`PICO_HUGEPAGES`（默认 16384），保留 <90% 归零回退与 `*partition*manager*.service` mask。
- **API 契约**：`GET /api/ui/models` 返回记录含 `engine` 与 `profile`；`PUT /api/ui/models/default` 选择模型；`GET /api/ui/model` 运行中信息保持兼容；`GET/PUT /api/ui/engine/config` 读写全局 `engine.env` 并重启引擎，`PUT` 同时把共享 runtime 字段同步到当前选中模型 `profile_json.runtime` 并重写 `model.env`。
- **评测脚本**：`backend/scripts/bench_fable_models.py` 通过 SSE 跑 4 个可自动判题编码任务（LRU、二分修复、拓扑排序、SQLite SQL），统计 `prompt_n`/`predicted_n`/`predicted_per_second`/`prompt_per_second`/TTFT/wall，用于融合 NVFP4、基座 NVFP4、Fable GGUF 三组对比。

### `/test/` 遥测来源

页面文件是上游 `pico-thor-qwen4` v0.10.0 `engine/web/` 原样拷贝,一个字节不改;原生 pico 引擎运行时,
后端把 `/test/api/state`、`/test/api/state/stream`、`/test/api/logs`、`/test/api/logs/stream`、
`/test/api/pricing`、`/test/api/totals-reset`、`/test/api/bench`、`/test/api/monitor`、`/test/api/monitor/clear`
以及 `/test/health`、`/test/metrics`、`/test/tokenize` 直接代理到引擎原生 `/status`、`/api/*`、`/tokenize`。
仅在 GGUF/llama.cpp 回退时,才由 `backend/testapi.py` 轮询 `/slots`、`/metrics`、`/props` 重建同一套 JSON。

GPU 负载与温度取自 `tegrastats --interval 1000`:`GR3D_FREQ` 是利用率,`gpu@` 是温度,
`RAM` 行给统一内存。板子上没有 `tegrastats` 时退回 `0` / `-`,不影响其余遥测;
`THOR_TEGRASTATS` 可覆盖命令,本机用 `backend/scripts/dev.py --fake-tegra` 喂合成数据。

#### GPU 功耗读取逻辑

`backend/testapi.py` 的 `_PowerProbe` 按两条来源依次尝试,单位统一折算成瓦(W):

1. `tegrastats` 行里的电源导轨。正则匹配 `VDD_*` / `POM_*` / `INA*` 后跟 `mW` 数值
   (例如 `VDD_GPU 12345mW`),除以 1000 得瓦;GPU 取 `VDD_GPU`,没有时取 `INA_GPU`。
2. `/sys/class/hwmon/hwmon*/power*_input`。读同目录 `power*_label`(缺失时用 `name`),
   label 小写后含 `gpu` 的导轨才采用,原始单位 µW,除以 1,000,000 得瓦。
   hwmon 目录每 10 秒重新探测一次。

命中任一条: `hardware.gpus[0].power` 为该瓦数,`history.gpus[0].power` 累积采样点,
页面原生功耗图和 `Avg/Min/Max` 自动出现(不改页面文件)。

两条都没有时: `hardware.gpus[0].power` 为 `null`、历史为空,页面不画功耗图;
后端在 Logs 打**一条** warn(同一原因不重复),报文含实际扫到的 hwmon 传感器名和缺失原因:
`功耗不可用：tegrastats 未输出 VDD_GPU/POM_* 等电源字段，hwmon 也没有 GPU 电源节点（现有传感器：…）。`

这块车机板的实测结论(读数拿不到的原因):

- 板上 `tegrastats` 是裁剪过的,没有任何 `VDD_*` / `POM_*` 电源字段,`--readall` /
  `--save_cfg` 也不会产出;
- `hwmon` 只有 `tmp451` 温度传感器,没有 `power*_input` 节点;
- I2C 总线上 `0x40` 被 GMSL 串行器占用,没有 INA3221 类电流计;
- 整车电压/电流只在 MCU 的 NvShell(`showvoltages`)里,SoC 侧没有到 MCU 的串口通道。

`THOR_TEGRASTATS` 覆盖 tegrastats 命令(本机 `backend/scripts/dev.py --fake-tegra` 喂带
`VDD_GPU` 的合成行),`THOR_HWMON` 指向别的 sysfs 根以便测试。
单测: `backend/tests/test_dashboard.py` 的 `PowerTelemetryTests`(mW 解析转瓦、hwmon
GPU 导轨、缺失原因包含传感器名)。

## 端口

| 端口 | 绑定 | 单元 |
|---|---|---|
| 80 | 0.0.0.0 | `thor-llm.service`（FastAPI/Uvicorn，`AmbientCapabilities=CAP_NET_BIND_SERVICE`） |
| 8091 | 127.0.0.1 | `thor-engine.service`（仅内部回环） |

没有 Caddy、没有 DeepSeek Harness 进程；8092 不再使用。`docs_enabled`、`test_enabled`、`api_enabled` 三个功能开关默认开启，保存在 SQLite `config`，管理员在控制台设置页独立启停，关闭时对应路径返回 404。

请求守卫中间件(`backend/security.py` + `app.py:request_guard`)统一处理:功能开关、`/api/ui/*` 写请求的 Origin/Referer/Sec-Fetch-Site CSRF 校验、CSP/安全响应头、`/api/ui/*` 的 `no-store`,以及 HTTPS 下的 HSTS。HTTPS 由 `backend/serve.py` 按 `/etc/thor-llm/backend.env` 可选启用;TLS 下 Cookie 自动加 `Secure`。

对话 URL 与 chat.deepseek.com 对齐:每条会话在 SQLite `conversations.hash_id` 保存唯一 UUID v4(旧数据启动时自动补齐),后端提供 `/a/chat/s/{hash_id}`(及兼容路径 `/chat/s/{hash_id}`、旧数字 `/a/chat/s/{id}` / `/chat/{id}`)直接渲染 `chat.html`;前端 `components/chat/conversation-routing.ts` 负责解析、规范化和 `pushState/replaceState`,新建对话/首条消息立即生成 UUID 与 `/a/chat/s/<uuid>` URL,前进后退与刷新按 hash_id 恢复(旧数字路径自动归一化到 UUID)。网页对话请求引擎时附加隐藏的无工具系统约束与用户消息后的瞬时系统提醒,禁止输出 `<tool_use>`/`<tool_call>` 等工具调用标记;流式检测到工具标记或原生 `tool_calls` 时中止本次生成、发送 `reset` 事件清空前端草稿并重试(最多 2 次),最终兜底剥离工具标记返回说明文本;`/v1/chat/completions` 仍原样转发 `tools`。

## 环境变量

| 变量 | 用途 | 默认 |
|---|---|---|
| `THOR_ENGINE_URL` | 后端到引擎 | `http://127.0.0.1:8091` |
| `THOR_ENGINE_WEB` | 引擎 Web 目录 | `/zeekr_data/thor-llm/engine/web` |
| `THOR_DB` | SQLite | `/zeekr_data/thor-llm/state.sqlite` |
| `THOR_SECRET` | Fernet 密钥 | `/zeekr_data/thor-llm/secret.key` |
| `THOR_UI_DIR` | 前端静态资源目录 | `backend/static/ui`（部署为 `/zeekr_data/thor-llm/backend/static/ui`） |
| `THOR_TEMPLATES_DIR` | HTML 模板目录 | `backend/templates`（部署为 `/zeekr_data/thor-llm/backend/templates`） |
| `THOR_MODEL_DIR` | 原生 NVFP4 默认模型目录（未选择模型时） | `/zeekr_data/thor-llm/models/Qwen4-35B-A3B-NVFP4` |
| `THOR_DFLASH2_DIR` | DFlash2-Agent 草稿模型目录 | `/zeekr_data/thor-llm/models/Qwen4-35B-A3B-DFlash2-Agent` |
| `THOR_MODEL_SELECTION` | 模型选择/每模型 profile 环境文件 | `/zeekr_data/thor-llm/config/model.env` |
| `THOR_SELECTED_*` | 选中模型的引擎与 profile 参数（`ENGINE`/`KIND`/`MODEL`/`ENTRY`/`DFLASH2_DIR`/`DENSE_DTYPE`/`KV_DTYPE`/`MAX_CONTEXT`/`MAX_SLOTS`/`PLE_CACHE_MB`/`KV_RAM_CACHE_GB`/`GPU_LAYERS`/`FLASH_ATTN`/`CACHE_TYPE_K/V`/`THREADS`/`BATCH_SIZE`/`UBATCH_SIZE`/`PLE`/`MTP`/`MTP_N_MAX`/`LOAD_MODE`/`LAZY_MODE`/`OVERRIDE_TENSOR`），优先级高于 `THOR_*`/`PICO_*` | 由 `model.env` 提供 |
| `THOR_MODEL_ROOTS` / `THOR_NATIVE_MODEL_ROOTS` | GGUF / NVFP4 发现根覆盖（测试环境） | `/zeekr_map/models`+`/zeekr_data/models` / `/zeekr_data/pico-models` |
| `THOR_FORCE_GGUF` | 强制走 llama.cpp GGUF 路径 | `0` |
| `THOR_PICO_BIN` / `THOR_GGUF_BIN` | 原生 / GGUF 回退二进制路径 | `engine/build/pico-qwen4` / `engine/build/thor-engine` |
| `THOR_HUGEPAGES` | 原生模式 HugePages 数量(2MiB/页) | `16384`(1×262K 档位) |
| `THOR_PLE_CACHE_MB` | PLE ngram 磁盘缓存(MB) | `2048` |
| `THOR_MAX_SLOTS` | 槽位(可由引擎设置页修改) | `1` |
| `THOR_MAX_CONTEXT` | 上下文(可由引擎设置页修改) | `262144` |
| `THOR_ENGINE_ENV` | 引擎参数配置文件 | `/zeekr_data/thor-llm/config/engine.env` |
| `THOR_GPU_LAYERS` / `THOR_THREADS` | GGUF GPU 层数 / 线程数 | `999` / `8` |
| `THOR_BATCH_SIZE` / `THOR_UBATCH_SIZE` | GGUF Batch / UBatch | `512` / `512` |
| `THOR_FLASH_ATTN` | GGUF Flash Attention(`on`/`off`) | `on` |
| `THOR_CACHE_TYPE_K` / `THOR_CACHE_TYPE_V` | GGUF KV 缓存类型 | `q4_0` |
| `THOR_KV_DTYPE` / `THOR_DENSE_DTYPE` | Pico KV / Dense 精度 | `fp8` |
| `THOR_KV_RAM_CACHE_GB` | Pico KV RAM 缓存(GB) | `0` |
| `THOR_ALIAS` | 模型别名 | `qwen4-35b-a3b` |
| `THOR_PORT` | 引擎端口 | `8091` |
| `THOR_SSL_CERTFILE` / `THOR_SSL_KEYFILE` | 可选 HTTPS 证书与私钥 | 未设置(HTTP) |
| `THOR_TRUST_PROXY` | 信任 `X-Forwarded-Proto/For`(仅在反代后) | 关闭 |
| `THOR_DOCS` | 文档开关覆盖（`on/off`） | 读取 `config.docs_enabled`（默认 `true`） |
| `THOR_TEST` | 测试页开关覆盖（`on/off`） | 读取 `config.test_enabled`（默认 `true`） |
| `THOR_API` | 推理 API 开关覆盖（`on/off`） | 读取 `config.api_enabled`（默认 `true`） |

## RBAC

权限码：`chat.use`、`settings.write`、`keys.self`、`search.self`、`users.read`、`users.write`、`roles.manage`。

内置角色：

- `admin`：全部权限。
- `user`：`chat.use`、`settings.write`、`keys.self`、`search.self`。

自定义角色可勾选任意权限；`users.write` 决定是否按管理员账号处理。最后一个活跃管理员不能被删除、禁用或降级。

控制台按 `me.permissions` 渲染导航；所有管理 API 在服务端再次校验，前端隐藏不是权限边界。

## 前端

- 源码：`frontend/src/*.ts`，无框架、原生 DOM ES Modules；严格 TypeScript。
- 构建：`cd frontend && pnpm install --frozen-lockfile && pnpm run typecheck && pnpm run build`，输出 JS/CSS/vendor 到 `backend/static/ui`，输出模板 `chat.html`、`dashboard.html` 到 `backend/templates`（由后端注入 `{{SITE_NAME}}` 等占位符）。
- 品牌：默认标题为 `Thor LLM`，默认 DeepSeek 预设直接使用 `chat.deepseek.com` 官方 `favicon.svg`（`backend/static/branding/deepseek.svg`，50×50 蓝色鲸鱼，与 `/brand/logo`、`/brand/icon`、`/icon.svg` 一致）；管理员可在 **控制台 → 设置 → 品牌标题、Logo 与图标** 修改标题（1–64 字符）、切换 DeepSeek / Qwen / OpenAI / Anthropic / Gemini / Meta / Mistral / Ollama 预设或上传自定义 Logo / favicon。标题保存到 `config.site_name`，标识保存到 SQLite `branding` 表，重启后端后仍生效；旧默认 `thor-llm`/`pico` 在迁移时改为 `Thor LLM`。`frontend/src/core/brand.ts` 启动时请求 `GET /api/branding`，通过 `/brand/logo`、`/brand/icon` 渲染并同步 `<link rel="icon">`；`backend/branding.py` 提供 8 个预设路径、SVG 图标生成与 SQLite 持久化；`/icon.svg`、`/favicon.ico`、`/manifest.webmanifest`（含动态 `name`/`short_name`）均反映当前品牌。
- 对话页：chat.deepseek.com 的问答交互皮囊（左侧会话侧栏 + 顶部模型信息 + 居中对话列 + 思考折叠 + 圆角输入框 + 欢迎页）；登录/注册/系统初始化均为页面中央 Modal，`/` 始终是对话页。登录 Modal 含忘记密码说明、《服务条款》《隐私政策》弹窗；注册必须勾选同意条款与隐私政策；文案常量在 `frontend/src/core/legal.ts`，与 `docs/PRIVACY.md`、`docs/TERMS.md` 保持同步。管理员可在控制台重置用户密码；服务器侧可使用 `backend/scripts/reset_password.py <用户名>`。
- 组件化：前端按职责拆为 `components/settings/*`（设置弹窗壳层 + controls + number-stepper + stop-words + 六个分区）、`components/chat/*`（disclosure-row / reasoning-row / web-search-block / 消息与输入模块）、`components/platform/*`（api-keys 与 usage 控制器/表格/图表/弹窗）以及 `components/` 通用控件；页面文件只做薄封装，便于后续移植到不同硬件/终端形态。详见 `docs/components.md`。
- 设置弹窗：Grok 风格左右分栏（左侧六个分区导航、右侧内容区；「开发者」用代码图标），分区包括通用 / 显示 / 采样与惩罚 / 工具 / 开发者 / 导入导出，字段契约见 `docs/frontend-redesign.md` §3.2。弹窗内所有控件采用 `box-sizing: border-box` 与统一 38px 高度，数值项使用 `NumberStepper`（−/+ 与输入框组合，无原生 spinner），停止词编辑器输入框与添加按钮同高且 nowrap；栅格使用 `auto-fit minmax()` 避免挤压。
- 对话过程块：对齐 DSH。CoT 使用 24px `DisclosureRow`（思考图标/标题/首行摘要/展开正文/运行中 shimmer），搜索使用 `WebBlock` 卡片（provider/query/编号来源/安全链接/摘要/320px 滚动/空结果态）；仅在存在实际内容时渲染；历史消息中的系统搜索记录会转换为 assistant 的过程块，保持 `user → assistant(search/reasoning/answer)` 顺序。
- 侧栏与历史管理：展开态含品牌 Logo、`+ 开启新对话`、历史对话分组列表、历史搜索框；桌面收起后保留 64px 图标栏并显示 Logo/展开/新建/搜索/头像。历史搜索通过 `GET /api/ui/conversations?q=` 同时匹配标题与消息内容（`match_snippet` 高亮摘要）；每条历史通过 `…` 菜单重命名或确认删除；移动端为抽屉。
- 控制台：保留 `pages/*` 功能与 hash 路由；移动端侧栏 drawer。`#/keys` 与 `#/usage` 使用 DeepSeek Platform 风格，`components/platform/*` 复用控制器，支持管理员/普通用户两种 scope；用量接口支持 `?days=7|14|30`。`#/model` 模型库显示每个模型路径与复制路径按钮；`#/settings` 按分类导航拆分「对话与生成 / 外观与品牌 / 账号与安全 / 站点与功能」，支持 `?section=` 深链。
- 完整设计契约：`docs/frontend-redesign.md`、`docs/components.md`。

## 数据

SQLite 表：`users`、`sessions`、`api_keys`、`settings`、`search_configs`、`conversations`、`messages`、`request_log`、`metrics_samples`、`roles`、`role_permissions`、`user_roles`、`config`、`branding`、`model_records`、`model_selection`。`branding` 保存管理员选择的 Logo 预设或自定义 Logo/图标二进制，以及更新时间；重启后端后仍生效。`settings` 中的 `search_mode`（`random` / `merge`）控制多搜索源使用策略。`model_records` 保存模型文件记录、`engine` 与每模型 `profile_json`；`model_selection`（id=1）保存当前选中模型与 `selected_at`。

### 网络搜索多源与有效性

- `search_configs` 可同时有多行 `active=1`，不再互斥；`/api/ui/search` 返回 `{providers, valid_count, enabled, mode}`，每个 provider 带 `usable`。
- 标准搜索源要求已保存非空 API Key；`custom` 要求 MCP 地址以 `http://` 或 `https://` 开头。不可用的源无法启用。
- `PUT /api/ui/settings` 开启 `search_enabled=true` 时校验至少存在一个启用且可用的搜索源，否则返回 400；禁用/清空最后一个有效源时自动把 `search_enabled` 写回 `false`，旧版本遗留的无效开启状态在加载设置时自动修复。
- `random`：随机选一个有效源，失败自动切换到下一个；`merge`：并发调用所有有效源，按 URL/标题去重合并（最多 8 条）。
- 搜索 SSE 事件带 `provider`、`query`、`results`；服务端持久化 `search_json = {kind:'web_search', query, provider, results}`（旧版数组记录仍兼容），前端历史回放渲染为 DSH WebBlock。
- `GET /api/ui/usage?days=N`（1–90，默认 14）返回对应天数序列与同时间窗的 `by_key`/`by_user`/`recent`；响应带 `days`。

Key 只存 SHA-256；新 Key 前缀 `sk-thor-`，旧 `sk-pico-` 兼容。搜索密钥用 Fernet 加密。

## 验收

- `cd backend && python -m unittest discover -s tests -v` 全过（含 `test_lora_merge.py`、`test_model_profiles.py` 及部署/前端契约测试）。
- 融合目录 `merge_lora_nvfp4.py --verify-only` 通过、基座 SHA 不变；`/zeekr_data/thor-llm/config/model.env` 含所选模型的全部 `THOR_SELECTED_*` 键。
- `cd frontend && pnpm run typecheck && pnpm run build` 无错误。
- `systemctl is-active thor-engine thor-llm` 全 active；`ss -ltnp` 仅 `*:80`（python3）与 `127.0.0.1:8091`（thor-engine）。
- 80 端口 `/`（对话页 + 居中登录/初始化 modal）、`/dashboard`、`/docs`、`/test/`、`/v1` 正常；后台开关可分别关闭并在重启后保持。
- 普通用户访问管理 API 返回 403；管理员可用。
- 对话页无管理按钮；`/test/` 仍为原 pico 页面。
- 旧 Key 可用；新 Key `sk-thor-` 可用；`/v1` 返回 200。
- 重启后两个单元（`thor-engine`、`thor-llm`）自动恢复。
- 两个 Fable 条目（融合 NVFP4 / GGUF Q8_0）可往返切换，分别以对应引擎与默认 profile 启动，缺失模型文件隐藏但 SQLite 历史保留。

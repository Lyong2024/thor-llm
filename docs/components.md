# 前端组件拆分与可移植架构

日期:2026-12-16。目标:把 UI 拆成职责单一、数据驱动、与具体硬件解耦的组件,支持后续移植到
不同加速卡/主机/终端形态,以及继续扩展设置、对话过程与平台控制台能力。

## 1. 目录结构

```text
frontend/src/
├── core/                    # 跨页面基础层:api / dom / brand / theme / store / settings / legal / markdown
├── components/              # 通用基础组件:button / input / dialog / table / chart / toast / card ...
│   ├── settings/            # 设置弹窗域
│   │   ├── types.ts         # SettingsContext 等契约
│   │   ├── shared.ts        # 常量、预设、校验、设置合并
│   │   ├── controls.ts      # field / select / toggle / numberField 工厂
│   │   ├── number-stepper.ts# 独立 −/+ 数字步进器(无原生 spinner)
│   │   ├── stop-words.ts    # 停止词 chip 编辑器
│   │   └── sections/        # general / display / sampling / tools(+tools-search-row) / developer / io
│   ├── model/               # 模型/引擎域
│   │   └── engine-settings.ts # Schema 驱动的引擎参数表单(上下文/槽位/批处理/缓存/精度/别名)
│   ├── chat/                # 对话页域
│   │   ├── types.ts         # 对话消息、附件、Timings、聊天状态类型
│   │   ├── conversation-routing.ts # /a/chat/s/<id> 解析、规范化与 pushState
│   │   ├── sidebar.ts       # 侧栏:新对话、搜索、会话列表、用户菜单
│   │   ├── composer.ts      # 输入区:附件、深度思考/联网搜索开关、粘贴长文本、发送
│   │   ├── message-view.ts  # 消息线程:分组/变体/分支编辑/建议/消息节点/流式统计 patch
│   │   ├── reasoning-row.ts # DSH 风格 CoT 稳定披露行(实时展开,无 shimmer)
│   │   ├── web-search-block.ts # DSH WebBlock 搜索来源卡片
│   │   ├── message-icons.ts   # DSH 16px SVG 操作图标
│   │   ├── message-actions.ts  # 复制/重生成/编辑/统计操作
│   │   └── model-dialog.ts  # 模型信息弹窗
│   └── platform/            # DeepSeek Platform 风格控制台域
│       ├── platform-header.ts / platform-notice.ts / segmented-control.ts
│       ├── clipboard.ts / status-indicator.ts / loading-state.ts / errors.ts
│       ├── api-keys/        # 类型、摘要、工具栏、表格、创建弹窗、一次性密钥弹窗、控制器
│       └── usage/           # 类型、指标摘要、图表卡、明细表、控制器
├── pages/                   # 薄页面入口:只做权限/路由适配
└── styles/                  # tokens / dsh-platform / app / chat / settings / auth / platform
```

`settings-modal.ts`(341 行)、`chat.ts`(约 810 行)、`pages/admin-keys.ts` / `user-keys.ts` /
`usage.ts`(各 6 行)都只承担编排或适配职责;具体视图与交互在各域组件中。

## 2. 组件契约原则

1. **纯视图 + 显式回调**:视图组件不直接修改全局状态,通过 options/context 注入数据与动作
   (如 `NumberStepper` 的 `onInput`、`ReasoningRow` 的 `open/onToggle`、`keys-controller` 注入
   scope 与 API 调用)。
2. **域内拆分**:复杂弹窗/页面按功能分区/子视图拆文件,单文件尽量 < 400 行;跨页面复用的
   控件放入 `components/` 顶层或对应域目录。
3. **设计令牌隔离**:颜色/间距/圆角来自 `styles/tokens.css` 与 DSH 令牌
   (`dsh-platform.css`, `--dsw-alias-*`),不写死硬件/平台相关配色;平台页专用视觉收口在
   `styles/platform.css` 的 `.pf-*` 命名空间。
4. **响应式默认**:所有域组件支持窄屏(390px)与桌面;表格外包水平滚动容器,分段控件可滚动,
   弹窗内容自适应视口。
5. **无框架依赖**:原生 DOM + 严格 TypeScript ES Modules,便于嵌入不同宿主(桌面壳、移动端
   WebView、车机不同分辨率屏幕)而不绑定 React/Vue 运行时。

## 3. 与硬件环境解耦

- 前端只依赖后端稳定接口,不感知 GPU 厂商或引擎类型:
  - 对话:`POST /api/ui/conversations/{id}/messages`(SSE 事件 `delta` / `stats` / `search` / `done` / `error`;`stats` 实时推送 token 数与 tok/s,`done.timings` 提供最终精确统计并随消息持久化)
  - 设置:`GET/PUT /api/ui/settings`(字段契约见 `docs/frontend-redesign.md` §3.2)
  - 搜索:`GET/PUT /api/ui/search`、`/api/ui/search/test`
  - 模型信息:`GET /api/ui/model`、`/api/ui/models`、`/api/ui/providers`;模型库由 `backend/model_registry.py` 扫描 GGUF 根 `/zeekr_map/models`、`/zeekr_data/models` 与原生 NVFP4 根 `/zeekr_data/pico-models`（读取 `config.json`,仅收录 `Qwen4MoeForConditionalGeneration`/带 `quantization_config` 且含 safetensors 的目录,排除 `DFlash2DraftModel` 等草稿模型）,每条记录保存到 SQLite `model_records`（含 `engine` 与每模型 `profile_json`）与 `model_selection`,缺失文件的记录仅保留历史但不出现在接口/界面。`GET /api/ui/models` 每条返回 `engine`（`pico`/`llama_cpp`）与解析后的 `profile`;选择模型写 `config/model.env`（`THOR_SELECTED_*`,优先级高于 `THOR_*`/`PICO_*`）,Fable 等缺 PLE 的 GGUF 自动关联 `engram`/`ple` 文件并传 `--ple`,含 MTP 头时启用 draft-mtp。`PUT /api/ui/engine/config` 除写 `engine.env` 外还同步当前选中模型 `profile_json.runtime` 并重写 `model.env`。管理员模型页（`pages/admin-model.ts`）按 `engine` 显示 `Pico NVFP4` / `llama.cpp GGUF` badge 与引擎说明,空态提示同时包含三个模型根目录,选中后轮询 `/api/ui/model` 直至就绪（最长 240 秒）,不重复拼参数。
  - 控制台:`/api/ui/keys*`、`/api/ui/usage?days=N`、`/api/ui/config*`、`/api/ui/branding`
  - 测试页:`/test/` 与 `/test/api/*`(原生 pico 时直通引擎 `/status`、`/api/*`;GGUF 回退由 `backend/testapi.py` 适配)
- 品牌 Logo/图标/标题、功能开关(`docs/test/api`)、模型信息均由后端配置返回,UI 不在源码中
  固化硬件型号或品牌文案(页面标题通过 `{{SITE_NAME}}` 注入)。
- 更换硬件平台时,推荐保持上述 HTTP/SSE 契约,只替换 `backend/` 中的引擎适配、模型管理、
  硬件遥测(`testapi.py` 的 tegrastats/hwmon 探测)即可复用全部前端组件。
- 新增硬件相关展示时,把探测结果放在后端 JSON 字段中(可选字段 + 缺省原因),前端组件按
  字段是否存在条件渲染,避免出现无数据的空卡片或假数据。

## 4. 关键组件行为备注

- **设置弹窗**:`box-sizing: border-box` 作用于 `.sm-panel` 全部后代;统一 `--sm-control-h: 38px`;
  数值输入使用 `NumberStepper`(校验 min/max/step/integer,到边界禁用按钮,支持键盘);
  停止词编辑器输入框与 `+ 添加` 同高且 `white-space: nowrap`;栅格使用
  `repeat(auto-fit, minmax(...))` 避免挤压。
- **DSH 过程块**:`ReasoningRow` 返回稳定的 `root + update(text, running)` 控制器,不再做整行
  DOM 替换或 shimmer 动画;无文本时隐藏,运行中标题 `思考中`、首行摘要实时更新,点击/Enter
  展开后正文随流式 delta 原位更新。`WebSearchBlock` 仅接受 http/https 链接,来源列表最高
  320px 滚动,空结果显示空态;历史记录中的系统搜索行在加载时转换并挂到后续 assistant 消息。
- **生成统计**:`message-view.ts` 原位更新 `.msg-live-stats`(`生成中 · tok/s · tok`)与最终 `.msg-actions .stats`(`tok/s · 生成 token · prompt token`);`show_message_stats` 同时控制流式与最终统计;历史加载从 `search_json.timings` 恢复,重新生成/分支均保留 timings。
- **消息操作**:`core/clipboard.ts` 统一提供安全上下文 Clipboard API + 非 HTTPS `execCommand`
  降级复制;`components/chat/message-icons.ts` 提供 DSH 16px SVG 图标;用户消息 hover 显示复制/
  编辑,助手消息固定显示复制/重新生成(最后一个助手分组始终可见,不受尾部错误提示影响)。
- **搜索错误**:`backend/search/providers.py` 把网络错误分类为 TLS/DNS/超时/拒绝/协议/HTTP
  状态并只带 host(不含密钥或 URL query);Tavily/Exa 失败后尝试 REST 回退;搜索 SSE 错误带
  `scope:"search"`,对话页只显示简洁的「联网搜索不可用」非阻断 notice,详细中文诊断由
  `core/search-errors.ts` 在管理后台搜索测试/搜索设置页展示。
- **登录/侧栏/品牌**:认证弹窗 `auth.css` 自带作用域 `box-sizing:border-box` 与流式宽度;
  对话侧栏 `.chat-brand-home` 与控制台 `.brand` 都是返回 `/` 的按钮;桌面侧栏收起以
  flex + margin-left/opacity/visibility 过渡并持久化状态,移动端抽屉配渐隐遮罩。
- **平台页面**:`api-keys/keys-controller.ts` 通过 `scope("admin"|"self")` 复用管理员与普通用户
  页面;`usage/usage-controller.ts` 在范围切换时使用独立 `AbortController` 重新拉取
  `/api/ui/usage?days=N`,并在原 DOM 中更新指标、图表与表格。
- **引擎设置**:`components/model/engine-settings.ts` 完全由 `GET /api/ui/engine/config` 返回的
  `fields` schema 驱动(integer/number/choice/text、min/max/step/group/unit/options),上下文
  提供 32K/64K/128K/256K 快捷值;组件只收集值并调用注入的 `onSave`,由页面调用
  `PUT /api/ui/engine/config`。未来不同硬件平台只需在 `backend/engine_config.py` 的 `FIELDS`
  增加字段,前端表单自动扩展,无需改页面代码。
- **模型库页面**:`pages/admin-model.ts` 展示模型名、类型 badge（`Pico NVFP4` / `llama.cpp GGUF`）、
  引擎列（`pico-qwen4 (NVFP4+DFlash2)` / `llama.cpp (GGUF+MTP)`）、大小/分片/状态/操作;`ModelEntry`
  类型含 `engine` 与 `profile`;选择后保存 profile 由后端完成并轮询运行态;模型加载慢时保留
  240 秒就绪窗口与加载提示。
- **上游参考**:`temp/pico-thor-qwen4-latest/` 为最新 `pico-thor-qwen4` v0.10.0 只读参考副本
  （不含 `.git`）;`backend/engine/src` 与上游一致,`backend/engine/README.md` 记录部署适配差异。
  引擎细节（DFlash2-Agent、Pairwise-DDTree/P1–P3、`PICO_*` 原生变量）见 `backend/engine/README.md`
  与上游文档。

## 5. 构建与依赖管理

- 默认包管理器为 **pnpm**(`frontend/pnpm-lock.yaml`, `packageManager: pnpm@12.29.0`)。
- 本地:`cd frontend && pnpm install --frozen-lockfile && pnpm run typecheck && pnpm run build`。
- 构建产物:`backend/static/ui`(JS/CSS/vendor/图标/manifest/sw)与 `backend/templates/*.html`;
  不要手改构建产物。CI 与 `backend/scripts/package.sh` 均默认使用 pnpm。

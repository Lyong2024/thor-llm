# thor-llm 前端重构设计（frontend / backend 分离）

日期：2026-12-15。范围：`C:\AI\thor-u\thor-llm`（部署到 `192.168.50.88:/zeekr_data/thor-llm`）。
本文件是本次前端重写的唯一契约；子任务按此实现，不再各自发明字段。

## 1. 已确认的需求

1. **frontend / backend 分离**：前端 TypeScript 源码独立成 `frontend/`；FastAPI 后端在 `backend/`。
   前端构建产出：
   - 静态 HTML 模板 → `backend/templates/`（`chat.html`、`dashboard.html`），后端渲染（注入 `{{SITE_NAME}}`）后返回；
   - 静态资源（ES Modules JS、CSS、vendor、icon、manifest、sw）→ `backend/static/ui/`，后端原样托管。
2. **品牌与视觉**：产品名 `thor-llm`，默认显示标题 `Thor LLM`（Logo 右侧标题可由管理员在控制台修改）；不再使用自绘波形 logo，也不再设计新 logo，
   直接使用 DeepSeek Harness 的鲸鱼 logo（`@deepseek-ai/dsh-client-ui-primitives` 的 `FishLogo` 路径，
   viewBox `0 0 23.16 17.04`）与 DSH 设计令牌（`dsh-platform.css`，主色 `#4d6bfe`）。
3. **对话页 = chat.deepseek.com 的问答交互皮囊**：
   左侧会话侧栏 + 左下用户按钮/菜单、顶部模型信息、居中对话列、思考折叠、Markdown/代码/KaTeX、
   底部圆角输入框（附件、深度思考、联网搜索、圆形发送按钮）、欢迎页。
4. **保留 llama.cpp WebUI（commit 67a17c17c `tools/ui`）的前端内容、交互与设置项**：
   General / Display / Sampling & Penalties / Tools / Developer / Import-Export 六个设置分区，
   全部采样参数（含 DRY、Dynamic Temperature、XTC、Typical P、samplers、custom JSON 等），
   消息统计、思考过程折叠、上下文信息、模型信息对话框、附件（文本/PDF）、停止词、预设、设置导入导出与对话导出。
5. **登录/注册/初始化 = 居中 Modal**：不新增路由页面；`/` 始终是对话页。
   未登录/首次运行时在页面中央弹出 modal（DeepSeek 风格：鲸鱼 logo + 用户名/密码 + 眼睛切换 + 行内错误 + 登录/注册切换）。
   登录成功后关闭 modal 并加载数据，不整页跳转。
6. **移动端适配**：侧边栏抽屉化、modal 宽度自适应、输入框与消息列 responsive。
7. **`/test/` 不变**：继续原样托管 `engine/web/`（`pico-thor-qwen4` 测试/监控页面），
   `gateway/testapi.py` 更名为 `backend/testapi.py`，遥测协议不变。
8. **先本机验证，再部署替换车机前端**。

## 2. 目录结构

```text
thor-llm/
├── frontend/                       # TypeScript 前端工程
│   ├── package.json                # typecheck / build
│   ├── tsconfig.json               # outDir: ../backend/static/ui
│   ├── build.mjs                   # tsc + 复制模板/样式/vendor
│   └── src/
│       ├── chat.ts                 # 对话页入口（DeepSeek 皮）
│       ├── app.ts                  # 控制台入口
│       ├── shell.ts / routes.ts    # 控制台外壳与路由
│       ├── pages/*.ts              # 控制台页面（用户/角色/Key/模型/搜索/设置/用量）
│       ├── components/             # dialog / auth-dialog / settings-modal / toast / …
│       ├── core/                   # api / dom / store / theme / markdown / brand / settings / types
│       ├── styles/                 # tokens / dsh-platform / chat / app / auth / settings
│       ├── chat.html               # 对话页模板（{{SITE_NAME}}）
│       ├── index.html              # 控制台模板（{{SITE_NAME}}）
│       ├── manifest.webmanifest / sw.js / icon.svg
│       └── …                       # 其余现有 TS 模块
├── backend/                        # FastAPI（原 gateway/）
│   ├── app.py auth.py db.py proxy.py testapi.py search/
│   ├── tests/
│   ├── requirements.txt
│   ├── templates/                  # 前端构建产物：chat.html, dashboard.html
│   └── static/ui/                  # 前端构建产物：*.js, styles/, vendor/, icon.svg, sw.js, manifest
├── engine/                         # CUDA 引擎 + engine/web（/test/ 原页面）
├── deploy/                         # units (thor-engine, thor-llm) / install / persist
├── docs/ scripts/
```

路径环境变量：
- `THOR_UI_DIR` 默认 `backend/static/ui`
- `THOR_TEMPLATES_DIR` 默认 `backend/templates`

## 3. 后端契约

### 3.1 页面路由

| 路由 | 行为 |
|---|---|
| `GET /` | 渲染 `templates/chat.html`（替换 `{{SITE_NAME}}`），`Cache-Control: no-store`；始终返回对话页，不再有独立 gate 页面 |
| `GET /dashboard` | 已登录：渲染 `templates/dashboard.html`（no-store）；未登录：302 `/` |
| `GET /ui/{rel}` | `backend/static/ui` 静态资源，`Cache-Control: no-cache` |
| `GET /icon.svg` `/manifest.webmanifest` `/sw.js` | 来自 `backend/static/ui` |
| `GET /docs` `/openapi.json` | 保持现有开关逻辑（`THOR_DOCS` / `config.docs_enabled`） |
| `GET /test/*` | 不变（`backend/testapi.py` 遥测适配 + `engine/web` 原页面） |
| `GET /v1/*`、`/api/ui/*` | 语义不变；新增设置字段与下文一致 |

模板渲染：`backend` 读 `THOR_TEMPLATES_DIR/<name>`，把 `{{SITE_NAME}}` 替换为站点名（HTML 转义），
`{{GATEWAY_VERSION}}` 替换为 `app.version`。前端源模板里写占位符，不在浏览器改写标题。

### 3.2 设置契约（`/api/ui/settings`）

后端 `settings` 表按用户存一份 JSON；`SettingsIn` 采用白名单，新字段全部加入 `SETTINGS_FIELDS` 与 `_fallback_settings()`。

**既有字段（保留）**：
`system_prompt, temperature, top_p, top_k, min_p, repeat_penalty, repeat_last_n, max_tokens, seed, stop,
provider_id, presence_penalty, frequency_penalty, thinking, reasoning_effort, stream, search_enabled`

**新增采样参数（发往引擎）**：

| 字段 | 默认 | 说明 |
|---|---|---|
| `dynatemp_range` | `0.0` | Dynamic temperature range |
| `dynatemp_exponent` | `1.0` | Dynamic temperature exponent |
| `xtc_probability` | `0.0` | XTC probability |
| `xtc_threshold` | `0.1` | XTC threshold |
| `typ_p` | `1.0` | Typical P |
| `dry_multiplier` | `0.0` | DRY multiplier（引擎支持） |
| `dry_base` | `1.75` | DRY base（引擎支持） |
| `dry_allowed_length` | `2` | DRY allowed length（引擎支持） |
| `dry_penalty_last_n` | `-1` | DRY penalty last N（引擎支持） |
| `samplers` | `"top_k;typ_p;top_p;min_p;temperature"` | sampler chain |
| `backend_sampling` | `false` | backend sampling |
| `custom_json` | `""` | 自定义 JSON 对象，非空必须能解析为 JSON object，否则 PUT 返回 400；发送时合并且不覆盖 `model/messages/stream` |

`_engine_body` 额外行为：
- 发送 `repetition_penalty = repeat_penalty`（引擎读取 `repetition_penalty`；`repeat_penalty` 也保留发送）。
- 透传 `dynatemp_range/dynatemp_exponent/xtc_probability/xtc_threshold/typ_p/dry_*/samplers/backend_sampling`。
- `custom_json` 解析为对象后合并进请求体，再写回受保护字段与标准字段。

**新增界面/显示参数（后端持久化，前端消费）**：

| 字段 | 默认 | 用途 |
|---|---|---|
| `show_system_message` | `true` | 对话页显示系统提示词 |
| `paste_long_text_to_file_len` | `2500` | 粘贴超长文本自动转附件 |
| `send_on_enter` | `true` | Enter 发送；关闭后 Ctrl/Cmd+Enter 发送 |
| `show_message_stats` | `true` | 显示生成统计 |
| `show_thought_in_progress` | `true` | 思考中显示折叠块 |
| `render_user_content_as_markdown` | `true` | 用户消息按 Markdown 渲染 |
| `render_thinking_as_markdown` | `true` | 思考内容按 Markdown 渲染 |
| `full_height_code_blocks` | `false` | 代码块全高 |
| `disable_auto_scroll` | `false` | 禁止自动滚动 |
| `always_show_sidebar_on_desktop` | `false` | 桌面端默认展开侧栏 |
| `show_raw_model_names` | `false` | 显示原始模型名 |
| `show_model_quantization` | `true` | 模型信息显示精度 |
| `show_model_tags` | `true` | 模型信息显示标签 |
| `show_build_version` | `false` | 显示构建版本 |
| `custom_css` | `""` | 自定义 CSS（前端注入 `<style>`） |

主题（system/light/dark）沿用 `frontend/src/core/theme.ts` 的 localStorage（`thor-llm.theme`），
设置弹窗的「主题」项调用 `setTheme()`，同时兼容原 toggle。

### 3.3 现有接口（不改语义）

`/api/ui/setup` `GET`（needed）`POST`、`/api/ui/login`、`/api/ui/logout`、`/api/ui/register`、`/api/ui/me`、
`/api/ui/config/public`、`/api/ui/config`（管理员）、`/api/ui/me/password`、`/api/ui/users/*`、`/api/ui/roles/*`、
`/api/ui/keys*`、`/api/ui/stats/*`、`/api/ui/usage`、`/api/ui/model`、`/api/ui/models`、`/api/ui/models/default`、
`/api/ui/providers`、`/api/ui/search` `/api/ui/search/test`、`/api/ui/conversations*`（含 `import`、`branch`、
`messages`、`regenerate`）、`/v1/*`（Bearer `sk-thor-`）。

## 4. 前端设计

### 4.1 共享模块（lead 先建好）

- `core/brand.ts`：启动时请求 `GET /api/branding`，`brandLogo({size})` 返回 `<img>`（`/brand/logo`），`site_name` 默认 `Thor LLM` 并可由管理员在控制台修改。
- `core/settings.ts`：`ChatSettings` 类型、`DEFAULT_SETTINGS`、`loadSettings()`、`saveSettings(patch)`、`applyCustomCss()`、`onSettingsChanged` 事件。
- `core/theme.ts`：新增 `setTheme(mode)`（system/light/dark）并持久化；保留 `initTheme/toggleTheme/effectiveTheme`。
- `core/dom.ts`：补充图标（`arrowUp`、`brain`、`globe`、`more`、`upload`、`sidebar`、`monitor`、`sparkles` 等）。
- `core/icons` 风格沿用（inline SVG stroke）。

### 4.2 对话页（`chat.ts` + `chat.html` + `styles/chat.css` + `components/auth-dialog.ts`）

结构：

```text
.chat
├── .chat-sidebar
│   ├── .chat-brand  [brandLogo + 品牌标题（默认 Thor LLM）] + 收起/展开按钮
│   ├── button.chat-new  (+ SVG 图标 + 开启新对话)
│   ├── button.chat-rail-search (收起态搜索入口)
│   ├── .chat-history-head (历史对话 + 数量)
│   ├── .chat-search-box (搜索历史对话：图标 + input + 清除按钮)
│   ├── .chat-list (按今天/昨天/7 天内/30 天内/更早分组；搜索结果高亮 + 摘要；空态)
│   │   └── .chat-item (标题、`…` 菜单 → 重命名/删除确认)
│   └── .chat-user (头像/昵称/角色 → 菜单：设置、控制台、接口文档、退出登录)
├── .chat-main
│   ├── .chat-top (移动端菜单按钮、会话标题、模型 pill（点击打开模型信息）、导出)
│   ├── .chat-scroll > .chat-thread
│   │    ├── 欢迎页（鲸鱼 logo + 标题 + 建议 chips）
│   │    ├── 消息：assistant = 思考折叠 + Markdown + stats + 操作(复制/重新生成/变体)
│   │    └──         user = 右侧气泡 + 编辑分支；system 提示词展示
│   └── .composer（圆角输入框）
│        ├── 附件 chips / textarea
│        └── 工具条：附件、深度思考 chip、联网搜索 chip、字数、圆形发送按钮
└── modal（auth-dialog：setup / login / register 居中显示）
```

细节：
- 首次运行（`/api/ui/setup` 返回 `needed: true`）自动弹出「系统初始化」居中 modal（默认用户名 `Lyong`，密码 + 确认密码 + 眼睛按钮）。
- 未登录自动弹出登录 modal（可关闭；可切换注册，仅 `registration_open`）。登录成功后**不跳转页面**，关闭 modal 并重新加载会话/模型/设置。
- 欢迎页：大鲸鱼 logo + 「有什么可以帮您？」+ 快捷 chips（例如「介绍一下这台车机上的本地模型」等，点击填入输入框）。
- 思考折叠：`思考过程 · N 字`（或「正在思考…」+ spinner）；`show_thought_in_progress=false` 时不显示进行中的折叠块。
- 设置弹窗（由 `settings-modal.ts` 提供）从用户菜单「设置」打开；保存后触发 `onSaved`，对话页即时应用显示设置并刷新（例如系统提示词、发送方式）。
- 模型信息：点击顶部模型 pill 打开模态（name/path/context/slots/kv_dtype/dense_dtype/vision/reasoning/gpu/cuda/version/decode_tps/uptime）；按 `show_raw_model_names` / `show_model_quantization` / `show_model_tags` / `show_build_version` 决定显示项。
- 移动端（≤ 900px）：侧栏变为抽屉（遮罩 + 滑入），顶部出现菜单按钮；输入框贴底；auth/settings modal 宽度 `min(92vw, …)`。
- 桌面收起态（> 900px）：侧栏保留 64px 图标栏，仍显示品牌 Logo、展开按钮、开启新对话、搜索和用户头像；不再整体隐藏或丢 logo，收起状态写入 localStorage。
- 历史管理：搜索调用 `GET /api/ui/conversations?q=`，同时匹配标题与消息内容并返回 `match_snippet`；每条历史有 `…` 菜单（重命名 inline 编辑、删除前确认）；搜索输入防抖 + 请求序号防竞态，清空搜索恢复完整历史。
- 深色/浅色主题：`html[data-theme=dark]` 使用 DSH 暗色令牌；背景 `#ffffff` / 浅灰 `#f9fbff` 之类 DeepSeek 风格。

### 4.3 设置弹窗（`components/settings-modal.ts` + `styles/settings.css`）

左侧分区导航 + 右侧表单（移动端顶部横向 tab/下拉），保存按钮固定底部。分区：

1. **通用**：主题（system/light/dark）、系统提示词（textarea）、显示系统提示词、粘贴长文本转附件长度、回车发送。
2. **显示**：显示生成统计、思考中显示、用户消息 Markdown、思考 Markdown、代码块全高、禁用自动滚动、桌面常显侧边栏、显示原始模型名、显示精度信息、显示模型标签、显示构建版本。
3. **采样与惩罚**：temperature、top_p、top_k、min_p、repeat_penalty、repeat_last_n、presence_penalty、frequency_penalty、dynatemp_range、dynatemp_exponent、xtc_probability、xtc_threshold、typ_p、dry_multiplier、dry_base、dry_allowed_length、dry_penalty_last_n、max_tokens、seed、stop（chip 编辑 ≤8）、samplers、backend_sampling、思考开关 + reasoning_effort（low/high/xhigh）、预设（精确/平衡/创造/恢复默认）。每个字段带提示。
4. **工具**：联网搜索总开关（`search_enabled`）+ 多源策略（`search_mode`：random/merge）+ 搜索源/MCP 配置（`/api/ui/search` 返回 `{providers, valid_count, enabled, mode}`；tavily / brave / exa / bocha / custom MCP URL + tool_name + API key；可同时启用多个有效搜索源，未配置有效密钥/地址的源不可启用；无有效源时禁止开启搜索）。搜索源与 MCP 的 API Key 输入框回填已保存密钥并默认 `type=password` 掩码显示，右侧眼睛 SVG 按钮切换显隐；清空并保存移除密钥；复用 `components/input.ts` 的 `withSecretToggle`，设置弹窗工具分区与「网络搜索」页行为一致。
5. **开发者**：自定义 JSON（`custom_json`，校验 JSON object）、自定义 CSS（`custom_css`）、对话引擎/上游选择（`provider_id`，来自 `/api/ui/providers`）。
6. **导入/导出**：导出设置 JSON、导入设置 JSON、导出当前对话（不提供对话导入）。

所有字段读自 `GET /api/ui/settings`，保存用 `PUT /api/ui/settings`（只提交变更或整份都可，后端按 patch 合并）。
「主题」变更时同时调用 `setTheme()` 立即生效；`custom_css` 立即注入。
`export interface SettingsModalOptions { onSaved?: (settings: ChatSettings) => void }`
`export function openSettingsModal(options?: SettingsModalOptions): { close(): void }`

### 4.4 控制台（dashboard）

保留现有 `pages/*` 功能与 hash 路由：
- `#/settings` 使用左侧分类导航与右侧分区内容，分类为「对话与生成」「外观与品牌」「账号与安全」「站点与功能(管理员)」；生成参数内部按「提示词与预设 / 采样参数 / 输出与停止词 / 思考模式」分组；支持 `#/settings?section=<id>` 深链、ARIA tablist 与方向键切换；移动端分类导航转为横向滚动条。
- `#/model` 模型库表格显示每个模型的路径列(`row.path`，等宽字换行)及复制路径按钮，卡片副标题标明模型所在目录。
仅保留以下外壳约定：
- 品牌标记换成 `whaleLogo()`（`shell.ts` / `app.ts` / `index.html` 标题模板）；favicon `icon.svg` 改为鲸鱼。
- 配色/圆角对齐 DSH（`tokens.css` 已对齐；主色 `#4d6bfe`，浅/深色都保留）。
- 移动端：侧栏 drawer 已有，补齐样式（触控尺寸、横向溢出、表格滚动）。
- 登录仍是对话页的居中 modal；未登录访问 `/dashboard` 由后端 302 `/`（或前端 401 跳 `/`）。

### 4.5 品牌资产

- `frontend/src/core/brand.ts`：`FISH_LOGO_PATH` 来自 DSH `FishLogo.tsx`（`viewBox 0 0 23.16 17.04`，`fill=currentColor`）。
- `frontend/src/icon.svg`：同路径，`fill="#4d6bfe"`（或 `currentColor` + 背景圆角），用于 favicon/manifest。
- 所有品牌位（侧栏、欢迎页、auth modal、dashboard 侧栏）统一用 `brandLogo()` + 当前 `site_name`（默认 `Thor LLM`，管理员可在品牌设置中修改）。

## 5. 部署与冷启动

- `backend/deploy/units/thor-llm.service`：`WorkingDirectory=/zeekr_data/thor-llm/backend`，
  `PYTHONPATH=/zeekr_data/thor-llm/py:/zeekr_data/thor-llm/backend`，
  `THOR_UI_DIR=/zeekr_data/thor-llm/backend/static/ui`，
  `THOR_TEMPLATES_DIR=/zeekr_data/thor-llm/backend/templates`。
- 仓库顶层目录统一为 `frontend/`、`backend/`、`docs/`、`.github/`、`temp/`；`backend/` 下包含应用代码以及 `engine/`、`deploy/`、`scripts/`、`tools/`、`persist/`。
- `backend/deploy/install.sh`：检查 `backend/app.py`；staging `backend`（含构建产物、引擎源码与部署脚本），迁移旧 `gateway` 数据；chown `$DATA_DIR/backend`。
- `backend/deploy/persist/thor-backup.sh` / `thor-restore.sh`：路径 `thor-llm/backend`（不再处理 `gateway`）。
- `backend/scripts/dev.py`：`BACKEND = ROOT/backend`，`THOR_UI_DIR`/`THOR_TEMPLATES_DIR` 指向 `backend/static/ui`、`backend/templates`，开发状态写入 `temp/dev/`。
- 旧版 `gateway/` 目录在车机上保留为冷备，新单元只指向 `backend/`。

## 6. 测试与验收

本机（必须全部通过后才部署）：
- `cd backend && python -m unittest discover -s tests -v`
- `cd frontend && pnpm run typecheck && pnpm run build`
- 确认 `backend/templates/chat.html`、`backend/templates/dashboard.html`、`backend/static/ui/` 已更新
- `python backend/scripts/dev.py --reset --fake-engine --fake-tegrastats` 浏览器走查：
  - `/` 未登录弹出居中登录 modal；首次弹出初始化 modal；注册切换；密码眼睛按钮；错误行内显示
  - 登录后欢迎页（鲸鱼 logo）、新建对话、流式 Markdown/KaTeX/代码高亮、思考折叠、复制/重新生成/分支、附件、导出/导入
  - 设置弹窗六个分区保存/回读、预设、停止词、搜索配置、custom JSON/CSS、导入导出设置
  - 模型 pill → 模型信息；移动端视口（390×844）侧栏抽屉与 modal 适配
  - `/dashboard` 鲸鱼 logo、各页面、`/test/` 原 pico 页面仍正常，`/docs` 开关正常
- `bash -n` 所有 shell 脚本

车机验收：部署后 `systemctl is-active thor-engine thor-llm`（后端直接监听 `:80`，无 Caddy；引擎仅回环 `127.0.0.1:8091`）、`/`、`/dashboard`、`/test/`、`/docs`、`/v1` 均正常，浏览器截图确认；管理员可独立关闭/开启 `docs`、`test`、`api` 三个开关。

## 7. 分工（subagent）

| 角色 | 负责文件 |
|---|---|
| Backend | `backend/app.py`、`backend/tests/*`（模板渲染、设置字段、引擎请求体、测试更新） |
| ChatUi | `frontend/src/chat.ts`、`chat.html`、`styles/chat.css`、`styles/auth.css`、`components/auth-dialog.ts` |
| SettingsUi | `frontend/src/components/settings-modal.ts`、`styles/settings.css` |
| DashboardUi | `frontend/src/app.ts`、`shell.ts`、`styles/app.css`、`styles/tokens.css`、`index.html`、`pages/*`（必要处） |
| DeployDocs | `backend/deploy/**`、`backend/scripts/dev.py`、`README.md`、`AGENTS.md`、`docs/architecture.md`、`docs/migration.md` |

Lead 负责：目录迁移、`core/brand.ts`、`core/settings.ts`、`core/theme.ts`、`core/dom.ts`、`build.mjs`/`tsconfig.json`、集成、本机验证、部署。

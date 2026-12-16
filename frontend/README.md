# thor-llm 前端

TypeScript 源码，浏览器原生 ES Modules，无运行时打包。构建产物交给后端作为静态模板与资源。

## 构建

```bash
cd frontend
pnpm install --frozen-lockfile
pnpm run typecheck   # strict，必须零错误
pnpm run build       # tsc -> backend/static/ui；html -> backend/templates；css/vendor -> backend/static/ui
```

部署只拷 `backend/`（已含构建产物），不要把 `node_modules` 带到板上。

## 结构

- `src/core/`：DOM/API/状态/主题/品牌(`brand.ts`, 动态 Logo/Icon)/类型/设置契约/剪贴板降级(`clipboard.ts`,安全上下文 Clipboard API + 非 HTTPS `execCommand` 降级)。
- `src/components/`：通用按钮、表单、卡片、表格、对话框、toast。
- `src/components/settings/`：设置弹窗拆分模块——`number-stepper.ts`（−/+ 步进器）、`stop-words.ts`、`controls.ts`、`shared.ts`、`sections/{general,display,sampling,tools,developer,io}.ts`；`settings-modal.ts` 仅负责壳层/状态/保存。
- `src/components/chat/`：DSH 风格对话过程组件——`reasoning-row.ts`（稳定 CoT 披露,可实时展开更新）、`web-search-block.ts`（WebBlock）、`message-actions.ts` + `message-icons.ts`（复制/编辑/重新生成的 16px SVG 按钮）、`message-view.ts`（流式原位 patch + 实时/最终 token 统计）、`sidebar.ts`、`composer.ts`、`model-dialog.ts`。
- `src/components/platform/`：DeepSeek Platform 风格控制台组件——`api-keys/*`（表格/工具栏/创建弹窗/一次性密钥弹窗/控制器）、`usage/*`（范围分段、指标条、趋势图卡、明细表、控制器）。
- `src/components/model/`：`engine-settings.ts`（Schema 驱动的引擎运行参数表单：上下文/槽位/批处理/缓存/精度/别名）。
- `src/components/chat/conversation-routing.ts`：DeepSeek 风格 `/a/chat/s/<id>` 会话路由解析与 URL 同步。
- `src/pages/`：页面入口变得很薄，按 `users.read` / `users.write` / `roles.manage` / `search.self` 选择管理员或用户控制器。其中 `pages/admin-model.ts` 是管理员本地模型库：`ModelEntry` 含 `engine` 与 `profile`，表格展示模型名、类型 badge（`Pico NVFP4` / `llama.cpp GGUF`）、引擎列（`pico-qwen4 (NVFP4+DFlash2)` / `llama.cpp (GGUF+MTP)`）、大小/分片/状态/操作；空态提示同时包含 `/zeekr_map/models`、`/zeekr_data/models`、`/zeekr_data/pico-models`；选择模型后保存 profile 与写 `config/model.env` 由后端完成，前端只调用 `PUT /api/ui/models/default` 并继续轮询 `/api/ui/model` 直至就绪（最长 240 秒），同时用 `components/model/engine-settings.ts` 读写全局引擎参数。
- `src/styles/`：`tokens.css`、`dsh-platform.css`、`chat.css`、`settings.css`、`platform.css`（平台页面专用）、`app.css`、`auth.css`。
- `src/routes.ts`：hash 路由表。概览、密钥、模型按权限选择管理员或普通用户页面；`#/settings` 页面自行按角色渲染（管理员可配置品牌 Logo/图标）。
- `src/chat.html` / `src/index.html`：对话页与控制台模板（`{{SITE_NAME}}`、`{{ICON_HREF}}` 由后端渲染）。
- `src/chat.ts` + `components/auth-dialog.ts`：对话页状态/流式编排与居中登录/注册/初始化 Modal。

管理员品牌配置：`控制台 → 设置 → 品牌 Logo 与图标`，支持 DeepSeek / Qwen / OpenAI / Anthropic / Gemini / Meta / Mistral / Ollama 预设及自定义上传；保存后刷新页面生效并跨后端重启保持。

## 模型库与引擎设置契约

- `GET /api/ui/models` 返回 `{models: [...]}`，每条含 `id/name/kind/engine/profile/path/entry/size/shards/...`；缺失文件的记录不出现在响应中。
- `PUT /api/ui/models/default` 选择模型（`users.write`），后端持久化 SQLite 记录/选择与每模型 profile，并重写 `config/model.env`（`THOR_SELECTED_*`）后重启引擎。
- `GET/PUT /api/ui/engine/config` 读写全局 `engine.env`；保存时后端同步当前选中模型的 `profile_json.runtime` 并重写 `model.env`，前端不重复组装参数。
- 两个 Fable 条目均无需前端特判：融合原生 NVFP4（`engine=pico`，`profile.model_options.dflash2=auto`）与 Fable GGUF Q8_0（`engine=llama_cpp`，外部 PLE + MTP）由后端返回 `engine/profile` 字段驱动展示。

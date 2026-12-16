# Changelog

All notable changes to thor-llm are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions use Semantic Versioning.

## [Unreleased]

### Added

- Fable-5 LoRA sparse-override native NVFP4 model (`Qwen4-35B-A3B-Fable-5-NVFP4`) and
  `backend/scripts/merge_lora_nvfp4.py`: fuses the 250 BF16 LoRA target weights
  (`W' = W + (alpha/rank) * (lora_B @ lora_A)`, FP32 accumulate → BF16 nearest-even) into
  `aaa-fable-lora-merged-dense.safetensors`, rewrites `model.safetensors.index.json`, writes
  `fable_lora_manifest.json`, hardlinks the original 11 shards (base directory untouched), and
  supports `--verify-only` (index mapping, tensor completeness, sorted-shard first-wins resolution,
  sampled recomputation). Relies on upstream pico `SafetensorsRepo::open` sorted shards +
  first-insert-wins, so no upstream C++/CUDA changes are needed.
- Dual-engine per-model profiles: SQLite `model_records` gains `engine` (`pico` / `llama_cpp`) and
  `profile_json` (`runtime` + `model_options`) with idempotent migration; NVFP4 discovery scans
  `/zeekr_data/pico-models` and excludes draft models such as `DFlash2DraftModel`. Default profiles
  persist optimal settings for Fable Native NVFP4 (fp8 dense/KV, 262144 context, 1 slot, 2048 MB PLE
  cache, DFlash2 auto) and Fable GGUF Q8_0 (256K context, q4_0 KV, 8 threads, external PLE, MTP
  n_max=2, mmap/lazy, `per_layer_token_embd=CPU`). Selection writes `config/model.env` with
  `THOR_SELECTED_ENGINE/KIND/MODEL/ENTRY/DFLASH2_DIR` and all `THOR_SELECTED_*` keys; `serve.sh`
  resolves `THOR_SELECTED_*` > `THOR_*`/`PICO_*` > defaults; `ensure_hugepages.sh` reads the same
  selection (0 target for GGUF). `PUT /api/ui/engine/config` mirrors shared runtime fields into the
  selected model's `profile_json.runtime` and rewrites `model.env`; `GET /api/ui/models` returns
  `engine`/`profile`.
- `backend/scripts/bench_fable_models.py`: reproducible 4-task coding benchmark (LRU, binary-search
  repair, topological sort, SQLite SQL) with SSE timings (`prompt_n`/`predicted_n`/tok/s/TTFT/wall)
  for merged NVFP4 vs base NVFP4 vs Fable GGUF comparison.
- `backend/tests/test_lora_merge.py` (synthetic base/adapter merge, rounding, index, hardlink,
  first-wins resolution, error paths, `--verify-only`, base immutability) and
  `backend/tests/test_model_profiles.py` (DB migration, NVFP4 discovery, default profiles, model.env
  keys/precedence, missing-file history, engine-config profile sync).
- Fable-5 NVFP4 conversion and benchmark result on Thor-U: merged `Qwen4-35B-A3B-Fable-5-NVFP4`
  is loaded by pico `0.10.0-cpp` (24s health) and selected as default; 4/4 coding tasks pass at
  average decode **202.75 tok/s**, avg TTFT 0.258s, total 3.79s (base Qwen4 NVFP4 control: 4/4,
  202.38 tok/s, 0.256s, 3.88s; merged vs base generated different bugfix/topo code, proving LoRA
  weights are active). Fable GGUF Q8_0 + MTP via llama.cpp: 4/4, 43.12 tok/s, TTFT 1.086s, total
  16.73s (~4.4–4.7x slower). Conversion guidance: use base NVFP4 + Fable LoRA merge; do not
  dequantize the Q8_0 GGUF and re-quantize to NVFP4 (double quantization loss); GGUF stays a
  llama.cpp fallback/reference.
- Read-only upstream reference copy at `temp/pico-thor-qwen4-latest/` (latest `pico-thor-qwen4`
  v0.10.0, without `.git`); vendored `backend/engine/src` verified byte-identical to upstream, with
  deployment-only wrapper differences recorded in `backend/engine/README.md` (upstream README +
  thor-llm adaptation notes).

### Changed

- Engine synced to upstream `pico-thor-qwen4` v0.10.0 (`8368e68`); native NVFP4 + DFlash2-Agent
  path is preferred (`build/pico-qwen4` + self-contained `cuda13/` runtime), with GGUF fallback
  (`build/thor-engine`) only when native assets are missing or `THOR_FORCE_GGUF=1`.
- Local model library table now shows each model's on-disk path with a copy-path action and labels
  the scanned model directory in the card subtitle.
- Dashboard Settings is reorganized into tabbed categories (对话与生成, 外观与品牌, 账号与安全,
  admin-only 站点与功能) with a sticky desktop nav, horizontal scrollable mobile tabs, grouped
  generation/site subsections, ARIA tablist keyboard navigation and `#/settings?section=<id>`
  deep links.
- Clipboard legacy fallback now mounts its scratch textarea inside the topmost open `<dialog>` and
  requires focus before `execCommand('copy')`, fixing the copy SVG button in the one-time API key
  reveal dialog on plain HTTP origins (the previous body textarea was inert under a modal dialog,
  so `execCommand` could report success while copying nothing).
- Search/MCP API keys are now prefilled in masked password inputs with an eye SVG toggle in both
  Web Search page and Settings → Tools; `GET /api/ui/search` returns the current user's own
  `api_key` so the saved value can be revealed instead of showing an empty field. Clearing the
  field and saving removes the stored key and disables an affected active provider. Shared
  `withSecretToggle` also adds reveal toggles to account/admin password inputs and upstream
  provider API keys.
- DeepSeek-style sidebar refresh: desktop collapse now keeps a 64px logo rail (logo, expand, new
  chat, search, avatar) instead of hiding the sidebar; the new-chat button uses a plus SVG icon and
  **开启新对话**; history is grouped by date and has a visible search field with clear button.
  Per-conversation `…` menu supports inline rename and delete with confirmation. History search
  calls `GET /api/ui/conversations?q=` and matches titles plus user/assistant message content,
  returning `match_snippet` for highlighted snippets; search input is debounced with sequence-based
  race protection.
- Conversation routes now use a UUID `hash_id` (`/a/chat/s/<uuid>`) instead of sequential integer
  ids; existing rows are migrated with UUIDs, legacy numeric and `/chat/s/<uuid>` URLs remain
  accepted and canonicalize to `/a/chat/s/<uuid>`. Web chat engine requests now inject hidden
  leading/trailing no-tools system notices; if the model still emits `<tool_use>`/`<tool_call>` or
  native `tool_calls`, the stream is aborted, reset (`event: reset`) and retried with a stronger
  notice (up to 2 retries), with a final fallback that strips tool markup and returns an explanatory
  notice; `/v1/chat/completions` tool calls are unchanged.
- `/test/` now serves the upstream v0.10.0 pico Web UI; when the native pico engine is running,
  `/test/api/*`, `/test/health`, `/test/metrics`, `/test/tokenize` proxy directly to its native
  endpoints (pico state/logs/monitor/bench/pricing); `testapi.py` adapter remains for GGUF fallback.
- Engine unit uses the 1x262K lightweight tier (`THOR_HUGEPAGES=16384`, `THOR_PLE_CACHE_MB=2048`)
  and `Qwen4-35B-A3B-DFlash2-Agent`; `ensure_hugepages.sh` keeps HugePages only for native mode.
- Cold-boot backup now includes the full `engine/` tree (source, web, binaries, `cuda13/` runtime);
  `thor-restore.sh` restores the `/zeekr_data/thor-llm/models -> /zeekr_data/pico-models` symlink.
- Fixed `/test/` slowness: restored native NVFP4 + DFlash2-Agent execution (single-stream decode
  276.1 tok/s vs 24.5 tok/s GGUF fallback, TTFT 377.7 ms in a 128-token benchmark); `/test/api/*`
  now proxies native pico `/status` + `/api/*` endpoints and `/test/` serves the v0.10.0 dashboard.

- Frontend package manager switched to **pnpm** (`frontend/pnpm-lock.yaml`, `packageManager` field,
  GitHub Actions + package script + docs updated).
- Settings modal decomposed into `components/settings/*` (shell, controls, number stepper,
  stop-words editor, six section modules); fixed control overflow via scoped `box-sizing:border-box`,
  unified 38px control heights, replaced native number spinners with accessible −/+ steppers,
  fixed stop-word Add button wrapping/misalignment and auto-fit responsive grids.
- Chat process UI aligned with DSH: stable 24px reasoning disclosure (no shimmer/jitter; title
  `思考中/已思考`, first-line preview, click/Enter expands live-updating Markdown while streaming),
  numbered-source WebBlock search card (safe links, snippets, 320px scroll, empty state), rendered
  only when actual content exists; history converts legacy search system rows into assistant process
  blocks (`user → assistant(search/reasoning/answer)`). `chat.ts` decomposed into
  sidebar/composer/message-view/model-dialog modules; streaming deltas patch the active assistant
  node in place (`patchStreamingAssistant`) without whole-thread DOM replacement.
- Chat message actions now use DSH 16px SVG icons: user messages reveal copy/edit on hover (copy
  always available, edit enabled once `user_message_id` is returned in the `done` SSE event);
  assistant messages show copy + 重新生成 (regenerate stays available even if a trailing search
  error message follows). Shared `core/clipboard.ts` fixes copy on plain HTTP origins (where
  `navigator.clipboard` is unavailable) with an `execCommand('copy')` textarea fallback and focus
  restoration; unified for chat, platform API-key copy/reveal and code helpers.
- Added live token statistics for chat (`show_message_stats`): backend requests
  `stream_options.include_usage=true`, emits throttled `stats` SSE events (tokens/tok_s/elapsed) during
  streaming, emits exact `timings` in `done` (pico `prompt_n/predicted_n/predicted_ms`, with `usage`/delta
  fallback for other providers), persists timings in `search_json.timings`, restores them on reload/variants/
  branches, and gates both live and final display on `show_message_stats`; verified setting toggle on board.
- API keys now use **94-character** high-entropy strings (`sk-thor-` + 64 random bytes base64url); legacy
  keys remain valid. Created `omp-local-model` on the board and configured it in
  `C:\Users\Administrator\.omp\agent\models.yml` (`thor-qwen4` provider).
- Added SQLite model registry (`backend/model_registry.py`, tables `model_records`/`model_selection`):
  scans `/zeekr_map/models` and `/zeekr_data/models` plus native NVFP4, admin model page selects the running
  model via `PUT /api/ui/models/default`, selection mirrored to `config/model.env` read by `serve.sh` and
  `ensure_hugepages.sh`; missing files stay in SQLite history but are hidden from API/UI. Fable Q8_0 GGUF
  (copied to `/zeekr_map/models`) omits `per_layer_token_embd.weight`; registry detects the missing tensor and
  auto-associates companion `engram`/`ple` file (`Qwen4-35B-A3B-engram-IQ4_NL.gguf_file`), passed via
  `--ple ... --load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU`; missing companion returns 400.
- Fable Q8_0 benchmark & tuning: measured 24.0–24.3 tok/s decode before MTP; enabling embedded
  Qwen4 MTP draft head (`--spec-type draft-mtp --spec-draft-n-max 2`) raised decode to 45.2–46.4 tok/s
  (~1.9×) with draft acceptance 131/136. Model registry now detects `nextn`/MTP tensors and writes
  `THOR_SELECTED_MTP=1`; `serve.sh` auto-adds the MTP flags (later superseded by per-model profile
  `model_options` synced into `THOR_SELECTED_*` keys). Fable coding suite passed 3/4 at
  `temp=0.2` non-thinking (LRU pointer bug; bugfix/topo/SQL passed) and LRU passed with documented
  non-thinking sampling (`temp=0.7, top_p=0.8, top_k=20, min_p=0, presence_penalty=1.5`); base Qwen4
  native passed LRU in both configs. Encoder/engram IQ4_NL has higher KLD than recommended Q8_0.
- Fixed HugePages OOM after switching GGUF back to native: fragmentation prevented re-allocating
  16384 hugepages (only 5.8k–10k available) and partial pools caused pico CUDA OOM; `ensure_hugepages.sh`
  now falls back to 0 hugepages when <90% target can be allocated, and native pico runs on normal
  unified memory (~227 tok/s bench until next reboot restores full hugepages).
- Added full project test suite under `backend/tests/`: Python unittest coverage (existing core plus
  extended conversation/API-key/usage/security/proxy/engine-config/deploy-contract/frontend-contract/
  search-provider/model-registry/streaming-stats tests) and Node runtime tests
  (`frontend_runtime.test.mjs`, including insecure-origin clipboard fallback,
  search error localization and live-stats/model-registry contracts),
  and one-shot runner `backend/tests/run_all.py` (Python + Node + pnpm typecheck/build + py_compile
  + bash -n); CI now runs this single entry point. Normalized upstream engine shell scripts to LF.
- Search failures (`mcp request failed`): root cause on the board was network-level TLS shutdown
  (`SSLEOFError: UNEXPECTED_EOF_WHILE_READING`) for `mcp.tavily.com`, `api.tavily.com`,
  `mcp.exa.ai` and `api.search.brave.com` (same from workstation; `api.bochaai.com` reachable),
  while `providers.py` collapsed every `httpx` error to a generic string and had no REST fallback.
  Providers now classify TLS/DNS/timeout/refused/protocol/HTTP errors with host context and never
  leak keys/query strings, Tavily/Exa fall back to their REST endpoints, search SSE errors carry
  `scope:"search"`. The chat page shows only a concise amber `联网搜索不可用` notice above the
  answer; detailed localized diagnostics remain available in the admin search test/settings UI.
- Mobile auth modals now own scoped `box-sizing:border-box` and fluid widths (<=480px 12px margins,
  <=360px 10px), eliminating content-box overflow and cramped inputs; legal modals match.
- Logo + site name is now a hover/active home button in chat sidebar and dashboard, both navigate
  to `/`; DeepSeek-style sidebar collapse uses flex slide/fade transition, shared panel icon,
  persisted localStorage state, and mobile drawer fade backdrop.
- Dashboard `#/keys` and `#/usage` redesigned in DeepSeek Platform style and decomposed into
  `components/platform/*` controllers/components; usage supports 7/14/30-day ranges and
  requests/avg-latency chart toggle.
- `/api/ui/usage` accepts `days` (1–90, default 14) and scopes recent requests to the window;
  search SSE/persistence now carries structured `{kind:'web_search', query, provider, results}`
  (legacy array records remain supported).
- Added `docs/components.md` documenting component boundaries and hardware-portable contracts.
- Added schema-driven engine runtime configuration (`backend/engine_config.py`, `backend/serve.py`
  optional TLS launcher, `GET/PUT /api/ui/engine/config`, `components/model/engine-settings.ts`):
  context size, parallel slots, GPU layers, threads, Batch/UBatch, Flash Attention, GGML cache
  types, Pico KV/Dense dtype, KV RAM cache and model alias persisted to
  `/zeekr_data/thor-llm/config/engine.env`, applied by restarting `thor-engine`; installer,
  cold-boot backup/restore and systemd `EnvironmentFile` updated.
- Security hardening: CSRF Origin/Referer/Sec-Fetch-Site guard on `/api/ui/*` writes; sliding-window
  login/password/signup rate limits; 8-256 password policy; timing-equalized unknown-user login;
  SHA-256 session expiry cleanup and login rotation; conditional `Secure` cookie + HSTS over
  HTTPS; strict CSP with no inline template scripts (SW moved to `core/pwa.ts`, PDF.js loaded via
  dynamic import); `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`,
  `Permissions-Policy`, `Cache-Control: no-store`; optional TLS via `backend/serve.py` and
  `/etc/thor-llm/backend.env`; `docs/security.md` audit report.
- DeepSeek-style conversation URLs: `/a/chat/s/<id>` and `/chat/<id>` routes; creating a new chat
  immediately creates the conversation and updates the URL; first message auto-titles; sidebar
  switching, reload, back/forward and direct links resolve by id; invalid/foreign ids fall back to
  `/` with a notice (`components/chat/conversation-routing.ts`).

## [0.1.0] - 2026-12-15

### Added

- Unified `thor-llm` project combining the pico CUDA engine with a FastAPI gateway and a
  TypeScript frontend (DeepSeek-style chat UI + RBAC dashboard).
- Chat page with centered login/register/setup modal, streaming Markdown/KaTeX rendering,
  reasoning fold, attachments, conversation search/rename/import/export, regenerate variants,
  branch-by-edit, usage stats, and llama.cpp-style settings modal (Grok-style two-pane layout).
- Brand logo/icon administration: DeepSeek, Qwen, OpenAI/ChatGPT, Anthropic/Claude, Google
  Gemini, Meta Llama, Mistral AI, Ollama presets plus custom logo/favicon upload persisted in
  SQLite (`branding` table) and served via `/brand/logo`, `/brand/icon`, `/icon.svg`,
  `/favicon.ico` and `/manifest.webmanifest`.
- Forgot-password guidance in the login modal, Terms of Service and Privacy Policy modals,
  registration consent checkbox, and server-side `backend/scripts/reset_password.py` helper.
- `/test/` telemetry and benchmark page preserving the original pico-thor-qwen4 page; GPU load,
  temperature and unified memory via `tegrastats`; GPU power probe chain with explicit
  unavailable reason logging.
- One-click deployment package script (`backend/scripts/package.sh`) and GitHub Actions workflow
  (`.github/workflows/ci-package.yml`) producing artifacts and tag releases.
- Cold-boot restore chain, migration/rollback installer, and documentation in Chinese and English.

### Changed

- Repository layout consolidated to `frontend/`, `backend/`, `docs/`, `.github/`, `temp/`;
  engine, deployment, scripts, tools and persist assets now live under `backend/`.
- `temp/` is gitignored for local development state, scratch files and package artifacts.

### Security

- API keys stored as SHA-256 only; passwords salted and hashed; RBAC enforced server-side;
  `/v1` requests authenticated by Bearer keys before proxying to the loopback engine.

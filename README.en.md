# thor-llm

[简体中文](README.md) | **English**

A local LLM appliance for NVIDIA DRIVE Thor: a CUDA C++ inference engine, a FastAPI backend, and a
TypeScript frontend (DeepSeek-style chat UI + RBAC dashboard).

The project combines the core capabilities of `pico-thor-qwen4` with a modern gateway and console.
The product name, service names, data directory and public API key prefix are unified as
**thor-llm**. Engine internals, model weights and CUDA runtime keep the upstream implementation.

## Components

| Path | Contents |
|---|---|
| `frontend/` | TypeScript source (chat page + dashboard). `pnpm run build` outputs to `backend/static/ui` and `backend/templates`. |
| `backend/` | FastAPI backend: pages, RBAC, sessions, API keys, usage, search, conversations, models, branding; `backend/tests/` holds backend tests. |
| `backend/engine/` | CUDA engine source, built-in `/test/` monitoring & benchmark page (original pico assets), launch scripts. |
| `backend/deploy/` | Two systemd units (`thor-engine`, `thor-llm`), cold-boot restore chain, installer/rollback scripts. |
| `backend/scripts/` | Local dev server, fake engine/tegrastats, packaging and password-reset helpers, Fable LoRA merge/verify (`merge_lora_nvfp4.py`) and model benchmark (`bench_fable_models.py`). |
| `backend/templates/`, `backend/static/ui/` | Generated frontend build output (do not edit by hand). |
| `docs/` | Architecture, migration, frontend contract, privacy policy and terms. |
| `.github/` | GitHub Actions (tests, build, one-click deploy package) and issue/PR templates. |
| `temp/` | Local scratch files, dev database and packaged artifacts (gitignored). |

The chat page uses the `chat.deepseek.com` interaction skin with DSH design tokens and centered
login/setup modals, while its settings follow llama.cpp WebUI. No Harness process is required.
See `docs/frontend-redesign.md`.

## Architecture

```text
Browser
  |
  | :80 thor-llm backend (FastAPI/Uvicorn directly, no Caddy)
  v
thor-llm backend :80
  |-- /                chat UI (renders backend/templates/chat.html; centered auth modal when unauthenticated)
  |-- /dashboard       console (renders backend/templates/dashboard.html; admin sees all, users see personal resources)
  |-- /ui/*            static assets (backend/static/ui)
  |-- /api/ui/*        RBAC, users, roles, keys, usage, settings, models, branding
  |-- /v1/*            OpenAI-compatible API, Bearer key required (admin toggleable)
  |-- /docs            Swagger UI + /openapi.json (admin toggleable)
  |-- /test/           engine monitor & benchmark, unchanged pico page (admin toggleable)
  |
  `-- :8091  thor-engine CUDA engine (loopback only, internal)
```

## Services and ports

| Unit | Port | Purpose |
|---|---|---|
| `thor-llm.service` | `0.0.0.0:80` | Public entry point: backend + chat UI + console + API (`CAP_NET_BIND_SERVICE`) |
| `thor-engine.service` | `127.0.0.1:8091` | Inference engine (loopback only) |

Start order: `thor-engine` → `thor-llm`. There is no Caddy proxy and no DeepSeek Harness process; legacy `dsh.service` is only stopped during migration. The old `llama.service` (8090) is retired.

## Model management

The engine and models are data-driven: dual engines (`pico-qwen4` native NVFP4+DFlash2 and
llama.cpp `thor-engine` GGUF+external PLE+MTP) are selected from the admin-selected model and its
persisted profile; native-fast and GGUF-fallback paths are kept separate:

```text
/zeekr_data/pico-models/                   # /zeekr_data/thor-llm/models -> here
  Qwen4-35B-A3B-NVFP4/                     # HF RadixArk/Qwen4-35B-A3B-NVFP4 raw safetensors (kept read-only)
  Qwen4-35B-A3B-Fable-5-NVFP4/             # Fable-5 LoRA merged native NVFP4 sparse-override dir (merge_lora_nvfp4.py)
  Qwen4-35B-A3B-DFlash2-Agent/             # HF dari-ai/Qwen4-35B-A3B-DFlash2-Agent drafter

/zeekr_map/models/                         # GGUF model root (preferred: direct .gguf or <model>/ dir)
  Qwen4-35B-A3B-Fable-5-Coding-Distilled-GGUF-Q8_0.gguf
  Qwen4-35B-A3B-engram-IQ4_NL.gguf_file    # external PLE/engram companion (auto-associated)
/zeekr_data/models/                        # legacy GGUF root; default.path compatibility pointer
  default.path                             # one line pointing to the active GGUF model
  <model-name>/                            # directory with *.gguf shards
```

- **Native fast path (preferred)**: `backend/engine/build/pico-qwen4`
  (`pico-thor-qwen4` v0.10.0 prebuilt binary + self-contained `backend/engine/cuda13/`
  CUDA 13.5.1 runtime installed by `backend/engine/scripts/setup_cuda13_thor.sh`) runs
  NVFP4 + DFlash2-Agent. Model directories come from `THOR_MODEL_DIR` / `THOR_DFLASH2_DIR`
  (`/zeekr_data/thor-llm/models/Qwen4-35B-A3B-NVFP4` and `.../Qwen4-35B-A3B-DFlash2-Agent`).
- **GGUF models and manual switching**: GGUF models live in `/zeekr_map/models` and `/zeekr_data/models`;
  admin selection is persisted in SQLite `model_records`/`model_selection` and mirrored to
  `/zeekr_data/thor-llm/config/model.env`, which makes `serve.sh` run `build/thor-engine` (llama.cpp).
  Without a selection the native NVFP4 path remains preferred; only explicit selection, missing native
  assets, or `THOR_FORCE_GGUF=1` reaches `THOR_MODEL_PATH`/`default.path`/`gguf.path`. Records whose files
  disappear stay as SQLite history but are hidden from the API/UI.
- **Fable / external PLE**: Fable Q8_0 GGUF omits the shared PLE table `per_layer_token_embd.weight`;
  the registry detects a missing tensor and auto-associates an `engram`/`ple` companion file (for example
  `/zeekr_map/models/Qwen4-35B-A3B-engram-IQ4_NL.gguf_file`). `serve.sh` passes
  `--ple ... --load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU`; selection is rejected with a
  clear message when the companion is absent.
- **GGUF MTP acceleration**: when a GGUF embeds a `nextn`/MTP draft head (Fable Q8_0, AtomicChat, etc.) the selection writes `THOR_SELECTED_MTP=1` and `serve.sh` adds `--spec-type draft-mtp --spec-draft-n-max 2`; measured Fable decode rose from ~24 tok/s to **45–46 tok/s** (~1.9×).
- **Converting Fable to NVFP4**: the high-quality canonical route is merging the Fable LoRA adapter into the native Qwen4-35B-A3B NVFP4 base (`merge_lora_nvfp4.py`, already done); do not dequantize the Fable GGUF Q8_0 back to BF16 and re-quantize to NVFP4 (double quantization loss, 40GB+ extra disk/time). Fable GGUF remains a llama.cpp fallback/reference; prefer `Qwen4-35B-A3B-Fable-5-NVFP4` on pico.
- **Measured on Thor-U (2026-12-16, temp=0.7/top_p=0.8/top_k=20/min_p=0/presence_penalty=1.5, thinking off)**: merged Fable NVFP4 (pico) **4/4** coding pass, avg decode **202.75 tok/s**, avg TTFT 0.258s, total 3.79s; base NVFP4 4/4, 202.38 tok/s, 0.256s, 3.88s; Fable GGUF Q8_0 + MTP (llama.cpp) 4/4, 43.12 tok/s, TTFT 1.086s, total 16.73s (~4.4–4.7× slower). Merged Fable NVFP4 is selected by default on the board.
- **HugePages fallback**: when switching back to native NVFP4 after GGUF, if fragmented memory cannot allocate ≥90% of the target hugepage count, `ensure_hugepages.sh` falls back to 0 hugepages and native pico runs on normal unified memory (~227 tok/s bench; after reboot early boot can reserve the full 16384 hugepages again for ~276 tok/s).
- **Fable quality note**: Fable GGUF omits the shared PLE table and needs an external engram; `IQ4_NL` (11.5 GB) is smaller but has higher KLD than Q8_0 (21.8 GB, recommended). In tests the LRU pointer task failed at `temp=0.2` but passed with the documented non-thinking sampling `temp=0.7, top_p=0.8, top_k=20, min_p=0, presence_penalty=1.5`, so coding quality is sensitive to sampling/template settings and needs test validation.
- **New API key format**: `sk-thor-` + 64 random bytes (base64url, 94 characters total); legacy keys remain valid.
- **Performance**: the earlier 24.5 tok/s on `/test/` came from `default.path` pointing at a GGUF
  directory, forcing the llama.cpp fallback. With the v0.10.0 native NVFP4 + DFlash2-Agent path the
  board measures **276.1 tok/s** single-stream decode (~11×), with the 1×262K tier using
  `THOR_HUGEPAGES=16384` (~31-32 GiB) and `THOR_PLE_CACHE_MB=2048`. The NVFP4 directory is about
  46.9 GB (about 20 GB is the disk-resident PLE ngram table); keep `om-partition-manager` masked.
- Administrators manually select the running model (native NVFP4 or any GGUF) in **Console → Local Models**;
  SQLite stores records and the selection, the API returns only models whose files still exist, and switching
  restarts `thor-engine`.
- API: `GET /api/ui/models` (each record includes `engine` and the parsed `profile`), `PUT /api/ui/models/default` (requires `users.write`).

### Fable LoRA merged native NVFP4 (sparse override)

`Qwen4-35B-A3B-Fable-5-NVFP4` is not a new quantization format; it is a sparse overlay on top of the
native base directory:

- `backend/scripts/merge_lora_nvfp4.py` (plain Python + numpy, run on a workstation or a temporary
  board interpreter) reads the `Qwen4-35B-A3B-NVFP4` base and the Fable-5 Coding Distilled LoRA
  adapter (`pilot_lora_v1`, rank=32, alpha=32, scale `alpha/rank=1.0`). For the 250 LoRA target
  linear weights (`linear_attn` 30 layers × 3, `self_attn` 10 layers × 4, `mlp.shared_expert`
  40 layers × 3; all BF16, 2.617 GiB total) it computes `W' = W + (alpha/rank) * (lora_B @ lora_A)` in
  FP32 and rounds back to BF16 with round-to-nearest-even.
- The output directory hardlinks/copies the original 11 shards and small config files, writes a new
  `aaa-fable-lora-merged-dense.safetensors` containing only the 250 merged tensors, a rewritten
  `model.safetensors.index.json` mapping those 250 names to the new shard, and an audit manifest
  `fable_lora_manifest.json` (adapter SHA-256, base index hash, target count, scale, shard name,
  merge time, formula version). The base directory is never modified.
- Override relies on the upstream pico safetensors load order: `SafetensorsRepo::open` sorts shard
  names, parses them in order and uses `emplace`, so the **first** inserted tensor with a given name
  wins. Naming the new shard `aaa-...` places it before `model-00001...`, so the merged weights win
  without touching upstream C++/CUDA code (upstream `--lora` only supports rank-2 orthogonal
  abliteration and cannot load a rank-32 adapter directly).
- `--verify-only` checks an existing output directory: index mapping, merged shard tensor
  completeness, that all 250 targets resolve to the new shard under the sorted-first-wins rule, and
  sampled recomputation error. A non-empty output directory is rejected unless `--force` is passed.

```bash
python backend/scripts/merge_lora_nvfp4.py \
  --base-dir /zeekr_data/pico-models/Qwen4-35B-A3B-NVFP4 \
  --adapter /zeekr_data/temp/fable_adapter/adapter_bf16.safetensors \
  --out-dir /zeekr_data/pico-models/Qwen4-35B-A3B-Fable-5-NVFP4 \
  --shard-name aaa-fable-lora-merged-dense.safetensors
python backend/scripts/merge_lora_nvfp4.py --verify-only \
  --base-dir /zeekr_data/pico-models/Qwen4-35B-A3B-NVFP4 \
  --adapter /zeekr_data/temp/fable_adapter/adapter_bf16.safetensors \
  --out-dir /zeekr_data/pico-models/Qwen4-35B-A3B-Fable-5-NVFP4
```

  `--verify-only` also requires `--adapter` to verify the manifest's adapter SHA-256,
  rank/alpha/scale and target list.

### Dual-engine model registry, SQLite profiles and `THOR_SELECTED_*` precedence

- **Discovery**: GGUF keeps scanning `/zeekr_map/models` and `/zeekr_data/models`; native NVFP4
  discovery scans directories under `/zeekr_data/pico-models` (and roots configured via
  `THOR_MODEL_ROOTS`/`THOR_NATIVE_MODEL_ROOTS`), reads `config.json`, keeps directories with
  `Qwen4MoeForConditionalGeneration` / a `quantization_config` and an index or
  `model.safetensors`, and excludes draft models such as `DFlash2DraftModel`. The merged
  `Qwen4-35B-A3B-Fable-5-NVFP4` therefore appears as `Pico NVFP4` (`engine=pico`), alongside
  `Qwen4-35B-A3B-Fable-5-Coding-Distilled-GGUF-Q8_0` (`llama_cpp`, external PLE + MTP). Existing
  base NVFP4 and AtomicChat GGUF records stay available.
- **Per-model profile**: SQLite `model_records` gains `engine` (`pico` / `llama_cpp`) and
  `profile_json` columns (idempotent `ALTER TABLE` migration preserving history). Default profiles
  are generated by `default_profile(record)` per kind/engine and persisted: `engine`, `runtime`
  (`dense_dtype`, `kv_dtype`, `max_context`, `max_slots`, `ple_cache_mb`, `kv_ram_cache_gb`,
  `gpu_layers`, `flash_attn`, `cache_type_k/v`, `threads`, `batch_size`, `ubatch_size`) and
  `model_options` (`dflash2`, `ple`, `mtp`, `mtp_n_max`, `load_mode`, `lazy_mode`,
  `override_tensor`, `extra_args`); previously customised fields are preserved.
  - **Fable Native NVFP4 (pico)**: `dense_dtype=fp8`, `kv_dtype=fp8`, `max_context=262144`,
    `max_slots=1`, `ple_cache_mb=2048`, `kv_ram_cache_gb=0`, `gpu_layers=999`, `flash_attn=on`,
    `threads=8`, `batch_size=512`, `ubatch_size=512`, `dflash2=auto` (auto-resolves the sibling
    `Qwen4-35B-A3B-DFlash2-Agent`), using the v0.10.0 default DFlash2-Agent + P1–P3.
  - **Fable GGUF Q8_0 (llama_cpp)**: `max_context=262144`, `max_slots=1`, `gpu_layers=999`,
    `flash_attn=on`, `cache_type_k/v=q4_0`, `threads=8`, `batch_size=512`, `ubatch_size=512`,
    `ple=<engram path>`, `mtp=true`, `mtp_n_max=2`, `load_mode=mmap`, `lazy_mode=on`,
    `override_tensor=per_layer_token_embd=CPU`.
- **Selection**: selecting a model updates `model_selection` and rewrites
  `/zeekr_data/thor-llm/config/model.env` with the legacy `default.path` plus
  `THOR_SELECTED_ENGINE`, `THOR_SELECTED_KIND`, `THOR_SELECTED_MODEL`, `THOR_SELECTED_ENTRY`,
  `THOR_SELECTED_DFLASH2_DIR` and all `THOR_SELECTED_*` runtime/model options (`DENSE_DTYPE`,
  `KV_DTYPE`, `MAX_CONTEXT`, `MAX_SLOTS`, `PLE_CACHE_MB`, `KV_RAM_CACHE_GB`, `GPU_LAYERS`,
  `FLASH_ATTN`, `CACHE_TYPE_K`, `CACHE_TYPE_V`, `THREADS`, `BATCH_SIZE`, `UBATCH_SIZE`, `PLE`,
  `MTP`, `MTP_N_MAX`, `LOAD_MODE`, `LAZY_MODE`, `OVERRIDE_TENSOR`).
- **Precedence**: `serve.sh` resolves `THOR_SELECTED_*` (selected model profile) > `THOR_*`/`PICO_*`
  (`config/engine.env` or unit environment) > built-in defaults. `THOR_SELECTED_ENGINE`
  (`pico`/`llama_cpp`) picks the engine; without it the legacy kind-based fallback applies
  (nvfp4→pico, gguf→llama_cpp) and `THOR_FORCE_GGUF=1` still forces GGUF.
  `ensure_hugepages.sh` reads the same `config/model.env` (`THOR_MODEL_SELECTION`): target 0 for
  GGUF, `THOR_HUGEPAGES`/`PICO_HUGEPAGES` (default 16384) for pico, keeping the <90% fallback to 0.
- **Engine settings sync**: `PUT /api/ui/engine/config` still writes `engine.env` and restarts the
  engine, and also mirrors the shared runtime fields into the selected model's
  `profile_json.runtime` and rewrites `config/model.env`; `GET /api/ui/engine/config` keeps
  returning the global `engine.env` config.
- **Benchmark script**: `backend/scripts/bench_fable_models.py` runs 4 auto-graded coding tasks
  (LRU, binary-search fix, topological sort, SQLite SQL) over SSE and reports
  `prompt_n`/`predicted_n`/`predicted_per_second`/`prompt_per_second`, TTFT and wall time as
  JSON/summary table for comparing merged NVFP4, base NVFP4 and Fable GGUF (deterministic offline
  verifiers, no network access):

  ```bash
  python backend/scripts/bench_fable_models.py \
    --base-url http://127.0.0.1:80/v1 --api-key-file /path/to/key \
    --model qwen4-35b-a3b --label merged-nvfp4 \
    --temperature 0 --thinking off --max-tokens 1024 --out temp/fable_merged.json
  ```

  `--base-url` defaults to the upstream port (`http://127.0.0.1:8000/v1`); on thor-llm pass
  `http://127.0.0.1:80/v1` (or the configured port). Omitting `--temperature` uses the server
  default sampling settings.

### Engine runtime settings (context size, slots, batching, cache, precision)

**Console → Local Models → Engine Settings** edits and persists:
`context_size` (`THOR_MAX_CONTEXT`, default 262144, presets 32K/64K/128K/256K),
`parallel_slots` (`THOR_MAX_SLOTS`, 1), `gpu_layers` (`THOR_GPU_LAYERS`, 999),
`threads` (`THOR_THREADS`, 8), `batch_size`/`ubatch_size` (`THOR_BATCH_SIZE`/`THOR_UBATCH_SIZE`,
512/512, ubatch <= batch), `flash_attention` (`THOR_FLASH_ATTN`, on), `cache_type_k`/`cache_type_v`
(`THOR_CACHE_TYPE_K/V`, q4_0), `kv_dtype`/`dense_dtype` (`THOR_KV_DTYPE`/`THOR_DENSE_DTYPE`, fp8),
`kv_ram_cache_gb` (`THOR_KV_RAM_CACHE_GB`, 0) and `alias` (`THOR_ALIAS`, qwen4-35b-a3b).
Saving writes `/zeekr_data/thor-llm/config/engine.env` atomically, mirrors the shared runtime fields
into the selected model's `profile_json.runtime` and rewrites `config/model.env`, then restarts
`thor-engine`.
APIs: `GET/PUT /api/ui/engine/config` (admin `users.write`); the schema is returned by GET so
future hardware knobs can extend the same form. The config file is included in the cold-boot backup.

## Development

```bash
# One-shot verification: Python tests + Node runtime tests + frontend typecheck/build + syntax
python backend/tests/run_all.py

# Fast mode (skip frontend build)
python backend/tests/run_all.py --fast

# Backend tests alone
cd backend && python -m unittest discover -s tests -v

# Frontend typecheck and build alone
cd frontend
pnpm install --frozen-lockfile
pnpm run typecheck
pnpm run build

# Local end-to-end with fake engine and fake telemetry (state in temp/dev/)
python backend/scripts/dev.py --reset --fake-engine --fake-tegra
# http://127.0.0.1:8092/
```

Tooling scripts: `backend/scripts/merge_lora_nvfp4.py` (Fable LoRA merge + `--verify-only`, requires
numpy; synthetic tests in `backend/tests/test_lora_merge.py`) and
`backend/scripts/bench_fable_models.py` (4-task coding + SSE timing benchmark); registry/profile/DB
migration tests live in `backend/tests/test_model_profiles.py`.

Frontend source is strict TypeScript; `pnpm run build` writes
`backend/templates/{chat,dashboard}.html` and `backend/static/ui/`. Never edit build output by
hand. `temp/` is gitignored for local development data and scratch files.

## Deployment

```bash
# Deploy the current repository
sudo bash backend/deploy/install.sh

# Or build a one-click deploy package (also built by CI)
bash backend/scripts/package.sh v1.0.0
# Unpack and run: sudo bash ./install.sh
```

The installer:

1. Stages `backend/` (including built assets, engine sources and deployment scripts) and
   `frontend/` (without `node_modules`) into `/zeekr_data/thor-llm`.
2. Reuses the CUDA 13 runtime; models are not copied; Caddy is no longer deployed or required.
3. Stops legacy `qwen4` / `pico-gateway` / `dsh` / `caddy` units and retires the old `thor-caddy.service`.
4. Migrates SQLite, secret key and bootstrap file (existing keys remain valid).
5. Starts `thor-engine`, then starts `thor-llm` listening directly on `:80`.
6. Rolls back legacy units automatically on failure.

## Accounts and permissions

- First visit with no users shows a **System setup** modal to create the administrator.
- Login/register are centered modals; when registration is closed the register entry is hidden.
- Login modal includes **Forgot password** guidance, **Terms of Service** and **Privacy Policy**
  links. Registration requires agreeing to the terms and privacy policy before submitting.
- Password recovery: users ask an administrator to reset from **Console → Users**; server
  operators can run:
  ```bash
  cd /zeekr_data/thor-llm
  PYTHONPATH=/zeekr_data/thor-llm/py:/zeekr_data/thor-llm/backend \
    python3 backend/scripts/reset_password.py <username>
  ```
  Existing sessions are cleared; API keys are unaffected.
- Administrators see overview, usage, users, roles, all API keys, models, search, settings and
  brand settings in `/dashboard`. Normal users only see personal resources; admin APIs return 403.
- Permission codes: `chat.use`, `settings.write`, `keys.self`, `search.self`, `users.read`,
  `users.write`, `roles.manage`.
- Conversation URLs align with chat.deepseek.com: every conversation has a UUID `hash_id`;
  **+ 开启新对话** immediately creates a conversation and navigates to `/a/chat/s/<uuid>` (an already
  empty conversation reuses its URL); the first message updates the title; sidebar switching,
  refresh, back/forward and direct `/a/chat/s/<uuid>` links load by `hash_id`; `/chat/s/<uuid>`
  and legacy `/a/chat/s/<number>` / `/chat/<number>` URLs are accepted and canonicalized to
  `/a/chat/s/<uuid>`; invalid/foreign links fall back to `/` with a notice.
- Sidebar aligned with chat.deepseek.com: expanded mode shows the brand logo + collapse button,
  **+ 开启新对话**, a 历史对话 list grouped by Today/Yesterday/7 days/30 days/Earlier, and a history
  search field with clear button. Search calls `GET /api/ui/conversations?q=` and matches both titles
  and message content (`match_snippet` is returned and keywords are highlighted). Each history row
  exposes a `…` menu for rename and delete; delete asks for confirmation first. On desktop the
  collapsed sidebar remains as a 64px icon rail (logo, expand, new chat, search, avatar); mobile
  keeps the drawer.
- Web chat has no tool runtime: engine requests include a hidden system guard plus a transient
  trailing system reminder (no external tools, never emit `<tool_use>`/`<tool_call>` or
  function-call markup, answer directly in Markdown) so agent-style prompts from models such as
  Fable produce plain answers instead of raw tool XML. If tool markup (or native `tool_calls`)
  still appears, the backend aborts that generation, emits a `reset` event to clear the streaming
  draft, and retries with a stronger reminder (up to 2 times); a final fallback strips tool markup
  and returns an explanatory notice instead of raw XML. The OpenAI-compatible
  `/v1/chat/completions` `tools` capability is unaffected.
- Security hardening: scrypt passwords with timing-equalized unknown-user verification and an
  8-256 character policy; SHA-256 session tokens with expiry cleanup and login rotation;
  HttpOnly/SameSite=Lax cookies with automatic `Secure` over HTTPS; Origin/Referer/Sec-Fetch-Site
  CSRF checks on `/api/ui/*` writes; sliding-window login/password/signup limits; strict CSP with
  no inline template scripts; `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`,
  `Referrer-Policy: no-referrer`, `Permissions-Policy`, HSTS over HTTPS, and `no-store` for
  `/api/ui/*`. See `docs/security.md`.
- HTTPS status: the board currently serves plain HTTP on port 80 because its private IP has no
  trusted certificate. TLS can be enabled via `/etc/thor-llm/backend.env` (`THOR_PORT`,
  `THOR_SSL_CERTFILE`, `THOR_SSL_KEYFILE`); `backend/serve.py` loads the certificate and enables
  Secure cookies/HSTS automatically.

## API keys

- New keys use prefix `sk-thor-` and are shown once; only SHA-256 hashes are stored.
- Legacy `sk-pico-` keys remain accepted for migration and stop working once revoked.
- `/v1/*` validates Bearer keys and strips the Authorization header before proxying to the loopback
  engine.

## Data and rollback

| Path | Contents |
|---|---|
| `/zeekr_data/thor-llm/state.sqlite` | Users, roles, keys, sessions, settings, usage, conversations, branding |
| `/zeekr_data/thor-llm/secret.key` | Fernet key for encrypted search credentials |
| `/zeekr_data/thor-llm/bootstrap.txt` | Initial admin account and one-time key (mode 600) |
| `/zeekr_data/thor-llm/backend` | Backend code + frontend build output |
| `/zeekr_data/thor-llm/frontend` | Frontend source (without `node_modules`) |

## License

MIT License — see [`LICENSE`](LICENSE). Third-party notices are in
[`THIRD_PARTY_LICENSES`](THIRD_PARTY_LICENSES). Privacy and terms: [`docs/PRIVACY.md`](docs/PRIVACY.md),
[`docs/TERMS.md`](docs/TERMS.md).

## Cold-boot recovery

On abnormal power loss, `/etc` is an overlay and `om-partition-manager` may purge unregistered
large directories under `/zeekr_data`. The installer writes a code+state snapshot to
`/zeekr_map/thor-llm-backup/thor-llm.tgz` and wires `thor-restore.sh` into the legacy boot hook.
After cold boot it stops/masks the quota cleaner, restores from `/zeekr_map`, reinstalls the two
units (`thor-engine`, `thor-llm`) and starts them in order.

The cold-boot snapshot now carries the complete `thor-llm/engine` tree (source, web,
`build/pico-qwen4`, `build/thor-engine`, and the `cuda13/` runtime); models stay in
`/zeekr_data/pico-models` and the restore script recreates the `/zeekr_data/thor-llm/models`
symlink. `ensure_hugepages.sh` keeps masking `*partition*manager*.service` to protect weights,
but leaving free space under `/zeekr_data` is still recommended.

## Native engine (v0.10.0) and GGUF fallback

`backend/engine` is synced to upstream `pico-thor-qwen4` **v0.10.0** (NVFP4 + DFlash2-Agent +
Pairwise-DDTree/P1–P3). `backend/engine/src` is byte-identical to the latest upstream and upstream
C++/CUDA sources are never modified; differences are limited to deployment wrappers (`serve.sh`
dual-engine/model selection, `ensure_hugepages.sh` HugePages selection and fallback,
`install_service.sh`, `serve-qwen4.sh`, README and assets). A read-only reference copy of the latest
upstream lives at `temp/pico-thor-qwen4-latest/` (without `.git`); the sync diff list is recorded in
`backend/engine/README.md`. `backend/engine/serve.sh` selects the engine from the model profile in
`config/model.env` (`THOR_SELECTED_*`) and prefers `backend/engine/build/pico-qwen4`; it only falls
back to `backend/engine/build/thor-engine` (llama.cpp compatible binary) when a GGUF model is
selected, native assets are unavailable, or `THOR_FORCE_GGUF=1`.

- In native mode `/test/` reads the engine's native `/status`, `/api/state/stream`,
  `/api/logs/stream`, `/api/monitor` and `/api/bench` endpoints and shows real pico DFlash2
  throughput (1x262K lightweight tier: `THOR_HUGEPAGES=16384`, `THOR_PLE_CACHE_MB=2048`, far
  above the ~25 tok/s GGUF fallback).
- The fallback guarantees functionality and OpenAI compatibility using llama.cpp
  `/slots`, `/metrics`, `/props`, translated back into the pico schema by `backend/testapi.py`.
- First-time native deployment downloads ~46.9GB `RadixArk/Qwen4-35B-A3B-NVFP4` and 0.79GB
  `dari-ai/Qwen4-35B-A3B-DFlash2-Agent` (PLE ngram shards stay disk-resident; GPU weights ~27GB).
  The Fable LoRA sparse-override directory adds only ~2.62 GiB
  (`aaa-fable-lora-merged-dense.safetensors`); the remaining shards are hardlinked from the base
  without copying or modifying base files.

## Docs, test page and API toggles

Three feature switches are enabled by default and can be toggled independently in
**Console → Settings → Site and feature switches**. Changes persist in SQLite `config`, take
effect immediately and survive backend restarts:

| Switch | Default | Scope | When disabled |
|---|---|---|---|
| `docs_enabled` | on | `/docs`, `/openapi.json` | 404 |
| `test_enabled` | on | `/test/`, `/monitor/`, `/test/api/*` telemetry & benchmark endpoints | 404 |
| `api_enabled` | on | `/v1/*` OpenAI-compatible inference API | 404 (web chat and `/api/ui/*` keep working) |

They can also be updated via:

```bash
PUT /api/ui/config  {"docs_enabled": false, "test_enabled": false, "api_enabled": false}
```

`THOR_DOCS`, `THOR_TEST` and `THOR_API` (`on|off`) force each toggle via environment variable.
`/test/` serves the upstream `pico-thor-qwen4` v0.10.0 monitoring/benchmark/monitor page from
`backend/engine/web/` unchanged. With the native pico engine, `/test/api/*`, `/test/health`,
`/test/metrics` and `/test/tokenize` proxy directly to the engine's native `/status`, `/api/*`
and `/tokenize` endpoints. Only in GGUF/llama.cpp fallback mode does `backend/testapi.py`
reconstruct the pico schema from `/slots`, `/metrics` and `/props`.

GPU load and temperature come from `tegrastats --interval 1000` (`GR3D_FREQ`, `gpu@`, `RAM`). GPU
power probes, in order: `tegrastats` rails (`VDD_GPU` / `INA_GPU`, mW→W), then hwmon
`/sys/class/hwmon/hwmon*/power*_input` with a label containing `gpu` (µW→W). When neither exists,
`hardware.gpus[0].power` is `null`, the power graph is hidden, and the backend logs one warning
naming the present sensors and reason. On this board `tegrastats` has no power fields, hwmon only
exposes `tmp451`, and the INA3221 is on the MCU side, so power is unavailable.

## Brand title, logo and icon

The default brand title is **`Thor LLM`** (shown to the right of the logo, in auth modals, the
browser title and the PWA manifest). Administrators configure **Console → Settings → Brand Title,
Logo & Icon**; values are stored in SQLite (`branding` table and `config.site_name`) and remain
effective after restarting the backend:

- Brand title: 1–64 characters, saved together with logo/icon. The page refreshes after saving and
  the title persists across `thor-llm` restarts.
- The default DeepSeek preset serves the exact official `favicon.svg` from `chat.deepseek.com`
  (50×50 blue whale mark) for `/brand/logo`, `/brand/icon` and `/icon.svg`.
- Built-in presets: DeepSeek, Qwen, OpenAI/ChatGPT, Anthropic/Claude, Google Gemini, Meta Llama,
  Mistral AI, Ollama. Each provides a chat logo and matching favicon icon.
- Custom upload: Logo and favicon files (SVG/PNG/JPEG/WebP; ICO also accepted for the icon; max
  512 KB each). The icon may be omitted and falls back to the custom logo.
- Saving refreshes the page with the new title/logo/icon. `/brand/logo`, `/brand/icon`, `/icon.svg`,
  `/favicon.ico` and `/manifest.webmanifest` are dynamic.
- APIs: public `GET /api/branding` (includes `site_name`); admin `GET/PUT /api/ui/branding`
  (requires `users.write`; accepts `site_name`, `preset` and uploads together);
  `GET /brand/logo`, `GET /brand/icon`, `GET /brand/preset/<id>/logo.svg|icon.svg`.

## Web search

Multiple search providers and API keys can be configured and enabled at the same time (the old
single-active-provider restriction is removed):

- Providers: Tavily, Brave, Exa, Bocha, custom MCP. Standard providers require a valid API key;
  custom MCP requires an `http://` or `https://` MCP URL (API key optional).
- **Validity**: providers without a valid key/MCP URL are marked unusable and cannot be enabled.
  When no active usable provider exists, web search cannot be enabled (the API rejects
  `search_enabled=true` with HTTP 400 and the UI disables the toggle and the chat search button).
- **Auto-disable**: disabling or clearing the last valid provider automatically turns off
  `search_enabled`; rebuild a valid provider before enabling again.
- **Strategy** (`search_mode` in per-user settings, editable on the Web Search page and in Settings →
  Tools):
  - `random` (default): pick a random active valid provider per request and fall back to the next
    valid provider if the chosen one fails.
  - `merge`: query all active valid providers concurrently, merge and deduplicate by URL/title
    (up to 8 results); a single failing provider does not discard the others.
- APIs: `GET /api/ui/search` returns `{providers, valid_count, enabled, mode}`;
  `PUT /api/ui/search` saves one provider and returns the updated state; each provider includes
  `usable`. `GET/PUT /api/ui/settings` includes `search_mode`.
- **Secret display**: saved search/MCP API keys are returned only to their authenticated owner
  (Fernet-encrypted at rest; `/api/ui/*` responses use `Cache-Control:no-store`). The Web Search
  page and Settings → Tools key inputs prefill the saved value as `type=password` and toggle
  between masked/plain text with an eye SVG button instead of rendering a contradictory blank
  field; clearing the field and saving removes the stored key and disables providers that no
  longer have a valid key. The same shared secret-input control is used for account passwords,
  admin user password fields and upstream provider API keys.

## CI and one-click package

`.github/workflows/ci-package.yml` runs on push / PR / tags:

1. Installs backend and `frontend/` dependencies (`pnpm install --frozen-lockfile`).
2. Runs the one-shot suite `python backend/tests/run_all.py` (Python tests, Node runtime tests,
   frontend typecheck/build, py_compile, bash syntax checks).
3. Builds `temp/dist/thor-llm-deploy-<version>.tar.gz` + `.sha256` via
   `backend/scripts/package.sh` and uploads them as an Actions artifact.
4. On `v*` tags, creates/updates a GitHub Release with those files.

The unpacked package includes a top-level `install.sh`; on the target board run
`sudo bash ./install.sh`.

## UI features

- Frontend package manager is **pnpm** by default (`frontend/pnpm-lock.yaml`, `packageManager` field;
  CI runs `pnpm install --frozen-lockfile`).
-- Chat page: DeepSeek-style layout, whale logo (admin-overridable), history search over titles and
  message content with highlighted snippets, `…` rename/delete menu with confirmation, grouped
  history and a collapsed logo rail, Markdown + local KaTeX, syntax highlighting, message stats,
  regenerate variants, branch-by-edit, text/PDF attachments, PWA manifest/service worker.
- Generation statistics are live and persisted: streaming `stats` SSE events update
  `生成中 · tok/s · tok` in place; the final exact `tok/s · generated tokens · prompt tokens` comes
  from `stream_options.include_usage=true` timings (`done.timings`), is stored in
  `search_json.timings`, and is restored on history reload. `show_message_stats` gates both live
  and final display; providers without `timings` fall back to `usage` or delta/elapsed estimates.
- DSH-aligned process blocks: compact 24px CoT disclosure row (think icon, 思考中/已思考 title,
  first-line preview, **no shimmer jitter**, expandable Markdown updated live while streaming);
  WebBlock search card with provider,
  query, numbered sources, safe http/https links, snippets and 320px scroll; blocks render only
  when real content exists. History replays structured search metadata as part of the assistant
  turn (`user → assistant(search/reasoning/answer)`) instead of raw system text.
- Settings modal: Grok-style two-pane layout with six sections (General, Display, Sampling &
  Penalties, Tools, Developer, Import/Export), split into `components/settings/*`; all controls use
  scoped `box-sizing:border-box` and 38px heights, numeric fields use a custom −/+ stepper (no
  native spinners), stop-word input and Add button align without wrapping, auto-fit responsive
  grids. Includes llama.cpp-compatible sampling parameters, presets, search provider config,
  custom JSON/CSS, settings import/export.
- Message actions use DSH 16px SVG icons: user messages reveal copy/edit on hover (touch shows
  them always); assistant messages always show copy/regenerate and keep regenerate on the last
  assistant turn even with a trailing search notice. `core/clipboard.ts` supports HTTPS Clipboard
  API plus an HTTP `execCommand('copy')` fallback and is shared by chat and platform key copy.
  When a modal `<dialog>` is open, the fallback mounts its scratch textarea inside the topmost
  open dialog and verifies it received focus before copying, fixing the blank clipboard from the
  copy SVG button in the one-time API key reveal dialog.
- Auth/setup/legal modals own `box-sizing:border-box` with fluid widths (400px desktop; 100% with
  12px side margins at ≤480px, 10px at ≤360px), 44px inputs with 16px mobile font, and an eye
  toggle kept inside the field. Logo + site name is a home button in the chat sidebar
  (`.chat-brand-home`) and dashboard (`.brand`), both returning to `/`. On desktop the sidebar
  collapses to a 64px rail that keeps the logo, expand button, new chat, search and avatar visible;
  collapsed state is persisted in localStorage, and the mobile drawer slides in with a fading
  backdrop.
- Search providers classify TLS/DNS/timeout/refused/protocol/HTTP failures with host context and no
  secrets, try Tavily/Exa REST fallbacks, and emit `scope:"search"` errors. The chat page shows only
  a concise amber `联网搜索不可用` notice above the answer; detailed TLS/DNS/HTTP diagnostics stay
  in the admin search test and search settings pages.
- Console: DSH-styled dashboard with mobile drawer and RBAC-gated admin/user routes.
  `#/keys` and `#/usage` follow the DeepSeek Platform look (minimal white surfaces, black primary
  button, security notice, compact summary, table, one-time key reveal dialog; usage ranges
  7/14/30 days with requests/avg-latency chart toggle) and live in `components/platform/*`.
- Engine settings (context size, slots, GPU layers, threads, batch/ubatch, Flash Attention, cache
  types, Pico dtypes, KV RAM cache, alias) live in `components/model/engine-settings.ts` and the
  admin model page; saved through `GET/PUT /api/ui/engine/config` into
  `/zeekr_data/thor-llm/config/engine.env`, mirrored into the selected model's `profile_json.runtime`
  and `config/model.env`, followed by an engine restart.
- The admin model library (`frontend/src/pages/admin-model.ts`) shows engine badges (`Pico NVFP4` /
  `llama.cpp GGUF`), engine descriptions and each model's on-disk path with a copy-path action,
  keeps polling `/api/ui/model` up to 240 seconds after selection, and lists `/zeekr_map/models`,
  `/zeekr_data/models` and `/zeekr_data/pico-models` in its empty state; profile parameters are
  written by the backend, not assembled by the frontend.
- Dashboard `#/settings` is split into a left category nav and right panel sections:
  "对话与生成" (engine, upstream providers, generation parameters with Prompt/Presets, Sampling,
  Output/Stop words and Thinking subgroups), "外观与品牌" (theme and branding), "账号与安全"
  (identity, password, logout) and admin-only "站点与功能" (registration, docs, test and API
  switches). Sections deep-link via `#/settings?section=...` and support keyboard navigation.
- Component boundaries and hardware-portability conventions are documented in
  [`docs/components.md`](docs/components.md).

## Governance and project files

- [`AGENTS.md`](AGENTS.md) / [`CLAUDE.md`](CLAUDE.md): repository contracts for coding agents.
- [`CONTRIBUTING.md`](CONTRIBUTING.md), [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md),
  [`SECURITY.md`](SECURITY.md): contribution, conduct and vulnerability reporting.
- [`CHANGELOG.md`](CHANGELOG.md), [`CITATION.cff`](CITATION.cff): release history and citation.
- [`docs/architecture.md`](docs/architecture.md), [`docs/components.md`](docs/components.md): architecture,
  frontend component boundaries and hardware-portability guide.
- [`docs/PRIVACY.md`](docs/PRIVACY.md), [`docs/TERMS.md`](docs/TERMS.md): privacy policy and
  terms of service shown in the auth modal (Chinese + English).

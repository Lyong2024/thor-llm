# thor-llm

**简体中文** | [English](README.en.md)

面向 NVIDIA DRIVE Thor 的本地大模型一体机：CUDA C++ 推理引擎、FastAPI 后端、TypeScript 前端（DeepSeek 风格对话页 + 控制台）。

本项目由 `pico-thor-qwen4` 的核心能力与后端控制台合并而来，产品名、服务名、数据目录和对外 Key 统一为 **thor-llm**。引擎内核、模型权重和 CUDA 运行时保持原实现，不做重写。

## 组成

| 目录 | 内容 |
|---|---|
| `frontend/` | TypeScript 前端源码（对话页 + 控制台），`pnpm run build` 输出到 `backend/templates` 与 `backend/static/ui` |
| `backend/` | FastAPI 后端：页面路由、RBAC、会话、API Key、使用量、搜索、对话、模型库、品牌配置；`backend/tests/` 为后端测试 |
| `backend/engine/` | CUDA 引擎源码、Web 监控/测速台（`/test/` 原 pico 页面）、启动脚本 |
| `backend/deploy/` | 两个 systemd 单元（`thor-engine`、`thor-llm`）、冷启动恢复链、安装器 |
| `backend/scripts/` | 本地开发、假引擎/假遥测、一键部署包构建、Fable LoRA 融合/校验（`merge_lora_nvfp4.py`）与模型评测（`bench_fable_models.py`）脚本 |
| `backend/templates/`、`backend/static/ui/` | 前端构建产物（构建时生成，不手改） |
| `docs/` | 架构、迁移与前端重构契约 |
| `.github/` | GitHub Actions:测试、构建与一键部署包发布 |
| `temp/` | 本地临时文件、开发数据与打包产物（已加入 `.gitignore`） |

对话页采用 chat.deepseek.com 的问答交互皮囊，使用 DeepSeek Harness 的鲸鱼 logo 与 DSH 令牌（默认品牌标题 `Thor LLM`，可由管理员在控制台修改），登录/初始化以居中 Modal 呈现；设置项对齐 llama.cpp WebUI（采样参数、思考、搜索、自定义 JSON/CSS、导入导出等）。**不运行 Harness 进程**，没有 3080 端口与工作区概念。详见 `docs/frontend-redesign.md`。

## 运行拓扑

```text
浏览器
  |
  | :80 thor-llm 后端（FastAPI/Uvicorn 直接监听，无 Caddy）
  v
thor-llm 后端 :80
  |-- /                对话页（渲染 backend/templates/chat.html；未登录弹居中 Modal）
  |-- /dashboard       控制台（渲染 backend/templates/dashboard.html；管理员全量 / 普通用户个人）
  |-- /ui/*            静态资源（backend/static/ui）
  |-- /api/ui/*        RBAC、用户、角色、Key、使用量、设置、模型库、品牌
  |-- /v1/*            OpenAI 兼容，Bearer Key 校验（后台可开关）
  |-- /docs            Swagger 与 /openapi.json（后台可开关）
  |-- /test/           引擎监控与测速台（原 pico 页面，后台可开关）
  |
  `-- :8091  thor-engine CUDA 引擎（仅回环内部调用）
```

## 服务与端口

| 单元 | 端口 | 说明 |
|---|---|---|
| `thor-llm.service` | `0.0.0.0:80` | 唯一公网入口：后端 + 对话页 + 控制台 + API（`CAP_NET_BIND_SERVICE`） |
| `thor-engine.service` | `127.0.0.1:8091` | 推理引擎（仅内部回环，不对外） |

启动顺序：`thor-engine` → `thor-llm`（无 Caddy、无 DeepSeek Harness 进程；旧 `dsh.service` 仅在迁移时停用）。

旧 `llama.service`（8090）已停用并移出恢复链。

## 模型管理

引擎与模型不硬编码：支持 `pico-qwen4`（原生 NVFP4+DFlash2）与 llama.cpp `thor-engine`（GGUF+外部 PLE+MTP）双引擎，按管理员选中模型及其持久化 profile 自动选择；原生高速路径与 GGUF 回退路径分离：

```text
/zeekr_data/pico-models/                   # /zeekr_data/thor-llm/models 指向此处
  Qwen4-35B-A3B-NVFP4/                     # HF RadixArk/Qwen4-35B-A3B-NVFP4（原始 Safetensors，保持只读）
  Qwen4-35B-A3B-Fable-5-NVFP4/             # Fable-5 LoRA 融合后的原生 NVFP4 稀疏覆盖目录（merge_lora_nvfp4.py 生成）
  Qwen4-35B-A3B-DFlash2-Agent/             # HF dari-ai/Qwen4-35B-A3B-DFlash2-Agent（草稿模型）

/zeekr_map/models/                         # GGUF 模型目录（推荐，可直放 .gguf 或 <模型名>/ 子目录）
  Qwen4-35B-A3B-Fable-5-Coding-Distilled-GGUF-Q8_0.gguf
  Qwen4-35B-A3B-engram-IQ4_NL.gguf_file    # Fable 等外部 PLE/engram 伴随文件（自动关联）
/zeekr_data/models/                        # 旧 GGUF 模型目录；default.path 兼容指针
  default.path                             # 一行，指向当前 GGUF 默认模型（目录或 .gguf）
  <模型名>/                                # 目录内放 *.gguf；分片按 -00001-of-00002 命名
```

- **原生路径（默认优先）**：`backend/engine/build/pico-qwen4`（`pico-thor-qwen4` v0.10.0 预编译二进制 +
  自包含 `backend/engine/cuda13/` CUDA 13.5.1 运行时，可用 `backend/engine/scripts/setup_cuda13_thor.sh` 拉取）
  运行 NVFP4 + DFlash2-Agent。模型目录由 `THOR_MODEL_DIR` / `THOR_DFLASH2_DIR` 指定
  （`/zeekr_data/thor-llm/models/Qwen4-35B-A3B-NVFP4` 与 `.../Qwen4-35B-A3B-DFlash2-Agent`）。
- **GGUF 模型与手动切换**：GGUF 来自 `/zeekr_map/models` 与 `/zeekr_data/models`；管理员在控制台选择后写入
  SQLite `model_records`/`model_selection` 与 `/zeekr_data/thor-llm/config/model.env`，`serve.sh` 据此运行
  `build/thor-engine`（llama.cpp）；无选择记录时仍优先原生 NVFP4，仅在原生缺失或 `THOR_FORCE_GGUF=1` 时回退旧
  `THOR_MODEL_PATH` → `default.path` → `gguf.path`。文件已消失的记录保留在 SQLite 历史中，但接口与界面不显示。
- **Fable / 外部 PLE**：Fable Q8_0 GGUF 省略了共享 PLE 表 `per_layer_token_embd.weight`；注册表自动检测缺失并关联
  模型目录中的 `engram`/`ple` 伴随文件（如 `/zeekr_map/models/Qwen4-35B-A3B-engram-IQ4_NL.gguf_file`），
  `serve.sh` 以 `--ple ... --load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU` 加载；缺少伴随文件时拒绝选择并提示。
- **GGUF MTP 加速**：检测到 GGUF 内含 `nextn`/MTP 草稿头（Fable Q8_0、AtomicChat 等）时，选择记录自动写入 `THOR_SELECTED_MTP=1`，`serve.sh` 追加 `--spec-type draft-mtp --spec-draft-n-max 2`；车机 Fable 实测 decode 由约 24 tok/s 提升到 **45–46 tok/s**（约 1.9×）。
- **HugePages 回退**：从 GGUF 切回原生 NVFP4 时，若运行期内存碎片导致无法分配至少 90% 目标页数，`ensure_hugepages.sh` 自动把 `nr_hugepages` 置 0，让原生 pico 使用普通统一内存启动（实测约 227 tok/s 基准；重启后开机早期可重新分配完整 16384 HugePages，恢复到约 276 tok/s 基准）。
- **Fable 质量提示**：Fable GGUF 省略共享 PLE 表，需外部 engram；`IQ4_NL`(11.5GB) 体积小但 KLD 明显高于 Q8_0(21.8GB，官方推荐)。实测非思考模式推荐采样 `temp=0.7, top_p=0.8, top_k=20, min_p=0, presence_penalty=1.5` 下 LRU 题通过，而 `temp=0.2` 默认采样下出现链表指针 bug，说明该模型对采样/推理配置敏感，复杂代码任务需测试校验。
- **新 API Key 格式**：`sk-thor-` + 64 字节随机串（base64url，总长 94 字符）；旧 Key 继续有效。
- **性能对比**：此前 `/test/` 显示 24.5 tok/s 是因为 `default.path` 指向 GGUF 目录，`serve.sh` 走了 llama.cpp
  回退；切回 v0.10.0 原生 NVFP4 + DFlash2-Agent 后，车机单流 decode 实测 **276.1 tok/s**（约 11×），
  `1×262K` 档位使用 `THOR_HUGEPAGES=16384`（约 31–32GiB）、`THOR_PLE_CACHE_MB=2048`。
  NVFP4 目录约 46.9GB（其中约 20GB 为磁盘驻留的 PLE ngram 表），`om-partition-manager` 必须保持 masked。
- 管理员在 **控制台 → 本地模型 → 模型库** 手动选择运行的模型（原生 NVFP4 或任一 GGUF，含融合 Fable NVFP4 与 Fable GGUF 两个条目）；页面展示引擎 badge（`Pico NVFP4` / `llama.cpp GGUF`）与对应引擎说明、**每个模型所在路径**及复制路径按钮，SQLite 保存记录、选择与每模型 profile，接口只返回文件仍存在的模型，空态提示同时包含 `/zeekr_map/models`、`/zeekr_data/models`、`/zeekr_data/pico-models`。选择后继续轮询 `/api/ui/model` 直至模型就绪（最多 240 秒），并重启 `thor-engine`。
- 切换接口：`PUT /api/ui/models/default`（需要 `users.write`）；列表：`GET /api/ui/models`（每条记录含 `engine` 与解析后的 `profile`）。
- 引擎重启由 `/etc/sudoers.d/thor-llm` 限定为只允许 `systemctl restart thor-engine`。

### Fable LoRA 融合原生 NVFP4（稀疏覆盖）

`Qwen4-35B-A3B-Fable-5-NVFP4` 不是新量化格式，而是在原生基座目录之上做**稀疏覆盖**得到的可切换模型：

- 融合脚本 `backend/scripts/merge_lora_nvfp4.py`（纯 Python + numpy，在开发机或车机临时解释器运行）读取基座 `Qwen4-35B-A3B-NVFP4` 与 Fable-5 Coding Distilled LoRA 适配器（`pilot_lora_v1`，rank=32、alpha=32，缩放因子 `alpha/rank=1.0`），把 250 个 LoRA 目标线性层（`linear_attn` 30 层 × 3、`self_attn` 10 层 × 4、`mlp.shared_expert` 40 层 × 3；全部为 BF16，合计 2.617 GiB）按 `W' = W + (alpha/rank) * (lora_B @ lora_A)` 计算，FP32 累加后 nearest-even 转回 BF16。
- 新目录中：原 11 个 shard 与小文件以硬链接（同文件系统）/复制方式复用，新增 `aaa-fable-lora-merged-dense.safetensors`（仅含 250 个融合后的张量）、重写后的 `model.safetensors.index.json`（250 个目标改指向新 shard）与审计清单 `fable_lora_manifest.json`（适配器 SHA-256、基座 index 哈希、目标数、scale、shard 名、合并时间、公式版本）。基座目录不被修改。
- 覆盖原理依赖上游 pico 的 safetensors 加载顺序：`SafetensorsRepo::open` 按文件名排序逐个读取 shard，并用 `emplace` 让同名张量**首次插入生效**。新 shard 命名为 `aaa-...`，字典序排在 `model-00001...` 之前，因此融合权重优先于原 shard 中的旧张量，无需修改上游 C++/CUDA 源码（上游 `--lora` 仅支持 rank-2 正交 abliteration，不能直接加载 rank-32 适配器）。
- `--verify-only` 校验既有输出目录：index 映射、新 shard 张量完整性、按 pico 排序 + 首次插入规则 250 个目标均解析到新 shard，并抽样重算误差。输出目录非空时需显式 `--force`。
- **转换为 NVFP4 的建议路线**：Fable 转 NVFP4 的高质量正规路径是“Qwen4-35B-A3B 原生 NVFP4 基座 + Fable LoRA adapter”融合（即本脚本/本目录已完成的方式）；不建议把 Fable GGUF Q8_0 先反量化成 BF16 再重新量化成 NVFP4（会二次量化损失、耗时且额外占 40GB+ 磁盘）。GGUF 继续仅作为 llama.cpp 回退/对照；日常优先使用合并后的 `Qwen4-35B-A3B-Fable-5-NVFP4`（pico 引擎）。
- **车机实测（2026-12-16，推荐采样 temp=0.7/top_p=0.8/top_k=20/min_p=0/presence_penalty=1.5，thinking off）**：
  - 融合 Fable NVFP4（pico）：**4/4 通过**，平均 decode **202.75 tok/s**，平均 TTFT 0.258s，总耗时 3.79s；
  - 原生基座 NVFP4（pico）：4/4 通过，平均 decode 202.38 tok/s，TTFT 0.256s，总耗时 3.88s（与融合速度一致；融合后 bugfix/topo 输出与基座不同，证明 LoRA 生效）；
  - Fable GGUF Q8_0 + MTP（llama.cpp）：4/4 通过，平均 decode 43.12 tok/s，TTFT 1.086s，总耗时 16.73s（约慢 4.4–4.7×）。
  - 当前车机默认选中并运行 `Qwen4-35B-A3B-Fable-5-NVFP4`（pico 引擎）。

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

  `--verify-only` 同样需要 `--adapter`（用于核对 manifest 的适配器 SHA-256、rank/alpha/scale 与目标列表）。

### 双引擎模型库、SQLite Profile 与 THOR_SELECTED_* 优先级

- **模型发现**：GGUF 继续扫描 `/zeekr_map/models`、`/zeekr_data/models`；原生 NVFP4 扫描 `/zeekr_data/pico-models`（及 `THOR_MODEL_ROOTS`/`THOR_NATIVE_MODEL_ROOTS` 配置的根）下的目录，读取 `config.json`，收录 `Qwen4MoeForConditionalGeneration` / 带 `quantization_config` 且含 `model.safetensors.index.json` 或 `model.safetensors` 的目录，排除 `DFlash2DraftModel` 等草稿模型。`Qwen4-35B-A3B-Fable-5-NVFP4` 由此自动出现，类型为 `Pico NVFP4`（`engine=pico`），与 `Qwen4-35B-A3B-Fable-5-Coding-Distilled-GGUF-Q8_0`（`llama_cpp`，含外部 PLE + MTP）并列为两个 Fable 模型条目；原基座 NVFP4 与 AtomicChat GGUF 记录保留。
- **每模型 Profile**：SQLite `model_records` 有 `engine`（`pico` / `llama_cpp`）与 `profile_json` 两列（幂等 `ALTER TABLE` 迁移，保留历史数据）。默认 profile 由 `default_profile(record)` 按 kind/engine 生成并持久化，包含 `engine`、`runtime`（`dense_dtype`、`kv_dtype`、`max_context`、`max_slots`、`ple_cache_mb`、`kv_ram_cache_gb`、`gpu_layers`、`flash_attn`、`cache_type_k/v`、`threads`、`batch_size`、`ubatch_size`）与 `model_options`（`dflash2`、`ple`、`mtp`、`mtp_n_max`、`load_mode`、`lazy_mode`、`override_tensor`、`extra_args`）；历史自定义字段优先保留。
  - **Fable Native NVFP4（pico）**：`dense_dtype=fp8`、`kv_dtype=fp8`、`max_context=262144`、`max_slots=1`、`ple_cache_mb=2048`、`kv_ram_cache_gb=0`、`gpu_layers=999`、`flash_attn=on`、`threads=8`、`batch_size=512`、`ubatch_size=512`、`dflash2=auto`（自动解析同目录兄弟 `Qwen4-35B-A3B-DFlash2-Agent`），配合 v0.10.0 默认 DFlash2-Agent + P1–P3。
  - **Fable GGUF Q8_0（llama_cpp）**：`max_context=262144`、`max_slots=1`、`gpu_layers=999`、`flash_attn=on`、`cache_type_k/v=q4_0`、`threads=8`、`batch_size=512`、`ubatch_size=512`、`ple=<engram 路径>`、`mtp=true`、`mtp_n_max=2`、`load_mode=mmap`、`lazy_mode=on`、`override_tensor=per_layer_token_embd=CPU`。
- **选择与持久化**：选择模型时写入 `model_selection` 并重写 `/zeekr_data/thor-llm/config/model.env`，除 legacy `default.path` 外包含 `THOR_SELECTED_ENGINE`、`THOR_SELECTED_KIND`、`THOR_SELECTED_MODEL`、`THOR_SELECTED_ENTRY`、`THOR_SELECTED_DFLASH2_DIR` 以及全部 `THOR_SELECTED_*` runtime/模型选项（`DENSE_DTYPE`、`KV_DTYPE`、`MAX_CONTEXT`、`MAX_SLOTS`、`PLE_CACHE_MB`、`KV_RAM_CACHE_GB`、`GPU_LAYERS`、`FLASH_ATTN`、`CACHE_TYPE_K`、`CACHE_TYPE_V`、`THREADS`、`BATCH_SIZE`、`UBATCH_SIZE`、`PLE`、`MTP`、`MTP_N_MAX`、`LOAD_MODE`、`LAZY_MODE`、`OVERRIDE_TENSOR`）。
- **参数优先级**：`serve.sh` 按 `THOR_SELECTED_*`（选中模型 profile）> `THOR_*`/`PICO_*`（`config/engine.env` 或 unit 环境）> 内置默认 解析；`THOR_SELECTED_ENGINE`（`pico`/`llama_cpp`）决定引擎，缺省时兼容旧逻辑按模型 kind 判定（nvfp4→pico，gguf→llama_cpp），`THOR_FORCE_GGUF=1` 仍可强制 GGUF。`ensure_hugepages.sh` 同样读取 `config/model.env`（`THOR_MODEL_SELECTION`）：选中 GGUF 时 HugePages 目标为 0，选中 pico 时为 `THOR_HUGEPAGES`/`PICO_HUGEPAGES`（默认 16384），并保留不足 90% 时归零回退。
- **引擎设置同步**：`PUT /api/ui/engine/config` 仍写 `engine.env` 并重启引擎，同时把本次更新的共享 runtime 字段同步到当前选中模型的 `profile_json.runtime` 并重写 `config/model.env`，避免 UI 设置被 profile 覆盖；`GET /api/ui/engine/config` 保持返回全局 `engine.env` 配置。
- **Fable 评测脚本**：`backend/scripts/bench_fable_models.py` 复用 4 个可自动判题的编码任务（LRU、二分修复、拓扑排序、SQLite SQL），通过 SSE 统计 `prompt_n`/`predicted_n`/`predicted_per_second`/`prompt_per_second`/TTFT/wall，输出 JSON/汇总表，用于对比融合 NVFP4、基座 NVFP4 与 Fable GGUF 的能力和速度（判题为确定性离线校验，不触网、不操作车机）：

```bash
python backend/scripts/bench_fable_models.py \
  --base-url http://127.0.0.1:80/v1 --api-key-file /path/to/key \
  --model qwen4-35b-a3b --label merged-nvfp4 \
  --temperature 0 --thinking off --max-tokens 1024 --out temp/fable_merged.json
```

注意：`--base-url` 默认为上游端口 `http://127.0.0.1:8000/v1`，在 thor-llm 部署上请显式传 `http://127.0.0.1:80/v1` 或对应端口；`--temperature` 省略时使用服务端默认采样。

### 引擎运行参数（上下文大小等）

管理员在 **控制台 → 本地模型 → 引擎设置** 中可以修改并持久化以下参数（保存会写入
`/zeekr_data/thor-llm/config/engine.env` 并重启 `thor-engine`）：

| 参数 | 环境变量 | 默认值 | 说明 |
|---|---|---|---|
| 上下文大小 | `THOR_MAX_CONTEXT` | `262144` | 512–1048576 tokens；支持 32K/64K/128K/256K 快捷选择 |
| 并发槽位 | `THOR_MAX_SLOTS` | `1` | 1–64 |
| GPU 层数 (GGUF) | `THOR_GPU_LAYERS` | `999` | -1 自动，999 全部卸载 |
| CPU 线程数 | `THOR_THREADS` | `8` | GGUF `-t` |
| Batch / UBatch | `THOR_BATCH_SIZE` / `THOR_UBATCH_SIZE` | `512` / `512` | UBatch 不能大于 Batch |
| Flash Attention | `THOR_FLASH_ATTN` | `on` | `on` / `off` |
| K/V 缓存类型 (GGUF) | `THOR_CACHE_TYPE_K` / `THOR_CACHE_TYPE_V` | `q4_0` | `f16`/`bf16`/`q8_0`/`q5_0`/`q4_0`/`q4_1`/`iq4_nl` |
| KV / Dense 精度 (Pico) | `THOR_KV_DTYPE` / `THOR_DENSE_DTYPE` | `fp8` | `fp8` / `bf16` |
| KV RAM Cache | `THOR_KV_RAM_CACHE_GB` | `0` | 0–1024 GB |
| 模型别名 | `THOR_ALIAS` | `qwen4-35b-a3b` | 1–64 位字母/数字/`._:-`，同时用于 `/v1` 请求与引擎 `-a` |

- 接口：`GET /api/ui/engine/config`（返回当前值、默认值、字段 schema 与配置文件路径）、
  `PUT /api/ui/engine/config`（部分更新，校验后写文件并重启引擎，并把共享 runtime 字段同步进当前选中模型的 `profile_json.runtime`、重写 `config/model.env`；需 `users.write`）。
- `backend/engine/serve.sh` 启动时读取该环境变量文件，GGUF 与 Pico 两种引擎路径都从同一配置
  取参数；`thor-engine.service` 同时声明 `EnvironmentFile=-/zeekr_data/thor-llm/config/engine.env`。
- 配置文件随冷启动备份保存；本地 dev 使用 `temp/dev/engine.env` 且不实际执行 systemd 重启。

## 开发

```bash
# 一键运行全部测试与检查（Python 单元测试 + Node 运行时测试 + 前端 typecheck/build + 脚本语法）
python backend/tests/run_all.py

# 快速模式（跳过前端构建）
python backend/tests/run_all.py --fast

# 也可单独运行后端测试
cd backend && python -m unittest discover -s tests -v

# 单独前端类型检查与构建
cd frontend
pnpm install --frozen-lockfile
pnpm run typecheck
pnpm run build
```

前端源码全部为 TypeScript，`build` 输出 `backend/templates/{chat,dashboard}.html` 与 `backend/static/ui/`；不要手改构建产物。

## 部署

```bash
# 直接部署当前仓库
sudo bash backend/deploy/install.sh

# 或构建一键部署包（输出到 temp/dist/，CI 也会自动生成）
bash backend/scripts/package.sh v1.0.0
# 解压后执行：sudo bash ./install.sh
```

安装器会：

1. 把仓库铺到 `/zeekr_data/thor-llm`（`backend/` 含构建产物与引擎/部署脚本，`frontend/` 不含 `node_modules`）。
2. 硬链接迁移 CUDA 13 运行时；不复制模型；不再部署或依赖 Caddy。
3. 停止并停用旧 `qwen4` / `pico-gateway` / `dsh` / `caddy` 四个单元，并下线旧的 `thor-caddy.service`。
4. 迁移 SQLite、secret、bootstrap（旧 Key 仍可用）。
5. 启动 `thor-engine`，再启动直接监听 `:80` 的 `thor-llm`。
6. 任一步失败自动恢复旧单元。

模型目录通过 `/zeekr_data/thor-llm/models` 指向原模型库存，不做复制。旧 `/zeekr_data/thor-llm/gateway` 目录若存在会保留为冷备，新单元只指向 `backend/`。

## 账号与权限

- 首次打开且无用户：显示系统初始化，创建第一个管理员。
- 登录/注册为居中 Modal；关闭注册后不显示注册入口。登录 Modal 提供「忘记密码？」说明、《服务条款》《隐私政策》弹窗；注册前必须勾选同意条款与隐私政策。
- 忘记密码：普通用户联系管理员在控制台「用户」页重置；拥有服务器权限者可执行 `python3 backend/scripts/reset_password.py <用户名>`（需设置 `PYTHONPATH` 指向部署依赖，脚本会清除该用户旧会话但不撤销 API Key）。
- 管理员：`/dashboard` 显示概览、用户、角色、全部 API Key、本地模型、网络搜索、使用量、设置。
- 普通用户：同一 `/dashboard` 只显示个人概览、个人 Key、模型、搜索和使用量；管理 API 返回 403。
- 对话页不注入管理入口；控制台是独立路由 `/dashboard`。
- 权限码：`chat.use`、`settings.write`、`keys.self`、`search.self`、`users.read`、`users.write`、`roles.manage`。
- 对话 URL 对齐 chat.deepseek.com：每条会话拥有 UUID `hash_id`，点击「+ 开启新对话」立即创建会话并把地址切到 `/a/chat/s/<uuid>`（空会话重复点击复用当前地址）；发送首条消息也会立即更新 URL 并以首句生成标题；侧栏切换、刷新、前进/后退、直接访问 `/a/chat/s/<uuid>` 都按 `hash_id` 加载；`/chat/s/<uuid>` 与旧 `/a/chat/s/<数字>`、`/chat/<数字>` 兼容并自动归一化到 `/a/chat/s/<uuid>`；无效或他人链接回退 `/` 并提示。
- 侧栏对齐 chat.deepseek.com：展开态显示品牌 Logo + 收起按钮、`+ 开启新对话` 按钮、「历史对话」分组列表（按今天/昨天/7 天内/30 天内/更早分组）、带清除按钮的历史搜索框；搜索通过 `GET /api/ui/conversations?q=` 同时匹配标题与消息内容（返回 `match_snippet` 并在侧栏高亮关键词）；每条历史对话可通过 `…` 菜单重命名或删除，删除前弹出确认对话框；桌面收起后保留 64px 图标栏（仍显示 Logo、展开按钮、新建、搜索与用户头像），移动端保持抽屉。
- 网页对话没有工具执行能力：请求引擎时自动附加隐藏系统约束并在用户消息后追加瞬时系统提醒（无外部工具、禁止输出 `<tool_use>`/`<tool_call>` 等工具调用标记、直接以 Markdown 回答），避免 Fable 等模型对代理式提示词输出原始工具 XML；若模型仍输出工具标记（含原生 `tool_calls`），后端会中止本次生成、通过 `reset` 事件清空前端草稿并用更强提醒重试（最多 2 次），最终兜底剥离工具标记并给出说明文本，绝不展示原始工具 XML。OpenAI 兼容 `/v1/chat/completions` 的 `tools` 工具调用不受影响。
- 安全加固：密码 scrypt + 等时未知用户校验、8–256 字符策略；会话令牌仅存 SHA-256、自动清理过期会话、登录轮换；Cookie `HttpOnly + SameSite=Lax`，HTTPS 下自动 `Secure`；`/api/ui/*` 写请求校验 `Origin/Referer/Sec-Fetch-Site`；登录/改密/注册滑动窗口限流；全局严格 CSP（模板已无内联脚本）、`X-Frame-Options: DENY`、`X-Content-Type-Options: nosniff`、`Referrer-Policy: no-referrer`、`Permissions-Policy`、HTTPS 下 HSTS、`/api/ui/*` 默认 `no-store`。详见 `docs/security.md`。
- HTTPS 现状：车机当前为私有 IP `http://192.168.50.88:80`（无受信任证书，TLS 未启用）；可在 `/etc/thor-llm/backend.env` 配置 `THOR_PORT`、`THOR_SSL_CERTFILE`、`THOR_SSL_KEYFILE` 启用，`backend/serve.py` 自动加载证书并在 HTTPS 下启用 Secure Cookie/HSTS。

## API Key

- 新 Key 前缀 `sk-thor-`，只显示一次，服务端保存 SHA-256。
- 迁移期兼容旧 `sk-pico-` Key；撤销旧 Key 后即失效。
- `/v1/*` 校验 Bearer；通过后剥离 Authorization 再转发给回环引擎。

## 数据与回滚

| 路径 | 内容 |
|---|---|
| `/zeekr_data/thor-llm/state.sqlite` | 用户、角色、Key、会话、设置、使用量、对话 |
| `/zeekr_data/thor-llm/secret.key` | 搜索密钥加密 |
| `/zeekr_data/thor-llm/bootstrap.txt` | 首次账号与一次性 Key（600） |
| `/zeekr_data/thor-llm/backend` | 后端代码与前端构建产物（`templates/`、`static/ui/`） |
| `/zeekr_data/thor-llm/frontend` | 前端源码（不含 `node_modules`） |
| `/zeekr_data/thor-llm/dsh` | 迁移保留的旧 Harness 数据目录（无进程使用） |

旧目录与旧单元保留在原位；安装失败会回退。详见 `docs/migration.md`。

## 许可

本项目以 **MIT License** 开源，见 `LICENSE`；引擎与第三方组件许可见 `THIRD_PARTY_LICENSES`。
隐私政策与服务条款见 `docs/PRIVACY.md`、`docs/TERMS.md`（登录/注册 Modal 内可直接查看）。

## 项目文档与常规文件

- 中英文说明：`README.md`、`README.en.md`
- AI/协作契约：`AGENTS.md`、`CLAUDE.md`
- 贡献与治理：`CONTRIBUTING.md`、`CODE_OF_CONDUCT.md`、`SECURITY.md`、`CHANGELOG.md`、`CITATION.cff`
- 法律文档：`docs/PRIVACY.md`、`docs/TERMS.md`
- GitHub 模板：`.github/PULL_REQUEST_TEMPLATE.md`、`.github/ISSUE_TEMPLATE/*`、`.github/dependabot.yml`
- 架构、组件与迁移：`docs/architecture.md`、`docs/components.md`、`docs/migration.md`、`docs/frontend-redesign.md`

## 冷启动恢复

车机异常断电后，`/etc` 是 overlay，`om-partition-manager` 会在开机早期按存储配额清理
`/zeekr_data` 下未登记的大目录。thor-llm 的两个 unit、运行时和模型都可能被清掉。

部署器会把一份代码+状态快照写到 `/zeekr_map/thor-llm-backup/thor-llm.tgz`，并把
`thor-restore.sh` 挂到 `/zeekr_data/llm/persist/restore.sh` 的末尾。冷启动后这条链会：

1. 先停掉并 mask `om-partition-manager`；
2. 目录缺失时从 `/zeekr_map` 快照解包（`backend`、`frontend`、状态与运行时）；
3. 重建 runtime 硬链接、重装两个 unit（`thor-engine`、`thor-llm`）、按序启动；
4. 校验 `:8091` 健康后再起直接监听 `:80` 的后端。

冷启动快照包含完整 `thor-llm/engine`（源码、Web、`build/pico-qwen4`、`build/thor-engine` 与
`cuda13/` 运行时）；模型留在 `/zeekr_data/pico-models`，恢复脚本会重建 `/zeekr_data/thor-llm/models`
软链接。`ensure_hugepages.sh` 会持续 mask `*partition*manager*.service` 防止模型被配额清理误删，
但仍建议为 `/zeekr_data` 保留足够余量。

## 原生引擎（v0.10.0）与 GGUF 回退

`backend/engine` 已同步上游 `pico-thor-qwen4` **v0.10.0**（NVFP4 + DFlash2-Agent + Pairwise-DDTree/P1–P3）。
`backend/engine/src` 与最新上游逐字节一致，不修改上游 C++/CUDA 源码；差异仅在部署适配包装层
（`serve.sh` 双引擎/模型选择、`ensure_hugepages.sh` HugePages 选择与回退、`install_service.sh`、
`serve-qwen4.sh`、README 与资产）。最新上游只读参考副本位于 `temp/pico-thor-qwen4-latest/`
（不含 `.git`），同步核对清单见 `backend/engine/README.md`。
`backend/engine/serve.sh` 按 `config/model.env` 的 `THOR_SELECTED_*`（每模型 profile）选择并启动引擎，
默认启动 `backend/engine/build/pico-qwen4`；只有选中 GGUF、原生二进制/模型不可用或 `THOR_FORCE_GGUF=1`
时才使用 `backend/engine/build/thor-engine`（llama.cpp 兼容二进制）。

- 原生路径的 `/test/` 监控台直接读取引擎原生 `/status`、`/api/state/stream`、`/api/logs/stream`、
  `/api/monitor`、`/api/bench`，吞吐显示为原生 pico 的 DFlash2 实时数据（1×262K 轻量档位，
  `THOR_HUGEPAGES=16384`、`THOR_PLE_CACHE_MB=2048`，典型单流远高于 GGUF 回退的 ~25 tok/s）。
- 回退路径只保证功能与 OpenAI 兼容接口，使用 llama.cpp 的 `/slots`、`/metrics`、`/props`，由
  `backend/testapi.py` 重建 pico 页面所需 schema。
- 原生模型首次部署需要下载约 46.9GB 的 `RadixArk/Qwen4-35B-A3B-NVFP4` 与 0.79GB 的
  `dari-ai/Qwen4-35B-A3B-DFlash2-Agent`（其中 PLE ngram 表段驻留磁盘；GPU 权重约 27GB）。
  叠加 Fable LoRA 的稀疏覆盖目录只新增约 2.62GiB（`aaa-fable-lora-merged-dense.safetensors`），
  其余 shard 硬链接复用基座，不复制、不修改基座文件。

## 本机开发与部署纪律

车机只作部署验收，不承担开发验证。改代码后先在本机跑通，再部署。

```bash
# 1. 前端：类型检查 + 构建到 backend/templates 与 backend/static/ui
cd frontend && pnpm run typecheck && pnpm run build

# 2. 后端：单测
cd backend && python -m unittest discover -s tests

# 3. 端到端：本机起后端 + 假引擎/假遥测，浏览器走完初始化/对话
python backend/scripts/dev.py --reset --fake-engine --fake-tegra
#   http://127.0.0.1:8092/   首次是系统初始化 Modal；对话页流式返回思考过程与答案
```

`backend/scripts/dev.py` 设置 `THOR_UI_DIR=backend/static/ui`、`THOR_TEMPLATES_DIR=backend/templates`、`PYTHONPATH` 含 `backend`，并以 `uvicorn --app-dir backend` 启动；本地开发数据与 SQLite 落在 `temp/dev/`（已忽略）。

`backend/scripts/fake_engine.py` 只实现 `/health`、`/props`、`/v1/models`、`/v1/chat/completions`，用于在没有 GPU 的机器上验证界面与流式渲染。真实推理仍由车机上的 `thor-engine` 提供。

工具脚本：`backend/scripts/merge_lora_nvfp4.py`（Fable LoRA 融合与 `--verify-only` 校验，依赖 numpy；合成模型单测见 `backend/tests/test_lora_merge.py`）、`backend/scripts/bench_fable_models.py`（4 任务编码 + SSE 计时评测）；模型 registry/profile/DB 迁移测试见 `backend/tests/test_model_profiles.py`。

前端只产出静态文件：`backend/templates/chat.html`（对话）、`backend/templates/dashboard.html`（控制台）与 `backend/static/ui/`（JS/CSS/vendor/图标/manifest/sw），由后端托管渲染，不需要 Node 常驻。

## 文档、测试页与推理 API 开关

`docs`、`test`、`api` 三个功能开关默认全部开启，管理员可在 **控制台 → 设置 → 站点与功能开关** 中独立启停；保存后立即生效并写入 SQLite `config`，重启后端后保持：

| 开关 | 默认 | 控制范围 | 关闭后行为 |
|---|---|---|---|
| `docs_enabled` | 开 | `/docs`、`/openapi.json` | 返回 404 |
| `test_enabled` | 开 | `/test/`、`/monitor/`、`/test/api/*` 遥测与测速接口 | 返回 404 |
| `api_enabled` | 开 | `/v1/*` OpenAI 兼容推理接口 | 返回 404(不影响网页对话与后台 `/api/ui/*`) |

也可直接调用：

```bash
PUT /api/ui/config  {"docs_enabled": false, "test_enabled": false, "api_enabled": false}
```

环境变量 `THOR_DOCS`、`THOR_TEST`、`THOR_API` 可分别设为 `on|off` 强制覆盖数据库设置。

## 品牌标题、Logo 与图标

默认品牌标题为 **`Thor LLM`**(显示在 Logo 右侧、登录/注册 Modal、浏览器标题与 PWA manifest)。
默认 DeepSeek 预设直接使用 `chat.deepseek.com` 的官方 `favicon.svg`(50×50 蓝色鲸鱼),`/brand/logo`、`/brand/icon`、`/icon.svg` 与该官方图标一致。
管理员在 **控制台 → 设置 → 品牌标题、Logo 与图标** 中配置,保存到 SQLite(`branding` 表与 `config.site_name`),重启后端后仍保持生效:

- 品牌标题:1–64 个字符,与 Logo/图标一起保存;保存后刷新页面生效,重启 `thor-llm` 后保持。
- 内置预设:DeepSeek、Qwen、OpenAI/ChatGPT、Anthropic/Claude、Google Gemini、Meta Llama、Mistral AI、Ollama;预设同时提供对话页 Logo(`/brand/logo`)与配套 favicon 图标(`/brand/icon`)。
- 自定义上传:管理员可上传 Logo 与 favicon 图标文件(SVG / PNG / JPEG / WebP,图标另支持 ICO,单文件上限 512 KB),图标可留空并沿用自定义 Logo。
- 保存后页面自动刷新显示新标识;管理员也可随时重启 `thor-llm` 再刷新,仍为所选标题与标识。`/icon.svg`、`/favicon.ico` 与 `/manifest.webmanifest` 会随品牌设置动态变化。
- 相关接口:`GET /api/branding`(公开,含 `site_name`)、`GET/PUT /api/ui/branding`(需 `users.write`,可同时提交 `site_name`、`preset` 与上传文件)、`GET /brand/logo`、`GET /brand/icon`、`GET /brand/preset/<id>/logo.svg|icon.svg`。

## 网络搜索

支持配置多个搜索源与多个 API Key,并同时启用多个有效搜索源(不再限制只能启用一个):

- 搜索源:Tavily、Brave、Exa、博查、自定义 MCP。标准搜索源需填写有效 API Key;自定义 MCP 需填写 `http://` 或 `https://` MCP 地址(API Key 可选)。
- **有效性校验**:未配置有效 API Key / MCP 地址的搜索源标记为「不可用」,无法启用。没有任何「已启用且有效」的搜索源时,无法开启联网搜索(后端返回 400,前端总开关与对话页「联网搜索」按钮禁用)。
- **自动关闭**:若禁用或清空最后一个有效搜索源,联网搜索总开关会自动关闭(`search_enabled=false`),重新配置有效源后才能再次开启。
- **使用策略**(`search_mode`,保存在用户设置中,可在「网络搜索」页或设置弹窗「工具」分区修改):
  - `random`(默认):每次搜索从所有已启用有效源中随机选择一个;该源失败时自动切换到下一个有效源。
  - `merge`:并发查询所有已启用有效源,按 URL/标题去重合并结果(最多 8 条),单个源失败不影响其他源结果。
- 接口:`GET /api/ui/search` 返回 `{providers, valid_count, enabled, mode}`;`PUT /api/ui/search` 保存单个搜索源配置并返回最新状态;provider 增加 `usable` 字段。`GET/PUT /api/ui/settings` 增加 `search_mode`。
- **密钥显示**:已保存的搜索/MCP API Key 只返回给已认证的所属用户(服务端 Fernet 加密存储,`/api/ui/*` 响应 `Cache-Control:no-store`);「网络搜索」页和设置弹窗「工具」分区的密钥输入框默认以 `type=password` 掩码显示实际已保存值,点击眼睛 SVG 按钮切换明文/掩码,不再显示空输入框;清空后保存会移除该密钥并自动停用无有效密钥的搜索源。同组件也用于账户密码、用户管理密码与上游 Provider API Key 输入框。

## CI 与一键部署包

`.github/workflows/ci-package.yml` 在 push / PR / tag 上执行:

1. 安装后端依赖与 `frontend` 依赖(`pnpm install --frozen-lockfile`);
2. 运行一键验证 `python backend/tests/run_all.py`(Python 单元测试 + Node 运行时测试 + 前端 typecheck/build + py_compile + bash -n);
3. 运行 `backend/scripts/package.sh`,生成 `temp/dist/thor-llm-deploy-<version>.tar.gz` 与 `.sha256`,作为 Actions artifact 上传;
4. 打 `v*` tag 时自动创建/更新 GitHub Release 并附带该部署包。

一键部署包解压后含顶层 `install.sh`,在车机上执行 `sudo bash ./install.sh` 即可完成迁移部署。

`/test/` 原样托管上游 `pico-thor-qwen4` v0.10.0 的监控/测速/请求监看页面（`backend/engine/web/`，不手改）。

原生 pico 引擎运行时，后端将以下路由直接代理到引擎原生端点：

- `GET /test/api/state` → 引擎 `/status`；`GET /test/api/state/stream` → `/api/state/stream`。
- `GET /test/api/logs` / `/test/api/logs/stream` → `/api/logs` / `/api/logs/stream`。
- `POST /test/api/pricing`、`/test/api/bench`、`/test/api/totals-reset`、`/test/api/monitor/clear` 与 `GET /test/api/monitor` → 对应 `/api/*`；`/test/health`、`/test/metrics`、`/test/tokenize` 直通。

只有在 GGUF/llama.cpp 回退时，才使用 `backend/testapi.py` 适配层（由 `/slots`、`/metrics`、`/props` 重建 pico schema）：

- `GET /test/api/state`、`/test/api/state/stream`：由 llama.cpp 的 `/slots`、`/metrics`、`/props` 重建 pico schema（引擎信息、槽位、实时 tok/s、历史曲线、请求记录、累计用量、统一内存）。
- `GET /test/api/logs`、`/test/api/logs/stream`：后端侧请求/槽位事件环形日志，SSE 每秒增量。
- `POST /test/api/pricing`、`/test/api/totals-reset`：计价与累计清零。
- `POST /test/api/bench`：按页面协议跑并发 decode / prefill 扫描，返回 `status`、`result`、`done` 帧；数据来自真实引擎流式请求。
- `GET /test/api/monitor`：返回空列表（监控页按“暂无请求”渲染），`clear` 为空操作。
- GPU 负载与温度来自 `tegrastats --interval 1000`：`GR3D_FREQ` 是利用率，`gpu@` 是温度，
  `RAM` 行给统一内存；本机用 `backend/scripts/dev.py --fake-tegra` 喂合成数据，`THOR_TEGRASTATS` 可覆盖命令。
- GPU 功耗读取顺序：① `tegrastats` 行里的 `VDD_GPU` / `INA_GPU`（mW÷1000 得 W）；
  ② `hwmon` 里 label 含 `gpu` 的 `power*_input`（µW÷1e6 得 W）。命中就显示功耗图。
  都没有时 `hardware.gpus[0].power = null`，页面不画功耗图，Logs 打一条 warn 说明原因
  （含现有传感器名）。本板 `tegrastats` 无电源字段、hwmon 只有 `tmp451` 温度传感器、
  INA3221 在 MCU 侧未接 SoC，所以读数不可用。详见 `docs/architecture.md`。

## 界面来源

对话页采用 chat.deepseek.com 的问答交互皮囊：左侧会话侧栏、顶部模型信息、居中对话列、思考折叠、底部圆角输入框与欢迎页；品牌位默认使用 DeepSeek 鲸鱼 logo 与 DSH 令牌（`frontend/src/styles/dsh-platform.css`，主色 `#4d6bfe`），Logo 右侧标题默认 `Thor LLM`，可由管理员在控制台品牌设置中修改标题、切换预设或上传自定义 Logo/图标。登录/注册/首次初始化均为页面中央 Modal（含忘记密码说明、服务条款、隐私政策与注册同意勾选），不新增路由页面。`/dashboard` 控制台沿用 DSH 配色与壳层。全部为静态前端构建产物，由后端渲染模板并托管，不启动 Harness 进程。契约见 `docs/frontend-redesign.md`。

- 助手回复按 Markdown 渲染（标题、列表、表格、代码块、行内代码、链接、KaTeX），渲染前统一转义，模型输出无法注入标签；未闭合的代码块在流式过程中也按代码块显示。
- 前端默认使用 **pnpm**（`frontend/pnpm-lock.yaml`，CI 使用 `pnpm install --frozen-lockfile`）。
- 管理员可在 **控制台 → 本地模型 → 引擎设置** 配置上下文大小、并发槽位、GPU 层数、线程、Batch/UBatch、Flash Attention、KV 缓存类型、Pico 精度、KV RAM Cache 与模型别名；保存写入 `/zeekr_data/thor-llm/config/engine.env`、同步当前选中模型的 `profile_json.runtime` 与 `config/model.env` 并重启引擎，接口 `GET/PUT /api/ui/engine/config`。
- 设置 Modal 采用 Grok 风格左右分栏（左侧分区导航、右侧内容区，切换分区即复位滚动），「开发者」分区使用代码图标；控件统一 `box-sizing:border-box` 与 38px 高度，数值项使用自研 −/+ 步进器（无原生 spinner），停止词输入与「+ 添加」按钮同高不换行；弹窗已拆分为 `components/settings/*` 模块。
- 对话过程块对齐 DSH：CoT 使用 24px 紧凑披露行（思考图标 + 思考中/已思考 + 首行预览 + 展开 Markdown），**无 shimmer 抖动**，流式期间点击即可展开并实时原位更新正文；搜索使用 WebBlock 卡片（provider/query + 编号来源 + 安全链接 + 摘要，最高 320px 滚动），无内容时不渲染空块；历史回放同样按 `user → assistant(search/reasoning/answer)` 展示，不再出现原始 system 文本。
- 消息操作使用 DSH 16px SVG 图标：用户消息 hover 显示复制/编辑（触屏常显），助手消息固定显示复制/重新生成，最后一个助手分组即使尾部有搜索提示也保留重新生成；`core/clipboard.ts` 同时支持 HTTPS Clipboard API 与 HTTP `execCommand('copy')` 降级，用户/助手、API Key 前缀与一次性密钥弹窗复制统一使用。降级路径在存在模态 `<dialog>` 时会把临时 textarea 挂到最上层 dialog 内（而非 inert 的 `document.body`）并确认取得焦点后才执行复制，解决新建 API Key 弹窗中点击复制 SVG 按钮看似成功但剪贴板为空的问题。
- 移动端登录/注册/初始化与法律文档弹窗补齐作用域 `box-sizing:border-box` 与流式宽度（桌面 400px；≤480px 为 100% 卡片、左右 12px；≤360px 左右 10px），输入框 44px/16px 防缩放、密码眼睛按钮保持在输入框内；`auth-info-modal` 同步采用流式宽度。
- Logo + 站点名整体为“返回对话首页”按钮：对话侧栏 `.chat-brand-home` 与控制台 `.brand` 均带 hover/active 效果并回到 `/`；桌面侧栏收起后保留 64px 图标栏（Logo、展开按钮、开启新对话、搜索与用户头像始终可见），收起状态写入 localStorage；移动端抽屉 300px 滑入 + 遮罩渐变。
- 历史对话管理：搜索框带防抖与请求序号防竞态，匹配标题与消息内容（`match_snippet` 摘要高亮）；每条历史右侧 `…` 菜单提供重命名（行内编辑）与删除（确认弹窗），空搜索恢复完整历史列表。
- 搜索 Provider 网络错误精确分类(TLS/DNS/超时/拒绝/协议/HTTP 状态)并隐藏密钥与 URL query；Tavily/Exa 失败自动尝试 REST 回退；搜索失败以 `scope:"search"` 事件返回，对话页仅在回答上方显示简洁的琥珀色「联网搜索不可用」非阻断提示，详细 TLS/DNS/HTTP 诊断保留在管理后台搜索测试与搜索设置页。
- 控制台 `#/keys` 与 `#/usage` 采用 DeepSeek Platform 风格（极简白底、黑色主按钮、锁形安全提示、紧凑摘要、表格、一次性密钥弹窗；用量页含 7/14/30 天范围、请求/平均耗时指标切换、趋势图与明细表），并拆分到 `components/platform/*`；普通用户与管理员共用控制器，仅按权限切换数据范围。
- 控制台 `#/settings` 按类别拆分：左侧分类导航 + 右侧当前分类内容，包含「对话与生成」（对话引擎、上游 provider、「生成参数」内部再分提示词与预设 / 采样参数 / 输出与停止词 / 思考模式）、「外观与品牌」（控制台主题、品牌标题/Logo/favicon）、「账号与安全」（当前身份、修改密码、退出登录）、「站点与功能」（管理员：注册、API 文档、测试页、推理 API），支持 `#/settings?section=...` 深链与方向键/Home/End 切换。
- 设置弹窗分六个分区（通用 / 显示 / 采样与惩罚 / 工具 / 开发者 / 导入导出），提供 llama.cpp 同类的采样参数：`temperature`、`top_p`、`top_k`、`min_p`、`repeat_penalty`、`repeat_last_n`、`presence_penalty`、`frequency_penalty`、`dynatemp_range`、`dynatemp_exponent`、`xtc_probability`、`xtc_threshold`、`typ_p`、`dry_multiplier`、`dry_base`、`dry_allowed_length`、`dry_penalty_last_n`、`max_tokens`、`seed`、`stop`、`samplers`、`backend_sampling`、`custom_json`，以及系统提示、思考开关与思考强度（`low`/`high`/`xhigh`）、搜索配置、自定义 CSS、导入导出。保存后下一条消息生效，参数随 `/v1/chat/completions` 原样转发给引擎。
- 代码块按语言高亮（python / js / ts / bash / json / sql / rust / go / c / cpp），高亮在转义之后生成，不引入外部脚本。
- 设置页提供「精确 / 平衡 / 创造」三档采样预设与「恢复默认」，停止词是逐条 chip 编辑（最多 8 个，回车添加、点 × 删除）。
- 对话页支持：会话搜索、双击铅笔重命名、导出当前对话为 JSON、复制回答、重新生成（旧回答保留为变体，用 `‹ 1 / 2 ›` 切换）。
- 回答过程显示实时 token 统计：流式期间后端按 `stats` SSE 事件推送 `生成中 · tok/s · tok`，前端原位更新；完成后显示引擎精确的 `tok/s · 生成 token · prompt token`（请求带 `stream_options.include_usage=true`，`done.timings` 与消息一起持久化）。
- 行内 `$...$` / `\(...\)` 与块级 `$$...$$` / `\[...\]` 公式用本地 KaTeX 渲染（`/ui/vendor/katex`），不联网。
- 附件支持文本类文件与 PDF：文本直接读入，PDF 在浏览器里用 `pdf.js` 抽文本，再以「【附件】…【附件结束】」块并入消息；单条消息总预算 120k 字符，超出截断。图片会被拒绝并提示当前模型是纯文本。
- 对话引擎可选：本地引擎或管理员添加的任意 OpenAI 兼容上游（`/api/ui/providers`，按用户保存 `provider_id`）。聊天请求按所选端点直连，`/v1` 仍固定走本地引擎。
- 「编辑并重发」会在新会话里重建该消息之前的历史，原对话完整保留（分支而非覆盖）。
- 控制台本地模型页（`frontend/src/pages/admin-model.ts`）展示模型类型 badge（`Pico NVFP4` / `llama.cpp GGUF`）与引擎说明，选中模型后继续轮询 `/api/ui/model` 直至就绪（最长 240 秒）；选择所需 profile 参数由后端写入 SQLite 与 `config/model.env`，前端不重复拼参数。
- PWA：`/manifest.webmanifest`、`/sw.js`、`/icon.svg` 由后端提供；Service Worker 对 `/ui/`、`/styles/`、`/brand/` 走 network-first，`/api/`、`/v1/`、`/docs` 不缓存。
  浏览器只在安全上下文（`localhost` 或 HTTPS）里提供 Service Worker；用 `http://192.168.50.88` 访问时注册会被浏览器跳过，manifest 与图标仍可用。

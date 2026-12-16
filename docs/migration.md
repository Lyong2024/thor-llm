# 从 pico-thor-qwen4 迁移

## 映射

| 旧 | 新 |
|---|---|
| `C:\AI\thor-u\pico-thor-qwen4` | `C:\AI\thor-u\thor-llm` |
| `/zeekr_data/pico-thor-qwen4` | `/zeekr_data/thor-llm/engine` |
| `/zeekr_data/pico-gateway` | `/zeekr_data/thor-llm`（数据目录） |
| 原 `gateway/` 前端与后端 | `frontend/`（TS 源码）+ `backend/`（FastAPI 与构建产物） |
| `/zeekr_data/dsh` | `/zeekr_data/thor-llm/dsh`（仅数据保留，无服务） |
| `/zeekr_data/node` | 不再使用（旧运行时可保留） |
| `/zeekr_data/caddy` | 不再使用（后端直接监听 :80） |
| `qwen4.service` | `thor-engine.service` |
| `pico-gateway.service` | `thor-llm.service`（直接监听 :80 + 回环引擎代理） |
| `dsh.service` | 不再部署（无对应新单元） |
| `caddy.service` | 不再部署（旧的 `thor-caddy.service` 在升级时停用并移除） |
| `PICO_*`（部署层） | `THOR_*` |
| `sk-pico-` | `sk-thor-`（旧前缀兼容） |
| `pico_session` | `thor_session` |
| `/zeekr_data/pico-models` | `/zeekr_data/thor-llm/models` 符号链接 |

## 迁移行为

`backend/deploy/install.sh`：

1. 铺代码到 `/zeekr_data/thor-llm`：`backend/`（含构建产物）与 `frontend/`（不含 `node_modules`）；不覆盖已有 `state.sqlite`、`secret.key`、`bootstrap.txt`。
2. 迁移 CUDA 13 运行时（`engine/cuda13`）；`models` 用符号链接；不复制 ~47G NVFP4/DFlash2 权重；不再依赖 Caddy。
3. 原生 `pico-qwen4` v0.10.0 二进制安装为 `engine/build/pico-qwen4`（优先）；旧 llama.cpp 二进制保留为 `engine/build/thor-engine` 仅作 GGUF 回退。
4. 停旧四单元（`qwen4` / `pico-gateway` / `dsh` / `caddy`）并禁用；同时停用并移除旧的 `thor-caddy.service`。
5. 复制 SQLite/secret/bootstrap；旧 Key 仍可用。
6. 启动新两单元：`thor-engine` → `thor-llm`（FastAPI 直接监听 `:80`，`CAP_NET_BIND_SERVICE`）。
7. 健康检查失败时自动恢复旧单元。

旧 `/zeekr_data/thor-llm/gateway` 目录（若存在）保留为冷备，新 `thor-llm.service` 只指向 `backend/`。
冷启动恢复链 `backend/deploy/persist/thor-restore.sh` 只重装两个现有单元（`thor-engine`、`thor-llm`），启动顺序同上。

## 数据兼容

- 旧 Key 仍可通过 `/v1` 校验；新签发 Key 为 `sk-thor-`。
- Cookie 改名后旧浏览器会话失效，重新登录一次。
- `config.site_name` 在数据库迁移时从 `pico` 或旧默认 `thor-llm` 改为 `Thor LLM`。
- 旧对话、用户、角色、使用量全部保留。

## 回滚

旧目录和旧单元未删除。手动回滚：

```bash
sudo systemctl stop thor-llm thor-engine || true
sudo systemctl disable thor-llm thor-engine || true
rm -f /etc/systemd/system/thor-caddy.service /etc/systemd/system/multi-user.target.wants/thor-caddy.service
systemctl daemon-reload
sudo systemctl enable --now qwen4 pico-gateway dsh caddy
```

如果只需要回退 80 端口，把旧 `caddy` + `pico-gateway` 单位重新启用即可；新数据目录不动。

## 重新初始化

仅当需要清空账号时：

```bash
sudo systemctl stop thor-llm
sudo mv /zeekr_data/thor-llm/state.sqlite /zeekr_data/thor-llm/state.sqlite.bak
sudo mv /zeekr_data/thor-llm/secret.key /zeekr_data/thor-llm/secret.key.bak
sudo systemctl start thor-llm
```

随后打开 `http://192.168.50.88/`，会回到系统初始化。

## 注意

- 引擎二进制内部仍使用 `PICO_*` 调优变量和 `pico_qwen4_*` Prometheus 指标名；这是上游引擎契约，不是产品名残留。
- 旧 `sk-pico-` Key 只在迁移期兼容；确认客户端换用 `sk-thor-` 后应撤销旧 Key。
- `backend/deploy/install.sh` 会停旧服务，建议在无推理任务时执行。

#!/usr/bin/env bash
# thor-llm installer. Run as root from the repository root or an unpacked
# deployment package:
#   sudo bash backend/deploy/install.sh
#   (the one-click package also provides a top-level ./install.sh wrapper)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
REPO_DIR="$(cd "$ROOT_DIR/.." && pwd)"
DATA_DIR="${THOR_DATA_DIR:-/zeekr_data/thor-llm}"
LEGACY_DATA="/zeekr_data/pico-gateway"
LEGACY_ENGINE="/zeekr_data/pico-thor-qwen4"
PUBLIC_URL="${THOR_PUBLIC_URL:-http://192.168.50.88/}"
TRUSTED_HOST="${THOR_TRUSTED_HOST:-192.168.50.88}"

log() { printf '[thor-install] %s\n' "$*"; }
die() { printf '[thor-install] ERROR: %s\n' "$*" >&2; exit 1; }

[[ "$(id -u)" -eq 0 ]] || die "run as root: sudo bash backend/deploy/install.sh"
id nvidia >/dev/null 2>&1 || die "user 'nvidia' does not exist"
[[ -f "$ROOT_DIR/app.py" ]] || die "missing backend/app.py"
[[ -f "$ROOT_DIR/deploy/units/thor-llm.service" ]] || die "missing deploy units"

esc() { printf '%s' "$1" | sed 's/[&|]/\\&/g'; }

wait_http() {
    local url="$1" tries="$2" i
    for ((i = 1; i <= tries; i++)); do
        if python3 - "$url" <<'PY'
import sys, urllib.request
try:
    with urllib.request.urlopen(sys.argv[1], timeout=2) as r:
        sys.exit(0 if r.status == 200 else 1)
except Exception:
    sys.exit(1)
PY
        then return 0; fi
        sleep 1
    done
    return 1
}

wait_port() {
    local port="$1" tries="$2" i
    for ((i = 1; i <= tries; i++)); do
        if python3 - "$port" <<'PY'
import socket, sys
s = socket.socket(); s.settimeout(1)
try:
    s.connect(("127.0.0.1", int(sys.argv[1]))); sys.exit(0)
except Exception:
    sys.exit(1)
finally:
    s.close()
PY
        then return 0; fi
        sleep 1
    done
    return 1
}

legacy_present=0
for unit in qwen4 pico-gateway dsh caddy; do
    if systemctl list-unit-files "${unit}.service" >/dev/null 2>&1 && systemctl cat "${unit}.service" >/dev/null 2>&1; then
        legacy_present=1
    fi
done

rollback() {
    log "deployment failed; restoring legacy units"
    systemctl stop thor-llm.service thor-engine.service 2>/dev/null || true
    systemctl disable thor-llm.service thor-engine.service 2>/dev/null || true
    if [[ "$legacy_present" == "1" ]]; then
        systemctl enable --now qwen4.service 2>/dev/null || true
        systemctl enable --now pico-gateway.service 2>/dev/null || true
        systemctl enable --now dsh.service 2>/dev/null || true
        systemctl enable --now caddy.service 2>/dev/null || true
    fi
}
trap 'rollback' ERR

log "staging $ROOT_DIR -> $DATA_DIR"
mkdir -p "$DATA_DIR"/{backend,frontend,engine,runtime,py,config}

# Backend application files (engine/deploy/scripts/tools/persist live inside backend/).
tar -C "$ROOT_DIR" --exclude='__pycache__' --exclude='*.pyc' \
    --exclude='engine' --exclude='./engine' \
    --exclude='deploy' --exclude='./deploy' \
    --exclude='scripts' --exclude='./scripts' \
    --exclude='tools' --exclude='./tools' \
    --exclude='persist' --exclude='./persist' \
    -cf - . | tar -C "$DATA_DIR/backend" -xf -
tar -C "$ROOT_DIR" --exclude='engine/build' --exclude='engine/cuda13' --exclude='engine/models' -cf - engine | tar -C "$DATA_DIR" -xf -
tar -C "$ROOT_DIR" -cf - deploy | tar -C "$DATA_DIR" -xf -
if [[ -d "$REPO_DIR/frontend" ]]; then
    tar -C "$REPO_DIR" --exclude='frontend/node_modules' --exclude='node_modules' -cf - frontend | tar -C "$DATA_DIR" -xf -
fi
top_files=()
for f in docs README.md README.en.md AGENTS.md CLAUDE.md CONTRIBUTING.md CODE_OF_CONDUCT.md SECURITY.md CHANGELOG.md CITATION.cff LICENSE THIRD_PARTY_LICENSES .editorconfig; do
    if [[ -e "$REPO_DIR/$f" ]]; then
        top_files+=("$f")
    fi
done
if [[ ${#top_files[@]} -gt 0 ]]; then
    tar -C "$REPO_DIR" -cf - "${top_files[@]}" | tar -C "$DATA_DIR" -xf -
fi
rm -f "$DATA_DIR/Caddyfile" "$DATA_DIR/deploy/units/thor-caddy.service"
if [[ ! -d "$DATA_DIR/engine/cuda13" && -d "$LEGACY_ENGINE/cuda13" ]]; then
    log "hard-linking CUDA 13 runtime"
    cp -al "$LEGACY_ENGINE/cuda13" "$DATA_DIR/engine/cuda13"
fi
if [[ ! -e "$DATA_DIR/models" ]]; then
    [[ -d /zeekr_data/pico-models ]] || die "model source /zeekr_data/pico-models not found"
    ln -s /zeekr_data/pico-models "$DATA_DIR/models"
fi
GGUF_PATH="${THOR_GGUF:-/zeekr_map/models/Qwen3.8-35B-A3B-Q4_K_M.gguf}"
# Preferred native engine: pico-thor-qwen4 v0.10.0 binary (NVFP4 + DFlash2).
if [[ ! -x "$DATA_DIR/engine/build/pico-qwen4" ]]; then
    pico_src="${THOR_PICO_BINARY:-}"
    if [[ -z "$pico_src" && -x "$LEGACY_ENGINE/build/pico-qwen4" ]]; then
        pico_src="$LEGACY_ENGINE/build/pico-qwen4"
    fi
    if [[ -n "$pico_src" && -f "$pico_src" ]]; then
        log "installing native pico engine binary from $pico_src"
        mkdir -p "$DATA_DIR/engine/build"
        install -m 0755 "$pico_src" "$DATA_DIR/engine/build/pico-qwen4"
    fi
fi
# GGUF fallback binary (llama.cpp server), used only when native NVFP4 path is unavailable.
if [[ ! -x "$DATA_DIR/engine/build/thor-engine" ]]; then
    llama_src="${THOR_ENGINE_BINARY:-}"
    if [[ -z "$llama_src" && -x /zeekr_data/llama-qwen4-gpu/llama-server ]]; then
        llama_src=/zeekr_data/llama-qwen4-gpu/llama-server
    fi
    if [[ -n "$llama_src" && -f "$llama_src" ]]; then
        log "installing GGUF fallback engine binary from $llama_src"
        mkdir -p "$DATA_DIR/engine/build"
        install -m 0755 "$llama_src" "$DATA_DIR/engine/build/thor-engine"
        src_dir="$(dirname "$llama_src")"
        for lib in "$src_dir"/*.so "$src_dir"/*.so.*; do
            [[ -e "$lib" ]] || continue
            cp -a "$lib" "$DATA_DIR/engine/build/"
        done
    fi
fi
if [[ ! -x "$DATA_DIR/engine/build/pico-qwen4" && ! -x "$DATA_DIR/engine/build/thor-engine" ]]; then
    die "no engine binary: install pico-qwen4 release (engine/scripts/setup_cuda13_thor.sh) or set THOR_PICO_BINARY/THOR_ENGINE_BINARY"
fi
if [[ -f "$GGUF_PATH" ]]; then
    printf '%s\n' "$GGUF_PATH" > "$DATA_DIR/engine/gguf.path"
else
    rm -f "$DATA_DIR/engine/gguf.path"
fi

if [[ ! -d "$DATA_DIR/models/Qwen4-35B-A3B-NVFP4" && ! -f "$DATA_DIR/engine/gguf.path" ]]; then
    die "model missing: neither NVFP4 directory nor a GGUF file was found"
fi

req_hash="$(sha256sum "$ROOT_DIR/requirements.txt" | awk '{print $1}')"
if [[ "$(cat "$DATA_DIR/py/.requirements.sha" 2>/dev/null || true)" != "$req_hash" ]]; then
    if [[ ! -d "$DATA_DIR/py/fastapi" && -d "$LEGACY_DATA/py/fastapi" ]]; then
        log "hard-linking migrated Python dependencies"
        cp -al "$LEGACY_DATA/py/." "$DATA_DIR/py/"
    fi
    if [[ ! -d "$DATA_DIR/py/fastapi" ]]; then
        log "installing backend Python dependencies as nvidia"
        chown -R nvidia:nvidia "$DATA_DIR/py"
        sudo -u nvidia -H -- python3 -m pip install --disable-pip-version-check \
            --target "$DATA_DIR/py" -r "$ROOT_DIR/requirements.txt"
    fi
    [[ -d "$DATA_DIR/py/fastapi" ]] || die "backend Python dependencies are missing"
    printf '%s\n' "$req_hash" > "$DATA_DIR/py/.requirements.sha"
fi

log "stopping legacy services"
for unit in caddy dsh pico-gateway qwen4; do
    systemctl stop "${unit}.service" 2>/dev/null || true
done
for unit in caddy dsh pico-gateway qwen4; do
    for _ in $(seq 1 10); do
        systemctl is-active --quiet "${unit}.service" || break
        sleep 1
    done
    if systemctl is-active --quiet "${unit}.service"; then
        die "legacy ${unit}.service did not stop"
    fi
done
for unit in caddy dsh pico-gateway qwen4; do
    systemctl disable "${unit}.service" 2>/dev/null || true
done
log "retiring thor-caddy (thor-llm now serves port 80 directly)"
systemctl stop thor-caddy.service 2>/dev/null || true
systemctl disable thor-caddy.service 2>/dev/null || true
rm -f /etc/systemd/system/thor-caddy.service /etc/systemd/system/multi-user.target.wants/thor-caddy.service

if [[ ! -f "$DATA_DIR/state.sqlite" && -f "$LEGACY_DATA/state.sqlite" ]]; then
    log "migrating legacy database"
    python3 - "$LEGACY_DATA/state.sqlite" "$DATA_DIR/state.sqlite" <<'PY'
import sqlite3, sys
src = sqlite3.connect(sys.argv[1])
dst = sqlite3.connect(sys.argv[2])
with dst:
    src.backup(dst)
src.close()
dst.close()
PY
    chmod 0600 "$DATA_DIR/state.sqlite"
fi
if [[ ! -f "$DATA_DIR/secret.key" && -f "$LEGACY_DATA/secret.key" ]]; then
    install -m 0600 "$LEGACY_DATA/secret.key" "$DATA_DIR/secret.key"
fi
if [[ -f "$LEGACY_DATA/bootstrap.txt" && ! -f "$DATA_DIR/bootstrap.txt" ]]; then
    install -m 0600 "$LEGACY_DATA/bootstrap.txt" "$DATA_DIR/bootstrap.txt"
fi
chown nvidia:nvidia "$DATA_DIR"
chown -R nvidia:nvidia "$DATA_DIR/backend" "$DATA_DIR/frontend" "$DATA_DIR/py" "$DATA_DIR/config"
chown -R root:root "$DATA_DIR/engine" "$DATA_DIR/runtime"
chown -R root:root "$DATA_DIR/deploy" "$DATA_DIR/docs"
chown nvidia:nvidia "$DATA_DIR/README.md" "$DATA_DIR/AGENTS.md" 2>/dev/null || true
for file in "$DATA_DIR/state.sqlite" "$DATA_DIR/secret.key" "$DATA_DIR/bootstrap.txt"; do
    [[ -e "$file" ]] && chown nvidia:nvidia "$file" && chmod 0600 "$file"
done
find "$DATA_DIR/backend" -type d -exec chmod 0755 {} +
for script in "$DATA_DIR/engine/serve.sh" "$DATA_DIR/engine/ensure_hugepages.sh"; do
    [[ -f "$script" ]] || die "missing engine script $script"
    chmod 0755 "$script"
done

data_esc="$(esc "$DATA_DIR")"
url_esc="$(esc "$PUBLIC_URL")"
host_esc="$(esc "$TRUSTED_HOST")"
for unit in thor-engine thor-llm; do
    sed -e "s|/zeekr_data/thor-llm|$data_esc|g" \
        -e "s|http://192.168.50.88/|$url_esc|g" \
        -e "s|--trusted-host 192.168.50.88|--trusted-host $host_esc|g" \
        "$ROOT_DIR/deploy/units/${unit}.service" > "/etc/systemd/system/${unit}.service"
    chmod 0644 "/etc/systemd/system/${unit}.service"
done
systemctl daemon-reload

# Cold boot resets /etc; keep the whole chain in the persistent legacy persist dir.
mkdir -p /zeekr_data/llm/persist
for f in restore.sh thor-restore.sh set-ip set-ip-mount.service 99-nv_enx_default.network; do
    install -m 0755 "$DATA_DIR/deploy/persist/$f" "/zeekr_data/llm/persist/$f"
done
chmod 0755 "$DATA_DIR/deploy/persist/thor-backup.sh" 2>/dev/null || true
if ! grep -q "thor-restore.sh" /zeekr_data/llm/persist/restore.sh; then
    printf '\n# thor-llm cold-boot chain\nbash /zeekr_data/llm/persist/thor-restore.sh || true\n' >> /zeekr_data/llm/persist/restore.sh
    log "wired thor-restore into the legacy cold-boot hook"
fi
if ! grep -q "thor-restore.sh" /zeekr_data/llm/persist/set-ip; then
    printf '\n# thor-llm cold-boot chain (idempotent, non-blocking)\nif [ -x /zeekr_data/llm/persist/thor-restore.sh ]; then\n    nohup bash /zeekr_data/llm/persist/thor-restore.sh >> /zeekr_data/llm/persist/thor-restore.log 2>&1 &\nfi\n' >> /zeekr_data/llm/persist/set-ip
    log "wired thor-restore into set-ip"
fi
install -m 0755 /zeekr_data/llm/persist/set-ip /etc/init.d/set-ip

log "starting thor-engine"
systemctl enable thor-engine.service
systemctl restart thor-engine.service
wait_http "http://127.0.0.1:8091/health" 300 || die "engine health failed"

log "starting thor-llm backend on :80"
systemctl enable thor-llm.service
systemctl restart thor-llm.service
wait_http "http://127.0.0.1/" 60 || die "backend health failed on port 80"

log "writing cold-boot backup"
bash "$DATA_DIR/deploy/persist/thor-backup.sh" || log "backup failed; continuing"

trap - ERR
log "done"
log "main:    http://${TRUSTED_HOST}/dashboard"
log "chat:    http://${TRUSTED_HOST}/"
log "docs:    http://${TRUSTED_HOST}/docs"
log "bench:   http://${TRUSTED_HOST}/test/"
log "state:   ${DATA_DIR}/state.sqlite"
log "secrets: ${DATA_DIR}/bootstrap.txt"

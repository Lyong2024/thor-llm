#!/usr/bin/env bash
# Pre-start boot guard for thor-engine.service (runs as root via ExecStartPre=+)
#   1) Keeps Thor GPU HugePages carveout at THOR_HUGEPAGES/PICO_HUGEPAGES x 2 MiB
#      (default 16384 = 32.0 GiB) when the selected engine is pico; releases them
#      (target 0) when the selected engine/model is llama.cpp GGUF (or the native
#      pico binary/model is unavailable). If less than 90% of a non-zero target can
#      be allocated (fragmented memory), falls back to nr_hugepages=0 to avoid CUDA OOM.
#   2) Keeps volatile /run/log/journal bounded on embedded rootfs
#   3) Masks embedded-OS storage quota auto-cleaner units (*partition*manager*.service) that can
#      automatically purge non-whitelisted directories (such as model weights) above 50% disk usage
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
MODEL_DIR="${THOR_MODEL_DIR:-$ROOT_DIR/models/Qwen4-35B-A3B-NVFP4}"
PICO_BIN="${THOR_PICO_BIN:-$ROOT_DIR/build/pico-qwen4}"
FORCE_GGUF="${THOR_FORCE_GGUF:-0}"

SELECTION_ENV="${THOR_MODEL_SELECTION:-/zeekr_data/thor-llm/config/model.env}"
if [[ -f "$SELECTION_ENV" ]]; then
    set -a
    # shellcheck disable=SC1090
    . "$SELECTION_ENV"
    set +a
fi

# Resolve selected engine the same way as serve.sh: explicit THOR_SELECTED_ENGINE
# wins, otherwise legacy THOR_SELECTED_KIND decides; THOR_FORCE_GGUF=1 forces GGUF.
ENGINE="${THOR_SELECTED_ENGINE:-}"
if [[ "$FORCE_GGUF" == "1" ]]; then
    ENGINE="llama_cpp"
fi
if [[ "$ENGINE" != "pico" && "$ENGINE" != "llama_cpp" ]]; then
    if [[ "${THOR_SELECTED_KIND:-}" == "gguf" ]]; then
        ENGINE="llama_cpp"
    elif [[ "${THOR_SELECTED_KIND:-}" == "nvfp4" ]]; then
        ENGINE="pico"
    else
        ENGINE="auto"
    fi
fi
if [[ "$ENGINE" == "llama_cpp" ]]; then
    FORCE_GGUF=1
fi
if [[ "$ENGINE" == "pico" && -d "${THOR_SELECTED_MODEL:-}" && -f "${THOR_SELECTED_MODEL:-}/config.json" ]]; then
    MODEL_DIR="$THOR_SELECTED_MODEL"
fi

TARGET="${THOR_HUGEPAGES:-${PICO_HUGEPAGES:-16384}}"

# GGUF selection (or explicit override) does not use pico HugePages.
if [[ "$FORCE_GGUF" == "1" || "$ENGINE" == "llama_cpp" || ! -x "$PICO_BIN" || ! -d "$MODEL_DIR" || ! -f "$MODEL_DIR/config.json" ]]; then
    TARGET=0
fi

HP_FILE="/proc/sys/vm/nr_hugepages"
if [[ -r "$HP_FILE" ]]; then
    CUR="$(cat "$HP_FILE")"
    if [[ "$CUR" -ne "$TARGET" ]]; then
        echo "[thor-engine-guard] engine=$ENGINE model=$MODEL_DIR vm.nr_hugepages=$CUR != $TARGET, adjusting..."
        echo "$TARGET" > "$HP_FILE"
        CUR="$(cat "$HP_FILE")"
        if [[ "$CUR" -lt "$TARGET" ]]; then
            sync
            echo 3 > /proc/sys/vm/drop_caches 2>/dev/null || true
            echo 1 > /proc/sys/vm/compact_memory 2>/dev/null || true
            echo "$TARGET" > "$HP_FILE"
            CUR="$(cat "$HP_FILE")"
        fi
        if [[ "$TARGET" -gt 0 && "$CUR" -lt $(( TARGET * 9 / 10 )) ]]; then
            echo "[thor-engine-guard] only $CUR/$TARGET hugepages available (fragmented memory); falling back to 0 so native pico uses normal memory"
            echo 0 > "$HP_FILE"
            CUR="$(cat "$HP_FILE")"
        fi
        echo "[thor-engine-guard] vm.nr_hugepages now $CUR (target $TARGET)"
    fi
fi

# Keep volatile /run/log/journal bounded on embedded rootfs
if [[ -d /run/log/journal ]]; then
    read -r JKB _ < <(du -sk /run/log/journal 2>/dev/null || echo "0")
    if [[ -n "${JKB:-}" && "$JKB" -gt 81920 ]]; then
        echo "[thor-engine-guard] /run/log/journal=${JKB}KiB > 80MiB, vacuuming to 64M"
        journalctl --vacuum-size=64M >/dev/null 2>&1 || true
    fi
fi

# Guard against embedded-OS partition-quota auto-cleaner daemons that delete unrecognised
# directories on data partitions once usage crosses ~50%.
if [[ "${THOR_SKIP_PARTITION_GUARD:-${PICO_SKIP_PARTITION_GUARD:-0}}" != "1" ]] && command -v systemctl >/dev/null 2>&1; then
    while IFS= read -r _unit; do
        [[ -z "$_unit" ]] && continue
        _state="$(systemctl is-enabled "$_unit" 2>/dev/null || true)"
        _active="$(systemctl is-active "$_unit" 2>/dev/null || true)"
        if [[ "$_state" != "masked" || "$_active" == "active" || "$_active" == "activating" ]]; then
            echo "[thor-engine-guard] Stopping & masking storage quota auto-cleaner '$_unit' to protect model weights"
            systemctl stop "$_unit" 2>/dev/null || true
            systemctl mask "$_unit" 2>/dev/null || true
        fi
    done < <(systemctl list-unit-files --no-legend --no-pager '*partition*manager*.service' 2>/dev/null | awk '{print $1}')
fi

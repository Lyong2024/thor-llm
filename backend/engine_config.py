"""Persisted runtime configuration for the local inference engine.

Values are validated and written to an environment file read by serve.sh and
thor-engine.service. The backend exposes them through /api/ui/engine/config so
administrators can tune context size, slots, batching, caching and precision
without editing systemd units. Hardware-specific knobs are grouped separately
so future accelerators can extend the same schema.
"""

from __future__ import annotations

import math
import os
import re
import subprocess
from pathlib import Path
from typing import Any

DEFAULT_ENV_FILE = "/zeekr_data/thor-llm/config/engine.env"
CACHE_TYPES = ("f16", "bf16", "q8_0", "q5_0", "q4_0", "q4_1", "iq4_nl")
PICO_DTYPES = ("fp8", "bf16")
ALIAS_RE = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")

FIELDS: tuple[dict[str, Any], ...] = (
    {
        "key": "context_size",
        "env": "THOR_MAX_CONTEXT",
        "group": "性能与上下文",
        "label": "上下文大小",
        "type": "integer",
        "default": 262144,
        "min": 512,
        "max": 1048576,
        "step": 1024,
        "unit": "tokens",
        "hint": "模型单次对话可容纳的最大上下文 token 数。增大后显存/内存占用显著上升。",
    },
    {
        "key": "parallel_slots",
        "env": "THOR_MAX_SLOTS",
        "group": "性能与上下文",
        "label": "并发槽位",
        "type": "integer",
        "default": 1,
        "min": 1,
        "max": 64,
        "step": 1,
        "hint": "同时处理的请求数上限。槽位越多，每槽可分到的上下文通常越少。",
    },
    {
        "key": "gpu_layers",
        "env": "THOR_GPU_LAYERS",
        "group": "性能与上下文",
        "label": "GPU 层数 (GGUF)",
        "type": "integer",
        "default": 999,
        "min": -1,
        "max": 999,
        "step": 1,
        "hint": "GGUF 模式下卸载到 GPU 的层数，999 表示全部；-1 表示自动。",
    },
    {
        "key": "threads",
        "env": "THOR_THREADS",
        "group": "性能与上下文",
        "label": "CPU 线程数",
        "type": "integer",
        "default": 8,
        "min": 1,
        "max": 256,
        "step": 1,
        "hint": "GGUF 推理使用的 CPU 线程数（-t）。",
    },
    {
        "key": "batch_size",
        "env": "THOR_BATCH_SIZE",
        "group": "性能与上下文",
        "label": "Batch Size",
        "type": "integer",
        "default": 512,
        "min": 1,
        "max": 8192,
        "step": 128,
        "hint": "提示词批处理大小（-b）。",
    },
    {
        "key": "ubatch_size",
        "env": "THOR_UBATCH_SIZE",
        "group": "性能与上下文",
        "label": "UBatch Size",
        "type": "integer",
        "default": 512,
        "min": 1,
        "max": 8192,
        "step": 128,
        "hint": "物理批处理大小（-ub），不能大于 Batch Size。",
    },
    {
        "key": "flash_attention",
        "env": "THOR_FLASH_ATTN",
        "group": "性能与上下文",
        "label": "Flash Attention",
        "type": "choice",
        "default": "on",
        "options": ["on", "off"],
        "hint": "GGUF 模式是否启用 Flash Attention（-fa）。",
    },
    {
        "key": "cache_type_k",
        "env": "THOR_CACHE_TYPE_K",
        "group": "缓存与精度",
        "label": "K 缓存类型 (GGUF)",
        "type": "choice",
        "default": "q4_0",
        "options": list(CACHE_TYPES),
        "hint": "GGUF 模式 Key 缓存量化类型（--cache-type-k）。",
    },
    {
        "key": "cache_type_v",
        "env": "THOR_CACHE_TYPE_V",
        "group": "缓存与精度",
        "label": "V 缓存类型 (GGUF)",
        "type": "choice",
        "default": "q4_0",
        "options": list(CACHE_TYPES),
        "hint": "GGUF 模式 Value 缓存量化类型（--cache-type-v）。",
    },
    {
        "key": "kv_dtype",
        "env": "THOR_KV_DTYPE",
        "group": "缓存与精度",
        "label": "KV 精度 (Pico)",
        "type": "choice",
        "default": "fp8",
        "options": list(PICO_DTYPES),
        "hint": "Pico 引擎 KV 缓存精度（fp8 / bf16），GGUF 模式不使用。",
    },
    {
        "key": "dense_dtype",
        "env": "THOR_DENSE_DTYPE",
        "group": "缓存与精度",
        "label": "Dense 精度 (Pico)",
        "type": "choice",
        "default": "fp8",
        "options": list(PICO_DTYPES),
        "hint": "Pico 引擎 Dense 投影精度（fp8 / bf16），GGUF 模式不使用。",
    },
    {
        "key": "kv_ram_cache_gb",
        "env": "THOR_KV_RAM_CACHE_GB",
        "group": "缓存与精度",
        "label": "KV RAM Cache (GB)",
        "type": "number",
        "default": 0,
        "min": 0,
        "max": 1024,
        "step": 0.5,
        "unit": "GB",
        "hint": "Pico 引擎额外 KV 内存缓存容量，0 表示关闭。",
    },
    {
        "key": "alias",
        "env": "THOR_ALIAS",
        "group": "模型标识",
        "label": "模型别名",
        "type": "text",
        "default": "qwen4-35b-a3b",
        "pattern": ALIAS_RE.pattern,
        "hint": "OpenAI 兼容接口中的模型名，1-64 位字母/数字/._:-。",
    },
)
FIELD_BY_KEY: dict[str, dict[str, Any]] = {item["key"]: item for item in FIELDS}


def env_path() -> Path:
    return Path(os.environ.get("THOR_ENGINE_ENV", DEFAULT_ENV_FILE))


def defaults() -> dict[str, Any]:
    return {item["key"]: item["default"] for item in FIELDS}


def public_fields() -> list[dict[str, Any]]:
    return [
        {key: value for key, value in item.items()}
        for item in FIELDS
    ]


def _coerce(spec: dict[str, Any], value: Any) -> Any:
    key = spec["key"]
    kind = spec["type"]
    if kind == "integer":
        if isinstance(value, bool):
            raise ValueError(f"{key} must be an integer")
        if isinstance(value, int):
            parsed = value
        elif isinstance(value, float) and value.is_integer():
            parsed = int(value)
        elif isinstance(value, str) and re.fullmatch(r"-?\d+", value.strip()):
            parsed = int(value.strip())
        else:
            raise ValueError(f"{key} must be an integer")
        if "min" in spec and parsed < spec["min"]:
            raise ValueError(f"{key} must be >= {spec['min']}")
        if "max" in spec and parsed > spec["max"]:
            raise ValueError(f"{key} must be <= {spec['max']}")
        return parsed
    if kind == "number":
        if isinstance(value, bool):
            raise ValueError(f"{key} must be a number")
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{key} must be a number") from None
        if not math.isfinite(parsed):
            raise ValueError(f"{key} must be finite")
        if "min" in spec and parsed < spec["min"]:
            raise ValueError(f"{key} must be >= {spec['min']}")
        if "max" in spec and parsed > spec["max"]:
            raise ValueError(f"{key} must be <= {spec['max']}")
        return parsed
    if kind == "choice":
        text = str(value).strip()
        if text not in spec.get("options", []):
            raise ValueError(f"{key} must be one of: {', '.join(spec['options'])}")
        return text
    if kind == "text":
        if not isinstance(value, str):
            raise ValueError(f"{key} must be text")
        text = value.strip()
        pattern = spec.get("pattern")
        if pattern and not re.fullmatch(pattern, text):
            raise ValueError(f"{key} has an invalid format")
        if not (1 <= len(text) <= 64):
            raise ValueError(f"{key} must be 1-64 characters")
        return text
    raise ValueError(f"unsupported field type for {key}")


def validate_values(values: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for spec in FIELDS:
        key = spec["key"]
        if key not in values:
            raise ValueError(f"{key} is required")
        clean[key] = _coerce(spec, values[key])
    if clean["ubatch_size"] > clean["batch_size"]:
        raise ValueError("ubatch_size must be <= batch_size")
    return clean


def load_values() -> dict[str, Any]:
    values = defaults()
    path = env_path()
    if not path.is_file():
        return values
    env_values: dict[str, str] = {}
    try:
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            env_values[name.strip()] = value.strip()
    except OSError:
        return values
    for spec in FIELDS:
        raw = env_values.get(spec["env"])
        if raw is None:
            continue
        try:
            values[spec["key"]] = _coerce(spec, raw)
        except ValueError:
            continue
    if values["ubatch_size"] > values["batch_size"]:
        values["ubatch_size"] = values["batch_size"]
    return values


def _format(spec: dict[str, Any], value: Any) -> str:
    if spec["type"] == "number":
        return f"{float(value):g}"
    return str(value)


def write_values(clean: dict[str, Any]) -> None:
    path = env_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Managed by /api/ui/engine/config; restart thor-engine after edits."]
    for spec in FIELDS:
        lines.append(f"{spec['env']}={_format(spec, clean[spec['key']])}")
    payload = "\n".join(lines) + "\n"
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(payload, encoding="utf-8")
    os.chmod(temp, 0o644)
    os.replace(temp, path)


def update_values(patch: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(patch, dict):
        raise ValueError("engine config must be an object")
    current = load_values()
    for key, value in patch.items():
        if key not in FIELD_BY_KEY:
            raise ValueError(f"unknown engine setting: {key}")
        if value is None:
            continue
        current[key] = value
    clean = validate_values(current)
    write_values(clean)
    return clean


def payload() -> dict[str, Any]:
    return {
        "values": load_values(),
        "defaults": defaults(),
        "fields": public_fields(),
        "env_file": str(env_path()),
    }


def restart_engine() -> tuple[bool, str]:
    if os.environ.get("THOR_ENGINE_RESTART_DISABLED", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }:
        return True, ""
    try:
        result = subprocess.run(
            ["sudo", "-n", "/usr/bin/systemctl", "restart", "thor-engine"],
            capture_output=True,
            text=True,
            timeout=90,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)[:200]
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()[:200]
        return False, detail or f"systemctl exited {result.returncode}"
    return True, ""

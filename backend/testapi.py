"""Fallback telemetry adapter for the bundled pico-thor-qwen4 dashboard at /test/.

When the native pico engine (NVFP4 + DFlash2) is running, /test/api/* is proxied
directly to its native /api/* and /status endpoints. This adapter is only used
when the engine falls back to upstream llama.cpp (GGUF), which exposes /slots,
/metrics and /props instead; it rebuilds the pico schema so the page still works.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shlex
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

import httpx

_TEGRA_UTIL = re.compile(r"GR3D_FREQ\s+(\d+)%")
_TEGRA_TEMP = re.compile(r"\bgpu@([0-9.]+)C")
_TEGRA_RAM = re.compile(r"RAM\s+(\d+)/(\d+)MB")
_TEGRA_RAIL = re.compile(r"\b(VDD_[A-Z0-9_]+|POM_[A-Z0-9_]+|INA[0-9A-Z_]+)\s+(\d+(?:\.\d+)?)\s*mW")


def parse_tegrastats(line: str) -> dict[str, Any]:
    """Extract util, temp, RAM and per-rail power from one tegrastats line."""
    out: dict[str, Any] = {
        "util": None,
        "temp": None,
        "ram_used": None,
        "ram_total": None,
        "rails": {},
        "gpu_power": None,
    }
    match = _TEGRA_UTIL.search(line)
    if match:
        out["util"] = int(match.group(1))
    match = _TEGRA_TEMP.search(line) or re.search(r"\btj@([0-9.]+)C", line)
    if match:
        out["temp"] = round(float(match.group(1)), 1)
    match = _TEGRA_RAM.search(line)
    if match:
        out["ram_used"] = int(match.group(1)) * 1024 * 1024
        out["ram_total"] = int(match.group(2)) * 1024 * 1024
    rails = {name: round(float(mw) / 1000.0, 2) for name, mw in _TEGRA_RAIL.findall(line)}
    if rails:
        out["rails"] = rails
        gpu = rails.get("VDD_GPU") or rails.get("INA_GPU")
        if gpu is not None:
            out["gpu_power"] = gpu
    return out


class _TegraStats:
    """Reads `tegrastats --interval 1000` on a background thread; absent binary means no data."""

    def __init__(self, interval_ms: int = 1000) -> None:
        self.interval_ms = interval_ms
        self.command = os.environ.get("THOR_TEGRASTATS", "tegrastats")
        self.lock = threading.Lock()
        self.latest: dict[str, Any] | None = None
        self.util: deque[int] = deque(maxlen=HISTORY)
        self.temp: deque[float] = deque(maxlen=HISTORY)
        self.power: deque[float] = deque(maxlen=HISTORY)
        self.rails: dict[str, float] = {}
        self.started = False
        self.failed_at = 0.0
        self.proc: subprocess.Popen[str] | None = None

    def sample(self) -> dict[str, Any] | None:
        if not self.started and time.time() - self.failed_at > 60:
            self._start()
        with self.lock:
            return dict(self.latest) if self.latest else None

    def history(self) -> dict[str, list]:
        with self.lock:
            return {
                "util": list(self.util),
                "temp": list(self.temp),
                "power": list(self.power),
                "rails": dict(self.rails),
            }

    def _start(self) -> None:
        self.started = True
        try:
            self.proc = subprocess.Popen(
                shlex.split(self.command) + ["--interval", str(self.interval_ms)],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
            )
        except (OSError, ValueError):
            self.started = False
            self.failed_at = time.time()
            return
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()

    def _read(self, proc: subprocess.Popen[str]) -> None:
        stream = proc.stdout
        if stream is None:
            return
        for line in stream:
            parsed = parse_tegrastats(line)
            with self.lock:
                self.latest = parsed
                if parsed["util"] is not None:
                    self.util.append(int(parsed["util"]))
                if parsed["temp"] is not None:
                    self.temp.append(float(parsed["temp"]))
                if parsed.get("rails"):
                    self.rails = dict(parsed["rails"])
                if parsed.get("gpu_power") is not None:
                    self.power.append(float(parsed["gpu_power"]))
        self.started = False
        self.failed_at = time.time()


def _read_text(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def probe_hwmon_power() -> tuple[float | None, list[str]]:
    """Return (watts, sensor names) for a rail labelled as GPU, when the board exposes one."""
    root = Path(os.environ.get("THOR_HWMON", "/sys/class/hwmon"))
    names: list[str] = []
    if not root.is_dir():
        return None, names
    for sensor in sorted(root.glob("hwmon*")):
        name = _read_text(sensor / "name") or sensor.name
        names.append(name)
        for node in sorted(sensor.glob("power*_input")):
            label = _read_text(node.with_name(node.name.replace("_input", "_label"))) or name
            if "gpu" not in label.lower():
                continue
            try:
                return round(float(_read_text(node)) / 1_000_000.0, 2), names
            except ValueError:
                continue
    return None, names


class _PowerProbe:
    """Combines tegrastats rails with hwmon and keeps the reason when neither yields a value."""

    def __init__(self, tegra: "_TegraStats") -> None:
        self.tegra = tegra
        self.checked_at = 0.0
        self.hwmon: float | None = None
        self.sensors: list[str] = []
        self.reason = ""

    def sample(self) -> float | None:
        rails = self.tegra.history()["rails"]
        gpu = rails.get("VDD_GPU") or rails.get("INA_GPU")
        if gpu is not None:
            self.reason = ""
            return float(gpu)
        if time.time() - self.checked_at > 10:
            self.checked_at = time.time()
            self.hwmon, self.sensors = probe_hwmon_power()
        if self.hwmon is not None:
            self.reason = ""
            return self.hwmon
        seen = "、".join(self.sensors) if self.sensors else "无"
        self.reason = (
            "功耗不可用：tegrastats 未输出 VDD_GPU/POM_* 等电源字段，"
            f"hwmon 也没有 GPU 电源节点（现有传感器：{seen}）。"
            "这块车机板的 INA3221 类电流计未接入 SoC，读数只在 MCU 侧。"
        )
        return None


HISTORY = 120
LOGS = 400
REQUESTS = 50


def _read_meminfo() -> tuple[int, int, int]:
    total = used = cached = 0
    try:
        values: dict[str, int] = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, _, rest = line.partition(":")
            values[key] = int(rest.strip().split()[0]) * 1024
        total = values.get("MemTotal", 0)
        available = values.get("MemAvailable", 0)
        used = max(0, total - available)
        cached = values.get("Cached", 0)
    except OSError:
        pass
    return total, used, cached


class _CpuSampler:
    def __init__(self) -> None:
        self.prev_idle = 0
        self.prev_total = 0
        self.percent = 0.0

    def sample(self) -> float:
        try:
            parts = Path("/proc/stat").read_text().splitlines()[0].split()
            nums = [int(item) for item in parts[1:]]
        except (OSError, ValueError, IndexError):
            return self.percent
        idle = nums[3] + (nums[4] if len(nums) > 4 else 0)
        total = sum(nums)
        if self.prev_total:
            d_total = total - self.prev_total
            d_idle = idle - self.prev_idle
            if d_total > 0:
                self.percent = max(0.0, min(100.0, 100.0 * (d_total - d_idle) / d_total))
        self.prev_idle, self.prev_total = idle, total
        return self.percent


def _cpu_name() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.lower().startswith(("model name", "hardware", "processor")):
                name = line.split(":", 1)[-1].strip()
                if name:
                    return name
    except OSError:
        pass
    return "Tegra"


class TestMetrics:
    def __init__(self, upstream: str) -> None:
        self.upstream = upstream.rstrip("/")
        self.lock = asyncio.Lock()
        self.cpu = _CpuSampler()
        self.tegrastats = _TegraStats()
        self.power_probe = _PowerProbe(self.tegrastats)
        self.power_logged = ""
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(3.0, connect=2.0))
        self.since = time.time()
        self.instance = f"thor-{int(self.since)}"
        self.prev_ts = 0.0
        self.prev_tokens = 0.0
        self.prev_prompt = 0.0
        self.prev_cache = 0.0
        self.prev_decode_s = 0.0
        self.prev_prompt_s = 0.0
        self.live_tok_s = 0.0
        self.live_prefill = 0.0
        self.history_tok: deque[float | None] = deque(maxlen=HISTORY)
        self.history_prefill: deque[float] = deque(maxlen=HISTORY)
        self.slot_history: dict[int, deque[float | None]] = {}
        self.requests: deque[dict[str, Any]] = deque(maxlen=REQUESTS)
        self.logs: deque[dict[str, Any]] = deque(maxlen=LOGS)
        self.log_seq = 0
        self.slot_seen: dict[int, dict[str, Any]] = {}
        self.request_count = 0
        self.pricing = {
            "cost_input_per_million": 0.0,
            "cost_output_per_million": 0.0,
            "cost_cache_write_per_million": None,
            "cost_cache_hit_per_million": None,
        }
        self.props: dict[str, Any] = {}
        self.props_ts = 0.0
        self.totals_zero_at = self.since
        self.baseline: dict[str, float] | None = None
        self.zeroed = {
            "tokens": 0.0,
            "prompt": 0.0,
            "cache": 0.0,
            "decode_s": 0.0,
            "prompt_s": 0.0,
        }
        self.last_error = ""

    # ---------------------------------------------------------------- log ring
    def log(self, msg: str, lvl: str = "info", src: str = "srv") -> None:
        self.log_seq += 1
        self.logs.append({"id": self.log_seq, "t": time.time(), "src": src, "lvl": lvl, "msg": msg})

    def power_sample(self) -> float | None:
        if self.tegrastats.sample() is None:
            return None
        watts = self.power_probe.sample()
        reason = self.power_probe.reason
        if watts is None:
            if reason and reason != self.power_logged:
                self.power_logged = reason
                self.log(reason, "warn")
            return None
        if self.power_logged:
            self.power_logged = ""
            self.log(f"GPU 功耗已接入：{watts:.1f} W", "info")
        return watts

    def snapshot_logs(self, after: int, instance: str) -> dict[str, Any]:
        reset = bool(instance) and instance != self.instance
        effective = 0 if reset else after
        dropped = bool(effective and self.logs and self.logs[0]["id"] > effective + 1)
        lines = [item for item in self.logs if item["id"] > effective]
        return {
            "instance_id": self.instance,
            "reset": reset,
            "dropped": dropped,
            "next": self.logs[-1]["id"] if self.logs else effective,
            "lines": lines,
        }

    # ---------------------------------------------------------------- sampling
    async def _get(self, path: str) -> Any:
        response = await self.client.get(f"{self.upstream}{path}")
        if response.status_code != 200:
            raise httpx.HTTPStatusError("engine", request=response.request, response=response)
        return response

    @staticmethod
    def _counters(text: str) -> dict[str, float]:
        out: dict[str, float] = {}
        for line in text.splitlines():
            if not line or line.startswith("#"):
                continue
            name, _, value = line.partition(" ")
            try:
                out[name.strip()] = float(value.strip())
            except ValueError:
                continue
        return out

    async def sample(self) -> dict[str, Any]:
        async with self.lock:
            now = time.time()
            if now - self.prev_ts < 0.4:
                return self.props
            slots: list[dict[str, Any]] = []
            counters: dict[str, float] = {}
            try:
                slots = json.loads((await self._get("/slots")).content)
                counters = self._counters((await self._get("/metrics")).text)
                if now - self.props_ts > 5 or not self.props:
                    self.props = json.loads((await self._get("/props")).content)
                    self.props_ts = now
                self.last_error = ""
            except (httpx.HTTPError, ValueError):
                self.last_error = "engine unreachable"

            dt = max(0.2, now - self.prev_ts) if self.prev_ts else 0.0
            tokens = counters.get("llamacpp:tokens_predicted_total", 0.0)
            prompt = counters.get("llamacpp:prompt_tokens_total", 0.0)
            cache = counters.get("llamacpp:prompt_tokens_cached_total", 0.0)
            decode_s = counters.get("llamacpp:tokens_predicted_seconds_total", 0.0)
            prompt_s = counters.get("llamacpp:prompt_seconds_total", 0.0)

            if self.baseline is None and counters:
                self.baseline = {
                    "tokens": tokens,
                    "prompt": prompt,
                    "cache": cache,
                    "decode_s": decode_s,
                    "prompt_s": prompt_s,
                }
                self.zeroed = dict(self.baseline)
            if dt:
                self.live_tok_s = max(0.0, (tokens - self.prev_tokens) / dt)
                self.live_prefill = max(0.0, (prompt - self.prev_prompt) / dt)
            self.prev_ts = now
            self.prev_tokens, self.prev_prompt = tokens, prompt
            self.prev_cache, self.prev_decode_s, self.prev_prompt_s = cache, decode_s, prompt_s

            active = [slot for slot in slots if slot.get("is_processing")]
            self.history_tok.append(self.live_tok_s if active else None)
            self.history_prefill.append(self.live_prefill)
            for slot in slots:
                index = int(slot.get("id", 0))
                hist = self.slot_history.setdefault(index, deque(maxlen=HISTORY))
                hist.append(self.live_tok_s if slot.get("is_processing") else None)
                self._track(slot, now)

            if self.last_error and self.log_seq == 0:
                self.log("engine unreachable; waiting for /slots", "warn")
            self.raw = {
                "slots": slots,
                "counters": counters,
                "now": now,
            }
            return self.props

    def _track(self, slot: dict[str, Any], now: float) -> None:
        index = int(slot.get("id", 0))
        processing = bool(slot.get("is_processing"))
        next_token = slot.get("next_token") or [{}]
        decoded = int((next_token[0] if isinstance(next_token, list) else next_token).get("n_decoded") or 0)
        state = self.slot_seen.get(index)
        if processing and (state is None or not state["processing"]):
            self.slot_seen[index] = {
                "processing": True,
                "started": now,
                "decoded": decoded,
                "prompt": int(slot.get("n_prompt_tokens") or 0),
            }
            self.log(f"slot {index}: start, prompt {slot.get('n_prompt_tokens', 0)} tokens", "info", "req")
            return
        if processing and state is not None:
            state["decoded"] = max(state["decoded"], decoded)
            return
        if not processing and state is not None and state["processing"]:
            started = state["started"]
            duration = max(0.001, now - started)
            out_tokens = max(0, state["decoded"])
            self.request_count += 1
            record = {
                "id": self.log_seq + 1,
                "time": now,
                "api": "chat",
                "path": "/v1/chat/completions",
                "slot": index,
                "prompt_tokens": state["prompt"],
                "reused": 0,
                "output_tokens": out_tokens,
                "prompt_ms": 0.0,
                "decode_ms": duration * 1000.0,
                "duration_s": duration,
                "ttft_s": 0.0,
                "decode_tok_s": (out_tokens / duration) if out_tokens else 0.0,
            }
            self.requests.appendleft(record)
            self.log(
                f"slot {index}: done, {out_tokens} tokens in {duration:.1f}s"
                f" ({record['decode_tok_s']:.1f} tok/s)",
                "info",
                "req",
            )
            state["processing"] = False

    # ---------------------------------------------------------------- payloads
    def _generation(self) -> dict[str, Any]:
        settings = self.props.get("default_generation_settings") or {}
        return settings if isinstance(settings, dict) else {}

    def _totals(self) -> dict[str, Any]:
        raw = getattr(self, "raw", {})
        counters = raw.get("counters", {})
        tokens = max(0.0, counters.get("llamacpp:tokens_predicted_total", 0.0) - self.zeroed["tokens"])
        fresh_prompt = max(0.0, counters.get("llamacpp:prompt_tokens_total", 0.0) - self.zeroed["prompt"])
        cache = max(0.0, counters.get("llamacpp:prompt_tokens_cached_total", 0.0) - self.zeroed["cache"])
        # llama.cpp counts prompt_tokens_total as non-cached only; the pico schema
        # treats `prompt` as every prompt token with `reused` as the cached subset.
        prompt = fresh_prompt + cache
        decode_s = max(0.0, counters.get("llamacpp:tokens_predicted_seconds_total", 0.0) - self.zeroed["decode_s"])
        prompt_s = max(0.0, counters.get("llamacpp:prompt_seconds_total", 0.0) - self.zeroed["prompt_s"])
        price_in = float(self.pricing.get("cost_input_per_million") or 0.0)
        price_out = float(self.pricing.get("cost_output_per_million") or 0.0)
        price_cw = self.pricing.get("cost_cache_write_per_million")
        price_ch = self.pricing.get("cost_cache_hit_per_million")
        held = min(cache, prompt)
        cost = (
            (prompt - held) * (float(price_cw) if price_cw is not None else price_in)
            + held * (float(price_ch) if price_ch is not None else price_in)
            + tokens * price_out
        ) / 1e6
        return {
            "since": self.totals_zero_at,
            "requests": self.request_count,
            "written": int(tokens),
            "prompt": int(prompt),
            "reused": int(cache),
            "prompt_ms": prompt_s * 1000.0,
            "decode_ms": decode_s * 1000.0,
            "cost_usd": cost,
            "cost_input_per_million": price_in,
            "cost_output_per_million": price_out,
            "cost_cache_write_per_million": price_cw,
            "cost_cache_hit_per_million": price_ch,
        }

    async def state(self) -> dict[str, Any]:
        await self.sample()
        raw = getattr(self, "raw", {"slots": [], "counters": {}, "now": time.time()})
        slots = raw["slots"]
        generation = self._generation()
        params = generation.get("params") if isinstance(generation.get("params"), dict) else {}
        max_context = int(generation.get("n_ctx") or generation.get("n_ctx_per_seq") or 0)
        total_slots = max(1, len(slots))
        active = sum(1 for slot in slots if slot.get("is_processing"))
        live_state = "generating" if active else "idle"

        engine = {
            "model": Path(str(self.props.get("model_path", ""))).name or "llama.cpp",
            "version": str(self.props.get("build_info", "")),
            "commit": "",
            "expert_slots": 0,
            "expert_total": 0,
            "max_context": max_context,
            "max_slots": total_slots,
            "kv_dtype": "",
            "dense_dtype": "",
            "dflash2": False,
            "vision": False,
            "lora": False,
        }
        live = {
            "state": live_state,
            "phase": "",
            "tok_s": self.live_tok_s,
            "prefill_tok_s_mean": self.live_prefill,
            "queued": 0,
            "queue": [],
            "slots": {"active": active, "total": total_slots},
        }
        slot_payload = []
        for slot in slots:
            index = int(slot.get("id", 0))
            next_token = slot.get("next_token") or [{}]
            decoded = int((next_token[0] if isinstance(next_token, list) else next_token).get("n_decoded") or 0)
            prompt_tokens = int(slot.get("n_prompt_tokens") or 0)
            seen = self.slot_seen.get(index) or {}
            processing = bool(slot.get("is_processing"))
            slot_payload.append(
                {
                    "id": index,
                    "is_processing": processing,
                    "state": "decoding" if processing and decoded else ("prefill" if processing else "idle"),
                    "api": "chat" if processing else "",
                    "prompt_tokens": prompt_tokens,
                    "prefill_done": int(slot.get("n_prompt_tokens_processed") or 0),
                    "generated": decoded,
                    "max_tokens": int(params.get("n_predict") or params.get("max_tokens") or 0),
                    "ttft_s": 0.0,
                    "draft_len": 0.0,
                    "drafts_offered": 0,
                    "drafts_accepted": 0,
                    "context": {
                        "n": int(slot.get("n_ctx") or max_context),
                        "used": decoded + prompt_tokens,
                        "cached": int(slot.get("n_prompt_tokens_cache") or 0),
                        "read": int(slot.get("n_prompt_tokens_processed") or 0),
                        "other": 0,
                    },
                    "started_at": seen.get("started"),
                }
            )

        best: dict[str, Any] = {}
        if self.requests:
            peak = max(self.requests, key=lambda item: item["decode_tok_s"])
            if peak["decode_tok_s"]:
                best["decode"] = {
                    "tok_s": peak["decode_tok_s"],
                    "id": peak["id"],
                    "output_tokens": peak["output_tokens"],
                    "time": peak["time"],
                }

        ram_total, ram_used, ram_cached = _read_meminfo()
        cpu_pct = self.cpu.sample()
        tegra = self.tegrastats.sample() or {}
        if tegra.get("ram_total"):
            ram_total = tegra["ram_total"]
            ram_used = tegra.get("ram_used") or ram_used
        hardware = {
            "gpus": [
                {
                    "index": 0,
                    "util": int(tegra.get("util") or 0),
                    "power": self.power_sample(),
                    "power_limit": None,
                    "temp": tegra.get("temp"),
                    "mem_used": ram_used,
                    "mem_total": ram_total,
                    "vram_parts": {"experts": 0, "kv": 0, "other": ram_used},
                    "sm_clock": None,
                    "expert_slots": 0,
                    "throttle": "",
                }
            ],
            "cpu": cpu_pct,
            "ram_total": ram_total,
            "ram_used": ram_used,
            "ram_parts": {"experts": 0, "other": ram_used, "page_cache": ram_cached},
            "disk_read_mb": 0,
            "disk_hist": [],
        }
        hardware_static = {
            "gpus": [{"index": 0, "name": "NVIDIA Thor"}],
            "cpu_name": _cpu_name(),
            "driver": "",
            "cuda": "",
        }
        slot_tok = []
        for index in sorted(self.slot_history):
            slot_tok.append(list(self.slot_history[index]))
        history = {
            "tok_s": list(self.history_tok),
            "prefill_tok_s_mean": list(self.history_prefill),
            "slot_tok_s": slot_tok,
            "gpus": [
                {
                    "index": 0,
                    "util": self.tegrastats.history()["util"],
                    "power": self.tegrastats.history()["power"],
                    "temp": self.tegrastats.history()["temp"],
                }
            ],
        }
        return {
            "models": [],
            "engine": engine,
            "live": live,
            "slots": slot_payload,
            "requests": list(self.requests),
            "best": best,
            "totals": self._totals(),
            "hardware": hardware,
            "hardware_static": hardware_static,
            "history": history,
        }

    def set_pricing(self, body: dict[str, Any]) -> None:
        for key in ("cost_input_per_million", "cost_output_per_million"):
            if key in body:
                try:
                    self.pricing[key] = float(body[key])
                except (TypeError, ValueError):
                    self.pricing[key] = 0.0
        for key in ("cost_cache_write_per_million", "cost_cache_hit_per_million"):
            if key in body:
                value = body[key]
                self.pricing[key] = None if value is None else float(value)

    def reset_totals(self) -> None:
        counters = getattr(self, "raw", {}).get("counters", {})
        self.zeroed = {
            "tokens": counters.get("llamacpp:tokens_predicted_total", 0.0),
            "prompt": counters.get("llamacpp:prompt_tokens_total", 0.0),
            "cache": counters.get("llamacpp:prompt_tokens_cached_total", 0.0),
            "decode_s": counters.get("llamacpp:tokens_predicted_seconds_total", 0.0),
            "prompt_s": counters.get("llamacpp:prompt_seconds_total", 0.0),
        }
        self.request_count = 0
        self.totals_zero_at = time.time()
        self.log("totals reset by operator", "info")

    # ------------------------------------------------------------ benchmark
    async def bench(self, payload: dict[str, Any]):
        """Run decode or prefill sweeps against the engine and emit pico SSE frames."""
        mode = str(payload.get("mode") or "decode")
        if mode == "prefill":
            sizes = [int(item) for item in (payload.get("sizes") or []) if int(item) > 0][:6]
            total = max(1, len(sizes))
            for index, size in enumerate(sizes):
                yield ("status", {"phase": "running", "label": f"{size}", "index": index, "total": total,
                                   "progressPct": int(100 * index / total)})
                result = await self._prefill_wave(size)
                result["progressPct"] = int(100 * (index + 1) / total)
                yield ("result", result)
            yield ("done", {"status": "completed"})
            return

        levels = [int(item) for item in (payload.get("concurrency") or [1]) if int(item) > 0][:6]
        max_tokens = max(16, min(2048, int(payload.get("max_tokens") or 128)))
        temperature = float(payload.get("temperature") or 0.0)
        prompt = _bench_prompt(str(payload.get("prompt_type") or "code"))
        total = max(1, len(levels))
        for index, level in enumerate(levels):
            yield ("status", {"phase": "running", "label": f"×{level}", "index": index, "total": total,
                               "progressPct": int(100 * index / total)})
            result = await self._decode_wave(
                level, prompt, max_tokens, temperature, bool(payload.get("thinking"))
            )
            result["progressPct"] = int(100 * (index + 1) / total)
            yield ("result", result)
        yield ("done", {"status": "completed"})

    async def _stream_once(
        self,
        client: httpx.AsyncClient,
        prompt: str,
        max_tokens: int,
        temperature: float,
        thinking: bool = False,
    ) -> dict[str, Any]:
        body = {
            "model": os.environ.get("THOR_MODEL_ALIAS", "llama"),
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": True,
            "chat_template_kwargs": {"enable_thinking": thinking},
        }
        start = time.perf_counter()
        first = 0.0
        chunks = 0
        timings: dict[str, Any] = {}
        async with client.stream("POST", f"{self.upstream}/v1/chat/completions", json=body) as response:
            if response.status_code != 200:
                raw = (await response.aread()).decode("utf-8", "replace")[:200]
                raise RuntimeError(raw or f"engine HTTP {response.status_code}")
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                blob = line[5:].strip()
                if blob == "[DONE]":
                    break
                try:
                    obj = json.loads(blob)
                except json.JSONDecodeError:
                    continue
                if isinstance(obj.get("timings"), dict):
                    timings = obj["timings"]
                choices = obj.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                if delta.get("content") or delta.get("reasoning_content"):
                    if not first:
                        first = time.perf_counter()
                    if delta.get("content"):
                        chunks += 1
        end = time.perf_counter()
        predicted = int(timings.get("predicted_n") or chunks or 0)
        decode_ms = float(timings.get("predicted_ms") or 0.0)
        if decode_ms <= 0 and first:
            decode_ms = (end - first) * 1000.0
        return {
            "tokens": predicted,
            "decode_s": decode_ms / 1000.0,
            "ttft_ms": (first - start) * 1000.0 if first else 0.0,
            "prompt_tokens": int(timings.get("prompt_n") or 0),
            "prompt_ms": float(timings.get("prompt_ms") or 0.0),
        }

    async def _decode_wave(
        self, level: int, prompt: str, max_tokens: int, temperature: float, thinking: bool = False
    ) -> dict[str, Any]:
        timeout = httpx.Timeout(connect=5.0, read=600.0, write=60.0, pool=5.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            started = time.perf_counter()
            results = await asyncio.gather(
                *(
                    self._stream_once(client, prompt, max_tokens, temperature, thinking)
                    for _ in range(level)
                ),
                return_exceptions=True,
            )
            wall = max(0.001, time.perf_counter() - started)
        ok = [item for item in results if isinstance(item, dict)]
        failed = len(results) - len(ok)
        payload: dict[str, Any] = {
            "concurrency": level,
            "streamsOk": len(ok),
            "streamsFailed": failed,
            "aggregateDecodeTps": (sum(item["tokens"] for item in ok) / wall) if ok else 0.0,
            "meanDecodeTps": (
                sum(item["tokens"] / item["decode_s"] for item in ok if item["decode_s"] > 0) / len(ok)
                if ok else 0.0
            ),
            "meanTtftMs": (sum(item["ttft_ms"] for item in ok) / len(ok)) if ok else 0.0,
            "contextTokens": 0,
        }
        if failed:
            payload["error"] = str(next(item for item in results if isinstance(item, Exception)))
        return payload

    async def _prefill_wave(self, size: int) -> dict[str, Any]:
        prompt = _prefill_prompt(size)
        timeout = httpx.Timeout(connect=5.0, read=900.0, write=120.0, pool=5.0)
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                item = await self._stream_once(client, prompt, 8, 0.0)
        except Exception as exc:  # noqa: BLE001 - surfaced to the page
            return {"error": str(exc), "prefillTps": 0.0, "ttftMs": 0.0, "promptTokens": 0}
        prompt_tokens = item["prompt_tokens"]
        prompt_ms = item["prompt_ms"]
        rate = (prompt_tokens / (prompt_ms / 1000.0)) if prompt_ms > 0 and prompt_tokens else 0.0
        return {
            "contextTokens": size,
            "promptTokens": prompt_tokens,
            "prefillTps": rate,
            "ttftMs": item["ttft_ms"],
        }


def _bench_prompt(kind: str) -> str:
    if kind == "prose":
        return "写一段关于海边小镇清晨的散文，两百字左右。"
    if kind == "json":
        return "输出一个 JSON 数组，包含 20 个对象，每个对象有 id、name、score 三个字段。"
    if kind == "structured":
        return "从 1 数到 400，用逗号分隔，只输出数字。"
    return "用 Python 实现二分查找，并给出三个测试用例。"


def _prefill_prompt(size: int) -> str:
    line = "The quick brown fox jumps over the lazy dog. "
    target = max(64, size * 4)
    return (line * (target // len(line) + 1))[:target]

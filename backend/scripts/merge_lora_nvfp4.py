#!/usr/bin/env python3
"""Offline LoRA merge + verification CLI for the pico-thor-qwen4 NVFP4 model.

Merges a pilot LoRA adapter (BF16 `lora_A`/`lora_B` pairs) into the BF16 dense
target tensors of a base safetensors model, writing the merged targets into a
new override shard named `aaa-*.safetensors`.  The new shard sorts before the
original `model-00001...` shards, so the upstream pico loader's first-wins
(sorted shard names, `tensors_.emplace`) resolution picks the merged weights
without touching the base directory.

Formula (per target, FP32 accumulate, BF16 round-to-nearest-even):
    W' = W + (alpha / rank) * (lora_B @ lora_A)

Only Python + numpy are required; no safetensors package is used.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import struct
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

try:
    import numpy as np
except ImportError:  # pragma: no cover - exercised only on hosts without numpy
    np = None  # type: ignore[assignment]

INDEX_NAME = "model.safetensors.index.json"
DEFAULT_SHARD_NAME = "aaa-fable-lora-merged-dense.safetensors"
DEFAULT_MANIFEST_NAME = "fable_lora_manifest.json"
EXPECTED_ADAPTER_FORMAT = "pilot_lora_v1"
FORMULA_VERSION = "lora_merge_v1"
FORMULA_TEXT = (
    "W' = W + (alpha / rank) * (B @ A); float32 compute, "
    "BF16 round-to-nearest-even"
)
ALIGN_BYTES = 64
_LAYER_KEY_RE = re.compile(r"^model\.layers\.(\d+)\.(.+)\.(lora_A|lora_B)$")


class MergeError(RuntimeError):
    """User-facing merge/verify failure."""


def _np():
    if np is None:
        raise MergeError(
            "numpy is required but not importable. Install it (pip install numpy) "
            "or set PYTHONPATH to a temporary numpy deployment, e.g. "
            "PYTHONPATH=/zeekr_data/temp/numpy_aarch64 python3 merge_lora_nvfp4.py ..."
        )
    return np


# ---------------------------------------------------------------------------
# BF16 helpers (numpy has no native bfloat16 dtype)
# ---------------------------------------------------------------------------

def bf16_to_f32(bits):
    arr = _np().asarray(bits, dtype="<u2")
    return (arr.astype("u4") << 16).view("f4")


def f32_to_bf16(values):
    arr = _np().ascontiguousarray(values, dtype="<f4")
    u = arr.view("u4")
    lsb = (u >> 16) & _np().uint32(1)
    rounded = u + _np().uint32(0x7FFF) + lsb
    return (rounded >> 16).astype("<u2")


# ---------------------------------------------------------------------------
# Minimal safetensors reader/writer
# ---------------------------------------------------------------------------

def read_header(path: Path):
    """Return (header_dict, data_base, file_size) for a safetensors file."""
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise MergeError(f"cannot stat safetensors file {path}: {exc}") from exc
    if size < 8:
        raise MergeError(f"invalid safetensors file (too small): {path}")
    with open(path, "rb") as fh:
        hdr_len = struct.unpack("<Q", fh.read(8))[0]
        if hdr_len == 0 or hdr_len > (128 << 20) or 8 + hdr_len > size:
            raise MergeError(f"invalid safetensors header length in {path}")
        raw = fh.read(hdr_len)
    try:
        header = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MergeError(f"malformed safetensors header JSON in {path}: {exc}") from exc
    if not isinstance(header, dict):
        raise MergeError(f"malformed safetensors header in {path}: not an object")
    return header, 8 + hdr_len, size


def parse_tensors(header, data_base: int, file_size: int, path: Path):
    """Validate and return the tensor entries of a parsed header."""
    tensors = {}
    data_len = file_size - data_base
    for name, ent in header.items():
        if name == "__metadata__":
            continue
        if not isinstance(ent, dict):
            raise MergeError(f"malformed tensor entry {name!r} in {path}")
        dtype = ent.get("dtype")
        shape = ent.get("shape")
        offsets = ent.get("data_offsets")
        if not isinstance(dtype, str):
            raise MergeError(f"missing dtype for tensor {name!r} in {path}")
        if not isinstance(shape, list) or any(
            not isinstance(d, int) or isinstance(d, bool) or d < 0 for d in shape
        ):
            raise MergeError(f"invalid shape for tensor {name!r} in {path}")
        if (
            not isinstance(offsets, list)
            or len(offsets) != 2
            or any(not isinstance(o, int) or isinstance(o, bool) for o in offsets)
        ):
            raise MergeError(f"invalid data_offsets for tensor {name!r} in {path}")
        off0, off1 = offsets
        if off0 < 0 or off1 < off0 or off1 > data_len:
            raise MergeError(
                f"data_offsets out of range for tensor {name!r} in {path}: "
                f"{offsets} (data size {data_len})"
            )
        tensors[name] = {
            "dtype": dtype,
            "shape": list(shape),
            "data_offsets": [off0, off1],
        }
    return tensors


def bf16_nbytes(shape) -> int:
    return math.prod(shape) * 2


def read_bytes_at(path: Path, offset: int, length: int) -> bytes:
    with open(path, "rb") as fh:
        fh.seek(offset)
        data = fh.read(length)
    if len(data) != length:
        raise MergeError(
            f"short read from {path} at offset {offset}: wanted {length}, got {len(data)}"
        )
    return data


def read_bf16_bits(path: Path, data_base: int, ent) -> "np.ndarray":
    nbytes = ent["data_offsets"][1] - ent["data_offsets"][0]
    expected = bf16_nbytes(ent["shape"])
    if nbytes != expected:
        raise MergeError(
            f"tensor byte size mismatch in {path}: offsets say {nbytes}, shape {ent['shape']} needs {expected}"
        )
    raw = read_bytes_at(
        path, data_base + ent["data_offsets"][0], nbytes
    )
    return _np().frombuffer(raw, dtype="<u2").reshape(ent["shape"]).copy()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# Input loading / validation
# ---------------------------------------------------------------------------

@dataclass
class AdapterInfo:
    path: Path
    data_base: int
    file_size: int
    metadata: dict
    rank: int
    alpha: float
    scale: float
    sha256: str
    tensors: dict = field(default_factory=dict)
    # base_key -> {"a": (name, entry), "b": (name, entry), "shape": [out, in]}
    pairs: dict = field(default_factory=dict)


@dataclass
class BaseInfo:
    base_dir: Path
    index: dict
    index_sha256: str
    weight_map: dict
    headers: dict  # shard name -> parsed tensors dict
    data_bases: dict
    file_sizes: dict
    total_size: int


def load_adapter(adapter_path: Path) -> AdapterInfo:
    if not adapter_path.is_file():
        raise MergeError(f"adapter file not found: {adapter_path}")
    header, data_base, file_size = read_header(adapter_path)
    tensors = parse_tensors(header, data_base, file_size, adapter_path)
    metadata = header.get("__metadata__") or {}
    if not isinstance(metadata, dict):
        raise MergeError(f"adapter __metadata__ must be an object: {adapter_path}")
    fmt = metadata.get("format")
    if fmt != EXPECTED_ADAPTER_FORMAT:
        raise MergeError(
            f"unsupported adapter format: {fmt!r} (expected {EXPECTED_ADAPTER_FORMAT!r})"
        )
    try:
        rank = int(str(metadata["rank"]))
    except (KeyError, ValueError) as exc:
        raise MergeError(f"adapter metadata missing/invalid rank: {metadata.get('rank')!r}") from exc
    try:
        alpha = float(str(metadata["alpha"]))
    except (KeyError, ValueError) as exc:
        raise MergeError(f"adapter metadata missing/invalid alpha: {metadata.get('alpha')!r}") from exc
    if rank <= 0:
        raise MergeError(f"adapter rank must be positive, got {rank}")
    if not math.isfinite(alpha):
        raise MergeError(f"adapter alpha must be finite, got {alpha}")
    scale = alpha / rank

    modules: dict[str, dict[str, tuple[str, dict]]] = {}
    for name in sorted(tensors):
        ent = tensors[name]
        if ent["dtype"] != "BF16":
            raise MergeError(
                f"adapter tensor {name} has dtype {ent['dtype']}, expected BF16"
            )
        if len(ent["shape"]) != 2:
            raise MergeError(
                f"adapter tensor {name} must be 2-D, got shape {ent['shape']}"
            )
        nbytes = ent["data_offsets"][1] - ent["data_offsets"][0]
        expected = bf16_nbytes(ent["shape"])
        if nbytes != expected:
            raise MergeError(
                f"adapter tensor {name} byte size {nbytes} != expected {expected}"
            )
        match = _LAYER_KEY_RE.match(name)
        if not match:
            raise MergeError(f"unrecognized adapter tensor key: {name}")
        layer, module, which = match.groups()
        base_key = f"model.language_model.layers.{layer}.{module}.weight"
        slot = modules.setdefault(base_key, {})
        slot[which] = (name, ent)

    pairs = {}
    for base_key in sorted(modules):
        slot = modules[base_key]
        if "lora_A" not in slot or "lora_B" not in slot:
            missing = "lora_B" if "lora_A" in slot else "lora_A"
            raise MergeError(f"adapter tensor pair incomplete for {base_key}: missing {missing}")
        a_name, a_ent = slot["lora_A"]
        b_name, b_ent = slot["lora_B"]
        a_shape = a_ent["shape"]
        b_shape = b_ent["shape"]
        if a_shape[0] != rank:
            raise MergeError(
                f"adapter {a_name} shape {a_shape} does not match rank {rank}"
            )
        if b_shape[1] != rank:
            raise MergeError(
                f"adapter {b_name} shape {b_shape} does not match rank {rank}"
            )
        pairs[base_key] = {
            "a": (a_name, a_ent),
            "b": (b_name, b_ent),
            "shape": [b_shape[0], a_shape[1]],
        }
    if not pairs:
        raise MergeError(f"adapter contains no LoRA pairs: {adapter_path}")
    return AdapterInfo(
        path=adapter_path,
        data_base=data_base,
        file_size=file_size,
        metadata=metadata,
        rank=rank,
        alpha=alpha,
        scale=scale,
        sha256=sha256_file(adapter_path),
        tensors=tensors,
        pairs=pairs,
    )


def load_base(base_dir: Path) -> BaseInfo:
    if not base_dir.is_dir():
        raise MergeError(f"base directory not found: {base_dir}")
    index_path = base_dir / INDEX_NAME
    if not index_path.is_file():
        raise MergeError(f"base index not found: {index_path}")
    try:
        index = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MergeError(f"cannot parse base index {index_path}: {exc}") from exc
    if not isinstance(index, dict) or not isinstance(index.get("weight_map"), dict):
        raise MergeError(f"base index has no weight_map: {index_path}")
    weight_map = index["weight_map"]
    if any(not isinstance(k, str) or not isinstance(v, str) for k, v in weight_map.items()):
        raise MergeError(f"base index weight_map must map strings to strings: {index_path}")

    headers = {}
    data_bases = {}
    file_sizes = {}
    for shard in sorted(set(weight_map.values())):
        if Path(shard).name != shard or shard in ("", ".", ".."):
            raise MergeError(f"invalid shard filename in base weight_map: {shard!r}")
        shard_path = base_dir / shard
        if not shard_path.is_file():
            raise MergeError(f"base shard referenced by index is missing: {shard_path}")
        header, data_base, file_size = read_header(shard_path)
        headers[shard] = parse_tensors(header, data_base, file_size, shard_path)
        data_bases[shard] = data_base
        file_sizes[shard] = file_size

    for name, shard in weight_map.items():
        if name not in headers[shard]:
            raise MergeError(
                f"base index maps {name!r} to {shard}, but shard header lacks it"
            )

    metadata = index.get("metadata") if isinstance(index.get("metadata"), dict) else {}
    declared_total = metadata.get("total_size")
    if isinstance(declared_total, int) and not isinstance(declared_total, bool) and declared_total >= 0:
        total_size = declared_total
    else:
        total_size = 0
        for name, shard in weight_map.items():
            ent = headers[shard][name]
            if ent["dtype"] != "BF16":
                raise MergeError(
                    f"cannot infer total_size for non-BF16 tensor {name} ({ent['dtype']})"
                )
            total_size += bf16_nbytes(ent["shape"])

    return BaseInfo(
        base_dir=base_dir,
        index=index,
        index_sha256=sha256_file(index_path),
        weight_map=dict(weight_map),
        headers=headers,
        data_bases=data_bases,
        file_sizes=file_sizes,
        total_size=total_size,
    )


@dataclass
class Target:
    base_key: str
    base_shard: str
    shape: list
    nbytes: int
    a_name: str
    a_entry: dict
    b_name: str
    b_entry: dict


def resolve_targets(base: BaseInfo, adapter: AdapterInfo) -> dict:
    targets = {}
    for base_key, pair in adapter.pairs.items():
        shard = base.weight_map.get(base_key)
        if shard is None:
            raise MergeError(f"base model is missing LoRA target tensor: {base_key}")
        ent = base.headers[shard].get(base_key)
        if ent is None:
            raise MergeError(f"base shard {shard} lacks LoRA target tensor: {base_key}")
        if ent["dtype"] != "BF16":
            raise MergeError(
                f"base target {base_key} has dtype {ent['dtype']}, expected BF16"
            )
        expected_shape = pair["shape"]
        if ent["shape"] != expected_shape:
            raise MergeError(
                f"shape mismatch for {base_key}: base has {ent['shape']}, "
                f"adapter B@A produces {expected_shape}"
            )
        nbytes = bf16_nbytes(ent["shape"])
        actual = ent["data_offsets"][1] - ent["data_offsets"][0]
        if actual != nbytes:
            raise MergeError(
                f"base target {base_key} byte size {actual} != expected {nbytes}"
            )
        targets[base_key] = Target(
            base_key=base_key,
            base_shard=shard,
            shape=list(ent["shape"]),
            nbytes=nbytes,
            a_name=pair["a"][0],
            a_entry=pair["a"][1],
            b_name=pair["b"][0],
            b_entry=pair["b"][1],
        )
    return targets


def _merged_total_size(base: BaseInfo, targets: dict) -> int:
    # Merged targets keep the same BF16 shape, so the new shard's logical data
    # size equals the original target bytes replaced in the base shards.
    old_bytes = sum(t.nbytes for t in targets.values())
    new_shard_logical_bytes = old_bytes
    total = base.total_size - old_bytes + new_shard_logical_bytes
    if total < 0:
        raise MergeError(
            f"base metadata.total_size ({base.total_size}) smaller than target bytes ({old_bytes})"
        )
    return total


# ---------------------------------------------------------------------------
# Merge implementation
# ---------------------------------------------------------------------------

def _validate_output_names(shard_name: str, manifest_name: str) -> None:
    for label, name in (("shard name", shard_name), ("manifest name", manifest_name)):
        if not isinstance(name, str) or not name or name in (".", ".."):
            raise MergeError(f"invalid {label}: {name!r}")
        if "/" in name or "\\" in name or Path(name).name != name:
            raise MergeError(f"{label} must be a plain filename: {name!r}")
        if "\x00" in name:
            raise MergeError(f"{label} contains NUL: {name!r}")
    if not shard_name.endswith(".safetensors"):
        raise MergeError(f"shard name must end with .safetensors: {shard_name!r}")
    if shard_name == INDEX_NAME:
        raise MergeError(f"shard name must not be {INDEX_NAME}")
    if manifest_name in (INDEX_NAME, shard_name):
        raise MergeError(f"manifest name must differ from index/shard names: {manifest_name!r}")


def _build_new_shard_header(targets: dict, shard_name: str):
    entries = {}
    offset = 0
    logical = 0
    for base_key in sorted(targets):
        target = targets[base_key]
        offset = ((offset + ALIGN_BYTES - 1) // ALIGN_BYTES) * ALIGN_BYTES
        end = offset + target.nbytes
        entries[base_key] = {
            "dtype": "BF16",
            "shape": list(target.shape),
            "data_offsets": [offset, end],
        }
        offset = end
        logical += target.nbytes
    header_obj = {
        "__metadata__": {
            "format": "pt",
            "merge_tool": "merge_lora_nvfp4",
            "merge_version": FORMULA_VERSION,
            "shard": shard_name,
        },
        **entries,
    }
    raw = json.dumps(header_obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    pad = (-(8 + len(raw))) % ALIGN_BYTES
    raw += b" " * pad
    if (8 + len(raw)) % ALIGN_BYTES != 0:  # pragma: no cover - defensive
        raise MergeError("internal error: header data alignment failed")
    return raw, entries, logical, 8 + len(raw)


def _compute_merged_bits(base: BaseInfo, adapter: AdapterInfo, target: Target, scale: float):
    np_mod = _np()
    w_bits = read_bf16_bits(
        base.base_dir / target.base_shard,
        base.data_bases[target.base_shard],
        base.headers[target.base_shard][target.base_key],
    )
    a_bits = read_bf16_bits(adapter.path, adapter.data_base, target.a_entry)
    b_bits = read_bf16_bits(adapter.path, adapter.data_base, target.b_entry)
    w = bf16_to_f32(w_bits)
    a = bf16_to_f32(a_bits)
    b = bf16_to_f32(b_bits)
    delta = b @ a
    merged = w + np_mod.float32(scale) * delta
    return f32_to_bf16(merged)


def _link_or_copy(src: Path, dst: Path, force: bool, created: list) -> None:
    if dst.exists() or dst.is_symlink():
        try:
            if dst.is_file() and src.is_file() and os.path.samefile(src, dst):
                return
        except OSError:
            pass
        if not force:
            raise MergeError(f"output already exists: {dst}")
        if dst.is_dir() and not dst.is_symlink():
            raise MergeError(f"refusing to replace directory with file: {dst}")
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)
    created.append(dst)


def _write_json_atomic(path: Path, payload: dict, created: list) -> None:
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    created.append(tmp)
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    if tmp in created:
        created.remove(tmp)
    created.append(path)


def _copy_tree_or_link(base_dir: Path, out_dir: Path, skip_names: set, force: bool, created: list):
    for entry in sorted(base_dir.iterdir(), key=lambda p: p.name):
        if entry.name in skip_names:
            continue
        dst = out_dir / entry.name
        if entry.is_dir() and not entry.is_symlink():
            if dst.exists():
                if not force:
                    raise MergeError(f"output already exists: {dst}")
                continue
            shutil.copytree(entry, dst)
            created.append(dst)
        else:
            _link_or_copy(entry, dst, force, created)


def merge(
    base_dir: Path,
    adapter_path: Path,
    out_dir: Path,
    shard_name: str = DEFAULT_SHARD_NAME,
    manifest_name: str = DEFAULT_MANIFEST_NAME,
    force: bool = False,
) -> dict:
    _np()
    _validate_output_names(shard_name, manifest_name)
    if base_dir.resolve() == out_dir.resolve():
        raise MergeError("--out-dir must differ from --base-dir")

    if out_dir.exists():
        if not out_dir.is_dir():
            raise MergeError(f"out-dir exists and is not a directory: {out_dir}")
        if any(out_dir.iterdir()) and not force:
            raise MergeError(
                f"out-dir is not empty: {out_dir} (use --force to overwrite)"
            )

    base = load_base(base_dir)
    if shard_name in base.weight_map.values() or (base_dir / shard_name).exists():
        raise MergeError(
            f"shard name collides with an existing base shard: {shard_name}"
        )
    if manifest_name in {p.name for p in base_dir.iterdir()}:
        raise MergeError(
            f"manifest name collides with an existing base file: {manifest_name}"
        )
    adapter = load_adapter(adapter_path)
    targets = resolve_targets(base, adapter)
    merged_total = _merged_total_size(base, targets)

    created: list[Path] = []
    out_existed = out_dir.exists()
    out_dir_created = False
    if not out_existed:
        out_dir.mkdir(parents=True, exist_ok=True)
        out_dir_created = True

    shard_tmp = out_dir / f".{shard_name}.tmp-{os.getpid()}"
    try:
        # 1. Build header and stream merged tensors into a temporary shard.
        header_bytes, entries, new_logical_bytes, data_base = _build_new_shard_header(
            targets, shard_name
        )
        created.append(shard_tmp)
        with open(shard_tmp, "wb") as out_fh:
            out_fh.write(struct.pack("<Q", len(header_bytes)))
            out_fh.write(header_bytes)
            for base_key in sorted(targets):
                off0, off1 = entries[base_key]["data_offsets"]
                out_fh.seek(data_base + off0)
                bits = _compute_merged_bits(base, adapter, targets[base_key], adapter.scale)
                raw = _np().ascontiguousarray(bits, dtype="<u2").tobytes()
                if len(raw) != off1 - off0:
                    raise MergeError(f"internal size mismatch writing {base_key}")
                out_fh.write(raw)
            out_fh.truncate(data_base + max(
                (e["data_offsets"][1] for e in entries.values()), default=0
            ))

        # 2. Link/copy the original shards and small non-index files.
        _copy_tree_or_link(
            base_dir, out_dir, {INDEX_NAME, shard_name, manifest_name}, force, created
        )

        # 3. Build new index and manifest.
        new_index = json.loads(json.dumps(base.index))
        new_weight_map = dict(base.weight_map)
        for base_key in targets:
            new_weight_map[base_key] = shard_name
        new_index["weight_map"] = new_weight_map
        metadata = dict(new_index.get("metadata") or {}) if isinstance(new_index.get("metadata"), dict) else {}
        metadata["total_size"] = merged_total
        new_index["metadata"] = metadata

        merged_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        manifest = {
            "formula_version": FORMULA_VERSION,
            "formula": FORMULA_TEXT,
            "merged_at": merged_at,
            "base_dir": str(base_dir),
            "base_index": INDEX_NAME,
            "base_index_sha256": base.index_sha256,
            "adapter": str(adapter_path),
            "adapter_sha256": adapter.sha256,
            "adapter_format": adapter.metadata.get("format"),
            "rank": adapter.rank,
            "alpha": adapter.alpha,
            "scale": adapter.scale,
            "shard_name": shard_name,
            "manifest_name": manifest_name,
            "target_count": len(targets),
            "base_total_size": base.total_size,
            "target_original_bytes": sum(t.nbytes for t in targets.values()),
            "merged_shard_bytes": new_logical_bytes,
            "merged_total_size": merged_total,
            "source_shards": sorted({t.base_shard for t in targets.values()}),
            "targets": sorted(targets),
        }

        # 4. Atomically install shard/index/manifest.
        created.append(out_dir / shard_name)
        os.replace(shard_tmp, out_dir / shard_name)
        if shard_tmp in created:
            created.remove(shard_tmp)
        _write_json_atomic(out_dir / INDEX_NAME, new_index, created)
        _write_json_atomic(out_dir / manifest_name, manifest, created)
    except BaseException:
        for path in reversed(created):
            try:
                if path.is_dir() and not path.is_symlink():
                    shutil.rmtree(path)
                elif path.exists() or path.is_symlink():
                    path.unlink()
            except OSError:
                pass
        if out_dir_created:
            try:
                out_dir.rmdir()
            except OSError:
                pass
        raise

    return {
        "status": "merged",
        "out_dir": str(out_dir),
        "shard_name": shard_name,
        "manifest_name": manifest_name,
        "target_count": len(targets),
        "scale": adapter.scale,
        "merged_shard_bytes": new_logical_bytes,
        "merged_total_size": merged_total,
    }


# ---------------------------------------------------------------------------
# Verification (emulates upstream pico sorted-shard first-wins resolution)
# ---------------------------------------------------------------------------

def pico_resolve_first_wins(weight_map: dict, model_dir: Path, preloaded=None):
    """Emulate SafetensorsRepo::open: sorted unique shards, first insert wins."""
    resolved = {}
    shard_names = sorted(set(weight_map.values()))
    for shard in shard_names:
        if Path(shard).name != shard or shard in ("", ".", ".."):
            raise MergeError(f"invalid shard filename in weight_map: {shard!r}")
        if preloaded is not None and shard in preloaded:
            tensors = preloaded[shard]
        else:
            path = model_dir / shard
            if not path.is_file():
                raise MergeError(f"shard referenced by index is missing: {path}")
            header, data_base, file_size = read_header(path)
            tensors = parse_tensors(header, data_base, file_size, path)
        for name, ent in tensors.items():
            if name not in resolved:
                resolved[name] = (shard, ent)
    return resolved


def _verify_sample_error(name: str, expected_bits, actual_bits) -> None:
    np_mod = _np()
    if np_mod.array_equal(expected_bits, actual_bits):
        return
    ef = bf16_to_f32(expected_bits).astype("f8")
    af = bf16_to_f32(actual_bits).astype("f8")
    both_nan = np_mod.isnan(ef) & np_mod.isnan(af)
    diff = np_mod.where(both_nan, 0.0, np_mod.abs(ef - af))
    abs_ef = np_mod.abs(ef)
    with np_mod.errstate(divide="ignore", invalid="ignore"):
        exp2 = np_mod.where(abs_ef > 0, np_mod.floor(np_mod.log2(np_mod.where(abs_ef > 0, abs_ef, 1.0))), 0.0)
    ulp = np_mod.ldexp(1.0, exp2.astype("i4") - 7)
    # Allow at most 2 BF16 ulps (covers alternative round-to-nearest-even
    # implementations) while still catching wrong scale/formula/weights.
    tol = np_mod.where(abs_ef == 0, 0.0, ulp * 2.0)
    bad = diff > tol
    if np_mod.any(bad):
        max_diff = float(np_mod.max(diff))
        raise MergeError(
            f"verify recompute mismatch for {name}: max abs diff {max_diff:.6g}"
        )


def verify(
    base_dir: Path,
    adapter_path: Path,
    out_dir: Path,
    shard_name: str = DEFAULT_SHARD_NAME,
    manifest_name: str = DEFAULT_MANIFEST_NAME,
) -> dict:
    _np()
    _validate_output_names(shard_name, manifest_name)
    if not out_dir.is_dir():
        raise MergeError(f"out-dir not found: {out_dir}")
    index_path = out_dir / INDEX_NAME
    manifest_path = out_dir / manifest_name
    shard_path = out_dir / shard_name
    if not index_path.is_file():
        raise MergeError(f"out-dir index missing: {index_path}")
    if not manifest_path.is_file():
        raise MergeError(f"out-dir manifest missing: {manifest_path}")
    if not shard_path.is_file():
        raise MergeError(f"merged shard missing: {shard_path}")
    if base_dir.resolve() == out_dir.resolve():
        raise MergeError("--out-dir must differ from --base-dir")

    base = load_base(base_dir)
    adapter = load_adapter(adapter_path)
    targets = resolve_targets(base, adapter)
    expected_total = _merged_total_size(base, targets)

    # --- manifest checks ---
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MergeError(f"cannot parse manifest {manifest_path}: {exc}") from exc
    if not isinstance(manifest, dict):
        raise MergeError(f"manifest must be a JSON object: {manifest_path}")
    required = [
        "formula_version", "formula", "merged_at", "base_index_sha256",
        "adapter_sha256", "adapter_format", "rank", "alpha", "scale",
        "shard_name", "target_count", "merged_total_size", "targets",
    ]
    for key in required:
        if key not in manifest:
            raise MergeError(f"manifest missing field: {key}")
    if manifest["adapter_sha256"] != adapter.sha256:
        raise MergeError(
            "manifest adapter_sha256 does not match adapter file "
            f"({manifest['adapter_sha256']} != {adapter.sha256})"
        )
    if manifest["base_index_sha256"] != base.index_sha256:
        raise MergeError(
            "manifest base_index_sha256 does not match base index "
            f"({manifest['base_index_sha256']} != {base.index_sha256})"
        )
    if manifest["adapter_format"] != EXPECTED_ADAPTER_FORMAT:
        raise MergeError(f"manifest adapter_format unexpected: {manifest['adapter_format']!r}")
    if (
        manifest["rank"] != adapter.rank
        or not isinstance(manifest["rank"], int)
        or isinstance(manifest["rank"], bool)
    ):
        raise MergeError(f"manifest rank mismatch: {manifest['rank']!r} != {adapter.rank}")
    try:
        manifest_scale = float(manifest["scale"])
        manifest_alpha = float(manifest["alpha"])
    except (TypeError, ValueError) as exc:
        raise MergeError(f"manifest scale/alpha invalid: {exc}") from exc
    if not math.isclose(manifest_scale, adapter.scale, rel_tol=0.0, abs_tol=1e-12):
        raise MergeError(f"manifest scale mismatch: {manifest_scale} != {adapter.scale}")
    if not math.isclose(manifest_alpha, adapter.alpha, rel_tol=0.0, abs_tol=1e-12):
        raise MergeError(f"manifest alpha mismatch: {manifest_alpha} != {adapter.alpha}")
    if manifest["shard_name"] != shard_name:
        raise MergeError(
            f"manifest shard_name {manifest['shard_name']!r} != {shard_name!r}"
        )
    if manifest["target_count"] != len(targets):
        raise MergeError(
            f"manifest target_count {manifest['target_count']} != {len(targets)}"
        )
    if manifest["targets"] != sorted(targets):
        raise MergeError("manifest targets list does not match adapter targets")
    if manifest["merged_total_size"] != expected_total:
        raise MergeError(
            f"manifest merged_total_size {manifest['merged_total_size']} != {expected_total}"
        )
    if not isinstance(manifest["merged_at"], str) or not manifest["merged_at"]:
        raise MergeError("manifest merged_at invalid")
    if manifest["formula_version"] != FORMULA_VERSION:
        raise MergeError(f"manifest formula_version unexpected: {manifest['formula_version']!r}")

    # --- index checks ---
    try:
        merged_index = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MergeError(f"cannot parse merged index {index_path}: {exc}") from exc
    if not isinstance(merged_index, dict) or not isinstance(merged_index.get("weight_map"), dict):
        raise MergeError(f"merged index has no weight_map: {index_path}")
    new_weight_map = merged_index["weight_map"]
    if set(new_weight_map) != set(base.weight_map):
        missing = sorted(set(base.weight_map) - set(new_weight_map))
        extra = sorted(set(new_weight_map) - set(base.weight_map))
        raise MergeError(
            f"merged index weight_map keys differ from base (missing={missing[:5]}, extra={extra[:5]})"
        )
    for name, shard in base.weight_map.items():
        mapped = new_weight_map[name]
        if name in targets:
            if mapped != shard_name:
                raise MergeError(
                    f"merged index maps target {name} to {mapped!r}, expected {shard_name!r}"
                )
        elif mapped != shard:
            raise MergeError(
                f"merged index changes non-target mapping for {name}: {shard!r} -> {mapped!r}"
            )
    metadata = merged_index.get("metadata")
    if not isinstance(metadata, dict) or metadata.get("total_size") != expected_total:
        raise MergeError(
            f"merged index metadata.total_size {metadata.get('total_size') if isinstance(metadata, dict) else None!r} "
            f"!= expected {expected_total}"
        )
    for shard in set(new_weight_map.values()):
        if not (out_dir / shard).is_file():
            raise MergeError(f"merged index references missing shard: {out_dir / shard}")

    # --- base files present in out-dir (hardlink or copy) ---
    for entry in sorted(base_dir.iterdir(), key=lambda p: p.name):
        if entry.name == INDEX_NAME or entry.name == manifest_name or entry.name == shard_name:
            continue
        if not (out_dir / entry.name).exists():
            raise MergeError(f"out-dir is missing base file (hardlink/copy): {entry.name}")

    # --- merged shard structural checks ---
    header, data_base, file_size = read_header(shard_path)
    new_tensors = parse_tensors(header, data_base, file_size, shard_path)
    if set(new_tensors) != set(targets):
        missing = sorted(set(targets) - set(new_tensors))
        extra = sorted(set(new_tensors) - set(targets))
        raise MergeError(
            f"merged shard tensor set mismatch (missing={missing[:5]}, extra={extra[:5]})"
        )
    if data_base % ALIGN_BYTES != 0:
        raise MergeError(f"merged shard data base {data_base} is not {ALIGN_BYTES}-byte aligned")
    ranges = []
    for name, ent in new_tensors.items():
        target = targets[name]
        if ent["dtype"] != "BF16":
            raise MergeError(f"merged shard tensor {name} has dtype {ent['dtype']}, expected BF16")
        if ent["shape"] != target.shape:
            raise MergeError(
                f"merged shard tensor {name} shape {ent['shape']} != {target.shape}"
            )
        off0, off1 = ent["data_offsets"]
        if off1 - off0 != target.nbytes:
            raise MergeError(f"merged shard tensor {name} byte size mismatch")
        if off0 % ALIGN_BYTES != 0:
            raise MergeError(
                f"merged shard tensor {name} offset {off0} is not {ALIGN_BYTES}-byte aligned"
            )
        ranges.append((off0, off1, name))
    ranges.sort()
    prev_end = 0
    for off0, off1, name in ranges:
        if off0 < prev_end:
            raise MergeError(f"merged shard tensor {name} overlaps previous tensor data")
        prev_end = off1
    if data_base + prev_end != file_size:
        raise MergeError(
            f"merged shard file size mismatch: expected {data_base + prev_end}, got {file_size}"
        )

    # --- upstream pico sorted-shard first-wins simulation ---
    resolved = pico_resolve_first_wins(new_weight_map, out_dir)
    for name in sorted(targets):
        if name not in resolved:
            raise MergeError(f"pico resolver did not resolve target tensor: {name}")
        resolved_shard, resolved_ent = resolved[name]
        if resolved_shard != shard_name:
            raise MergeError(
                f"pico first-wins resolution for target {name} picked {resolved_shard!r} "
                f"instead of merged shard {shard_name!r} (shard name must sort first)"
            )
        if resolved_ent != new_tensors[name]:
            raise MergeError(f"pico resolver entry for {name} differs from merged shard header")

    # --- deterministic sampled recompute ---
    names = sorted(targets)
    n = len(names)
    if n <= 8:
        sample_names = names
    else:
        sample_names = [names[round(i * (n - 1) / 7)] for i in range(8)]
        sample_names = sorted(set(sample_names))

    adapter_file = open(adapter.path, "rb")
    try:
        for name in sample_names:
            target = targets[name]
            ent = new_tensors[name]
            old_bits = read_bf16_bits(
                base.base_dir / target.base_shard,
                base.data_bases[target.base_shard],
                base.headers[target.base_shard][name],
            )
            adapter_file.seek(adapter.data_base + target.a_entry["data_offsets"][0])
            a_raw = adapter_file.read(
                target.a_entry["data_offsets"][1] - target.a_entry["data_offsets"][0]
            )
            adapter_file.seek(adapter.data_base + target.b_entry["data_offsets"][0])
            b_raw = adapter_file.read(
                target.b_entry["data_offsets"][1] - target.b_entry["data_offsets"][0]
            )
            a_bits = _np().frombuffer(a_raw, dtype="<u2").reshape(target.a_entry["shape"])
            b_bits = _np().frombuffer(b_raw, dtype="<u2").reshape(target.b_entry["shape"])
            merged_f32 = bf16_to_f32(old_bits) + _np().float32(adapter.scale) * (
                bf16_to_f32(b_bits) @ bf16_to_f32(a_bits)
            )
            expected_bits = f32_to_bf16(merged_f32)
            actual_bits = read_bf16_bits(shard_path, data_base, ent)
            _verify_sample_error(name, expected_bits, actual_bits)
    finally:
        adapter_file.close()

    return {
        "status": "verify-only OK",
        "out_dir": str(out_dir),
        "shard_name": shard_name,
        "target_count": len(targets),
        "scale": adapter.scale,
        "recomputed_samples": len(sample_names),
        "resolved_targets_to_merged_shard": len(targets),
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Merge a BF16 pilot LoRA adapter into NVFP4 base dense target weights, "
            "writing an aaa-*.safetensors override shard without modifying the base."
        )
    )
    parser.add_argument("--base-dir", required=True, help="Base NVFP4 model directory")
    parser.add_argument("--adapter", required=True, help="Adapter safetensors file (pilot_lora_v1)")
    parser.add_argument("--out-dir", required=True, help="Output merged model directory")
    parser.add_argument(
        "--shard-name",
        default=DEFAULT_SHARD_NAME,
        help=f"Merged override shard filename (default: {DEFAULT_SHARD_NAME})",
    )
    parser.add_argument(
        "--manifest-name",
        default=DEFAULT_MANIFEST_NAME,
        help=f"Manifest filename (default: {DEFAULT_MANIFEST_NAME})",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Verify an existing out-dir instead of merging",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow writing into a non-empty out-dir (overwrite managed outputs)",
    )
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    base_dir = Path(args.base_dir)
    adapter = Path(args.adapter)
    out_dir = Path(args.out_dir)
    try:
        if _np() is None:  # pragma: no cover
            raise MergeError("numpy unavailable")
        if args.verify_only:
            report = verify(
                base_dir=base_dir,
                adapter_path=adapter,
                out_dir=out_dir,
                shard_name=args.shard_name,
                manifest_name=args.manifest_name,
            )
        else:
            report = merge(
                base_dir=base_dir,
                adapter_path=adapter,
                out_dir=out_dir,
                shard_name=args.shard_name,
                manifest_name=args.manifest_name,
                force=args.force,
            )
    except MergeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

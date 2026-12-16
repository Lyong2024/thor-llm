"""Synthetic tests for backend/scripts/merge_lora_nvfp4.py.

Covers numeric formula + alpha/rank scale + BF16 round-to-nearest-even,
safetensors header/offset layout, index weight_map updates, hardlinks,
pico sorted-shard first-wins override resolution, --verify-only behavior,
error scenarios, and base-directory immutability.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND = REPO_ROOT / "backend"
SCRIPT = BACKEND / "scripts" / "merge_lora_nvfp4.py"
sys.path.insert(0, str(BACKEND / "scripts"))
import merge_lora_nvfp4 as merge_mod  # noqa: E402

DEFAULT_SHARD = "aaa-fable-lora-merged-dense.safetensors"
DEFAULT_MANIFEST = "fable_lora_manifest.json"


# ---------------------------------------------------------------------------
# Independent test-side safetensors / BF16 helpers
# ---------------------------------------------------------------------------

def to_bf16_bits(arr: np.ndarray) -> np.ndarray:
    f = np.ascontiguousarray(arr, dtype=np.float32)
    u = f.view(np.uint32)
    rounded = u + np.uint32(0x7FFF) + ((u >> 16) & np.uint32(1))
    return (rounded >> 16).astype(np.uint16)


def from_bf16_bits(bits: np.ndarray) -> np.ndarray:
    return (np.asarray(bits, dtype=np.uint16).astype(np.uint32) << 16).view(np.float32)


def write_safetensors(path: Path, tensors: dict, metadata: dict | None = None) -> None:
    entries = {}
    chunks = []
    offset = 0
    for name, (dtype, arr) in tensors.items():
        data = np.asarray(arr)
        if dtype == "BF16":
            raw = np.ascontiguousarray(to_bf16_bits(data), dtype="<u2").tobytes()
        elif dtype == "F32":
            raw = np.ascontiguousarray(data, dtype="<f4").tobytes()
        else:
            raw = np.ascontiguousarray(data, dtype="<f2").tobytes()
        entries[name] = {
            "dtype": dtype,
            "shape": list(data.shape),
            "data_offsets": [offset, offset + len(raw)],
        }
        chunks.append(raw)
        offset += len(raw)
    header = dict(entries)
    if metadata is not None:
        header["__metadata__"] = metadata
    hb = json.dumps(header, separators=(",", ":")).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<Q", len(hb)))
        fh.write(hb)
        for chunk in chunks:
            fh.write(chunk)


def read_raw_header(path: Path):
    with open(path, "rb") as fh:
        hdr_len = struct.unpack("<Q", fh.read(8))[0]
        header = json.loads(fh.read(hdr_len).decode("utf-8"))
    return header, 8 + hdr_len


def read_bf16_tensor(path: Path, name: str) -> tuple[list, np.ndarray]:
    header, data_base = read_raw_header(path)
    ent = header[name]
    with open(path, "rb") as fh:
        fh.seek(data_base + ent["data_offsets"][0])
        raw = fh.read(ent["data_offsets"][1] - ent["data_offsets"][0])
    bits = np.frombuffer(raw, dtype="<u2").reshape(ent["shape"]).copy()
    return list(ent["shape"]), bits


def sha256_bytes(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot_dir(root: Path) -> dict:
    return {
        str(p.relative_to(root)): sha256_bytes(p)
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


# ---------------------------------------------------------------------------
# Synthetic model fixture
# ---------------------------------------------------------------------------

MODULE_SPECS = [
    # layer, module, in_dim, out_dim, base shard
    (0, "linear_attn.in_proj_qkv", 8, 6, "model-00002-of-00002.safetensors"),
    (0, "self_attn.q_proj", 8, 4, "model-00002-of-00002.safetensors"),
    (1, "mlp.shared_expert.down_proj", 4, 6, "model-00001-of-00002.safetensors"),
    (1, "linear_attn.out_proj", 6, 4, "model-00001-of-00002.safetensors"),
]


def make_modules(rank: int = 2, seed: int = 7) -> list:
    rng = np.random.default_rng(seed)
    modules = []
    for layer, module, in_dim, out_dim, shard in MODULE_SPECS:
        a = (rng.standard_normal((rank, in_dim)) * 0.25).astype(np.float32)
        b = (rng.standard_normal((out_dim, rank)) * 0.25).astype(np.float32)
        w = (rng.standard_normal((out_dim, in_dim)) * 0.5).astype(np.float32)
        modules.append(
            {
                "layer": layer,
                "module": module,
                "in_dim": in_dim,
                "out_dim": out_dim,
                "shard": shard,
                "base_key": f"model.language_model.layers.{layer}.{module}.weight",
                "a": a,
                "b": b,
                "w": w,
            }
        )
    return modules


def write_adapter(
    path: Path,
    modules: list,
    *,
    rank: int = 2,
    alpha: float | str = 3.0,
    metadata: dict | None = None,
    dtype: str = "BF16",
    extra_tensors: dict | None = None,
) -> None:
    if metadata is None:
        metadata = {
            "format": "pilot_lora_v1",
            "rank": str(rank),
            "alpha": str(alpha),
        }
    tensors = {}
    for m in modules:
        prefix = f"model.layers.{m['layer']}.{m['module']}"
        if m.get("include_a", True):
            tensors[f"{prefix}.lora_A"] = (m.get("a_dtype", dtype), m["a"])
        if m.get("include_b", True):
            tensors[f"{prefix}.lora_B"] = (m.get("b_dtype", dtype), m["b"])
    if extra_tensors:
        tensors.update(extra_tensors)
    write_safetensors(path, tensors, metadata)


def build_fixture(
    root: Path,
    *,
    rank: int = 2,
    alpha: float = 3.0,
    duplicate_override: bool = False,
    seed: int = 7,
) -> dict:
    base_dir = root / "base"
    base_dir.mkdir(parents=True, exist_ok=True)
    modules = make_modules(rank=rank, seed=seed)

    shard1 = "model-00001-of-00002.safetensors"
    shard2 = "model-00002-of-00002.safetensors"
    shard_tensors = {shard1: {}, shard2: {}}
    weight_map = {}
    rng = np.random.default_rng(seed + 99)
    for m in modules:
        shard_tensors[m["shard"]][m["base_key"]] = ("BF16", m["w"])
        weight_map[m["base_key"]] = m["shard"]

    embed_name = "model.language_model.embed_tokens.weight"
    shard_tensors[shard1][embed_name] = (
        "BF16",
        (rng.standard_normal((5, 4)) * 0.5).astype(np.float32),
    )
    weight_map[embed_name] = shard1

    stale_w0 = None
    if duplicate_override:
        # A stale copy of target 0 lives in the lexicographically first base
        # shard, while weight_map points it at shard 2. Pico's first-wins
        # resolution would pick this stale copy unless the merged shard sorts
        # before model-00001.
        stale_w0 = (rng.standard_normal(modules[0]["w"].shape) * 0.5).astype(np.float32)
        shard_tensors[shard1][modules[0]["base_key"]] = ("BF16", stale_w0)

    for shard, tensors in shard_tensors.items():
        write_safetensors(base_dir / shard, tensors)

    total_size = 0
    for m in modules:
        total_size += int(np.prod(m["w"].shape)) * 2
    total_size += 5 * 4 * 2
    index = {
        "metadata": {"total_size": total_size, "note": "synthetic"},
        "weight_map": weight_map,
    }
    (base_dir / "model.safetensors.index.json").write_text(
        json.dumps(index, indent=2), encoding="utf-8"
    )
    (base_dir / "config.json").write_text(
        json.dumps({"model_type": "synthetic-test", "architectures": ["Qwen4MoeForConditionalGeneration"]}),
        encoding="utf-8",
    )
    (base_dir / "tokenizer.json").write_text(json.dumps({"version": "1.0"}), encoding="utf-8")

    adapter_path = root / "adapter.safetensors"
    write_adapter(adapter_path, modules, rank=rank, alpha=alpha)
    return {
        "root": root,
        "base_dir": base_dir,
        "adapter": adapter_path,
        "modules": modules,
        "rank": rank,
        "alpha": alpha,
        "scale": alpha / rank,
        "weight_map": weight_map,
        "shard1": shard1,
        "shard2": shard2,
        "embed_name": embed_name,
        "stale_w0": stale_w0,
        "total_size": total_size,
        "out_dir": root / "merged",
    }


def expected_target_bits(fixture: dict, module: dict, scale: float) -> np.ndarray:
    base = fixture["base_dir"]
    shard = fixture["weight_map"][module["base_key"]]
    _, w_bits = read_bf16_tensor(base / shard, module["base_key"])
    a_key = f"model.layers.{module['layer']}.{module['module']}.lora_A"
    b_key = f"model.layers.{module['layer']}.{module['module']}.lora_B"
    _, a_bits = read_bf16_tensor(fixture["adapter"], a_key)
    _, b_bits = read_bf16_tensor(fixture["adapter"], b_key)
    merged = from_bf16_bits(w_bits) + np.float32(scale) * (
        from_bf16_bits(b_bits) @ from_bf16_bits(a_bits)
    )
    return to_bf16_bits(merged)


def run_cli(args: list[str]) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(SCRIPT), *args]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120)


def resolve_first_wins_independent(weight_map: dict, model_dir: Path) -> dict:
    resolved = {}
    for shard in sorted(set(weight_map.values())):
        header, _ = read_raw_header(model_dir / shard)
        for name, ent in header.items():
            if name == "__metadata__":
                continue
            if name not in resolved:
                resolved[name] = (shard, ent)
    return resolved


class LoraMergeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _merge_args(self, fixture: dict, out_dir: Path | None = None, **extra) -> list[str]:
        out_dir = out_dir or fixture["out_dir"]
        args = [
            "--base-dir", str(fixture["base_dir"]),
            "--adapter", str(fixture["adapter"]),
            "--out-dir", str(out_dir),
        ]
        for key, value in extra.items():
            if value is True:
                args.append(f"--{key.replace('_', '-')}")
            elif value is not None:
                args.extend([f"--{key.replace('_', '-')}", str(value)])
        return args

    def test_merge_numeric_formula_scale_layout_index_manifest_hardlink(self):
        fixture = build_fixture(self.tmp, rank=2, alpha=3.0)
        base_snapshot = snapshot_dir(fixture["base_dir"])
        adapter_sha = sha256_bytes(fixture["adapter"])
        base_index_sha = sha256_bytes(fixture["base_dir"] / "model.safetensors.index.json")
        out_dir = fixture["out_dir"]
        shard_name = "aaa-custom-merged.safetensors"

        proc = run_cli(
            self._merge_args(fixture, shard_name=shard_name, manifest_name="custom_manifest.json")
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

        # Base directory untouched.
        self.assertEqual(snapshot_dir(fixture["base_dir"]), base_snapshot)

        shard_path = out_dir / shard_name
        self.assertTrue(shard_path.is_file())
        header, data_base = read_raw_header(shard_path)
        self.assertEqual(data_base % 64, 0, "data section must be 64-byte aligned")
        names = {k for k in header if k != "__metadata__"}
        expected_names = {m["base_key"] for m in fixture["modules"]}
        self.assertEqual(names, expected_names)
        self.assertNotIn(fixture["embed_name"], names)

        # Numeric formula, scale != 1, nearest-even BF16, shapes, alignment.
        ranges = []
        for m in fixture["modules"]:
            ent = header[m["base_key"]]
            self.assertEqual(ent["dtype"], "BF16")
            self.assertEqual(ent["shape"], list(m["w"].shape))
            off0, off1 = ent["data_offsets"]
            self.assertEqual(off0 % 64, 0)
            self.assertEqual(off1 - off0, int(np.prod(m["w"].shape)) * 2)
            ranges.append((off0, off1))
            _, actual_bits = read_bf16_tensor(shard_path, m["base_key"])
            expected_bits = expected_target_bits(fixture, m, fixture["scale"])
            self.assertTrue(
                np.array_equal(actual_bits, expected_bits),
                f"merged bits mismatch for {m['base_key']}",
            )
            # Sanity: merge actually changes the weights.
            base_shard = fixture["weight_map"][m["base_key"]]
            _, base_bits = read_bf16_tensor(fixture["base_dir"] / base_shard, m["base_key"])
            self.assertFalse(np.array_equal(actual_bits, base_bits))

        ranges.sort()
        prev_end = 0
        for off0, off1 in ranges:
            self.assertGreaterEqual(off0, prev_end)
            prev_end = max(prev_end, off1)
        self.assertEqual(shard_path.stat().st_size, data_base + prev_end)

        # Index weight_map: only targets redirected, metadata preserved/updated.
        index = json.loads((out_dir / "model.safetensors.index.json").read_text(encoding="utf-8"))
        base_index = json.loads(
            (fixture["base_dir"] / "model.safetensors.index.json").read_text(encoding="utf-8")
        )
        self.assertEqual(set(index["weight_map"]), set(base_index["weight_map"]))
        for name, shard in base_index["weight_map"].items():
            if name in expected_names:
                self.assertEqual(index["weight_map"][name], shard_name)
            else:
                self.assertEqual(index["weight_map"][name], shard)
        self.assertEqual(index["weight_map"][fixture["embed_name"]], fixture["shard1"])
        self.assertEqual(index["metadata"]["total_size"], fixture["total_size"])
        self.assertEqual(index["metadata"]["note"], "synthetic")

        # Manifest contents.
        manifest = json.loads((out_dir / "custom_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["adapter_sha256"], adapter_sha)
        self.assertEqual(manifest["base_index_sha256"], base_index_sha)
        self.assertEqual(manifest["target_count"], len(fixture["modules"]))
        self.assertEqual(manifest["scale"], 1.5)
        self.assertEqual(manifest["rank"], 2)
        self.assertEqual(manifest["alpha"], 3.0)
        self.assertEqual(manifest["shard_name"], shard_name)
        self.assertEqual(manifest["merged_total_size"], fixture["total_size"])
        self.assertEqual(manifest["targets"], sorted(expected_names))
        self.assertTrue(manifest["merged_at"])
        self.assertTrue(manifest["formula_version"])
        self.assertIn("B @ A", manifest["formula"])

        # Hardlinks for original shards and small files.
        for name in (
            fixture["shard1"],
            fixture["shard2"],
            "config.json",
            "tokenizer.json",
        ):
            self.assertTrue((out_dir / name).exists(), name)
            self.assertTrue(
                os.path.samefile(fixture["base_dir"] / name, out_dir / name),
                f"{name} should be hardlinked",
            )

    def test_default_shard_and_manifest_names_and_verify_only(self):
        fixture = build_fixture(self.tmp)
        proc = run_cli(self._merge_args(fixture))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out_dir = fixture["out_dir"]
        self.assertTrue((out_dir / DEFAULT_SHARD).is_file())
        self.assertTrue((out_dir / DEFAULT_MANIFEST).is_file())
        index = json.loads((out_dir / "model.safetensors.index.json").read_text(encoding="utf-8"))
        for m in fixture["modules"]:
            self.assertEqual(index["weight_map"][m["base_key"]], DEFAULT_SHARD)

        before = snapshot_dir(out_dir)
        vproc = run_cli(
            ["--base-dir", str(fixture["base_dir"]), "--adapter", str(fixture["adapter"]),
             "--out-dir", str(out_dir), "--verify-only"]
        )
        self.assertEqual(vproc.returncode, 0, vproc.stderr)
        self.assertIn("verify-only OK", vproc.stdout)
        self.assertEqual(snapshot_dir(out_dir), before, "verify-only must not modify out-dir")

    def test_duplicate_override_sorted_first_wins(self):
        fixture = build_fixture(self.tmp, duplicate_override=True)
        target0 = fixture["modules"][0]
        self.assertEqual(fixture["weight_map"][target0["base_key"]], fixture["shard2"])

        # Demonstrate the hazard: plain pico first-wins on the base index picks
        # the stale shard1 copy, not the weight_map-referenced shard2 copy.
        base_resolved = resolve_first_wins_independent(
            fixture["weight_map"], fixture["base_dir"]
        )
        self.assertEqual(base_resolved[target0["base_key"]][0], fixture["shard1"])

        out_dir = fixture["out_dir"]
        proc = run_cli(self._merge_args(fixture))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        index = json.loads((out_dir / "model.safetensors.index.json").read_text(encoding="utf-8"))
        resolved = resolve_first_wins_independent(index["weight_map"], out_dir)
        for m in fixture["modules"]:
            self.assertEqual(
                resolved[m["base_key"]][0],
                DEFAULT_SHARD,
                f"pico first-wins should resolve {m['base_key']} to merged shard",
            )
        # The merged value is the formula result, not the stale base duplicate.
        _, merged_bits = read_bf16_tensor(out_dir / DEFAULT_SHARD, target0["base_key"])
        self.assertTrue(
            np.array_equal(
                merged_bits, expected_target_bits(fixture, target0, fixture["scale"])
            )
        )
        _, stale_bits = read_bf16_tensor(fixture["base_dir"] / fixture["shard1"], target0["base_key"])
        self.assertFalse(np.array_equal(merged_bits, stale_bits))

        vproc = run_cli(
            ["--base-dir", str(fixture["base_dir"]), "--adapter", str(fixture["adapter"]),
             "--out-dir", str(out_dir), "--verify-only"]
        )
        self.assertEqual(vproc.returncode, 0, vproc.stderr)

        # Rename the override shard so it sorts after model-00001: verify-only
        # must fail because pico first-wins resolution now picks the stale copy.
        late_name = "zzz-merged-late.safetensors"
        os.rename(out_dir / DEFAULT_SHARD, out_dir / late_name)
        late_index = json.loads(
            (out_dir / "model.safetensors.index.json").read_text(encoding="utf-8")
        )
        for m in fixture["modules"]:
            late_index["weight_map"][m["base_key"]] = late_name
        (out_dir / "model.safetensors.index.json").write_text(
            json.dumps(late_index, indent=2), encoding="utf-8"
        )
        manifest = json.loads((out_dir / DEFAULT_MANIFEST).read_text(encoding="utf-8"))
        manifest["shard_name"] = late_name
        (out_dir / DEFAULT_MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        fproc = run_cli(
            ["--base-dir", str(fixture["base_dir"]), "--adapter", str(fixture["adapter"]),
             "--out-dir", str(out_dir), "--shard-name", late_name, "--verify-only"]
        )
        self.assertNotEqual(fproc.returncode, 0)
        self.assertIn("first-wins", fproc.stderr)

    def test_verify_only_detects_tampering(self):
        fixture = build_fixture(self.tmp)
        out_dir = fixture["out_dir"]
        proc = run_cli(self._merge_args(fixture))
        self.assertEqual(proc.returncode, 0, proc.stderr)

        verify_args = [
            "--base-dir", str(fixture["base_dir"]), "--adapter", str(fixture["adapter"]),
            "--out-dir", str(out_dir), "--verify-only",
        ]
        self.assertEqual(run_cli(verify_args).returncode, 0)

        shard_path = out_dir / DEFAULT_SHARD
        index_path = out_dir / "model.safetensors.index.json"
        manifest_path = out_dir / DEFAULT_MANIFEST
        originals = {p: p.read_bytes() for p in (shard_path, index_path, manifest_path)}

        def restore():
            for p, raw in originals.items():
                p.write_bytes(raw)

        # 1. Corrupt merged tensor data.
        header, data_base = read_raw_header(shard_path)
        ent = header[fixture["modules"][0]["base_key"]]
        with open(shard_path, "r+b") as fh:
            pos = data_base + ent["data_offsets"][0] + 1  # high byte of first BF16
            fh.seek(pos)
            byte = fh.read(1)
            fh.seek(pos)
            fh.write(bytes([byte[0] ^ 0x40]))
        p = run_cli(verify_args)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("recompute mismatch", p.stderr)
        restore()
        self.assertEqual(run_cli(verify_args).returncode, 0)

        # 2. Index maps a target back to the unmerged base shard.
        index = json.loads(index_path.read_text(encoding="utf-8"))
        index["weight_map"][fixture["modules"][0]["base_key"]] = fixture["shard2"]
        index_path.write_text(json.dumps(index, indent=2), encoding="utf-8")
        p = run_cli(verify_args)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("expected", p.stderr)
        restore()

        # 3. Manifest adapter hash mismatch.
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["adapter_sha256"] = "0" * 64
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        p = run_cli(verify_args)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("adapter_sha256", p.stderr)
        restore()

        # 4. Missing merged shard.
        shard_path.unlink()
        p = run_cli(verify_args)
        self.assertNotEqual(p.returncode, 0)
        restore()

        # 5. Missing out-dir is rejected and not created.
        missing_dir = self.tmp / "no-such-out"
        p = run_cli(
            ["--base-dir", str(fixture["base_dir"]), "--adapter", str(fixture["adapter"]),
             "--out-dir", str(missing_dir), "--verify-only"]
        )
        self.assertNotEqual(p.returncode, 0)
        self.assertFalse(missing_dir.exists())

    def test_adapter_and_shape_errors(self):
        fixture = build_fixture(self.tmp)
        base_snapshot = snapshot_dir(fixture["base_dir"])
        modules = fixture["modules"]

        cases = []

        # Shape mismatch: base expects [out, in], adapter A produces different in.
        bad_shape = [dict(m) for m in modules]
        bad_shape[0]["a"] = np.zeros((2, modules[0]["in_dim"] + 1), dtype=np.float32)
        cases.append(("shape mismatch", bad_shape, {}, {}, "shape mismatch"))

        # Missing base target: extra adapter module for layer 9.
        extra = list(modules) + [{
            "layer": 9,
            "module": "self_attn.q_proj",
            "a": np.zeros((2, 4), dtype=np.float32),
            "b": np.zeros((4, 2), dtype=np.float32),
        }]
        cases.append(("missing base target", extra, {}, {}, "missing LoRA target"))

        # Non-BF16 adapter tensor.
        bad_dtype = [dict(m) for m in modules]
        bad_dtype[0]["a_dtype"] = "F32"
        cases.append(("non-BF16 adapter", bad_dtype, {}, {}, "expected BF16"))

        # Wrong adapter format metadata.
        cases.append((
            "bad format", modules, {"metadata": {"format": "other", "rank": "2", "alpha": "3"}}, {},
            "unsupported adapter format",
        ))

        # Incomplete pair (missing lora_B).
        orphan = [dict(m) for m in modules]
        orphan[1]["include_b"] = False
        cases.append(("orphan lora_A", orphan, {}, {}, "incomplete"))

        # Rank metadata mismatch vs A shape.
        cases.append(("rank mismatch", modules, {"metadata": {"format": "pilot_lora_v1", "rank": "4", "alpha": "3"}}, {}, "rank"))

        for idx, (label, mods, kwargs, _, needle) in enumerate(cases):
            adapter_path = self.tmp / f"bad_adapter_{idx}.safetensors"
            write_adapter(adapter_path, mods, **kwargs)
            out_dir = self.tmp / f"out_bad_{idx}"
            proc = run_cli([
                "--base-dir", str(fixture["base_dir"]),
                "--adapter", str(adapter_path),
                "--out-dir", str(out_dir),
            ])
            self.assertNotEqual(proc.returncode, 0, label)
            self.assertIn(needle, proc.stderr, f"{label}: {proc.stderr}")
            self.assertFalse(out_dir.exists(), f"{label} should clean up / avoid out-dir")
            self.assertEqual(snapshot_dir(fixture["base_dir"]), base_snapshot, label)

    def test_non_empty_out_dir_force_and_same_dir(self):
        fixture = build_fixture(self.tmp)
        base_snapshot = snapshot_dir(fixture["base_dir"])
        out_dir = fixture["out_dir"]
        out_dir.mkdir()
        keep = out_dir / "keep.txt"
        keep.write_text("keep me", encoding="utf-8")

        proc = run_cli(self._merge_args(fixture))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("not empty", proc.stderr)
        self.assertEqual(keep.read_text(encoding="utf-8"), "keep me")
        self.assertFalse((out_dir / DEFAULT_SHARD).exists())
        self.assertFalse((out_dir / "model.safetensors.index.json").exists())

        proc = run_cli(self._merge_args(fixture, force=True))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue((out_dir / DEFAULT_SHARD).is_file())
        self.assertEqual(keep.read_text(encoding="utf-8"), "keep me")
        self.assertEqual(snapshot_dir(fixture["base_dir"]), base_snapshot)

        # --force re-run over an existing merged out-dir succeeds.
        proc = run_cli(self._merge_args(fixture, force=True))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        vproc = run_cli(
            ["--base-dir", str(fixture["base_dir"]), "--adapter", str(fixture["adapter"]),
             "--out-dir", str(out_dir), "--verify-only"]
        )
        self.assertEqual(vproc.returncode, 0, vproc.stderr)

        # out-dir == base-dir is rejected and leaves base unchanged.
        proc = run_cli(
            ["--base-dir", str(fixture["base_dir"]), "--adapter", str(fixture["adapter"]),
             "--out-dir", str(fixture["base_dir"]), "--force"]
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("must differ", proc.stderr)
        self.assertEqual(snapshot_dir(fixture["base_dir"]), base_snapshot)

    def test_bf16_round_to_nearest_even(self):
        # Exact halfway ties: lower mantissa even -> round down; odd -> round up.
        tie_even = np.array([0x3F808000], dtype=np.uint32).view(np.float32)
        tie_odd = np.array([0x3F818000], dtype=np.uint32).view(np.float32)
        above_tie = np.array([0x3F808001], dtype=np.uint32).view(np.float32)
        below_tie = np.array([0x3F807FFF], dtype=np.uint32).view(np.float32)
        bits = merge_mod.f32_to_bf16(
            np.concatenate([tie_even, tie_odd, above_tie, below_tie])
        )
        self.assertEqual(
            [int(x) for x in bits],
            [0x3F80, 0x3F82, 0x3F81, 0x3F80],
        )
        # bf16 -> f32 expansion is exact.
        back = merge_mod.bf16_to_f32(np.array([0x3F80, 0xBF80, 0x4049, 0x0000], dtype=np.uint16))
        self.assertEqual(
            [float(x) for x in back],
            [1.0, -1.0, float(from_bf16_bits(np.array([0x4049], dtype=np.uint16))[0]), 0.0],
        )

    def test_scale_non_unit_alpha_rank(self):
        fixture = build_fixture(self.tmp, rank=4, alpha=10.0, seed=13)
        self.assertEqual(fixture["scale"], 2.5)
        proc = run_cli(self._merge_args(fixture))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for m in fixture["modules"]:
            _, bits = read_bf16_tensor(fixture["out_dir"] / DEFAULT_SHARD, m["base_key"])
            expected = expected_target_bits(fixture, m, 2.5)
            self.assertTrue(np.array_equal(bits, expected))
        manifest = json.loads((fixture["out_dir"] / DEFAULT_MANIFEST).read_text(encoding="utf-8"))
        self.assertEqual(manifest["scale"], 2.5)
        self.assertEqual(manifest["rank"], 4)
        self.assertEqual(manifest["alpha"], 10.0)


if __name__ == "__main__":
    unittest.main()

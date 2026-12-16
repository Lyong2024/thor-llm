"""SQLite-backed model registry for admin model switching.

Discovers GGUF files/directories from model roots (``/zeekr_map/models`` and
``/zeekr_data/models``) plus the native pico NVFP4 model directory. Records are
upserted into SQLite so they survive restarts and remain as selection history.
Records whose files disappeared are kept in the database but hidden from the
API/UI. Selecting a model updates SQLite and writes the runtime selection file
read by ``engine/serve.sh`` and ``engine/ensure_hugepages.sh``.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import struct
from pathlib import Path
from typing import Any

import db
import engine_config

DEFAULT_ROOTS = ("/zeekr_map/models", "/zeekr_data/models")
DEFAULT_NATIVE_ROOTS = ("/zeekr_data/pico-models",)
DEFAULT_NATIVE_MODEL = "/zeekr_data/thor-llm/models/Qwen4-35B-A3B-NVFP4"
SHARD_RE = re.compile(r"^(.*)-\d{5}-of-\d{5}\.gguf$", re.IGNORECASE)
IGNORED_NAMES = {"default.path", "copy.log", ".default.path.tmp"}
PLE_TENSOR = "per_layer_token_embd.weight"
PLE_NAME_RE = re.compile(r"(^|[-_.])ple([-_.]|$)", re.IGNORECASE)
NATIVE_ARCH = "Qwen4MoeForConditionalGeneration"

RUNTIME_DEFAULTS: dict[str, Any] = {
    "dense_dtype": "fp8",
    "kv_dtype": "fp8",
    "max_context": 262144,
    "max_slots": 1,
    "ple_cache_mb": 2048,
    "kv_ram_cache_gb": 0,
    "gpu_layers": 999,
    "flash_attn": "on",
    "cache_type_k": "q4_0",
    "cache_type_v": "q4_0",
    "threads": 8,
    "batch_size": 512,
    "ubatch_size": 512,
}
OPTION_DEFAULTS: dict[str, Any] = {
    "dflash2": "auto",
    "ple": "",
    "mtp": False,
    "mtp_n_max": 2,
    "load_mode": "mmap",
    "lazy_mode": "on",
    "override_tensor": "per_layer_token_embd=CPU",
    "extra_args": [],
}
ENGINE_RUNTIME_MAP = {
    "context_size": "max_context",
    "parallel_slots": "max_slots",
    "gpu_layers": "gpu_layers",
    "threads": "threads",
    "batch_size": "batch_size",
    "ubatch_size": "ubatch_size",
    "flash_attention": "flash_attn",
    "cache_type_k": "cache_type_k",
    "cache_type_v": "cache_type_v",
    "kv_dtype": "kv_dtype",
    "dense_dtype": "dense_dtype",
    "kv_ram_cache_gb": "kv_ram_cache_gb",
}


class ModelError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def roots() -> list[Path]:
    raw = os.environ.get("THOR_MODEL_ROOTS") or os.environ.get("THOR_MODELS_ROOT")
    if raw:
        parts = [part.strip() for part in raw.split(os.pathsep) if part.strip()]
        if parts:
            return [Path(part) for part in parts]
    return [Path(part) for part in DEFAULT_ROOTS]


def native_roots() -> list[Path]:
    raw = os.environ.get("THOR_NATIVE_MODEL_ROOTS")
    if raw:
        parts = [part.strip() for part in raw.split(os.pathsep) if part.strip()]
        if parts:
            return [Path(part) for part in parts]
    if os.environ.get("THOR_MODEL_ROOTS") or os.environ.get("THOR_MODELS_ROOT"):
        return roots()
    return [Path(part) for part in DEFAULT_NATIVE_ROOTS]


def legacy_root() -> Path:
    raw = os.environ.get("THOR_MODELS_ROOT")
    if raw:
        parts = [part.strip() for part in raw.split(os.pathsep) if part.strip()]
        if parts:
            return Path(parts[0])
    return Path("/zeekr_data/models")


def native_model_dir() -> Path:
    return Path(os.environ.get("THOR_MODEL_DIR", DEFAULT_NATIVE_MODEL))


def selection_path() -> Path:
    raw = os.environ.get("THOR_MODEL_SELECTION")
    if raw:
        return Path(raw)
    return engine_config.env_path().parent / "model.env"


def _resolved(path: Path) -> Path:
    try:
        return path.resolve()
    except OSError:
        return path


def _is_ignored(name: str) -> bool:
    return name.startswith(".") or name in IGNORED_NAMES


def _is_companion(name: str) -> bool:
    low = name.lower()
    return "engram" in low or bool(PLE_NAME_RE.search(low))


def _engine_for_kind(kind: str) -> str:
    return "pico" if kind == "nvfp4" else "llama_cpp"


def _parse_profile(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, dict):
        return dict(raw)
    if not raw or not isinstance(raw, str):
        return None
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def default_profile(
    record: dict[str, Any], existing: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Build a per-model launch profile, preserving existing custom fields."""
    kind = str(record.get("kind") or "gguf")
    engine = str(record.get("engine") or _engine_for_kind(kind))
    runtime = dict(RUNTIME_DEFAULTS)
    options = dict(OPTION_DEFAULTS)
    options["extra_args"] = []
    options["dflash2"] = "auto" if engine == "pico" else ""
    if engine == "pico":
        options["ple"] = ""
        options["mtp"] = False
    else:
        existing_options = (
            existing.get("model_options")
            if isinstance(existing, dict) and isinstance(existing.get("model_options"), dict)
            else {}
        )
        if record.get("ple") is not None:
            options["ple"] = str(record.get("ple") or "")
        elif str(existing_options.get("ple") or ""):
            options["ple"] = str(existing_options.get("ple"))
        elif record.get("path") and _needs_ple(record):
            ple = _find_ple_file()
            options["ple"] = str(ple) if ple is not None else ""
        else:
            options["ple"] = ""
        if record.get("mtp") is not None:
            options["mtp"] = bool(record.get("mtp"))
        elif "mtp" in existing_options:
            options["mtp"] = bool(existing_options.get("mtp"))
        elif record.get("path"):
            options["mtp"] = _has_mtp(record)
        else:
            options["mtp"] = False
    if isinstance(existing, dict):
        if isinstance(existing.get("runtime"), dict):
            runtime.update(existing["runtime"])
        if isinstance(existing.get("model_options"), dict):
            for key, value in existing["model_options"].items():
                if key == "ple" and not value and options.get("ple"):
                    continue
                options[key] = value
    return {"engine": engine, "runtime": runtime, "model_options": options}


def _nvfp4_ignored(name: str, config: dict[str, Any]) -> bool:
    low = name.lower()
    if low.startswith(".") or "dflash" in low or "draft" in low:
        return True
    archs = config.get("architectures")
    if isinstance(archs, str):
        archs = [archs]
    if isinstance(archs, list):
        for arch in archs:
            text = str(arch).lower()
            if "draft" in text or "dflash" in text:
                return True
    return False


def _nvfp4_files(directory: Path) -> tuple[list[Path], int]:
    files = [item for item in directory.glob("*.safetensors") if item.is_file()]
    index = directory / "model.safetensors.index.json"
    shard_names: set[str] = set()
    if index.is_file():
        try:
            data = json.loads(index.read_text(encoding="utf-8"))
            weight_map = data.get("weight_map") if isinstance(data, dict) else None
            if isinstance(weight_map, dict):
                shard_names = {str(value) for value in weight_map.values() if value}
        except (OSError, ValueError, TypeError):
            shard_names = set()
    shards = len(shard_names) if shard_names else len(files)
    return files, shards


def _size_unique(files: list[Path]) -> int:
    total = 0
    seen: set[tuple[int, int]] = set()
    for item in files:
        try:
            stat = item.stat()
        except OSError:
            continue
        if stat.st_ino:
            key = (stat.st_dev, stat.st_ino)
            if key in seen:
                continue
            seen.add(key)
        total += stat.st_size
    return total


def _nvfp4_candidate(directory: Path, *, explicit: bool) -> dict[str, Any] | None:
    if not directory.is_dir() or _is_ignored(directory.name):
        return None
    config_path = directory / "config.json"
    if not config_path.is_file():
        return None
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(config, dict) or _nvfp4_ignored(directory.name, config):
        return None
    if not (
        (directory / "model.safetensors.index.json").is_file()
        or (directory / "model.safetensors").is_file()
    ):
        return None
    archs = config.get("architectures")
    if isinstance(archs, str):
        archs = [archs]
    arch_list = [str(item) for item in archs] if isinstance(archs, list) else []
    has_arch = any(NATIVE_ARCH in item for item in arch_list)
    has_quant = bool(config.get("quantization_config"))
    if not (has_arch or has_quant or explicit):
        return None
    files, shards = _nvfp4_files(directory)
    if not files:
        return None
    return {"files": files, "shards": max(1, shards)}


def _find_dflash2_dir(model_path: Path) -> str:
    if not model_path.is_dir():
        return ""
    try:
        target = _resolved(model_path)
        children = sorted(model_path.parent.iterdir(), key=lambda item: item.name.lower())
    except OSError:
        return ""
    matches: list[Path] = []
    for child in children:
        if not child.is_dir():
            continue
        if _resolved(child) == target:
            continue
        low = child.name.lower()
        if "dflash" not in low:
            continue
        if not (child / "config.json").is_file():
            continue
        matches.append(child)
    if not matches:
        return ""
    matches.sort(key=lambda item: (0 if "agent" in item.name.lower() else 1, item.name.lower()))
    return str(_resolved(matches[0]))


def _pick_entry(directory: Path) -> Path | None:
    shards = sorted(directory.glob("*-00001-of-*.gguf"))
    if shards:
        return shards[0]
    plain = sorted(directory.glob("*.gguf"))
    if plain:
        return plain[0]
    return None


def _size_of(files: list[Path]) -> int:
    total = 0
    for item in files:
        try:
            total += item.stat().st_size
        except OSError:
            pass
    return total


def _add_record(
    found: list[dict[str, Any]],
    seen: set[tuple[str, str]],
    *,
    kind: str,
    name: str,
    model_path: Path,
    entry_path: Path,
    root: Path,
    size: int,
    shards: int,
    engine: str | None = None,
) -> None:
    resolved_path = str(_resolved(model_path))
    resolved_entry = str(_resolved(entry_path))
    key = (kind, resolved_path)
    if key in seen:
        return
    seen.add(key)
    found.append(
        {
            "kind": kind,
            "name": name,
            "path": resolved_path,
            "entry": resolved_entry,
            "root": str(_resolved(root)),
            "size": int(size),
            "shards": int(shards),
            "engine": engine or _engine_for_kind(kind),
        }
    )


def discover() -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for root in roots():
        if not root.is_dir():
            continue
        direct_files: list[Path] = []
        try:
            children = sorted(root.iterdir(), key=lambda item: item.name.lower())
        except OSError:
            continue
        for child in children:
            if _is_ignored(child.name):
                continue
            if child.is_file():
                if child.suffix.lower() == ".gguf" and not _is_companion(child.name):
                    direct_files.append(child)
                continue
            if not child.is_dir():
                continue
            entry = _pick_entry(child)
            if entry is None:
                continue
            files = sorted(child.glob("*.gguf"))
            _add_record(
                found,
                seen,
                kind="gguf",
                name=child.name,
                model_path=child,
                entry_path=entry,
                root=root,
                size=_size_of(files),
                shards=len(files),
            )
        plain_files: list[Path] = []
        shard_groups: dict[str, list[Path]] = {}
        for item in direct_files:
            match = SHARD_RE.match(item.name)
            if match:
                shard_groups.setdefault(match.group(1), []).append(item)
            else:
                plain_files.append(item)
        for item in plain_files:
            try:
                size = item.stat().st_size
            except OSError:
                size = 0
            _add_record(
                found,
                seen,
                kind="gguf",
                name=item.stem,
                model_path=item,
                entry_path=item,
                root=root,
                size=size,
                shards=1,
            )
        for base, shards in shard_groups.items():
            ordered = sorted(shards, key=lambda item: item.name.lower())
            entry = next(
                (item for item in ordered if "-00001-of-" in item.name.lower()),
                ordered[0],
            )
            _add_record(
                found,
                seen,
                kind="gguf",
                name=base,
                model_path=entry,
                entry_path=entry,
                root=root,
                size=_size_of(ordered),
                shards=len(ordered),
            )

    for root in native_roots():
        if not root.is_dir():
            continue
        try:
            children = sorted(root.iterdir(), key=lambda item: item.name.lower())
        except OSError:
            continue
        for child in children:
            if not child.is_dir():
                continue
            candidate = _nvfp4_candidate(child, explicit=False)
            if candidate is None:
                continue
            _add_record(
                found,
                seen,
                kind="nvfp4",
                name=child.name,
                model_path=child,
                entry_path=child,
                root=root,
                size=_size_unique(candidate["files"]),
                shards=candidate["shards"],
                engine="pico",
            )
    native = _resolved(native_model_dir())
    if native.is_dir():
        candidate = _nvfp4_candidate(native, explicit=True)
        if candidate is not None:
            _add_record(
                found,
                seen,
                kind="nvfp4",
                name=native.name,
                model_path=native,
                entry_path=native,
                root=native.parent,
                size=_size_unique(candidate["files"]),
                shards=candidate["shards"],
                engine="pico",
            )
    return found


def sync_models() -> list[dict[str, Any]]:
    db.init()
    discovered = discover()
    stamp = db.now()

    def op(conn) -> None:
        for item in discovered:
            engine = item.get("engine") or _engine_for_kind(item["kind"])
            row = conn.execute(
                "SELECT id, engine, profile_json FROM model_records WHERE kind = ? AND model_path = ?",
                (item["kind"], item["path"]),
            ).fetchone()
            if row is not None:
                existing = _parse_profile(row["profile_json"])
                profile = default_profile(item, existing=existing)
                conn.execute(
                    """
                    UPDATE model_records
                    SET name = ?, entry_path = ?, root = ?, size_bytes = ?, shards = ?, updated_at = ?,
                        engine = ?, profile_json = ?
                    WHERE id = ?
                    """,
                    (
                        item["name"],
                        item["entry"],
                        item["root"],
                        item["size"],
                        item["shards"],
                        stamp,
                        engine,
                        json.dumps(profile, ensure_ascii=False),
                        row["id"],
                    ),
                )
            else:
                profile = default_profile(item)
                conn.execute(
                    """
                    INSERT INTO model_records
                      (kind, name, model_path, entry_path, root, size_bytes, shards, created_at, updated_at,
                       engine, profile_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["kind"],
                        item["name"],
                        item["path"],
                        item["entry"],
                        item["root"],
                        item["size"],
                        item["shards"],
                        stamp,
                        stamp,
                        engine,
                        json.dumps(profile, ensure_ascii=False),
                    ),
                )

    db.write(op)
    return discovered


def _available(row) -> bool:
    path = Path(row["model_path"])
    entry = Path(row["entry_path"])
    if row["kind"] == "nvfp4":
        if not (path.is_dir() and (path / "config.json").is_file()):
            return False
        return (
            (path / "model.safetensors.index.json").is_file()
            or (path / "model.safetensors").is_file()
        )
    return entry.is_file() and (path.is_file() or path.is_dir())


def _public(row) -> dict[str, Any]:
    kind = row["kind"]
    record = dict(row)
    engine = str(record.get("engine") or "") or _engine_for_kind(kind)
    profile = _parse_profile(record.get("profile_json"))
    if profile is None:
        profile = default_profile({**record, "kind": kind, "engine": engine})
    return {
        "id": row["id"],
        "name": row["name"],
        "path": row["model_path"],
        "entry": row["entry_path"],
        "size": int(row["size_bytes"] or 0),
        "shards": int(row["shards"] or 1),
        "kind": kind,
        "engine": engine,
        "format": "NVFP4 + DFlash2" if kind == "nvfp4" else "GGUF",
        "profile": profile,
        "root": row["root"],
        "available": True,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "last_selected_at": row["last_selected_at"],
    }


def list_models() -> list[dict[str, Any]]:
    sync_models()
    rows = db.rows(
        "SELECT * FROM model_records ORDER BY lower(name), id"
    )
    return [_public(row) for row in rows if _available(row)]


def selected_record() -> dict[str, Any] | None:
    db.init()
    row = db.one(
        """
        SELECT m.* FROM model_selection s
        JOIN model_records m ON m.id = s.model_id
        WHERE s.id = 1
        """
    )
    if row is None or not _available(row):
        return None
    return _public(row)


def legacy_default_path() -> str:
    pointer = legacy_root() / "default.path"
    try:
        return pointer.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _inside_roots(target: Path) -> bool:
    for root in roots():
        base = _resolved(root)
        if target == base or base in target.parents:
            return True
    for root in native_roots():
        base = _resolved(root)
        if target == base or base in target.parents:
            return True
    native = _resolved(native_model_dir())
    return target == native or native in target.parents


_FIXED_VALUE_SIZES = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}


def _read_gguf_string(f) -> str:
    length = struct.unpack("<Q", f.read(8))[0]
    return f.read(length).decode("utf-8", "replace")


def _skip_gguf_value(f, value_type: int) -> None:
    if value_type == 8:
        length = struct.unpack("<Q", f.read(8))[0]
        f.seek(length, os.SEEK_CUR)
        return
    if value_type == 9:
        item_type = struct.unpack("<I", f.read(4))[0]
        count = struct.unpack("<Q", f.read(8))[0]
        if item_type == 8:
            for _ in range(count):
                length = struct.unpack("<Q", f.read(8))[0]
                f.seek(length, os.SEEK_CUR)
            return
        size = _FIXED_VALUE_SIZES.get(item_type)
        if size is not None:
            f.seek(size * count, os.SEEK_CUR)
            return
        for _ in range(count):
            _skip_gguf_value(f, item_type)
        return
    size = _FIXED_VALUE_SIZES.get(value_type)
    if size is None:
        raise ValueError("unknown GGUF value type")
    f.seek(size, os.SEEK_CUR)


def _gguf_tensor_names(path: Path) -> set[str] | None:
    """Read only the GGUF header and return tensor names; None if unreadable."""
    try:
        with open(path, "rb") as f:
            if f.read(4) != b"GGUF":
                return None
            version = struct.unpack("<I", f.read(4))[0]
            if version not in (2, 3):
                return None
            tensor_count, kv_count = struct.unpack("<QQ", f.read(16))
            if tensor_count > 100_000 or kv_count > 10_000:
                return None
            for _ in range(kv_count):
                _read_gguf_string(f)
                value_type = struct.unpack("<I", f.read(4))[0]
                _skip_gguf_value(f, value_type)
            names: set[str] = set()
            for _ in range(tensor_count):
                name = _read_gguf_string(f)
                n_dims = struct.unpack("<I", f.read(4))[0]
                f.seek(8 * n_dims + 4 + 8, os.SEEK_CUR)
                names.add(name)
            return names
    except (OSError, ValueError, struct.error):
        return None


def _model_gguf_files(record: dict[str, Any]) -> list[Path]:
    path = Path(record["path"])
    entry = Path(record.get("entry") or path)
    if path.is_dir():
        files = sorted(path.glob("*.gguf"))
        return [item for item in files if item.is_file()]
    if int(record.get("shards") or 1) > 1:
        match = SHARD_RE.match(entry.name)
        if match:
            files = sorted(entry.parent.glob(f"{match.group(1)}-*-of-*.gguf"))
            if files:
                return [item for item in files if item.is_file()]
    return [entry] if entry.is_file() else []


def _needs_ple(record: dict[str, Any]) -> bool:
    files = _model_gguf_files(record)
    valid = False
    names: set[str] = set()
    for item in files:
        found = _gguf_tensor_names(item)
        if found is not None:
            valid = True
            names.update(found)
    if not valid:
        return "fable" in str(record.get("name") or "").lower()
    return PLE_TENSOR not in names


def _has_mtp(record: dict[str, Any]) -> bool:
    """Whether the GGUF embeds a Qwen4 MTP/nextn draft head."""
    for item in _model_gguf_files(record):
        names = _gguf_tensor_names(item)
        if not names:
            continue
        for name in names:
            low = name.lower()
            if "nextn" in low or low.startswith("mtp.") or ".mtp." in low:
                return True
    return False


def _find_ple_file() -> Path | None:
    override = os.environ.get("THOR_PLE_FILE", "").strip()
    if override and Path(override).is_file():
        return _resolved(Path(override))
    candidates: list[Path] = []
    seen: set[str] = set()
    for root in roots():
        if not root.is_dir():
            continue
        try:
            paths = sorted(root.rglob("*"), key=lambda item: str(item).lower())
        except OSError:
            continue
        for path in paths:
            if not path.is_file() or path.suffix.lower() not in {".gguf", ".gguf_file"}:
                continue
            if not _is_companion(path.name):
                continue
            resolved = _resolved(path)
            key = str(resolved)
            if key in seen:
                continue
            seen.add(key)
            candidates.append(resolved)
    if not candidates:
        return None
    candidates.sort(key=lambda item: (0 if "engram" in item.name.lower() else 1, str(item).lower()))
    return candidates[0]


def _write_selection_env(item: dict[str, Any]) -> None:
    path = selection_path()
    parent = path.parent
    if not parent.is_dir():
        if not os.environ.get("THOR_MODEL_SELECTION"):
            return
        parent.mkdir(parents=True, exist_ok=True)
    profile = item.get("profile")
    if not isinstance(profile, dict):
        profile = default_profile(item)
    runtime = profile.get("runtime") if isinstance(profile.get("runtime"), dict) else {}
    options = (
        profile.get("model_options") if isinstance(profile.get("model_options"), dict) else {}
    )
    engine = str(item.get("engine") or profile.get("engine") or _engine_for_kind(item["kind"]))

    def runtime_value(key: str) -> Any:
        value = runtime.get(key)
        return RUNTIME_DEFAULTS.get(key) if value is None else value

    def option_value(key: str) -> Any:
        value = options.get(key)
        return OPTION_DEFAULTS.get(key) if value is None else value

    lines = [
        "# Managed by /api/ui/models/default; consumed by engine/serve.sh.",
        f"THOR_SELECTED_ENGINE={shlex.quote(engine)}",
        f"THOR_SELECTED_KIND={shlex.quote(str(item['kind']))}",
        f"THOR_SELECTED_MODEL={shlex.quote(str(item['path']))}",
        f"THOR_SELECTED_ENTRY={shlex.quote(str(item['entry']))}",
    ]
    if engine == "pico":
        dflash = options.get("dflash2", "auto")
        dflash_dir = ""
        if dflash not in ("", None, "off", False, "0", 0):
            if isinstance(dflash, str) and dflash not in ("auto", "on", "1", "true"):
                if Path(dflash).is_dir():
                    dflash_dir = str(_resolved(Path(dflash)))
            if not dflash_dir:
                dflash_dir = _find_dflash2_dir(Path(str(item["path"])))
            lines.append(f"THOR_SELECTED_DFLASH2_DIR={shlex.quote(dflash_dir)}")
    lines.extend(
        [
            f"THOR_SELECTED_DENSE_DTYPE={shlex.quote(str(runtime_value('dense_dtype')))}",
            f"THOR_SELECTED_KV_DTYPE={shlex.quote(str(runtime_value('kv_dtype')))}",
            f"THOR_SELECTED_MAX_CONTEXT={shlex.quote(str(runtime_value('max_context')))}",
            f"THOR_SELECTED_MAX_SLOTS={shlex.quote(str(runtime_value('max_slots')))}",
            *(
                [f"THOR_SELECTED_PLE_CACHE_MB={shlex.quote(str(runtime_value('ple_cache_mb')))}"]
                if engine == "pico"
                else []
            ),
            f"THOR_SELECTED_KV_RAM_CACHE_GB={shlex.quote(str(runtime_value('kv_ram_cache_gb')))}",
            f"THOR_SELECTED_GPU_LAYERS={shlex.quote(str(runtime_value('gpu_layers')))}",
            f"THOR_SELECTED_FLASH_ATTN={shlex.quote(str(runtime_value('flash_attn')))}",
            f"THOR_SELECTED_CACHE_TYPE_K={shlex.quote(str(runtime_value('cache_type_k')))}",
            f"THOR_SELECTED_CACHE_TYPE_V={shlex.quote(str(runtime_value('cache_type_v')))}",
            f"THOR_SELECTED_THREADS={shlex.quote(str(runtime_value('threads')))}",
            f"THOR_SELECTED_BATCH_SIZE={shlex.quote(str(runtime_value('batch_size')))}",
            f"THOR_SELECTED_UBATCH_SIZE={shlex.quote(str(runtime_value('ubatch_size')))}",
        ]
    )
    if engine != "pico":
        ple = option_value("ple") or item.get("ple") or ""
        if ple:
            lines.append(f"THOR_SELECTED_PLE={shlex.quote(str(ple))}")
        lines.append(f"THOR_SELECTED_MTP={'1' if option_value('mtp') else '0'}")
    lines.extend(
        [
            f"THOR_SELECTED_MTP_N_MAX={shlex.quote(str(option_value('mtp_n_max')))}",
            f"THOR_SELECTED_LOAD_MODE={shlex.quote(str(option_value('load_mode')))}",
            f"THOR_SELECTED_LAZY_MODE={shlex.quote(str(option_value('lazy_mode')))}",
            f"THOR_SELECTED_OVERRIDE_TENSOR={shlex.quote(str(option_value('override_tensor')))}",
        ]
    )
    temp = path.with_name(path.name + ".tmp")
    temp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        os.chmod(temp, 0o644)
    except OSError:
        pass
    os.replace(temp, path)


def _row_after_update(record_id: int):
    return db.one("SELECT * FROM model_records WHERE id = ?", (record_id,))


def sync_engine_runtime(values: dict[str, Any]) -> dict[str, Any] | None:
    """Persist shared runtime settings into the selected profile and rewrite model.env."""
    db.init()
    row = db.one(
        """
        SELECT m.* FROM model_selection s
        JOIN model_records m ON m.id = s.model_id
        WHERE s.id = 1
        """
    )
    if row is None or not _available(row):
        return None
    record = {
        "kind": row["kind"],
        "name": row["name"],
        "path": row["model_path"],
        "entry": row["entry_path"],
        "root": row["root"],
        "engine": row["engine"] or _engine_for_kind(row["kind"]),
        "shards": row["shards"],
    }
    existing = _parse_profile(row["profile_json"])
    profile = default_profile(record, existing=existing)
    runtime = dict(profile.get("runtime") or {})
    for key, value in values.items():
        target = ENGINE_RUNTIME_MAP.get(key)
        if target is not None and value is not None:
            runtime[target] = value
    profile["runtime"] = runtime
    profile["engine"] = record["engine"]

    def op(conn) -> None:
        conn.execute(
            "UPDATE model_records SET engine = ?, profile_json = ?, updated_at = ? WHERE id = ?",
            (record["engine"], json.dumps(profile, ensure_ascii=False), db.now(), row["id"]),
        )

    db.write(op)
    updated = _row_after_update(row["id"])
    public = _public(updated) if updated is not None else {
        **record,
        "kind": record["kind"],
        "entry": record["entry"],
        "path": record["path"],
        "profile": profile,
    }
    _write_selection_env(public)
    return public


def _write_default_pointer(item: dict[str, Any]) -> None:
    root = legacy_root()
    if not root.is_dir():
        if not os.environ.get("THOR_MODELS_ROOT"):
            return
        root.mkdir(parents=True, exist_ok=True)
    temp = root / ".default.path.tmp"
    temp.write_text(item["path"], encoding="utf-8")
    os.replace(temp, root / "default.path")


def select_model(path: str, kind: str | None = None) -> dict[str, Any]:
    db.init()
    raw = str(path or "").strip()
    if not raw:
        raise ModelError(400, "模型路径无效")
    try:
        target = _resolved(Path(raw))
    except OSError:
        raise ModelError(400, "模型路径无效") from None
    records = list_models()
    candidate = None
    for record in records:
        if kind and record["kind"] != kind:
            continue
        item_path = _resolved(Path(record["path"]))
        item_entry = _resolved(Path(record["entry"]))
        if target == item_path or target == item_entry:
            candidate = record
            break
    if candidate is None:
        if not _inside_roots(target):
            raise ModelError(400, "模型路径必须位于模型目录内")
        if not Path(raw).exists():
            raise ModelError(404, "模型路径不存在")
        raise ModelError(400, "该路径下没有 .gguf 模型")
    candidate["mtp"] = False
    if candidate["kind"] == "gguf":
        if _needs_ple(candidate):
            ple = _find_ple_file()
            if ple is None:
                raise ModelError(
                    400,
                    "该 GGUF 模型缺少 per_layer_token_embd.weight,请在模型目录放置对应的 PLE/engram 文件",
                )
            candidate["ple"] = str(ple)
        else:
            candidate["ple"] = ""
        candidate["mtp"] = _has_mtp(candidate)
    elif candidate["kind"] == "nvfp4":
        directory = Path(candidate["path"])
        if not (directory / "config.json").is_file():
            raise ModelError(400, "NVFP4 模型目录缺少 config.json")
        if not (
            (directory / "model.safetensors.index.json").is_file()
            or (directory / "model.safetensors").is_file()
        ):
            raise ModelError(400, "NVFP4 模型目录缺少 model.safetensors 或 index")
    engine = str(candidate.get("engine") or _engine_for_kind(candidate["kind"]))
    row = db.one("SELECT profile_json FROM model_records WHERE id = ?", (candidate["id"],))
    existing = _parse_profile(row["profile_json"]) if row is not None else None
    profile = default_profile(candidate, existing=existing)
    profile["engine"] = engine
    if candidate["kind"] == "gguf":
        profile["model_options"]["ple"] = candidate["ple"]
        profile["model_options"]["mtp"] = bool(candidate["mtp"])
    candidate["engine"] = engine
    candidate["profile"] = profile
    stamp = db.now()

    def op(conn) -> None:
        conn.execute(
            """
            INSERT INTO model_selection (id, model_id, selected_at)
            VALUES (1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
              model_id = excluded.model_id,
              selected_at = excluded.selected_at
            """,
            (candidate["id"], stamp),
        )
        conn.execute(
            """
            UPDATE model_records
            SET last_selected_at = ?, engine = ?, profile_json = ?
            WHERE id = ?
            """,
            (stamp, engine, json.dumps(profile, ensure_ascii=False), candidate["id"]),
        )

    db.write(op)
    try:
        _write_selection_env(candidate)
        _write_default_pointer(candidate)
    except OSError as exc:
        raise ModelError(500, f"写入默认模型失败：{exc}") from None
    return candidate

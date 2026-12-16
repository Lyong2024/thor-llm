"""Model registry profiles, NVFP4 discovery, DB migration and engine config sync."""

import json
import os
import sqlite3
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cryptography.fernet import Fernet

TESTS_DIR = Path(__file__).resolve().parent
GATEWAY_ROOT = TESTS_DIR.parent
if str(GATEWAY_ROOT) not in sys.path:
    sys.path.insert(0, str(GATEWAY_ROOT))

_TMP = tempfile.TemporaryDirectory(prefix="thor-model-profiles-test-")
_DB_PATH = Path(_TMP.name) / "state.sqlite"
_SECRET_PATH = Path(_TMP.name) / "secret.key"
_SECRET_PATH.write_bytes(Fernet.generate_key())

_ENV_KEYS = (
    "THOR_DB",
    "THOR_SECRET",
    "THOR_ENGINE_URL",
    "THOR_UI_DIR",
    "THOR_TEMPLATES_DIR",
    "THOR_DISABLE_SAMPLER",
    "THOR_ENGINE_WEB",
)
_OUR_ENV = {
    "THOR_DB": str(_DB_PATH),
    "THOR_SECRET": str(_SECRET_PATH),
    "THOR_ENGINE_URL": "http://127.0.0.1:1",
    "THOR_UI_DIR": str(GATEWAY_ROOT / "static" / "ui"),
    "THOR_TEMPLATES_DIR": str(GATEWAY_ROOT / "templates"),
    "THOR_ENGINE_WEB": str(GATEWAY_ROOT / "engine" / "web"),
    "THOR_DISABLE_SAMPLER": "1",
}
_PREVIOUS_ENV = {}

if "app" not in sys.modules:
    os.environ.update(_OUR_ENV)

import app as gateway_app  # noqa: E402
import db  # noqa: E402
import model_registry  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_CLIENT = None

_CLEAN_TABLES = (
    "messages",
    "conversations",
    "providers",
    "search_configs",
    "settings",
    "api_keys",
    "sessions",
    "request_log",
    "metrics_samples",
    "user_roles",
    "users",
    "config",
    "model_selection",
    "model_records",
)


def setUpModule():
    global _CLIENT
    _PREVIOUS_ENV.update({key: os.environ.get(key) for key in _ENV_KEYS})
    os.environ.update(_OUR_ENV)
    db.init()
    _CLIENT = TestClient(gateway_app.app)
    _CLIENT.__enter__()


def tearDownModule():
    if _CLIENT is not None:
        _CLIENT.__exit__(None, None, None)
    for key in _ENV_KEYS:
        previous = _PREVIOUS_ENV.get(key)
        if previous is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = previous
    try:
        _TMP.cleanup()
    except OSError:
        pass


def _write_gguf_stub(path: Path, tensor_names: list[str]) -> None:
    with open(path, "wb") as f:
        f.write(b"GGUF")
        f.write(struct.pack("<I", 3))
        f.write(struct.pack("<QQ", len(tensor_names), 0))
        for name in tensor_names:
            raw = name.encode("utf-8")
            f.write(struct.pack("<Q", len(raw)))
            f.write(raw)
            f.write(struct.pack("<I", 1))
            f.write(struct.pack("<Q", 16))
            f.write(struct.pack("<I", 0))
            f.write(struct.pack("<Q", 0))


def _write_nvfp4_dir(
    directory: Path,
    *,
    architectures: list[str],
    extra_config: dict | None = None,
    shards: tuple[str, ...] = ("model.safetensors",),
) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    config = {"architectures": architectures}
    if extra_config:
        config.update(extra_config)
    (directory / "config.json").write_text(json.dumps(config), encoding="utf-8")
    if len(shards) == 1 and shards[0] == "model.safetensors":
        (directory / "model.safetensors").write_bytes(b"safetensors")
        return
    weight_map = {}
    for index, shard in enumerate(shards):
        (directory / shard).write_bytes(b"x" * (10 + index))
        weight_map[f"tensor.{index}"] = shard
    (directory / "model.safetensors.index.json").write_text(
        json.dumps({"metadata": {}, "weight_map": weight_map}), encoding="utf-8"
    )


class _ProfileTestCase(unittest.TestCase):
    def setUp(self):
        self.client = _CLIENT
        self.client.cookies.clear()
        conn = sqlite3.connect(os.environ["THOR_DB"], timeout=5)
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            for table in _CLEAN_TABLES:
                try:
                    conn.execute("DELETE FROM %s" % table)
                except sqlite3.OperationalError:
                    pass
            conn.commit()
        finally:
            conn.close()

    def _login_admin(self, username="admin", password="admin-pass-1"):
        response = self.client.post("/api/ui/setup", json={"username": username, "password": password})
        self.assertIn(response.status_code, (200, 201), response.text)
        response = self.client.post("/api/ui/login", json={"username": username, "password": password})
        self.assertEqual(response.status_code, 200, response.text)


class DbMigrationTests(unittest.TestCase):
    def test_model_records_migration_adds_engine_and_profile_json_idempotently(self):
        with tempfile.TemporaryDirectory(prefix="thor-migrate-") as tmp:
            path = Path(tmp) / "old.sqlite"
            conn = sqlite3.connect(path)
            conn.executescript(
                """
                CREATE TABLE model_records (
                  id INTEGER PRIMARY KEY,
                  kind TEXT NOT NULL DEFAULT 'gguf',
                  name TEXT NOT NULL,
                  model_path TEXT NOT NULL,
                  entry_path TEXT NOT NULL,
                  root TEXT NOT NULL DEFAULT '',
                  size_bytes INTEGER NOT NULL DEFAULT 0,
                  shards INTEGER NOT NULL DEFAULT 1,
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL,
                  last_selected_at TEXT,
                  UNIQUE (kind, model_path)
                );
                INSERT INTO model_records
                  (kind, name, model_path, entry_path, root, size_bytes, shards, created_at, updated_at)
                VALUES ('gguf', 'Legacy', '/old/model.gguf', '/old/model.gguf', '/old', 5, 1, 't0', 't0');
                """
            )
            conn.commit()
            conn.close()
            with mock.patch.dict(os.environ, {"THOR_DB": str(path)}):
                db.init()
                first = {row["name"] for row in db.rows("PRAGMA table_info(model_records)")}
                self.assertIn("engine", first)
                self.assertIn("profile_json", first)
                legacy = db.one("SELECT * FROM model_records WHERE name = 'Legacy'")
                self.assertEqual(legacy["engine"], "")
                self.assertEqual(legacy["profile_json"], "{}")
                db.init()
                row = db.one("SELECT name FROM model_records WHERE name = 'Legacy'")
                self.assertEqual(row["name"], "Legacy")
            # Drop the cached connection to the temp file before Windows cleanup.
            db.init()


class DefaultProfileTests(unittest.TestCase):
    def test_pico_and_llama_cpp_defaults_and_custom_preservation(self):
        pico = model_registry.default_profile({"kind": "nvfp4", "name": "Merged", "path": "/x"})
        self.assertEqual(pico["engine"], "pico")
        self.assertEqual(pico["runtime"]["dense_dtype"], "fp8")
        self.assertEqual(pico["runtime"]["kv_dtype"], "fp8")
        self.assertEqual(pico["runtime"]["max_context"], 262144)
        self.assertEqual(pico["runtime"]["max_slots"], 1)
        self.assertEqual(pico["runtime"]["ple_cache_mb"], 2048)
        self.assertEqual(pico["runtime"]["kv_ram_cache_gb"], 0)
        self.assertEqual(pico["model_options"]["dflash2"], "auto")
        self.assertEqual(pico["model_options"]["load_mode"], "mmap")
        self.assertEqual(pico["model_options"]["lazy_mode"], "on")
        self.assertEqual(
            pico["model_options"]["override_tensor"], "per_layer_token_embd=CPU"
        )

        gguf = model_registry.default_profile(
            {
                "kind": "gguf",
                "name": "Fable",
                "path": "/missing/Fable.gguf",
                "ple": "/models/engram.gguf_file",
                "mtp": True,
            }
        )
        self.assertEqual(gguf["engine"], "llama_cpp")
        self.assertEqual(gguf["runtime"]["gpu_layers"], 999)
        self.assertEqual(gguf["runtime"]["flash_attn"], "on")
        self.assertEqual(gguf["runtime"]["cache_type_k"], "q4_0")
        self.assertEqual(gguf["runtime"]["cache_type_v"], "q4_0")
        self.assertEqual(gguf["runtime"]["threads"], 8)
        self.assertEqual(gguf["runtime"]["batch_size"], 512)
        self.assertEqual(gguf["runtime"]["ubatch_size"], 512)
        options = gguf["model_options"]
        self.assertEqual(options["ple"], "/models/engram.gguf_file")
        self.assertTrue(options["mtp"])
        self.assertEqual(options["mtp_n_max"], 2)
        self.assertEqual(options["load_mode"], "mmap")
        self.assertEqual(options["lazy_mode"], "on")
        self.assertEqual(options["override_tensor"], "per_layer_token_embd=CPU")

        merged = model_registry.default_profile(
            {"kind": "gguf", "name": "Custom", "path": "/missing/Custom.gguf", "mtp": False},
            existing={
                "runtime": {"threads": 16, "max_context": 131072},
                "model_options": {"load_mode": "none", "extra_args": ["--foo"]},
            },
        )
        self.assertEqual(merged["runtime"]["threads"], 16)
        self.assertEqual(merged["runtime"]["max_context"], 131072)
        self.assertEqual(merged["runtime"]["batch_size"], 512)
        self.assertEqual(merged["model_options"]["load_mode"], "none")
        self.assertEqual(merged["model_options"]["extra_args"], ["--foo"])
        self.assertEqual(merged["model_options"]["mtp_n_max"], 2)


class DiscoveryAndSelectionTests(_ProfileTestCase):
    def _fixture(self, base: Path):
        native_root = base / "pico-models"
        base_dir = native_root / "Qwen4-35B-A3B-NVFP4"
        _write_nvfp4_dir(base_dir, architectures=["Qwen4MoeForConditionalGeneration"])
        merged_dir = native_root / "Qwen4-35B-A3B-Fable-5-NVFP4"
        _write_nvfp4_dir(
            merged_dir,
            architectures=["Qwen4MoeForConditionalGeneration"],
            extra_config={"quantization_config": {"quant_method": "nvfp4"}},
            shards=(
                "aaa-fable-lora-merged-dense.safetensors",
                "model-00001-of-00001.safetensors",
            ),
        )
        draft = native_root / "Qwen4-35B-A3B-DFlash2-Agent"
        _write_nvfp4_dir(draft, architectures=["DFlash2DraftModel"])
        _write_nvfp4_dir(native_root / "Qwen4-35B-A3B-Dflash2", architectures=["DFlash2DraftModel"])
        _write_nvfp4_dir(native_root / "unrelated", architectures=["LlamaForCausalLM"])
        empty = native_root / "empty-model"
        empty.mkdir()
        (empty / "config.json").write_text(
            json.dumps({"architectures": ["Qwen4MoeForConditionalGeneration"]}), encoding="utf-8"
        )

        gguf_root = base / "models"
        gguf_root.mkdir()
        fable = gguf_root / "Fable-Test-Q8_0.gguf"
        _write_gguf_stub(fable, ["blk.40.nextn.eh_proj.weight"])
        engram = gguf_root / "Qwen4-35B-A3B-engram-Test-IQ4_NL.gguf_file"
        engram.write_bytes(b"engram")
        selection = base / "config" / "model.env"
        env = {
            "THOR_MODEL_ROOTS": str(gguf_root),
            "THOR_MODELS_ROOT": str(gguf_root),
            "THOR_NATIVE_MODEL_ROOTS": str(native_root),
            "THOR_MODEL_DIR": str(merged_dir),
            "THOR_MODEL_SELECTION": str(selection),
            "THOR_ENGINE_ENV": str(base / "config" / "engine.env"),
            "THOR_ENGINE_RESTART_DISABLED": "1",
        }
        return native_root, merged_dir, gguf_root, fable, engram, selection, env

    def test_nvfp4_multidir_discovery_excludes_draft_and_lists_profiles(self):
        self._login_admin()
        with tempfile.TemporaryDirectory(prefix="thor-disc-") as tmp:
            base = Path(tmp)
            _, merged_dir, _, fable, engram, selection, env = self._fixture(base)
            with mock.patch.dict(os.environ, env), mock.patch.object(
                gateway_app, "_engine_running_path", return_value=""
            ):
                response = self.client.get("/api/ui/models")
                self.assertEqual(response.status_code, 200, response.text)
                payload = response.json()
                items = {item["name"]: item for item in payload["models"]}
                self.assertIn("Qwen4-35B-A3B-NVFP4", items)
                self.assertIn("Qwen4-35B-A3B-Fable-5-NVFP4", items)
                self.assertIn("Fable-Test-Q8_0", items)
                self.assertNotIn("Qwen4-35B-A3B-DFlash2-Agent", items)
                self.assertNotIn("Qwen4-35B-A3B-Dflash2", items)
                self.assertNotIn("unrelated", items)
                self.assertNotIn("empty-model", items)
                self.assertEqual(items["Qwen4-35B-A3B-Fable-5-NVFP4"]["engine"], "pico")
                self.assertEqual(items["Qwen4-35B-A3B-Fable-5-NVFP4"]["kind"], "nvfp4")
                self.assertEqual(items["Qwen4-35B-A3B-Fable-5-NVFP4"]["shards"], 2)
                self.assertEqual(items["Fable-Test-Q8_0"]["engine"], "llama_cpp")
                self.assertEqual(items["Fable-Test-Q8_0"]["kind"], "gguf")
                pico_profile = items["Qwen4-35B-A3B-Fable-5-NVFP4"]["profile"]
                self.assertEqual(pico_profile["engine"], "pico")
                self.assertEqual(pico_profile["runtime"]["max_context"], 262144)
                gguf_profile = items["Fable-Test-Q8_0"]["profile"]
                self.assertEqual(gguf_profile["engine"], "llama_cpp")
                self.assertTrue(gguf_profile["model_options"]["mtp"])
                self.assertEqual(
                    gguf_profile["model_options"]["ple"], str(engram.resolve())
                )

                rows = db.rows(
                    "SELECT kind, name, engine, profile_json FROM model_records ORDER BY id"
                )
                by_name = {row["name"]: row for row in rows}
                stored = json.loads(by_name["Qwen4-35B-A3B-Fable-5-NVFP4"]["profile_json"])
                self.assertEqual(stored["runtime"]["dense_dtype"], "fp8")
                self.assertEqual(by_name["Fable-Test-Q8_0"]["engine"], "llama_cpp")
                stored_gguf = json.loads(by_name["Fable-Test-Q8_0"]["profile_json"])
                self.assertEqual(
                    stored_gguf["model_options"]["ple"], str(engram.resolve())
                )
                self.assertTrue(stored_gguf["model_options"]["mtp"])

                stored = json.loads(by_name["Qwen4-35B-A3B-Fable-5-NVFP4"]["profile_json"])
                stored["runtime"]["threads"] = 12
                db.write(
                    lambda conn: conn.execute(
                        "UPDATE model_records SET profile_json = ? WHERE name = ?",
                        (json.dumps(stored), "Qwen4-35B-A3B-Fable-5-NVFP4"),
                    )
                )
                listed = self.client.get("/api/ui/models").json()["models"]
                refreshed = {item["name"]: item for item in listed}
                self.assertEqual(
                    refreshed["Qwen4-35B-A3B-Fable-5-NVFP4"]["profile"]["runtime"]["threads"], 12
                )

                chosen = self.client.put(
                    "/api/ui/models/default",
                    json={"path": str(merged_dir), "kind": "nvfp4"},
                )
                self.assertEqual(chosen.status_code, 200, chosen.text)
                body = chosen.json()
                self.assertEqual(body["engine"], "pico")
                self.assertEqual(body["profile"]["engine"], "pico")
                self.assertEqual(body["profile"]["model_options"]["dflash2"], "auto")
                self.assertEqual(
                    body["profile"]["runtime"]["threads"], 12, "custom profile runtime preserved"
                )
                text = selection.read_text(encoding="utf-8")
                self.assertIn("THOR_SELECTED_ENGINE=pico", text)
                self.assertIn("THOR_SELECTED_KIND=nvfp4", text)
                self.assertIn(str(merged_dir.resolve()), text)
                self.assertIn("THOR_SELECTED_DENSE_DTYPE=fp8", text)
                self.assertIn("THOR_SELECTED_KV_DTYPE=fp8", text)
                self.assertIn("THOR_SELECTED_MAX_CONTEXT=262144", text)
                self.assertIn("THOR_SELECTED_MAX_SLOTS=1", text)
                self.assertIn("THOR_SELECTED_PLE_CACHE_MB=2048", text)
                self.assertIn("THOR_SELECTED_KV_RAM_CACHE_GB=0", text)
                self.assertIn("THOR_SELECTED_DFLASH2_DIR=", text)
                self.assertIn("Qwen4-35B-A3B-DFlash2-Agent", text)
                pointer = (Path(env["THOR_MODELS_ROOT"]) / "default.path").read_text(
                    encoding="utf-8"
                )
                self.assertEqual(Path(pointer).resolve(), merged_dir.resolve())

                fable.unlink()
                hidden = self.client.get("/api/ui/models").json()
                self.assertNotIn("Fable-Test-Q8_0", {item["name"] for item in hidden["models"]})
                history = db.rows("SELECT name FROM model_records WHERE name = 'Fable-Test-Q8_0'")
                self.assertEqual(len(history), 1)

    def test_gguf_without_ple_keeps_empty_profile_and_select_rejects(self):
        self._login_admin()
        with tempfile.TemporaryDirectory(prefix="thor-nople-") as tmp:
            base = Path(tmp)
            gguf_root = base / "models"
            gguf_root.mkdir()
            fable = gguf_root / "Fable-NoPle-Q8_0.gguf"
            _write_gguf_stub(fable, ["blk.40.nextn.eh_proj.weight"])
            env = {
                "THOR_MODEL_ROOTS": str(gguf_root),
                "THOR_MODELS_ROOT": str(gguf_root),
                "THOR_NATIVE_MODEL_ROOTS": str(base / "no-native"),
                "THOR_MODEL_DIR": str(base / "no-native" / "model"),
                "THOR_MODEL_SELECTION": str(base / "config" / "model.env"),
                "THOR_ENGINE_ENV": str(base / "config" / "engine.env"),
                "THOR_ENGINE_RESTART_DISABLED": "1",
            }
            with mock.patch.dict(os.environ, env), mock.patch.object(
                gateway_app, "_engine_running_path", return_value=""
            ):
                listed = self.client.get("/api/ui/models")
                self.assertEqual(listed.status_code, 200, listed.text)
                items = {item["name"]: item for item in listed.json()["models"]}
                profile = items["Fable-NoPle-Q8_0"]["profile"]
                self.assertEqual(profile["model_options"]["ple"], "")
                self.assertTrue(profile["model_options"]["mtp"])
                row = db.one(
                    "SELECT profile_json FROM model_records WHERE name = 'Fable-NoPle-Q8_0'"
                )
                stored = json.loads(row["profile_json"])
                self.assertEqual(stored["model_options"]["ple"], "")
                self.assertTrue(stored["model_options"]["mtp"])
                rejected = self.client.put(
                    "/api/ui/models/default",
                    json={"path": str(fable), "kind": "gguf"},
                )
                self.assertEqual(rejected.status_code, 400, rejected.text)
                self.assertIn("per_layer_token_embd", rejected.text)

    def test_gguf_selection_writes_full_env_and_engine_config_syncs_profile(self):
        self._login_admin()
        with tempfile.TemporaryDirectory(prefix="thor-sel-") as tmp:
            base = Path(tmp)
            _, _, _, fable, engram, selection, env = self._fixture(base)
            with mock.patch.dict(os.environ, env), mock.patch.object(
                gateway_app, "_engine_running_path", return_value=""
            ):
                chosen = self.client.put(
                    "/api/ui/models/default",
                    json={"path": str(fable), "kind": "gguf"},
                )
                self.assertEqual(chosen.status_code, 200, chosen.text)
                body = chosen.json()
                self.assertEqual(body["engine"], "llama_cpp")
                profile = body["profile"]
                self.assertEqual(profile["engine"], "llama_cpp")
                self.assertEqual(profile["runtime"]["gpu_layers"], 999)
                self.assertEqual(profile["model_options"]["ple"], str(engram.resolve()))
                self.assertTrue(profile["model_options"]["mtp"])
                self.assertEqual(profile["model_options"]["mtp_n_max"], 2)
                self.assertEqual(profile["model_options"]["load_mode"], "mmap")

                text = selection.read_text(encoding="utf-8")
                for needle in (
                    "THOR_SELECTED_ENGINE=llama_cpp",
                    "THOR_SELECTED_KIND=gguf",
                    str(fable.resolve()),
                    "THOR_SELECTED_PLE=",
                    str(engram.resolve()),
                    "THOR_SELECTED_MTP=1",
                    "THOR_SELECTED_MTP_N_MAX=2",
                    "THOR_SELECTED_LOAD_MODE=mmap",
                    "THOR_SELECTED_LAZY_MODE=on",
                    "THOR_SELECTED_OVERRIDE_TENSOR=per_layer_token_embd=CPU",
                    "THOR_SELECTED_GPU_LAYERS=999",
                    "THOR_SELECTED_FLASH_ATTN=on",
                    "THOR_SELECTED_CACHE_TYPE_K=q4_0",
                    "THOR_SELECTED_CACHE_TYPE_V=q4_0",
                    "THOR_SELECTED_THREADS=8",
                    "THOR_SELECTED_BATCH_SIZE=512",
                    "THOR_SELECTED_UBATCH_SIZE=512",
                ):
                    self.assertIn(needle, text)

                updated = self.client.put(
                    "/api/ui/engine/config",
                    json={
                        "context_size": 65536,
                        "parallel_slots": 2,
                        "threads": 4,
                        "flash_attention": "off",
                        "kv_dtype": "bf16",
                        "kv_ram_cache_gb": 1.5,
                    },
                )
                self.assertEqual(updated.status_code, 200, updated.text)
                self.assertTrue(updated.json()["ok"])
                engine_env = Path(env["THOR_ENGINE_ENV"]).read_text(encoding="utf-8")
                self.assertIn("THOR_MAX_CONTEXT=65536", engine_env)
                self.assertTrue(Path(env["THOR_ENGINE_ENV"]).is_file())

                selection_text = selection.read_text(encoding="utf-8")
                self.assertIn("THOR_SELECTED_MAX_CONTEXT=65536", selection_text)
                self.assertIn("THOR_SELECTED_MAX_SLOTS=2", selection_text)
                self.assertIn("THOR_SELECTED_THREADS=4", selection_text)
                self.assertIn("THOR_SELECTED_FLASH_ATTN=off", selection_text)
                self.assertIn("THOR_SELECTED_MTP=1", selection_text)
                self.assertIn("THOR_SELECTED_PLE=", selection_text)

                row = db.one(
                    "SELECT profile_json FROM model_records WHERE name = 'Fable-Test-Q8_0'"
                )
                stored = json.loads(row["profile_json"])
                self.assertEqual(stored["runtime"]["max_context"], 65536)
                self.assertEqual(stored["runtime"]["max_slots"], 2)
                self.assertEqual(stored["runtime"]["threads"], 4)
                self.assertEqual(stored["runtime"]["flash_attn"], "off")
                self.assertEqual(stored["model_options"]["ple"], str(engram.resolve()))
                self.assertTrue(stored["model_options"]["mtp"])
                self.assertEqual(
                    self.client.get("/api/ui/engine/config").status_code, 200
                )
                self.assertIn(
                    "THOR_SELECTED_MAX_CONTEXT=65536",
                    selection.read_text(encoding="utf-8"),
                )

                engram.unlink()
                missing_ple = self.client.put(
                    "/api/ui/models/default",
                    json={"path": str(fable), "kind": "gguf"},
                )
                self.assertEqual(missing_ple.status_code, 400, missing_ple.text)
                self.assertIn("per_layer_token_embd", missing_ple.text)


if __name__ == "__main__":
    unittest.main()

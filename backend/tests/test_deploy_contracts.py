"""Deployment unit, launcher, hugepage, restore, and persistence contracts."""

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND = REPO_ROOT / "backend"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _unit_lines(path: Path) -> list[str]:
    return [line.strip() for line in _read(path).splitlines() if line.strip() and not line.strip().startswith("#")]


class DeploymentUnitContractTests(unittest.TestCase):
    def test_only_thor_engine_and_thor_llm_units_ship(self):
        units_dir = BACKEND / "deploy" / "units"
        names = sorted(path.name for path in units_dir.iterdir() if path.is_file())
        self.assertEqual(names, ["thor-engine.service", "thor-llm.service"])
        self.assertFalse((units_dir / "thor-caddy.service").exists())

    def test_no_caddyfile_or_thor_caddy_unit_in_tree(self):
        for path in REPO_ROOT.rglob("Caddyfile"):
            self.assertNotIn("node_modules", path.parts, "unexpected Caddyfile: %s" % path)
            self.fail("unexpected Caddyfile in tree: %s" % path)
        for path in REPO_ROOT.rglob("thor-caddy.service"):
            self.assertNotIn("node_modules", path.parts)
            self.fail("unexpected thor-caddy.service in tree: %s" % path)

    def test_thor_llm_unit_binds_port_80_without_capability_bounding_set(self):
        text = _read(BACKEND / "deploy" / "units" / "thor-llm.service")
        lines = _unit_lines(BACKEND / "deploy" / "units" / "thor-llm.service")
        self.assertIn("User=nvidia", lines)
        self.assertIn("Group=nvidia", lines)
        self.assertIn("Environment=THOR_HOST=0.0.0.0", lines)
        self.assertIn("Environment=THOR_PORT=80", lines)
        self.assertIn("AmbientCapabilities=CAP_NET_BIND_SERVICE", lines)
        self.assertNotIn("CapabilityBoundingSet", text, "bounding set would break sudo/systemctl capability inheritance")
        self.assertFalse(
            any(line.startswith("CapabilityBoundingSet") for line in lines),
            "thor-llm must not bound capabilities",
        )
        self.assertIn("Environment=THOR_ENGINE_URL=http://127.0.0.1:8091", lines)
        self.assertIn("UMask=0077", lines)
        exec_lines = [line for line in lines if line.startswith("ExecStart=")]
        self.assertEqual(len(exec_lines), 1)
        self.assertIn("/usr/bin/python3", exec_lines[0])
        self.assertIn("backend/serve.py", exec_lines[0])
        self.assertIn("After=network-online.target thor-engine.service", lines)
        self.assertIn("Wants=network-online.target", lines)

    def test_thor_engine_unit_uses_dflash2_agent_and_tuned_defaults(self):
        lines = _unit_lines(BACKEND / "deploy" / "units" / "thor-engine.service")
        for expected in (
            "Environment=THOR_MODEL_DIR=/zeekr_data/thor-llm/models/Qwen4-35B-A3B-NVFP4",
            "Environment=THOR_DFLASH2_DIR=/zeekr_data/thor-llm/models/Qwen4-35B-A3B-DFlash2-Agent",
            "Environment=THOR_HUGEPAGES=16384",
            "Environment=THOR_PLE_CACHE_MB=2048",
            "Environment=THOR_HOST=127.0.0.1",
            "Environment=THOR_PORT=8091",
            "Environment=THOR_MAX_SLOTS=1",
            "Environment=THOR_MAX_CONTEXT=262144",
            "ExecStartPre=+/zeekr_data/thor-llm/engine/ensure_hugepages.sh",
            "ExecStart=/zeekr_data/thor-llm/engine/serve.sh",
            "Restart=always",
        ):
            self.assertIn(expected, lines)
        self.assertNotIn("CapabilityBoundingSet", _read(BACKEND / "deploy" / "units" / "thor-engine.service"))

    def test_install_and_rollback_reference_only_the_two_application_units(self):
        install = _read(BACKEND / "deploy" / "install.sh")
        restore = _read(BACKEND / "deploy" / "persist" / "thor-restore.sh")
        for source in (install, restore):
            self.assertIn("for unit in thor-engine thor-llm; do", source)
            self.assertNotRegex(source, r"systemctl\s+enable\s+thor-caddy")
        install_units = re.search(r'for unit in ([^;]+); do\s*\n\s*sed[^\n]*\n(?:[^\n]*\n){0,4}?[^\n]*deploy/units/\$\{unit\}\.service', install)
        self.assertIsNotNone(install_units)
        self.assertEqual(install_units.group(1).split(), ["thor-engine", "thor-llm"])


class EngineScriptContractTests(unittest.TestCase):
    def test_serve_sh_prefers_pico_and_gates_gguf_behind_force_flag(self):
        text = _read(BACKEND / "engine" / "serve.sh")
        self.assertIn('PICO_BIN="${THOR_PICO_BIN:-$ROOT_DIR/build/pico-qwen4}"', text)
        self.assertIn('LLAMA_BIN="${THOR_GGUF_BIN:-$ROOT_DIR/build/thor-engine}"', text)
        self.assertIn('FORCE_GGUF="${THOR_FORCE_GGUF:-0}"', text)
        self.assertIn(
            'if [[ "$FORCE_GGUF" != "1" && -x "$PICO_BIN" && -d "$MODEL_DIR" && -f "$MODEL_DIR/config.json" ]]; then',
            text,
        )
        self.assertIn(
            'if [[ -n "$GGUF" && -f "$GGUF" && -x "$LLAMA_BIN" ]]; then',
            text,
        )
        pico_exec = text.index('exec "$PICO_BIN"')
        llama_exec = text.index('exec "$LLAMA_BIN"')
        self.assertLess(pico_exec, llama_exec, "native pico branch must come before GGUF fallback")
        self.assertIn('OPT_ARGS+=(--dflash2 "$DFLASH2_DIR")', text)
        self.assertIn("GGUF fallback", text)
        self.assertIn("pico-only flags", text)

    def test_engine_selection_honors_engine_env_and_legacy_kind(self):
        serve = _read(BACKEND / "engine" / "serve.sh")
        self.assertIn("THOR_MODEL_SELECTION", serve)
        self.assertIn('SELECTED_ENGINE="${THOR_SELECTED_ENGINE:-}"', serve)
        self.assertIn('ENGINE="$SELECTED_ENGINE"', serve)
        self.assertIn('if [[ "$ENGINE" != "pico" && "$ENGINE" != "llama_cpp" ]]; then', serve)
        self.assertIn('if [[ "$SELECTED_KIND" == "gguf" ]]; then', serve)
        self.assertIn('elif [[ "$SELECTED_KIND" == "nvfp4" ]]; then', serve)
        self.assertIn('if [[ "$ENGINE" == "llama_cpp" ]]; then', serve)
        self.assertIn("FORCE_GGUF=1", serve)
        self.assertIn('if [[ "$FORCE_GGUF" == "1" ]]; then', serve)
        self.assertIn('GGUF="$THOR_SELECTED_ENTRY"', serve)
        self.assertLess(
            serve.index('ENGINE="$SELECTED_ENGINE"'),
            serve.index('if [[ "$FORCE_GGUF" != "1" && -x "$PICO_BIN"'),
            "engine resolution must happen before branch dispatch",
        )

    def test_serve_sh_consumes_selected_profile_overrides(self):
        serve = _read(BACKEND / "engine" / "serve.sh")
        for assignment in (
            'DFLASH2_DIR="${THOR_SELECTED_DFLASH2_DIR:-${THOR_DFLASH2_DIR:-}}"',
            'DENSE_DTYPE="${THOR_SELECTED_DENSE_DTYPE:-${THOR_DENSE_DTYPE:-fp8}}"',
            'KV_DTYPE="${THOR_SELECTED_KV_DTYPE:-${THOR_KV_DTYPE:-fp8}}"',
            'MAX_SLOTS="${THOR_SELECTED_MAX_SLOTS:-${THOR_MAX_SLOTS:-1}}"',
            'MAX_CONTEXT="${THOR_SELECTED_MAX_CONTEXT:-${THOR_MAX_CONTEXT:-262144}}"',
            'KV_RAM_CACHE_GB="${THOR_SELECTED_KV_RAM_CACHE_GB:-${THOR_KV_RAM_CACHE_GB:-0}}"',
            'PLE_FILE="${THOR_SELECTED_PLE:-${THOR_PLE_FILE:-}}"',
            'MTP="${THOR_SELECTED_MTP:-${THOR_GGUF_MTP:-0}}"',
            'MTP_N_MAX="${THOR_SELECTED_MTP_N_MAX:-${THOR_MTP_N_MAX:-2}}"',
            'LOAD_MODE="${THOR_SELECTED_LOAD_MODE:-${THOR_LOAD_MODE:-mmap}}"',
            'LAZY_MODE="${THOR_SELECTED_LAZY_MODE:-${THOR_LAZY_MODE:-on}}"',
            'OVERRIDE_TENSOR="${THOR_SELECTED_OVERRIDE_TENSOR:-${THOR_OVERRIDE_TENSOR:-per_layer_token_embd=CPU}}"',
            'GPU_LAYERS="${THOR_SELECTED_GPU_LAYERS:-${THOR_GPU_LAYERS:-999}}"',
            'FLASH_ATTN="${THOR_SELECTED_FLASH_ATTN:-${THOR_FLASH_ATTN:-on}}"',
            'CACHE_TYPE_K="${THOR_SELECTED_CACHE_TYPE_K:-${THOR_CACHE_TYPE_K:-q4_0}}"',
            'CACHE_TYPE_V="${THOR_SELECTED_CACHE_TYPE_V:-${THOR_CACHE_TYPE_V:-q4_0}}"',
            'THREADS="${THOR_SELECTED_THREADS:-${THOR_THREADS:-8}}"',
            'BATCH_SIZE="${THOR_SELECTED_BATCH_SIZE:-${THOR_BATCH_SIZE:-512}}"',
            'UBATCH_SIZE="${THOR_SELECTED_UBATCH_SIZE:-${THOR_UBATCH_SIZE:-512}}"',
            'export PICO_PLE_CACHE_MB="${THOR_SELECTED_PLE_CACHE_MB:-${THOR_PLE_CACHE_MB:-${PICO_PLE_CACHE_MB:-2048}}}"',
        ):
            self.assertIn(assignment, serve)
        self.assertIn('--ple "$PLE_FILE" --load-mode "$LOAD_MODE" --lazy-mode "$LAZY_MODE" -ot "$OVERRIDE_TENSOR"', serve)
        self.assertIn('--spec-type draft-mtp --spec-draft-n-max "$MTP_N_MAX"', serve)
        self.assertIn('--dense-dtype "$DENSE_DTYPE"', serve)
        self.assertIn('--kv-dtype "$KV_DTYPE"', serve)
        self.assertIn('-ngl "$GPU_LAYERS"', serve)
        self.assertIn('-fa "$FLASH_ATTN"', serve)
        self.assertIn('--cache-type-k "$CACHE_TYPE_K"', serve)
        self.assertIn('--cache-type-v "$CACHE_TYPE_V"', serve)
        self.assertIn("lora=${LORA_DIR:-none}", serve)

    def test_ensure_hugepages_recognizes_selected_engine(self):
        huge = _read(BACKEND / "engine" / "ensure_hugepages.sh")
        self.assertIn("THOR_MODEL_SELECTION", huge)
        self.assertIn('ENGINE="${THOR_SELECTED_ENGINE:-}"', huge)
        self.assertIn('if [[ "$ENGINE" != "pico" && "$ENGINE" != "llama_cpp" ]]; then', huge)
        self.assertIn('THOR_SELECTED_KIND:-}" == "gguf"', huge)
        self.assertIn('THOR_SELECTED_KIND:-}" == "nvfp4"', huge)
        self.assertIn("FORCE_GGUF=1", huge)
        self.assertIn('if [[ "$ENGINE" == "pico" && -d "${THOR_SELECTED_MODEL:-}"', huge)
        self.assertLess(
            huge.index("SELECTION_ENV="),
            huge.index('TARGET="${THOR_HUGEPAGES:-${PICO_HUGEPAGES:-16384}}"'),
            "selection env must be sourced before target/engine resolution",
        )

    def test_ensure_hugepages_keeps_native_pages_and_only_zeroes_on_fallback(self):
        text = _read(BACKEND / "engine" / "ensure_hugepages.sh")
        self.assertIn('TARGET="${THOR_HUGEPAGES:-${PICO_HUGEPAGES:-16384}}"', text)
        condition = (
            'if [[ "$FORCE_GGUF" == "1" || "$ENGINE" == "llama_cpp" || ! -x "$PICO_BIN" '
            '|| ! -d "$MODEL_DIR" || ! -f "$MODEL_DIR/config.json" ]]; then'
        )
        self.assertIn(condition, text)
        self.assertEqual(text.count("TARGET=0"), 1)
        lines = text.splitlines()
        condition_index = next(
            index for index, line in enumerate(lines) if condition in line
        )
        zero_index = next(index for index, line in enumerate(lines) if "TARGET=0" in line)
        self.assertGreater(zero_index, condition_index)
        next_code = [
            line.strip()
            for line in lines[condition_index + 1 : zero_index + 1]
            if line.strip() and not line.strip().startswith("#")
        ]
        self.assertEqual(next_code, ["TARGET=0"], "hugepages may only be zeroed by the guarded fallback")
        self.assertIn("'*partition*manager*.service'", text)
        self.assertIn("systemctl mask", text)
        self.assertIn("TARGET * 9 / 10", text)
        self.assertIn("falling back to 0", text)

    def test_restore_script_restores_models_symlink_and_only_two_units(self):
        text = _read(BACKEND / "deploy" / "persist" / "thor-restore.sh")
        self.assertIn('if [[ ! -e "$DATA/models" && -d /zeekr_data/pico-models ]]; then', text)
        self.assertIn('ln -s /zeekr_data/pico-models "$DATA/models"', text)
        self.assertIn("for unit in thor-engine thor-llm; do", text)
        unit_loops = re.findall(r"for unit in ([^;]+); do", text)
        self.assertIn(["thor-engine", "thor-llm"], [item.split() for item in unit_loops])
        restoring = [item.split() for item in unit_loops if "thor-engine" in item]
        self.assertEqual(restoring, [["thor-engine", "thor-llm"]])
        self.assertNotRegex(text, r"systemctl\s+enable\s+[^\n]*thor-caddy")
        self.assertIn(
            "rm -f /etc/systemd/system/thor-caddy.service /etc/systemd/system/multi-user.target.wants/thor-caddy.service",
            text,
        )
        self.assertIn("systemctl enable thor-engine.service thor-llm.service", text)
        self.assertLess(text.index("systemctl stop \"$unit\""), text.index("systemctl restart thor-engine.service"))
        self.assertIn("/run/thor-restore.lock", text)
        self.assertIn("flock -n 9", text)

        compat = _read(BACKEND / "persist" / "restore.sh")
        self.assertIn('exec bash "$HERE/../deploy/persist/thor-restore.sh" "$@"', compat)


class PersistenceStoreContractTests(unittest.TestCase):
    def test_store_py_is_append_only_without_destructive_sql(self):
        candidates = []
        for path in REPO_ROOT.rglob("store.py"):
            if "node_modules" in path.parts:
                continue
            candidates.append(path)
        sibling = REPO_ROOT.parent / "thor_llm" / "store.py"
        if sibling.is_file():
            candidates.append(sibling)
        for path in candidates:
            text = _read(path)
            self.assertNotIn("DELETE FROM", text, str(path))
            self.assertNotIn("DROP TABLE", text, str(path))

        db_source = _read(BACKEND / "db.py")
        self.assertNotIn("DROP TABLE", db_source)
        deleted_tables = set(re.findall(r"DELETE FROM\s+(\w+)", db_source))
        self.assertTrue(
            deleted_tables.issubset({"request_log", "metrics_samples", "user_roles"}),
            deleted_tables,
        )

        for name in ("metrics_store.cpp", "metrics_store.hpp"):
            source = _read(BACKEND / "engine" / "src" / "http" / name)
            self.assertNotIn("DELETE FROM", source)
            self.assertNotIn("DROP TABLE", source)


if __name__ == "__main__":
    unittest.main()

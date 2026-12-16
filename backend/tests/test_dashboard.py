"""Dashboard API and static serving tests. No Thor board, no port 80."""

import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from cryptography.fernet import Fernet

GATEWAY_ROOT = Path(__file__).resolve().parents[1]
if str(GATEWAY_ROOT) not in sys.path:
    sys.path.insert(0, str(GATEWAY_ROOT))

_TMP = tempfile.TemporaryDirectory(prefix="thor-dashboard-test-")
_DB_PATH = Path(_TMP.name) / "state.sqlite"
_SECRET_PATH = Path(_TMP.name) / "secret.key"
_SECRET_PATH.write_bytes(Fernet.generate_key())
_UI_DIR = Path(_TMP.name) / "ui"
_UI_DIR.mkdir()
(_UI_DIR / "app.js").write_text("console.log('thor');\n", encoding="utf-8")
(_UI_DIR / "manifest.webmanifest").write_text(
    json.dumps({"name": "thor-llm", "short_name": "thor-llm", "icons": []}),
    encoding="utf-8",
)
_TEMPLATES_DIR = Path(_TMP.name) / "templates"
_TEMPLATES_DIR.mkdir()
(_TEMPLATES_DIR / "chat.html").write_text(
    '<!doctype html><title>thor chat</title><link rel="icon" href="{{ICON_HREF}}"><h1>{{SITE_NAME}}</h1><span>{{GATEWAY_VERSION}}</span>',
    encoding="utf-8",
)
(_TEMPLATES_DIR / "dashboard.html").write_text(
    "<!doctype html><title>thor dashboard</title><h1>{{SITE_NAME}}</h1>",
    encoding="utf-8",
)

_METRICS_TEXT = "\n".join(
    [
        "# HELP pico_qwen4_engine_up engine health",
        "# TYPE pico_qwen4_engine_up gauge",
        "pico_qwen4_engine_up 1",
        "pico_qwen4_uptime_seconds 42.5",
        "pico_qwen4_requests_in_flight 1",
        "pico_qwen4_requests_waiting 0",
        "pico_qwen4_prompt_tokens_total 1200",
        "pico_qwen4_generation_tokens_total 3400",
        "pico_qwen4_time_to_first_token_seconds_sum 0.8",
        "pico_qwen4_time_to_first_token_seconds_count 2",
        "",
    ]
)


class _UpstreamHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        return

    def _send(self, status, body, content_type):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/get_server_info":
            self._send(
                200,
                json.dumps(
                    {
                        "version": "9.9.9",
                        "model_path": "/models/qwen4",
                        "served_model_name": "qwen4-35b-a3b",
                        "max_slots": 2,
                        "max_context": 32768,
                        "kv_dtype": "q8_0",
                        "dense_dtype": "bf16",
                        "enable_vision": False,
                        "gpu_name": "RTX 6000",
                        "cuda_version": "12.8",
                    }
                ),
                "application/json",
            )
            return
        if path == "/get_model_info":
            self._send(
                200,
                json.dumps(
                    {
                        "model_path": "/models/qwen4",
                        "served_model_name": "qwen4-35b-a3b",
                        "max_context_length": 32768,
                        "max_slots": 2,
                        "is_multimodal": False,
                        "kv_dtype": "q8_0",
                        "dense_dtype": "bf16",
                    }
                ),
                "application/json",
            )
            return
        if path == "/metrics":
            self._send(200, _METRICS_TEXT, "text/plain")
            return
        self._send(404, b"{}", "application/json")

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length else b""
        try:
            payload = json.loads(raw.decode() or "{}")
        except json.JSONDecodeError:
            payload = {}
        if payload.get("stream"):
            chunk = json.dumps({"choices": [{"delta": {"content": "ok"}}]})
            self._send(200, f"data: {chunk}\n\ndata: [DONE]\n\n", "text/event-stream")
            return
        self._send(
            200,
            json.dumps({"choices": [{"message": {"role": "assistant", "content": "ok"}}]}),
            "application/json",
        )


_SERVER = ThreadingHTTPServer(("127.0.0.1", 0), _UpstreamHandler)
_SERVER.daemon_threads = True
_UPSTREAM_URL = "http://127.0.0.1:%s" % _SERVER.server_address[1]
_SERVER_THREAD = threading.Thread(
    target=_SERVER.serve_forever, name="thor-dashboard-upstream", daemon=True
)
_SERVER_THREAD.start()

import app as gateway_app  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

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
    "THOR_ENGINE_URL": _UPSTREAM_URL,
    "THOR_UI_DIR": str(_UI_DIR),
    "THOR_TEMPLATES_DIR": str(_TEMPLATES_DIR),
    "THOR_DISABLE_SAMPLER": "1",
}
_PREVIOUS_ENV = {}


def setUpModule():
    global _CLIENT
    _PREVIOUS_ENV.update({key: os.environ.get(key) for key in _ENV_KEYS})
    os.environ.update(_OUR_ENV)
    _CLIENT = TestClient(gateway_app.app)
    _CLIENT.__enter__()


def tearDownModule():
    _CLIENT.__exit__(None, None, None)
    for key in _ENV_KEYS:
        previous = _PREVIOUS_ENV.get(key)
        if previous is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = previous
    _SERVER.shutdown()
    _SERVER_THREAD.join(timeout=5)
    _SERVER.server_close()
    try:
        _TMP.cleanup()
    except OSError:
        pass


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.client = _CLIENT
        self.client.cookies.clear()
        if hasattr(gateway_app.app.state, "model_cache"):
            gateway_app.app.state.model_cache = None
        conn = sqlite3.connect(os.environ["THOR_DB"], timeout=5)
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            for table in (
                "messages",
                "conversations",
                "search_configs",
                "settings",
                "api_keys",
                "sessions",
                "request_log",
                "metrics_samples",
                "config",
                "user_roles",
                "branding",
            ):
                conn.execute("DELETE FROM %s" % table)
            conn.execute("DELETE FROM role_permissions WHERE role_id IN (SELECT id FROM roles WHERE built_in = 0)")
            conn.execute("DELETE FROM roles WHERE built_in = 0")
            conn.execute("DELETE FROM users")
            conn.commit()
        finally:
            conn.close()

    def _setup_admin(self, username="admin", password="admin-pass-1"):
        response = self.client.post(
            "/api/ui/setup", json={"username": username, "password": password}
        )
        self.assertIn(response.status_code, (200, 201), response.text)
        return response

    def _login(self, username, password):
        self.client.cookies.clear()
        response = self.client.post(
            "/api/ui/login", json={"username": username, "password": password}
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response

    def _user_id(self, username):
        rows = self.client.get("/api/ui/users").json()
        return next(row["id"] for row in rows if row["username"] == username)

    def test_registration_closed_then_open_and_duplicate(self):
        public = self.client.get("/api/ui/config/public")
        self.assertEqual(public.status_code, 200, public.text)
        self.assertFalse(public.json()["registration_open"])
        closed = self.client.post(
            "/api/ui/register", json={"username": "alice", "password": "alice-pass-1"}
        )
        self.assertEqual(closed.status_code, 403, closed.text)

        self._setup_admin()
        opened = self.client.put("/api/ui/config", json={"registration_open": True})
        self.assertEqual(opened.status_code, 200, opened.text)
        self.assertTrue(opened.json()["registration_open"])
        self.assertEqual(opened.json()["site_name"], "Thor LLM")

        registered = self.client.post(
            "/api/ui/register", json={"username": "alice", "password": "alice-pass-1"}
        )
        self.assertEqual(registered.status_code, 201, registered.text)
        me = self.client.get("/api/ui/me")
        self.assertEqual(me.status_code, 200, me.text)
        self.assertEqual(me.json()["username"], "alice")
        self.assertEqual(me.json()["role"], "user")

        again = self.client.post(
            "/api/ui/register", json={"username": "alice", "password": "alice-pass-1"}
        )
        self.assertEqual(again.status_code, 409, again.text)

        self._login("alice", "alice-pass-1")
        self.assertEqual(self.client.get("/api/ui/me").json()["username"], "alice")

        short = self.client.post(
            "/api/ui/register", json={"username": "bob", "password": "short"}
        )
        self.assertEqual(short.status_code, 400, short.text)

    def test_stats_overview_requires_users_read_and_me_is_open(self):
        self._setup_admin()
        self.client.post("/api/ui/users", json={"username": "alice", "password": "alice-pass-1"})
        overview = self.client.get("/api/ui/stats/overview")
        self.assertEqual(overview.status_code, 200, overview.text)
        payload = overview.json()
        self.assertEqual(payload["totals"]["users"], 2)
        self.assertEqual(len(payload["series"]), 14)
        dates = [item["date"] for item in payload["series"]]
        self.assertEqual(len(set(dates)), 14)
        self.assertEqual(dates, sorted(dates))
        self.assertIn("top_users", payload)
        self.assertIn("recent_users", payload)
        self.assertIn("request_log", payload)

        listed = self.client.get("/api/ui/users").json()
        self.assertEqual(
            set(listed[0]),
            {
                "id",
                "username",
                "role",
                "status",
                "created_at",
                "last_login_at",
                "rbac_role",
                "key_count",
                "conversation_count",
                "request_count",
                "last_used_at",
            },
        )

        self._login("alice", "alice-pass-1")
        denied = self.client.get("/api/ui/stats/overview")
        self.assertEqual(denied.status_code, 403, denied.text)
        mine = self.client.get("/api/ui/stats/me")
        self.assertEqual(mine.status_code, 200, mine.text)
        self.assertEqual(mine.json()["totals"]["conversations"], 0)
        self.assertEqual(len(mine.json()["series"]), 14)

    def test_user_keys_admin_list_and_revoke(self):
        self._setup_admin()
        self.client.post("/api/ui/users", json={"username": "alice", "password": "alice-pass-1"})
        alice_id = self._user_id("alice")
        self._login("alice", "alice-pass-1")
        created = self.client.post("/api/ui/keys", json={"name": "alice-key"})
        self.assertEqual(created.status_code, 200, created.text)
        key = created.json()["key"]
        key_id = created.json()["id"]

        self._login("admin", "admin-pass-1")
        listed = self.client.get("/api/ui/users/%s/keys" % alice_id)
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual([row["id"] for row in listed.json()], [key_id])
        self.assertIsNone(listed.json()[0]["revoked_at"])

        all_keys = self.client.get("/api/ui/keys/all")
        self.assertEqual(all_keys.status_code, 200, all_keys.text)
        self.assertEqual(all_keys.json()[0]["username"], "alice")

        revoked = self.client.delete("/api/ui/users/%s/keys/%s" % (alice_id, key_id))
        self.assertEqual(revoked.status_code, 200, revoked.text)
        again = self.client.get("/api/ui/users/%s/keys" % alice_id).json()
        self.assertIsNotNone(again[0]["revoked_at"])

        self.client.cookies.clear()
        denied = self.client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer " + key},
            json={"messages": [{"role": "user", "content": "hi"}], "stream": False},
        )
        self.assertEqual(denied.status_code, 401, denied.text)

    def test_password_change_and_admin_reset(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        wrong = self.client.post(
            "/api/ui/me/password",
            json={"current_password": "nope", "new_password": "new-admin-pass"},
        )
        self.assertEqual(wrong.status_code, 400, wrong.text)
        changed = self.client.post(
            "/api/ui/me/password",
            json={"current_password": "admin-pass-1", "new_password": "new-admin-pass"},
        )
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(self.client.get("/api/ui/me").status_code, 200)

        self.client.post("/api/ui/logout")
        self.client.cookies.clear()
        old = self.client.post(
            "/api/ui/login", json={"username": "admin", "password": "admin-pass-1"}
        )
        self.assertEqual(old.status_code, 401, old.text)
        self._login("admin", "new-admin-pass")

        self.client.post(
            "/api/ui/users", json={"username": "alice", "password": "alice-pass-1"}
        )
        alice_id = self._user_id("alice")
        reset = self.client.post(
            "/api/ui/users/%s/password" % alice_id, json={"password": "reset-pass-1"}
        )
        self.assertEqual(reset.status_code, 200, reset.text)
        self.client.cookies.clear()
        stale = self.client.post(
            "/api/ui/login", json={"username": "alice", "password": "alice-pass-1"}
        )
        self.assertEqual(stale.status_code, 401, stale.text)
        self._login("alice", "reset-pass-1")

    def test_role_edit_and_delete_constraints(self):
        self._setup_admin()
        roles = self.client.get("/api/ui/roles").json()
        admin_role = next(row for row in roles if row["name"] == "admin")
        builtin_text = self.client.put(
            "/api/ui/roles/%s" % admin_role["id"], json={"permissions": []}
        )
        self.assertEqual(builtin_text.status_code, 409, builtin_text.text)
        builtin_delete = self.client.delete("/api/ui/roles/%s" % admin_role["id"])
        self.assertEqual(builtin_delete.status_code, 409, builtin_delete.text)

        created = self.client.post(
            "/api/ui/roles", json={"name": "ops", "permissions": ["users.read"]}
        )
        self.assertEqual(created.status_code, 200, created.text)
        role_id = created.json()["id"]
        updated = self.client.put(
            "/api/ui/roles/%s" % role_id,
            json={"permissions": ["users.read", "users.write"]},
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        roles = self.client.get("/api/ui/roles").json()
        ops = next(row for row in roles if row["id"] == role_id)
        self.assertEqual(ops["permissions"], ["users.read", "users.write"])

        self.client.post(
            "/api/ui/users",
            json={"username": "alice", "password": "alice-pass-1", "role": "ops"},
        )
        alice_id = self._user_id("alice")
        assigned = self.client.delete("/api/ui/roles/%s" % role_id)
        self.assertEqual(assigned.status_code, 409, assigned.text)

        self.client.delete("/api/ui/users/%s" % alice_id)
        removed = self.client.delete("/api/ui/roles/%s" % role_id)
        self.assertEqual(removed.status_code, 200, removed.text)

    def test_model_endpoint_up_and_dead_upstream(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        live = self.client.get("/api/ui/model")
        self.assertEqual(live.status_code, 200, live.text)
        data = live.json()
        self.assertTrue(data["up"])
        self.assertEqual(data["model"], "qwen4-35b-a3b")
        self.assertEqual(data["context"], 32768)
        self.assertEqual(data["slots"], 2)
        self.assertEqual(data["in_flight"], 1)
        self.assertEqual(data["generation_tokens"], 3400)
        self.assertEqual(data["ttft_ms"], 400.0)
        self.assertEqual(
            set(data),
            {
                "up",
                "model",
                "path",
                "context",
                "slots",
                "kv_dtype",
                "dense_dtype",
                "vision",
                "tools",
                "reasoning",
                "gpu",
                "cuda",
                "version",
                "uptime_seconds",
                "in_flight",
                "waiting",
                "prompt_tokens",
                "generation_tokens",
                "decode_tps",
                "ttft_ms",
                "series",
            },
        )

        gateway_app.app.state.model_cache = None
        with mock.patch.dict(os.environ, {"THOR_ENGINE_URL": "http://127.0.0.1:1"}):
            dead = self.client.get("/api/ui/model")
        self.assertEqual(dead.status_code, 200, dead.text)
        self.assertFalse(dead.json()["up"])
        self.assertEqual(dead.json()["in_flight"], 0)
        self.assertEqual(dead.json()["generation_tokens"], 0)

    def test_docs_swagger_toggle(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")

        opened = self.client.get("/docs")
        self.assertEqual(opened.status_code, 200, opened.text)
        self.assertIn("swagger-ui", opened.text)
        self.assertEqual(self.client.get("/openapi.json").status_code, 200)

        disabled = self.client.put("/api/ui/config", json={"docs_enabled": False})
        self.assertEqual(disabled.status_code, 200, disabled.text)
        self.assertFalse(disabled.json()["docs_enabled"])
        self.assertEqual(self.client.get("/docs").status_code, 404)
        self.assertEqual(self.client.get("/openapi.json").status_code, 404)

        enabled = self.client.put("/api/ui/config", json={"docs_enabled": True})
        self.assertTrue(enabled.json()["docs_enabled"])
        self.assertEqual(self.client.get("/docs").status_code, 200)

    def test_gate_no_store_and_dashboard_index(self):
        self.client.cookies.clear()
        chat = self.client.get("/")
        self.assertEqual(chat.status_code, 200, chat.text)
        self.assertIn("thor chat", chat.text)
        self.assertIn("Thor LLM", chat.text)
        self.assertNotIn("{{SITE_NAME}}", chat.text)
        self.assertNotIn("{{GATEWAY_VERSION}}", chat.text)
        self.assertEqual(chat.headers.get("cache-control"), "no-store")

        dashboard = self.client.get("/dashboard", follow_redirects=False)
        self.assertEqual(dashboard.status_code, 302, dashboard.text)
        self.assertEqual(dashboard.headers["location"], "/")

        self._setup_admin()
        self.client.cookies.clear()

        after_setup = self.client.get("/")
        self.assertEqual(after_setup.status_code, 200, after_setup.text)
        self.assertIn("thor chat", after_setup.text)
        self.assertEqual(after_setup.headers.get("cache-control"), "no-store")

        anonymous_dashboard = self.client.get("/dashboard", follow_redirects=False)
        self.assertEqual(anonymous_dashboard.status_code, 302, anonymous_dashboard.text)
        self.assertEqual(anonymous_dashboard.headers["location"], "/")

        self._login("admin", "admin-pass-1")
        dashboard = self.client.get("/dashboard")
        self.assertEqual(dashboard.status_code, 200, dashboard.text)
        self.assertIn("thor dashboard", dashboard.text)
        self.assertIn("Thor LLM", dashboard.text)
        self.assertEqual(dashboard.headers.get("cache-control"), "no-store")

        asset = self.client.get("/ui/app.js")
        self.assertEqual(asset.status_code, 200, asset.text)
        self.assertIn("thor", asset.text)

        retired = self.client.get("/admin", follow_redirects=False)
        self.assertEqual(retired.status_code, 302, retired.text)
        self.assertEqual(retired.headers["location"], "/dashboard")

    def test_new_settings_round_trip_and_custom_json_validation(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        saved = self.client.put(
            "/api/ui/settings",
            json={
                "dynatemp_range": 0.25,
                "dry_multiplier": 0.8,
                "show_message_stats": False,
                "custom_css": ".chat { color: red; }",
                "samplers": "top_k;top_p",
                "backend_sampling": True,
                "paste_long_text_to_file_len": 1234,
            },
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        stored = self.client.get("/api/ui/settings").json()
        self.assertAlmostEqual(stored["dynatemp_range"], 0.25)
        self.assertAlmostEqual(stored["dry_multiplier"], 0.8)
        self.assertFalse(stored["show_message_stats"])
        self.assertEqual(stored["custom_css"], ".chat { color: red; }")
        self.assertEqual(stored["samplers"], "top_k;top_p")
        self.assertTrue(stored["backend_sampling"])
        self.assertEqual(stored["paste_long_text_to_file_len"], 1234)
        self.assertEqual(stored["typ_p"], 1.0)
        self.assertEqual(stored["dry_base"], 1.75)
        self.assertEqual(stored["dry_penalty_last_n"], 4096)
        self.assertTrue(stored["show_system_message"])

        legacy = self.client.put("/api/ui/settings", json={"dry_penalty_last_n": -1})
        self.assertEqual(legacy.status_code, 200, legacy.text)
        self.assertEqual(legacy.json()["dry_penalty_last_n"], 4096)
        zero_dry = self.client.put("/api/ui/settings", json={"dry_penalty_last_n": 0})
        self.assertEqual(zero_dry.status_code, 200, zero_dry.text)
        self.assertEqual(zero_dry.json()["dry_penalty_last_n"], 0)
        restored_dry = self.client.put("/api/ui/settings", json={"dry_penalty_last_n": 4096})
        self.assertEqual(restored_dry.status_code, 200, restored_dry.text)

        invalid = self.client.put("/api/ui/settings", json={"custom_json": "[1, 2]"})
        self.assertEqual(invalid.status_code, 400, invalid.text)
        self.assertEqual(invalid.json()["detail"], "custom_json must be a JSON object")
        broken = self.client.put("/api/ui/settings", json={"custom_json": "{not json"})
        self.assertEqual(broken.status_code, 400, broken.text)
        valid = self.client.put(
            "/api/ui/settings",
            json={"custom_json": '{"top_k": 7, "foo": "bar"}'},
        )
        self.assertEqual(valid.status_code, 200, valid.text)
        self.assertEqual(self.client.get("/api/ui/settings").json()["custom_json"], '{"top_k": 7, "foo": "bar"}')
        empty = self.client.put("/api/ui/settings", json={"custom_json": ""})
        self.assertEqual(empty.status_code, 200, empty.text)

    def test_engine_body_sampling_and_custom_json(self):
        settings = gateway_app._fallback_settings()
        settings.update(
            {
                "repeat_penalty": 1.15,
                "dry_multiplier": 0.5,
                "custom_json": json.dumps(
                    {
                        "model": "hijack",
                        "messages": [{"role": "user", "content": "hijack"}],
                        "stream": False,
                        "foo": "bar",
                        "temperature": 9.9,
                    }
                ),
            }
        )
        messages = [{"role": "user", "content": "hello"}]
        body = gateway_app._engine_body(settings, messages)
        self.assertEqual(body["repetition_penalty"], 1.15)
        self.assertEqual(body["repeat_penalty"], 1.15)
        self.assertEqual(body["dry_multiplier"], 0.5)
        self.assertEqual(body["dry_penalty_last_n"], 4096)
        self.assertEqual(gateway_app._engine_body({"dry_penalty_last_n": -1}, messages)["dry_penalty_last_n"], 4096)
        self.assertEqual(body["foo"], "bar")
        self.assertEqual(body["messages"], messages)
        self.assertEqual(body["model"], gateway_app.MODEL_DEFAULT)
        self.assertTrue(body["stream"])
        self.assertEqual(body["stream_options"], {"include_usage": True})
        self.assertEqual(body["temperature"], 0.6)

    def test_legacy_stored_dry_penalty_is_normalized(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        user_id = self._user_id("admin")
        conn = sqlite3.connect(str(_DB_PATH))
        try:
            conn.execute(
                "INSERT INTO settings (user_id, body) VALUES (?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET body = excluded.body",
                (user_id, json.dumps({"dry_penalty_last_n": -1})),
            )
            conn.commit()
        finally:
            conn.close()
        loaded = self.client.get("/api/ui/settings").json()
        self.assertEqual(loaded["dry_penalty_last_n"], 4096)
        body = gateway_app._engine_body(
            gateway_app._load_settings(user_id),
            [{"role": "user", "content": "hi"}],
        )
        self.assertEqual(body["dry_penalty_last_n"], 4096)

    def test_branding_presets_and_custom_upload(self):
        import base64

        public = self.client.get("/api/branding")
        self.assertEqual(public.status_code, 200, public.text)
        self.assertEqual(public.json()["preset"], "deepseek")
        self.assertEqual(self.client.get("/brand/logo").status_code, 200)
        icon = self.client.get("/brand/icon")
        self.assertEqual(icon.status_code, 200, icon.text)
        self.assertEqual(icon.headers["content-type"].split(";")[0], "image/svg+xml")
        # DeepSeek preset must match chat.deepseek.com's official favicon.svg.
        self.assertIn('viewBox="0 0 50 50"', icon.text)
        self.assertIn('width="50.000000"', icon.text)
        self.assertIn("#4D6BFE", icon.text)
        preset_icon = self.client.get("/brand/preset/deepseek/icon.svg")
        self.assertEqual(preset_icon.status_code, 200)
        self.assertEqual(preset_icon.text, icon.text)
        self.assertEqual(self.client.get("/api/ui/branding").status_code, 401, "branding admin is protected")
        self.assertEqual(self.client.get("/brand/preset/qwen/logo.svg").status_code, 200)
        self.assertEqual(self.client.get("/brand/preset/nope/logo.svg").status_code, 404)

        self._setup_admin()
        self._login("admin", "admin-pass-1")
        admin = self.client.get("/api/ui/branding")
        self.assertEqual(admin.status_code, 200, admin.text)
        payload = admin.json()
        ids = [item["id"] for item in payload["presets"]]
        self.assertIn("deepseek", ids)
        self.assertIn("qwen", ids)
        self.assertGreaterEqual(len(ids), 6)
        self.assertEqual(payload["site_name"], "Thor LLM")
        self.assertEqual(self.client.get("/api/branding").json()["site_name"], "Thor LLM")

        switched = self.client.put("/api/ui/branding", json={"preset": "qwen"})
        self.assertEqual(switched.status_code, 200, switched.text)
        self.assertEqual(switched.json()["preset"], "qwen")

        renamed = self.client.put(
            "/api/ui/branding",
            json={"preset": "qwen", "site_name": "Thor LLM Custom"},
        )
        self.assertEqual(renamed.status_code, 200, renamed.text)
        self.assertEqual(renamed.json()["site_name"], "Thor LLM Custom")
        self.assertEqual(self.client.get("/api/ui/config/public").json()["site_name"], "Thor LLM Custom")
        self.assertIn("Thor LLM Custom", self.client.get("/").text)
        manifest = self.client.get("/manifest.webmanifest").json()
        self.assertEqual(manifest["name"], "Thor LLM Custom")
        self.assertEqual(manifest["short_name"], "Thor LLM Custom")
        for bad_title in ("", " " * 3, "x" * 65):
            rejected = self.client.put(
                "/api/ui/branding",
                json={"preset": "qwen", "site_name": bad_title},
            )
            self.assertEqual(rejected.status_code, 400, rejected.text)
        # Title-only updates keep the current preset.
        title_only = self.client.put("/api/ui/branding", json={"site_name": "Thor LLM"})
        self.assertEqual(title_only.status_code, 200, title_only.text)
        self.assertEqual(title_only.json()["preset"], "qwen")
        self.assertEqual(title_only.json()["site_name"], "Thor LLM")
        self.assertEqual(self.client.get("/api/ui/config/public").json()["site_name"], "Thor LLM")
        logo = self.client.get("/brand/logo")
        self.assertIn("#615CED", logo.text)
        self.assertIn("#615CED", self.client.get("/brand/icon").text)

        page = self.client.get("/")
        self.assertIn("/brand/icon?v=", page.text)
        self.assertNotIn("{{ICON_HREF}}", page.text)

        bad = self.client.put("/api/ui/branding", json={"preset": "nope"})
        self.assertEqual(bad.status_code, 400, bad.text)
        bad_type = self.client.put(
            "/api/ui/branding",
            json={"preset": "custom", "logo": {"mime": "text/html", "data": base64.b64encode(b"x").decode()}},
        )
        self.assertEqual(bad_type.status_code, 400, bad_type.text)
        no_logo = self.client.put("/api/ui/branding", json={"preset": "custom"})
        self.assertEqual(no_logo.status_code, 400, no_logo.text)

        svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle cx="5" cy="5" r="4"/></svg>'
        uploaded = self.client.put(
            "/api/ui/branding",
            json={
                "logo": {
                    "mime": "image/svg+xml",
                    "data": "data:image/svg+xml;base64," + base64.b64encode(svg).decode(),
                }
            },
        )
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        self.assertEqual(uploaded.json()["preset"], "custom")
        self.assertTrue(uploaded.json()["custom_logo"])
        custom_logo = self.client.get("/brand/logo")
        self.assertEqual(custom_logo.content, svg)
        self.assertEqual(custom_logo.headers["content-type"].split(";")[0], "image/svg+xml")
        # Without a dedicated icon upload, the custom logo becomes the icon.
        self.assertEqual(self.client.get("/brand/icon").content, svg)

        png = b"\x89PNG\r\n\x1a\n" + b"0" * 16
        icon_only = self.client.put(
            "/api/ui/branding",
            json={"icon": {"mime": "image/png", "data": base64.b64encode(png).decode()}},
        )
        self.assertEqual(icon_only.status_code, 200, icon_only.text)
        self.assertEqual(self.client.get("/brand/icon").content, png)
        self.assertEqual(self.client.get("/brand/icon").headers["content-type"].split(";")[0], "image/png")

        # State lives in SQLite, so it survives a backend restart.
        persisted = self.client.get("/api/branding").json()
        self.assertEqual(persisted["preset"], "custom")
        conn = sqlite3.connect(str(_DB_PATH))
        try:
            row = conn.execute("SELECT preset FROM branding WHERE id = 1").fetchone()
        finally:
            conn.close()
        self.assertEqual(row[0], "custom")

        switched_back = self.client.put(
            "/api/ui/branding",
            json={"preset": "deepseek", "site_name": "Thor LLM"},
        )
        self.assertEqual(switched_back.status_code, 200, switched_back.text)
        self.assertEqual(switched_back.json()["site_name"], "Thor LLM")
        self.assertIn("#4D6BFE", self.client.get("/brand/logo").text)

    def test_v1_requests_are_logged_with_user(self):
        self._setup_admin()
        key = self.client.post("/api/ui/keys", json={"name": "log-key"}).json()["key"]
        admin_id = self._user_id("admin")
        called = self.client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer " + key},
            json={"messages": [{"role": "user", "content": "hi"}], "stream": False},
        )
        self.assertEqual(called.status_code, 200, called.text)
        overview = self.client.get("/api/ui/stats/overview")
        self.assertEqual(overview.status_code, 200, overview.text)
        log = overview.json()["request_log"]
        self.assertTrue(log)
        self.assertEqual(log[0]["path"], "/v1/chat/completions")
        self.assertEqual(log[0]["user_id"], admin_id)
        self.assertEqual(log[0]["username"], "admin")
        self.assertGreaterEqual(log[0]["duration_ms"], 0)


class PowerTelemetryTests(unittest.TestCase):
    def test_rails_parse_to_watts(self):
        from testapi import parse_tegrastats

        line = "RAM 100/200MB GR3D_FREQ 42% gpu@41.5C VDD_GPU 12345mW VDD_CPU 4000mW POM_5V_IN 25000mW"
        parsed = parse_tegrastats(line)
        self.assertEqual(parsed["util"], 42)
        self.assertEqual(parsed["temp"], 41.5)
        self.assertAlmostEqual(parsed["rails"]["VDD_GPU"], 12.35)
        self.assertAlmostEqual(parsed["gpu_power"], 12.35)

    def test_hwmon_gpu_rail(self):
        from testapi import probe_hwmon_power

        root = Path(_TMP.name) / "hwmon-gpu"
        sensor = root / "hwmon3"
        sensor.mkdir(parents=True)
        (sensor / "name").write_text("ina3221\n", encoding="utf-8")
        (sensor / "power1_input").write_text("18500000\n", encoding="utf-8")
        (sensor / "power1_label").write_text("VDD_GPU\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"THOR_HWMON": str(root)}):
            watts, names = probe_hwmon_power()
        self.assertAlmostEqual(watts, 18.5)
        self.assertIn("ina3221", names)

    def test_unavailable_reason_names_sensors(self):
        from testapi import _PowerProbe, _TegraStats

        root = Path(_TMP.name) / "hwmon-temp"
        sensor = root / "hwmon0"
        sensor.mkdir(parents=True)
        (sensor / "name").write_text("tmp451\n", encoding="utf-8")
        probe = _PowerProbe(_TegraStats())
        with mock.patch.dict(os.environ, {"THOR_HWMON": str(root)}):
            self.assertIsNone(probe.sample())
        self.assertIn("tmp451", probe.reason)
        self.assertIn("VDD_GPU", probe.reason)


if __name__ == "__main__":
    unittest.main()

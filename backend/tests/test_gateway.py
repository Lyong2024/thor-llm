"""Gateway contract tests. No Thor board, no port 80."""

import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from cryptography.fernet import Fernet

GATEWAY_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = Path(__file__).resolve().parents[2] / "web"
if str(GATEWAY_ROOT) not in sys.path:
    sys.path.insert(0, str(GATEWAY_ROOT))

_TMP = tempfile.TemporaryDirectory(prefix="thor-gateway-test-")
_DB_PATH = Path(_TMP.name) / "state.sqlite"
_SECRET_PATH = Path(_TMP.name) / "secret.key"
_SECRET_PATH.write_bytes(Fernet.generate_key())

os.environ["THOR_DB"] = str(_DB_PATH)
os.environ["THOR_SECRET"] = str(_SECRET_PATH)
os.environ["THOR_ENGINE_WEB"] = str(WEB_DIR)

_UPSTREAM_SEEN = []
_UPSTREAM_LOCK = threading.Lock()


class _UpstreamHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        return

    def _record(self):
        auth = None
        for key, value in self.headers.items():
            if key.lower() == "authorization":
                auth = value
                break
        item = {"method": self.command, "path": self.path.split("?", 1)[0], "authorization": auth}
        with _UPSTREAM_LOCK:
            _UPSTREAM_SEEN.append(item)
        return item

    def _send(self, status, body, content_type):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._record()
        path = self.path.split("?", 1)[0]
        if path == "/get_server_info":
            self._send(200, b'{"default_temperature":0.6}', "application/json")
            return
        if path in ("/health", "/api/health"):
            self._send(200, b'{"status":"ok"}', "application/json")
            return
        self._send(404, b"{}", "application/json")

    def do_POST(self):
        self._record()
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length else b""
        try:
            payload = json.loads(raw.decode() or "{}")
        except json.JSONDecodeError:
            payload = {}
        token = "thor-upstream-ok"
        if payload.get("stream"):
            chunk = json.dumps({"choices": [{"delta": {"content": token}}]})
            body = f"data: {chunk}\n\ndata: [DONE]\n\n"
            self._send(200, body, "text/event-stream")
            return
        body = json.dumps({"choices": [{"message": {"role": "assistant", "content": token}}]})
        self._send(200, body, "application/json")


def _chat_posts():
    with _UPSTREAM_LOCK:
        return [item for item in _UPSTREAM_SEEN if item["method"] == "POST" and "chat/completions" in item["path"]]


_SERVER = ThreadingHTTPServer(("127.0.0.1", 0), _UpstreamHandler)
_SERVER.daemon_threads = True
os.environ["THOR_ENGINE_URL"] = "http://127.0.0.1:%s" % _SERVER.server_address[1]
_SERVER_THREAD = threading.Thread(target=_SERVER.serve_forever, name="thor-upstream-stub", daemon=True)
_SERVER_THREAD.start()

import app as gateway_app  # noqa: E402
import search.providers  # noqa: E402
import security  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402


def _users(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("users", "items"):
            rows = payload.get(key)
            if isinstance(rows, list):
                return rows
    raise AssertionError("unexpected users payload")


def _settings(payload):
    if isinstance(payload, dict) and isinstance(payload.get("settings"), dict):
        return payload["settings"]
    if not isinstance(payload, dict):
        raise AssertionError("unexpected settings payload")
    return payload


def _conversation_id(payload):
    if isinstance(payload, dict):
        if "id" in payload:
            return payload["id"]
        nested = payload.get("conversation")
        if isinstance(nested, dict) and "id" in nested:
            return nested["id"]
    raise AssertionError("unexpected conversation payload")


@contextmanager
def _patched_search():
    original = search.providers.search
    fake = mock.Mock(return_value=[])
    search.providers.search = fake
    rebound = []
    root = GATEWAY_ROOT.resolve()
    this_file = Path(__file__).resolve()
    for mod in list(sys.modules.values()):
        file = getattr(mod, "__file__", None)
        if not file:
            continue
        try:
            path = Path(file).resolve()
        except OSError:
            continue
        if path == this_file or "tests" in path.parts:
            continue
        if path != root and root not in path.parents:
            continue
        for attr, value in list(vars(mod).items()):
            if value is original:
                setattr(mod, attr, fake)
                rebound.append((mod, attr))
    try:
        yield fake
    finally:
        search.providers.search = original
        for mod, attr in rebound:
            setattr(mod, attr, original)


def setUpModule():
    global _CLIENT
    _CLIENT = TestClient(gateway_app.app)
    _CLIENT.__enter__()


def tearDownModule():
    _CLIENT.__exit__(None, None, None)
    _SERVER.shutdown()
    _SERVER_THREAD.join(timeout=5)
    _SERVER.server_close()
    try:
        _TMP.cleanup()
    except OSError:
        pass


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.client = _CLIENT
        self.client.cookies.clear()
        conn = sqlite3.connect(os.environ["THOR_DB"], timeout=5)
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            for table in (
                "messages",
                "providers",
                "conversations",
                "search_configs",
                "settings",
                "api_keys",
                "sessions",
                "users",
            ):
                conn.execute("DELETE FROM %s" % table)
            conn.commit()
        finally:
            conn.close()

    def _login(self, username, password):
        self.client.cookies.clear()
        response = self.client.post("/api/ui/login", json={"username": username, "password": password})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("thor_session", response.cookies)
        return response

    def _setup_admin(self, username="admin", password="admin-pass-1"):
        response = self.client.post("/api/ui/setup", json={"username": username, "password": password})
        self.assertIn(response.status_code, (200, 201), response.text)
        return response

    def test_setup_creates_admin_and_second_setup_conflicts(self):
        first = self._setup_admin()
        self.assertNotIn("password", first.text.lower())
        second = self.client.post("/api/ui/setup", json={"username": "other", "password": "other-pass-1"})
        self.assertEqual(second.status_code, 409, second.text)
        self._login("admin", "admin-pass-1")
        me = self.client.get("/api/ui/me")
        self.assertEqual(me.status_code, 200, me.text)
        self.assertEqual(me.json()["username"], "admin")
        self.assertEqual(me.json()["role"], "admin")
        listed = _users(self.client.get("/api/ui/users").json())
        self.assertEqual([row["username"] for row in listed], ["admin"])

    def test_login_cookie_me_and_logout(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        me = self.client.get("/api/ui/me")
        self.assertEqual(me.status_code, 200, me.text)
        self.assertEqual(me.json()["username"], "admin")
        self.assertEqual(me.json()["role"], "admin")
        cookie = me.headers.get("set-cookie") or ""
        if cookie:
            lowered = cookie.lower()
            self.assertIn("httponly", lowered)
            self.assertIn("samesite=lax", lowered)
        logged_out = self.client.post("/api/ui/logout")
        self.assertIn(logged_out.status_code, (200, 204), logged_out.text)
        again = self.client.get("/api/ui/me")
        self.assertEqual(again.status_code, 401, again.text)
        cookie = logged_out.headers.get("set-cookie") or ""
        if cookie:
            self.assertIn("thor_session=", cookie)

    def test_security_headers_csrf_cookie_and_tls(self):
        self._setup_admin()
        headers = self.client.get("/api/ui/config/public").headers
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(headers.get("x-frame-options"), "DENY")
        self.assertEqual(headers.get("referrer-policy"), "no-referrer")
        self.assertIn("camera=()", headers.get("permissions-policy", ""))
        csp = headers.get("content-security-policy", "")
        self.assertIn("default-src 'self'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertIn("script-src 'self'", csp)
        self.assertNotIn("strict-transport-security", headers)
        self.assertEqual(headers.get("cache-control"), "no-store")
        docs_csp = self.client.get("/docs").headers.get("content-security-policy", "")
        self.assertIn("https://cdn.jsdelivr.net", docs_csp)

        login = self.client.post(
            "/api/ui/login", json={"username": "admin", "password": "admin-pass-1"}
        )
        self.assertEqual(login.status_code, 200, login.text)
        set_cookie = (login.headers.get("set-cookie") or "").lower()
        self.assertIn("httponly", set_cookie)
        self.assertIn("samesite=lax", set_cookie)
        self.assertNotIn("; secure", set_cookie)

        evil = self.client.post(
            "/api/ui/settings",
            json={"temperature": 0.4},
            headers={"Origin": "http://evil.example"},
        )
        self.assertEqual(evil.status_code, 403, evil.text)
        cross_site = self.client.put(
            "/api/ui/settings",
            json={"temperature": 0.4},
            headers={"Sec-Fetch-Site": "cross-site"},
        )
        self.assertEqual(cross_site.status_code, 403, cross_site.text)
        same_origin = self.client.put(
            "/api/ui/settings",
            json={"temperature": 0.4},
            headers={"Origin": "http://testserver"},
        )
        self.assertEqual(same_origin.status_code, 200, same_origin.text)

        self.client.cookies.clear()
        with mock.patch.dict(os.environ, {"THOR_TRUST_PROXY": "1"}):
            tls_login = self.client.post(
                "/api/ui/login",
                json={"username": "admin", "password": "admin-pass-1"},
                headers={"x-forwarded-proto": "https"},
            )
            self.assertEqual(tls_login.status_code, 200, tls_login.text)
            self.assertIn("; secure", (tls_login.headers.get("set-cookie") or "").lower())
            self.assertIn(
                "max-age=",
                (tls_login.headers.get("strict-transport-security") or "").lower(),
            )
        self.client.cookies.clear()

    def test_login_throttle_password_policy_and_session_expiry(self):
        weak = self.client.post(
            "/api/ui/setup", json={"username": "admin", "password": "short"}
        )
        self.assertEqual(weak.status_code, 400, weak.text)
        self._setup_admin()
        self.client.post("/api/ui/logout")
        self.client.cookies.clear()
        try:
            for _ in range(10):
                denied = self.client.post(
                    "/api/ui/login",
                    json={"username": "admin", "password": "wrong-password"},
                )
                self.assertEqual(denied.status_code, 401, denied.text)
            blocked = self.client.post(
                "/api/ui/login",
                json={"username": "admin", "password": "admin-pass-1"},
            )
            self.assertEqual(blocked.status_code, 429, blocked.text)
            self.assertTrue(blocked.headers.get("retry-after"))
        finally:
            gateway_app.security.LOGIN_LIMITER.clear()
            gateway_app.security.LOGIN_IP_LIMITER.clear()
        self._login("admin", "admin-pass-1")
        too_long = self.client.post(
            "/api/ui/me/password",
            json={"current_password": "admin-pass-1", "new_password": "x" * 300},
        )
        self.assertEqual(too_long.status_code, 400, too_long.text)
        conn = sqlite3.connect(os.environ["THOR_DB"], timeout=5)
        try:
            conn.execute("UPDATE sessions SET expires_at = '2000-01-01T00:00:00+00:00'")
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(self.client.get("/api/ui/me").status_code, 401)

    def test_engine_config_validation_and_persistence(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        with tempfile.TemporaryDirectory(prefix="thor-engine-cfg-") as tmp:
            env_file = Path(tmp) / "engine.env"
            with mock.patch.dict(
                os.environ,
                {
                    "THOR_ENGINE_ENV": str(env_file),
                    "THOR_ENGINE_RESTART_DISABLED": "1",
                },
            ):
                initial = self.client.get("/api/ui/engine/config")
                self.assertEqual(initial.status_code, 200, initial.text)
                payload = initial.json()
                keys = {item["key"] for item in payload["fields"]}
                self.assertTrue(
                    {
                        "context_size",
                        "parallel_slots",
                        "gpu_layers",
                        "threads",
                        "batch_size",
                        "ubatch_size",
                        "flash_attention",
                        "cache_type_k",
                        "cache_type_v",
                        "alias",
                    }.issubset(keys)
                )
                self.assertEqual(payload["values"]["context_size"], 262144)
                self.assertEqual(payload["values"]["parallel_slots"], 1)
                self.assertEqual(payload["values"]["alias"], "qwen4-35b-a3b")

                for bad in (
                    {"context_size": 128},
                    {"cache_type_k": "not-a-cache"},
                    {"batch_size": 512, "ubatch_size": 1024},
                    {"alias": "bad alias!"},
                    {"gpu_layers": "many"},
                ):
                    rejected = self.client.put("/api/ui/engine/config", json=bad)
                    self.assertEqual(rejected.status_code, 422 if bad == {"gpu_layers": "many"} else 400, rejected.text)

                saved = self.client.put(
                    "/api/ui/engine/config",
                    json={
                        "context_size": 65536,
                        "parallel_slots": 2,
                        "alias": "thor-local",
                        "flash_attention": "off",
                        "cache_type_k": "q8_0",
                        "threads": 12,
                        "batch_size": 1024,
                        "ubatch_size": 512,
                    },
                )
                self.assertEqual(saved.status_code, 200, saved.text)
                self.assertEqual(saved.json()["values"]["context_size"], 65536)
                content = env_file.read_text(encoding="utf-8")
                for line in (
                    "THOR_MAX_CONTEXT=65536",
                    "THOR_MAX_SLOTS=2",
                    "THOR_ALIAS=thor-local",
                    "THOR_FLASH_ATTN=off",
                    "THOR_CACHE_TYPE_K=q8_0",
                    "THOR_THREADS=12",
                    "THOR_BATCH_SIZE=1024",
                ):
                    self.assertIn(line, content)
                reloaded = self.client.get("/api/ui/engine/config").json()["values"]
                self.assertEqual(reloaded["context_size"], 65536)
                self.assertEqual(reloaded["parallel_slots"], 2)
                self.assertEqual(reloaded["alias"], "thor-local")
                body = gateway_app._engine_body(
                    gateway_app._fallback_settings(),
                    [{"role": "user", "content": "hi"}],
                )
                self.assertEqual(body["model"], "thor-local")
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/api/ui/engine/config").status_code, 401)

    def test_conversation_chat_url_routes(self):
        sample_uuid = "c48e408f-8c94-4c06-af87-3514f0ea0522"
        for path in (
            "/a/chat/s/42",
            "/chat/42",
            "/a/chat/s/" + sample_uuid,
            "/chat/s/" + sample_uuid,
            "/chat/" + sample_uuid,
        ):
            page = self.client.get(path)
            self.assertEqual(page.status_code, 200, page.text)
            self.assertEqual(page.headers.get("cache-control"), "no-store")
            self.assertNotIn("{{SITE_NAME}}", page.text)
        for path in ("/a/chat/s/abc", "/chat/nope", "/chat/s/not-a-uuid"):
            self.assertEqual(self.client.get(path).status_code, 404)

    def test_user_cannot_create_users(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        created = self.client.post("/api/ui/users", json={"username": "alice", "password": "alice-pass-1"})
        self.assertIn(created.status_code, (200, 201), created.text)
        self.client.post("/api/ui/logout")
        self.client.cookies.clear()
        self._login("alice", "alice-pass-1")
        denied = self.client.post("/api/ui/users", json={"username": "bob", "password": "bob-pass-1"})
        self.assertEqual(denied.status_code, 403, denied.text)

    def test_cannot_delete_last_admin(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        listed = _users(self.client.get("/api/ui/users").json())
        admin_id = next(row["id"] for row in listed if row["username"] == "admin")
        denied = self.client.delete("/api/ui/users/%s" % admin_id)
        self.assertEqual(denied.status_code, 409, denied.text)
        me = self.client.get("/api/ui/me")
        self.assertEqual(me.status_code, 200, me.text)
        self.assertEqual(me.json()["role"], "admin")

    def test_chat_completions_requires_key(self):
        before = len(_chat_posts())
        response = self.client.post(
            "/v1/chat/completions",
            json={"messages": [{"role": "user", "content": "hi"}], "stream": False},
        )
        self.assertEqual(response.status_code, 401, response.text)
        self.assertEqual(len(_chat_posts()), before)

    def test_chat_completions_strips_authorization(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        created = self.client.post("/api/ui/keys", json={"name": "pi-omp"})
        self.assertIn(created.status_code, (200, 201), created.text)
        key = created.json()["key"]
        self.assertTrue(key.startswith("sk-thor-"), "key prefix")
        self.client.cookies.clear()
        before = len(_chat_posts())
        response = self.client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer " + key},
            json={
                "model": "qwen4-35b-a3b",
                "messages": [{"role": "user", "content": "hi"}],
                "stream": False,
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("thor-upstream-ok", response.text)
        posts = _chat_posts()
        self.assertEqual(len(posts), before + 1)
        self.assertIsNone(posts[-1]["authorization"])

    def test_search_disabled_does_not_call_search(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        saved = self.client.put("/api/ui/settings", json={"search_enabled": False})
        self.assertIn(saved.status_code, (200, 204), saved.text)
        created = self.client.post("/api/ui/conversations", json={"title": "t"})
        self.assertIn(created.status_code, (200, 201), created.text)
        conversation_id = _conversation_id(created.json())
        with _patched_search() as searched:
            response = self.client.post(
                "/api/ui/conversations/%s/messages" % conversation_id,
                json={"content": "what is the weather"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        searched.assert_not_called()

    def test_settings_round_trip(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        current = self.client.get("/api/ui/settings")
        self.assertEqual(current.status_code, 200, current.text)
        before = _settings(current.json())
        self.assertAlmostEqual(before["temperature"], 0.6)
        self.assertAlmostEqual(before["top_p"], 0.95)
        self.assertEqual(before["max_tokens"], 4096)
        self.assertTrue(before["thinking"])
        self.assertEqual(before["reasoning_effort"], "high")
        self.assertTrue(before["stream"])
        self.assertFalse(before["search_enabled"])
        updated = self.client.put(
            "/api/ui/settings",
            json={"temperature": 0.25, "system_prompt": "brief", "search_enabled": False},
        )
        self.assertIn(updated.status_code, (200, 204), updated.text)
        again = self.client.get("/api/ui/settings")
        self.assertEqual(again.status_code, 200, again.text)
        after = _settings(again.json())
        self.assertAlmostEqual(after["temperature"], 0.25)
        self.assertEqual(after["system_prompt"], "brief")
        self.assertAlmostEqual(after["top_p"], before["top_p"])
        self.assertEqual(after["max_tokens"], before["max_tokens"])
        self.assertEqual(after["reasoning_effort"], before["reasoning_effort"])
        self.assertFalse(after["search_enabled"])

    def test_search_multi_provider_validation_and_mode(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        initial = self.client.get("/api/ui/search")
        self.assertEqual(initial.status_code, 200, initial.text)
        payload = initial.json()
        self.assertEqual(payload["valid_count"], 0)
        self.assertFalse(payload["enabled"])
        self.assertEqual(payload["mode"], "random")
        self.assertEqual(
            {item["provider"] for item in payload["providers"]},
            set(gateway_app.db.SEARCH_PROVIDERS),
        )
        self.assertTrue(all(not item["usable"] for item in payload["providers"]))

        rejected = self.client.put("/api/ui/settings", json={"search_enabled": True})
        self.assertEqual(rejected.status_code, 400, rejected.text)
        self.assertIn("no valid search provider configured", rejected.text)
        no_key = self.client.put("/api/ui/search", json={"provider": "tavily", "active": True})
        self.assertEqual(no_key.status_code, 400, no_key.text)

        first = self.client.put(
            "/api/ui/search",
            json={"provider": "tavily", "api_key": "  k-tavily  ", "active": True},
        )
        self.assertEqual(first.status_code, 200, first.text)
        state1 = first.json()
        self.assertEqual(state1["valid_count"], 1)
        self.assertFalse(state1["enabled"])
        tavily = next(item for item in state1["providers"] if item["provider"] == "tavily")
        self.assertTrue(tavily["usable"])
        self.assertTrue(tavily["active"])
        self.assertTrue(tavily["has_key"])
        self.assertEqual(tavily["api_key"], "k-tavily")
        reloaded = self.client.get("/api/ui/search").json()
        self.assertEqual(
            next(item for item in reloaded["providers"] if item["provider"] == "tavily")["api_key"],
            "k-tavily",
        )

        enabled = self.client.put(
            "/api/ui/settings",
            json={"search_enabled": True, "search_mode": "merge"},
        )
        self.assertEqual(enabled.status_code, 200, enabled.text)
        self.assertTrue(enabled.json()["search_enabled"])
        self.assertEqual(enabled.json()["search_mode"], "merge")

        second = self.client.put(
            "/api/ui/search",
            json={"provider": "brave", "api_key": "k-brave", "active": True},
        )
        self.assertEqual(second.status_code, 200, second.text)
        state2 = second.json()
        self.assertEqual(state2["valid_count"], 2)
        self.assertTrue(state2["enabled"])
        self.assertEqual(state2["mode"], "merge")
        self.assertEqual(
            {item["provider"] for item in state2["providers"] if item["active"]},
            {"tavily", "brave"},
        )

        bad_mode = self.client.put("/api/ui/settings", json={"search_mode": "bad"})
        self.assertEqual(bad_mode.status_code, 400)
        self.assertEqual(
            self.client.put("/api/ui/search", json={"provider": "custom", "active": True}).status_code,
            400,
        )
        self.assertEqual(
            self.client.put(
                "/api/ui/search",
                json={"provider": "custom", "mcp_url": "ftp://bad", "active": True},
            ).status_code,
            400,
        )
        custom = self.client.put(
            "/api/ui/search",
            json={"provider": "custom", "mcp_url": "https://example.com/mcp", "active": True},
        )
        self.assertEqual(custom.status_code, 200, custom.text)
        self.assertEqual(custom.json()["valid_count"], 3)

        for provider in ("tavily", "brave"):
            left = self.client.put("/api/ui/search", json={"provider": provider, "active": False})
            self.assertEqual(left.status_code, 200, left.text)
            self.assertTrue(left.json()["enabled"])
        last = self.client.put("/api/ui/search", json={"provider": "custom", "active": False})
        self.assertEqual(last.status_code, 200, last.text)
        self.assertEqual(last.json()["valid_count"], 0)
        self.assertFalse(last.json()["enabled"])
        self.assertFalse(self.client.get("/api/ui/settings").json()["search_enabled"])
        again = self.client.put("/api/ui/settings", json={"search_enabled": True})
        self.assertEqual(again.status_code, 400, again.text)

        self.client.put("/api/ui/search", json={"provider": "exa", "api_key": "k-exa", "active": True})
        self.assertEqual(
            self.client.put("/api/ui/settings", json={"search_enabled": True}).status_code, 200
        )
        cleared = self.client.put("/api/ui/search", json={"provider": "exa", "api_key": ""})
        self.assertEqual(cleared.status_code, 200, cleared.text)
        self.assertEqual(cleared.json()["valid_count"], 0)
        self.assertFalse(cleared.json()["enabled"])
        cleared_exa = next(item for item in cleared.json()["providers"] if item["provider"] == "exa")
        self.assertEqual(cleared_exa["api_key"], "")
        self.assertFalse(cleared_exa["has_key"])
        self.assertFalse(self.client.get("/api/ui/settings").json()["search_enabled"])

    def test_search_key_payload_scoped_to_owner(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        saved = self.client.put(
            "/api/ui/search",
            json={"provider": "tavily", "api_key": "k-admin-secret", "active": True},
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        created = self.client.post(
            "/api/ui/users",
            json={"username": "alice", "password": "alice-pass-1", "role": "user"},
        )
        self.assertIn(created.status_code, (200, 201), created.text)
        self.client.post("/api/ui/logout")
        self._login("alice", "alice-pass-1")
        other = self.client.get("/api/ui/search").json()
        self.assertTrue(all(item["api_key"] == "" for item in other["providers"]))
        self.assertTrue(all(not item["has_key"] for item in other["providers"]))

    def test_usage_days_range(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        for days in (7, 14, 30):
            response = self.client.get(f"/api/ui/usage?days={days}")
            self.assertEqual(response.status_code, 200, response.text)
            data = response.json()
            self.assertEqual(data["days"], days)
            self.assertEqual(len(data["series"]), days)
        invalid = self.client.get("/api/ui/usage?days=0")
        self.assertEqual(invalid.status_code, 422, invalid.text)

    def test_docs_test_and_api_feature_toggles(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        public = self.client.get("/api/ui/config/public")
        self.assertEqual(public.status_code, 200, public.text)
        defaults = public.json()
        self.assertTrue(defaults["docs_enabled"])
        self.assertTrue(defaults["test_enabled"])
        self.assertTrue(defaults["api_enabled"])

        self.assertEqual(self.client.get("/docs").status_code, 200)
        self.assertEqual(self.client.get("/test/api/state").status_code, 200)
        unauth_v1 = self.client.post("/v1/chat/completions", json={"messages": []})
        self.assertEqual(unauth_v1.status_code, 401, unauth_v1.text)

        disabled = self.client.put(
            "/api/ui/config",
            json={"docs_enabled": False, "test_enabled": False, "api_enabled": False},
        )
        self.assertEqual(disabled.status_code, 200, disabled.text)
        self.assertFalse(disabled.json()["docs_enabled"])
        self.assertFalse(disabled.json()["test_enabled"])
        self.assertFalse(disabled.json()["api_enabled"])
        for path in (
            "/docs",
            "/openapi.json",
            "/test",
            "/test/",
            "/test/api/state",
            "/monitor/",
            "/v1/models",
            "/v1/chat/completions",
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 404, f"{path}: {response.text}")

        enabled = self.client.put(
            "/api/ui/config",
            json={"docs_enabled": True, "test_enabled": True, "api_enabled": True},
        )
        self.assertEqual(enabled.status_code, 200, enabled.text)
        self.assertTrue(enabled.json()["docs_enabled"])
        self.assertTrue(enabled.json()["test_enabled"])
        self.assertTrue(enabled.json()["api_enabled"])
        self.assertEqual(self.client.get("/docs").status_code, 200)
        self.assertEqual(self.client.get("/test/api/state").status_code, 200)
        self.assertEqual(
            self.client.post("/v1/chat/completions", json={"messages": []}).status_code, 401
        )


class ConversationTests(unittest.TestCase):
    setUp = GatewayTests.setUp
    _login = GatewayTests._login
    _setup_admin = GatewayTests._setup_admin

    def _setup_two_provider_search(self, mode):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        first = self.client.put(
            "/api/ui/search",
            json={"provider": "tavily", "api_key": "k-tavily", "active": True},
        )
        self.assertEqual(first.status_code, 200, first.text)
        second = self.client.put(
            "/api/ui/search",
            json={"provider": "brave", "api_key": "k-brave", "active": True},
        )
        self.assertEqual(second.status_code, 200, second.text)
        saved = self.client.put(
            "/api/ui/settings",
            json={"search_enabled": True, "search_mode": mode},
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        conv_id = self.client.post("/api/ui/conversations", json={"title": "search-test"}).json()["id"]
        return conv_id

    def test_merge_mode_queries_all_providers_and_dedupes(self):
        conv_id = self._setup_two_provider_search("merge")

        def fake(provider, query, config):
            if provider == "brave":
                return [
                    {"title": "B", "url": "https://b.example/", "snippet": "b"},
                    {"title": "Dup", "url": "https://dup.example/", "snippet": "first"},
                ]
            if provider == "tavily":
                return [
                    {"title": "A", "url": "https://a.example/", "snippet": "a"},
                    {"title": "Dup2", "url": "https://dup.example", "snippet": "second"},
                ]
            return []

        with _patched_search() as searched:
            searched.side_effect = fake
            response = self.client.post(
                f"/api/ui/conversations/{conv_id}/messages",
                json={"content": "explain kv cache"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(sorted(call.args[0] for call in searched.call_args_list), ["brave", "tavily"])
        payload = None
        for block in response.text.split("\n\n"):
            if block.startswith("event: search"):
                for line in block.splitlines():
                    if line.startswith("data: "):
                        payload = json.loads(line[6:])
        self.assertIsNotNone(payload)
        self.assertEqual(payload["provider"], "Brave + Tavily")
        self.assertEqual(payload["query"], "explain kv cache")
        self.assertEqual(
            [item["url"] for item in payload["results"]],
            ["https://b.example/", "https://dup.example/", "https://a.example/"],
        )
        history = self.client.get(f"/api/ui/conversations/{conv_id}").json()["messages"]
        search_rows = [
            msg for msg in history if msg["role"] == "system" and isinstance(msg.get("search_json"), dict)
        ]
        self.assertEqual(len(search_rows), 1)
        self.assertEqual(search_rows[0]["search_json"]["kind"], "web_search")
        self.assertEqual(search_rows[0]["search_json"]["query"], "explain kv cache")
        self.assertEqual(search_rows[0]["search_json"]["provider"], "Brave + Tavily")
        self.assertEqual(len(search_rows[0]["search_json"]["results"]), 3)

    def test_random_mode_falls_back_to_other_valid_provider(self):
        conv_id = self._setup_two_provider_search("random")

        def fake(provider, query, config):
            if provider == "tavily":
                raise gateway_app.SearchError("tavily down")
            return [{"title": "B", "url": "https://b.example/", "snippet": "b"}]

        def tavily_first(pool):
            pool.sort(key=lambda item: 0 if item["provider"] == "tavily" else 1)

        with _patched_search() as searched:
            searched.side_effect = fake
            with mock.patch.object(gateway_app.random, "shuffle", side_effect=tavily_first):
                response = self.client.post(
                    f"/api/ui/conversations/{conv_id}/messages",
                    json={"content": "explain kv cache"},
                )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([call.args[0] for call in searched.call_args_list], ["tavily", "brave"])
        self.assertIn("event: search", response.text)
        self.assertIn('"provider": "Brave"', response.text)
        self.assertIn("https://b.example/", response.text)
        self.assertNotIn("tavily down", response.text)

    def test_conversation_rename(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        conv_id = self.client.post("/api/ui/conversations", json={"title": "old"}).json()["id"]
        renamed = self.client.patch(f"/api/ui/conversations/{conv_id}", json={"title": "new title"})
        self.assertEqual(renamed.status_code, 200, renamed.text)
        self.assertEqual(self.client.get(f"/api/ui/conversations/{conv_id}").json()["title"], "new title")

    def test_regenerate_keeps_the_user_turn(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        conv_id = self.client.post("/api/ui/conversations", json={"title": "t"}).json()["id"]
        posted = self.client.post(f"/api/ui/conversations/{conv_id}/messages", json={"content": "hi"})
        self.assertEqual(posted.status_code, 200, posted.text)
        again = self.client.post(f"/api/ui/conversations/{conv_id}/regenerate")
        self.assertEqual(again.status_code, 200, again.text)
        loaded = self.client.get(f"/api/ui/conversations/{conv_id}").json()
        self.assertEqual([item["role"] for item in loaded["messages"]], ["user", "assistant", "assistant"])
        self.assertEqual(loaded["messages"][-1]["content"], "thor-upstream-ok")

    def test_sampling_fields_round_trip_and_validation(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        saved = self.client.put(
            "/api/ui/settings",
            json={
                "top_k": 33,
                "min_p": 0.05,
                "repeat_penalty": 1.2,
                "repeat_last_n": 128,
                "seed": 7,
                "stop": ["</s>", "###"],
            },
        )
        self.assertIn(saved.status_code, (200, 204), saved.text)
        stored = self.client.get("/api/ui/settings").json()
        self.assertEqual(stored["top_k"], 33)
        self.assertAlmostEqual(stored["min_p"], 0.05)
        self.assertAlmostEqual(stored["repeat_penalty"], 1.2)
        self.assertEqual(stored["repeat_last_n"], 128)
        self.assertEqual(stored["seed"], 7)
        self.assertEqual(stored["stop"], ["</s>", "###"])

        rejected = self.client.put("/api/ui/settings", json={"min_p": 1.5})
        self.assertEqual(rejected.status_code, 422, rejected.text)


    def test_provider_crud_and_selection_validation(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        created = self.client.post(
            "/api/ui/providers",
            json={"name": "stub", "base_url": "http://127.0.0.1:9", "model": "stub-model"},
        )
        self.assertIn(created.status_code, (200, 201), created.text)
        provider = created.json()
        self.assertFalse(provider["builtin"])
        listed = self.client.get("/api/ui/providers").json()
        self.assertEqual([item["id"] for item in listed][0], 0)
        self.assertTrue(listed[0]["builtin"])
        self.assertIn(provider["id"], [item["id"] for item in listed])

        disabled = self.client.patch(f"/api/ui/providers/{provider['id']}", json={"enabled": False})
        self.assertEqual(disabled.status_code, 200, disabled.text)
        rejected = self.client.put("/api/ui/settings", json={"provider_id": provider["id"]})
        self.assertEqual(rejected.status_code, 400, rejected.text)

        enabled = self.client.patch(f"/api/ui/providers/{provider['id']}", json={"enabled": True})
        self.assertEqual(enabled.status_code, 200, enabled.text)
        accepted = self.client.put("/api/ui/settings", json={"provider_id": provider["id"]})
        self.assertIn(accepted.status_code, (200, 204), accepted.text)
        self.assertEqual(self.client.get("/api/ui/settings").json()["provider_id"], provider["id"])

        removed = self.client.delete(f"/api/ui/providers/{provider['id']}")
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertEqual(self.client.put("/api/ui/settings", json={"provider_id": 0}).status_code, 200)

    def test_branch_copies_history_and_keeps_original(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        conv_id = self.client.post("/api/ui/conversations", json={"title": "t"}).json()["id"]
        self.client.post(f"/api/ui/conversations/{conv_id}/messages", json={"content": "first"})
        detail = self.client.get(f"/api/ui/conversations/{conv_id}").json()
        anchor = next(item for item in detail["messages"] if item["role"] == "user")
        branched = self.client.post(
            f"/api/ui/conversations/{conv_id}/branch",
            json={"message_id": anchor["id"], "content": "edited"},
        )
        self.assertIn(branched.status_code, (200, 201), branched.text)
        new_id = branched.json()["id"]
        self.assertNotEqual(new_id, conv_id)

        branch = self.client.get(f"/api/ui/conversations/{new_id}").json()
        self.assertEqual([item["role"] for item in branch["messages"]], ["user"])
        self.assertEqual(branch["messages"][0]["content"], "edited")

        original = self.client.get(f"/api/ui/conversations/{conv_id}").json()
        self.assertEqual([item["role"] for item in original["messages"]], ["user", "assistant"])

    def test_tegrastats_line_is_parsed(self):
        sys.path.insert(0, str(GATEWAY_ROOT))
        import testapi

        line = (
            "12-13-2026 23:17:36 RAM 39847/60087MB (lfb 10x4MB) CPU [0%@2600,0%@2600] "
            "GR3D_FREQ 37% cpu@42.75C tj@43.031C gpu@41.156C soc345@43.031C"
        )
        parsed = testapi.parse_tegrastats(line)
        self.assertEqual(parsed["util"], 37)
        self.assertAlmostEqual(parsed["temp"], 41.2, places=1)
        self.assertEqual(parsed["ram_used"], 39847 * 1024 * 1024)
        self.assertEqual(parsed["ram_total"], 60087 * 1024 * 1024)

        gpu = testapi.parse_tegrastats("gpu@0C")
        self.assertEqual(gpu["util"], None)
        self.assertEqual(gpu["temp"], 0.0)

    def test_native_pico_test_api_proxying(self):
        from fastapi.responses import JSONResponse

        calls = []

        async def fake_forward(request, upstream_path, strip_auth=True):
            calls.append((request.method, request.url.path, upstream_path, str(request.url.query), strip_auth))
            return JSONResponse({"upstream": upstream_path})

        with mock.patch.object(gateway_app.proxy, "native_pico", mock.AsyncMock(return_value=True)), \
                mock.patch.object(gateway_app.proxy, "forward", side_effect=fake_forward):
            self.assertEqual(self.client.get("/test/api/state").json(), {"upstream": "/status"})
            self.assertEqual(self.client.get("/test/api/state/stream").json(), {"upstream": "/api/state/stream"})
            self.assertEqual(self.client.get("/test/api/logs?after=3").json(), {"upstream": "/api/logs"})
            self.assertEqual(self.client.get("/test/api/logs/stream").json(), {"upstream": "/api/logs/stream"})
            self.assertEqual(self.client.post("/test/api/pricing", json={"a": 1}).json(), {"upstream": "/api/pricing"})
            self.assertEqual(self.client.post("/test/api/totals-reset").json(), {"upstream": "/api/totals-reset"})
            self.assertEqual(self.client.post("/test/api/bench", json={}).json(), {"upstream": "/api/bench"})
            self.assertEqual(
                self.client.get("/test/api/monitor?id=req-1").json(), {"upstream": "/api/monitor"}
            )
            self.assertEqual(self.client.post("/test/api/monitor/clear").json(), {"upstream": "/api/monitor/clear"})
            self.assertEqual(
                self.client.post("/test/tokenize", json={"content": "hi"}).json(), {"upstream": "/tokenize"}
            )
        paths = [call[2] for call in calls]
        self.assertEqual(
            paths,
            [
                "/status",
                "/api/state/stream",
                "/api/logs",
                "/api/logs/stream",
                "/api/pricing",
                "/api/totals-reset",
                "/api/bench",
                "/api/monitor",
                "/api/monitor/clear",
                "/tokenize",
            ],
        )
        logs_call = calls[2]
        self.assertEqual(logs_call[3], "after=3")

    def test_test_page_telemetry_surface(self):
        state = self.client.get("/test/api/state")
        self.assertEqual(state.status_code, 200, state.text)
        body = state.json()
        for key in ("engine", "live", "slots", "requests", "totals", "hardware", "history"):
            self.assertIn(key, body)
        self.assertIn("max_context", body["engine"])

        gpu = body["hardware"]["gpus"][0]
        for key in ("util", "temp", "mem_used", "mem_total"):
            self.assertIn(key, gpu)
        self.assertIsInstance(gpu["util"], int)
        history_gpu = body["history"]["gpus"][0]
        for key in ("util", "temp", "power"):
            self.assertIsInstance(history_gpu[key], list)

        logs = self.client.get("/test/api/logs")
        self.assertEqual(logs.status_code, 200, logs.text)
        self.assertIn("instance_id", logs.json())
        self.assertIsInstance(logs.json()["lines"], list)

        bench = self.client.post(
            "/test/api/bench",
            json={"mode": "decode", "concurrency": [1], "max_tokens": 16, "temperature": 0},
        )
        self.assertEqual(bench.status_code, 200, bench.text)
        self.assertIn("event: result", bench.text)
        self.assertIn("event: done", bench.text)

        priced = self.client.post("/test/api/pricing", json={"cost_input_per_million": 1.0})
        self.assertEqual(priced.status_code, 200, priced.text)
        reset = self.client.post("/test/api/totals-reset")
        self.assertEqual(reset.status_code, 200, reset.text)


if __name__ == "__main__":
    unittest.main()

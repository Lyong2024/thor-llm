"""Extended API, conversation, key, usage, security, proxy, and config tests.

No Thor board, no port 80, no network beyond the local stub upstream.
"""

import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from cryptography.fernet import Fernet

TESTS_DIR = Path(__file__).resolve().parent
GATEWAY_ROOT = TESTS_DIR.parent
REPO_ROOT = GATEWAY_ROOT.parent
if str(GATEWAY_ROOT) not in sys.path:
    sys.path.insert(0, str(GATEWAY_ROOT))

_TMP = tempfile.TemporaryDirectory(prefix="thor-extended-test-")
_DB_PATH = Path(_TMP.name) / "state.sqlite"
_SECRET_PATH = Path(_TMP.name) / "secret.key"
_SECRET_PATH.write_bytes(Fernet.generate_key())

_UPSTREAM_SEEN = []
_UPSTREAM_LOCK = threading.Lock()


class _UpstreamHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        return

    def _record(self, raw=b""):
        auth = None
        for key, value in self.headers.items():
            if key.lower() == "authorization":
                auth = value
                break
        try:
            payload = json.loads(raw.decode() or "{}") if raw else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            payload = None
        item = {
            "method": self.command,
            "path": self.path.split("?", 1)[0],
            "query": self.path.split("?", 1)[1] if "?" in self.path else "",
            "authorization": auth,
            "body": payload,
        }
        with _UPSTREAM_LOCK:
            _UPSTREAM_SEEN.append(item)
        return item

    def _send(self, status, body, content_type="application/json"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._record()
        path = self.path.split("?", 1)[0]
        if path == "/health":
            self._send(200, '{"status":"ok","source":"engine-health"}')
            return
        if path == "/api/health":
            self._send(200, '{"status":"ok","source":"gateway-api-health"}')
            return
        if path == "/v1/models":
            self._send(
                200,
                json.dumps({"object": "list", "data": [{"id": "stub-model", "object": "model"}]}),
            )
            return
        self._send(404, "{}")

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length else b""
        item = self._record(raw)
        path = item["path"]
        payload = item["body"] if isinstance(item["body"], dict) else {}
        if path == "/v1/chat/completions":
            if payload.get("stream"):
                user_text = "\n".join(
                    str(m.get("content", ""))
                    for m in (payload.get("messages") or [])
                    if isinstance(m, dict) and m.get("role") == "user"
                )
                marker = next(
                    (key for key in ("__tool_use_retry__", "__tool_use_always__") if key in user_text),
                    None,
                )
                if marker is not None:
                    count = 0
                    with _UPSTREAM_LOCK:
                        for seen in _UPSTREAM_SEEN:
                            body = seen.get("body")
                            if not isinstance(body, dict):
                                continue
                            if any(
                                marker in str(m.get("content", ""))
                                for m in (body.get("messages") or [])
                                if isinstance(m, dict) and m.get("role") == "user"
                            ):
                                count += 1
                    if marker == "__tool_use_always__" or count == 1:
                        content = '<tool_use name="Write" id="toolu_01">\n{"path": "x.py"}\n</tool_use>'
                    else:
                        content = "direct answer"
                    chunk = json.dumps(
                        {
                            "choices": [{"delta": {"content": content}}],
                            "timings": {"predicted_n": 1, "predicted_ms": 10},
                        }
                    )
                    self._send(200, f"data: {chunk}\n\ndata: [DONE]\n\n", "text/event-stream")
                    return
                chunk = json.dumps(
                    {
                        "choices": [{"delta": {"content": "stub-ok"}}],
                        "timings": {"predicted_n": 1, "predicted_ms": 10},
                    }
                )
                self._send(200, f"data: {chunk}\n\ndata: [DONE]\n\n", "text/event-stream")
                return
            body = json.dumps(
                {"choices": [{"message": {"role": "assistant", "content": "stub-ok"}}]}
            )
            self._send(200, body)
            return
        if path == "/tokenize":
            content = str(payload.get("content", ""))
            self._send(200, json.dumps({"tokens": [1, 2, 3], "count": len(content)}))
            return
        self._send(404, "{}")


_SERVER = ThreadingHTTPServer(("127.0.0.1", 0), _UpstreamHandler)
_SERVER.daemon_threads = True
_UPSTREAM_URL = "http://127.0.0.1:%s" % _SERVER.server_address[1]
_SERVER_THREAD = threading.Thread(
    target=_SERVER.serve_forever, name="thor-extended-upstream", daemon=True
)
_SERVER_THREAD.start()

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
    "THOR_UI_DIR": str(GATEWAY_ROOT / "static" / "ui"),
    "THOR_TEMPLATES_DIR": str(GATEWAY_ROOT / "templates"),
    "THOR_ENGINE_WEB": str(GATEWAY_ROOT / "engine" / "web"),
    "THOR_DISABLE_SAMPLER": "1",
}
_PREVIOUS_ENV = {}

# Configure the app only when this module is run by itself; when unittest
# discovery loads other test modules first, their environment/DB already owns
# the imported app and we switch environment per module in setUpModule.
if "app" not in sys.modules:
    os.environ.update(_OUR_ENV)

import app as gateway_app  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402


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


def _upstream_requests(method=None, path=None):
    with _UPSTREAM_LOCK:
        items = list(_UPSTREAM_SEEN)
    if method is not None:
        items = [item for item in items if item["method"] == method]
    if path is not None:
        items = [item for item in items if item["path"] == path]
    return items


def _sse_events(text):
    events = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        name = None
        data_lines = []
        for line in block.splitlines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if name is None and not data_lines:
            continue
        raw = "\n".join(data_lines)
        try:
            payload = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            payload = raw
        events.append((name, payload))
    return events


def _event_payloads(response, name):
    return [payload for event, payload in _sse_events(response.text) if event == name]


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
)


class _ApiTestCase(unittest.TestCase):
    def setUp(self):
        self.client = _CLIENT
        self.client.cookies.clear()
        if hasattr(gateway_app.app.state, "model_cache"):
            gateway_app.app.state.model_cache = None
        with _UPSTREAM_LOCK:
            _UPSTREAM_SEEN.clear()
        for limiter in (
            gateway_app.security.LOGIN_LIMITER,
            gateway_app.security.LOGIN_IP_LIMITER,
            gateway_app.security.PASSWORD_LIMITER,
            gateway_app.security.SIGNUP_LIMITER,
        ):
            limiter.clear()
        conn = sqlite3.connect(os.environ["THOR_DB"], timeout=5)
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            for table in _CLEAN_TABLES:
                conn.execute("DELETE FROM %s" % table)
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

    def _create_user(self, username, role="user"):
        response = self.client.post(
            "/api/ui/users",
            json={
                "username": username,
                "password": "%s-pass-1" % username,
                "role": role,
            },
        )
        self.assertIn(response.status_code, (200, 201), response.text)
        return response.json()

    def _create_key(self, name):
        response = self.client.post("/api/ui/keys", json={"name": name})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def _new_conversation(self, title=None):
        body = {} if title is None else {"title": title}
        response = self.client.post("/api/ui/conversations", json=body)
        self.assertIn(response.status_code, (200, 201), response.text)
        return response.json()["id"]

    def _post_message(self, conv_id, content):
        return self.client.post(
            "/api/ui/conversations/%s/messages" % conv_id, json={"content": content}
        )

    def _v1_chat(self, key, stream=False):
        return self.client.post(
            "/v1/chat/completions",
            headers={"Authorization": "Bearer " + key},
            json={
                "model": "qwen4-35b-a3b",
                "messages": [{"role": "user", "content": "hi"}],
                "stream": stream,
            },
        )


class ExtendedConversationTests(_ApiTestCase):
    def test_conversation_crud_and_delete_cascade(self):
        self._setup_admin()
        created = self.client.post("/api/ui/conversations", json={})
        self.assertIn(created.status_code, (200, 201), created.text)
        conv_id = created.json()["id"]
        hash_id = created.json()["hash_id"]
        self.assertEqual(str(uuid.UUID(hash_id)), hash_id)
        self.assertNotEqual(hash_id, str(conv_id))
        self.assertEqual(created.json()["title"], "新对话")
        listed = self.client.get("/api/ui/conversations").json()
        self.assertEqual([item["id"] for item in listed], [conv_id])
        self.assertEqual(listed[0]["hash_id"], hash_id)

        loaded = self.client.get("/api/ui/conversations/%s" % conv_id)
        self.assertEqual(loaded.status_code, 200, loaded.text)
        self.assertEqual(loaded.json()["hash_id"], hash_id)
        self.assertEqual(loaded.json()["messages"], [])

        renamed = self.client.patch(
            "/api/ui/conversations/%s" % conv_id, json={"title": "renamed"}
        )
        self.assertEqual(renamed.status_code, 200, renamed.text)
        self.assertEqual(renamed.json()["title"], "renamed")
        self.assertEqual(renamed.json()["hash_id"], hash_id)

        # Posting to a "新对话" conversation derives its title from the first message.
        auto_id = self._new_conversation()
        posted = self._post_message(auto_id, "first user line\nsecond line")
        self.assertEqual(posted.status_code, 200, posted.text)
        auto = self.client.get("/api/ui/conversations/%s" % auto_id).json()
        self.assertEqual(auto["title"], "first user line second line")

        removed = self.client.delete("/api/ui/conversations/%s" % conv_id)
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertEqual(self.client.get("/api/ui/conversations/%s" % conv_id).status_code, 404)
        self.assertEqual(self.client.delete("/api/ui/conversations/%s" % conv_id).status_code, 404)
        self.assertNotIn(conv_id, [item["id"] for item in self.client.get("/api/ui/conversations").json()])

        self._post_message(auto_id, "with assistant")
        conn = sqlite3.connect(os.environ["THOR_DB"], timeout=5)
        try:
            before = conn.execute(
                "SELECT COUNT(*) FROM messages WHERE conversation_id = ?", (auto_id,)
            ).fetchone()[0]
        finally:
            conn.close()
        self.assertGreaterEqual(before, 2)
        self.assertEqual(self.client.delete("/api/ui/conversations/%s" % auto_id).status_code, 200)
        conn = sqlite3.connect(os.environ["THOR_DB"], timeout=5)
        try:
            after = conn.execute(
                "SELECT COUNT(*) FROM messages WHERE conversation_id = ?", (auto_id,)
            ).fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(after, 0, "conversation delete must cascade messages")

    def test_stream_done_event_ids_match_persisted_messages(self):
        self._setup_admin()
        conv_id = self._new_conversation("stream")
        response = self._post_message(conv_id, "hello")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("event: delta", response.text)
        done = _event_payloads(response, "done")
        self.assertEqual(len(done), 1, response.text)
        payload = done[0]
        self.assertEqual(payload["content"], "stub-ok")
        self.assertIn("user_message_id", payload)
        self.assertIsInstance(payload["user_message_id"], int)
        self.assertIsInstance(payload["id"], int)
        self.assertNotEqual(payload["user_message_id"], payload["id"])
        self.assertEqual(payload["timings"]["predicted_n"], 1)

        messages = self.client.get("/api/ui/conversations/%s" % conv_id).json()["messages"]
        self.assertEqual([item["role"] for item in messages], ["user", "assistant"])
        self.assertEqual(messages[0]["id"], payload["user_message_id"])
        self.assertEqual(messages[0]["content"], "hello")
        self.assertEqual(messages[1]["id"], payload["id"])
        self.assertEqual(messages[1]["content"], "stub-ok")

    def test_regenerate_creates_variant_keeps_user_turn(self):
        self._setup_admin()
        empty = self._new_conversation("empty")
        refused = self.client.post("/api/ui/conversations/%s/regenerate" % empty)
        self.assertEqual(refused.status_code, 400, refused.text)
        self.assertEqual(
            self.client.post("/api/ui/conversations/999999/regenerate").status_code, 404
        )

        conv_id = self._new_conversation("variants")
        first = self._post_message(conv_id, "original question")
        self.assertEqual(first.status_code, 200, first.text)
        first_done = _event_payloads(first, "done")[0]
        regenerated = self.client.post("/api/ui/conversations/%s/regenerate" % conv_id)
        self.assertEqual(regenerated.status_code, 200, regenerated.text)
        second_done = _event_payloads(regenerated, "done")[0]
        self.assertNotEqual(second_done["id"], first_done["id"])
        self.assertNotIn("user_message_id", second_done)

        messages = self.client.get("/api/ui/conversations/%s" % conv_id).json()["messages"]
        self.assertEqual([item["role"] for item in messages], ["user", "assistant", "assistant"])
        self.assertEqual(messages[0]["content"], "original question")
        self.assertEqual([item["content"] for item in messages[1:]], ["stub-ok", "stub-ok"])
        self.assertEqual([item["id"] for item in messages[1:]], [first_done["id"], second_done["id"]])

    def test_branch_copies_history_and_keeps_original(self):
        self._setup_admin()
        conv_id = self._new_conversation("two turns")
        self.assertEqual(self._post_message(conv_id, "turn one").status_code, 200)
        self.assertEqual(self._post_message(conv_id, "turn two").status_code, 200)
        original = self.client.get("/api/ui/conversations/%s" % conv_id).json()
        self.assertEqual(str(uuid.UUID(original["hash_id"])), original["hash_id"])
        user_messages = [item for item in original["messages"] if item["role"] == "user"]
        self.assertEqual(len(user_messages), 2)
        second_user = user_messages[1]
        assistant = next(item for item in original["messages"] if item["role"] == "assistant")

        branched = self.client.post(
            "/api/ui/conversations/%s/branch" % conv_id,
            json={"message_id": second_user["id"], "content": "edited turn two"},
        )
        self.assertIn(branched.status_code, (200, 201), branched.text)
        new_id = branched.json()["id"]
        new_hash = branched.json()["hash_id"]
        self.assertEqual(str(uuid.UUID(new_hash)), new_hash)
        self.assertNotEqual(new_hash, original["hash_id"])
        self.assertNotEqual(new_id, conv_id)

        branch = self.client.get("/api/ui/conversations/%s" % new_id).json()
        self.assertEqual(
            [item["role"] for item in branch["messages"]], ["user", "assistant", "user"]
        )
        self.assertEqual(
            [item["content"] for item in branch["messages"]],
            ["turn one", "stub-ok", "edited turn two"],
        )

        unchanged = self.client.get("/api/ui/conversations/%s" % conv_id).json()
        self.assertEqual(
            [item["role"] for item in unchanged["messages"]],
            ["user", "assistant", "user", "assistant"],
        )

        assistant_anchor = self.client.post(
            "/api/ui/conversations/%s/branch" % conv_id,
            json={"message_id": assistant["id"], "content": "nope"},
        )
        self.assertEqual(assistant_anchor.status_code, 404, assistant_anchor.text)
        other_anchor = self.client.post(
            "/api/ui/conversations/%s/branch" % new_id,
            json={"message_id": second_user["id"], "content": "nope"},
        )
        self.assertEqual(other_anchor.status_code, 404, other_anchor.text)
        empty_content = self.client.post(
            "/api/ui/conversations/%s/branch" % conv_id,
            json={"message_id": second_user["id"], "content": ""},
        )
        self.assertEqual(empty_content.status_code, 422, empty_content.text)
        missing_conv = self.client.post(
            "/api/ui/conversations/999999/branch",
            json={"message_id": second_user["id"], "content": "nope"},
        )
        self.assertEqual(missing_conv.status_code, 404, missing_conv.text)

    def test_conversation_search_matches_title_and_message_content(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        alpha_id = self._new_conversation("Project Alpha notes")
        cook_id = self._new_conversation("Cooking")
        percent_id = self._new_conversation("50% off deal")
        plain_id = self._new_conversation("plain history")
        posted = self._post_message(cook_id, "Use the secret needle in this message")
        self.assertEqual(posted.status_code, 200, posted.text)

        by_title = self.client.get("/api/ui/conversations", params={"q": "alpha"}).json()
        self.assertEqual([item["id"] for item in by_title], [alpha_id])

        by_content = self.client.get("/api/ui/conversations", params={"q": "needle"}).json()
        self.assertEqual([item["id"] for item in by_content], [cook_id])
        self.assertIn("needle", by_content[0]["match_snippet"])
        self.assertNotIn("match_snippet", self.client.get("/api/ui/conversations", params={"q": "cooking"}).json()[0])

        escaped = self.client.get("/api/ui/conversations", params={"q": "%"}).json()
        self.assertEqual([item["id"] for item in escaped], [percent_id])

        self.assertEqual(
            {item["id"] for item in self.client.get("/api/ui/conversations", params={"q": "   "}).json()},
            {alpha_id, cook_id, percent_id, plain_id},
        )

    def test_conversation_isolation_between_users(self):
        self._setup_admin()
        self._create_user("alice")
        self._create_user("bob")
        self._login("alice", "alice-pass-1")
        conv_id = self._new_conversation("alice private")
        posted = self._post_message(conv_id, "secret question")
        self.assertEqual(posted.status_code, 200, posted.text)
        alice_detail = self.client.get("/api/ui/conversations/%s" % conv_id).json()
        user_message = next(item for item in alice_detail["messages"] if item["role"] == "user")

        self._login("bob", "bob-pass-1")
        self.assertEqual(self.client.get("/api/ui/conversations").json(), [])
        self.assertEqual(self.client.get("/api/ui/conversations/%s" % conv_id).status_code, 404)
        self.assertEqual(
            self.client.patch(
                "/api/ui/conversations/%s" % conv_id, json={"title": "stolen"}
            ).status_code,
            404,
        )
        before = len(_upstream_requests("POST", "/v1/chat/completions"))
        self.assertEqual(self._post_message(conv_id, "intrusion").status_code, 404)
        self.assertEqual(
            self.client.post("/api/ui/conversations/%s/regenerate" % conv_id).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                "/api/ui/conversations/%s/branch" % conv_id,
                json={"message_id": user_message["id"], "content": "branch"},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.delete("/api/ui/conversations/%s" % conv_id).status_code, 404
        )
        self.assertEqual(
            len(_upstream_requests("POST", "/v1/chat/completions")),
            before,
            "cross-user message attempts must not reach the engine",
        )

        self._login("alice", "alice-pass-1")
        still_there = self.client.get("/api/ui/conversations/%s" % conv_id)
        self.assertEqual(still_there.status_code, 200, still_there.text)
        self.assertEqual(still_there.json()["title"], "alice private")
        self.assertEqual(still_there.json()["messages"][0]["content"], "secret question")

        self.client.cookies.clear()
        self.assertEqual(self.client.get("/api/ui/conversations").status_code, 401)
        self.assertEqual(self.client.post("/api/ui/conversations", json={}).status_code, 401)
        self.assertEqual(self.client.get("/api/ui/conversations/%s" % conv_id).status_code, 401)

    def test_conversation_invalid_ids_and_chat_html_routes(self):
        self._setup_admin()
        self.assertEqual(self.client.get("/api/ui/conversations/not-a-number").status_code, 422)
        self.assertEqual(self.client.get("/api/ui/conversations/0").status_code, 404)
        self.assertEqual(self.client.get("/api/ui/conversations/999999").status_code, 404)
        self.assertEqual(self.client.delete("/api/ui/conversations/abc").status_code, 422)
        self.assertEqual(
            self.client.post(
                "/api/ui/conversations/abc/messages", json={"content": "hi"}
            ).status_code,
            422,
        )

        sample_uuid = "c48e408f-8c94-4c06-af87-3514f0ea0522"
        for path in (
            "/a/chat/s/42",
            "/chat/42",
            "/a/chat/s/" + sample_uuid,
            "/chat/s/" + sample_uuid,
            "/chat/" + sample_uuid,
        ):
            page = self.client.get(path)
            self.assertEqual(page.status_code, 200, path)
            self.assertIn("text/html", page.headers.get("content-type", ""))
            self.assertEqual(page.headers.get("cache-control"), "no-store")
            self.assertIn("<title>", page.text)
            self.assertNotIn("{{", page.text)
        for path in (
            "/a/chat/s/abc",
            "/chat/nope",
            "/chat/s/not-a-uuid",
            "/a/chat/s/",
            "/chat/",
            "/chat/s/",
        ):
            self.assertEqual(self.client.get(path).status_code, 404, path)

    def test_legacy_conversation_rows_receive_uuid_hash_ids(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        try:
            conn.execute(
                "CREATE TABLE conversations ("
                "id INTEGER PRIMARY KEY, user_id INTEGER, title TEXT, created_at TEXT, updated_at TEXT)"
            )
            conn.execute(
                "INSERT INTO conversations (user_id, title, created_at, updated_at) "
                "VALUES (1, 'one', 't1', 't1'), (1, 'two', 't2', 't2')"
            )
            gateway_app.db._ensure_conversation_hash_ids(conn)
            rows = conn.execute("SELECT id, hash_id FROM conversations ORDER BY id").fetchall()
            hashes = [row["hash_id"] for row in rows]
            for value in hashes:
                self.assertEqual(str(uuid.UUID(value)), value)
            self.assertEqual(len(set(hashes)), 2)
            gateway_app.db._ensure_conversation_hash_ids(conn)
            again = [
                row["hash_id"]
                for row in conn.execute("SELECT hash_id FROM conversations ORDER BY id").fetchall()
            ]
            self.assertEqual(again, hashes)
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE conversations SET hash_id = ? WHERE id = 1", (hashes[1],))
        finally:
            conn.close()


class SearchErrorEventTests(_ApiTestCase):
    def test_search_failure_emits_scoped_error_and_keeps_answer(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        saved = self.client.put(
            "/api/ui/search",
            json={"provider": "tavily", "api_key": "k-tavily", "active": True},
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        enabled = self.client.put(
            "/api/ui/settings",
            json={"search_enabled": True, "search_mode": "random"},
        )
        self.assertEqual(enabled.status_code, 200, enabled.text)
        conv_id = self._new_conversation("search-error")

        failure = gateway_app.SearchError(
            "tavily TLS handshake failed (mcp.tavily.com); fallback: "
            "tavily REST TLS handshake failed (api.tavily.com)"
        )
        with mock.patch.object(gateway_app, "search_web", side_effect=failure):
            response = self._post_message(conv_id, "hello")
        self.assertEqual(response.status_code, 200, response.text)
        errors = _event_payloads(response, "error")
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["scope"], "search")
        self.assertIn("mcp.tavily.com", errors[0]["message"])
        self.assertIn("api.tavily.com", errors[0]["message"])
        self.assertNotIn("k-tavily", errors[0]["message"])
        self.assertTrue(_event_payloads(response, "search") == [])
        done = _event_payloads(response, "done")
        self.assertEqual(len(done), 1)
        self.assertIn("content", done[0])


class StreamingStatsTests(_ApiTestCase):
    def test_web_chat_adds_no_tools_guard_for_plain_answers(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        conv_id = self._new_conversation("guard-test")
        before = len(_upstream_requests("POST", "/v1/chat/completions"))
        response = self._post_message(conv_id, "hello")
        self.assertEqual(response.status_code, 200, response.text)
        posts = _upstream_requests("POST", "/v1/chat/completions")
        self.assertGreater(len(posts), before)
        messages = posts[-1]["body"]["messages"]
        self.assertEqual(messages[0]["role"], "system")
        guard = messages[0]["content"].lower()
        self.assertIn("no external tools", guard)
        self.assertIn("<tool_use>", guard)
        self.assertIn("never emit", guard)
        self.assertEqual(messages[-2], {"role": "user", "content": "hello"})
        self.assertEqual(messages[-1]["role"], "system")
        reminder = messages[-1]["content"].lower()
        self.assertIn("plain web chat", reminder)
        self.assertIn("do not output <tool_use>", reminder)

    def test_web_chat_retries_tool_markup_with_reset(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        conv_id = self._new_conversation("retry-test")
        before = len(_upstream_requests("POST", "/v1/chat/completions"))
        response = self._post_message(conv_id, "__tool_use_retry__")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("event: reset", response.text)
        self.assertNotIn("<tool_use", response.text)
        done = _event_payloads(response, "done")
        self.assertEqual(done[0]["content"], "direct answer")
        posts = _upstream_requests("POST", "/v1/chat/completions")[before:]
        self.assertEqual(len(posts), 2)
        self.assertIn("previous attempt", posts[1]["body"]["messages"][-1]["content"].lower())
        messages = self.client.get("/api/ui/conversations/%s" % conv_id).json()["messages"]
        self.assertEqual(messages[-1]["content"], "direct answer")

    def test_web_chat_strips_tool_markup_when_all_retries_fail(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        conv_id = self._new_conversation("fallback-test")
        before = len(_upstream_requests("POST", "/v1/chat/completions"))
        response = self._post_message(conv_id, "__tool_use_always__")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("<tool_use", response.text)
        done = _event_payloads(response, "done")
        self.assertIn("不支持工具调用", done[0]["content"])
        posts = _upstream_requests("POST", "/v1/chat/completions")[before:]
        self.assertEqual(len(posts), gateway_app.MAX_TOOL_MARKUP_RETRIES + 1)

    def test_stream_emits_live_stats_and_persists_timings(self):
        self._setup_admin()
        self._login("admin", "admin-pass-1")
        conv_id = self._new_conversation("stats-test")
        response = self._post_message(conv_id, "hello")
        self.assertEqual(response.status_code, 200, response.text)
        stats = _event_payloads(response, "stats")
        self.assertGreaterEqual(len(stats), 1)
        self.assertGreaterEqual(stats[0]["tokens"], 1)
        self.assertIn("tok_s", stats[0])
        done = _event_payloads(response, "done")
        self.assertEqual(len(done), 1)
        self.assertEqual(done[0]["timings"]["predicted_n"], 1)
        row = gateway_app.db.one(
            "SELECT search_json FROM messages WHERE conversation_id = ? AND role = 'assistant' ORDER BY id DESC LIMIT 1",
            (conv_id,),
        )
        self.assertIsNotNone(row)
        meta = json.loads(row["search_json"] or "{}")
        self.assertEqual(meta["timings"]["predicted_n"], 1)


class ModelRegistryTests(_ApiTestCase):
    @staticmethod
    def _write_gguf_stub(path: Path, tensor_names: list[str]) -> None:
        import struct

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

    def test_gguf_mtp_head_detection_and_selection_env(self):
        self._setup_admin()
        with tempfile.TemporaryDirectory(prefix="thor-mtp-") as tmp:
            base = Path(tmp)
            root = base / "models"
            root.mkdir()
            model = root / "Mtp-Test.gguf"
            self._write_gguf_stub(
                model,
                ["per_layer_token_embd.weight", "blk.40.nextn.eh_proj.weight"],
            )
            selection = base / "model.env"
            env = {
                "THOR_MODEL_ROOTS": str(root),
                "THOR_MODELS_ROOT": str(root),
                "THOR_MODEL_SELECTION": str(selection),
                "THOR_ENGINE_RESTART_DISABLED": "1",
            }
            with mock.patch.dict(os.environ, env):
                listed = self.client.get("/api/ui/models")
                self.assertEqual(listed.status_code, 200, listed.text)
                names = {item["name"] for item in listed.json()["models"]}
                self.assertIn("Mtp-Test", names)
                chosen = self.client.put(
                    "/api/ui/models/default",
                    json={"path": str(model), "kind": "gguf"},
                )
                self.assertEqual(chosen.status_code, 200, chosen.text)
                text = selection.read_text(encoding="utf-8")
                self.assertIn("THOR_SELECTED_MTP=1", text)
                self.assertNotIn("THOR_SELECTED_PLE", text)

    def test_registry_persists_sqlite_records_and_hides_missing_files(self):
        self._setup_admin()
        with tempfile.TemporaryDirectory(prefix="thor-model-reg-") as tmp:
            base = Path(tmp)
            root1 = base / "map-models"
            root2 = base / "data-models"
            root1.mkdir()
            root2.mkdir()
            direct = root1 / "Fable-Test-Q8_0.gguf"
            direct.write_bytes(b"12345")
            engram = root1 / "Qwen4-35B-A3B-engram-Test-IQ4_NL.gguf_file"
            engram.write_bytes(b"engram")
            sub = root2 / "native-gguf"
            sub.mkdir()
            (sub / "part-00001-of-00002.gguf").write_bytes(b"a")
            (sub / "part-00002-of-00002.gguf").write_bytes(b"bb")
            native = base / "native-nvfp4"
            native.mkdir()
            (native / "config.json").write_text("{}", encoding="utf-8")
            (native / "model.safetensors").write_bytes(b"x" * 17)
            selection = base / "model.env"
            env = {
                "THOR_MODEL_ROOTS": os.pathsep.join([str(root1), str(root2)]),
                "THOR_MODEL_DIR": str(native),
                "THOR_MODEL_SELECTION": str(selection),
                "THOR_ENGINE_RESTART_DISABLED": "1",
            }
            with mock.patch.dict(os.environ, env):
                listed = self.client.get("/api/ui/models")
                self.assertEqual(listed.status_code, 200, listed.text)
                payload = listed.json()
                names = {item["name"]: item for item in payload["models"]}
                self.assertEqual(
                    set(names),
                    {"Fable-Test-Q8_0", "native-gguf", "native-nvfp4"},
                )
                self.assertEqual(names["Fable-Test-Q8_0"]["kind"], "gguf")
                self.assertEqual(names["native-gguf"]["shards"], 2)
                self.assertEqual(names["native-nvfp4"]["kind"], "nvfp4")
                self.assertEqual(names["Fable-Test-Q8_0"]["size"], 5)
                rows = gateway_app.db.rows(
                    "SELECT kind, name, model_path FROM model_records ORDER BY id"
                )
                recorded = {row["name"]: row["kind"] for row in rows}
                self.assertEqual(recorded.get("Fable-Test-Q8_0"), "gguf")
                self.assertEqual(recorded.get("native-gguf"), "gguf")
                self.assertEqual(recorded.get("native-nvfp4"), "nvfp4")

                chosen = self.client.put(
                    "/api/ui/models/default",
                    json={"path": str(direct), "kind": "gguf"},
                )
                self.assertEqual(chosen.status_code, 200, chosen.text)
                body = chosen.json()
                self.assertEqual(body["kind"], "gguf")
                self.assertEqual(Path(body["path"]).resolve(), direct.resolve())
                text = selection.read_text(encoding="utf-8")
                self.assertIn("THOR_SELECTED_KIND=gguf", text)
                self.assertIn(str(direct.resolve()), text)
                self.assertIn("THOR_SELECTED_PLE=", text)
                self.assertIn("Qwen4-35B-A3B-engram-Test-IQ4_NL.gguf_file", text)
                selected_rows = gateway_app.db.rows(
                    "SELECT model_id FROM model_selection WHERE id = 1"
                )
                self.assertEqual(len(selected_rows), 1)

                native_resp = self.client.put(
                    "/api/ui/models/default",
                    json={"path": str(native), "kind": "nvfp4"},
                )
                self.assertEqual(native_resp.status_code, 200, native_resp.text)
                self.assertIn("THOR_SELECTED_KIND=nvfp4", selection.read_text(encoding="utf-8"))

                engram.unlink()
                missing_ple = self.client.put(
                    "/api/ui/models/default",
                    json={"path": str(direct), "kind": "gguf"},
                )
                self.assertEqual(missing_ple.status_code, 400, missing_ple.text)
                self.assertIn("per_layer_token_embd", missing_ple.text)
                engram.write_bytes(b"engram")

                direct.unlink()
                after = self.client.get("/api/ui/models").json()
                after_names = {item["name"] for item in after["models"]}
                self.assertNotIn("Fable-Test-Q8_0", after_names)
                self.assertIn("native-gguf", after_names)
                history = gateway_app.db.rows(
                    "SELECT name FROM model_records WHERE name = 'Fable-Test-Q8_0'"
                )
                self.assertEqual(len(history), 1)
                missing = self.client.put(
                    "/api/ui/models/default",
                    json={"path": str(direct), "kind": "gguf"},
                )
                self.assertEqual(missing.status_code, 404, missing.text)


class ApiKeyFlowTests(_ApiTestCase):
    def test_secret_shown_once_list_hides_secret_and_hash_persisted(self):
        self._setup_admin()
        empty = self.client.post("/api/ui/keys", json={"name": "   "})
        self.assertEqual(empty.status_code, 400, empty.text)
        created = self._create_key("cli-key")
        raw = created["key"]
        key_id = created["id"]
        self.assertTrue(raw.startswith("sk-thor-"), raw)
        self.assertGreaterEqual(len(raw), 88)
        self.assertEqual(created["prefix"], raw[:12])

        listed_response = self.client.get("/api/ui/keys")
        self.assertEqual(listed_response.status_code, 200, listed_response.text)
        listed = listed_response.json()
        self.assertEqual(len(listed), 1)
        row = listed[0]
        self.assertEqual(row["id"], key_id)
        self.assertEqual(row["name"], "cli-key")
        self.assertEqual(row["prefix"], raw[:12])
        self.assertNotIn("key", row)
        self.assertNotIn(raw, listed_response.text)

        conn = sqlite3.connect(os.environ["THOR_DB"], timeout=5)
        conn.row_factory = sqlite3.Row
        try:
            db_row = conn.execute(
                "SELECT name, prefix, key_hash, revoked_at FROM api_keys WHERE id = ?",
                (key_id,),
            ).fetchone()
        finally:
            conn.close()
        self.assertIsNotNone(db_row)
        self.assertEqual(db_row["prefix"], raw[:12])
        self.assertEqual(db_row["key_hash"], hashlib.sha256(raw.encode()).hexdigest())
        self.assertNotEqual(db_row["key_hash"], raw)
        self.assertIsNone(db_row["revoked_at"])
        for value in db_row:
            if isinstance(value, str):
                self.assertNotIn(raw, value)

        self._create_user("alice")
        self._login("alice", "alice-pass-1")
        self.assertEqual(self.client.get("/api/ui/keys").json(), [])
        denied = self.client.delete("/api/ui/keys/%s" % key_id)
        self.assertEqual(denied.status_code, 403, denied.text)
        self.client.cookies.clear()
        self.assertEqual(self.client.delete("/api/ui/keys/%s" % key_id).status_code, 401)
        self._login("admin", "admin-pass-1")
        self.assertEqual(self.client.delete("/api/ui/keys/999999").status_code, 404)

    def test_bearer_auth_forwards_and_revoke_blocks_v1(self):
        self._setup_admin()
        created = self._create_key("v1-key")
        raw = created["key"]
        key_id = created["id"]
        self.client.cookies.clear()

        before = len(_upstream_requests())
        for headers in ({}, {"Authorization": "Bearer sk-thor-wrong"}, {"Authorization": "Basic abc"}):
            denied = self.client.get("/v1/models", headers=headers)
            self.assertEqual(denied.status_code, 401, denied.text)
        self.assertEqual(len(_upstream_requests()), before)

        models = self.client.get("/v1/models", headers={"Authorization": "Bearer " + raw})
        self.assertEqual(models.status_code, 200, models.text)
        self.assertEqual(models.json()["data"][0]["id"], "stub-model")
        calls = _upstream_requests("GET", "/v1/models")
        self.assertEqual(len(calls), 1)
        self.assertIsNone(calls[-1]["authorization"], "gateway must strip Authorization")

        chat = self._v1_chat(raw)
        self.assertEqual(chat.status_code, 200, chat.text)
        self.assertIn("stub-ok", chat.text)
        chat_calls = _upstream_requests("POST", "/v1/chat/completions")
        self.assertEqual(len(chat_calls), 1)
        self.assertIsNone(chat_calls[-1]["authorization"])

        self._login("admin", "admin-pass-1")
        revoked = self.client.delete("/api/ui/keys/%s" % key_id)
        self.assertEqual(revoked.status_code, 200, revoked.text)
        again = self.client.delete("/api/ui/keys/%s" % key_id)
        self.assertEqual(again.status_code, 200, again.text)

        self.client.cookies.clear()
        count = len(_upstream_requests())
        blocked_models = self.client.get("/v1/models", headers={"Authorization": "Bearer " + raw})
        self.assertEqual(blocked_models.status_code, 401, blocked_models.text)
        blocked_chat = self._v1_chat(raw)
        self.assertEqual(blocked_chat.status_code, 401, blocked_chat.text)
        self.assertEqual(len(_upstream_requests()), count)

    def test_disabled_user_key_rejected(self):
        self._setup_admin()
        alice = self._create_user("alice")
        self._login("alice", "alice-pass-1")
        raw = self._create_key("alice-key")["key"]
        self._login("admin", "admin-pass-1")
        disabled = self.client.patch(
            "/api/ui/users/%s" % alice["id"], json={"status": "disabled"}
        )
        self.assertEqual(disabled.status_code, 200, disabled.text)
        self.client.cookies.clear()
        denied = self._v1_chat(raw)
        self.assertEqual(denied.status_code, 401, denied.text)


class UsageScopeTests(_ApiTestCase):
    def _seed_usage(self):
        self._setup_admin()
        admin_id = next(
            row["id"]
            for row in self.client.get("/api/ui/users").json()
            if row["username"] == "admin"
        )
        alice = self._create_user("alice")
        bob = self._create_user("bob")
        admin_key = self._create_key("admin-key")
        self._login("alice", "alice-pass-1")
        alice_key = self._create_key("alice-key")
        self._login("bob", "bob-pass-1")
        bob_key = self._create_key("bob-key")
        self.client.cookies.clear()

        for key in (admin_key["key"], alice_key["key"], bob_key["key"], bob_key["key"]):
            response = self._v1_chat(key)
            self.assertEqual(response.status_code, 200, response.text)
        # An older alice request outside a 7-day window but inside 14 days.
        old_stamp = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
        conn = sqlite3.connect(os.environ["THOR_DB"], timeout=5)
        try:
            conn.execute(
                "INSERT INTO request_log (user_id, key_id, path, status, duration_ms, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (alice["id"], alice_key["id"], "/v1/chat/completions", 200, 12, old_stamp),
            )
            conn.commit()
        finally:
            conn.close()
        return {
            "admin_id": admin_id,
            "alice": alice,
            "bob": bob,
            "admin_key": admin_key,
            "alice_key": alice_key,
            "bob_key": bob_key,
        }

    def test_admin_usage_scope_days_and_breakdowns(self):
        seeded = self._seed_usage()
        self._login("admin", "admin-pass-1")
        response = self.client.get("/api/ui/usage?days=7")
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["scope"], "admin")
        self.assertEqual(data["days"], 7)
        self.assertEqual(len(data["series"]), 7)
        self.assertEqual(data["totals"]["requests"], 4)
        self.assertEqual(data["totals"]["success"], 4)
        self.assertEqual(data["totals"]["today"], 4)
        self.assertEqual(data["totals"]["active_keys"], 3)
        self.assertEqual(data["totals"]["total_keys"], 3)

        by_user = {row["username"]: row for row in data["by_user"]}
        self.assertEqual(by_user["admin"]["requests"], 1)
        self.assertEqual(by_user["alice"]["requests"], 1)
        self.assertEqual(by_user["bob"]["requests"], 2)
        by_key = {row["id"]: row for row in data["by_key"]}
        self.assertEqual(by_key[seeded["alice_key"]["id"]]["requests"], 1)
        self.assertEqual(by_key[seeded["bob_key"]["id"]]["requests"], 2)
        self.assertEqual(by_key[seeded["alice_key"]["id"]]["username"], "alice")
        self.assertEqual(len(data["recent"]), 4)
        self.assertEqual({row["username"] for row in data["recent"]}, {"admin", "alice", "bob"})

        wider = self.client.get("/api/ui/usage?days=14").json()
        self.assertEqual(len(wider["series"]), 14)
        self.assertEqual(wider["totals"]["requests"], 5)
        by_key = {row["id"]: row for row in wider["by_key"]}
        self.assertEqual(by_key[seeded["alice_key"]["id"]]["requests"], 2)
        self.assertEqual(len(wider["recent"]), 5)

        for days in (1, 30, 90):
            ok = self.client.get("/api/ui/usage?days=%s" % days)
            self.assertEqual(ok.status_code, 200, ok.text)
            self.assertEqual(len(ok.json()["series"]), days)
        for bad in (0, 91, "abc", -1):
            self.assertEqual(
                self.client.get("/api/ui/usage?days=%s" % bad).status_code, 422, str(bad)
            )

    def test_normal_user_usage_is_self_scoped(self):
        seeded = self._seed_usage()
        self._login("alice", "alice-pass-1")
        response = self.client.get("/api/ui/usage?days=14")
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["scope"], "self")
        self.assertEqual(data["days"], 14)
        self.assertEqual(data["totals"]["requests"], 2)
        self.assertEqual(data["totals"]["success"], 2)
        self.assertEqual(data["totals"]["active_keys"], 1)
        self.assertEqual(data["totals"]["total_keys"], 1)
        self.assertEqual(data["by_user"], [])
        self.assertEqual([row["id"] for row in data["by_key"]], [seeded["alice_key"]["id"]])
        self.assertEqual(data["by_key"][0]["name"], "alice-key")
        self.assertTrue(data["recent"])
        self.assertTrue(all(row["username"] is None for row in data["recent"]))
        self.assertTrue(all(row["key_name"] == "alice-key" for row in data["recent"]))
        self.assertEqual(sum(row["requests"] for row in data["series"]), 2)
        self.assertNotIn(seeded["bob_key"]["id"], [row["id"] for row in data["by_key"]])
        self.assertNotIn(seeded["admin_key"]["id"], [row["id"] for row in data["by_key"]])
        text = response.text
        self.assertNotIn("bob-key", text)
        self.assertNotIn("admin-key", text)

        self._login("bob", "bob-pass-1")
        bob_data = self.client.get("/api/ui/usage?days=7").json()
        self.assertEqual(bob_data["scope"], "self")
        self.assertEqual(bob_data["totals"]["requests"], 2)
        self.assertEqual([row["id"] for row in bob_data["by_key"]], [seeded["bob_key"]["id"]])
        self.assertEqual(
            [row["id"] for row in self.client.get("/api/ui/usage?days=90").json()["by_key"]],
            [seeded["bob_key"]["id"]],
        )


class ExtendedSecurityTests(_ApiTestCase):
    def test_csrf_origin_referer_and_same_origin_rules(self):
        self._setup_admin()
        payload = {"temperature": 0.4}
        for headers in (
            {"Origin": "http://evil.example"},
            {"Origin": "null"},
            {"Sec-Fetch-Site": "cross-site"},
            {"Referer": "http://evil.example/page"},
            {"Origin": "https://testserver"},
        ):
            denied = self.client.put("/api/ui/settings", json=payload, headers=headers)
            self.assertEqual(denied.status_code, 403, "%s: %s" % (headers, denied.text))
        self.assertEqual(
            self.client.post(
                "/api/ui/conversations", json={"title": "x"}, headers={"Origin": "http://evil.example"}
            ).status_code,
            403,
        )
        # Safe methods are not CSRF-blocked.
        self.assertEqual(
            self.client.get("/api/ui/me", headers={"Origin": "http://evil.example"}).status_code,
            200,
        )
        # Non-UI endpoints rely on bearer auth, not cookie CSRF.
        self.assertEqual(
            self.client.post(
                "/v1/chat/completions",
                json={"messages": []},
                headers={"Origin": "http://evil.example"},
            ).status_code,
            401,
        )
        for headers in (
            {"Origin": "http://testserver"},
            {"Referer": "http://testserver/"},
            {"Sec-Fetch-Site": "same-origin"},
            {"Sec-Fetch-Site": "none"},
        ):
            allowed = self.client.put("/api/ui/settings", json=payload, headers=headers)
            self.assertEqual(allowed.status_code, 200, "%s: %s" % (headers, allowed.text))

    def test_security_headers_csp_and_cookie_secure_overrides(self):
        self._setup_admin()
        self.client.cookies.clear()
        login = self.client.post(
            "/api/ui/login", json={"username": "admin", "password": "admin-pass-1"}
        )
        self.assertEqual(login.status_code, 200, login.text)
        cookie = (login.headers.get("set-cookie") or "").lower()
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=lax", cookie)
        self.assertIn("path=/", cookie)
        self.assertNotIn("; secure", cookie)

        headers = self.client.get("/api/ui/config/public").headers
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(headers.get("x-frame-options"), "DENY")
        self.assertEqual(headers.get("referrer-policy"), "no-referrer")
        self.assertEqual(
            headers.get("permissions-policy"),
            "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
        )
        csp = headers.get("content-security-policy", "")
        for directive in (
            "default-src 'self'",
            "base-uri 'self'",
            "object-src 'none'",
            "frame-ancestors 'none'",
            "form-action 'self'",
            "script-src 'self'",
            "connect-src 'self'",
        ):
            self.assertIn(directive, csp)
        script_src = [part.strip() for part in csp.split(";") if part.strip().startswith("script-src")]
        self.assertEqual(script_src, ["script-src 'self'"])
        self.assertEqual(headers.get("cache-control"), "no-store")
        self.assertNotIn("strict-transport-security", headers)
        docs_csp = self.client.get("/docs").headers.get("content-security-policy", "")
        self.assertIn("https://cdn.jsdelivr.net", docs_csp)
        self.assertIn("'unsafe-inline'", docs_csp)

        self.client.cookies.clear()
        with mock.patch.dict(os.environ, {"THOR_COOKIE_SECURE": "1"}):
            forced_secure = self.client.post(
                "/api/ui/login", json={"username": "admin", "password": "admin-pass-1"}
            )
            self.assertEqual(forced_secure.status_code, 200, forced_secure.text)
            self.assertIn("; secure", (forced_secure.headers.get("set-cookie") or "").lower())
            self.assertIn(
                "max-age=", (forced_secure.headers.get("strict-transport-security") or "").lower()
            )
        self.client.cookies.clear()
        with mock.patch.dict(
            os.environ, {"THOR_COOKIE_SECURE": "0", "THOR_TRUST_PROXY": "1"}
        ):
            forced_insecure = self.client.post(
                "/api/ui/login",
                json={"username": "admin", "password": "admin-pass-1"},
                headers={"x-forwarded-proto": "https"},
            )
            self.assertEqual(forced_insecure.status_code, 200, forced_insecure.text)
            self.assertNotIn("; secure", (forced_insecure.headers.get("set-cookie") or "").lower())
            self.assertNotIn("strict-transport-security", forced_insecure.headers)
        self.client.cookies.clear()

    def test_session_token_hash_and_auth_helper_policy(self):
        self._setup_admin()
        self.client.cookies.clear()
        login = self.client.post(
            "/api/ui/login", json={"username": "admin", "password": "admin-pass-1"}
        )
        token = login.cookies.get("thor_session")
        self.assertIsNotNone(token)
        conn = sqlite3.connect(os.environ["THOR_DB"], timeout=5)
        try:
            stored = [row[0] for row in conn.execute("SELECT token_hash FROM sessions").fetchall()]
        finally:
            conn.close()
        self.assertIn(hashlib.sha256(token.encode()).hexdigest(), stored)
        self.assertNotIn(token, stored)

        hashed = gateway_app.auth.hash_password("correct-horse-1")
        self.assertTrue(hashed.startswith("scrypt$16384$8$1$"))
        self.assertTrue(gateway_app.auth.verify_password("correct-horse-1", hashed))
        self.assertFalse(gateway_app.auth.verify_password("wrong-horse-1", hashed))
        self.assertFalse(gateway_app.auth.verify_password("x" * 1025, hashed))
        self.assertFalse(gateway_app.auth.verify_password("anything", "bogus"))
        gateway_app.auth.dummy_verify("anything")

        raw, prefix, digest = gateway_app.auth.new_api_key()
        self.assertTrue(raw.startswith("sk-thor-"))
        self.assertGreaterEqual(len(raw), 88)
        self.assertEqual(prefix, raw[:12])
        self.assertEqual(digest, hashlib.sha256(raw.encode()).hexdigest())

        limiter = gateway_app.security.RateLimiter(max_events=2, window_seconds=10)
        with mock.patch.object(gateway_app.security.time, "monotonic", return_value=100.0):
            self.assertEqual(limiter.retry_after("user:1"), 0)
            limiter.hit("user:1")
            limiter.hit("user:1")
            self.assertGreater(limiter.retry_after("user:1"), 0)
            limiter.reset("user:1")
            self.assertEqual(limiter.retry_after("user:1"), 0)
            limiter.hit("user:2")
            limiter.hit("user:2")
        with mock.patch.object(gateway_app.security.time, "monotonic", return_value=120.0):
            self.assertEqual(limiter.retry_after("user:2"), 0)
            limiter.hit("user:2")
            limiter.hit("user:2")
            self.assertGreater(limiter.retry_after("user:2"), 0)


class FeatureToggleProxyTests(_ApiTestCase):
    def test_feature_toggle_env_overrides(self):
        self._setup_admin()
        disabled = self.client.put(
            "/api/ui/config",
            json={"docs_enabled": False, "test_enabled": False, "api_enabled": False},
        )
        self.assertEqual(disabled.status_code, 200, disabled.text)
        with mock.patch.dict(
            os.environ, {"THOR_DOCS": "on", "THOR_TEST": "on", "THOR_API": "on"}
        ):
            public = self.client.get("/api/ui/config/public").json()
            self.assertTrue(public["docs_enabled"])
            self.assertTrue(public["test_enabled"])
            self.assertTrue(public["api_enabled"])
            self.assertEqual(self.client.get("/docs").status_code, 200)
            self.assertEqual(self.client.get("/test/").status_code, 200)
            self.assertEqual(self.client.post("/test/tokenize", json={"content": "x"}).status_code, 200)
            self.assertEqual(self.client.get("/v1/models").status_code, 401)
        self.assertEqual(
            self.client.get("/api/ui/config/public").json()["docs_enabled"], False
        )

        enabled = self.client.put(
            "/api/ui/config",
            json={"docs_enabled": True, "test_enabled": True, "api_enabled": True},
        )
        self.assertEqual(enabled.status_code, 200, enabled.text)
        with mock.patch.dict(
            os.environ, {"THOR_DOCS": "off", "THOR_TEST": "false", "THOR_API": "0"}
        ):
            public = self.client.get("/api/ui/config/public").json()
            self.assertFalse(public["docs_enabled"])
            self.assertFalse(public["test_enabled"])
            self.assertFalse(public["api_enabled"])
            for path in ("/docs", "/openapi.json", "/test", "/test/", "/monitor", "/v1/models"):
                self.assertEqual(self.client.get(path).status_code, 404, path)
            self.assertEqual(self.client.post("/test/tokenize", json={}).status_code, 404)
            self.assertEqual(self.client.get("/api/ui/config/public").status_code, 200)
            self.assertEqual(self.client.get("/api/ui/me").status_code, 200)
        with mock.patch.dict(os.environ, {"THOR_DOCS": "not-a-flag"}):
            self.assertEqual(self.client.get("/api/ui/config/public").json()["docs_enabled"], True)
            self.assertEqual(self.client.get("/docs").status_code, 200)

    def test_health_models_and_tokenize_proxy_contracts(self):
        self._setup_admin()
        key = self._create_key("proxy-key")["key"]
        self.client.cookies.clear()

        health = self.client.get("/health")
        self.assertEqual(health.status_code, 200, health.text)
        self.assertEqual(health.json()["source"], "engine-health")
        api_health = self.client.get("/api/health")
        self.assertEqual(api_health.status_code, 200, api_health.text)
        self.assertEqual(api_health.json()["source"], "gateway-api-health")
        self.assertEqual(_upstream_requests("GET", "/health")[-1]["authorization"], None)
        self.assertEqual(_upstream_requests("GET", "/api/health")[-1]["authorization"], None)

        self.assertEqual(self.client.get("/v1/models").status_code, 401)
        models = self.client.get("/v1/models", headers={"Authorization": "Bearer " + key})
        self.assertEqual(models.status_code, 200, models.text)
        self.assertEqual(models.json()["object"], "list")
        called = _upstream_requests("GET", "/v1/models")
        self.assertEqual(called[-1]["path"], "/v1/models")
        self.assertIsNone(called[-1]["authorization"])

        tokenize = self.client.post(
            "/test/tokenize",
            json={"content": "hello"},
            headers={"Authorization": "Bearer should-be-stripped"},
        )
        self.assertEqual(tokenize.status_code, 200, tokenize.text)
        self.assertEqual(tokenize.json(), {"tokens": [1, 2, 3], "count": 5})
        token_calls = _upstream_requests("POST", "/tokenize")
        self.assertEqual(len(token_calls), 1)
        self.assertEqual(token_calls[-1]["body"]["content"], "hello")
        self.assertIsNone(token_calls[-1]["authorization"])


class EngineConfigApiTests(_ApiTestCase):
    def test_engine_config_admin_only_validation_and_persistence(self):
        self._setup_admin()
        self._create_user("alice")
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/api/ui/engine/config").status_code, 401)
        self.assertEqual(
            self.client.put("/api/ui/engine/config", json={"threads": 4}).status_code, 401
        )
        self._login("alice", "alice-pass-1")
        self.assertEqual(self.client.get("/api/ui/engine/config").status_code, 403)
        self.assertEqual(
            self.client.put("/api/ui/engine/config", json={"threads": 4}).status_code, 403
        )

        self._login("admin", "admin-pass-1")
        with tempfile.TemporaryDirectory(prefix="thor-engine-cfg-") as tmp:
            env_file = Path(tmp) / "config" / "engine.env"
            env = {
                "THOR_ENGINE_ENV": str(env_file),
                "THOR_ENGINE_RESTART_DISABLED": "1",
            }
            with mock.patch.dict(os.environ, env):
                initial = self.client.get("/api/ui/engine/config")
                self.assertEqual(initial.status_code, 200, initial.text)
                self.assertEqual(initial.headers.get("cache-control"), "no-store")
                payload = initial.json()
                self.assertEqual(payload["values"]["context_size"], 262144)
                self.assertEqual(payload["values"]["parallel_slots"], 1)
                self.assertEqual(payload["values"]["alias"], "qwen4-35b-a3b")
                self.assertEqual(payload["env_file"], str(env_file))
                self.assertFalse(env_file.exists())

                extra = self.client.put("/api/ui/engine/config", json={"bogus": 1})
                self.assertEqual(extra.status_code, 422, extra.text)
                for bad in (
                    {"context_size": 128},
                    {"parallel_slots": 0},
                    {"kv_dtype": "q4_0"},
                    {"alias": "bad alias!"},
                    {"kv_ram_cache_gb": -1},
                    {"batch_size": 512, "ubatch_size": 1024},
                ):
                    rejected = self.client.put("/api/ui/engine/config", json=bad)
                    self.assertEqual(rejected.status_code, 400, "%s: %s" % (bad, rejected.text))
                self.assertFalse(env_file.exists(), "invalid config must not write env file")

                saved = self.client.put(
                    "/api/ui/engine/config",
                    json={
                        "context_size": 65536,
                        "parallel_slots": 2,
                        "alias": "thor-local",
                        "kv_dtype": "bf16",
                        "kv_ram_cache_gb": 1.5,
                        "threads": 4,
                        "batch_size": 1024,
                        "ubatch_size": 512,
                    },
                )
                self.assertEqual(saved.status_code, 200, saved.text)
                self.assertTrue(saved.json()["ok"])
                content = env_file.read_text(encoding="utf-8")
                self.assertIn("# Managed by /api/ui/engine/config", content)
                for line in (
                    "THOR_MAX_CONTEXT=65536",
                    "THOR_MAX_SLOTS=2",
                    "THOR_ALIAS=thor-local",
                    "THOR_KV_DTYPE=bf16",
                    "THOR_KV_RAM_CACHE_GB=1.5",
                    "THOR_THREADS=4",
                    "THOR_BATCH_SIZE=1024",
                    "THOR_UBATCH_SIZE=512",
                ):
                    self.assertIn(line, content)
                reloaded = self.client.get("/api/ui/engine/config").json()["values"]
                self.assertEqual(reloaded["context_size"], 65536)
                self.assertEqual(reloaded["parallel_slots"], 2)
                self.assertEqual(reloaded["alias"], "thor-local")
                self.assertEqual(reloaded["kv_dtype"], "bf16")
                self.assertEqual(reloaded["kv_ram_cache_gb"], 1.5)

                with mock.patch.object(
                    gateway_app.engine_config, "restart_engine", return_value=(False, "sudo denied")
                ):
                    failed = self.client.put(
                        "/api/ui/engine/config", json={"context_size": 32768}
                    )
                self.assertEqual(failed.status_code, 502, failed.text)
                self.assertIn("sudo denied", failed.text)
                self.assertEqual(
                    self.client.get("/api/ui/engine/config").json()["values"]["context_size"], 32768
                )

    def test_model_default_selection_forbidden_and_missing_paths(self):
        self._setup_admin()
        alice = self._create_user("alice")
        with tempfile.TemporaryDirectory(prefix="thor-models-") as tmp:
            root = Path(tmp) / "models"
            model_dir = root / "qwen-test"
            model_dir.mkdir(parents=True)
            (model_dir / "qwen-00001-of-00002.gguf").write_bytes(b"a")
            (model_dir / "qwen-00002-of-00002.gguf").write_bytes(b"bb")
            empty_dir = root / "empty"
            empty_dir.mkdir()
            outside = Path(tmp) / "outside.gguf"
            outside.write_bytes(b"x")
            env = {
                "THOR_MODELS_ROOT": str(root),
                "THOR_ENGINE_RESTART_DISABLED": "1",
            }
            with mock.patch.dict(os.environ, env):
                listed = self.client.get("/api/ui/models")
                self.assertEqual(listed.status_code, 200, listed.text)
                items = listed.json()["models"]
                self.assertEqual([item["name"] for item in items], ["qwen-test"])
                self.assertEqual(items[0]["shards"], 2)
                self.assertEqual(listed.json()["default"], "")

                for payload, status in (
                    ({"path": str(outside)}, 400),
                    ({"path": str(root / ".." / "outside.gguf")}, 400),
                    ({"path": str(root / "missing")}, 404),
                    ({"path": str(empty_dir)}, 400),
                ):
                    response = self.client.put("/api/ui/models/default", json=payload)
                    self.assertEqual(response.status_code, status, "%s: %s" % (payload, response.text))

                saved = self.client.put(
                    "/api/ui/models/default", json={"path": str(model_dir)}
                )
                self.assertEqual(saved.status_code, 200, saved.text)
                self.assertTrue(saved.json()["ok"])
                pointer = (root / "default.path").read_text(encoding="utf-8").strip()
                self.assertEqual(Path(pointer).resolve(), model_dir.resolve())
                again = self.client.get("/api/ui/models").json()
                self.assertEqual(Path(again["default"]).resolve(), model_dir.resolve())

                self._login("alice", "alice-pass-1")
                denied = self.client.put(
                    "/api/ui/models/default", json={"path": str(model_dir)}
                )
                self.assertEqual(denied.status_code, 403, denied.text)
                self.client.cookies.clear()
                self.assertEqual(
                    self.client.put("/api/ui/models/default", json={"path": str(model_dir)}).status_code,
                    401,
                )


if __name__ == "__main__":
    unittest.main()

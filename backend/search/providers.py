"""Search providers. No network at import."""

from __future__ import annotations

import json
import os
import queue
import shutil
import socket
import ssl
import subprocess
import threading
import time
import urllib.parse
from typing import Any

import httpx

LIMIT = 5
TIMEOUT = 20.0
PROTOCOL = "2025-03-26"


class SearchError(Exception):
    pass


def _url_host(url: str) -> str:
    try:
        return urllib.parse.urlsplit(url).hostname or "unknown"
    except Exception:
        return "unknown"


def _root_cause(exc: BaseException) -> BaseException:
    current: BaseException = exc
    seen: set[int] = set()
    while id(current) not in seen:
        seen.add(id(current))
        nxt = current.__cause__ or current.__context__
        if nxt is None:
            break
        current = nxt
    return current


def _network_error(label: str, url: str, exc: BaseException) -> SearchError:
    """Classify transport failures without ever echoing URLs or API keys."""
    host = _url_host(url)
    root = _root_cause(exc)
    root_name = type(root).__name__
    if isinstance(exc, httpx.TimeoutException) or isinstance(root, (TimeoutError, socket.timeout)):
        return SearchError(f"{label} request timeout ({host})")
    if isinstance(root, ssl.SSLError) or "SSL" in root_name or "certificate" in str(root).lower():
        return SearchError(f"{label} TLS handshake failed ({host})")
    if isinstance(root, socket.gaierror):
        return SearchError(f"{label} DNS lookup failed ({host})")
    if isinstance(root, ConnectionRefusedError) or "refused" in str(root).lower():
        return SearchError(f"{label} connection refused ({host})")
    if isinstance(exc, httpx.ConnectError):
        return SearchError(f"{label} connect failed ({host})")
    if isinstance(exc, (httpx.RemoteProtocolError, httpx.ReadError, httpx.WriteError)):
        return SearchError(f"{label} protocol error ({host})")
    return SearchError(f"{label} request failed ({host}: {root_name})")


def _combined_error(primary: SearchError, fallback: SearchError) -> str:
    first = str(primary).strip()
    second = str(fallback).strip()
    if not second or second == first:
        return first
    return f"{first}; fallback: {second}"


def search(provider: str, query: str, config: dict | None) -> list[dict]:
    text = str(query or "").strip()
    if not text:
        raise SearchError("empty query")
    settings = config if isinstance(config, dict) else {}
    name = str(provider or "").strip().lower()
    if name == "tavily":
        rows = _tavily(text, settings)
    elif name == "exa":
        rows = _exa(text, settings)
    elif name == "brave":
        rows = _brave(text, settings)
    elif name == "bocha":
        rows = _bocha(text, settings)
    elif name == "custom":
        rows = _custom(text, settings)
    else:
        raise SearchError(f"unknown provider: {provider}")
    return rows[:LIMIT]


def _key(config: dict) -> str:
    key = str(config.get("api_key") or "").strip()
    if not key:
        raise SearchError("missing api key")
    return key


def _tavily(query: str, config: dict) -> list[dict]:
    key = _key(config)
    mcp_url = f"https://mcp.tavily.com/mcp/?tavilyApiKey={urllib.parse.quote(key, safe='')}"
    try:
        return _mcp_http(mcp_url, {}, "tavily_search", query, label="tavily")
    except SearchError as mcp_exc:
        try:
            return _tavily_rest(query, key)
        except SearchError as rest_exc:
            raise SearchError(_combined_error(mcp_exc, rest_exc)) from rest_exc


def _tavily_rest(query: str, key: str) -> list[dict]:
    url = "https://api.tavily.com/search"
    try:
        response = httpx.post(
            url,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json={"query": query, "max_results": LIMIT, "search_depth": "basic"},
            timeout=TIMEOUT,
        )
    except httpx.HTTPError as exc:
        raise _network_error("tavily REST", url, exc) from exc
    _status(response, "tavily REST", _url_host(url))
    return _hits(_json(response))


def _exa(query: str, config: dict) -> list[dict]:
    key = _key(config)
    try:
        return _mcp_http(
            "https://mcp.exa.ai/mcp",
            {"x-api-key": key},
            "web_search_exa",
            query,
            label="exa",
        )
    except SearchError as mcp_exc:
        try:
            return _exa_rest(query, key)
        except SearchError as rest_exc:
            raise SearchError(_combined_error(mcp_exc, rest_exc)) from rest_exc


def _exa_rest(query: str, key: str) -> list[dict]:
    url = "https://api.exa.ai/search"
    try:
        response = httpx.post(
            url,
            headers={
                "x-api-key": key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json={
                "query": query,
                "numResults": LIMIT,
                "contents": {"text": {"maxCharacters": 500}},
            },
            timeout=TIMEOUT,
        )
    except httpx.HTTPError as exc:
        raise _network_error("exa REST", url, exc) from exc
    _status(response, "exa REST", _url_host(url))
    return _hits(_json(response))


def _brave(query: str, config: dict) -> list[dict]:
    key = _key(config)
    npx = shutil.which("npx")
    if npx:
        try:
            return _brave_stdio(npx, key, query)
        except Exception:
            pass
    return _brave_rest(key, query)


def _brave_stdio(npx: str, key: str, query: str) -> list[dict]:
    deadline = time.monotonic() + TIMEOUT
    env = dict(os.environ)
    env["BRAVE_API_KEY"] = key
    proc = subprocess.Popen(
        [npx, "-y", "@brave/brave-search-mcp-server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
        text=True,
        bufsize=1,
    )
    lines: queue.Queue[str | None] = queue.Queue()

    def _read() -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            lines.put(line)
        lines.put(None)

    threading.Thread(target=_read, daemon=True).start()
    try:
        client = _Stdio(proc, lines, deadline)
        client.request("initialize", _init_params())
        client.notify("notifications/initialized")
        result = client.request(
            "tools/call",
            {"name": "brave_web_search", "arguments": {"query": query}},
        )
        return _from_tool(result)
    finally:
        proc.kill()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass


def _brave_rest(key: str, query: str) -> list[dict]:
    url = "https://api.search.brave.com/res/v1/web/search"
    try:
        response = httpx.get(
            url,
            params={"q": query, "count": LIMIT},
            headers={"X-Subscription-Token": key, "Accept": "application/json"},
            timeout=TIMEOUT,
        )
    except httpx.HTTPError as exc:
        raise _network_error("brave", url, exc) from exc
    _status(response, "brave", _url_host(url))
    return _hits(_json(response))


def _bocha(query: str, config: dict) -> list[dict]:
    url = "https://api.bochaai.com/v1/web-search"
    try:
        response = httpx.post(
            url,
            headers={
                "Authorization": f"Bearer {_key(config)}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json={"query": query, "count": LIMIT, "summary": True},
            timeout=TIMEOUT,
        )
    except httpx.HTTPError as exc:
        raise _network_error("bocha", url, exc) from exc
    _status(response, "bocha", _url_host(url))
    payload = _json(response)
    code = payload.get("code") if isinstance(payload, dict) else None
    if code not in (None, 200, "200", 0):
        message = ""
        if isinstance(payload, dict):
            message = str(payload.get("msg") or payload.get("message") or "")
        raise SearchError(message or f"bocha code {code}")
    return _hits(payload)


def _custom(query: str, config: dict) -> list[dict]:
    url = str(config.get("mcp_url") or "").strip()
    if not url:
        raise SearchError("missing mcp url")
    headers: dict[str, str] = {}
    key = str(config.get("api_key") or "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    tool = str(config.get("tool_name") or "").strip()
    return _mcp_http(url, headers, tool, query, list_tools=not tool, label="custom MCP")


def _mcp_http(
    url: str,
    headers: dict[str, str],
    tool: str,
    query: str,
    list_tools: bool = False,
    label: str = "mcp",
) -> list[dict]:
    deadline = time.monotonic() + TIMEOUT
    host = _url_host(url)
    base = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        **headers,
    }
    try:
        with httpx.Client(timeout=httpx.Timeout(TIMEOUT), follow_redirects=True) as client:
            session = ""
            version = PROTOCOL

            def post(method: str, params: dict | None, ident: int | None) -> dict | None:
                nonlocal session, version
                left = deadline - time.monotonic()
                if left <= 0:
                    raise SearchError(f"{label} request timeout ({host})")
                body: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
                if ident is not None:
                    body["id"] = ident
                if params is not None:
                    body["params"] = params
                req_headers = dict(base)
                if session:
                    req_headers["Mcp-Session-Id"] = session
                    req_headers["MCP-Protocol-Version"] = version
                response = client.post(url, headers=req_headers, json=body, timeout=left)
                found = response.headers.get("mcp-session-id")
                if found:
                    session = found
                _status(response, label, host)
                try:
                    doc = _rpc_body(response)
                except SearchError as exc:
                    raise SearchError(f"{label} {exc} ({host})") from exc
                if doc and isinstance(doc.get("error"), dict):
                    message = str(doc["error"].get("message") or "mcp error")[:200]
                    raise SearchError(f"{label} MCP error ({host}): {message}")
                if isinstance(doc, dict):
                    agreed = (doc.get("result") or {}) if isinstance(doc.get("result"), dict) else {}
                    if agreed.get("protocolVersion"):
                        version = str(agreed["protocolVersion"])
                return doc

            post("initialize", _init_params(), 1)
            post("notifications/initialized", None, None)
            name = tool
            if list_tools:
                listed = post("tools/list", {}, 2) or {}
                name = _pick_tool(listed)
            result = post("tools/call", {"name": name, "arguments": {"query": query}}, 3)
    except SearchError:
        raise
    except httpx.HTTPError as exc:
        raise _network_error(label, url, exc) from exc
    return _from_tool(result)


def _init_params() -> dict:
    return {
        "protocolVersion": PROTOCOL,
        "capabilities": {},
        "clientInfo": {"name": "thor-gateway", "version": "1"},
    }


def _pick_tool(doc: dict) -> str:
    result = doc.get("result") if isinstance(doc, dict) else None
    tools = result.get("tools") if isinstance(result, dict) else None
    if not isinstance(tools, list):
        raise SearchError("no search tool")
    for tool in tools:
        if isinstance(tool, dict) and "search" in str(tool.get("name") or "").lower():
            return str(tool["name"])
    raise SearchError("no search tool")


def _from_tool(doc: dict | None) -> list[dict]:
    if not isinstance(doc, dict):
        raise SearchError("empty mcp result")
    if isinstance(doc.get("error"), dict):
        raise SearchError(str(doc["error"].get("message") or "mcp error"))
    result = doc.get("result")
    if isinstance(result, dict) and result.get("isError"):
        text = _error_text(result)
        raise SearchError(text or "search tool error")
    return _hits(result if result is not None else doc)


def _error_text(result: dict) -> str:
    content = result.get("content")
    if not isinstance(content, list):
        return ""
    parts = []
    for item in content:
        if isinstance(item, dict) and item.get("text"):
            parts.append(str(item["text"]))
    return " ".join(parts).strip()[:500]


def _hits(node: Any) -> list[dict]:
    found: list[dict] = []
    seen: set[str] = set()
    _walk(node, found, seen)
    if not found:
        found = _hits_from_text(_plain_text(node))
    return found[:LIMIT]


def _walk(node: Any, found: list[dict], seen: set[str]) -> None:
    if len(found) >= LIMIT:
        return
    if isinstance(node, list):
        for item in node:
            _walk(item, found, seen)
        return
    if isinstance(node, str):
        parsed = _maybe_json(node)
        if parsed is not None:
            _walk(parsed, found, seen)
        return
    if not isinstance(node, dict):
        return
    title = node.get("title") or node.get("name")
    url = node.get("url") or node.get("link")
    if isinstance(title, str) and isinstance(url, str) and url.startswith(("http://", "https://")):
        if url not in seen:
            seen.add(url)
            snippet = node.get("snippet")
            if not isinstance(snippet, str):
                snippet = node.get("content")
            if not isinstance(snippet, str):
                snippet = node.get("description")
            if not isinstance(snippet, str):
                snippet = node.get("summary")
            if not isinstance(snippet, str) and node.get("type") != "text":
                raw_text = node.get("text")
                snippet = raw_text if isinstance(raw_text, str) else ""
            found.append({"title": title, "url": url, "snippet": snippet if isinstance(snippet, str) else ""})
        return
    text = node.get("text")
    if isinstance(text, str):
        parsed = _maybe_json(text)
        if parsed is not None:
            _walk(parsed, found, seen)
            if found:
                return
    for value in node.values():
        _walk(value, found, seen)


def _hits_from_text(text: str) -> list[dict]:
    rows: list[dict] = []
    title = url = ""
    snippet_lines: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        lower = line.lower()
        if lower.startswith("title:"):
            if title and url:
                rows.append({"title": title, "url": url, "snippet": " ".join(snippet_lines).strip()})
            title = line.split(":", 1)[1].strip()
            url = ""
            snippet_lines = []
        elif lower.startswith("url:") or lower.startswith("link:"):
            url = line.split(":", 1)[1].strip()
        elif lower.startswith(("description:", "snippet:", "content:")):
            snippet_lines.append(line.split(":", 1)[1].strip())
        elif title and not url:
            title = f"{title} {line}".strip()
    if title and url:
        rows.append({"title": title, "url": url, "snippet": " ".join(snippet_lines).strip()})
    return rows


def _plain_text(node: Any) -> str:
    if isinstance(node, str):
        return node
    parts: list[str] = []

    def collect(value: Any) -> None:
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, list):
            for item in value:
                collect(item)
        elif isinstance(value, dict):
            text = value.get("text")
            if isinstance(text, str):
                parts.append(text)
            else:
                for child in value.values():
                    collect(child)

    collect(node)
    return "\n".join(parts)


def _maybe_json(text: str) -> Any:
    stripped = text.strip()
    if not stripped or stripped[0] not in "[{":
        return None
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        return None


def _json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except json.JSONDecodeError as exc:
        raise SearchError("invalid json") from exc


def _rpc_body(response: httpx.Response) -> dict | None:
    raw = response.text
    if not raw or not raw.strip():
        return None
    ctype = response.headers.get("content-type", "")
    if "text/event-stream" in ctype or raw.lstrip().startswith(("data:", "event:")):
        return _sse(raw)
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SearchError("invalid mcp response") from exc
    if not isinstance(doc, dict):
        raise SearchError("invalid mcp response")
    return doc


def _sse(raw: str) -> dict | None:
    messages: list[dict] = []
    data: list[str] = []

    def flush() -> None:
        blob = "\n".join(data).strip()
        data.clear()
        if not blob or blob == "[DONE]":
            return
        try:
            parsed = json.loads(blob)
        except json.JSONDecodeError as exc:
            raise SearchError("invalid mcp response") from exc
        if isinstance(parsed, dict):
            messages.append(parsed)

    for line in raw.splitlines():
        if line.startswith("data:"):
            data.append(line[5:].lstrip())
        elif not line.strip():
            flush()
    if data:
        flush()
    for message in reversed(messages):
        if "result" in message or "error" in message:
            return message
    return messages[-1] if messages else None


def _status(response: httpx.Response, label: str, host: str = "") -> None:
    if response.status_code >= 400:
        suffix = f" ({host})" if host else ""
        raise SearchError(f"{label} HTTP {response.status_code}{suffix}")


class _Stdio:
    def __init__(self, proc: subprocess.Popen[str], lines: queue.Queue[str | None], deadline: float) -> None:
        self.proc = proc
        self.lines = lines
        self.deadline = deadline
        self._id = 0

    def request(self, method: str, params: dict) -> dict:
        self._id += 1
        ident = self._id
        self._send({"jsonrpc": "2.0", "id": ident, "method": method, "params": params})
        while True:
            doc = self._read()
            if str(doc.get("id")) != str(ident):
                continue
            if isinstance(doc.get("error"), dict):
                raise SearchError(str(doc["error"].get("message") or "mcp error"))
            return doc

    def notify(self, method: str) -> None:
        self._send({"jsonrpc": "2.0", "method": method})

    def _send(self, body: dict) -> None:
        if self.proc.poll() is not None:
            raise RuntimeError("mcp exited")
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(body) + "\n")
        self.proc.stdin.flush()

    def _read(self) -> dict:
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError("timeout")
        try:
            line = self.lines.get(timeout=left)
        except queue.Empty as exc:
            raise TimeoutError("timeout") from exc
        if line is None:
            raise RuntimeError("mcp exited")
        text = line.strip()
        if not text:
            return self._read()
        try:
            doc = json.loads(text)
        except json.JSONDecodeError:
            return self._read()
        if not isinstance(doc, dict):
            return self._read()
        return doc

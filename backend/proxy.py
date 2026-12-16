"""Forward to the keyless engine, and serve the existing dashboard pages."""

from __future__ import annotations

import os
import time
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response, StreamingResponse

DEFAULT_UPSTREAM = "http://127.0.0.1:8091"
DEFAULT_WEB = "/zeekr_data/thor-llm/engine/web"

_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
    "content-encoding",
}


def upstream() -> str:
    return os.environ.get("THOR_ENGINE_URL", DEFAULT_UPSTREAM).rstrip("/")


def web_dir() -> Path:
    return Path(os.environ.get("THOR_ENGINE_WEB", DEFAULT_WEB))


def client(app: FastAPI) -> httpx.AsyncClient:
    existing = getattr(app.state, "http", None)
    if existing is None or existing.is_closed:
        app.state.http = httpx.AsyncClient(
            timeout=httpx.Timeout(10.0, read=None),
            follow_redirects=False,
        )
    return app.state.http


def _request_headers(request: Request, strip_auth: bool) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in request.headers.items():
        low = key.lower()
        if low in _HOP or low == "cookie":
            continue
        if strip_auth and low == "authorization":
            continue
        out[key] = value
    return out


def _response_headers(headers: httpx.Headers) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in headers.items():
        if key.lower() in _HOP:
            continue
        out[key] = value
    return out


async def native_pico(app: FastAPI) -> bool:
    """Whether the engine is the native pico-thor-qwen4 server (not llama.cpp fallback)."""
    now = time.monotonic()
    cached = getattr(app.state, "native_pico", None)
    if cached and now - cached[0] < 3.0 and cached[1] == upstream():
        return bool(cached[2])
    detected = False
    try:
        resp = await client(app).get(f"{upstream()}/api/extra/version", timeout=1.5)
        if resp.status_code == 200:
            data = resp.json()
            detected = isinstance(data, dict) and data.get("engine") == "pico-thor-qwen4"
    except Exception:
        detected = False
    app.state.native_pico = (now, upstream(), detected)
    return detected


async def forward(request: Request, upstream_path: str, strip_auth: bool = True) -> Response:
    url = upstream() + upstream_path
    if request.url.query:
        url = f"{url}?{request.url.query}"
    body = b"" if request.method in {"GET", "HEAD"} else await request.body()
    http = client(request.app)
    try:
        req = http.build_request(
            request.method,
            url,
            headers=_request_headers(request, strip_auth),
            content=body,
        )
        resp = await http.send(req, stream=True)
    except httpx.HTTPError as exc:
        return Response(
            content=f'{{"error":"{exc.__class__.__name__}"}}',
            status_code=502,
            media_type="application/json",
        )

    async def chunks():
        try:
            async for part in resp.aiter_bytes():
                yield part
        finally:
            await resp.aclose()

    media = resp.headers.get("content-type")
    return StreamingResponse(
        chunks(),
        status_code=resp.status_code,
        headers=_response_headers(resp.headers),
        media_type=media,
    )


def _safe_file(root: Path, relative: str) -> Path:
    rel = relative.replace("\\", "/").lstrip("/")
    if not rel or any(part in {"", ".", ".."} for part in rel.split("/")):
        raise HTTPException(status_code=404)
    root = root.resolve()
    target = (root / rel).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise HTTPException(status_code=404)
    return target


def _monitor_html() -> HTMLResponse:
    path = web_dir() / "monitor.html"
    if not path.is_file():
        raise HTTPException(status_code=404)
    text = path.read_text(encoding="utf-8")
    text = text.replace('href="/"', 'href="/test/"')
    return HTMLResponse(text)


def _index() -> FileResponse:
    path = web_dir() / "index.html"
    if not path.is_file():
        raise HTTPException(status_code=404)
    return FileResponse(path)


def install(app: FastAPI) -> None:
    async def redirect_monitor():
        return RedirectResponse("/monitor/", status_code=301)

    async def test_page():
        return _index()

    async def test_slash():
        return RedirectResponse("/test/", status_code=301)

    async def monitor_page():
        return _monitor_html()

    async def test_api_monitor():
        return _monitor_html()

    async def test_web(path: str):
        return FileResponse(_safe_file(web_dir(), path))

    async def test_fonts(path: str):
        return FileResponse(_safe_file(web_dir() / "fonts", path))

    async def monitor_web(path: str):
        return FileResponse(_safe_file(web_dir(), path))

    async def monitor_fonts(path: str):
        return FileResponse(_safe_file(web_dir() / "fonts", path))

    async def test_api(path: str, request: Request):
        suffix = f"/{path}" if path else ""
        return await forward(request, f"/api{suffix}", strip_auth=True)

    async def monitor_api(path: str, request: Request):
        suffix = f"/{path}" if path else ""
        return await forward(request, f"/api{suffix}", strip_auth=True)

    async def test_health(request: Request):
        return await forward(request, "/health", strip_auth=True)

    async def test_metrics(request: Request):
        return await forward(request, "/metrics", strip_auth=True)

    async def test_tokenize(request: Request):
        return await forward(request, "/tokenize", strip_auth=True)

    async def test_detokenize(request: Request):
        return await forward(request, "/detokenize", strip_auth=True)

    # app.js posts relative "v1/load" and "v1/unload" from /test/. The page is
    # unauthenticated; the public /v1 routes still require a gateway key.
    async def test_v1(path: str, request: Request):
        return await forward(request, f"/v1/{path}", strip_auth=True)

    methods = ["GET", "POST", "PUT", "DELETE", "PATCH"]
    hidden = {"include_in_schema": False}
    app.add_api_route("/test", test_slash, methods=["GET"], **hidden)
    app.add_api_route("/test/", test_page, methods=["GET"], **hidden)
    app.add_api_route("/test/api-monitor", test_api_monitor, methods=["GET"], **hidden)
    app.add_api_route("/test/health", test_health, methods=["GET"], **hidden)
    app.add_api_route("/test/metrics", test_metrics, methods=["GET"], **hidden)
    app.add_api_route("/test/tokenize", test_tokenize, methods=["POST"], **hidden)
    app.add_api_route("/test/detokenize", test_detokenize, methods=["POST"], **hidden)
    app.add_api_route("/test/api/{path:path}", test_api, methods=methods, **hidden)
    app.add_api_route("/test/v1/{path:path}", test_v1, methods=methods, **hidden)
    app.add_api_route("/test/web/{path:path}", test_web, methods=["GET"], **hidden)
    app.add_api_route("/test/fonts/{path:path}", test_fonts, methods=["GET"], **hidden)
    app.add_api_route("/monitor", redirect_monitor, methods=["GET"], **hidden)
    app.add_api_route("/api-monitor", redirect_monitor, methods=["GET"], **hidden)
    app.add_api_route("/monitor/", monitor_page, methods=["GET"], **hidden)
    app.add_api_route("/monitor/api/{path:path}", monitor_api, methods=methods, **hidden)
    app.add_api_route("/monitor/web/{path:path}", monitor_web, methods=["GET"], **hidden)
    app.add_api_route("/monitor/fonts/{path:path}", monitor_fonts, methods=["GET"], **hidden)

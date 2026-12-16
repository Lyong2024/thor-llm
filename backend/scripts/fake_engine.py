#!/usr/bin/env python3
"""Minimal stand-in for the engine, for local UI work only.

Implements just enough of the llama.cpp server surface for the gateway:

    GET  /health
    GET  /props
    GET  /v1/models
    POST /v1/chat/completions     (streaming and non-streaming)

It streams a short reasoning preamble and then a canned answer so the chat
page's thinking indicator can be exercised without a GPU.
"""

from __future__ import annotations

import argparse
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODEL = "qwen4-35b-a3b"
STARTED = time.time()
REASONING = "The user wants a short reply. I will answer OK."
MARKDOWN = "\n".join(
    [
        "这是 **加粗**、`行内代码` 与 [链接](https://example.com)。",
        "",
        "## 要点",
        "- 第一项",
        "- 第二项，带 *斜体*",
        "",
        "```python",
        "def hello(name):",
        "    return f\"hi {name}\"",
        "```",
        "",
        "| 参数 | 值 |",
        "| --- | --- |",
        "| top_k | 40 |",
        "| min_p | 0.0 |",
        "",
        "行内公式 $E=mc^2$，块级：",
        "",
        "$$a^2 + b^2 = c^2$$",
    ]
)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # keep the dev console quiet
        pass

    def _json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path.startswith("/health"):
            self._json({"status": "ok"})
        elif self.path.startswith("/props"):
            self._json(
                {
                    "model_path": "/fake/model.gguf",
                    "default_generation_settings": {"n_ctx": 262144, "n_slots": 1},
                }
            )
        elif self.path.startswith("/v1/models"):
            self._json({"object": "list", "data": [{"id": MODEL, "object": "model"}]})
        elif self.path.startswith("/slots"):
            slot = {
                "id": 0,
                "n_ctx": 262144,
                "speculative": False,
                "is_processing": False,
                "id_task": 1,
                "n_prompt_tokens": 128,
                "n_prompt_tokens_processed": 0,
                "n_prompt_tokens_cache": 0,
                "params": {"n_predict": 4096},
                "next_token": [{"has_next_token": False, "n_decoded": 0, "n_remain": -1}],
            }
            self._json([slot])
        elif self.path.startswith("/metrics"):
            elapsed = max(1.0, time.time() - STARTED)
            body = "\n".join(
                [
                    "# TYPE llamacpp:prompt_tokens_total counter",
                    f"llamacpp:prompt_tokens_total {int(elapsed * 4)}",
                    "llamacpp:prompt_tokens_cached_total %d" % int(elapsed * 2),
                    "llamacpp:prompt_seconds_total %.3f" % (elapsed * 0.05),
                    "llamacpp:tokens_predicted_total %d" % int(elapsed * 20),
                    "llamacpp:tokens_predicted_seconds_total %.3f" % elapsed,
                ]
            ).encode()
            self.send_response(200)
            self.send_header("content-type", "text/plain")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self) -> None:
        length = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            self._json({"error": "bad json"}, 400)
            return
        if not self.path.startswith("/v1/chat/completions"):
            self._json({"error": "not found"}, 404)
            return

        prompt = ""
        messages = body.get("messages") or []
        if messages:
            prompt = str(messages[-1].get("content") or "")
        if "markdown" in prompt.lower():
            answer = MARKDOWN
        elif "OK" in prompt.upper():
            answer = "OK"
        else:
            answer = f"echo: {prompt}"

        if not body.get("stream"):
            self._json(
                {
                    "id": "fake-1",
                    "object": "chat.completion",
                    "model": MODEL,
                    "choices": [
                        {"index": 0, "message": {"role": "assistant", "content": answer}, "finish_reason": "stop"}
                    ],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12},
                }
            )
            return

        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("cache-control", "no-cache")
        self.send_header("connection", "keep-alive")
        self.end_headers()

        def emit(chunk: dict) -> None:
            self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode())
            self.wfile.flush()

        for word in REASONING.split():
            emit(
                {
                    "choices": [
                        {"index": 0, "delta": {"reasoning_content": word + " "}, "finish_reason": None}
                    ]
                }
            )
            time.sleep(0.02)
        for piece in [answer]:
            emit({"choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}]})
            time.sleep(0.02)
        emit({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "timings": {"predicted_n": 12, "predicted_ms": 480, "prompt_n": 18, "prompt_ms": 60}})
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


def serve(host: str, port: int) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8091)
    args = parser.parse_args()
    server = serve(args.host, args.port)
    print(f"fake engine: http://{args.host}:{args.port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

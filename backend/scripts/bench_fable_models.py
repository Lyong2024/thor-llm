#!/usr/bin/env python3
"""Reproducible coding-capability + speed benchmark for OpenAI-compatible endpoints.

Runs four fixed coding tasks (LRU cache, ``last_index_of`` bugfix, lexicographically
smallest topological sort, SQLite aggregate query) against any OpenAI-compatible
``/chat/completions`` endpoint, collects reasoning/content plus usage/timings from
the SSE stream, automatically extracts fenced code, and verifies the result in a
controlled environment (isolated Python subprocess with a wall-clock timeout for
Python tasks, in-memory sqlite3 with an authorizer/progress guard for SQL).

No third-party dependencies; standard library only.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timezone

VERIFY_TIMEOUT_S = 5.0

_LANG_ALIASES = {
    "python": {"python", "py", "python3"},
    "sql": {"sql", "sqlite", "sqlite3", "postgresql", "postgres", "mysql"},
}


# --------------------------------------------------------------------------- #
# Task definitions
# --------------------------------------------------------------------------- #

LRU_PROMPT = """Implement an LRU cache in Python. Provide a class `LRUCache` with:
- `LRUCache(capacity: int)`
- `get(key: int) -> int`: return the stored value or -1 if absent; counts as a use
- `put(key: int, value: int)`: insert or update; if capacity is exceeded, evict the least recently used entry
Both operations must run in O(1) average time. Reply with a single ```python code block containing only the implementation."""

BUGFIX_PROMPT = """The following Python function is supposed to return the index of the last occurrence of `target` in a sorted list `nums` (which may contain duplicates), or -1 if `target` is not present. It has bugs.

```python
def last_index_of(nums, target):
    lo, hi = 0, len(nums) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if nums[mid] < target:
            lo = mid + 1
        else:
            hi = mid
    return lo if nums and nums[lo] == target else -1
```

This version returns the first occurrence instead of the last and mishandles some edge cases. Fix it. Reply with a single ```python code block containing the corrected function."""

TOPO_PROMPT = """Write a Python function `topo_sort(n, edges)` that returns the lexicographically smallest topological ordering of the directed graph with nodes 0..n-1 and edges as `(u, v)` pairs (u -> v). If the graph contains a cycle, return an empty list. Reply with a single ```python code block containing only the implementation."""

SQL_PROMPT = """Given an SQLite database with tables:
students(id INTEGER PRIMARY KEY, name TEXT)
scores(id INTEGER PRIMARY KEY, student_id INTEGER, score REAL)

Write a single SQL query that returns, for each student whose average score is at least 80, the columns: student name, total score, and average score. Order the result by total score descending, then by student name ascending. Reply with a single ```sql code block."""

TASKS = [
    {"id": "lru", "lang": "python", "prompt": LRU_PROMPT},
    {"id": "bugfix", "lang": "python", "prompt": BUGFIX_PROMPT},
    {"id": "topo", "lang": "python", "prompt": TOPO_PROMPT},
    {"id": "sql", "lang": "sql", "prompt": SQL_PROMPT},
]

# --------------------------------------------------------------------------- #
# Verification harnesses (executed inside an isolated subprocess for Python)
# --------------------------------------------------------------------------- #

_LRU_TESTS = r'''
c = LRUCache(2)
assert c.get(1) == -1, "get on empty cache"
c.put(1, 1)
c.put(2, 2)
assert c.get(1) == 1, "get existing key"
c.put(3, 3)
assert c.get(2) == -1, "evict least recently used"
assert c.get(1) == 1
assert c.get(3) == 3
c.put(1, 10)
assert c.get(1) == 10, "update existing key"
c.put(4, 4)
assert c.get(3) == -1, "update refreshed recency"
assert c.get(1) == 10
assert c.get(4) == 4

c2 = LRUCache(1)
c2.put(1, 1)
assert c2.get(1) == 1
c2.put(2, 2)
assert c2.get(1) == -1
assert c2.get(2) == 2

c3 = LRUCache(2)
c3.put(1, 1)
c3.put(2, 2)
c3.put(1, 5)
c3.put(3, 3)
assert c3.get(1) == 5
assert c3.get(2) == -1
assert c3.get(3) == 3
'''

_BUGFIX_TESTS = r'''
assert last_index_of([], 5) == -1, "empty list"
assert last_index_of([5], 5) == 0, "single present"
assert last_index_of([5], 3) == -1, "single absent"
assert last_index_of([1, 2, 2, 2, 3], 2) == 3, "duplicates"
assert last_index_of([1, 2, 2, 2, 3], 1) == 0, "first element"
assert last_index_of([1, 2, 2, 2, 3], 3) == 4, "last element"
assert last_index_of([1, 2, 2, 2, 3], 0) == -1, "below range"
assert last_index_of([1, 2, 2, 2, 3], 4) == -1, "above range"
assert last_index_of([2, 2], 2) == 1, "all equal"
assert last_index_of([-5, -5, -2, 0], -5) == 1, "negative duplicates"
assert last_index_of([-5, -5, -2, 0], -2) == 2, "negative unique"
assert last_index_of([1, 1, 2, 2, 2, 4, 4], 4) == 6, "multi block"
'''

_TOPO_TESTS = r'''
assert topo_sort(0, []) == [], "empty graph"
assert topo_sort(1, []) == [0], "single node"
assert topo_sort(4, [(0, 1), (0, 2), (1, 3), (2, 3)]) == [0, 1, 2, 3], "diamond"
assert topo_sort(3, [(2, 0)]) == [1, 2, 0], "lexicographic tie"
assert topo_sort(4, [(0, 2), (1, 2)]) == [0, 1, 2, 3], "two sources"
assert topo_sort(4, [(0, 1), (0, 2)]) == [0, 1, 2, 3], "choose smaller child"
assert topo_sort(3, [(0, 1), (1, 2), (2, 0)]) == [], "cycle"
'''

_PYTHON_CHECKS = {
    "lru": (_LRU_TESTS, "LRU_TESTS_PASS"),
    "bugfix": (_BUGFIX_TESTS, "FIX_TESTS_PASS"),
    "topo": (_TOPO_TESTS, "TOPO_TESTS_PASS"),
}

# Runner executes solution + tests in one namespace with ``__name__ = "solution"``
# so any embedded demo ``if __name__ == "__main__"`` block is not triggered.
_PY_RUNNER = r'''
import base64, sys, traceback
code = base64.b64decode(sys.argv[1]).decode("utf-8")
tests = base64.b64decode(sys.argv[2]).decode("utf-8")
ns = {"__name__": "solution"}
try:
    exec(compile(code, "solution.py", "exec"), ns)
    exec(compile(tests, "tests.py", "exec"), ns)
except BaseException:
    traceback.print_exc(limit=8)
    sys.exit(1)
sys.stdout.write("__BENCH_PASS__\n")
'''

SQL_EXPECTED_ROWS = [
    ("Alice", 170.0, 85.0),
    ("Bob", 160.0, 80.0),
    ("Carol", 160.0, 80.0),
]


# --------------------------------------------------------------------------- #
# Output extraction
# --------------------------------------------------------------------------- #

def extract_code(text: str, lang: str | None = None) -> str:
    """Extract the best fenced code block (preferring ``lang``), else raw text."""
    if not text:
        return ""
    blocks: list[tuple[str, str]] = []
    pos = 0
    while True:
        start = text.find("```", pos)
        if start < 0:
            break
        header_end = text.find("\n", start + 3)
        if header_end < 0:
            break
        header = text[start + 3:header_end].strip()
        # Only treat the line as a fence opener if it looks like an info string.
        if any(ch.isspace() for ch in header) or header.startswith("`"):
            pos = start + 3
            continue
        body_start = header_end + 1
        close = text.find("```", body_start)
        if close < 0:
            blocks.append((header.lower(), text[body_start:]))
            break
        blocks.append((header.lower(), text[body_start:close]))
        pos = close + 3
    if not blocks:
        return text.strip()
    if lang:
        aliases = _LANG_ALIASES.get(lang.lower(), {lang.lower()})
        matching = [body for label, body in blocks if label in aliases]
        if matching:
            return max(matching, key=len).strip()
    return max((body for _, body in blocks), key=len).strip()


# --------------------------------------------------------------------------- #
# SSE stream parsing and metrics
# --------------------------------------------------------------------------- #

def iter_sse_payloads(lines):
    """Yield JSON objects from SSE ``data:`` lines, stopping at ``[DONE]``.

    Handles ``bytes`` or ``str`` lines, multi-line data payloads, and servers
    that omit blank-line separators between events. Malformed JSON is skipped.
    """

    def decode(raw):
        if isinstance(raw, (bytes, bytearray)):
            return raw.decode("utf-8", errors="replace")
        return str(raw)

    buf: list[str] = []

    def flush():
        nonlocal buf
        if not buf:
            return None, False
        blob = "\n".join(buf).strip()
        buf = []
        if not blob:
            return None, False
        if blob == "[DONE]":
            return None, True
        try:
            return json.loads(blob), False
        except (json.JSONDecodeError, ValueError):
            return None, False

    for raw in lines:
        line = decode(raw).rstrip("\r\n")
        if line.startswith("data:"):
            value = line[5:]
            if value.startswith(" "):
                value = value[1:]
            if buf:
                # If the previous buffered data is already complete JSON, emit it
                # (servers that omit blank lines); otherwise keep accumulating.
                blob = "\n".join(buf)
                if blob.strip() == "[DONE]":
                    return
                try:
                    obj = json.loads(blob)
                except (json.JSONDecodeError, ValueError):
                    buf.append(value)
                    continue
                buf = [value]
                yield obj
                if value.strip() == "[DONE]":
                    return
                continue
            buf.append(value)
            if value.strip() == "[DONE]":
                return
            continue
        if not line.strip():
            obj, done = flush()
            if done:
                return
            if obj is not None:
                yield obj
    obj, done = flush()
    if obj is not None and not done:
        yield obj


def compute_metrics(result: dict) -> dict:
    """Normalize TTFT/wall/throughput from engine timings or usage fallbacks."""
    usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
    timings = result.get("timings") if isinstance(result.get("timings"), dict) else {}
    wall = float(result.get("wall_s") or 0.0)
    ttft_raw = result.get("ttft_s")
    ttft = float(ttft_raw) if ttft_raw is not None else wall

    prompt_n = timings.get("prompt_n")
    if prompt_n in (None, "", 0):
        prompt_n = usage.get("prompt_tokens") or 0
    prompt_n = int(prompt_n or 0)

    predicted_n = timings.get("predicted_n")
    if predicted_n in (None, "", 0):
        predicted_n = usage.get("completion_tokens") or result.get("chunks") or 0
    predicted_n = int(predicted_n or 0)

    prompt_tps = timings.get("prompt_per_second")
    if prompt_tps is None:
        prompt_tps = prompt_n / max(ttft, 1e-4) if prompt_n else 0.0
    decode_tps = timings.get("predicted_per_second")
    if decode_tps is None:
        gen_time = wall - ttft
        if predicted_n > 1 and gen_time > 1e-4:
            decode_tps = (predicted_n - 1) / gen_time
        elif predicted_n and wall > 0:
            decode_tps = predicted_n / wall
        else:
            decode_tps = 0.0

    return {
        "ttft_s": round(ttft, 4),
        "wall_s": round(wall, 4),
        "prompt_n": prompt_n,
        "predicted_n": predicted_n,
        "prefill_tps": round(float(prompt_tps or 0.0), 3),
        "decode_tps": round(float(decode_tps or 0.0), 3),
        "chunks": int(result.get("chunks") or 0),
    }


def load_api_key(path: str) -> str:
    if not path:
        return ""
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            key = line.strip()
            if key:
                return key
    return ""


def stream_chat(
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict],
    *,
    max_tokens: int = 1024,
    temperature: float | None = None,
    top_p: float | None = None,
    top_k: int | None = None,
    min_p: float | None = None,
    presence_penalty: float | None = None,
    enable_thinking: bool | None = None,
    timeout: float = 600.0,
    urlopen=urllib.request.urlopen,
) -> dict:
    """POST a streaming chat completion and collect text, reasoning and timings."""
    url = base_url.rstrip("/") + "/chat/completions"
    payload: dict = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if temperature is not None:
        payload["temperature"] = temperature
    if top_p is not None:
        payload["top_p"] = top_p
    if top_k is not None:
        payload["top_k"] = top_k
    if min_p is not None:
        payload["min_p"] = min_p
    if presence_penalty is not None:
        payload["presence_penalty"] = presence_penalty
    if enable_thinking is not None:
        payload["chat_template_kwargs"] = {"enable_thinking": enable_thinking}
    headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"
    )

    t0 = time.perf_counter()
    ttft: float | None = None
    chunks = 0
    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    usage: dict = {}
    timings: dict = {}
    error: str | None = None
    try:
        with urlopen(req, timeout=timeout) as resp:
            for obj in iter_sse_payloads(resp):
                if not isinstance(obj, dict):
                    continue
                err = obj.get("error")
                if err:
                    if isinstance(err, dict):
                        err = err.get("message") or json.dumps(err, ensure_ascii=False)
                    error = str(err)
                    continue
                if isinstance(obj.get("usage"), dict) and obj["usage"]:
                    usage = obj["usage"]
                if isinstance(obj.get("timings"), dict):
                    timings = obj["timings"]
                choices = obj.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                text = delta.get("content")
                reason = delta.get("reasoning_content")
                if reason is None:
                    reason = delta.get("reasoning")
                if not isinstance(text, str):
                    text = ""
                if not isinstance(reason, str):
                    reason = ""
                if text:
                    content_parts.append(text)
                if reason:
                    reasoning_parts.append(reason)
                if text or reason:
                    chunks += 1
                    if ttft is None:
                        ttft = time.perf_counter() - t0
    except Exception as exc:  # noqa: BLE001 - report transport errors in JSON
        error = f"{type(exc).__name__}: {exc}"
        body = getattr(exc, "read", None)
        if callable(body):
            try:
                snippet = body().decode("utf-8", "replace")[:500].strip()
                if snippet:
                    error = f"{error}: {snippet}"
            except Exception:  # noqa: BLE001
                pass
    wall = time.perf_counter() - t0
    if ttft is None:
        ttft = wall
    return {
        "content": "".join(content_parts),
        "reasoning": "".join(reasoning_parts),
        "usage": usage,
        "timings": timings,
        "chunks": chunks,
        "ttft_s": round(ttft, 4),
        "wall_s": round(wall, 4),
        "error": error,
    }


# --------------------------------------------------------------------------- #
# Task verification
# --------------------------------------------------------------------------- #

def _tail(path: str, limit: int = 4000) -> str:
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            if size > limit:
                fh.seek(size - limit)
            return fh.read().decode("utf-8", errors="replace").strip()
    except OSError:
        return ""


def verify_python(
    code: str,
    tests_source: str,
    pass_detail: str,
    *,
    timeout: float = VERIFY_TIMEOUT_S,
) -> tuple[bool, str]:
    """Run ``code`` + ``tests_source`` in an isolated subprocess with a timeout."""
    if not code or not code.strip():
        return False, "NO_CODE"
    encoded_code = base64.b64encode(code.encode("utf-8")).decode("ascii")
    encoded_tests = base64.b64encode(tests_source.encode("utf-8")).decode("ascii")
    with tempfile.TemporaryDirectory(prefix="bench_verify_") as tmp:
        out_path = os.path.join(tmp, "stdout.txt")
        err_path = os.path.join(tmp, "stderr.txt")
        with open(out_path, "wb") as fo, open(err_path, "wb") as fe:
            try:
                proc = subprocess.Popen(
                    [sys.executable, "-I", "-c", _PY_RUNNER, encoded_code, encoded_tests],
                    stdin=subprocess.DEVNULL,
                    stdout=fo,
                    stderr=fe,
                    cwd=tmp,
                    env=os.environ.copy(),
                )
            except OSError as exc:
                return False, f"SPAWN_ERROR: {exc}"
            try:
                proc.wait(timeout=timeout)
                timed_out = False
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pass
                timed_out = True
        if timed_out:
            return False, f"TIMEOUT after {timeout:g}s"
        stdout = _tail(out_path)
        stderr = _tail(err_path)
        if proc.returncode == 0 and "__BENCH_PASS__" in stdout:
            return True, pass_detail
        detail = (stderr or stdout or f"exit code {proc.returncode}").strip()
        if len(detail) > 2000:
            detail = detail[-2000:]
        return False, detail or f"exit code {proc.returncode}"


def _sqlite_authorizer(action, arg1, arg2, dbname, source):
    allowed = {
        getattr(sqlite3, name)
        for name in (
            "SQLITE_SELECT",
            "SQLITE_READ",
            "SQLITE_FUNCTION",
            "SQLITE_RECURSIVE",
            "SQLITE_TRANSACTION",
        )
        if hasattr(sqlite3, name)
    }
    if action in allowed:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def verify_sql(sql: str, *, timeout: float = VERIFY_TIMEOUT_S) -> tuple[bool, str]:
    """Validate a single read-only SQL query against an in-memory SQLite fixture."""
    if not sql or not sql.strip():
        return False, "NO_CODE"
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("CREATE TABLE students (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute(
            "CREATE TABLE scores (id INTEGER PRIMARY KEY, student_id INTEGER, score REAL)"
        )
        conn.executemany(
            "INSERT INTO students (id, name) VALUES (?, ?)",
            [(1, "Alice"), (2, "Bob"), (3, "Carol"), (4, "Dave")],
        )
        conn.executemany(
            "INSERT INTO scores (id, student_id, score) VALUES (?, ?, ?)",
            [
                (1, 1, 90.0),
                (2, 1, 80.0),
                (3, 2, 80.0),
                (4, 2, 80.0),
                (5, 3, 70.0),
                (6, 3, 90.0),
                (7, 4, 50.0),
                (8, 4, 60.0),
            ],
        )
        conn.commit()
        conn.set_authorizer(_sqlite_authorizer)
        # Abort runaway recursive CTEs: ~timeout seconds before SQLite returns.
        deadline = time.monotonic() + timeout
        ticks = 0

        def progress():
            nonlocal ticks
            ticks += 1
            if ticks % 200 == 0 and time.monotonic() > deadline:
                return 1
            return 0

        conn.set_progress_handler(progress, 1000)
        cur = conn.execute(sql.strip())
        raw_rows = cur.fetchall()
        if len(raw_rows) and len(raw_rows[0]) != 3:
            return False, f"EXPECTED 3 COLUMNS, got {len(raw_rows[0])}"
        rows = []
        for row in raw_rows:
            if len(row) != 3:
                return False, f"EXPECTED 3 COLUMNS, got {len(row)}"
            name, total, avg = row
            if name is None or total is None or avg is None:
                return False, f"NULL in row: {row!r}"
            rows.append((str(name), float(total), float(avg)))
    except sqlite3.Error as exc:
        return False, f"SQLITE_ERROR: {exc}"
    except Exception as exc:  # noqa: BLE001 - e.g. numeric conversion failure
        return False, f"SQL_EVAL_ERROR: {exc}"
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass
    if rows != SQL_EXPECTED_ROWS:
        return False, f"ROWS_MISMATCH: expected {SQL_EXPECTED_ROWS!r}, got {rows!r}"
    return True, f"rows={rows}"


def verify_task(task_id: str, code: str, *, timeout: float = VERIFY_TIMEOUT_S) -> tuple[bool, str]:
    if task_id == "sql":
        return verify_sql(code, timeout=timeout)
    check = _PYTHON_CHECKS.get(task_id)
    if check is None:
        raise ValueError(f"unknown task id: {task_id}")
    tests_source, pass_detail = check
    return verify_python(code, tests_source, pass_detail, timeout=timeout)


# --------------------------------------------------------------------------- #
# Reporting / CLI
# --------------------------------------------------------------------------- #

def _run_task(task: dict, args, api_key: str) -> dict:
    raw = stream_chat(
        args.base_url,
        api_key,
        args.model,
        [{"role": "user", "content": task["prompt"]}],
        max_tokens=args.max_tokens,
        temperature=args.temperature,
        top_p=args.top_p,
        top_k=args.top_k,
        min_p=args.min_p,
        presence_penalty=args.presence_penalty,
        enable_thinking=args.enable_thinking,
        timeout=args.request_timeout,
    )
    code = extract_code(raw["content"], task["lang"]) if not raw["error"] else ""
    if raw["error"]:
        passed, detail = False, f"REQUEST_ERROR: {raw['error']}"
    elif not code.strip():
        passed, detail = False, "NO_CODE_EXTRACTED"
    else:
        try:
            passed, detail = verify_task(task["id"], code, timeout=args.verify_timeout)
        except Exception as exc:  # noqa: BLE001 - keep report complete
            passed, detail = False, f"VERIFY_ERROR: {type(exc).__name__}: {exc}"
    metrics = compute_metrics(raw)
    return {
        "id": task["id"],
        "lang": task["lang"],
        "passed": bool(passed),
        "detail": detail,
        "wall_s": metrics["wall_s"],
        "ttft_s": metrics["ttft_s"],
        "chunks": metrics["chunks"],
        "reasoning_chars": len(raw["reasoning"]),
        "content_chars": len(raw["content"]),
        "code_lines": len(code.splitlines()),
        "usage": raw["usage"],
        "timings": raw["timings"],
        "decode_tps": metrics["decode_tps"],
        "prefill_tps": metrics["prefill_tps"],
        "predicted_n": metrics["predicted_n"],
        "prompt_n": metrics["prompt_n"],
        "code": code,
    }


def build_report(args, api_key: str) -> dict:
    started = time.monotonic()
    tasks = [_run_task(task, args, api_key) for task in TASKS]
    elapsed = time.monotonic() - started
    passed = sum(1 for t in tasks if t["passed"])
    decode_vals = [t["decode_tps"] for t in tasks if t["decode_tps"]]
    prefill_vals = [t["prefill_tps"] for t in tasks if t["prefill_tps"]]
    return {
        "label": args.label or args.model,
        "model": args.model,
        "base_url": args.base_url,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "config": {
            "max_tokens": args.max_tokens,
            "temperature": args.temperature,
            "top_p": args.top_p,
            "top_k": args.top_k,
            "min_p": args.min_p,
            "presence_penalty": args.presence_penalty,
            "thinking": args.thinking,
            "request_timeout_s": args.request_timeout,
            "verify_timeout_s": args.verify_timeout,
        },
        "tasks": tasks,
        "summary": {
            "passed": passed,
            "total": len(tasks),
            "pass_rate": round(passed / len(tasks), 3) if tasks else 0.0,
            "avg_ttft_s": round(sum(t["ttft_s"] for t in tasks) / len(tasks), 4) if tasks else 0.0,
            "avg_prefill_tps": round(sum(prefill_vals) / len(prefill_vals), 3) if prefill_vals else 0.0,
            "avg_decode_tps": round(sum(decode_vals) / len(decode_vals), 3) if decode_vals else 0.0,
            "total_wall_s": round(elapsed, 3),
        },
    }


def format_summary_table(report: dict) -> str:
    label = report.get("label", "")
    model = report.get("model", "")
    lines = [
        f"Benchmark: label={label} model={model} endpoint={report.get('base_url', '')}",
        f"{'task':<8} {'pass':<5} {'ttft_s':>8} {'prompt_tps':>10} {'decode_tps':>10} {'wall_s':>8} {'pred_n':>7}  detail",
        "-" * 90,
    ]
    for task in report.get("tasks", []):
        detail = " ".join(str(task.get("detail", "")).split())[:56]
        lines.append(
            f"{task.get('id', ''):<8} {'PASS' if task.get('passed') else 'FAIL':<5} "
            f"{task.get('ttft_s', 0.0):>8.3f} {task.get('prefill_tps', 0.0):>10.2f} "
            f"{task.get('decode_tps', 0.0):>10.2f} {task.get('wall_s', 0.0):>8.3f} "
            f"{task.get('predicted_n', 0):>7d}  {detail}"
        )
    summary = report.get("summary", {})
    lines.append("-" * 90)
    lines.append(
        f"passed {summary.get('passed', 0)}/{summary.get('total', 0)} "
        f"avg_ttft={summary.get('avg_ttft_s', 0.0):.3f}s "
        f"avg_prefill={summary.get('avg_prefill_tps', 0.0):.2f} tok/s "
        f"avg_decode={summary.get('avg_decode_tps', 0.0):.2f} tok/s "
        f"total_wall={summary.get('total_wall_s', 0.0):.2f}s"
    )
    return "\n".join(lines)


def parse_args(argv: list[str] | None = None):
    ap = argparse.ArgumentParser(
        description="Coding + speed benchmark for OpenAI-compatible endpoints"
    )
    ap.add_argument("--base-url", default="http://127.0.0.1:8000/v1", help="OpenAI-compatible base URL (ending in /v1)")
    ap.add_argument("--api-key-file", default="", help="File containing the API key (Bearer token)")
    ap.add_argument("--model", default="qwen4-35b-a3b", help="Model name/alias")
    ap.add_argument("--label", default="", help="Report label (defaults to model)")
    ap.add_argument("--out", default="", help="Output JSON report path")
    ap.add_argument("--max-tokens", type=int, default=1024, help="max_tokens per task")
    ap.add_argument("--temperature", type=float, default=None, help="Sampling temperature (omit to use server default)")
    ap.add_argument("--top-p", type=float, default=None, help="Nucleus sampling top_p (omit to use server default)")
    ap.add_argument("--top-k", type=int, default=None, help="top_k sampling cutoff (omit to use server default)")
    ap.add_argument("--min-p", type=float, default=None, help="min_p sampling cutoff (omit to use server default)")
    ap.add_argument("--presence-penalty", type=float, default=None, help="Presence penalty (omit to use server default)")
    ap.add_argument("--thinking", choices=("auto", "on", "off"), default="auto", help="Reasoning/thinking toggle")
    ap.add_argument("--request-timeout", type=float, default=600.0, help="HTTP stream timeout in seconds")
    ap.add_argument("--verify-timeout", type=float, default=VERIFY_TIMEOUT_S, help="Verifier subprocess timeout in seconds")
    args = ap.parse_args(argv)
    if args.thinking == "on":
        args.enable_thinking = True
    elif args.thinking == "off":
        args.enable_thinking = False
    else:
        args.enable_thinking = None
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        api_key = load_api_key(args.api_key_file)
    except OSError as exc:
        print(f"error: cannot read --api-key-file: {exc}", file=sys.stderr)
        return 2
    report = build_report(args, api_key)
    table = format_summary_table(report)
    print(table, flush=True)
    if args.out:
        parent = os.path.dirname(os.path.abspath(args.out))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        print(f"Saved {args.out}", flush=True)
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    return 0 if report["summary"]["passed"] == report["summary"]["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

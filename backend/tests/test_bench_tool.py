"""Offline tests for backend/scripts/bench_fable_models.py (no network access)."""

from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

BACKEND = Path(__file__).resolve().parents[1]
SCRIPT = BACKEND / "scripts" / "bench_fable_models.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("bench_fable_models", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


bench = _load_module()


LRU_OK = '''\
from collections import OrderedDict


class LRUCache:
    def __init__(self, capacity: int):
        self.capacity = capacity
        self.data = OrderedDict()

    def get(self, key: int) -> int:
        if key not in self.data:
            return -1
        self.data.move_to_end(key)
        return self.data[key]

    def put(self, key: int, value: int) -> None:
        if key in self.data:
            self.data.move_to_end(key)
        self.data[key] = value
        if len(self.data) > self.capacity:
            self.data.popitem(last=False)
'''

LRU_BUGGY = '''\
class LRUCache:
    def __init__(self, capacity):
        self.capacity = capacity
        self.cache = {}
        self.head = [0, 0]
        self.tail = [0, 0]
        self.head[1] = self.tail
        self.tail[1] = self.head

    def get(self, key):
        if key not in self.cache:
            return -1
        node = self.cache[key]
        self._move_to_front(node)
        return node[2]

    def put(self, key, value):
        if key in self.cache:
            node = self.cache[key]
            node[2] = value
            self._move_to_front(node)
        else:
            if len(self.cache) == self.capacity:
                lru = self.tail[0]
                del self.cache[lru]
                self._remove(self.tail[0])
            node = [key, None, value]
            self.cache[key] = node
            self._insert_front(node)

    def _insert_front(self, node):
        first = self.head[1]
        node[1] = first
        self.head[1] = node
        first[0] = node

    def _remove(self, node):
        prev = node[1]
        nxt = node[1]
        prev[1] = nxt
        nxt[0] = prev

    def _move_to_front(self, node):
        self._remove(node)
        self._insert_front(node)
'''

BUGFIX_OK = '''\
def last_index_of(nums, target):
    lo, hi = 0, len(nums) - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if nums[mid] <= target:
            lo = mid
        else:
            hi = mid - 1
    return lo if nums and nums[lo] == target else -1
'''

BUGFIX_FIRST_OCCURRENCE = '''\
def last_index_of(nums, target):
    lo, hi = 0, len(nums) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if nums[mid] < target:
            lo = mid + 1
        else:
            hi = mid
    return lo if nums and nums[lo] == target else -1
'''

TOPO_OK = '''\
import heapq


def topo_sort(n, edges):
    adj = [[] for _ in range(n)]
    indeg = [0] * n
    for u, v in edges:
        adj[u].append(v)
        indeg[v] += 1
    heap = [i for i in range(n) if indeg[i] == 0]
    heapq.heapify(heap)
    result = []
    while heap:
        u = heapq.heappop(heap)
        result.append(u)
        for v in adj[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                heapq.heappush(heap, v)
    return result if len(result) == n else []
'''

TOPO_NOT_LEXICOGRAPHIC = '''\
from collections import deque


def topo_sort(n, edges):
    adj = [[] for _ in range(n)]
    indeg = [0] * n
    for u, v in edges:
        adj[u].append(v)
        indeg[v] += 1
    queue = deque(i for i in range(n) if indeg[i] == 0)
    result = []
    while queue:
        u = queue.popleft()
        result.append(u)
        for v in adj[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                queue.append(v)
    return result if len(result) == n else []
'''

SQL_OK = '''\
SELECT s.name,
       SUM(sc.score) AS total,
       AVG(sc.score) AS avg
FROM students s
JOIN scores sc ON sc.student_id = s.id
GROUP BY s.id, s.name
HAVING AVG(sc.score) >= 80
ORDER BY total DESC, s.name ASC;
'''

SQL_MISSING_HAVING = '''\
SELECT s.name, SUM(sc.score) AS total, AVG(sc.score) AS avg
FROM students s JOIN scores sc ON sc.student_id = s.id
GROUP BY s.id, s.name
ORDER BY total DESC, s.name ASC
'''

SQL_WRONG_ORDER = '''\
SELECT s.name, SUM(sc.score) AS total, AVG(sc.score) AS avg
FROM students s JOIN scores sc ON sc.student_id = s.id
GROUP BY s.id, s.name
HAVING AVG(sc.score) >= 80
ORDER BY total DESC, s.name DESC
'''


class ExtractCodeTests(unittest.TestCase):
    def test_prefers_requested_language_and_longest_block(self):
        text = (
            "Here is a note:\n```sql\nSELECT 1;\n```\n"
            "Short example:\n```python\nx = 1\n```\n"
            "Solution:\n```python\nclass LRUCache:\n    pass\n```\n"
        )
        code = bench.extract_code(text, "python")
        self.assertIn("class LRUCache:", code)
        self.assertNotIn("SELECT 1", code)
        self.assertEqual(bench.extract_code(text, "sql"), "SELECT 1;")

    def test_language_aliases_and_unlabelled_fences(self):
        text = "```py\nprint(1)\n```"
        self.assertEqual(bench.extract_code(text, "python"), "print(1)")
        text = "```\nSELECT 42;\n```"
        self.assertEqual(bench.extract_code(text, "sql"), "SELECT 42;")

    def test_fallback_to_longest_when_no_language_match(self):
        text = "```\nwrong\n```\n```\nright answer\n```"
        self.assertEqual(bench.extract_code(text, "python"), "right answer")

    def test_unterminated_fence_returns_remainder(self):
        text = "intro\n```python\ndef f():\n    return 1\n"
        self.assertEqual(bench.extract_code(text, "python"), "def f():\n    return 1")

    def test_raw_text_without_fence_is_preserved(self):
        self.assertEqual(bench.extract_code("  SELECT 1;  \n", "sql"), "SELECT 1;")
        self.assertEqual(bench.extract_code("", "python"), "")

    def test_crlf_fences(self):
        text = "```python\r\ndef f():\r\n    return 2\r\n```\r\n"
        code = bench.extract_code(text, "python")
        self.assertIn("def f():", code)
        self.assertIn("return 2", code)


class SseParsingTests(unittest.TestCase):
    def test_blank_separated_events_and_done(self):
        lines = [
            b"data: {\"choices\":[{\"delta\":{\"reasoning_content\":\"think\"}}]}\n",
            b"\n",
            b"data: {\"choices\":[{\"delta\":{\"content\":\"hi\"}}]}\n",
            b"\n",
            b"data: {\"usage\":{\"prompt_tokens\":5}}\n",
            b"\n",
            b"data: [DONE]\n",
            b"\n",
            b"data: {\"choices\":[{\"delta\":{\"content\":\"after-done\"}}]}\n",
            b"\n",
        ]
        events = list(bench.iter_sse_payloads(lines))
        self.assertEqual(len(events), 3)
        self.assertEqual(events[0]["choices"][0]["delta"]["reasoning_content"], "think")
        self.assertEqual(events[1]["choices"][0]["delta"]["content"], "hi")
        self.assertEqual(events[2]["usage"]["prompt_tokens"], 5)

    def test_events_without_blank_separator(self):
        lines = [
            "data: {\"a\": 1}\n",
            "data: {\"a\": 2}\n",
            "data: [DONE]\n",
        ]
        events = list(bench.iter_sse_payloads(lines))
        self.assertEqual(events, [{"a": 1}, {"a": 2}])

    def test_multiline_data_and_malformed_json_skipped(self):
        lines = [
            "data: {\"a\":\n",
            "data: 3}\n",
            "\n",
            "data: not-json\n",
            "\n",
            "event: message\n",
            ": comment\n",
            "data: {\"b\": 4}\n",
            "\n",
        ]
        self.assertEqual(list(bench.iter_sse_payloads(lines)), [{"a": 3}, {"b": 4}])

    def test_eof_flushes_pending_event(self):
        lines = ["data: {\"x\": 1}\n"]
        self.assertEqual(list(bench.iter_sse_payloads(lines)), [{"x": 1}])

    def test_stream_chat_collects_reasoning_content_usage_timings(self):
        class FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def __iter__(self):
                payloads = [
                    {"choices": [{"delta": {"reasoning_content": "plan "}}]},
                    {"choices": [{"delta": {"content": "```python\nprint(1)\n```"}}]},
                    {"choices": [{"delta": {}}], "usage": {"prompt_tokens": 11, "completion_tokens": 4}},
                    {"timings": {"prompt_n": 12, "predicted_n": 5, "prompt_per_second": 100.0, "predicted_per_second": 50.0}},
                ]
                for obj in payloads:
                    yield ("data: " + json.dumps(obj) + "\n").encode()
                    yield b"\n"
                yield b"data: [DONE]\n\n"

        captured = {}

        def fake_urlopen(req, timeout=None):
            captured["url"] = req.full_url
            captured["headers"] = {k.lower(): v for k, v in req.header_items()}
            captured["payload"] = json.loads(req.data.decode("utf-8"))
            captured["timeout"] = timeout
            return FakeResp()

        result = bench.stream_chat(
            "http://127.0.0.1:9/v1/",
            "test-key",
            "test-model",
            [{"role": "user", "content": "hi"}],
            max_tokens=64,
            temperature=0.2,
            enable_thinking=False,
            timeout=12,
            urlopen=fake_urlopen,
        )
        self.assertEqual(captured["url"], "http://127.0.0.1:9/v1/chat/completions")
        self.assertEqual(captured["headers"]["authorization"], "Bearer test-key")
        self.assertEqual(captured["payload"]["stream"], True)
        self.assertEqual(captured["payload"]["max_tokens"], 64)
        self.assertEqual(captured["payload"]["temperature"], 0.2)
        self.assertEqual(captured["payload"]["chat_template_kwargs"], {"enable_thinking": False})
        self.assertEqual(captured["timeout"], 12)
        self.assertIsNone(result["error"])
        self.assertEqual(result["reasoning"], "plan ")
        self.assertEqual(result["content"], "```python\nprint(1)\n```")
        self.assertEqual(result["usage"]["prompt_tokens"], 11)
        self.assertEqual(result["timings"]["predicted_n"], 5)
        self.assertEqual(result["chunks"], 2)
        self.assertGreaterEqual(result["ttft_s"], 0.0)
        self.assertGreaterEqual(result["wall_s"], result["ttft_s"])

    def test_stream_chat_sampling_fields_only_sent_when_explicit(self):
        class EmptyResp:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def __iter__(self):
                yield b"data: [DONE]\n\n"

        payloads = []

        def fake_urlopen(req, timeout=None):
            payloads.append(json.loads(req.data.decode("utf-8")))
            return EmptyResp()

        bench.stream_chat(
            "http://127.0.0.1:9/v1", "", "m", [{"role": "user", "content": "hi"}],
            urlopen=fake_urlopen,
        )
        for key in ("temperature", "top_p", "top_k", "min_p", "presence_penalty"):
            self.assertNotIn(key, payloads[0])

        bench.stream_chat(
            "http://127.0.0.1:9/v1", "", "m", [{"role": "user", "content": "hi"}],
            temperature=0.7,
            top_p=0.8,
            top_k=20,
            min_p=0.0,
            presence_penalty=1.5,
            urlopen=fake_urlopen,
        )
        self.assertEqual(payloads[1]["temperature"], 0.7)
        self.assertEqual(payloads[1]["top_p"], 0.8)
        self.assertEqual(payloads[1]["top_k"], 20)
        self.assertEqual(payloads[1]["min_p"], 0.0)
        self.assertEqual(payloads[1]["presence_penalty"], 1.5)


class ComputeMetricsTests(unittest.TestCase):
    def test_uses_engine_timings_when_present(self):
        metrics = bench.compute_metrics(
            {
                "wall_s": 4.0,
                "ttft_s": 0.5,
                "chunks": 3,
                "usage": {"prompt_tokens": 10, "completion_tokens": 20},
                "timings": {
                    "prompt_n": 12,
                    "predicted_n": 21,
                    "prompt_per_second": 200.0,
                    "predicted_per_second": 80.0,
                },
            }
        )
        self.assertEqual(metrics["prompt_n"], 12)
        self.assertEqual(metrics["predicted_n"], 21)
        self.assertEqual(metrics["prefill_tps"], 200.0)
        self.assertEqual(metrics["decode_tps"], 80.0)
        self.assertEqual(metrics["ttft_s"], 0.5)

    def test_falls_back_to_usage_and_wall_ttft(self):
        metrics = bench.compute_metrics(
            {
                "wall_s": 5.0,
                "ttft_s": 1.0,
                "chunks": 4,
                "usage": {"prompt_tokens": 100, "completion_tokens": 9},
                "timings": {},
            }
        )
        self.assertEqual(metrics["prompt_n"], 100)
        self.assertEqual(metrics["predicted_n"], 9)
        self.assertAlmostEqual(metrics["prefill_tps"], 100.0, places=3)
        self.assertAlmostEqual(metrics["decode_tps"], 2.0, places=3)

    def test_defaults_when_usage_missing(self):
        metrics = bench.compute_metrics({"wall_s": 2.0, "ttft_s": 1.0, "chunks": 5})
        self.assertEqual(metrics["predicted_n"], 5)
        self.assertAlmostEqual(metrics["decode_tps"], 4.0, places=3)
        self.assertEqual(metrics["prompt_n"], 0)
        self.assertEqual(metrics["prefill_tps"], 0.0)


class VerifierTests(unittest.TestCase):
    def test_lru_pass_and_buggy_fail(self):
        ok, detail = bench.verify_task("lru", LRU_OK, timeout=5)
        self.assertTrue(ok, detail)
        self.assertEqual(detail, "LRU_TESTS_PASS")
        bad, bad_detail = bench.verify_task("lru", LRU_BUGGY, timeout=5)
        self.assertFalse(bad)
        self.assertIn("TypeError", bad_detail)

    def test_bugfix_pass_and_first_occurrence_fail(self):
        ok, detail = bench.verify_task("bugfix", BUGFIX_OK, timeout=5)
        self.assertTrue(ok, detail)
        self.assertEqual(detail, "FIX_TESTS_PASS")
        bad, bad_detail = bench.verify_task("bugfix", BUGFIX_FIRST_OCCURRENCE, timeout=5)
        self.assertFalse(bad)
        self.assertIn("duplicates", bad_detail)

    def test_topo_pass_and_non_lexicographic_fail(self):
        ok, detail = bench.verify_task("topo", TOPO_OK, timeout=5)
        self.assertTrue(ok, detail)
        self.assertEqual(detail, "TOPO_TESTS_PASS")
        bad, bad_detail = bench.verify_task("topo", TOPO_NOT_LEXICOGRAPHIC, timeout=5)
        self.assertFalse(bad)
        self.assertIn("two sources", bad_detail)

    def test_python_timeout_kills_infinite_loop(self):
        started = time.monotonic()
        ok, detail = bench.verify_task(
            "lru",
            "class LRUCache:\n    def __init__(self, capacity):\n        while True:\n            pass\n",
            timeout=0.5,
        )
        elapsed = time.monotonic() - started
        self.assertFalse(ok)
        self.assertIn("TIMEOUT", detail)
        self.assertLess(elapsed, 5.0)

    def test_python_embedded_main_block_is_not_executed(self):
        code = LRU_OK + "\nif __name__ == '__main__':\n    raise SystemExit(1)\n"
        ok, detail = bench.verify_task("lru", code, timeout=5)
        self.assertTrue(ok, detail)

    def test_sql_pass_and_detail_rows(self):
        ok, detail = bench.verify_task("sql", SQL_OK, timeout=5)
        self.assertTrue(ok, detail)
        self.assertEqual(
            detail,
            "rows=[('Alice', 170.0, 85.0), ('Bob', 160.0, 80.0), ('Carol', 160.0, 80.0)]",
        )

    def test_sql_rejects_missing_having_and_wrong_order(self):
        ok, detail = bench.verify_task("sql", SQL_MISSING_HAVING, timeout=5)
        self.assertFalse(ok)
        self.assertIn("ROWS_MISMATCH", detail)
        ok, detail = bench.verify_task("sql", SQL_WRONG_ORDER, timeout=5)
        self.assertFalse(ok)
        self.assertIn("ROWS_MISMATCH", detail)

    def test_sql_rejects_write_statements_and_multiple_statements(self):
        ok, detail = bench.verify_task("sql", "DELETE FROM students;", timeout=5)
        self.assertFalse(ok)
        self.assertIn("SQLITE_ERROR", detail)
        ok, detail = bench.verify_task("sql", "SELECT 1; DROP TABLE students;", timeout=5)
        self.assertFalse(ok)
        self.assertIn("SQLITE_ERROR", detail)

    def test_sql_rejects_missing_table(self):
        ok, detail = bench.verify_task("sql", "SELECT * FROM nope;", timeout=5)
        self.assertFalse(ok)
        self.assertIn("SQLITE_ERROR", detail)

    def test_empty_code_fails_fast(self):
        ok, detail = bench.verify_task("lru", "   ", timeout=5)
        self.assertFalse(ok)
        self.assertEqual(detail, "NO_CODE")


class CliHelpersTests(unittest.TestCase):
    def test_load_api_key_reads_first_nonempty_line(self):
        with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8") as fh:
            fh.write("\n  sk-test-123  \nsecond\n")
            path = fh.name
        try:
            self.assertEqual(bench.load_api_key(path), "sk-test-123")
            self.assertEqual(bench.load_api_key(""), "")
        finally:
            os.unlink(path)

    def test_parse_args_supports_required_flags_and_thinking_toggle(self):
        args = bench.parse_args(
            [
                "--base-url",
                "http://127.0.0.1:8091/v1",
                "--api-key-file",
                "key.txt",
                "--model",
                "m",
                "--label",
                "fable",
                "--out",
                "r.json",
                "--thinking",
                "off",
            ]
        )
        self.assertEqual(args.base_url, "http://127.0.0.1:8091/v1")
        self.assertEqual(args.api_key_file, "key.txt")
        self.assertEqual(args.model, "m")
        self.assertEqual(args.label, "fable")
        self.assertEqual(args.out, "r.json")
        self.assertIs(args.enable_thinking, False)

    def test_parse_args_sampling_flags_default_none_and_override(self):
        defaults = bench.parse_args([])
        self.assertIsNone(defaults.top_p)
        self.assertIsNone(defaults.top_k)
        self.assertIsNone(defaults.min_p)
        self.assertIsNone(defaults.presence_penalty)
        args = bench.parse_args(
            [
                "--top-p", "0.8",
                "--top-k", "20",
                "--min-p", "0.0",
                "--presence-penalty", "1.5",
            ]
        )
        self.assertEqual(args.top_p, 0.8)
        self.assertEqual(args.top_k, 20)
        self.assertEqual(args.min_p, 0.0)
        self.assertEqual(args.presence_penalty, 1.5)

    def test_report_config_records_sampling_values(self):
        args = bench.parse_args(
            [
                "--model", "m",
                "--label", "lab",
                "--top-p", "0.8",
                "--top-k", "20",
                "--min-p", "0.0",
                "--presence-penalty", "1.5",
            ]
        )
        fake_task = {
            "id": "lru",
            "passed": True,
            "ttft_s": 0.1,
            "wall_s": 0.2,
            "prefill_tps": 10.0,
            "decode_tps": 5.0,
            "predicted_n": 1,
            "prompt_n": 1,
            "detail": "ok",
        }
        with mock.patch.object(bench, "_run_task", return_value=fake_task):
            report = bench.build_report(args, "")
        self.assertEqual(report["config"]["top_p"], 0.8)
        self.assertEqual(report["config"]["top_k"], 20)
        self.assertEqual(report["config"]["min_p"], 0.0)
        self.assertEqual(report["config"]["presence_penalty"], 1.5)
        self.assertIsNone(report["config"]["temperature"])

    def test_summary_table_lists_tasks_and_totals(self):
        report = {
            "label": "x",
            "model": "m",
            "base_url": "http://example/v1",
            "tasks": [
                {
                    "id": "lru",
                    "passed": True,
                    "ttft_s": 0.5,
                    "prefill_tps": 200.0,
                    "decode_tps": 50.0,
                    "wall_s": 3.0,
                    "predicted_n": 120,
                    "detail": "LRU_TESTS_PASS",
                },
                {
                    "id": "sql",
                    "passed": False,
                    "ttft_s": 0.4,
                    "prefill_tps": 100.0,
                    "decode_tps": 40.0,
                    "wall_s": 2.0,
                    "predicted_n": 80,
                    "detail": "ROWS_MISMATCH",
                },
            ],
            "summary": {
                "passed": 1,
                "total": 2,
                "avg_ttft_s": 0.45,
                "avg_prefill_tps": 150.0,
                "avg_decode_tps": 45.0,
                "total_wall_s": 5.0,
            },
        }
        table = bench.format_summary_table(report)
        self.assertIn("lru", table)
        self.assertIn("sql", table)
        self.assertIn("PASS", table)
        self.assertIn("FAIL", table)
        self.assertIn("passed 1/2", table)


if __name__ == "__main__":
    unittest.main()

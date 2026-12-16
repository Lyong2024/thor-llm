"""Search provider transport errors, secret redaction, and REST fallbacks."""

from __future__ import annotations

import socket
import ssl
import sys
import unittest
from pathlib import Path
from unittest import mock

import httpx

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from search import providers  # noqa: E402


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text
        self.headers = {}

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class FakeClient:
    def __init__(self, exc):
        self.exc = exc

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, *args, **kwargs):
        raise self.exc


def connect_error(url: str, cause: BaseException | None = None) -> httpx.ConnectError:
    exc = httpx.ConnectError("connect failure", request=httpx.Request("POST", url))
    if cause is not None:
        exc.__cause__ = cause
    return exc


class ProviderErrorClassificationTests(unittest.TestCase):
    SECRET = "tvly-SUPER-SECRET-KEY"

    def test_mcp_tls_eof_is_classified_and_redacts_url_key(self):
        url = f"https://mcp.tavily.com/mcp/?tavilyApiKey={self.SECRET}"
        err = connect_error(url, ssl.SSLEOFError(8, "EOF occurred in violation of protocol"))
        with mock.patch.object(providers.httpx, "Client", return_value=FakeClient(err)):
            with self.assertRaises(providers.SearchError) as ctx:
                providers._mcp_http(url, {}, "tavily_search", "q", label="tavily")
        message = str(ctx.exception)
        self.assertEqual(message, "tavily TLS handshake failed (mcp.tavily.com)")
        self.assertNotIn(self.SECRET, message)
        self.assertNotIn("tavilyApiKey", message)

    def test_mcp_timeout_dns_refused_and_protocol_errors(self):
        url = "https://mcp.example.test/mcp"
        cases = [
            (
                httpx.ReadTimeout("slow", request=httpx.Request("POST", url)),
                "custom MCP request timeout (mcp.example.test)",
            ),
            (
                connect_error(url, socket.gaierror(-2, "Name or service not known")),
                "custom MCP DNS lookup failed (mcp.example.test)",
            ),
            (
                connect_error(url, ConnectionRefusedError("connection refused")),
                "custom MCP connection refused (mcp.example.test)",
            ),
            (
                connect_error(url),
                "custom MCP connect failed (mcp.example.test)",
            ),
            (
                httpx.RemoteProtocolError("bad protocol", request=httpx.Request("POST", url)),
                "custom MCP protocol error (mcp.example.test)",
            ),
        ]
        for exc, expected in cases:
            with self.subTest(expected=expected):
                with mock.patch.object(providers.httpx, "Client", return_value=FakeClient(exc)):
                    with self.assertRaises(providers.SearchError) as ctx:
                        providers._mcp_http(url, {}, "", "q", label="custom MCP")
                self.assertEqual(str(ctx.exception), expected)

    def test_status_errors_include_code_and_host_without_body_leak(self):
        with self.assertRaises(providers.SearchError) as ctx:
            providers._status(FakeResponse(401), "tavily", "api.tavily.com")
        self.assertEqual(str(ctx.exception), "tavily HTTP 401 (api.tavily.com)")
        with self.assertRaises(providers.SearchError) as ctx:
            providers._status(FakeResponse(429), "brave", "api.search.brave.com")
        self.assertEqual(str(ctx.exception), "brave HTTP 429 (api.search.brave.com)")

    def test_brave_rest_tls_error_and_bocha_timeout(self):
        url = "https://api.search.brave.com/res/v1/web/search"
        err = connect_error(url, ssl.SSLEOFError(8, "EOF"))
        with mock.patch.object(providers.httpx, "get", side_effect=err):
            with self.assertRaises(providers.SearchError) as ctx:
                providers._brave_rest("brave-secret", "q")
        self.assertEqual(str(ctx.exception), "brave TLS handshake failed (api.search.brave.com)")
        self.assertNotIn("brave-secret", str(ctx.exception))

        timeout = httpx.ReadTimeout("slow", request=httpx.Request("POST", "https://api.bochaai.com/v1/web-search"))
        with mock.patch.object(providers.httpx, "post", side_effect=timeout):
            with self.assertRaises(providers.SearchError) as ctx:
                providers._bocha("q", {"api_key": "bocha-secret"})
        self.assertEqual(str(ctx.exception), "bocha request timeout (api.bochaai.com)")
        self.assertNotIn("bocha-secret", str(ctx.exception))


class ProviderFallbackTests(unittest.TestCase):
    SECRET = "tvly-FALLBACK-SECRET"

    def test_tavily_falls_back_to_rest_after_mcp_failure(self):
        response = FakeResponse(
            200,
            {
                "results": [
                    {
                        "title": "Tavily REST",
                        "url": "https://example.com/rest",
                        "content": "REST snippet",
                    }
                ]
            },
        )
        with mock.patch.object(
            providers,
            "_mcp_http",
            side_effect=providers.SearchError("tavily TLS handshake failed (mcp.tavily.com)"),
        ), mock.patch.object(providers.httpx, "post", return_value=response) as posted:
            rows = providers.search("tavily", "kv cache", {"api_key": self.SECRET})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["url"], "https://example.com/rest")
        self.assertEqual(rows[0]["snippet"], "REST snippet")
        self.assertEqual(posted.call_args.args[0], "https://api.tavily.com/search")
        self.assertEqual(posted.call_args.kwargs["headers"]["Authorization"], "Bearer " + self.SECRET)
        self.assertNotIn(self.SECRET, posted.call_args.args[0])

    def test_tavily_reports_both_failures_without_secret(self):
        url = "https://api.tavily.com/search"
        err = connect_error(url, ssl.SSLEOFError(8, "EOF"))
        with mock.patch.object(
            providers,
            "_mcp_http",
            side_effect=providers.SearchError("tavily TLS handshake failed (mcp.tavily.com)"),
        ), mock.patch.object(providers.httpx, "post", side_effect=err):
            with self.assertRaises(providers.SearchError) as ctx:
                providers.search("tavily", "kv cache", {"api_key": self.SECRET})
        message = str(ctx.exception)
        self.assertIn("mcp.tavily.com", message)
        self.assertIn("api.tavily.com", message)
        self.assertIn("fallback:", message)
        self.assertNotIn(self.SECRET, message)

    def test_exa_falls_back_to_rest_after_mcp_failure(self):
        response = FakeResponse(
            200,
            {
                "results": [
                    {
                        "title": "Exa REST",
                        "url": "https://example.com/exa",
                        "text": "Exa snippet",
                    }
                ]
            },
        )
        with mock.patch.object(
            providers,
            "_mcp_http",
            side_effect=providers.SearchError("exa TLS handshake failed (mcp.exa.ai)"),
        ), mock.patch.object(providers.httpx, "post", return_value=response) as posted:
            rows = providers.search("exa", "kv cache", {"api_key": "exa-secret"})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["url"], "https://example.com/exa")
        self.assertEqual(rows[0]["snippet"], "Exa snippet")
        self.assertEqual(posted.call_args.args[0], "https://api.exa.ai/search")
        self.assertEqual(posted.call_args.kwargs["headers"]["x-api-key"], "exa-secret")

    def test_custom_mcp_requires_url_and_reports_host(self):
        with self.assertRaises(providers.SearchError) as ctx:
            providers.search("custom", "q", {})
        self.assertEqual(str(ctx.exception), "missing mcp url")

        url = "https://mcp.local.test/mcp"
        err = connect_error(url, ssl.SSLEOFError(8, "EOF"))
        with mock.patch.object(providers.httpx, "Client", return_value=FakeClient(err)):
            with self.assertRaises(providers.SearchError) as ctx:
                providers.search("custom", "q", {"mcp_url": url, "tool_name": "web_search"})
        self.assertEqual(str(ctx.exception), "custom MCP TLS handshake failed (mcp.local.test)")

    def test_unknown_provider_and_empty_query_remain_stable(self):
        with self.assertRaises(providers.SearchError) as ctx:
            providers.search("nope", "q", {})
        self.assertEqual(str(ctx.exception), "unknown provider: nope")
        with self.assertRaises(providers.SearchError) as ctx:
            providers.search("tavily", "   ", {"api_key": "x"})
        self.assertEqual(str(ctx.exception), "empty query")


if __name__ == "__main__":
    unittest.main()

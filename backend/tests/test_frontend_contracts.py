"""Source and compiled static contracts for the frontend.

These are intentionally text-level contract checks: they protect CSP safety,
clipboard fallback behavior, streaming DOM stability, and action affordances
without needing a browser.
"""

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND = REPO_ROOT / "frontend" / "src"
STATIC_UI = REPO_ROOT / "backend" / "static" / "ui"
TEMPLATES = REPO_ROOT / "backend" / "templates"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class ClipboardContractTests(unittest.TestCase):
    def test_clipboard_source_has_secure_and_legacy_paths(self):
        source = _read(FRONTEND / "core" / "clipboard.ts")
        self.assertIn("navigator.clipboard", source)
        self.assertIn("writeText", source)
        self.assertIn("isSecureContext", source)
        self.assertIn('document.execCommand("copy")', source)
        self.assertIn("legacyCopyText", source)
        self.assertIn("selectNodeText", source)
        self.assertIn('dialog[open]', source)
        self.assertIn("document.activeElement === area", source)
        compiled = _read(STATIC_UI / "core" / "clipboard.js")
        self.assertIn("navigator.clipboard", compiled)
        self.assertIn('document.execCommand("copy")', compiled)
        self.assertIn("isSecureContext", compiled)
        self.assertIn('dialog[open]', compiled)
        reveal = _read(FRONTEND / "components" / "platform" / "api-keys" / "key-reveal-dialog.ts")
        self.assertIn("copyText", reveal)
        self.assertIn("pf-reveal-copy", reveal)

    def test_message_actions_uses_shared_clipboard_and_exposes_actions(self):
        source = _read(FRONTEND / "components" / "chat" / "message-actions.ts")
        self.assertIn('import { copyText } from "../../core/clipboard.js"', source)
        self.assertNotIn("navigator.clipboard", source)
        self.assertNotIn("execCommand", source)
        self.assertIn('"data-action"', source)
        for action in ("copy", "edit", "regenerate"):
            self.assertRegex(source, r'action:\s*"%s"' % re.escape(action))
        self.assertIn("createAssistantActions", source)
        self.assertIn("createUserActions", source)

        compiled = _read(STATIC_UI / "components" / "chat" / "message-actions.js")
        self.assertIn('"data-action"', compiled)
        self.assertIn("copyText", compiled)
        self.assertNotIn("navigator.clipboard", compiled)

    def test_message_actions_static_compiled_contract(self):
        # Source and built artifact must stay aligned on action wiring.
        compiled = _read(STATIC_UI / "components" / "chat" / "message-actions.js")
        for action in ("copy", "edit", "regenerate"):
            self.assertRegex(compiled, r'action:\s*"%s"' % re.escape(action))


class ReasoningRowContractTests(unittest.TestCase):
    def test_reasoning_row_has_stable_update_toggle_and_no_shimmer(self):
        source = _read(FRONTEND / "components" / "chat" / "reasoning-row.ts")
        self.assertIn("update(text: string, nextRunning: boolean): void", source)
        self.assertIn("sourceText = text ?? \"\"", source)
        self.assertIn("running = nextRunning", source)
        self.assertIn("root: HTMLElement", source)
        self.assertIn('row.addEventListener("click"', source)
        self.assertIn('row.addEventListener("keydown"', source)
        self.assertIn('event.key !== "Enter" && event.key !== " "', source)
        self.assertIn("event.preventDefault()", source)
        self.assertIn("onToggle", source)
        self.assertNotIn("shimmer", source.lower())
        compiled = _read(STATIC_UI / "components" / "chat" / "reasoning-row.js")
        self.assertIn("update(text, nextRunning)", compiled)
        self.assertIn('addEventListener("keydown"', compiled)
        self.assertNotIn("shimmer", compiled.lower())

    def test_chat_css_has_no_shimmer_and_reveals_user_actions_on_hover(self):
        css = _read(FRONTEND / "styles" / "chat.css")
        self.assertNotIn("chat-shimmer", css.lower())
        self.assertNotIn("shimmer", css.lower())
        self.assertNotRegex(css, r"@keyframes\s+[^{]*shimmer")
        self.assertIn(".msg.user .msg-actions", css)
        self.assertIn(".msg.user:hover .msg-actions", css)
        self.assertIn(".msg.user:focus-within .msg-actions", css)
        self.assertRegex(
            css, r"\.msg\.user \.msg-actions\s*\{[^}]*opacity:\s*0\s*;"
        )
        compiled_css = _read(STATIC_UI / "styles" / "chat.css")
        self.assertEqual(css, compiled_css, "built chat.css must match source")


class StreamingContractTests(unittest.TestCase):
    def test_message_view_exports_patch_and_always_creates_user_actions(self):
        source = _read(FRONTEND / "components" / "chat" / "message-view.ts")
        self.assertIn("export function patchStreamingAssistant(msg: Message): boolean", source)
        self.assertIn("assistantViews", source)
        self.assertRegex(
            source,
            r'if \(msg\.role === "user"\) \{\s*node\.appendChild\(\s*createUserActions\(\{\s*'
            r"content: msg\.content,\s*canEdit: Boolean\(msg\.id\),",
        )
        self.assertIn("onEdit: () => startBranchEdit(ctx, node, msg)", source)
        self.assertIn("openReasoning.has(key)", source)
        self.assertIn("openReasoning.add(key)", source)
        self.assertIn("openReasoning.delete(key)", source)
        self.assertNotRegex(source, r'if \(msg\.id\)\s*\{\s*node\.appendChild\(\s*createUserActions')

        compiled = _read(STATIC_UI / "components" / "chat" / "message-view.js")
        self.assertIn("export function patchStreamingAssistant", compiled)
        self.assertIn("createUserActions", compiled)

    def test_generation_stats_setting_and_history_restore_contract(self):
        view = _read(FRONTEND / "components" / "chat" / "message-view.ts")
        chat = _read(FRONTEND / "chat.ts")
        settings = _read(FRONTEND / "components" / "settings" / "sections" / "display.ts")
        self.assertIn("show_message_stats", settings)
        self.assertIn("显示生成统计", settings)
        self.assertIn("state.settings.show_message_stats", view)
        self.assertIn("msg-live-stats", view)
        self.assertIn("statistics(msg.timings)", view)
        done = view[view.index("export function patchStreamingAssistant"):]
        self.assertIn("liveStatistics(msg.liveStats)", done)
        self.assertIn("stored.timings", chat)
        self.assertIn("next.timings = timings", chat)
        self.assertIn('event.event === "stats"', chat)
        self.assertIn("assistant.liveStats = undefined", chat)

    def test_chat_resets_streaming_assistant_on_tool_retry(self):
        chat = _read(FRONTEND / "chat.ts")
        self.assertIn('event.event === "reset"', chat)
        self.assertIn('assistant.content = ""', chat)
        self.assertIn("assistant.liveStats = undefined", chat)
        compiled = _read(STATIC_UI / "chat.js")
        self.assertIn('event.event === "reset"', compiled)

    def test_chat_uses_local_keys_open_reasoning_and_patch_on_delta(self):
        source = _read(FRONTEND / "chat.ts")
        self.assertIn("openReasoning: new Set<string>()", source)
        self.assertIn("localKey: nextLocalKey()", source)
        self.assertIn("function nextLocalKey()", source)
        self.assertIn("patchStreamingAssistant(assistant)", source)
        delta_index = source.index('event.event === "delta"')
        patch_index = source.index("patchStreamingAssistant(assistant)")
        self.assertLess(delta_index, patch_index)
        delta_block = source[delta_index : delta_index + 900]
        self.assertIn("patchStreamingAssistant(assistant)", delta_block)
        compiled = _read(STATIC_UI / "chat.js")
        self.assertIn("openReasoning", compiled)
        self.assertIn("patchStreamingAssistant", compiled)


class LiveStatsAndModelLibraryContractTests(unittest.TestCase):
    def test_live_stats_and_model_registry_ui_contracts(self):
        chat = _read(FRONTEND / "chat.ts")
        self.assertIn('event.event === "stats"', chat)
        self.assertIn("assistant.liveStats", chat)
        view = _read(FRONTEND / "components" / "chat" / "message-view.ts")
        self.assertIn("msg-live-stats", view)
        self.assertIn("function liveStatistics", view)
        self.assertIn("生成中", view)
        css = _read(FRONTEND / "styles" / "chat.css")
        self.assertIn(".msg-live-stats", css)
        page = _read(FRONTEND / "pages" / "admin-model.ts")
        for needle in (
            "运行此模型", "SQLite", "kind: row.kind", "row.format", "library.root",
            "模型正在加载", "模型已就绪",
            "engineBadge", "profileSummary", "engineLabel",
            "pico-qwen4 (NVFP4+DFlash2)", "llama.cpp (GGUF+MTP)",
            "/zeekr_data/pico-models", "profile.runtime", "model_options",
        ):
            self.assertIn(needle, page)
        compiled_page = _read(STATIC_UI / "pages" / "admin-model.js")
        self.assertIn("profileSummary", compiled_page)
        self.assertIn("engineBadge", compiled_page)
        registry = _read(REPO_ROOT / "backend" / "model_registry.py")
        for needle in ("DEFAULT_NATIVE_ROOTS", "profile_json", "THOR_SELECTED_ENGINE", "default_profile", "sync_engine_runtime"):
            self.assertIn(needle, registry)
        db_source = _read(REPO_ROOT / "backend" / "db.py")
        self.assertIn("profile_json TEXT NOT NULL DEFAULT '{}'", db_source)
        self.assertIn("ALTER TABLE model_records ADD COLUMN profile_json", db_source)
        app_py = _read(REPO_ROOT / "backend" / "app.py")
        self.assertIn('"stream_options": {"include_usage": True}', app_py)
        self.assertIn("yield _sse(", app_py)
        self.assertIn('"stats"', app_py)
        self.assertIn("model_registry.list_models()", app_py)
        self.assertIn("model_registry.select_model", app_py)
        registry = _read(REPO_ROOT / "backend" / "model_registry.py")
        for needle in ("model_records", "model_selection", "THOR_SELECTED_KIND", "_available", "sync_models"):
            self.assertIn(needle, registry)

    def test_model_library_shows_model_paths_and_copy_action(self):
        page = _read(FRONTEND / "pages" / "admin-model.ts")
        for needle in (
            'import { copyText } from "../core/clipboard.js"',
            'header: "路径"',
            "model-path-cell",
            "model-path-value",
            "copyText(row.path)",
            "模型所在目录",
        ):
            self.assertIn(needle, page)
        compiled = _read(STATIC_UI / "pages" / "admin-model.js")
        for needle in ("model-path-value", "copyText(row.path)", "模型所在目录"):
            self.assertIn(needle, compiled)
        css = _read(FRONTEND / "styles" / "app.css")
        for needle in (".model-path-col", ".model-path-cell", ".model-path-value", ".model-path-copy"):
            self.assertIn(needle, css)

    def test_settings_page_groups_items_into_tabbed_sections(self):
        page = _read(FRONTEND / "pages" / "settings.ts")
        for needle in (
            "interface SettingsSection",
            '"settings-layout"',
            '"settings-nav"',
            "role: \"tablist\"",
            '"settings-panel"',
            '"settings-section-head"',
            '"settings-section-cards"',
            '"settings-subgroup"',
            '"对话与生成"',
            '"外观与品牌"',
            '"账号与安全"',
            '"站点与功能"',
            "history.replaceState",
            '"ArrowDown"',
            '"Home"',
        ):
            self.assertIn(needle, page)
        self.assertNotIn("root.appendChild(generationCard)", page)
        compiled = _read(STATIC_UI / "pages" / "settings.js")
        for needle in ("settings-layout", "settings-nav-btn", "对话与生成", "外观与品牌", "账号与安全", "站点与功能"):
            self.assertIn(needle, compiled)
        css = _read(FRONTEND / "styles" / "app.css")
        for needle in (
            ".settings-layout",
            ".settings-nav",
            ".settings-nav-btn",
            ".settings-panel",
            ".settings-section-head",
            ".settings-subgroup",
            ".settings-subgroup + .settings-subgroup",
        ):
            self.assertIn(needle, css)


class AuthLayoutAndBrandContractTests(unittest.TestCase):
    def test_auth_modal_owns_box_sizing_and_fluid_mobile_width(self):
        css = _read(FRONTEND / "styles" / "auth.css")
        self.assertIn(".auth-overlay *", css)
        self.assertIn("box-sizing: border-box", css)
        self.assertIn("width: min(100%, 400px)", css)
        self.assertNotIn("92vw", css)
        self.assertIn("align-items: safe center", css)
        self.assertIn("@media (max-width: 480px)", css)
        self.assertRegex(css, r"\.auth-modal\s*\{\s*width:\s*100%;\s*max-width:\s*400px;")
        self.assertIn("font-size: 16px", css)
        compiled = _read(STATIC_UI / "styles" / "auth.css")
        self.assertEqual(css, compiled)

    def test_brand_lockups_are_home_buttons_and_sidebar_collapse_is_animated(self):
        sidebar = _read(FRONTEND / "components" / "chat" / "sidebar.ts")
        self.assertIn('className: "chat-brand-home"', sidebar)
        self.assertIn('"aria-label": "返回对话首页"', sidebar)
        self.assertIn("ctx.goHome()", sidebar)
        self.assertIn('"aria-controls": "chat-sidebar"', sidebar)
        self.assertIn("ctx.collapseSidebar()", sidebar)
        self.assertIn("ctx.expandSidebar()", sidebar)
        self.assertNotIn("classList.add(\"sidebar-collapsed\")", sidebar)
        chat = _read(FRONTEND / "chat.ts")
        self.assertIn("function goHome(): void", chat)
        self.assertIn("syncConversationUrl(null)", chat)
        self.assertIn("function setSidebarCollapsed", chat)
        self.assertIn("SIDEBAR_KEY", chat)
        self.assertIn('icon("sidebar", { size: 18 })', chat)
        self.assertIn("setSidebarCollapsed(!state.sidebarCollapsed)", chat)
        shell = _read(FRONTEND / "shell.ts")
        self.assertIn('href: "/"', shell)
        self.assertIn("返回对话首页", shell)
        self.assertIn('window.location.href = "/"', shell)
        css = _read(FRONTEND / "styles" / "chat.css")
        self.assertIn(".chat-brand-home", css)
        self.assertIn(".chat-brand-home:hover", css)
        self.assertIn(".chat.sidebar-collapsed .chat-sidebar", css)
        self.assertIn("width: 64px", css)
        self.assertIn(".chat.sidebar-collapsed .chat-brand .brand-mark", css)
        self.assertNotIn("margin-left: -260px", css)
        self.assertNotIn("visibility: hidden", css)
        self.assertNotIn(".chat.sidebar-collapsed .chat-sidebar { display: none", css)
        self.assertIn(".chat-item-menu", css)
        self.assertIn(".chat-search-box", css)

    def test_sidebar_history_management_and_search_contracts(self):
        sidebar = _read(FRONTEND / "components" / "chat" / "sidebar.ts")
        for needle in (
            "开启新对话",
            "历史对话",
            "搜索历史对话",
            "chat-item-menu",
            "confirmDialog",
            "match_snippet",
            "appendHighlighted",
            "conversationBucket",
            "deleteConversationWithConfirm",
        ):
            self.assertIn(needle, sidebar)
        chat = _read(FRONTEND / "chat.ts")
        for needle in (
            "searchResults: null",
            "searching: false",
            "function setSearch(",
            "encodeURIComponent(needle)",
            "/api/ui/conversations?q=",
            "function render()",
        ):
            self.assertIn(needle, chat)
        types = _read(FRONTEND / "components" / "chat" / "types.ts")
        self.assertIn("searchResults: Conversation[] | null", types)
        self.assertIn("searchError: string | null", types)
        compiled = _read(STATIC_UI / "components" / "chat" / "sidebar.js")
        for needle in ("开启新对话", "历史对话", "搜索历史对话", "confirmDialog", "chat-item-menu"):
            self.assertIn(needle, compiled)
        compiled_chat = _read(STATIC_UI / "chat.js")
        self.assertIn("/api/ui/conversations?q=", compiled_chat)

    def test_search_errors_are_localized_and_scoped(self):
        fmt = _read(FRONTEND / "core" / "search-errors.ts")
        for needle in ("formatSearchError", "TLS handshake", "HTTP (401|403)", "request timeout", "mcp request failed"):
            self.assertIn(needle, fmt)
        chat = _read(FRONTEND / "chat.ts")
        self.assertIn('payload?.scope === "search"', chat)
        self.assertIn('role: "notice"', chat)
        self.assertIn('content: "联网搜索不可用"', chat)
        self.assertNotIn("formatSearchError", chat)
        tools = _read(FRONTEND / "components" / "settings" / "sections" / "tools-search-row.ts")
        user_search = _read(FRONTEND / "pages" / "user-search.ts")
        self.assertIn("formatSearchError", tools)
        self.assertIn("formatSearchError", user_search)
        providers = _read(REPO_ROOT / "backend" / "search" / "providers.py")
        for needle in ("_network_error", "_url_host", "TLS handshake failed", "_tavily_rest", "_exa_rest", "fallback:"):
            self.assertIn(needle, providers)
        css = _read(FRONTEND / "styles" / "chat.css")
        self.assertIn(".msg.notice .body", css)
        compiled = _read(STATIC_UI / "core" / "search-errors.js")
        self.assertIn("formatSearchError", compiled)

    def test_secret_inputs_reveal_saved_search_keys_with_eye_toggle(self):
        input_ts = _read(FRONTEND / "components" / "input.ts")
        for needle in ("withSecretToggle", "secret-input", "secret-toggle", "eyeOff", "aria-pressed"):
            self.assertIn(needle, input_ts)
        self.assertIn('options.type ?? "text") === "password"', input_ts)
        user_search = _read(FRONTEND / "pages" / "user-search.ts")
        self.assertIn("api_key: string", user_search)
        self.assertIn("value: provider.api_key", user_search)
        self.assertIn("body.api_key = key", user_search)
        self.assertIn("if (!usable) body.active = false", user_search)
        self.assertNotIn("留空保持不变", user_search)
        self.assertNotIn("留空不会覆盖", user_search)
        tools = _read(FRONTEND / "components" / "settings" / "sections" / "tools-search-row.ts")
        self.assertIn("withSecretToggle", tools)
        self.assertIn("keyInput.value = state.api_key", tools)
        self.assertIn("body.api_key = key", tools)
        self.assertIn("if (!usable) body.active = false", tools)
        self.assertNotIn("留空保持不变", tools)
        self.assertNotIn("留空不会覆盖", tools)
        types = _read(FRONTEND / "components" / "settings" / "types.ts")
        self.assertIn("api_key: string", types)
        app_css = _read(FRONTEND / "styles" / "app.css")
        settings_css = _read(FRONTEND / "styles" / "settings.css")
        for css in (app_css, settings_css):
            self.assertIn(".secret-input", css)
            self.assertIn(".secret-toggle", css)
        compiled_input = _read(STATIC_UI / "components" / "input.js")
        for needle in ("withSecretToggle", "secret-toggle", "eyeOff"):
            self.assertIn(needle, compiled_input)
        compiled_user_search = _read(STATIC_UI / "pages" / "user-search.js")
        self.assertIn("body.api_key = key", compiled_user_search)
        compiled_tools = _read(STATIC_UI / "components" / "settings" / "sections" / "tools-search-row.js")
        self.assertIn("withSecretToggle", compiled_tools)


class HtmlCspContractTests(unittest.TestCase):
    HTML_FILES = (
        TEMPLATES / "chat.html",
        TEMPLATES / "dashboard.html",
        FRONTEND / "chat.html",
        FRONTEND / "index.html",
    )

    def test_templates_have_no_inline_scripts_or_event_handlers(self):
        for path in self.HTML_FILES:
            text = _read(path)
            scripts = re.findall(r"<script\b([^>]*)>(.*?)</script>", text, flags=re.I | re.S)
            self.assertTrue(scripts, "expected module scripts in %s" % path)
            for attrs, body in scripts:
                self.assertIn("src=", attrs, "inline script breaks CSP in %s" % path)
                self.assertEqual(body.strip(), "", "inline script breaks CSP in %s" % path)
                src = re.search(r'src\s*=\s*"([^"]+)"', attrs)
                self.assertIsNotNone(src, "unquoted/missing script src in %s" % path)
                self.assertTrue(
                    src.group(1).startswith("/ui/"),
                    "script src must be same-origin in %s: %s" % (path, src.group(1)),
                )
            self.assertNotRegex(text, r"\son[a-z]+\s*=", "inline handler in %s" % path)
            self.assertNotIn("javascript:", text.lower())

    def test_compiled_templates_match_frontend_sources(self):
        self.assertEqual(
            _read(TEMPLATES / "chat.html"),
            _read(FRONTEND / "chat.html"),
            "built chat template is stale; run pnpm run build",
        )
        self.assertEqual(
            _read(TEMPLATES / "dashboard.html"),
            _read(FRONTEND / "index.html"),
            "built dashboard template is stale; run pnpm run build",
        )


if __name__ == "__main__":
    unittest.main()

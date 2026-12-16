import { test, afterEach } from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const uiRoot = resolve(here, "..", "static", "ui");

async function importUiModule(relativePath) {
  const source = await readFile(resolve(uiRoot, relativePath), "utf8");
  const dataUrl = "data:text/javascript;base64," + Buffer.from(source, "utf8").toString("base64");
  return import(dataUrl);
}

const clipboard = await importUiModule("core/clipboard.js");
const routing = await importUiModule("components/chat/conversation-routing.js");
const store = await importUiModule("core/store.js");
const searchErrors = await importUiModule("core/search-errors.js");

const savedGlobals = new Map();

function setGlobal(name, value) {
  if (!savedGlobals.has(name)) {
    savedGlobals.set(name, Object.getOwnPropertyDescriptor(globalThis, name));
  }
  Object.defineProperty(globalThis, name, {
    value,
    configurable: true,
    writable: true,
    enumerable: true,
  });
}

afterEach(() => {
  for (const [name, descriptor] of savedGlobals) {
    if (descriptor) Object.defineProperty(globalThis, name, descriptor);
    else delete globalThis[name];
  }
  savedGlobals.clear();
});

function makeFakeDom({ execResult = true, throwOnExec = false, openDialog = false } = {}) {
  const log = {
    created: [],
    appended: [],
    appendHosts: [],
    removed: [],
    focused: [],
    selected: [],
    ranges: [],
    commands: [],
    execSnapshot: null,
  };
  const bodyChildren = [];
  const dialogChildren = [];

  class FakeHTMLElement {
    constructor(tagName) {
      this.tagName = tagName;
      this.style = {};
      this.attributes = {};
      this.value = "";
      this.focusCount = 0;
      this.selected = false;
      this.selectionStart = null;
      this.selectionEnd = null;
      this.isConnected = false;
    }

    setAttribute(name, value) {
      this.attributes[name] = String(value);
    }

    focus(options) {
      this.focusCount += 1;
      log.focused.push({ el: this, options });
      document.activeElement = this;
    }

    select() {
      this.selected = true;
      log.selected.push(this);
    }

    setSelectionRange(start, end) {
      this.selectionStart = start;
      this.selectionEnd = end;
      log.ranges.push({ el: this, start, end });
    }

    remove() {
      const index = bodyChildren.indexOf(this);
      if (index >= 0) bodyChildren.splice(index, 1);
      const dialogIndex = dialogChildren.indexOf(this);
      if (dialogIndex >= 0) dialogChildren.splice(dialogIndex, 1);
      this.isConnected = false;
      log.removed.push(this);
    }
  }

  const active = new FakeHTMLElement("button");
  const dialog = openDialog ? new FakeHTMLElement("dialog") : null;
  const document = {
    activeElement: active,
    body: {
      appendChild(node) {
        bodyChildren.push(node);
        node.isConnected = true;
        log.appended.push(node);
        log.appendHosts.push("body");
      },
    },
    querySelectorAll(selector) {
      return selector === "dialog[open]" && dialog ? [dialog] : [];
    },
    createElement(tagName) {
      const node = new FakeHTMLElement(tagName);
      log.created.push(node);
      return node;
    },
    execCommand(command) {
      const area = log.created.find((node) => node.tagName === "textarea");
      log.commands.push(command);
      log.execSnapshot = {
        command,
        area,
        text: area?.value,
        selected: area?.selected,
        selectionStart: area?.selectionStart,
        selectionEnd: area?.selectionEnd,
        bodyTags: bodyChildren.map((node) => node.tagName),
        dialogTags: dialogChildren.map((node) => node.tagName),
        activeTag: document.activeElement?.tagName,
      };
      if (throwOnExec) throw new Error("execCommand denied");
      return execResult;
    },
  };
  if (dialog) {
    dialog.appendChild = (node) => {
      dialogChildren.push(node);
      node.isConnected = true;
      log.appended.push(node);
      log.appendHosts.push("dialog");
    };
  }

  function install() {
    setGlobal("document", document);
    setGlobal("HTMLElement", FakeHTMLElement);
  }

  return { document, active, log, bodyChildren, dialogChildren, dialog, install };
}

test("clipboard: secure context uses navigator.clipboard.writeText", async () => {
  const dom = makeFakeDom();
  dom.install();
  const writes = [];
  setGlobal("window", { isSecureContext: true });
  setGlobal("navigator", {
    clipboard: {
      writeText: async (text) => {
        writes.push(text);
      },
    },
  });

  const ok = await clipboard.copyText("secure clipboard text");
  assert.equal(ok, true);
  assert.deepEqual(writes, ["secure clipboard text"]);
  assert.equal(dom.log.commands.length, 0);
  assert.equal(dom.log.created.length, 0);
  assert.equal(dom.active.focusCount, 0);
});

test("clipboard: insecure HTTP path selects exact textarea text and returns true", async () => {
  const dom = makeFakeDom({ execResult: true });
  dom.install();
  setGlobal("window", { isSecureContext: false });
  setGlobal("navigator", { clipboard: undefined });

  const text = "line one\n  line two — 中文 🙃";
  const ok = await clipboard.copyText(text);
  assert.equal(ok, true);
  assert.deepEqual(dom.log.commands, ["copy"]);
  const snap = dom.log.execSnapshot;
  assert.equal(snap.command, "copy");
  assert.equal(snap.area.tagName, "textarea");
  assert.equal(snap.text, text);
  assert.equal(snap.selected, true);
  assert.equal(snap.selectionStart, 0);
  assert.equal(snap.selectionEnd, text.length);
  assert.deepEqual(snap.bodyTags, ["textarea"]);
  assert.equal(snap.area.attributes.readonly, "");
  assert.equal(snap.area.attributes["aria-hidden"], "true");
  assert.equal(snap.area.style.opacity, "0");
  assert.equal(snap.area.style.position, "fixed");

  assert.equal(dom.log.removed.length, 1);
  assert.equal(dom.log.removed[0], snap.area);
  assert.equal(dom.bodyChildren.length, 0);
  assert.equal(dom.active.focusCount, 1);
  assert.equal(dom.log.focused.at(-1).el, dom.active);
  assert.deepEqual(dom.log.focused.at(-1).options, { preventScroll: true });
});

test("clipboard: legacy fallback focuses scratch textarea inside open modal dialog", async () => {
  const dom = makeFakeDom({ execResult: true, openDialog: true });
  dom.install();
  setGlobal("window", { isSecureContext: false });
  setGlobal("navigator", { clipboard: undefined });

  const ok = await clipboard.copyText("modal api key");
  assert.equal(ok, true);
  assert.deepEqual(dom.log.appendHosts, ["dialog"]);
  assert.equal(dom.bodyChildren.length, 0);
  assert.equal(dom.dialogChildren.length, 0);
  const snap = dom.log.execSnapshot;
  assert.equal(snap.area.tagName, "textarea");
  assert.equal(snap.text, "modal api key");
  assert.equal(snap.selected, true);
  assert.equal(snap.activeTag, "textarea");
  assert.deepEqual(snap.dialogTags, ["textarea"]);
  assert.deepEqual(snap.bodyTags, []);
  assert.equal(dom.log.focused.at(-1).el, dom.active);
  assert.equal(dom.document.activeElement, dom.active);
});

test("clipboard: navigator.clipboard absent on insecure origin falls back to execCommand", async () => {
  const dom = makeFakeDom({ execResult: true });
  dom.install();
  setGlobal("window", { isSecureContext: true });
  setGlobal("navigator", {});

  const ok = await clipboard.copyText("fallback text");
  assert.equal(ok, true);
  assert.deepEqual(dom.log.commands, ["copy"]);
  assert.equal(dom.log.execSnapshot.text, "fallback text");
  assert.equal(dom.active.focusCount, 1);
});

test("clipboard: execCommand failure returns false and still restores focus", async () => {
  const dom = makeFakeDom({ execResult: false });
  dom.install();
  setGlobal("window", { isSecureContext: false });
  setGlobal("navigator", {});

  const ok = await clipboard.copyText("will fail");
  assert.equal(ok, false);
  assert.equal(dom.log.execSnapshot.text, "will fail");
  assert.equal(dom.bodyChildren.length, 0);
  assert.equal(dom.active.focusCount, 1);
  assert.equal(dom.log.focused.at(-1).el, dom.active);
});

test("clipboard: execCommand exception returns false and restores focus", async () => {
  const dom = makeFakeDom({ throwOnExec: true });
  dom.install();
  setGlobal("window", { isSecureContext: false });
  setGlobal("navigator", {});

  const ok = await clipboard.copyText("boom");
  assert.equal(ok, false);
  assert.deepEqual(dom.log.commands, ["copy"]);
  assert.equal(dom.bodyChildren.length, 0);
  assert.equal(dom.active.focusCount, 1);
});

test("clipboard: rejected writeText falls through to fallback and reports result", async () => {
  const dom = makeFakeDom({ execResult: false });
  dom.install();
  setGlobal("window", { isSecureContext: true });
  setGlobal("navigator", {
    clipboard: {
      writeText: async () => {
        throw new Error("permission denied");
      },
    },
  });

  const failed = await clipboard.copyText("fallback denied");
  assert.equal(failed, false);
  assert.deepEqual(dom.log.commands, ["copy"]);
  assert.equal(dom.log.execSnapshot.text, "fallback denied");
  assert.equal(dom.active.focusCount, 1);

  const domOk = makeFakeDom({ execResult: true });
  domOk.install();
  setGlobal("navigator", {
    clipboard: {
      writeText: async () => {
        throw new Error("not allowed");
      },
    },
  });
  const recovered = await clipboard.copyText("fallback works");
  assert.equal(recovered, true);
  assert.equal(domOk.log.execSnapshot.text, "fallback works");
});

const SAMPLE_HASH = "c48e408f-8c94-4c06-af87-3514f0ea0522";
const SECOND_HASH = "11111111-2222-4333-8444-555555555555";

test("conversation routing: parses UUID hash ids and legacy numeric ids", () => {
  assert.equal(routing.conversationIdFromPath(`/a/chat/s/${SAMPLE_HASH}`), SAMPLE_HASH);
  assert.equal(routing.conversationIdFromPath(`/chat/s/${SAMPLE_HASH}`), SAMPLE_HASH);
  assert.equal(routing.conversationIdFromPath(`/chat/${SAMPLE_HASH}/`), SAMPLE_HASH);
  assert.equal(routing.conversationIdFromPath(`/a/chat/s/${SAMPLE_HASH.toUpperCase()}`), SAMPLE_HASH);
  assert.equal(routing.conversationIdFromPath("/a/chat/s/42"), "42");
  assert.equal(routing.conversationIdFromPath("/chat/42"), "42");
  assert.equal(routing.conversationIdFromPath("/a/chat/s/42/"), "42");
  assert.equal(routing.conversationIdFromPath("/chat/7/"), "7");
  assert.equal(routing.conversationIdFromPath("/a/chat/s/0"), null);
  assert.equal(routing.conversationIdFromPath("/chat/0"), null);
  assert.equal(routing.conversationIdFromPath("/a/chat/s/-3"), null);
  assert.equal(routing.conversationIdFromPath("/a/chat/s/abc"), null);
  assert.equal(routing.conversationIdFromPath("/a/chat/s/not-a-uuid"), null);
  assert.equal(routing.conversationIdFromPath("/chat/s/not-a-uuid"), null);
  assert.equal(routing.conversationIdFromPath("/chat/nope"), null);
  assert.equal(routing.conversationIdFromPath("/a/chat/s/42/extra"), null);
  assert.equal(routing.conversationIdFromPath("/"), null);
  assert.equal(routing.conversationIdFromPath("/a/chat/s/9007199254740993"), null);
  assert.equal(routing.canonicalConversationPath(SAMPLE_HASH), `/a/chat/s/${SAMPLE_HASH}`);
  assert.equal(routing.canonicalConversationPath("42"), "/a/chat/s/42");
  assert.equal(routing.canonicalConversationPath(null), "/");
  assert.equal(routing.canonicalConversationPath(""), "/");
});

test("conversation routing: syncConversationUrl updates history and preserves query", () => {
  const calls = [];
  const location = { pathname: "/", search: "" };
  function applyTarget(target) {
    const url = new URL(target, "http://localhost");
    location.pathname = url.pathname;
    location.search = url.search;
  }
  const history = {
    state: { existing: true },
    pushState(state, title, target) {
      calls.push({ kind: "push", state: { ...state }, target });
      this.state = state;
      applyTarget(target);
    },
    replaceState(state, title, target) {
      calls.push({ kind: "replace", state: { ...state }, target });
      this.state = state;
      applyTarget(target);
    },
  };
  setGlobal("window", { location, history });

  routing.syncConversationUrl(SAMPLE_HASH);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].kind, "push");
  assert.equal(calls[0].target, `/a/chat/s/${SAMPLE_HASH}`);
  assert.deepEqual(calls[0].state, { existing: true, conversationId: SAMPLE_HASH });
  assert.equal(location.pathname, `/a/chat/s/${SAMPLE_HASH}`);

  routing.syncConversationUrl(SAMPLE_HASH);
  assert.equal(calls.length, 1, "same URL must not push a duplicate entry");

  location.search = "?model=x";
  routing.syncConversationUrl(SECOND_HASH, { preserveQuery: true });
  assert.equal(calls.length, 2);
  assert.equal(calls[1].kind, "push");
  assert.equal(calls[1].target, `/a/chat/s/${SECOND_HASH}?model=x`);
  assert.equal(calls[1].state.conversationId, SECOND_HASH);

  routing.syncConversationUrl(SECOND_HASH, { replace: true });
  assert.equal(calls.length, 3);
  assert.equal(calls[2].kind, "replace");
  assert.equal(calls[2].target, `/a/chat/s/${SECOND_HASH}`);

  history.state = null;
  routing.syncConversationUrl(null, { replace: true });
  assert.equal(calls.length, 4);
  assert.equal(calls[3].target, "/");
  assert.deepEqual(calls[3].state, { conversationId: null });
});

test("search error formatter: localizes transport, auth and combined fallback errors", () => {
  const tls = searchErrors.formatSearchError(
    "tavily TLS handshake failed (mcp.tavily.com); fallback: tavily REST TLS handshake failed (api.tavily.com)",
  );
  assert.match(tls, /TLS 握手被中断/);
  assert.match(tls, /mcp\.tavily\.com、api\.tavily\.com/);
  assert.match(tls, /博查|MCP/);
  assert.match(searchErrors.formatSearchError("bocha HTTP 401 (api.bochaai.com)"), /鉴权失败/);
  assert.match(searchErrors.formatSearchError("exa request timeout (mcp.exa.ai)"), /超时/);
  assert.match(searchErrors.formatSearchError("custom MCP connect failed (mcp.local)"), /连接失败/);
  assert.match(searchErrors.formatSearchError("mcp request failed"), /MCP 搜索连接失败/);
  assert.match(searchErrors.formatSearchError("missing api key"), /未配置 API Key/);
  assert.equal(searchErrors.formatSearchError(""), "搜索请求失败，请检查搜索源配置");
  assert.equal(searchErrors.formatSearchError("unexpected custom detail"), "unexpected custom detail");
});

test("model registry and live stats contracts are compiled", async () => {
  const fs = await import("node:fs/promises");
  const chat = await fs.readFile(new URL("../static/ui/chat.js", import.meta.url), "utf8");
  const view = await fs.readFile(new URL("../static/ui/components/chat/message-view.js", import.meta.url), "utf8");
  assert.match(chat, /liveStats/);
  assert.match(chat, /includes|event\.event === "stats"|event\.event=="stats"/);
  assert.match(view, /msg-live-stats/);
  assert.match(view, /生成中/);
});

test("frontend store: me/permissions/config state helpers", () => {
  assert.equal(store.can(null), true);
  assert.equal(store.can("users.read"), false);
  store.setMe({ permissions: ["users.read", "chat.use"] });
  assert.equal(store.can("users.read"), true);
  assert.equal(store.can("users.write"), false);
  assert.equal(store.getMe().permissions.length, 2);
  store.setConfig({ site_name: "Thor LLM", registration_open: false });
  assert.deepEqual(store.getConfig(), { site_name: "Thor LLM", registration_open: false });
});

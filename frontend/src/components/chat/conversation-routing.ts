const DEEPSEEK_CHAT_PREFIX = "/a/chat/s/";
const CHAT_S_PREFIX = "/chat/s/";
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function conversationIdFromPath(pathname: string = window.location.pathname): string | null {
  const path = pathname.replace(/\/+$/, "") || "/";
  let raw: string | undefined;
  if (path.startsWith(DEEPSEEK_CHAT_PREFIX)) raw = path.slice(DEEPSEEK_CHAT_PREFIX.length);
  else if (path.startsWith(CHAT_S_PREFIX)) raw = path.slice(CHAT_S_PREFIX.length);
  else if (path.startsWith("/chat/")) raw = path.slice("/chat/".length);
  if (!raw || raw.includes("/")) return null;
  if (UUID_PATTERN.test(raw)) return raw.toLowerCase();
  if (/^\d+$/.test(raw)) {
    const id = Number(raw);
    return Number.isSafeInteger(id) && id > 0 ? String(id) : null;
  }
  return null;
}

export function canonicalConversationPath(hashId: string | null): string {
  return hashId ? `${DEEPSEEK_CHAT_PREFIX}${hashId}` : "/";
}

export function syncConversationUrl(
  hashId: string | null,
  options: { replace?: boolean; preserveQuery?: boolean } = {},
): void {
  const path = canonicalConversationPath(hashId);
  const target = options.preserveQuery && window.location.search ? `${path}${window.location.search}` : path;
  if (window.location.pathname + window.location.search === target) return;
  const historyState = { ...(window.history.state ?? {}), conversationId: hashId };
  if (options.replace) {
    window.history.replaceState(historyState, "", target);
  } else {
    window.history.pushState(historyState, "", target);
  }
}

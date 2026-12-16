import { el, icon } from "../../core/dom.js";

/** One normalized search source from a provider. */
export interface WebSearchSource {
  title?: string;
  url?: string;
  snippet?: string;
  publishedAt?: string;
}

/** Structured web-search payload attached to an assistant turn. */
export interface WebSearchPayload {
  kind?: string;
  query?: string;
  provider?: string;
  results: WebSearchSource[];
  truncated?: boolean;
}

function stringField(value: unknown): string | undefined {
  return typeof value === "string" && value.trim() !== "" ? value : undefined;
}

/** Normalize provider results from a search event or stored history record. */
export function normalizeSearchResults(raw: unknown): WebSearchSource[] {
  if (!Array.isArray(raw)) return [];
  const out: WebSearchSource[] = [];
  for (const item of raw) {
    if (!item || typeof item !== "object") continue;
    const record = item as Record<string, unknown>;
    const title = stringField(record.title);
    const url = stringField(record.url);
    const snippet = stringField(record.snippet);
    const publishedAt =
      stringField(record.publishedAt) ??
      stringField(record.published_at) ??
      stringField(record.published);
    if (!title && !url && !snippet && !publishedAt) continue;
    out.push({ title, url, snippet, publishedAt });
  }
  return out;
}

function safeHref(url: string | undefined): string | undefined {
  if (!url) return undefined;
  try {
    const { protocol } = new URL(url);
    return protocol === "http:" || protocol === "https:" ? url : undefined;
  } catch {
    return undefined;
  }
}

function linkLabel(url: string | undefined, title: string | undefined): string {
  if (title) return title;
  if (!url) return "";
  try {
    const { hostname } = new URL(url);
    return hostname === "" ? url : hostname;
  } catch {
    return url;
  }
}

/**
 * DSH WebBlock-equivalent web search card: optional provider/query header,
 * numbered safe source links with snippets, capped scrolling list and an empty
 * state when a search returned no results.
 */
export function createWebSearchBlock(search: WebSearchPayload): HTMLElement {
  const results = Array.isArray(search.results) ? search.results : [];
  const root = el("div", { className: "chat-web-block" });
  root.setAttribute("data-web", "search");

  const provider = stringField(search.provider);
  const query = stringField(search.query);
  if (provider || query) {
    const head = el("div", { className: "chat-web-head" });
    const headIcon = el("span", { className: "chat-web-head-icon" });
    headIcon.appendChild(icon("globe", { size: 14 }));
    head.appendChild(headIcon);
    if (provider) head.appendChild(el("span", { className: "chat-web-provider", text: provider }));
    if (query) {
      head.appendChild(
        el("span", { className: "chat-web-query", text: query, attrs: { title: query } }),
      );
    }
    root.appendChild(head);
  }

  if (results.length === 0) {
    root.appendChild(el("div", { className: "chat-web-empty", text: "未找到相关结果" }));
  } else {
    const list = el("ol", { className: "chat-web-sources" });
    results.forEach((source, index) => {
      const item = el("li", { className: "chat-web-source", attrs: { value: index + 1 } });
      const label = linkLabel(source.url, source.title);
      const href = safeHref(source.url);
      if (href) {
        const link = el("a", {
          className: "chat-web-source-link",
          attrs: { href, target: "_blank", rel: "noopener noreferrer" },
        });
        const linkIcon = icon("link", { size: 14 });
        linkIcon.classList.add("chat-web-link-icon");
        link.appendChild(linkIcon);
        link.appendChild(document.createTextNode(label));
        item.appendChild(link);
      } else if (label) {
        item.appendChild(el("span", { className: "chat-web-source-plain", text: label }));
      }
      if (source.snippet) {
        item.appendChild(el("div", { className: "chat-web-snippet", text: source.snippet }));
      }
      if (source.publishedAt) {
        item.appendChild(el("div", { className: "chat-web-published", text: source.publishedAt }));
      }
      list.appendChild(item);
    });
    root.appendChild(list);
  }

  if (search.truncated) {
    root.appendChild(
      el("div", { className: "chat-web-truncated", text: "搜索结果已截断" }),
    );
  }
  return root;
}

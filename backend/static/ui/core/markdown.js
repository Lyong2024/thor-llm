/* Minimal, dependency-free Markdown → HTML. Input is escaped first, so model
   output can never inject markup. Streaming-safe: an unclosed fence is still
   rendered as a code block for the partial text received so far. */
const ESCAPES = {
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
};
function escapeHtml(text) {
    return text.replace(/[&<>"]/g, (ch) => ESCAPES[ch] ?? ch);
}
const LINK = /\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g;
const BARE = /(^|[\s(（])(https?:\/\/[^\s<)）]+)/g;
const CODE = /`([^`\n]+)`/g;
const BOLD = /\*\*([^*\n]+)\*\*/g;
const STRIKE = /~~([^~\n]+)~~/g;
const ITALIC = /(^|[^*\w])\*([^*\n]+)\*/g;
const MATH = /\$\$([\s\S]+?)\$\$|\$([^$\n]+?)\$|\\\(([\s\S]+?)\\\)/g;
function renderMath(tex, display) {
    const engine = globalThis.katex;
    if (!engine || !tex.trim())
        return null;
    try {
        const html = engine.renderToString(tex.trim(), {
            displayMode: display,
            throwOnError: false,
            output: "html",
        });
        return `<span class="md-math${display ? " md-math-block" : ""}">${html}</span>`;
    }
    catch {
        return null;
    }
}
function inlinePlain(text) {
    return escapeHtml(text)
        .replace(CODE, "<code>$1</code>")
        .replace(BOLD, "<strong>$1</strong>")
        .replace(STRIKE, "<del>$1</del>")
        .replace(ITALIC, "$1<em>$2</em>")
        .replace(LINK, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>')
        .replace(BARE, '$1<a href="$2" target="_blank" rel="noopener noreferrer">$2</a>');
}
function inline(text) {
    let out = "";
    let cursor = 0;
    for (const match of text.matchAll(MATH)) {
        const index = match.index ?? 0;
        out += inlinePlain(text.slice(cursor, index));
        const tex = match[1] ?? match[2] ?? match[3] ?? "";
        const display = match[1] !== undefined;
        out += renderMath(tex, display) ?? escapeHtml(match[0]);
        cursor = index + match[0].length;
    }
    out += inlinePlain(text.slice(cursor));
    return out;
}
const FENCE = /^```+\s*([\w+#.-]*)\s*$/;
const HEADING = /^(#{1,6})\s+(.*)$/;
const BULLET = /^\s*[-*+]\s+(.*)$/;
const NUMBERED = /^\s*\d+[.)]\s+(.*)$/;
const RULE = /^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/;
const QUOTE = /^\s*>\s?(.*)$/;
const TABLE_ROW = /^\s*\|(.+)\|\s*$/;
const TABLE_SEP = /^\s*\|?[\s:|-]+\|?\s*$/;
const KEYWORDS = {
    python: ["def", "class", "return", "if", "elif", "else", "for", "while", "import", "from", "as", "with", "try", "except", "finally", "raise", "yield", "lambda", "pass", "break", "continue", "in", "is", "not", "and", "or", "None", "True", "False", "async", "await"],
    javascript: ["function", "const", "let", "var", "return", "if", "else", "for", "while", "class", "new", "import", "export", "from", "async", "await", "try", "catch", "finally", "throw", "typeof", "instanceof", "null", "undefined", "true", "false", "this"],
    typescript: ["function", "const", "let", "var", "return", "if", "else", "for", "while", "class", "interface", "type", "enum", "new", "import", "export", "from", "async", "await", "try", "catch", "finally", "throw", "typeof", "null", "undefined", "true", "false", "this", "implements", "extends"],
    bash: ["if", "then", "else", "elif", "fi", "for", "while", "do", "done", "case", "esac", "function", "echo", "exit", "set", "local", "export", "source", "return"],
    json: ["true", "false", "null"],
    sql: ["select", "from", "where", "insert", "into", "values", "update", "set", "delete", "join", "left", "right", "group", "by", "order", "limit", "create", "table", "alter", "drop", "and", "or", "not", "null", "as"],
    rust: ["fn", "let", "mut", "pub", "struct", "enum", "impl", "trait", "for", "while", "loop", "if", "else", "match", "return", "use", "mod", "async", "await", "move", "self", "Self", "Some", "None", "Ok", "Err"],
    go: ["func", "package", "import", "type", "struct", "interface", "var", "const", "return", "if", "else", "for", "range", "go", "defer", "chan", "map", "switch", "case", "default", "nil", "true", "false"],
    c: ["int", "char", "float", "double", "void", "struct", "enum", "union", "return", "if", "else", "for", "while", "switch", "case", "break", "continue", "typedef", "static", "const", "sizeof", "include"],
    cpp: ["int", "char", "float", "double", "void", "class", "struct", "enum", "namespace", "template", "typename", "return", "if", "else", "for", "while", "switch", "case", "break", "continue", "const", "static", "auto", "using", "public", "private", "protected", "include"],
};
const LANG_ALIAS = {
    py: "python",
    js: "javascript",
    ts: "typescript",
    sh: "bash",
    shell: "bash",
    zsh: "bash",
    rs: "rust",
    golang: "go",
    h: "c",
    hpp: "cpp",
    cc: "cpp",
};
const HASH_COMMENT = { python: true, bash: true };
function highlight(code, rawLang) {
    const lang = LANG_ALIAS[rawLang] ?? rawLang;
    const words = KEYWORDS[lang];
    if (!words || words.length === 0)
        return escapeHtml(code);
    const comment = HASH_COMMENT[lang] ? "#[^\\n]*" : "\\/\\/[^\\n]*";
    const pattern = new RegExp(`("(?:\\\\.|[^"\\\\])*"|'(?:\\\\.|[^'\\\\])*'|\`(?:\\\\.|[^\`\\\\])*\`|${comment}|\\b\\d+(?:\\.\\d+)?\\b|\\b(?:${words.join("|")})\\b)`, "g");
    let out = "";
    let cursor = 0;
    for (const match of code.matchAll(pattern)) {
        const index = match.index ?? 0;
        out += escapeHtml(code.slice(cursor, index));
        const token = match[0];
        const cls = /^["'`]/.test(token)
            ? "tok-str"
            : token.startsWith("#") || token.startsWith("//")
                ? "tok-com"
                : /^\d/.test(token)
                    ? "tok-num"
                    : "tok-kw";
        out += `<span class="${cls}">${escapeHtml(token)}</span>`;
        cursor = index + token.length;
    }
    out += escapeHtml(code.slice(cursor));
    return out;
}
function isBlockStart(line) {
    return (FENCE.test(line) ||
        HEADING.test(line) ||
        RULE.test(line) ||
        QUOTE.test(line) ||
        BULLET.test(line) ||
        NUMBERED.test(line) ||
        TABLE_ROW.test(line));
}
function splitRow(line) {
    const inner = line.trim().replace(/^\|/, "").replace(/\|$/, "");
    return inner.split("|").map((cell) => cell.trim());
}
function table(lines, start) {
    const head = lines[start] ?? "";
    const sep = lines[start + 1] ?? "";
    if (!TABLE_ROW.test(head) || !TABLE_SEP.test(sep) || !sep.includes("-"))
        return null;
    const cells = splitRow(head);
    const rows = [];
    let index = start + 2;
    while (index < lines.length && TABLE_ROW.test(lines[index] ?? "")) {
        rows.push(lines[index] ?? "");
        index += 1;
    }
    const headHtml = cells.map((cell) => `<th>${inline(cell)}</th>`).join("");
    const bodyHtml = rows
        .map((row) => {
        const cols = splitRow(row);
        const filled = cells.map((_, i) => `<td>${inline(cols[i] ?? "")}</td>`).join("");
        return `<tr>${filled}</tr>`;
    })
        .join("");
    return {
        html: `<div class="md-table"><table><thead><tr>${headHtml}</tr></thead><tbody>${bodyHtml}</tbody></table></div>`,
        next: index,
    };
}
export function renderMarkdown(source) {
    const lines = source.replace(/\r\n?/g, "\n").split("\n");
    const out = [];
    let i = 0;
    while (i < lines.length) {
        const line = lines[i] ?? "";
        if (!line.trim()) {
            i += 1;
            continue;
        }
        const trimmed = line.trim();
        if (trimmed.startsWith("$$") || trimmed.startsWith("\\[")) {
            const closer = trimmed.startsWith("$$") ? "$$" : "\\]";
            if (trimmed.length > 2 && trimmed.endsWith(closer) && trimmed !== closer) {
                const tex = trimmed.slice(2, -2);
                out.push(renderMath(tex, true) ?? `<p>${inline(line)}</p>`);
                i += 1;
                continue;
            }
            const body = [];
            const head = trimmed.slice(2).trim();
            if (head)
                body.push(head);
            i += 1;
            while (i < lines.length) {
                const current = (lines[i] ?? "").trim();
                if (current.endsWith(closer)) {
                    const tail = current.slice(0, -2).trim();
                    if (tail)
                        body.push(tail);
                    i += 1;
                    break;
                }
                body.push(lines[i] ?? "");
                i += 1;
            }
            out.push(renderMath(body.join("\n"), true) ?? `<p>${inline(line)}</p>`);
            continue;
        }
        const fence = FENCE.exec(line);
        if (fence) {
            const lang = fence[1] ?? "";
            const body = [];
            i += 1;
            while (i < lines.length && !/^```+\s*$/.test(lines[i] ?? "")) {
                body.push(lines[i] ?? "");
                i += 1;
            }
            i += 1;
            const label = lang ? `<span class="md-lang">${escapeHtml(lang)}</span>` : "";
            const code = highlight(body.join("\n"), lang.toLowerCase());
            out.push(`<div class="md-code">${label}<pre><code>${code}</code></pre></div>`);
            continue;
        }
        const tableBlock = table(lines, i);
        if (tableBlock) {
            out.push(tableBlock.html);
            i = tableBlock.next;
            continue;
        }
        const heading = HEADING.exec(line);
        if (heading) {
            const level = Math.min(6, (heading[1] ?? "#").length + 2);
            out.push(`<h${level}>${inline(heading[2] ?? "")}</h${level}>`);
            i += 1;
            continue;
        }
        if (RULE.test(line)) {
            out.push("<hr>");
            i += 1;
            continue;
        }
        if (QUOTE.test(line)) {
            const body = [];
            while (i < lines.length && QUOTE.test(lines[i] ?? "")) {
                body.push(QUOTE.exec(lines[i] ?? "")?.[1] ?? "");
                i += 1;
            }
            out.push(`<blockquote>${inline(body.join("\n")).replace(/\n/g, "<br>")}</blockquote>`);
            continue;
        }
        if (BULLET.test(line) || NUMBERED.test(line)) {
            const ordered = NUMBERED.test(line);
            const pattern = ordered ? NUMBERED : BULLET;
            const items = [];
            while (i < lines.length && pattern.test(lines[i] ?? "")) {
                items.push(pattern.exec(lines[i] ?? "")?.[1] ?? "");
                i += 1;
            }
            const tag = ordered ? "ol" : "ul";
            out.push(`<${tag}>${items.map((item) => `<li>${inline(item)}</li>`).join("")}</${tag}>`);
            continue;
        }
        const paragraph = [];
        while (i < lines.length) {
            const current = lines[i] ?? "";
            if (!current.trim())
                break;
            if (paragraph.length && isBlockStart(current))
                break;
            paragraph.push(current);
            i += 1;
        }
        out.push(`<p>${inline(paragraph.join("\n")).replace(/\n/g, "<br>")}</p>`);
    }
    return out.join("");
}

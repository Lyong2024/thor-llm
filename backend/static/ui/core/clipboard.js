/**
 * Clipboard helpers that work on both HTTPS/localhost (async Clipboard API)
 * and plain HTTP origins such as http://192.168.50.88 where
 * `navigator.clipboard` is unavailable because the context is not secure.
 */
function legacyCopyText(text) {
    const active = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.setAttribute("aria-hidden", "true");
    area.style.position = "fixed";
    area.style.top = "0";
    area.style.left = "0";
    area.style.width = "1px";
    area.style.height = "1px";
    area.style.padding = "0";
    area.style.border = "0";
    area.style.opacity = "0";
    area.style.pointerEvents = "none";
    // A modal <dialog> makes the rest of the document inert, so a textarea
    // appended to <body> cannot receive focus/selection (execCommand("copy")
    // then silently copies nothing). Mount the scratch textarea inside the
    // topmost open dialog when one exists.
    let host = document.body;
    if (typeof document.querySelectorAll === "function") {
        const dialogs = document.querySelectorAll("dialog[open]");
        const top = dialogs.length > 0 ? dialogs[dialogs.length - 1] : undefined;
        if (top)
            host = top;
    }
    host.appendChild(area);
    let copied = false;
    try {
        area.focus({ preventScroll: true });
        area.select();
        area.setSelectionRange(0, text.length);
        copied = document.activeElement === area && document.execCommand("copy");
    }
    catch {
        copied = false;
    }
    finally {
        area.remove();
        if (active && typeof active.focus === "function") {
            try {
                active.focus({ preventScroll: true });
            }
            catch {
                /* ignore focus restore failures */
            }
        }
    }
    return copied;
}
/** Copy text to the clipboard; falls back to execCommand on insecure origins. */
export async function copyText(text) {
    if (typeof navigator !== "undefined" &&
        navigator.clipboard &&
        typeof navigator.clipboard.writeText === "function" &&
        (typeof window === "undefined" || window.isSecureContext)) {
        try {
            await navigator.clipboard.writeText(text);
            return true;
        }
        catch {
            /* permission/gesture error: fall through to legacy copy */
        }
    }
    return legacyCopyText(text);
}
/** Select all text inside a node (used when every copy path is unavailable). */
export function selectNodeText(node) {
    const range = document.createRange();
    range.selectNodeContents(node);
    const selection = window.getSelection();
    selection?.removeAllRanges();
    selection?.addRange(range);
}

export function maskedPrefix(prefix) {
    const trimmed = prefix.replace(/[•*]+$/u, "");
    if (!trimmed)
        return "sk-thor-••••••••";
    return `${trimmed}••••••••`;
}
export function filterKeys(keys, options) {
    const query = options.query.trim().toLowerCase();
    return keys.filter((key) => {
        if (options.userId && String(key.user_id) !== options.userId)
            return false;
        if (options.status === "active" && key.revoked_at)
            return false;
        if (options.status === "revoked" && !key.revoked_at)
            return false;
        if (query) {
            const haystack = `${key.name} ${key.prefix} ${key.username ?? ""}`.toLowerCase();
            if (!haystack.includes(query))
                return false;
        }
        return true;
    });
}
export { errorMessage, isAbortError } from "../errors.js";

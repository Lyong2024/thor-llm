export function isAbortError(error) {
    return error instanceof DOMException && error.name === "AbortError";
}
export function errorMessage(error, fallback = "操作失败，请稍后重试") {
    if (error instanceof Error && error.message)
        return error.message;
    return fallback;
}

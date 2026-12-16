export function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

export function errorMessage(error: unknown, fallback = "操作失败，请稍后重试"): string {
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

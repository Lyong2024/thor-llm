export type KeysScope = "admin" | "self";

export interface KeyRow {
  id: number;
  user_id: number;
  username: string | null;
  name: string;
  prefix: string;
  created_at: string;
  revoked_at: string | null;
  last_used_at: string | null;
  request_count: number;
}

export interface UserRow {
  id: number;
  username: string;
  status: string;
  rbac_role: string | null;
}

export interface CreatedKey extends KeyRow {
  key: string;
}

export interface KeyFilterOptions {
  query: string;
  userId: string;
  status: string;
}

export function maskedPrefix(prefix: string): string {
  const trimmed = prefix.replace(/[•*]+$/u, "");
  if (!trimmed) return "sk-thor-••••••••";
  return `${trimmed}••••••••`;
}

export function filterKeys(keys: readonly KeyRow[], options: KeyFilterOptions): KeyRow[] {
  const query = options.query.trim().toLowerCase();
  return keys.filter((key) => {
    if (options.userId && String(key.user_id) !== options.userId) return false;
    if (options.status === "active" && key.revoked_at) return false;
    if (options.status === "revoked" && !key.revoked_at) return false;
    if (query) {
      const haystack = `${key.name} ${key.prefix} ${key.username ?? ""}`.toLowerCase();
      if (!haystack.includes(query)) return false;
    }
    return true;
  });
}

export { errorMessage, isAbortError } from "../errors.js";

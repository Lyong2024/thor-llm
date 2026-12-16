export type UsageRange = "7" | "14" | "30";

export type UsageMetric = "requests" | "avg_ms";

export interface UsageRangeOption {
  value: UsageRange;
  label: string;
  days: number;
}

export const USAGE_RANGES: readonly UsageRangeOption[] = [
  { value: "7", label: "7 天", days: 7 },
  { value: "14", label: "14 天", days: 14 },
  { value: "30", label: "30 天", days: 30 },
];

export function daysForRange(range: UsageRange): number {
  return USAGE_RANGES.find((item) => item.value === range)?.days ?? 14;
}

export interface UsagePoint {
  date: string;
  requests: number;
  success: number;
  avg_ms: number;
}

export interface KeyUsage {
  id: number;
  user_id?: number;
  username?: string | null;
  name: string;
  prefix: string;
  created_at: string;
  revoked_at: string | null;
  last_used_at: string | null;
  request_count?: number;
  requests?: number;
  last_request_at?: string | null;
}

export interface UserUsage {
  id: number;
  username: string;
  status: string;
  requests: number;
  success: number;
  last_used_at: string | null;
}

export interface RecentRequest {
  created_at: string;
  path: string;
  status: number;
  duration_ms: number;
  username: string | null;
  key_name: string | null;
}

export interface UsageTotals {
  requests: number;
  success: number;
  avg_ms: number;
  today: number;
  active_keys: number;
  total_keys: number;
}

export interface UsagePayload {
  scope: "admin" | "self";
  days?: number;
  series: UsagePoint[];
  totals: UsageTotals;
  by_key: KeyUsage[];
  by_user: UserUsage[];
  recent: RecentRequest[];
}

export function requestsOf(key: KeyUsage): number {
  if (typeof key.requests === "number") return key.requests;
  return key.request_count ?? 0;
}

export function lastUsedOf(key: KeyUsage): string | null {
  if (key.last_request_at) return key.last_request_at;
  return key.last_used_at;
}

export function successRatePercent(totals: UsageTotals): number {
  if (totals.requests <= 0) return 0;
  return Math.round((totals.success / totals.requests) * 1000) / 10;
}

export const USAGE_RANGES = [
    { value: "7", label: "7 天", days: 7 },
    { value: "14", label: "14 天", days: 14 },
    { value: "30", label: "30 天", days: 30 },
];
export function daysForRange(range) {
    return USAGE_RANGES.find((item) => item.value === range)?.days ?? 14;
}
export function requestsOf(key) {
    if (typeof key.requests === "number")
        return key.requests;
    return key.request_count ?? 0;
}
export function lastUsedOf(key) {
    if (key.last_request_at)
        return key.last_request_at;
    return key.last_used_at;
}
export function successRatePercent(totals) {
    if (totals.requests <= 0)
        return 0;
    return Math.round((totals.success / totals.requests) * 1000) / 10;
}

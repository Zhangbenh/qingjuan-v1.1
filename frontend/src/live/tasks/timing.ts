import { onScopeDispose, ref } from "vue";
import type { TaskAvailability, TaskSummary, TaskTiming } from "./types";

export const availabilityLabels: Record<TaskAvailability, string> = { scheduled: "待开始", active: "开放中", expired: "已截止", closed: "已结束" };
export const MAX_TIME_LIMIT = 2147483647;
export function instantMicros(value: string): bigint | null {
  const ms = Date.parse(value), fraction = /\.(\d+)(?:Z|[+-]\d\d:\d\d)$/.exec(value)?.[1] ?? "";
  return Number.isFinite(ms) ? BigInt(ms) * 1000n + BigInt(fraction.padEnd(6, "0").slice(3, 6) || "0") : null;
}
export function compareInstants(a: string, b: string): number | null {
  const first = instantMicros(a), second = instantMicros(b);
  return first === null || second === null ? null : first < second ? -1 : first > second ? 1 : 0;
}
export function availabilityAt(task: Pick<TaskSummary, "status" | "opensAt" | "closesAt">, now: number | string): TaskAvailability {
  if (task.status === "closed") return "closed";
  const current = typeof now === "string" ? instantMicros(now)! : BigInt(Math.round(now * 1000));
  if (task.closesAt !== null && current >= instantMicros(task.closesAt)!) return "expired";
  if (task.opensAt !== null && current < instantMicros(task.opensAt)!) return "scheduled";
  return "active";
}
export function sameInstant(a: string | null, b: string | null): boolean {
  if (a === null || b === null) return a === b;
  return compareInstants(a, b) === 0;
}
const beijing = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" });
export function beijingInput(value: string | null): string { return value ? beijing.format(new Date(value)) : ""; }
export function formatBeijing(value: string | null): string { return value ? `${beijingInput(value)} 北京时间` : "未设置"; }
export function beijingToUtc(value: string): string | null {
  if (!value) return null;
  if (!/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(value)) throw new Error("时间格式为YYYY-MM-DD HH:mm:ss（北京时间）。");
  const parsed = new Date(`${value.replace(" ", "T")}+08:00`);
  if (!Number.isFinite(parsed.getTime()) || beijingInput(parsed.toISOString()) !== value) throw new Error("请输入有效的北京时间。");
  return parsed.toISOString();
}
export function timingFromForm(form: { opensAt: string; closesAt: string; timeLimitMinutes?: number | string }): TaskTiming {
  const opensAt = beijingToUtc(form.opensAt), closesAt = beijingToUtc(form.closesAt);
  const raw = form.timeLimitMinutes;
  if (typeof raw === "string" && raw !== "" && !/^[0-9]+$/.test(raw)) throw new Error("个人时长须为整数分钟，或留空。");
  const timeLimitMinutes = raw === undefined || raw === "" ? null : Number(raw);
  if (opensAt && closesAt && compareInstants(closesAt, opensAt)! <= 0) throw new Error("截止时间必须晚于开放时间。");
  if (timeLimitMinutes !== null && (!Number.isInteger(timeLimitMinutes) || timeLimitMinutes < 1 || timeLimitMinutes > MAX_TIME_LIMIT)) throw new Error(`个人时长须为1–${MAX_TIME_LIMIT}的整数分钟，或留空。`);
  return { opensAt, closesAt, timeLimitMinutes };
}
export function timingSummary(timing: TaskTiming): string {
  return `开放：${timing.opensAt ? formatBeijing(timing.opensAt) : "发布后立即"}；截止：${timing.closesAt ? formatBeijing(timing.closesAt) : "不限"}；个人时长：${timing.timeLimitMinutes === null ? "不限" : `${timing.timeLimitMinutes}分钟（首次开始后）`}`;
}

/** Browser time only advances a server anchor; wall-clock changes never determine availability. */
export function useTaskClock(boundaries: () => string[], calibrate: () => Promise<void>) {
  const now = ref<number | null>(null);
  let anchor = 0, monotonic = 0, previous = 0, disposed = false, calibrating = false;
  const crossed = new Set<string>();
  function sync(serverNow: string) { anchor = Date.parse(serverNow); monotonic = performance.now(); previous = anchor; now.value = anchor; }
  async function refresh() {
    if (disposed || calibrating) return;
    calibrating = true;
    try { await calibrate(); } finally { calibrating = false; }
  }
  function tick() {
    if (now.value === null) return;
    const next = anchor + Math.max(0, performance.now() - monotonic);
    const crossing = boundaries().filter(value => !crossed.has(value) && Date.parse(value) > previous && Date.parse(value) <= next);
    now.value = next; previous = next;
    if (crossing.length) { crossing.forEach(value => crossed.add(value)); void refresh(); }
  }
  const focus = () => { if (typeof document === "undefined" || document.visibilityState !== "hidden") void refresh(); };
  const visibility = () => { if (document.visibilityState === "visible") void refresh(); };
  const timer = typeof window === "undefined" ? undefined : setInterval(tick, 1000);
  if (typeof window !== "undefined") window.addEventListener("focus", focus);
  if (typeof document !== "undefined") document.addEventListener("visibilitychange", visibility);
  onScopeDispose(() => { disposed = true; if (timer !== undefined) clearInterval(timer); if (typeof window !== "undefined") window.removeEventListener("focus", focus); if (typeof document !== "undefined") document.removeEventListener("visibilitychange", visibility); });
  return { now, sync, tick, availability: (task: TaskSummary) => now.value === null ? task.availability : availabilityAt(task, now.value) };
}

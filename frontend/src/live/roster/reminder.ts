export interface RolloverReminder {
  reminderDue: boolean;
  reason: "not_done" | "already_done" | "outside_window";
  text: string | null;
  sourceYear: string;
  targetYear: string;
  deadline: string;
}

export const REMINDER_TEXT = "今年还没有升年级，建议尽快处理";
export const ROLLOVER_OPEN_QUERY = "openRollover";

const dismissedThisPage = new Set<string>();

export function shanghaiCalendar(date: Date): { year: number; month: number; day: number } {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(date);
  const value = (type: Intl.DateTimeFormatPartTypes) => Number(parts.find((part) => part.type === type)?.value);
  return { year: value("year"), month: value("month"), day: value("day") };
}

/** ISO week of the Asia/Shanghai calendar date. Week 1 contains 4 January. */
export function isoWeekId(date: Date): string {
  const { year, month, day } = shanghaiCalendar(date);
  const thursday = new Date(Date.UTC(year, month - 1, day));
  const weekday = thursday.getUTCDay() || 7;
  thursday.setUTCDate(thursday.getUTCDate() + 4 - weekday);
  const isoYear = thursday.getUTCFullYear();
  const weekOneThursday = new Date(Date.UTC(isoYear, 0, 4));
  const weekOneDay = weekOneThursday.getUTCDay() || 7;
  const weekOneMonday = new Date(weekOneThursday);
  weekOneMonday.setUTCDate(weekOneThursday.getUTCDate() - (weekOneDay - 1));
  const week = Math.floor((thursday.getTime() - weekOneMonday.getTime()) / 86400000 / 7) + 1;
  return `${isoYear}-W${String(week).padStart(2, "0")}`;
}

export function reminderStorageKey(userId: string, date: Date): string {
  return `qj.rollover-reminder:${userId}:${isoWeekId(date)}`;
}

export function isReminderSnoozed(storage: Pick<Storage, "getItem">, userId: string, date: Date): boolean {
  return storage.getItem(reminderStorageKey(userId, date)) === "1";
}

export function snoozeReminder(storage: Pick<Storage, "setItem">, userId: string, date: Date): void {
  storage.setItem(reminderStorageKey(userId, date), "1");
}

export function dismissReminderForPage(userId: string): void {
  dismissedThisPage.add(userId);
}

export function isDismissedThisPage(userId: string): boolean {
  return dismissedThisPage.has(userId);
}

export function shouldShowRolloverReminder(input: {
  isAdmin: boolean;
  reminderDue: boolean;
  snoozed: boolean;
  dismissedThisSession: boolean;
}): boolean {
  return input.isAdmin && input.reminderDue && !input.snoozed && !input.dismissedThisSession;
}

export function reminderDetail(reminder: Pick<RolloverReminder, "sourceYear" | "targetYear" | "deadline">): string {
  return `${reminder.sourceYear} → ${reminder.targetYear}，请在 ${reminder.deadline}前处理。`;
}

export function rolloverPageLocation(): { path: string; query: { openRollover: "1" } } {
  return { path: "/live/teacher/classes", query: { [ROLLOVER_OPEN_QUERY]: "1" } };
}

export function rolloverQueryRequestsOpen(value: unknown): boolean {
  return value === "1";
}

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { useLiveSession } from "../src/live/session";
import { useRosterApi } from "../src/live/roster/api";
import {
  REMINDER_TEXT,
  dismissReminderForPage,
  isDismissedThisPage,
  isReminderSnoozed,
  isoWeekId,
  reminderDetail,
  reminderStorageKey,
  rolloverPageLocation,
  rolloverQueryRequestsOpen,
  shouldShowRolloverReminder,
  snoozeReminder,
} from "../src/live/roster/reminder";

const timestamp = "2026-11-10T06:00:00.123456Z";
const auth = (isAdmin: boolean, role: "teacher" | "student" = "teacher") => ({
  authenticated: true,
  user: {
    id: isAdmin ? "admin-a" : "teacher-b",
    name: isAdmin ? "管理员" : "教师",
    loginName: isAdmin ? "admin" : "teacher",
    role,
    status: "active",
    isAdmin,
    updatedAt: timestamp,
    identityNumber: null,
    currentClass: null,
  },
  csrfToken: "t".repeat(43),
  serverTime: timestamp,
  session: {
    authenticatedAt: timestamp,
    lastSeenAt: timestamp,
    idleExpiresAt: timestamp,
    absoluteExpiresAt: timestamp,
  },
});
const response = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status });

function memoryStorage(): Storage {
  const data = new Map<string, string>();
  return {
    get length() { return data.size; },
    clear: () => data.clear(),
    getItem: (key) => data.get(key) ?? null,
    key: (index) => [...data.keys()][index] ?? null,
    removeItem: (key) => { data.delete(key); },
    setItem: (key, value) => { data.set(key, value); },
  };
}

describe("升年级提醒的显示与隐藏", () => {
  it("管理员在服务端判定到期、本周未搁置、本次页面未关闭时显示", () => {
    expect(shouldShowRolloverReminder({
      isAdmin: true,
      reminderDue: true,
      snoozed: false,
      dismissedThisSession: false,
    })).toBe(true);
    expect(REMINDER_TEXT).toBe("今年还没有升年级，建议尽快处理");
    expect(reminderDetail({
      sourceYear: "2026-2027",
      targetYear: "2027-2028",
      deadline: "9 月 30 日",
    })).toBe("2026-2027 → 2027-2028，请在 9 月 30 日前处理。");
  });

  it("服务端未到期或本次用关闭钮藏起后不再显示，关闭不写入本周搁置", () => {
    const storage = memoryStorage();
    const date = new Date("2027-07-15T02:00:00Z");
    expect(shouldShowRolloverReminder({
      isAdmin: true,
      reminderDue: false,
      snoozed: false,
      dismissedThisSession: false,
    })).toBe(false);
    dismissReminderForPage("admin-close");
    expect(isDismissedThisPage("admin-close")).toBe(true);
    expect(shouldShowRolloverReminder({
      isAdmin: true,
      reminderDue: true,
      snoozed: isReminderSnoozed(storage, "admin-close", date),
      dismissedThisSession: isDismissedThisPage("admin-close"),
    })).toBe(false);
    expect(storage.length).toBe(0);
  });
});

describe("本周不再提醒按上海时区的 ISO 周", () => {
  it("同一 ISO 周内保持搁置，下一周和另一位管理员重新出现", () => {
    const storage = memoryStorage();
    const user = "admin-week";
    const monday = new Date("2027-07-05T00:00:00+08:00");
    const sunday = new Date("2027-07-11T12:00:00+08:00");
    const nextMonday = new Date("2027-07-12T00:00:00+08:00");
    expect(isoWeekId(monday)).toBe("2027-W27");
    expect(isoWeekId(sunday)).toBe(isoWeekId(monday));
    expect(isoWeekId(nextMonday)).toBe("2027-W28");
    expect(isoWeekId(new Date("2027-07-04T23:59:00+08:00"))).toBe("2027-W26");
    snoozeReminder(storage, user, monday);
    expect(storage.getItem(reminderStorageKey(user, monday))).toBe("1");
    expect(isReminderSnoozed(storage, user, sunday)).toBe(true);
    expect(isReminderSnoozed(storage, user, nextMonday)).toBe(false);
    expect(isReminderSnoozed(storage, "admin-other", monday)).toBe(false);
    expect(shouldShowRolloverReminder({
      isAdmin: true,
      reminderDue: true,
      snoozed: isReminderSnoozed(storage, user, sunday),
      dismissedThisSession: false,
    })).toBe(false);
    expect(shouldShowRolloverReminder({
      isAdmin: true,
      reminderDue: true,
      snoozed: isReminderSnoozed(storage, user, nextMonday),
      dismissedThisSession: false,
    })).toBe(true);
  });

  it("跨过上海零点才换周，不跟 UTC 日期走", () => {
    expect(isoWeekId(new Date("2027-01-03T15:59:00Z"))).toBe("2026-W53");
    expect(isoWeekId(new Date("2027-01-03T16:00:00Z"))).toBe("2027-W01");
    const storage = memoryStorage();
    snoozeReminder(storage, "admin-year", new Date("2027-01-03T15:59:00Z"));
    expect(isReminderSnoozed(storage, "admin-year", new Date("2027-01-03T16:00:00Z"))).toBe(false);
  });
});

describe("非管理员不显示升年级提醒", () => {
  it("普通教师和学生即使服务端误报到期也不显示", () => {
    expect(shouldShowRolloverReminder({
      isAdmin: false,
      reminderDue: true,
      snoozed: false,
      dismissedThisSession: false,
    })).toBe(false);
    expect(shouldShowRolloverReminder({
      isAdmin: false,
      reminderDue: false,
      snoozed: false,
      dismissedThisSession: false,
    })).toBe(false);
  });
});

describe("去升年级", () => {
  it("进入班级页并带上打开预览的标记", () => {
    expect(rolloverPageLocation()).toEqual({
      path: "/live/teacher/classes",
      query: { openRollover: "1" },
    });
    expect(rolloverQueryRequestsOpen("1")).toBe(true);
    expect(rolloverQueryRequestsOpen(undefined)).toBe(false);
    expect(rolloverQueryRequestsOpen("0")).toBe(false);
    expect(rolloverQueryRequestsOpen(["1"])).toBe(false);
  });
});

describe("升年级提醒接口", () => {
  let fetchMock: ReturnType<typeof vi.fn>;
  beforeEach(() => {
    setActivePinia(createPinia());
    fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  it("管理员用 GET 读取提醒，不提交请求体", async () => {
    const session = useLiveSession();
    fetchMock.mockResolvedValueOnce(response(auth(true)));
    await session.refresh();
    const api = useRosterApi();
    fetchMock.mockResolvedValueOnce(response({
      reminderDue: true,
      reason: "not_done",
      text: REMINDER_TEXT,
      sourceYear: "2026-2027",
      targetYear: "2027-2028",
      deadline: "9 月 30 日",
    }));
    await expect(api.rolloverReminder()).resolves.toMatchObject({
      reminderDue: true,
      text: "今年还没有升年级，建议尽快处理",
    });
    const [url, init] = fetchMock.mock.calls[1]!;
    expect(url).toBe("/api/v1/teacher/classes/rollover/reminder");
    expect(init.method).toBe("GET");
    expect(init.body).toBeUndefined();
  });
});

<script setup lang="ts">
import { onUnmounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { useLiveSession } from "../session";
import { StaleSessionError } from "../http";
import { useRosterApi } from "./api";
import {
  REMINDER_TEXT,
  dismissReminderForPage,
  isDismissedThisPage,
  isReminderSnoozed,
  reminderDetail,
  rolloverPageLocation,
  shouldShowRolloverReminder,
  snoozeReminder,
  type RolloverReminder,
} from "./reminder";

const session = useLiveSession();
const api = useRosterApi();
const router = useRouter();
const open = ref(false);
const reminder = ref<RolloverReminder | null>(null);
let ticket = 0;

watch(() => session.user?.id, async (userId) => {
  open.value = false;
  reminder.value = null;
  const current = ++ticket;
  if (!userId || session.user?.isAdmin !== true) return;
  try {
    const body = await api.rolloverReminder();
    if (current !== ticket || session.user?.id !== userId || session.user.isAdmin !== true) return;
    reminder.value = body;
    open.value = shouldShowRolloverReminder({
      isAdmin: true,
      reminderDue: body.reminderDue,
      snoozed: isReminderSnoozed(localStorage, userId, new Date()),
      dismissedThisSession: isDismissedThisPage(userId),
    });
  } catch (failure) {
    if (current === ticket && !(failure instanceof StaleSessionError)) open.value = false;
  }
}, { immediate: true });
onUnmounted(() => { ticket++; });

function hide() {
  const userId = session.user?.id;
  if (userId) dismissReminderForPage(userId);
  open.value = false;
}
function snooze() {
  const userId = session.user?.id;
  if (userId) snoozeReminder(localStorage, userId, new Date());
  hide();
}
function go() {
  hide();
  void router.push(rolloverPageLocation());
}
</script>

<template>
  <el-dialog
    :model-value="open"
    title="升年级提醒"
    width="440px"
    :close-on-click-modal="false"
    data-testid="rollover-reminder"
    @update:model-value="(value: boolean) => { if (!value) hide(); }"
  >
    <p class="reminder-text" data-testid="rollover-reminder-text">{{ reminder?.text || REMINDER_TEXT }}</p>
    <p v-if="reminder" class="reminder-detail">{{ reminderDetail(reminder) }}</p>
    <template #footer>
      <el-button data-testid="rollover-reminder-snooze" @click="snooze">本周不再提醒</el-button>
      <el-button type="primary" data-testid="rollover-reminder-go" @click="go">去升年级</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.reminder-text { margin: 0; font-size: 16px; line-height: 1.6; color: #28484c; }
.reminder-detail { margin: 12px 0 0; color: #72868c; line-height: 1.7; }
</style>

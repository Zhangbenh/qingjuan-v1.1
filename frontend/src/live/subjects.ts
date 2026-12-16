import { ref } from "vue";

/** New records start here. The selectable list itself comes from GET /teacher/subjects. */
export const DEFAULT_SUBJECT = "科学";
export const subjects = ref<string[]>([]);
export const subjectsLoading = ref(false);
export const subjectsError = ref("");

export function subjectWriteError(value: string, allowed: readonly string[] = subjects.value): string {
  const subject = value.trim();
  if (!subject || Array.from(subject).length > 64) return "请选择学科。";
  if (allowed.length > 0 && !allowed.includes(subject)) return "学科须从规定列表中选择。";
  return "";
}

/** Entry keeps an unknown stored value visible but not selectable. Filters keep it selectable. */
export function subjectOptions(list: readonly string[], current: string, mode: "entry" | "filter") {
  const value = current.trim();
  const options = list.map((subject) => ({ value: subject, label: subject, disabled: false }));
  if (value && !list.includes(value)) options.unshift({ value, label: value, disabled: mode === "entry" });
  return options;
}

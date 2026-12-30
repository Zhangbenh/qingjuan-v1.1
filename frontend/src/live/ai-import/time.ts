import { beijingInput } from "../tasks/timing";

/** 与任务列表相同：先换成北京时间，再显示到分钟。 */
export function formatAiImportTime(value: string | null): string {
  return value ? beijingInput(value).slice(0, 16) : "—";
}

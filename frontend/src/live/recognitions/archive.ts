import { LiveApiError } from "../http";

// 2026-11-17 已归档。恢复需同时恢复后端能力、前端路由及验收。
export const RECOGNITION_ARCHIVED = true;

export function assertRecognitionAvailable(): void {
  if (RECOGNITION_ARCHIVED) {
    throw new LiveApiError(503, "RECOGNITION_ARCHIVED", "图片识题已归档，请使用题库批量导入或手工录题。");
  }
}

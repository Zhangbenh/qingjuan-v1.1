export const MAX_IMPORT_BYTES = 50 * 1024 * 1024;
export type ImportState = "empty" | "selected" | "submitting" | "success" | "failed" | "unknown";

export function validateImportFile(file: File): string {
  if (!/\.zip$/i.test(file.name)) return "请选择标准ZIP导入包，不支持直接导入Word、Excel或JSON。";
  if (!file.size) return "导入包为空，请重新选择。";
  if (file.size > MAX_IMPORT_BYTES) return "ZIP导入包不能超过50MiB。";
  return "";
}

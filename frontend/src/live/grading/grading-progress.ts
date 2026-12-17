export function queueProgress(index: number, total: number): string {
  if (total <= 0) return "";
  if (index < 0 || index >= total) return `当前队列外 · 共 ${total} 份`;
  return `第 ${index + 1}/${total} 份`;
}

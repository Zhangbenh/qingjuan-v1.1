/** Phone grading gestures. Vertical scrolling and image zoom stay with the browser. */

export interface SwipeSample {
  x: number;
  y: number;
  t: number;
}

export function swipeDirection(start: SwipeSample, end: SwipeSample, minDistance = 56): "next" | "previous" | null {
  const dx = end.x - start.x;
  const dy = end.y - start.y;
  const dt = end.t - start.t;
  if (dt < 0 || dt > 700) return null;
  if (Math.abs(dx) < minDistance) return null;
  if (Math.abs(dx) < Math.abs(dy) * 1.25) return null;
  return dx < 0 ? "next" : "previous";
}

const ignoredSelector = "button, a, input, textarea, select, label, img, .el-select, .el-input, .el-button, [role='button']";

export function swipeTargetIgnored(target: EventTarget | null): boolean {
  if (typeof Element === "undefined" || !(target instanceof Element)) return false;
  return Boolean(target.closest(ignoredSelector));
}

export function adjacentIndex(length: number, index: number, direction: "next" | "previous"): number | null {
  if (length <= 0 || index < 0 || index >= length) return null;
  const next = direction === "next" ? index + 1 : index - 1;
  if (next < 0 || next >= length) return null;
  return next;
}

import type { DraftBlock, IncompleteQuestion } from "../questions/types";
export interface CropPoint { x: number; y: number }
export interface CropRect { x: number; y: number; width: number; height: number }
export interface CropReplacement { key: string; label: string }
export interface RecognitionCrop { file: File; target: string; replacement: string }

// Pointer coordinates are relative to the displayed image, not the surrounding dialog.
export function imagePoint(clientX: number, clientY: number, bounds: Pick<DOMRect, "left" | "top" | "width" | "height">, width: number, height: number): CropPoint {
  if (![clientX, clientY, bounds.left, bounds.top, bounds.width, bounds.height, width, height].every(Number.isFinite) || bounds.width <= 0 || bounds.height <= 0 || width <= 0 || height <= 0) throw new Error("原图尺寸尚未就绪，请重新读取图片。");
  return { x: Math.max(0, Math.min(width, (clientX - bounds.left) * width / bounds.width)), y: Math.max(0, Math.min(height, (clientY - bounds.top) * height / bounds.height)) };
}
export function cropRect(start: CropPoint, end: CropPoint, width: number, height: number): CropRect | null {
  if (![start.x, start.y, end.x, end.y, width, height].every(Number.isFinite) || width <= 0 || height <= 0) return null;
  const left = Math.floor(Math.max(0, Math.min(width, start.x, end.x))), top = Math.floor(Math.max(0, Math.min(height, start.y, end.y)));
  const right = Math.ceil(Math.max(0, Math.min(width, Math.max(start.x, end.x)))), bottom = Math.ceil(Math.max(0, Math.min(height, Math.max(start.y, end.y))));
  return right - left >= 2 && bottom - top >= 2 ? { x: left, y: top, width: right - left, height: bottom - top } : null;
}
export function neutralCropName(target: string): string { return target.startsWith("option:") ? `选项${target.slice(7)}配图` : "题干配图"; }

export function cropTargets(draft: IncompleteQuestion) { return [{ key: "stem", label: "题干" }, ...draft.content.options.map((option) => ({ key: `option:${option.id}`, label: `选项 ${option.id}` }))]; }
function blockGroups(draft: IncompleteQuestion) { return [{ key: "stem", label: "题干", blocks: draft.content.stem }, ...draft.content.options.map((option) => ({ key: `option:${option.id}`, label: `选项 ${option.id}`, blocks: option.content }))]; }
export function cropReplacements(draft: IncompleteQuestion): CropReplacement[] { return blockGroups(draft).flatMap((group) => group.blocks.flatMap((block, index) => block.type === "image" ? [{ key: JSON.stringify([group.key, index]), label: `${group.label} · 图片块 ${index + 1}` }] : [])); }
export function placeCropBlock(draft: IncompleteQuestion, target: string, replacement: string, image: DraftBlock): string {
  const groups = blockGroups(draft), destination = groups.find((group) => group.key === target);
  if (!destination || image.type !== "image") return "裁图放入位置已变化，请重新选择。";
  let previous: { blocks: DraftBlock[]; index: number; block: DraftBlock } | undefined;
  if (replacement) {
    try { const locator = JSON.parse(replacement); if (!Array.isArray(locator) || locator.length !== 2 || typeof locator[0] !== "string" || !Number.isInteger(locator[1])) throw new Error(); const group = groups.find((item) => item.key === locator[0]), block = group?.blocks[locator[1]]; if (!group || block?.type !== "image") throw new Error(); previous = { blocks: group.blocks, index: locator[1], block }; }
    catch { return "待替换图片已变化，请重新选择，当前输入保持不变。"; }
  }
  if (destination.blocks.length - (previous?.blocks === destination.blocks ? 1 : 0) >= 200) return "目标位置最多200个内容块。";
  const key = (block: DraftBlock) => block.type === "image" ? block.mediaId || ("assetKey" in block ? block.assetKey : "") : "";
  const unique = new Set(groups.flatMap((group) => group.blocks.filter((block, index) => !(previous?.blocks === group.blocks && previous.index === index))).filter((block) => block.type === "image").map(key).filter(Boolean));
  unique.add(key(image));
  if (unique.size > 4) return "每题最多四张不同图片，请选择替换错误图片或先移除不需要的图片。";
  if (previous?.blocks === destination.blocks) destination.blocks.splice(previous.index, 1, image);
  else { if (previous) previous.blocks.splice(previous.index, 1); destination.blocks.push(image); }
  return "";
}

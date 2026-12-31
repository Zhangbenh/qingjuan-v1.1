/** 批次详情抽屉：常用宽度取 78% 与 1100px 中的较小值，并且不超过视口。 */
export const BATCH_DRAWER_SIZE = "min(78%, 1100px, 100%)";

/** 摘要列数跟着视口走。窄屏少列，避免右侧字段被裁掉。 */
export function batchSummaryColumns(viewportWidth: number): number {
  if (viewportWidth < 768) return 1;
  if (viewportWidth < 1280) return 2;
  return 3;
}

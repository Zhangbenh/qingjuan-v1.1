export type MasteryBand = "weak" | "consolidate" | "untested" | "strong";
export type MasteryScope = "grade" | "class";

export interface MasteryPointRate {
  pointId: string;
  usableCount: number;
  scoreRate: number | null;
  testedQuestionCount: number;
  answerCount: number;
  band: MasteryBand;
}

export interface BucketPoint {
  pointId: string;
  cap: number;
  weight: number;
  floor?: number;
}

const BAND_LABEL: Record<MasteryBand, string> = {
  weak: "薄弱",
  consolidate: "巩固",
  untested: "还没考过",
  strong: "掌握较好",
};

export function masteryBandLabel(band: MasteryBand) {
  return BAND_LABEL[band];
}

export function classifyMastery(scoreRate: number | null, testedQuestionCount: number): MasteryBand {
  if (testedQuestionCount <= 0 || scoreRate == null) return "untested";
  if (testedQuestionCount === 1 || scoreRate < 80) return "weak";
  if (scoreRate <= 90) return "consolidate";
  return "strong";
}

export function masteryScopePoints(pointIds: readonly string[], bands: Readonly<Record<string, MasteryBand>>, usable: Readonly<Record<string, number>>) {
  return pointIds.filter((pointId) => bands[pointId] !== "strong" && (usable[pointId] ?? 0) > 0);
}

export function suggestedPointCount(band: MasteryBand, usableCount: number) {
  if (usableCount <= 0 || band === "strong") return 0;
  if (band === "weak") return Math.min(2, usableCount);
  return Math.min(1, usableCount);
}

export function masteryWeight(band: MasteryBand, scoreRate: number | null) {
  if (band === "untested") return 1;
  if (band === "strong") return 1;
  return Math.max(1, 100 - (scoreRate ?? 0));
}

export function formatMasteryRate(point: Pick<MasteryPointRate, "scoreRate" | "testedQuestionCount" | "band">) {
  if (point.band === "untested" || point.scoreRate == null) return "未考过";
  const rate = Number.isInteger(point.scoreRate) ? String(point.scoreRate) : point.scoreRate.toFixed(2).replace(/0+$/, "").replace(/\.$/, "");
  return point.testedQuestionCount === 1 ? `得分率 ${rate}% · 1题` : `得分率 ${rate}%`;
}

export function distributeBucket(points: readonly BucketPoint[], total: number) {
  const counts: Record<string, number> = {};
  const caps: Record<string, number> = {};
  const floors: Record<string, number> = {};
  for (const point of points) {
    const cap = Math.max(0, Math.floor(point.cap));
    const floor = Math.min(cap, Math.max(0, Math.floor(point.floor ?? 0)));
    caps[point.pointId] = cap;
    floors[point.pointId] = floor;
    counts[point.pointId] = floor;
  }
  const requested = Math.max(0, Math.floor(total));
  const floorSum = Object.values(floors).reduce((sum, value) => sum + value, 0);
  let remaining = Math.max(0, requested - floorSum);
  const order = [...points].sort((left, right) => right.weight - left.weight || left.pointId.localeCompare(right.pointId));
  while (remaining > 0) {
    const open = order.filter((point) => counts[point.pointId]! < caps[point.pointId]! && point.weight > 0);
    if (!open.length) break;
    const weightSum = open.reduce((sum, point) => sum + point.weight, 0);
    const raw = open.map((point) => {
      const share = remaining * point.weight / weightSum;
      const room = caps[point.pointId]! - counts[point.pointId]!;
      const whole = Math.min(room, Math.floor(share));
      return { point, share, whole, room };
    });
    let placed = 0;
    for (const item of raw) {
      if (item.whole <= 0) continue;
      counts[item.point.pointId]! += item.whole;
      placed += item.whole;
    }
    remaining -= placed;
    if (remaining <= 0) break;
    const ranked = raw
      .filter((item) => counts[item.point.pointId]! < caps[item.point.pointId]!)
      .sort((left, right) => (right.share - right.whole) - (left.share - left.whole) || right.point.weight - left.point.weight || left.point.pointId.localeCompare(right.point.pointId));
    let progressed = false;
    for (const item of ranked) {
      if (remaining <= 0) break;
      if (counts[item.point.pointId]! >= caps[item.point.pointId]!) continue;
      counts[item.point.pointId]! += 1;
      remaining -= 1;
      progressed = true;
    }
    if (!progressed) break;
  }
  const assigned = Object.values(counts).reduce((sum, value) => sum + value, 0);
  return { counts, assigned, shortage: Math.max(0, requested - assigned) };
}

export function scaleBuckets(parts: { weak: number; consolidate: number; untested: number }, total: number) {
  const keys = ["weak", "consolidate", "untested"] as const;
  const current = keys.map((key) => Math.max(0, Math.floor(parts[key])));
  const sum = current.reduce((value, item) => value + item, 0);
  const target = Math.max(0, Math.floor(total));
  if (target === 0) return { weak: 0, consolidate: 0, untested: 0 };
  if (sum <= 0) {
    const base = Math.floor(target / 3);
    const extra = target - base * 3;
    return { weak: base + (extra > 0 ? 1 : 0), consolidate: base + (extra > 1 ? 1 : 0), untested: base };
  }
  const raw = current.map((value) => target * value / sum);
  const next = raw.map((value) => Math.floor(value));
  let leftover = target - next.reduce((value, item) => value + item, 0);
  const order = raw
    .map((value, index) => ({ index, frac: value - Math.floor(value), size: current[index]! }))
    .sort((left, right) => right.frac - left.frac || right.size - left.size || left.index - right.index);
  for (const item of order) {
    if (leftover <= 0) break;
    next[item.index]! += 1;
    leftover -= 1;
  }
  return { weak: next[0]!, consolidate: next[1]!, untested: next[2]! };
}

export function shortageNotice(band: MasteryBand, requested: number, available: number) {
  const missing = requested - available;
  if (missing <= 0) return "";
  return `${masteryBandLabel(band)}部分还缺${missing}题，这些知识点一共只有${available}道可用题，没有从其他部分补题。`;
}

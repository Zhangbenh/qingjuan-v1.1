export const scoreBands = [
  { minimum: 85, tone: "strong", label: "85%–100%" },
  { minimum: 70, tone: "steady", label: "70%–<85%" },
  { minimum: 60, tone: "fair", label: "60%–<70%" },
  { minimum: 0, tone: "low", label: "低于 60%" },
] as const;

export function scoreTone(rate: number | null) {
  return rate === null ? "empty" : scoreBands.find(band => rate >= band.minimum)?.tone;
}

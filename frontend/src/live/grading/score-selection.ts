/** Score controls work in hundredths so selecting 0.29 never rounds through a float step. */
export const MAX_SCORE_CENTS = 99_999_999;
export const SCORE_DIGITS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9] as const;

export function scoreCents(value: string | number): number | null {
  const text = String(value);
  if (!/^\d+(?:\.\d{1,2})?$/.test(text)) return null;
  const [whole = "", fraction = ""] = text.split(".");
  const result = Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
  return Number.isSafeInteger(result) && result <= MAX_SCORE_CENTS ? result : null;
}

export function scoreText(cents: number): string {
  if (!Number.isSafeInteger(cents) || cents < 0 || cents > MAX_SCORE_CENTS)
    throw new Error("分值必须是有效的百分之一分。");
  const whole = Math.floor(cents / 100), fraction = cents % 100;
  return fraction === 0 ? String(whole) : `${whole}.${String(fraction).padStart(2, "0").replace(/0$/, "")}`;
}

function maximum(fullScore: number): number {
  const result = scoreCents(fullScore);
  if (result === null) throw new Error("本题满分不符合评分范围。");
  return result;
}

export interface ScoreChoice { value: string; label: string; isFull: boolean }

export function quickScoreChoices(fullScore: number, half = false, current = ""): ScoreChoice[] {
  const full = maximum(fullScore), values = new Set<number>([0, full]);
  // Larger scores use bounded controls and the exact selector, never thousands of buttons.
  if (full <= 1_000) for (let cents = 0; cents <= full; cents += half ? 50 : 100) values.add(cents);
  const selected = scoreCents(current);
  if (selected !== null && selected <= full) values.add(selected);
  return [...values].sort((a, b) => a - b).map(cents => ({
    value: scoreText(cents),
    label: cents === full && full !== 0 ? `满分${scoreText(cents)}分` : `${scoreText(cents)}分`,
    isFull: cents === full,
  }));
}

export function precisionDigitLabels(fullScore: number): string[] {
  const full = maximum(fullScore), width = String(Math.floor(full / 100)).length;
  const integers = ["整数十万位", "整数万位", "整数千位", "整数百位", "整数十位", "整数个位"];
  return [...integers.slice(-width), "十分位", "百分位"];
}

export function precisionDigits(fullScore: number, current = ""): number[] {
  const full = maximum(fullScore), selected = scoreCents(current);
  const safeCurrent = selected !== null && selected <= full ? selected : 0;
  return String(safeCurrent).padStart(precisionDigitLabels(fullScore).length, "0").split("").map(Number);
}

export function precisionScore(digits: readonly number[]): string {
  if (digits.length < 3 || digits.length > 8 || digits.some(digit => !Number.isInteger(digit) || digit < 0 || digit > 9))
    throw new Error("请完整选择每一位分数。");
  return scoreText(Number(digits.join("")));
}

export function precisionAllowed(fullScore: number, digits: readonly number[]): boolean {
  try {
    return digits.length === precisionDigitLabels(fullScore).length && scoreCents(precisionScore(digits))! <= maximum(fullScore);
  } catch {
    return false;
  }
}

/** Only a known import job can receive this bounded review-position context. */
const reviewViews = new Set(["all", "draft", "attention", "failed", "confirmed"]);
export function importReviewQuery(query: Record<string, unknown>): Record<string, string> {
  const result: Record<string, string> = {};
  if (typeof query.reviewView === "string" && reviewViews.has(query.reviewView)) result.reviewView = query.reviewView;
  for (const [key, limit] of [["reviewSearch", 200], ["reviewItem", 100]] as const) {
    const value = query[key];
    if (typeof value === "string" && value.length > 0 && value.length <= limit && !/[\u0000-\u001f]/.test(value)) result[key] = value;
  }
  return result;
}
export function importReviewLocation(jobId: string, query: Record<string, unknown>) {
  return { path: `/live/teacher/questions/imports/${encodeURIComponent(jobId)}`, query: importReviewQuery(query) };
}

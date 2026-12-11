export interface RestoreProgress {
  scoresReady: boolean;
  scoresLoading: boolean;
  scoresHasMore: boolean;
  scoreBlocked: boolean;
  scorePagesLoaded: number;
  scoreHasFocus: boolean;
  detailsReady: boolean;
  detailsLoading: boolean;
  detailsHasMore: boolean;
  detailBlocked: boolean;
  detailPagesLoaded: number;
  detailHasFocus: boolean;
  targetScorePages: number;
  targetDetailPages: number;
}
const cap = 40;
export function nextRestoreAction(state: RestoreProgress): "wait" | "load-scores" | "load-details" | "apply" {
  if (!state.scoresReady || state.scoresLoading) return "wait";
  const scoreRoom = state.scoresHasMore && !state.scoreBlocked && state.scorePagesLoaded < cap;
  if (scoreRoom && (!state.scoreHasFocus || state.scorePagesLoaded < state.targetScorePages)) return "load-scores";
  if (!state.detailsReady || state.detailsLoading) return "wait";
  const detailRoom = state.detailsHasMore && !state.detailBlocked && state.detailPagesLoaded < cap;
  if (detailRoom && (!state.detailHasFocus || state.detailPagesLoaded < state.targetDetailPages)) return "load-details";
  return "apply";
}

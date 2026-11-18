import type { IncompleteQuestion } from "../questions/types";
import type { ImportMatchingContext } from "./types";
/** Knowledge selection is separate from the question evidence used for a recommendation. */
export function matchingContentSignature(question: IncompleteQuestion, scoreText: string): string {
  const { knowledgePointIds: _ids, knowledgeGroups: _groups, knowledgeTags: _tags, ...content } = question.content;
  return JSON.stringify([content, scoreText]);
}
export function matchingIsStale(context: ImportMatchingContext, updatedAt: string, savedSignature: string, currentSignature: string): boolean {
  return context.stale || !context.basedOnUpdatedAt || context.basedOnUpdatedAt !== updatedAt || savedSignature !== currentSignature;
}

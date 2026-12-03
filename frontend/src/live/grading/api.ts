import { useLiveSession } from "../session";
import type { GradeInput, GradeResult, GradingQueue, QueueFilters, Submission, TeacherAnswer } from "./types";
export function useGradingApi() {
  const session = useLiveSession(), base = (task: string) => `/teacher/tasks/${encodeURIComponent(task)}`, answer = (task: string,id: string) => `${base(task)}/answers/${encodeURIComponent(id)}`;
  return {
    queue(task: string,filters: QueueFilters,signal?: AbortSignal) {
      const values = { mode: filters.mode, reviewStatus: filters.reviewStatus, pageSize: filters.pageSize, classId: filters.classId, ...(filters.mode === "question" ? { paperItemId: filters.paperItemId } : {}), ...(filters.after ? { after: filters.after } : filters.cursor ? { cursor: filters.cursor } : {}) };
      const query = new URLSearchParams();Object.entries(values).forEach(([key,value])=>{if(value!==undefined&&value!=="")query.set(key,String(value));});
      return session.authorizedRequest<GradingQueue>(`${base(task)}/grading-queue?${query}`,{signal});
    },
    submission: (task:string,id:string,signal?:AbortSignal)=>session.authorizedRequest<Submission>(`${base(task)}/submissions/${encodeURIComponent(id)}`,{signal}),
    answer: (task: string, id: string, signal?: AbortSignal, includeExplanation = false) =>
      session.authorizedRequest<TeacherAnswer & { explanation?: string }>(
        answer(task, id) + (includeExplanation ? "?includeExplanation=true" : ""),
        { signal },
      ),
    draft: (task:string,id:string,body:GradeInput)=>session.authorizedRequest<GradeResult>(`${answer(task,id)}/grading-draft`,{method:"PUT",body}),
    discard: (task:string,id:string,version:number)=>session.authorizedRequest<GradeResult>(`${answer(task,id)}/grading-draft?${new URLSearchParams({expectedVersion:String(version)})}`,{method:"DELETE"}),
    confirm: (task:string,id:string,body:GradeInput)=>session.authorizedRequest<GradeResult>(`${answer(task,id)}/grade`,{method:"PUT",body}),
  };
}

import type {
  Question,
  Paper,
  Classroom,
  Student,
  Task,
  Attempt,
  Grade,
  GradeDraft,
  Answer,
  CollectionRow,
  Analysis,
  GradeEntry,
  StudentTask,
} from "../domain/types";
export interface FrontendApi {
  listQuestions(): Promise<Question[]>;
  saveQuestion(q: Question): Promise<Question>;
  deleteQuestion(id: string): Promise<void>;
  listPapers(): Promise<Paper[]>;
  getPaper(id: string): Promise<Paper>;
  savePaper(paper: Paper): Promise<Paper>;
  deletePaper(id: string): Promise<void>;
  listClasses(): Promise<Classroom[]>;
  saveClass(c: Classroom): Promise<Classroom>;
  listStudents(): Promise<Student[]>;
  saveStudent(s: Student): Promise<Student>;
  deleteStudent(id: string): Promise<void>;
  listTasks(): Promise<Task[]>;
  getTask(id: string): Promise<Task>;
  publishTask(input: {
    title: string;
    instructions: string;
    paperId: string;
    classIds: string[];
  }): Promise<Task>;
  closeTask(id: string): Promise<void>;
  getCollection(taskId: string, classId?: string): Promise<CollectionRow[]>;
  getAnalysis(taskId: string, classId?: string): Promise<Analysis>;
  getStudentProfile(studentId: string): Promise<Student>;
  listStudentTasks(studentId: string): Promise<StudentTask[]>;
  getStudentTask(taskId: string, studentId: string): Promise<StudentTask>;
  startAttempt(taskId: string, studentId: string): Promise<Attempt>;
  saveAnswers(
    taskId: string,
    studentId: string,
    answers: Record<string, Answer>,
  ): Promise<Attempt>;
  submitAttempt(taskId: string, studentId: string): Promise<Attempt>;
  getGradeEntries(taskId: string, classId?: string): Promise<GradeEntry[]>;
  saveGrade(input: {
    attemptId: string;
    questionId: string;
    score: number;
    comment: string;
  }): Promise<Grade>;
  saveGradeDraft(input: {
    attemptId: string;
    questionId: string;
    score: number | null;
    comment: string;
  }): Promise<GradeDraft>;
  discardGradeDraft(attemptId: string, questionId: string): Promise<void>;
  saveMedia(file: Blob): Promise<string>;
  getMedia(id: string): Promise<Blob | undefined>;
  reset(): Promise<void>;
}

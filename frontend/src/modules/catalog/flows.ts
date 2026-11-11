import { reactive } from "vue";
import { api, subscribeChanges } from "../../data/api";
import {
  uid,
  type Question,
  type Paper,
  type Classroom,
  type Student,
} from "../../domain/types";

const copy = <T>(value: T): T => JSON.parse(JSON.stringify(value));
const message = (error: unknown) =>
  error instanceof Error ? error.message : "操作未完成，请重试";

export function newQuestion(): Question {
  return {
    id: uid("question"),
    type: "single",
    stem: "",
    options: [
      { id: "A", text: "" },
      { id: "B", text: "" },
      { id: "C", text: "" },
      { id: "D", text: "" },
    ],
    blanks: 1,
    reference: "A",
    rubric: "",
    tags: [],
    mediaIds: [],
    defaultScore: 5,
  };
}
export function newPaper(): Paper {
  return {
    id: uid("paper"),
    title: "",
    description: "",
    items: [],
    updatedAt: new Date().toISOString(),
  };
}

export function validateQuestion(question: Question) {
  if (!question.stem.trim()) throw new Error("请填写题干");
  if (!Number.isFinite(question.defaultScore) || question.defaultScore <= 0)
    throw new Error("默认分值必须大于 0");
  if (question.mediaIds.length > 4) throw new Error("每道题最多添加四张图片");
  if (question.type === "single" || question.type === "multiple") {
    if (
      question.options.length < 2 ||
      question.options.some((option) => !option.text.trim())
    )
      throw new Error("请至少填写两个完整选项");
    const refs = Array.isArray(question.reference)
      ? question.reference
      : [question.reference];
    if (
      !refs.length ||
      refs.some((ref) => !question.options.some((option) => option.id === ref))
    )
      throw new Error("请选择有效的参考答案");
  }
  if (question.type === "blank") {
    if (
      question.blanks < 1 ||
      !Array.isArray(question.reference) ||
      question.reference.length !== question.blanks ||
      question.reference.some((answer) => !answer.trim())
    )
      throw new Error("请填写每个空位的参考答案");
  }
  if (
    question.type === "essay" &&
    (Array.isArray(question.reference) || !question.reference.trim())
  )
    throw new Error("请填写简答题参考答案");
}

export function useQuestions() {
  const state = reactive({
    items: [] as Question[],
    loading: false,
    saving: false,
    error: "",
  });
  const uploadedFiles = new WeakMap<File, string>();
  let request = 0;
  async function load() {
    const ticket = ++request;
    state.loading = true;
    state.error = "";
    try {
      const result = await api.listQuestions();
      if (ticket === request) state.items = result;
    } catch (error) {
      if (ticket === request) state.error = message(error);
    } finally {
      if (ticket === request) state.loading = false;
    }
  }
  async function save(question: Question, files: File[] = []) {
    if (state.saving) return false;
    state.saving = true;
    state.error = "";
    try {
      const record = copy(question);
      validateQuestion(record);
      if (record.mediaIds.length + files.length > 4)
        throw new Error("每道题最多添加四张图片");
      for (const file of files) {
        if (!["image/png", "image/jpeg", "image/webp"].includes(file.type))
          throw new Error("只支持 PNG、JPEG、WebP 图片");
        if (file.size > 5 * 1024 * 1024)
          throw new Error("单张图片不能超过 5MB");
      }
      for (const file of files) {
        let id = uploadedFiles.get(file);
        if (!id) {
          id = await api.saveMedia(file);
          uploadedFiles.set(file, id);
        }
        record.mediaIds.push(id);
      }
      const result = await api.saveQuestion(record);
      question.mediaIds = [...result.mediaIds];
      await load();
      return true;
    } catch (error) {
      state.error = message(error);
      return false;
    } finally {
      state.saving = false;
    }
  }
  async function remove(id: string) {
    if (state.saving) return false;
    state.saving = true;
    state.error = "";
    try {
      await api.deleteQuestion(id);
      await load();
      return true;
    } catch (error) {
      state.error = message(error);
      return false;
    } finally {
      state.saving = false;
    }
  }
  return Object.assign(state, { load, save, remove });
}

export function usePapers() {
  const state = reactive({
    items: [] as Paper[],
    questions: [] as Question[],
    loading: false,
    saving: false,
    error: "",
  });
  let request = 0;
  async function load() {
    const ticket = ++request;
    state.loading = true;
    state.error = "";
    try {
      const [papers, questions] = await Promise.all([
        api.listPapers(),
        api.listQuestions(),
      ]);
      if (ticket === request) {
        state.items = papers;
        state.questions = questions;
      }
    } catch (error) {
      if (ticket === request) state.error = message(error);
    } finally {
      if (ticket === request) state.loading = false;
    }
  }
  async function save(paper: Paper) {
    if (state.saving) return false;
    state.saving = true;
    state.error = "";
    try {
      if (!paper.title.trim()) throw new Error("请填写试卷名称");
      if (!paper.items.length) throw new Error("请至少加入一道题目");
      if (paper.items.some((q) => !Number.isFinite(q.score) || q.score <= 0))
        throw new Error("每道题的分值必须大于 0");
      for (const question of paper.items)
        validateQuestion({ ...question, defaultScore: question.score });
      await api.savePaper({
        ...copy(paper),
        updatedAt: new Date().toISOString(),
      });
      await load();
      return true;
    } catch (error) {
      state.error = message(error);
      return false;
    } finally {
      state.saving = false;
    }
  }
  async function remove(id: string) {
    if (state.saving) return false;
    state.saving = true;
    state.error = "";
    try {
      await api.deletePaper(id);
      await load();
      return true;
    } catch (error) {
      state.error = message(error);
      return false;
    } finally {
      state.saving = false;
    }
  }
  function addQuestion(paper: Paper, question: Question) {
    paper.items.push({
      ...copy(question),
      id: uid("item"),
      sourceId: question.id,
      score: question.defaultScore,
    });
  }
  return Object.assign(state, { load, save, remove, addQuestion });
}

export function useClasses() {
  const state = reactive({
    classes: [] as Classroom[],
    students: [] as Student[],
    loading: false,
    saving: false,
    error: "",
  });
  let request = 0;
  async function load() {
    const ticket = ++request;
    state.loading = true;
    state.error = "";
    try {
      const [classes, students] = await Promise.all([
        api.listClasses(),
        api.listStudents(),
      ]);
      if (ticket === request) {
        state.classes = classes;
        state.students = students;
      }
    } catch (error) {
      if (ticket === request) state.error = message(error);
    } finally {
      if (ticket === request) state.loading = false;
    }
  }
  async function saveClass(record: Classroom) {
    if (state.saving) return false;
    state.saving = true;
    state.error = "";
    try {
      if (!record.name.trim()) throw new Error("请填写班级名称");
      await api.saveClass(copy(record));
      await load();
      return true;
    } catch (error) {
      state.error = message(error);
      return false;
    } finally {
      state.saving = false;
    }
  }
  async function saveStudent(record: Student) {
    if (state.saving) return false;
    state.saving = true;
    state.error = "";
    try {
      if (!record.name.trim() || !record.number.trim() || !record.classId)
        throw new Error("请填写姓名、学号并选择班级");
      await api.saveStudent(copy(record));
      await load();
      return true;
    } catch (error) {
      state.error = message(error);
      return false;
    } finally {
      state.saving = false;
    }
  }
  async function removeStudent(id: string) {
    if (state.saving) return false;
    state.saving = true;
    state.error = "";
    try {
      await api.deleteStudent(id);
      await load();
      return true;
    } catch (error) {
      state.error = message(error);
      return false;
    } finally {
      state.saving = false;
    }
  }
  return Object.assign(state, { load, saveClass, saveStudent, removeStudent });
}

export function usePublish() {
  const state = reactive({
    papers: [] as Paper[],
    classes: [] as Classroom[],
    students: [] as Student[],
    loading: false,
    saving: false,
    error: "",
  });
  async function load() {
    state.loading = true;
    state.error = "";
    try {
      const [papers, classes, students] = await Promise.all([
        api.listPapers(),
        api.listClasses(),
        api.listStudents(),
      ]);
      state.papers = papers;
      state.classes = classes;
      state.students = students;
    } catch (error) {
      state.error = message(error);
    } finally {
      state.loading = false;
    }
  }
  async function publish(input: {
    title: string;
    instructions: string;
    paperId: string;
    classIds: string[];
  }) {
    if (state.saving) return;
    state.saving = true;
    state.error = "";
    try {
      if (!input.title.trim()) throw new Error("请填写任务名称");
      if (!input.paperId) throw new Error("请选择试卷");
      if (!input.classIds.length) throw new Error("请至少选择一个班级");
      if (!state.students.some((s) => input.classIds.includes(s.classId)))
        throw new Error("所选班级暂无学生，请先维护名单");
      return await api.publishTask(copy(input));
    } catch (error) {
      state.error = message(error);
    } finally {
      state.saving = false;
    }
  }
  return Object.assign(state, { load, publish });
}

export { subscribeChanges };

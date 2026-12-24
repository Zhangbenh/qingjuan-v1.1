import { computed, nextTick, onBeforeUnmount, ref, shallowReactive, shallowRef, watch } from "vue";
import { liveErrorMessage, StaleSessionError } from "../http";
import { useKnowledgeApi } from "../knowledge/api";
import { compareKnowledgeIds, knowledgePath } from "../knowledge/ordering";
import { nodeContext, validKnowledgeId, type KnowledgeNode } from "../knowledge/types";
import { useLiveSession } from "../session";
import { useQuestionApi } from "./api";
import type { QuestionFilters, QuestionPage, QuestionSummary, QuestionType } from "./types";

type SearchScope = "book" | "directory" | "all";
interface Position { bookId: string; nodeId: string; questionId?: string; offset: number }
interface Section { node: KnowledgeNode; lessonId?: string }
interface Lesson { rows: Map<string, QuestionSummary[]>; error: string }
const bookStart = (bookId: string): Position => ({ bookId, nodeId: bookId, offset: 0 });
const sectionSelector = "[data-section-id]";
const pageSize = 20;
const gradeNames = ["", "一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二"];
function gradeLabel(grade: number) {
  return `${gradeNames[grade] ?? grade}年级`;
}

export function useQuestionBankBrowser(paperSubject?: string, assembly?: { gradeLevel?: () => number | null | undefined; exceptPaperId?: () => string }) {
  const api = useQuestionApi(), knowledge = useKnowledgeApi(), session = useLiveSession();
  const storageKey = `qingjuan:question-bank:${session.principalKey}`;
  const scrollPane = ref<HTMLElement>();
  const catalog = shallowRef<KnowledgeNode[]>([]);
  const assigned = shallowRef(new Set<string>());
  const catalogLoading = ref(true), catalogError = ref("");
  let catalogLoaded = false;
  const expanded = shallowRef(new Set<string>());
  const position = shallowRef<Position>();
  const type = ref<QuestionType | "">(""), status = ref<QuestionFilters["status"]>(paperSubject ? "active" : "all");
  const hideRecentlyUsed = ref(false);
  const keyword = ref(""), scope = ref<SearchScope>("book");
  const searchRequest = shallowRef<{ keyword: string; nodeId?: string }>();
  const results = shallowRef<QuestionPage>();
  const resultPage = ref(1);
  const searchLoading = ref(false), searchError = ref("");
  const lessons = shallowReactive(new Map<string, Lesson>());
  const lessonVersion = ref(0);
  const pendingLessons = new Map<string, Promise<void>>();
  let catalogAbort: AbortController | undefined;
  let lessonAbort = new AbortController();
  let searchAbort: AbortController | undefined;
  let resumePosition: Position | undefined;
  let resumeSearch = false;
  let move = 0, moving = false, frame = 0;

  const nodes = computed(() => new Map(catalog.value.map((node) => [node.id, node])));
  const outline = computed(() => {
    const result = new Map<string | null, KnowledgeNode[]>();
    for (const node of catalog.value) {
      const siblings = result.get(node.parentId) ?? [];
      siblings.push(node);
      result.set(node.parentId, siblings);
    }
    for (const siblings of result.values()) siblings.sort((a, b) => compareKnowledgeIds(a.id, b.id, nodes.value));
    return result;
  });
  function children(id: string | null) { return outline.value.get(id) ?? []; }
  const paperGrade = () => {
    const grade = assembly?.gradeLevel?.();
    return paperSubject && typeof grade === "number" ? grade : null;
  };
  const books = computed(() => children(null).filter((book) => {
    if (paperSubject && book.subject !== paperSubject) return false;
    const grade = paperGrade();
    return grade == null || book.gradeLevel === grade;
  }));
  const gradeEmptyText = computed(() => {
    const grade = paperGrade();
    if (!paperSubject || grade == null || catalogLoading.value || catalogError.value || books.value.length) return "";
    return `题库里还没有${gradeLabel(grade)}的册书`;
  });
  const populated = computed(() => {
    const ids = new Set<string>();
    for (const id of assigned.value) for (const node of knowledgePath(id, nodes.value)) ids.add(node.id);
    return ids;
  });
  const book = computed(() => nodes.value.get(position.value?.bookId ?? ""));
  const sections = computed<Section[]>(() => {
    if (!book.value) return [];
    return [{ node: book.value }, ...children(book.value.id).flatMap((unit) => [
      { node: unit }, ...children(unit.id).flatMap((lesson) => [
        { node: lesson, lessonId: lesson.id },
        ...children(lesson.id).map((point) => ({ node: point, lessonId: lesson.id })),
      ]),
    ])];
  });
  const directoryRows = computed(() => {
    const rows: { node: KnowledgeNode; depth: number; hasChildren: boolean }[] = [];
    function visit(node: KnowledgeNode, depth: number) {
      rows.push({ node, depth, hasChildren: children(node.id).length > 0 });
      if (expanded.value.has(node.id)) for (const child of children(node.id)) visit(child, depth + 1);
    }
    for (const item of books.value) visit(item, 0);
    return rows;
  });

  function savedPosition(): Position | undefined {
    if (paperSubject) return position.value;
    let raw = null;
    try { raw = sessionStorage.getItem(storageKey); } catch { /* Storage can be unavailable. */ }
    try {
      const data = JSON.parse(raw ?? localStorage.getItem(storageKey) ?? "null");
      if (!data || !validKnowledgeId(data.bookId) || !validKnowledgeId(data.nodeId) ||
          !Number.isFinite(data.offset) || (data.questionId !== undefined && !validKnowledgeId(data.questionId))) return;
      return data;
    } catch { /* Storage can be unavailable. */ }
  }
  function remember(value: Position) {
    position.value = value;
    if (paperSubject) return;
    const serialized = JSON.stringify(value);
    try { sessionStorage.setItem(storageKey, serialized); } catch { /* The shared position can still be used. */ }
    try { localStorage.setItem(storageKey, serialized); } catch { /* Browsing still works without storage. */ }
  }
  function expandPath(id: string) {
    const additions = knowledgePath(id, nodes.value).filter((node) => node.nodeType !== "point" && !expanded.value.has(node.id));
    if (additions.length) expanded.value = new Set([...expanded.value, ...additions.map((node) => node.id)]);
  }
  function toggle(id: string) {
    const next = new Set(expanded.value);
    if (!next.delete(id)) next.add(id);
    expanded.value = next;
  }
  function cancelLessonRequests() {
    lessonAbort.abort();
    lessonAbort = new AbortController();
    pendingLessons.clear();
  }
  function resetLessons() {
    cancelLessonRequests();
    lessons.clear();
    lessonVersion.value++;
  }
  function filters(page: number, size: number, term: string, nodeId?: string): QuestionFilters {
    return { page, pageSize: size, keyword: term, status: status.value, order: "created", includeFace: true,
      ...(paperSubject ? { subject: paperSubject, includeRecentlyUsed: true as const } : {}),
      ...(paperSubject && assembly?.exceptPaperId?.() ? { exceptPaperId: assembly.exceptPaperId() } : {}),
      ...(paperSubject && hideRecentlyUsed.value ? { hideRecentlyUsed: true as const } : {}),
      ...(type.value ? { questionType: type.value } : {}),
      ...(nodeId ? { knowledgeNodeIds: [nodeId] } : {}),
      ...(paperGrade() ? { gradeLevel: paperGrade()! } : {}) };
  }
  function loadLesson(id: string, retry = false): Promise<void> {
    if (!populated.value.has(id) || (lessons.has(id) && !retry)) return Promise.resolve();
    const existing = pendingLessons.get(id);
    if (existing) return existing;
    const signal = lessonAbort.signal;
    if (retry) lessons.delete(id);
    const request = (async () => {
      const rows = new Map<string, QuestionSummary[]>(), seen = new Set<string>();
      const points = new Set(children(id).map((node) => node.id));
      try {
        for (let page = 1; ; page++) {
          const result = await api.list(filters(page, 100, "", id), signal);
          if (signal.aborted) return;
          for (const row of result.items) {
            if (seen.has(row.id)) continue;
            seen.add(row.id);
            for (const pointId of row.knowledgePointIds ?? []) {
              if (!points.has(pointId)) continue;
              const items = rows.get(pointId) ?? [];
              items.push(row);
              rows.set(pointId, items);
            }
          }
          if (page * result.pageSize >= result.total || !result.items.length) break;
        }
        await displayLesson(id, { rows, error: "" }, signal);
      } catch (failure) {
        if (!signal.aborted && !(failure instanceof StaleSessionError)) await displayLesson(id, { rows, error: liveErrorMessage(failure) }, signal);
      } finally {
        if (!signal.aborted) pendingLessons.delete(id);
      }
    })();
    pendingLessons.set(id, request);
    return request;
  }

  function positionInViewport(): Position | undefined {
    const pane = scrollPane.value;
    if (!pane || !book.value || searchRequest.value || !pane.clientHeight) return;
    const top = pane.getBoundingClientRect().top;
    const sections = [...pane.querySelectorAll<HTMLElement>(sectionSelector)];
    const section = sections.reverse().find((item) => item.getBoundingClientRect().top <= top + 24) ?? sections.at(-1);
    if (!section?.dataset.sectionId) return;
    const row = [...section.querySelectorAll<HTMLElement>("[data-question-id]")].reverse()
      .find((item) => item.getBoundingClientRect().top <= top + 24);
    return { bookId: book.value.id, nodeId: section.dataset.sectionId, questionId: row?.dataset.questionId,
      offset: Math.round(top - (row ?? section).getBoundingClientRect().top) };
  }
  async function displayLesson(id: string, lesson: Lesson, signal: AbortSignal) {
    // A late lesson above the reader changes the scroll height. Keep the visible anchor,
    // including when it is a jump target whose question is about to finish loading.
    const anchor = moving ? position.value : positionInViewport();
    const ticket = move;
    const insertsAbove = anchor && sections.value.findIndex(({ node }) => node.id === id) <=
      sections.value.findIndex(({ node }) => node.id === anchor.nodeId);
    lessons.set(id, lesson);
    if (insertsAbove) {
      await nextTick();
      if (ticket === move && !signal.aborted && !searchRequest.value) scrollToPosition(anchor);
    }
  }
  function capturePosition() {
    if (moving) return;
    const next = positionInViewport();
    if (!next) return;
    expandPath(next.nodeId);
    remember(next);
  }
  function onScroll() {
    if (moving || frame) return;
    frame = requestAnimationFrame(() => { frame = 0; capturePosition(); });
  }
  function beginManualScroll() {
    if (!moving) return;
    move++;
    moving = false;
    onScroll();
  }
  function onScrollKey(event: KeyboardEvent) {
    if (["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End", " "].includes(event.key)) beginManualScroll();
  }
  function scrollToPosition(wanted: Position) {
    const pane = scrollPane.value;
    const section = pane?.querySelector<HTMLElement>(`#knowledge-${wanted.nodeId}`);
    if (!pane?.clientHeight || !section) return;
    const row = wanted.questionId ? section.querySelector<HTMLElement>(`[data-question-id="${wanted.questionId}"]`) : null;
    const offset = wanted.questionId && !row ? 0 : wanted.offset;
    pane.scrollTop += (row ?? section).getBoundingClientRect().top - pane.getBoundingClientRect().top + offset;
  }
  async function jump(wanted: Position) {
    const ticket = ++move;
    moving = true;
    if (wanted.bookId !== position.value?.bookId) resetLessons();
    remember(wanted);
    expandPath(wanted.nodeId);
    await nextTick();
    if (ticket !== move) return;
    if (wanted.questionId) scrollToPosition({ ...wanted, questionId: undefined, offset: 0 });
    else scrollToPosition(wanted);
    const section = sections.value.findIndex(({ node }) => node.id === wanted.nodeId);
    const nearbyLesson = sections.value.slice(Math.max(0, section)).find(({ lessonId }) => lessonId)?.lessonId;
    if (nearbyLesson) await loadLesson(nearbyLesson);
    await nextTick();
    if (ticket !== move) return;
    scrollToPosition(wanted);
    // Let the scroll event from this programmatic move finish before recording manual scrolling.
    requestAnimationFrame(() => { if (ticket === move) moving = false; });
  }
  async function loadCatalog() {
    catalogAbort?.abort();
    const controller = new AbortController();
    catalogAbort = controller;
    catalogLoading.value = true;
    catalogError.value = "";
    try {
      const [directory, coverage] = await Promise.all([knowledge.list(controller.signal), api.catalog(controller.signal, paperSubject)]);
      if (controller.signal.aborted) return;
      catalog.value = directory.items;
      assigned.value = new Set(coverage.pointIds);
      catalogLoaded = true;
      const saved = savedPosition();
      const savedBook = books.value.find((item) => item.id === saved?.bookId);
      const grade = paperGrade();
      const gradeBook = grade
        ? books.value.find((item) => populated.value.has(item.id)) ?? books.value[0]
        : undefined;
      const initialBook = gradeBook ?? savedBook ?? books.value.find((item) => populated.value.has(item.id));
      catalogLoading.value = false;
      if (initialBook) {
        const savedPath = saved ? knowledgePath(saved.nodeId, nodes.value) : [];
        const savedAllowed = !!saved && books.value.some((item) => item.id === saved.bookId);
        await jump(!grade && savedAllowed && savedPath[0]?.id === initialBook.id ? saved : bookStart(initialBook.id));
      } else {
        position.value = undefined;
      }
    } catch (failure) {
      if (!controller.signal.aborted && !(failure instanceof StaleSessionError)) catalogError.value = liveErrorMessage(failure);
    } finally {
      if (catalogAbort === controller) { catalogAbort = undefined; catalogLoading.value = false; }
    }
  }

  const pathName = (node: KnowledgeNode) => nodeContext(node, nodes.value);
  function questionPaths(row: QuestionSummary) {
    return [...new Set(row.knowledgePointIds ?? [])].flatMap((id) => {
      const path = knowledgePath(id, nodes.value);
      const grade = paperGrade();
      if (path.length !== 4 || (grade != null && path[0]!.gradeLevel !== grade)) return [];
      return [{ id, label: nodeContext(path[3]!, nodes.value), bookId: path[0]!.id }];
    });
  }
  async function loadResults(page: number) {
    if (!searchRequest.value) return;
    searchAbort?.abort();
    const controller = new AbortController();
    searchAbort = controller;
    const { keyword, nodeId } = searchRequest.value;
    resultPage.value = page;
    searchLoading.value = true;
    searchError.value = "";
    try {
      const result = await api.list(filters(page, pageSize, keyword, nodeId), controller.signal);
      if (controller.signal.aborted) return;
      const lastPage = Math.max(1, Math.ceil(result.total / result.pageSize));
      if (page > lastPage) return await loadResults(lastPage);
      results.value = result;
    } catch (failure) {
      if (!controller.signal.aborted && !(failure instanceof StaleSessionError)) searchError.value = liveErrorMessage(failure);
    } finally {
      if (!controller.signal.aborted) searchLoading.value = false;
    }
  }
  function submit() {
    capturePosition();
    const nodeId = scope.value === "directory" ? position.value?.nodeId : scope.value === "book" ? book.value?.id : undefined;
    if (!nodeId && scope.value !== "all") return;
    searchRequest.value = { keyword: keyword.value.trim(), nodeId };
    results.value = undefined;
    void loadResults(1);
  }
  function stopSearch() {
    searchAbort?.abort();
    resumeSearch = false;
    searchRequest.value = undefined;
    results.value = undefined;
    searchLoading.value = false;
    searchError.value = "";
  }
  async function clearSearch() {
    stopSearch();
    keyword.value = "";
    if (position.value) await jump(position.value);
  }
  function selectNode(id: string) {
    const path = knowledgePath(id, nodes.value);
    if (!path.length || !books.value.some((item) => item.id === path[0]!.id)) return;
    stopSearch();
    void jump({ ...bookStart(path[0]!.id), nodeId: id });
  }
  function openResult(bookId: string, nodeId: string, questionId: string) {
    if (!books.value.some((item) => item.id === bookId)) return;
    stopSearch();
    void jump({ bookId, nodeId, questionId, offset: 0 });
  }
  async function refresh() {
    capturePosition();
    resetLessons();
    if (searchRequest.value) await loadResults(results.value?.page ?? 1);
    else if (position.value) await jump(position.value);
  }
  watch([type, status, hideRecentlyUsed], () => {
    if (searchRequest.value) results.value = undefined;
    void refresh();
  });
  watch(() => assembly?.exceptPaperId?.() ?? "", (value, previous) => {
    if (paperSubject && catalogLoaded && value !== previous) void refresh();
  });
  watch(() => paperGrade(), (value, previous) => {
    if (!paperSubject || !catalogLoaded || value === previous) return;
    stopSearch();
    resetLessons();
    const nextBook = books.value.find((item) => populated.value.has(item.id)) ?? books.value[0];
    if (nextBook) void jump(bookStart(nextBook.id));
    else position.value = undefined;
  });
  watch(book, (value, previous) => { if (!value) scope.value = "all"; else if (!previous) scope.value = "book"; });
  watch([scrollPane, sections, searchRequest, lessonVersion], ([pane], _previous, onCleanup) => {
    if (!pane || searchRequest.value) return;
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        const id = (entry.target as HTMLElement).dataset.lessonId;
        if (id && entry.isIntersecting) void loadLesson(id);
      }
    }, { root: pane, rootMargin: "160px 0px" });
    pane.querySelectorAll("[data-lesson-id]").forEach((section) => observer.observe(section));
    onCleanup(() => observer.disconnect());
  }, { flush: "post" });
  watch(() => !!session.user && !session.checking && !session.error, (available) => {
    if (!available) {
      catalogAbort?.abort();
      catalogAbort = undefined;
      cancelLessonRequests();
      if (moving) {
        resumePosition = position.value;
        move++;
        moving = false;
      }
      if (searchRequest.value && searchLoading.value) {
        resumeSearch = true;
        searchAbort?.abort();
      }
      return;
    }
    if (!catalogLoaded && !catalogAbort && !catalogError.value) void loadCatalog();
    lessonVersion.value++;
    if (resumePosition && !searchRequest.value) void jump(resumePosition);
    if (resumeSearch && searchRequest.value) void loadResults(resultPage.value);
    resumePosition = undefined;
    resumeSearch = false;
  }, { immediate: true, flush: "sync" });
  onBeforeUnmount(() => {
    capturePosition();
    move++;
    cancelAnimationFrame(frame);
    catalogAbort?.abort();
    lessonAbort.abort();
    searchAbort?.abort();
  });

  return { scrollPane, books, book, directoryRows, sections, populated, expanded, position, lessons, gradeEmptyText,
    catalogLoading, catalogError, loadCatalog, loadLesson, onScroll, beginManualScroll, onScrollKey, toggle, selectNode, pathName,
    type, status, keyword, scope, searchRequest, results, resultPage, searchLoading, searchError, submit, loadResults,
    clearSearch, questionPaths, openResult, refresh, hideRecentlyUsed };
}

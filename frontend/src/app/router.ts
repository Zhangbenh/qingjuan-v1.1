import { createRouter, createWebHistory } from "vue-router";
import { useSession } from "./session";
import { useLiveSession } from "../live/session";
import AppShell from "./AppShell.vue";
const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: "/live",
      component: () => import("../live/LiveShell.vue"),
      meta: { live: true },
      children: [
        { path: "", redirect: "/live/account" },
        { path: "login", component: () => import("../live/LoginPage.vue"), meta: { title: "登录真实服务", livePublic: true } },
        { path: "account", component: () => import("../live/AccountPage.vue"), meta: { title: "我的账户" } },
        { path: "teacher/classes", component: () => import("../live/ClassesPage.vue"), meta: { title: "我的班级", liveTeacher: true } },
        { path: "teacher/classes/:classId", component: () => import("../live/roster/ClassDetailPage.vue"), meta: { title: "班级与学生", liveTeacher: true } },
        { path: "teacher/papers", component: () => import("../live/papers/PaperListPage.vue"), meta: { title: "我的试卷", liveTeacher: true } },
        { path: "teacher/papers/new", component: () => import("../live/papers/PaperEditorPage.vue"), meta: { title: "新建试卷", liveTeacher: true, liveWorkspace: "paper-editor" } },
        { path: "teacher/papers/:paperId/edit", component: () => import("../live/papers/PaperEditorPage.vue"), meta: { title: "编排试卷", liveTeacher: true, liveWorkspace: "paper-editor" } },
        { path: "teacher/questions", component: () => import("../live/questions/QuestionListPage.vue"), meta: { title: "我的题库", liveTeacher: true } },
        { path: "teacher/questions/new", component: () => import("../live/questions/QuestionEditorPage.vue"), meta: { title: "新增题目", liveTeacher: true, liveWorkspace: "question-editor" } },
        { path: "teacher/questions/:questionId/edit", component: () => import("../live/questions/QuestionEditorPage.vue"), meta: { title: "编辑题目", liveTeacher: true, liveWorkspace: "question-editor" } },
      ],
    },
    {
      path: "/",
      component: () => import("./EntryPage.vue"),
      meta: { title: "进入青卷" },
    },
    {
      path: "/teacher",
      component: AppShell,
      meta: { role: "teacher" },
      children: [
        { path: "", redirect: "/teacher/workbench" },
        {
          path: "workbench",
          component: () => import("../modules/tasks/WorkbenchPage.vue"),
          meta: { title: "工作台" },
        },
        {
          path: "questions",
          component: () => import("../modules/catalog/QuestionsPage.vue"),
          meta: { title: "题库" },
        },
        {
          path: "papers",
          component: () => import("../modules/catalog/PapersPage.vue"),
          meta: { title: "试卷" },
        },
        {
          path: "papers/:paperId/edit",
          component: () => import("../modules/catalog/PapersPage.vue"),
          meta: { title: "编排试卷" },
        },
        {
          path: "publish",
          component: () => import("../modules/catalog/PublishPage.vue"),
          meta: { title: "发布试卷" },
        },
        {
          path: "classes",
          component: () => import("../modules/catalog/ClassesPage.vue"),
          meta: { title: "班级与学生" },
        },
        {
          path: "learning",
          redirect: "/teacher/learning/students",
        },
        {
          path: "learning/students",
          component: () =>
            import("../modules/learning/LearningAnalysisPage.vue"),
          meta: { title: "学生学情分析", learningScope: "students" },
        },
        {
          path: "learning/classes",
          component: () =>
            import("../modules/learning/LearningAnalysisPage.vue"),
          meta: { title: "班级学情分析", learningScope: "classes" },
        },
        {
          path: "learning/grades",
          component: () =>
            import("../modules/learning/LearningAnalysisPage.vue"),
          meta: { title: "年级学情分析", learningScope: "grades" },
        },
        {
          path: "tasks",
          component: () => import("../modules/tasks/TaskListPage.vue"),
          meta: { title: "试卷任务" },
        },
        {
          path: "tasks/:taskId",
          component: () => import("../modules/tasks/TaskDetailPage.vue"),
          children: [
            {
              path: "",
              redirect: (to) => `/teacher/tasks/${to.params.taskId}/overview`,
            },
            {
              path: "overview",
              component: () => import("../modules/tasks/TaskOverviewPage.vue"),
              meta: { title: "任务概览" },
            },
            {
              path: "collection",
              component: () => import("../modules/tasks/CollectionPage.vue"),
              meta: { title: "收卷" },
            },
            {
              path: "grading",
              component: () => import("../modules/grading/GradingPage.vue"),
              meta: { title: "阅卷" },
            },
            {
              path: "analysis",
              component: () => import("../modules/analytics/AnalysisPage.vue"),
              meta: { title: "试卷分析" },
            },
          ],
        },
      ],
    },
    {
      path: "/student",
      component: AppShell,
      meta: { role: "student" },
      children: [
        { path: "", redirect: "/student/tasks" },
        {
          path: "tasks",
          component: () => import("../modules/student/StudentTasksPage.vue"),
          meta: { title: "我的试卷" },
        },
        {
          path: "tasks/:taskId",
          component: () => import("../modules/student/StudentIntroPage.vue"),
          meta: { title: "试卷说明" },
        },
        {
          path: "tasks/:taskId/answer",
          component: () => import("../modules/student/StudentAnswerPage.vue"),
          meta: { title: "正在答题" },
        },
        {
          path: "tasks/:taskId/receipt",
          component: () => import("../modules/student/StudentReceiptPage.vue"),
          meta: { title: "提交回执" },
        },
      ],
    },
    {
      path: "/:pathMatch(.*)*",
      component: () => import("./NotFoundPage.vue"),
      meta: { title: "页面未找到" },
    },
  ],
});
router.beforeEach(async (to, from) => {
  if (to.meta.live) {
    const live = useLiveSession();
    // A demo identity never authorizes a real route. Re-entering real pages rechecks the Cookie.
    const state = from.meta.live ? await live.ensureSession() : await live.refresh();
    if (!state?.authenticated) {
      if (!to.meta.livePublic) return { path: "/live/login", query: live.error ? { reason: live.error } : {} };
      return;
    }
    if (to.meta.livePublic) return state.user.role === "teacher" ? "/live/teacher/classes" : "/live/account";
    if (to.meta.liveTeacher && state.user.role !== "teacher") return "/live/account";
    return;
  }
  const identity = useSession().identity;
  if (to.meta.role && identity?.role !== to.meta.role)
    return { path: "/", query: { reason: "请先选择对应的演示身份" } };
});
router.afterEach((to) => {
  document.title = `${to.meta.title || "教师工作台"} · 青卷`;
});
export default router;

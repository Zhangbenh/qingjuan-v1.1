import { createRouter, createWebHistory } from "vue-router";
import { useSession } from "./session";
import { useLiveSession } from "../live/session";
import { liveHome } from "../live/home";
import { liveLoginDestination, liveLoginRedirect } from "../live/login-return";
const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: "/live",
      component: () => import("../live/LiveShell.vue"),
      meta: { live: true },
      children: [
        { path: "", redirect: "/live/login" },
        { path: "login", component: () => import("../live/LoginPage.vue"), meta: { title: "登录真实服务", livePublic: true } },
        { path: "account", component: () => import("../live/AccountPage.vue"), meta: { title: "我的账户" } },
        { path: "teacher/workbench", component: () => import("../live/workbench/WorkbenchPage.vue"), meta: { title: "工作台", liveTeacher: true, liveNavigation: "workbench" } },
        { path: "student/tasks", component: () => import("../live/student/StudentTasksPage.vue"), meta: { title: "我的试卷", liveStudent: true } },
        { path: "student/tasks/:taskId", component: () => import("../live/student/StudentIntroPage.vue"), meta: { title: "试卷说明", liveStudent: true } },
        { path: "student/tasks/:taskId/answer", component: () => import("../live/student/StudentAnswerPage.vue"), meta: { title: "正在答题", liveStudent: true } },
        { path: "student/tasks/:taskId/receipt", component: () => import("../live/student/StudentReceiptPage.vue"), meta: { title: "提交回执", liveStudent: true } },
        { path: "teacher/classes", component: () => import("../live/ClassesPage.vue"), meta: { title: "班级", liveTeacher: true } },
        { path: "teacher/classes/:classId", component: () => import("../live/roster/ClassDetailPage.vue"), meta: { title: "班级与学生", liveTeacher: true } },
        { path: "teacher/learning", redirect: "/live/teacher/learning/tasks", meta: { liveTeacher: true, liveNavigation: "learning" } },
        { path: "teacher/learning/tasks", component: () => import("../live/learning/LearningTaskListPage.vue"), meta: { title: "试卷分析", liveTeacher: true, liveNavigation: "learning" } },
        { path: "teacher/learning/students", component: () => import("../live/learning/students/StudentListPage.vue"), meta: { title: "学生分析", liveTeacher: true, liveNavigation: "learning" } },
        { path: "teacher/learning/students/:studentId", component: () => import("../live/learning/students/StudentAnalysisPage.vue"), meta: { title: "学生个人分析", liveTeacher: true, liveNavigation: "learning", liveWorkspace: "student-analysis" } },
        { path: "teacher/learning/classes", component: () => import("../live/learning/classes/ClassAnalysisPage.vue"), meta: { title: "班级分析", liveTeacher: true, liveNavigation: "learning" } },
        { path: "teacher/learning/classes/:classId", component: () => import("../live/learning/classes/ClassAnalysisPage.vue"), meta: { title: "班级分析", liveTeacher: true, liveNavigation: "learning" } },
        { path: "teacher/learning/grades", component: () => import("../live/learning/grades/GradeAnalysisPage.vue"), meta: { title: "年级分析", liveTeacher: true, liveNavigation: "learning" } },
        { path: "teacher/learning/leaderboards", component: () => import("../live/learning/leaderboards/TeacherLeaderboardsPage.vue"), meta: { title: "学生榜单", liveTeacher: true, liveNavigation: "learning" } },
        { path: "teacher/tasks", component: () => import("../live/tasks/TaskListPage.vue"), meta: { title: "试卷任务", liveTeacher: true } },
        { path: "teacher/tasks/new", component: () => import("../live/tasks/PublishPage.vue"), meta: { title: "发布试卷任务", liveTeacher: true, liveWorkspace: "task-publish" } },
        { path: "teacher/tasks/:taskId", component: () => import("../live/tasks/TaskDetailPage.vue"), meta: { liveTeacher: true, liveWorkspace: "task-detail" }, children: [
          { path: "", redirect: (to) => `/live/teacher/tasks/${to.params.taskId}/overview` },
          { path: "overview", component: () => import("../live/tasks/TaskOverviewPage.vue"), meta: { title: "任务概览" } },
          { path: "collection", component: () => import("../live/tasks/CollectionPage.vue"), meta: { title: "收卷名单" } },
          { path: "grading", component: () => import("../live/grading/GradingPage.vue"), meta: { title: "教师阅卷", liveGrading: true } },
          { path: "analysis", component: () => import("../live/analytics/AnalysisPage.vue"), meta: { title: "试卷分析", liveAnalysis: true, liveNavigation: "learning" } },
        ] },
        { path: "teacher/papers", component: () => import("../live/papers/PaperListPage.vue"), meta: { title: "我的试卷", liveTeacher: true } },
        { path: "teacher/papers/new", component: () => import("../live/papers/PaperEditorPage.vue"), meta: { title: "新建试卷", liveTeacher: true, liveWorkspace: "paper-editor" } },
        { path: "teacher/papers/:paperId/edit", component: () => import("../live/papers/PaperEditorPage.vue"), meta: { title: "编排试卷", liveTeacher: true, liveWorkspace: "paper-editor" } },
        { path: "teacher/questions", component: () => import("../live/questions/QuestionListPage.vue"), meta: { title: "题库", liveTeacher: true } },
        { path: "teacher/knowledge", component: () => import("../live/knowledge/KnowledgeManagementPage.vue"), meta: { title: "知识点管理", liveTeacher: true, liveWorkspace: "knowledge-management" } },
        { path: "teacher/questions/ai-import", component: () => import("../live/ai-import/AiImportPage.vue"), meta: { title: "AI 导题", liveTeacher: true, liveAdmin: true } },
        { path: "teacher/questions/recognitions/:archivedPath(.*)*", redirect: { path: "/live/teacher/questions", query: { status: "draft" } }, meta: { liveTeacher: true } },
        { path: "teacher/questions/imports", redirect: { path: "/live/teacher/questions", query: { status: "draft" } }, meta: { liveTeacher: true } },
        { path: "teacher/questions/imports/:jobId", redirect: { path: "/live/teacher/questions", query: { status: "draft" } }, meta: { liveTeacher: true } },
        { path: "teacher/questions/new", component: () => import("../live/questions/QuestionEditorPage.vue"), meta: { title: "新增题目", liveTeacher: true, liveAdmin: true, liveWorkspace: "question-editor" } },
        { path: "teacher/questions/:questionId/edit", component: () => import("../live/questions/QuestionEditorPage.vue"), meta: { title: "编辑题目", liveTeacher: true, liveAdmin: true, liveWorkspace: "question-editor" } },
        { path: "teacher/admin/teachers", component: () => import("../live/admin/TeacherAccountsPage.vue"), meta: { title: "教师账号", liveTeacher: true, liveAdmin: true, liveNavigation: "teachers" } },
        { path: "teacher/admin/audit", component: () => import("../live/admin/AuditLogPage.vue"), meta: { title: "操作记录", liveTeacher: true, liveAdmin: true, liveNavigation: "audit" } },
      ],
    },
    {
      path: "/",
      redirect: "/live/login",
    },
    {
      path: "/:legacyRole(teacher|student)/:legacyPath(.*)*",
      redirect: { path: "/live/login", query: {}, hash: "" },
    },
    {
      path: "/demo",
      component: () => import("./EntryPage.vue"),
      meta: { title: "进入青卷" },
    },
    {
      path: "/demo/teacher",
      component: () => import("./AppShell.vue"),
      meta: { role: "teacher" },
      children: [
        { path: "", redirect: "/demo/teacher/workbench" },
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
          redirect: "/demo/teacher/learning/students",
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
              redirect: (to) => `/demo/teacher/tasks/${to.params.taskId}/overview`,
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
      path: "/demo/student",
      component: () => import("./AppShell.vue"),
      meta: { role: "student" },
      children: [
        { path: "", redirect: "/demo/student/tasks" },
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
      if (!to.meta.livePublic) return liveLoginRedirect(to.fullPath, live.error);
      return;
    }
    if (to.meta.livePublic) return liveLoginDestination(state.user.role, to.query.returnTo, live.loginRecoveryPath());
    if (to.meta.liveTeacher && state.user.role !== "teacher") return liveHome(state.user.role);
    if (to.meta.liveAdmin && !state.user.isAdmin) return liveHome(state.user.role);
    if (to.meta.liveStudent && state.user.role !== "student") return liveHome(state.user.role);
    return;
  }
  if (to.meta.role && useSession().identity?.role !== to.meta.role)
    return { path: "/demo", query: { reason: "请先选择对应的演示身份" } };
});
router.afterEach((to, from, failure) => {
  if (!failure && from.meta.livePublic && !to.meta.livePublic) useLiveSession().finishLoginRecovery();
  document.title = `${to.meta.title || "教师工作台"} · 青卷`;
});
export default router;

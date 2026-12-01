<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessageBox, ElMessage } from "element-plus";
import { useResource } from "../../shared/composables/useResource";
import { fullScore } from "../../domain/types";
import QuestionContent from "../../shared/components/QuestionContent.vue";
import { loadTaskOverview, finishTask } from "./flows";
const route = useRoute(),
  router = useRouter(),
  resource = useResource(() =>
    loadTaskOverview(
      String(route.params.taskId),
      String(route.query.classId || "") || undefined,
    ),
  );
watch(() => [route.params.taskId, route.query.classId], resource.reload);
const closing = ref(false),
  preview = ref(false);
const stat = computed(() => resource.data.value?.analysis.stats);
const statisticsClass = computed(() =>
  route.query.classId
    ? resource.data.value?.classes.find(
        (c) => c.id === String(route.query.classId),
      )?.name || "所选班级"
    : "全部目标班级",
);
function openTab(tab: "collection" | "grading" | "analysis") {
  router.push({
    path: `/demo/teacher/tasks/${route.params.taskId}/${tab}`,
    query: route.query.classId ? { classId: String(route.query.classId) } : {},
  });
}
async function close() {
  const targetTaskId = String(route.params.taskId);
  try {
    await ElMessageBox.confirm(
      "此操作将结束整个任务，适用于全部目标班级，不只当前筛选的班级。结束后，学生不能继续保存或提交；已提交作答仍可批阅，未提交草稿会保留。",
      "结束整个任务（全部班级）",
      {
        confirmButtonText: "确认结束",
        cancelButtonText: "继续收卷",
        type: "warning",
      },
    );
    closing.value = true;
    await finishTask(targetTaskId);
    ElMessage.success("任务已结束");
    await resource.reload();
  } catch (e) {
    if (e !== "cancel" && e !== "close")
      ElMessage.error(e instanceof Error ? e.message : "结束失败");
  } finally {
    closing.value = false;
  }
}
</script>
<template>
  <div v-loading="resource.loading.value">
    <el-alert
      v-if="resource.error.value"
      :title="resource.error.value"
      type="error"
    /><template v-if="resource.data.value && stat"
      ><div class="overview-scope">
        <span>当前统计班级</span><strong>{{ statisticsClass }}</strong
        ><span class="muted"
          >人数与阅卷进度按此范围统计；结束任务将作用于全部目标班级。</span
        >
      </div>
      <div class="metric-grid">
        <div class="metric-card">
          <div class="metric-label">应交试卷</div>
          <div class="metric-value">{{ stat.expected }}<small>份</small></div>
          <div class="metric-note">发布时的目标学生名单</div>
        </div>
        <div class="metric-card">
          <div class="metric-label">已提交</div>
          <div class="metric-value">
            {{ stat.submitted }}<small>/ {{ stat.expected }}</small>
          </div>
          <div class="metric-note">
            未提交 {{ stat.expected - stat.submitted }} 份
          </div>
        </div>
        <div class="metric-card">
          <div class="metric-label">待批阅</div>
          <div class="metric-value">{{ stat.pending }}<small>份</small></div>
          <div class="metric-note">已提交但尚未全部评分</div>
        </div>
        <div class="metric-card">
          <div class="metric-label">已完成批阅</div>
          <div class="metric-value">{{ stat.graded }}<small>份</small></div>
          <div class="metric-note">已确认所有题目得分</div>
        </div>
      </div>
      <div class="overview-grid">
        <section class="panel">
          <div class="panel-header">
            <h2>本次试卷</h2>
            <el-button link type="primary" @click="preview = true"
              >预览试卷</el-button
            >
          </div>
          <h3>{{ resource.data.value.task.paper.title }}</h3>
          <p class="muted">
            {{ resource.data.value.task.paper.description || "暂无试卷说明" }}
          </p>
          <div class="paper-facts">
            <div>
              <span>题目数量</span
              ><b>{{ resource.data.value.task.paper.items.length }} 道</b>
            </div>
            <div>
              <span>试卷满分</span
              ><b>{{ fullScore(resource.data.value.task.paper) }} 分</b>
            </div>
            <div>
              <span>目标班级</span
              ><b>{{
                resource.data.value.task.classIds
                  .map(
                    (id) =>
                      resource.data.value?.classes.find((c) => c.id === id)
                        ?.name || "班级快照",
                  )
                  .join("、")
              }}</b>
            </div>
          </div>
          <h3 class="instructions-title">给学生的说明</h3>
          <p class="instructions">
            {{
              resource.data.value.task.instructions ||
              "请认真阅读题目，完成作答后确认提交。"
            }}
          </p>
        </section>
        <section class="panel">
          <div class="panel-header">
            <h2>接下来做什么</h2>
            <small>WORKFLOW</small>
          </div>
          <div class="next-action">
            <span>01</span>
            <div>
              <h3>跟进收卷</h3>
              <p class="muted">查看哪些同学已经提交，哪些还在作答。</p>
            </div>
            <el-button @click="openTab('collection')">查看收卷</el-button>
          </div>
          <div class="next-action">
            <span>02</span>
            <div>
              <h3>开始批阅</h3>
              <p class="muted">
                {{ stat.pending }} 份试卷等待批阅，支持按学生或按题。
              </p>
            </div>
            <el-button type="primary" plain @click="openTab('grading')"
              >进入阅卷</el-button
            >
          </div>
          <div class="next-action">
            <span>03</span>
            <div>
              <h3>回看学习表现</h3>
              <p class="muted">从成绩明细回到每一道具体答案。</p>
            </div>
            <el-button @click="openTab('analysis')">查看分析</el-button>
          </div>
          <div class="close-task">
            <p class="muted">
              {{
                resource.data.value.task.status === "open"
                  ? "确认收卷完成后，可以手动结束本次任务。"
                  : "本任务已结束，已提交的答案仍可继续批阅。"
              }}
            </p>
            <el-button
              v-if="resource.data.value.task.status === 'open'"
              :loading="closing"
              @click="close"
              >结束本次任务</el-button
            >
          </div>
        </section>
      </div></template
    ><el-dialog v-model="preview" title="本次任务试卷预览" width="760px"
      ><div
        v-for="(q, i) in resource.data.value?.task.paper.items"
        :key="q.id"
        class="preview-question"
      >
        <QuestionContent :question="q" :number="i + 1" />
        <div v-if="q.options.length" class="muted" style="margin-top: 10px">
          <div v-for="o in q.options" :key="o.id">{{ o.id }}. {{ o.text }}</div>
        </div>
      </div></el-dialog
    >
  </div>
</template>
<style scoped>
.overview-scope {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 12px;
  margin-bottom: 18px;
  color: #6b828a;
  flex-wrap: wrap;
}
.overview-scope strong {
  color: #0f766e;
  font-weight: 600;
}
.overview-scope > .muted {
  font-size: 11px;
}
.overview-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 24px;
}
.paper-facts {
  display: grid;
  gap: 16px;
  margin: 24px 0;
  border-top: 1px solid #edf1f3;
  padding-top: 24px;
}
.paper-facts > div {
  display: grid;
  grid-template-columns: 90px 1fr;
  font-size: 12px;
  gap: 16px;
}
.paper-facts span {
  color: #96a4a8;
}
.paper-facts b {
  font-weight: 500;
  color: #4b666c;
}
.instructions-title {
  border-top: 1px solid #edf1f3;
  padding-top: 24px;
  margin-top: 24px;
}
.instructions {
  font-size: 13px;
  line-height: 1.9;
  white-space: pre-wrap;
  color: #73868e;
}
.next-action {
  display: flex;
  gap: 16px;
  align-items: center;
  padding: 18px 0;
  border-bottom: 1px solid #edf1f3;
}
.next-action > span {
  font-family: serif;
  font-size: 20px;
  color: #a2beb4;
}
.next-action > div {
  flex: 1;
}
.next-action h3 {
  font-size: 13px;
  margin: 0 0 6px;
}
.next-action p {
  font-size: 10px;
  margin: 0;
}
.close-task {
  margin-top: 22px;
  display: flex;
  align-items: center;
  gap: 12px;
}
.close-task p {
  flex: 1;
  font-size: 10px;
  margin: 0;
}
.preview-question {
  padding: 20px 0;
  border-bottom: 1px solid #e5e7eb;
}
</style>

<script setup lang="ts">
import { ref } from "vue";
import { useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { useSession } from "./session";
import { resetDemo, controls } from "./flows";
const router = useRouter();
const session = useSession(),
  delay = ref(controls.delayMs),
  resetting = ref(false);
function updateDelay(value: number | undefined) {
  controls.delayMs = value || 0;
  delay.value = controls.delayMs;
}
function fail() {
  controls.failNextWrite = true;
  ElMessage.info("下一次业务保存将模拟失败，输入会保留");
}
async function reset() {
  try {
    await ElMessageBox.confirm(
      "将清除本机新增题目、试卷、答案、评分与配图，恢复固定的虚构样例。",
      "重置本地演示",
      {
        type: "warning",
        confirmButtonText: "确认重置",
        cancelButtonText: "取消",
      },
    );
    resetting.value = true;
    if (router.currentRoute.value.path !== "/demo/teacher/workbench") {
      const failure = await router.push("/demo/teacher/workbench");
      if (failure) return;
    }
    await resetDemo();
    ElMessage.success("本机演示已恢复");
    session.toolsOpen = false;
  } catch (e) {
    if (e !== "cancel" && e !== "close")
      ElMessage.error(e instanceof Error ? e.message : "重置失败");
  } finally {
    resetting.value = false;
  }
}
</script>
<template>
  <el-dialog v-model="session.toolsOpen" title="本地演示设置" width="460px"
    ><p class="muted">此面板用于检查保存反馈与错误恢复，不会连接真实 API。</p>
    <el-form label-position="top"
      ><el-form-item label="模拟请求延迟（毫秒）"
        ><el-input-number
          :model-value="delay"
          :min="0"
          :max="5000"
          :step="200"
          @update:model-value="updateDelay" /></el-form-item
      ><el-form-item label="检查保存失败"
        ><el-button @click="fail">让下一次保存失败</el-button></el-form-item
      ></el-form
    ><el-divider />
    <p class="muted">重新开始演示前，可以恢复最初的班级、试卷和作答。</p>
    <el-button type="danger" plain :loading="resetting" @click="reset"
      >重置演示数据</el-button
    ></el-dialog
  >
</template>

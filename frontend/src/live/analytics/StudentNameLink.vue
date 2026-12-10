<script setup lang="ts">
import { inject } from "vue";
import { analysisStudentLinkKey, type AnalysisReturnOrigin } from "./student-link";

defineProps<{ studentId: string; taskStudentId: string; origin: AnalysisReturnOrigin }>();
const link = inject(analysisStudentLinkKey, null);
</script>
<template>
  <router-link
    v-if="link"
    :to="link.to(studentId)"
    class="student-analysis-link"
    @click="link.remember(taskStudentId, origin)"
  ><slot /></router-link>
  <slot v-else />
</template>
<style scoped>
.student-analysis-link {
  color: #0f766e;
  text-decoration-line: underline;
  text-decoration-thickness: 1px;
  text-underline-offset: 2px;
}
.student-analysis-link:hover { color: #07564d; }
.student-analysis-link:focus-visible { outline: 2px solid #0f766e; outline-offset: 2px; }
</style>

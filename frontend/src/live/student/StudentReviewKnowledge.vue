<script setup lang="ts">
import { ref, watch } from "vue";
import { reviewQuestionAnchor, type StudentReviewUnit } from "./review-groups";

const props = defineProps<{ units: StudentReviewUnit[]; activeGroup?: string; activeQuestion?: string }>();
const emit = defineEmits<{ navigate: [anchor: string] }>();
const directoryList = ref<HTMLOListElement | null>(null);

watch(() => props.activeQuestion, () => {
  const list = directoryList.value;
  if (!list || list.scrollHeight <= list.clientHeight) return;
  const link = list.querySelector("a[aria-current='location']");
  if (!link) return;

  const listBounds = list.getBoundingClientRect();
  const linkBounds = link.getBoundingClientRect();
  if (linkBounds.top < listBounds.top) list.scrollTop += linkBounds.top - listBounds.top;
  else if (linkBounds.bottom > listBounds.bottom) list.scrollTop += linkBounds.bottom - listBounds.bottom;
}, { flush: "post" });
</script>

<template>
  <nav class="review-knowledge" aria-labelledby="review-knowledge-heading" data-testid="student-review-knowledge">
    <h2 id="review-knowledge-heading">失分考点目录</h2>
    <ol v-if="units.length" ref="directoryList" class="unit-list">
      <li v-for="unit in units" :key="unit.key">
        <h3 v-if="unit.name" class="unit-heading">{{ unit.name }}</h3>
        <ol class="lesson-list">
          <li v-for="lesson in unit.lessons" :key="lesson.key">
            <h4 v-if="lesson.name" class="lesson-heading">{{ lesson.name }}</h4>
            <ol class="point-list" :class="{ 'has-lesson': lesson.name }">
              <li v-for="group in lesson.groups" :key="group.key" class="point"
                :class="{ active: activeGroup === group.key }">
                <h5 class="point-heading">{{ group.name }}</h5>
                <ol class="question-links">
                  <li v-for="item in group.items" :key="item.question.paperItemId">
                    <a :href="`#${reviewQuestionAnchor(group, item)}`"
                      :aria-current="activeQuestion === reviewQuestionAnchor(group, item) ? 'location' : undefined"
                      @click.prevent="emit('navigate', reviewQuestionAnchor(group, item))">
                      第 {{ item.question.order }} 题
                    </a>
                  </li>
                </ol>
              </li>
            </ol>
          </li>
        </ol>
      </li>
    </ol>
    <p v-else class="directory-empty">本次没有失分考点</p>
  </nav>
</template>

<style scoped>
.review-knowledge { display: flex; flex-direction: column; min-width: 0; padding: 14px; background: #fff; border: 1px solid #dbe6e3; border-radius: 8px; }
.review-knowledge h2 { margin: 0; color: #284b46; font-size: 17px; }
.review-knowledge ol { margin: 0; padding: 0; list-style: none; }
.review-knowledge .unit-list { display: grid; min-height: 0; gap: 14px; margin-top: 12px; overflow-y: auto; scrollbar-width: thin; }
.unit-heading, .lesson-heading, .point-heading { margin: 0; overflow-wrap: anywhere; line-height: 1.45; }
.unit-heading { padding: 6px 9px; border-radius: 5px; background: #e5f2ed; color: #235b50; font-size: 14px; }
.lesson-list { display: grid; gap: 10px; }
.lesson-heading { margin: 7px 0 3px; padding-left: 8px; color: #345d55; font-size: 13px; }
.review-knowledge .has-lesson { margin-left: 12px; padding-left: 7px; border-left: 1px solid #dbe6e3; }
.point-list { display: grid; gap: 2px; }
.point { min-width: 0; padding: 4px 7px 6px; border-radius: 5px; }
.point.active { background: #edf6f2; }
.point-heading { color: #35515a; font-size: 13px; font-weight: 600; }
.point.active .point-heading { color: #145e53; }
.review-knowledge .question-links { display: flex; flex-wrap: wrap; gap: 4px 6px; margin: 4px 0 0 6px; }
.question-links a { display: block; padding: 3px 7px; border-radius: 4px; background: #f1f6f4; color: #17685f; font-size: 12px; text-decoration: none; }
.question-links a:hover, .question-links a:focus-visible { text-decoration: underline; }
.question-links a[aria-current] { color: #fff; background: #17685f; }
.directory-empty { margin: 9px 0 0; color: #526c69; font-size: 13px; }
</style>

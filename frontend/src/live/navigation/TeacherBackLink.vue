<script setup lang="ts">
import type { RouteLocationRaw } from "vue-router";

defineOptions({ inheritAttrs: false });

defineProps<{
  to?: RouteLocationRaw;
  disabled?: boolean;
  compact?: boolean;
}>();
</script>

<template>
  <router-link
    v-if="to"
    :to="to"
    class="teacher-back-link"
    :class="{ compact }"
    v-bind="$attrs"
  >
    <slot />
  </router-link>
  <button
    v-else
    type="button"
    class="teacher-back-link"
    :class="{ compact }"
    :disabled="disabled"
    v-bind="$attrs"
  >
    <slot />
  </button>
</template>

<style scoped>
.teacher-back-link {
  display: inline-flex;
  align-items: center;
  width: fit-content;
  max-width: 100%;
  margin: 0 0 12px;
  padding: 8px 12px;
  border: 1px solid #c7dfd9;
  border-radius: 6px;
  background: #f3faf7;
  color: #0f766e;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.45;
  text-decoration: none;
  overflow-wrap: anywhere;
  cursor: pointer;
}
.teacher-back-link.compact { margin: 0; }
.teacher-back-link:hover { background: #e7f5f0; }
.teacher-back-link:focus-visible { outline: 2px solid #0f766e; outline-offset: 2px; }
.teacher-back-link:disabled { opacity: 0.55; cursor: not-allowed; }
</style>

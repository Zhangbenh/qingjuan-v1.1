<script setup lang="ts">
import QuestionImage from "./QuestionImage.vue";
import type { DraftBlock, MediaAsset } from "./types";
defineProps<{ blocks: DraftBlock[]; assets?: Record<string, MediaAsset>; lazyImages?: boolean }>();
</script>
<template><div class="blocks-view"><template v-for="(block, index) in blocks" :key="index"><p v-if="block.type === 'text'" class="block-text">{{ block.text }}</p><QuestionImage v-else :media-id="block.mediaId" :alt="block.alt" :asset="'assetKey' in block ? assets?.[block.assetKey] : undefined" :lazy="lazyImages" /></template></div></template>
<style scoped>.block-text { white-space: pre-wrap; overflow-wrap: anywhere; margin: 0 0 12px; font-size: 16px; line-height: 1.8; }.blocks-view { min-width: 0; }</style>

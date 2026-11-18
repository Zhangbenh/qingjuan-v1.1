<script setup lang="ts">
import type { Block } from "../domain/types";
import PrivateImage from "./PrivateImage.vue";
defineProps<{blocks:Block[]}>();
</script>
<template><div class="blocks"><template v-for="(b,index) in blocks" :key="index"><span v-if="b.type==='text'">{{b.text}}</span><PrivateImage v-else :media-id="b.mediaId" :alt="b.alt"/></template></div></template>

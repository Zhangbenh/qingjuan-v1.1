<script setup lang="ts">
import type { ScoreBand } from "./types";
defineProps<{ bands: ScoreBand[] }>();
</script>
<template>
  <ul class="score-bands" aria-label="分数段分布">
    <li v-for="band in bands" :key="band.label">
      <span class="band-label">{{ band.label }}</span>
      <span class="band-track"><span class="band-fill" :style="{ width: `${Math.min(100, band.count ? (band.count / Math.max(...bands.map(item => item.count), 1)) * 100 : 0)}%` }" /></span>
      <strong>{{ band.count }}</strong>
    </li>
  </ul>
</template>
<style scoped>
.score-bands { list-style: none; margin: 0; padding: 0; min-width: 0; }
.score-bands li { display: grid; grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr) auto; gap: 8px; align-items: center; margin-top: 8px; }
.band-label { color: #526a72; font-size: 12px; overflow-wrap: anywhere; }
.band-track { height: 8px; background: #e7f0ee; border-radius: 99px; overflow: hidden; }
.band-fill { display: block; height: 100%; background: #0f766e; }
.score-bands strong { font-size: 13px; color: #294b47; }
</style>

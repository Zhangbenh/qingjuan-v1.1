<script setup lang="ts">
import { computed, ref, useId, watch } from "vue";
import { precisionAllowed, precisionDigitLabels, precisionDigits, precisionScore, quickScoreChoices, scoreCents, scoreText, SCORE_DIGITS } from "./score-selection";

const props = defineProps<{ modelValue: string; fullScore: number; disabled?: boolean }>();
const emit = defineEmits<{ "update:modelValue": [value: string] }>();
const groupId = useId();
const showHalf = ref(false), preciseOpen = ref(false), digits = ref<number[]>([]);
const selected = computed(() => {
  const cents = scoreCents(props.modelValue), full = scoreCents(props.fullScore);
  return cents !== null && full !== null && cents <= full ? scoreText(cents) : "";
});
const choices = computed(() => quickScoreChoices(props.fullScore, showHalf.value, props.modelValue));
const digitLabels = computed(() => precisionDigitLabels(props.fullScore));
const candidate = computed(() => digits.value.length ? precisionScore(digits.value) : "0");
const candidateAllowed = computed(() => precisionAllowed(props.fullScore, digits.value));

function choose(value: string) {
  if (!props.disabled && scoreCents(value) !== null && scoreCents(value)! <= scoreCents(props.fullScore)!)
    emit("update:modelValue", value);
}
function clearSelection() {
  if (!props.disabled) emit("update:modelValue", "");
}
function openPrecision() {
  if (props.disabled) return;
  digits.value = precisionDigits(props.fullScore, props.modelValue);
  preciseOpen.value = true;
}
function changeDigit(index: number, event: Event) {
  if (!props.disabled) digits.value[index] = Number((event.target as HTMLSelectElement).value);
}
function confirmPrecision() {
  if (props.disabled || !candidateAllowed.value) return;
  choose(candidate.value);
  preciseOpen.value = false;
}
watch(() => [props.modelValue, props.fullScore], () => { preciseOpen.value = false; });
</script>

<template>
  <fieldset class="score-picker" role="group" aria-label="本题得分" :disabled="disabled" :data-selected-score="selected">
    <legend>本题得分</legend>
    <div class="score-current" aria-live="polite"><strong>{{ selected === '' ? '未选择' : `${selected}分` }}</strong><span>／{{ fullScore }}分</span></div>
    <div class="score-options">
      <label v-for="choice in choices" :key="choice.value" class="score-choice" :class="{ selected: selected === choice.value, full: choice.isFull }">
        <input type="radio" :name="groupId" :value="choice.value" :aria-label="choice.label" :checked="selected === choice.value" :disabled="disabled" @change="choose(choice.value)" />
        <span>{{ choice.label }}</span>
      </label>
    </div>
    <div class="score-tools">
      <label v-if="fullScore <= 10" class="score-half"><input v-model="showHalf" type="checkbox" :disabled="disabled" />显示半分</label>
      <button type="button" class="score-clear" :disabled="disabled || modelValue === ''" @click="clearSelection">清除选分</button>
      <button type="button" class="score-more" :disabled="disabled" @click="openPrecision">更多分值</button>
    </div>
    <el-dialog :model-value="preciseOpen" title="选择精确得分" width="min(420px, calc(100% - 48px))" :close-on-click-modal="false" @update:model-value="(value: boolean) => preciseOpen = value">
      <div class="score-precision" role="group" aria-label="精确得分选择">
        <p>按位选择得分，最多两位小数。本题满分{{ fullScore }}分。</p>
        <div class="score-digits"><label v-for="(label, index) in digitLabels" :key="label"><span>{{ label }}</span><select :value="digits[index]" :aria-label="label" :disabled="disabled" @change="changeDigit(index, $event)"><option v-for="digit in SCORE_DIGITS" :key="digit" :value="digit">{{ digit }}</option></select></label></div>
        <p class="score-candidate" :class="{ invalid: !candidateAllowed }">待选得分：<strong>{{ candidate }}分</strong><span v-if="!candidateAllowed">，不能超过本题满分。</span></p>
        <p class="score-precision-note">点击“选择此分数”后才更新本题草稿得分。</p>
        <div class="score-precision-actions"><el-button :disabled="disabled" @click="preciseOpen = false">取消精确选择</el-button><el-button type="primary" :disabled="disabled || !candidateAllowed" @click="confirmPrecision">选择此分数</el-button></div>
      </div>
    </el-dialog>
  </fieldset>
</template>

<style scoped>
.score-picker{position:relative;min-width:0;margin:0;padding:0;border:0;color:#314e52}.score-picker legend{padding:0;font-size:13px;font-weight:600}.score-current{display:flex;align-items:baseline;gap:5px;margin:6px 0 10px}.score-current strong{font-size:24px;font-weight:600;color:#0f766e}.score-current span{font-size:12px;color:#71878f}.score-options{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}.score-choice{position:relative;display:flex;min-width:0;min-height:30px;align-items:center;justify-content:center;border:1px solid #d8e4e1;border-radius:5px;background:#fff;color:#46636a;font-size:12px;cursor:pointer}.score-choice input{position:absolute;inset:0;width:100%;height:100%;margin:0;opacity:0;cursor:inherit}.score-choice.selected{border-color:#0f766e;background:#e7f3ef;color:#0f766e;font-weight:600}.score-choice:focus-within{outline:2px solid #0f766e;outline-offset:2px}.score-picker:disabled .score-choice{cursor:default;opacity:.6}.score-tools{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:9px;font-size:11px}.score-half{display:flex;align-items:center;gap:5px;white-space:nowrap;color:#61777c}.score-half input{accent-color:#0f766e;margin:0}.score-more,.score-clear{padding:3px 0;border:0;background:transparent;color:#0f766e;font:inherit;cursor:pointer;text-decoration:underline;text-underline-offset:3px}.score-more{margin-left:auto}.score-clear{color:#71878f}.score-more:disabled,.score-clear:disabled{opacity:.5;cursor:default}.score-precision{color:#526a72;font-size:13px;line-height:1.7}.score-precision p{margin:0 0 14px}.score-digits{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}.score-digits label{display:grid;gap:5px;min-width:0;font-size:12px}.score-digits select{width:100%;min-height:34px;padding:4px 10px;border:1px solid #cfded9;border-radius:4px;background:white;color:#314e52;font-size:15px}.score-digits select:focus-visible{outline:2px solid #0f766e;outline-offset:2px}.score-candidate{margin-top:16px!important}.score-candidate strong{color:#0f766e;font-size:19px}.score-candidate.invalid,.score-candidate.invalid strong{color:#b45309}.score-precision-note{font-size:11px;color:#849398}.score-precision-actions{display:flex;justify-content:flex-end;flex-wrap:wrap;gap:8px}.score-precision-actions .el-button{margin:0}
@media (max-width: 1023px) { .score-choice { min-height: 44px; font-size: 14px; } .score-more, .score-clear { min-height: 44px; } }
@media (max-width: 767px) { .score-picker { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; } .score-picker legend { position: absolute; width: 1px; height: 1px; overflow: hidden; } .score-current { margin: 0; flex: 0 0 auto; } .score-current strong { font-size: 16px; } .score-options { display: flex; flex: 1 1 80px; flex-wrap: nowrap; overflow-x: auto; min-width: 0; gap: 6px; } .score-choice { flex: 0 0 auto; width: auto; min-width: 44px; padding: 0 10px; } .score-choice span { white-space: nowrap; } .score-tools { flex: 1 1 100%; min-height: 44px; margin-top: 0; font-size: 14px; } .score-half, .score-more, .score-clear { font-size: 14px; min-height: 44px; } }
</style>

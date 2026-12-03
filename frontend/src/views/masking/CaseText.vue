<template>
  <div class="case-text" data-testid="case-text">
    <template v-for="(segment, idx) in segments" :key="idx">
      <mark
        v-if="segment.occurrence"
        class="occurrence"
        :class="{
          selected: segment.occurrence.index === modelValue,
          'locked-mask': lockedIndex === segment.occurrence.index,
        }"
        :data-testid="`occurrence-${segment.occurrence.index}`"
        :title="`第${segment.occurrence.index}处 [${segment.occurrence.start},${segment.occurrence.end})`"
        @click="selectable && $emit('update:modelValue', segment.occurrence.index)"
      >
        {{ segment.text }}
        <sup>第{{ segment.occurrence.index }}处</sup>
      </mark>
      <template v-else>{{ segment.text }}</template>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'

import type { Occurrence } from '@/data/masking-types'

const props = defineProps<{
  text: string
  occurrences: Occurrence[]
  modelValue: number | null
  selectable?: boolean
  lockedIndex?: number | null
}>()

defineEmits<{ 'update:modelValue': [index: number] }>()

type Segment = { text: string; occurrence: Occurrence | null }

const segments = computed<Segment[]>(() => {
  const out: Segment[] = []
  let cursor = 0
  for (const occ of props.occurrences) {
    if (occ.start > cursor) out.push({ text: props.text.slice(cursor, occ.start), occurrence: null })
    out.push({ text: props.text.slice(occ.start, occ.end), occurrence: occ })
    cursor = occ.end
  }
  if (cursor < props.text.length) {
    out.push({ text: props.text.slice(cursor), occurrence: null })
  }
  return out
})
</script>

<style scoped>
.case-text {
  line-height: 2;
  font-size: 14px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px 16px;
}
.occurrence {
  background: #fff2cc;
  border: 1px solid #e0b400;
  border-radius: 4px;
  padding: 1px 4px;
  cursor: default;
  white-space: nowrap;
}
.occurrence sup {
  font-size: 10px;
  color: #8a6400;
  margin-left: 2px;
}
.occurrence.selected {
  background: #c9e6ff;
  border-color: var(--brand);
}
.occurrence.locked-mask {
  background: #ffd6d6;
  border-color: #c0392b;
}
</style>

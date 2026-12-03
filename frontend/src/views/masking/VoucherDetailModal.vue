<template>
  <div v-if="detail" class="modal-backdrop" data-testid="voucher-detail-modal" @click.self="$emit('close')">
    <div class="modal detail-modal">
      <header class="detail-head">
        <h3>遮蔽对照视图 · {{ detail.voucher.receipt_no }}</h3>
        <button class="btn ghost" type="button" @click="$emit('close')">关闭</button>
      </header>

      <div class="status-line">
        <span class="badge" :class="statusClass(detail.voucher.status)">{{ detail.voucher.status }}</span>
        <span v-if="detail.voucher.materials_ready" class="badge ready">两份材料已齐全</span>
        <span v-else class="badge blocked">材料未齐全·不可采用</span>
        <span v-if="detail.voucher.claimed_by" class="badge claimed">领取人：{{ detail.voucher.claimed_by }}</span>
      </div>

      <h4>案例原文与实际选中位置</h4>
      <p class="meta-line">
        案例 {{ detail.voucher.case_no }} · 实体「{{ detail.voucher.entity_name }}」 ·
        实际选中第 <strong>{{ detail.voucher.occurrence_index }}</strong> 处 ·
        锁定区间 [{{ detail.voucher.mask_start }},{{ detail.voucher.mask_end }}) ·
        遮蔽片段原词「{{ detail.voucher.masked_span }}」保留
      </p>
      <CaseText
        :text="detail.voucher.case_text_snapshot"
        :occurrences="occurrencesFromSnapshot"
        :model-value="detail.voucher.occurrence_index"
        :locked-index="detail.voucher.occurrence_index"
        :selectable="false"
      />

      <h4>遮蔽后文本（仅替换选中位置，其余原词保留）</h4>
      <p class="masked-text" data-testid="masked-text">{{ detail.voucher.masked_text }}</p>

      <h4>试算前后分值对照</h4>
      <div class="compare-grid">
        <div class="compare-cell">
          <span class="compare-label">原预测（遮蔽前）</span>
          <strong>{{ detail.voucher.original_category }}</strong>
          <span class="score">{{ formatScore(detail.voucher.original_score) }}</span>
        </div>
        <div class="compare-arrow">→</div>
        <div class="compare-cell" :class="{ muted: !detail.voucher.materials_ready }">
          <span class="compare-label">遮蔽复算（遮蔽后）</span>
          <strong>{{ detail.voucher.masked_category ?? '待回执' }}</strong>
          <span class="score">
            {{ detail.voucher.masked_score == null ? '—' : formatScore(detail.voucher.masked_score) }}
          </span>
        </div>
        <div v-if="detail.voucher.materials_ready" class="compare-cell delta">
          <span class="compare-label">分值变化</span>
          <strong :class="deltaClass">{{ deltaText }}</strong>
        </div>
      </div>
      <p class="hint">遮蔽试算不回写预测表，原预测类别与分数保留供回查。</p>

      <h4>模型收件簿（响应与原申请关联核对）</h4>
      <table class="data-table mini">
        <thead>
          <tr><th>请求编号</th><th>投递</th><th>回执</th><th>遮蔽区间</th><th>尝试</th><th>回执时间</th></tr>
        </thead>
        <tbody>
          <tr v-for="row in detail.inbox" :key="row.id">
            <td>{{ row.request_id }}</td>
            <td>{{ row.delivery_status }}</td>
            <td :class="{ 'error-text': row.receipt_status.includes('失败') }">{{ row.receipt_status }}</td>
            <td>[{{ row.mask_start }},{{ row.mask_end }})</td>
            <td>第{{ row.attempt }}次</td>
            <td>{{ row.received_at ?? '—' }}</td>
          </tr>
        </tbody>
      </table>

      <h4>人工复核办理</h4>
      <table class="data-table mini">
        <thead>
          <tr><th>状态</th><th>复核员</th><th>领取时材料</th><th>办理记录</th></tr>
        </thead>
        <tbody>
          <tr v-for="row in detail.reviews" :key="row.id">
            <td>{{ row.status }}</td>
            <td>{{ row.reviewer ?? '—' }}</td>
            <td>{{ row.materials_ready_at_claim === undefined ? '—' : row.materials_ready_at_claim ? '已齐全' : '未齐全' }}</td>
            <td>{{ row.record ?? '—' }}</td>
          </tr>
        </tbody>
      </table>

      <h4>流转轨迹</h4>
      <ol class="timeline">
        <li v-for="(event, idx) in detail.voucher.timeline" :key="idx">
          <span class="t-at">{{ event.at }}</span>
          <span class="t-event">{{ event.event }}</span>
          <span v-if="event.detail" class="t-detail">{{ event.detail }}</span>
          <span v-if="event.operator" class="t-op">{{ event.operator }}</span>
        </li>
      </ol>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'

import CaseText from './CaseText.vue'
import type { VoucherDetail } from '@/data/masking-types'

const props = defineProps<{ detail: VoucherDetail | null }>()
defineEmits<{ close: [] }>()

const occurrencesFromSnapshot = computed(() => {
  if (!props.detail) return []
  const text = props.detail.voucher.case_text_snapshot
  const term = props.detail.voucher.entity_name
  const spans = []
  let start = 0
  let index = 1
  for (;;) {
    const idx = text.indexOf(term, start)
    if (idx < 0) break
    spans.push({ start: idx, end: idx + term.length, index })
    start = idx + term.length
    index += 1
  }
  return spans
})

const deltaText = computed(() => {
  if (!props.detail || props.detail.voucher.masked_score == null) return '—'
  const delta = props.detail.voucher.masked_score - props.detail.voucher.original_score
  return `${delta >= 0 ? '+' : ''}${delta.toFixed(2)}`
})

const deltaClass = computed(() => {
  if (!props.detail || props.detail.voucher.masked_score == null) return ''
  return props.detail.voucher.masked_score < props.detail.voucher.original_score
    ? 'score-down'
    : 'score-up'
})

function formatScore(value: number | string) {
  return Number(value).toFixed(2)
}

function statusClass(status: string) {
  return {
    待回执: 'pending',
    已完成: 'ready',
    留待补算: 'blocked',
    已关闭: 'blocked',
  }[status] ?? ''
}
</script>

<style scoped>
.detail-modal { width: min(880px, 100%); }
.detail-head { display: flex; justify-content: space-between; align-items: center; }
.status-line { display: flex; gap: 8px; margin: 10px 0 16px; flex-wrap: wrap; }
.badge { padding: 3px 10px; border-radius: 999px; font-size: 12px; border: 1px solid var(--border); }
.badge.ready { background: #e3f5e8; border-color: #2f9e5e; color: #1f6b41; }
.badge.blocked { background: #fde8e8; border-color: #c0392b; color: #9c2618; }
.badge.pending { background: #fff4d6; border-color: #d9a400; color: #8a6400; }
.badge.claimed { background: #e6efff; border-color: var(--brand); color: var(--brand); }
.meta-line { font-size: 13px; color: var(--muted); margin: 6px 0; }
.masked-text { font-family: 'IBM Plex Mono', monospace; background: #f7f9f8; padding: 10px 12px; border-radius: 8px; border: 1px dashed var(--border); }
.compare-grid { display: grid; grid-template-columns: 1fr 40px 1fr 1fr; gap: 10px; align-items: stretch; }
.compare-cell { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 12px; display: flex; flex-direction: column; gap: 6px; }
.compare-cell.muted { opacity: 0.65; }
.compare-cell.delta { justify-content: center; }
.compare-label { font-size: 12px; color: var(--muted); }
.score { font: 600 20px 'IBM Plex Mono', monospace; }
.compare-arrow { display: grid; place-items: center; font-size: 20px; color: var(--muted); }
.score-down { color: #c0392b; }
.score-up { color: #2f9e5e; }
.hint { font-size: 12px; color: var(--muted); }
.data-table.mini th, .data-table.mini td { padding: 6px 8px; font-size: 12px; }
.timeline { list-style: none; padding: 0; margin: 0; max-height: 220px; overflow: auto; border: 1px solid var(--border); border-radius: 8px; }
.timeline li { display: grid; grid-template-columns: 160px 1fr; gap: 4px 12px; padding: 8px 12px; border-bottom: 1px solid #eef1ef; font-size: 12px; }
.t-at { color: var(--muted); font-family: monospace; }
.t-event { font-weight: 600; grid-column: 2; }
.t-detail { grid-column: 2; color: var(--muted); }
.t-op { grid-column: 2; color: var(--brand); }
h4 { margin: 18px 0 8px; font-size: 14px; }
</style>

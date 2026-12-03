<template>
  <section class="page masking-page" data-module="masking">
    <header class="page-head">
      <div>
        <h2>遮蔽试算</h2>
        <p class="page-desc">
          质检员选中案例里的一个实体出现位置，用遮蔽复算凭单比较遮蔽前后两次预测；
          选中位置跟随本次评分原文固化，模型回执须与原申请关联核对，两份材料齐全前凭单不可供归因复核采用。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" type="button" data-testid="refresh" @click="reloadAll">刷新</button>
      </div>
    </header>

    <div v-if="errorMessage" class="error-banner" role="alert">{{ errorMessage }}</div>
    <div v-if="infoMessage" class="info-banner" role="status">{{ infoMessage }}</div>

    <article class="panel">
      <h3>1. 选择案例与遮蔽出现位置</h3>
      <label class="case-picker">
        <span>案例</span>
        <select v-model="selectedCaseId" data-testid="case-picker" @change="onCaseChange">
          <option v-for="item in cases" :key="item.case_id" :value="item.case_id">
            {{ item.case_no }}（{{ item.occurrences.length }}处「星海」）
          </option>
        </select>
      </label>

      <template v-if="currentCase">
        <CaseText
          :text="currentCase.text"
          :occurrences="currentCase.occurrences"
          v-model="selectedOccurrence"
          selectable
        />
        <p class="meta-line">
          已选第 <strong>{{ selectedOccurrence ?? '—' }}</strong> 处；
          同一案例文本出现 {{ currentCase.occurrences.length }} 次「星海」，未选位置的原词在遮蔽文本中保留。
        </p>

        <div class="pred-line">
          原预测（不随试算改写）：
          <strong>{{ currentCase.prediction.预测类别 }}</strong>
          分数 <strong>{{ formatScore(currentCase.prediction.置信度) }}</strong>
          <button class="link" type="button" data-testid="query-original" @click="queryOriginal">
            查询原预测核对
          </button>
        </div>

        <div class="action-row">
          <button
            class="btn primary"
            type="button"
            data-testid="create-voucher"
            :disabled="selectedOccurrence == null"
            @click="onCreateVoucher"
          >
            遮蔽选中位置并复算
          </button>
          <button
            v-for="entity in currentCase.entities"
            :key="entity.id"
            class="btn"
            type="button"
            :data-testid="`correct-${entity.id}`"
            @click="onCorrectPosition(Number(entity.id))"
          >
            更正实体#{{ entity.id }}位置（{{ entity.出现位置 }} → 第一处星海）
          </button>
        </div>
      </template>
    </article>

    <article class="panel">
      <h3>2. 遮蔽复算凭单</h3>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>凭单号</th><th>案例</th><th>选中位置</th><th>锁定区间</th>
              <th>原预测/分数</th><th>遮蔽预测/分数</th><th>材料</th><th>状态</th><th>领取</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="voucher in vouchers" :key="voucher.id" :data-status="voucher.status">
              <td>{{ voucher.receipt_no }}</td>
              <td>{{ voucher.case_no }}</td>
              <td>第{{ voucher.occurrence_index }}处</td>
              <td>[{{ voucher.mask_start }},{{ voucher.mask_end }})</td>
              <td>{{ voucher.original_category }} / {{ formatScore(voucher.original_score) }}</td>
              <td>
                {{ voucher.masked_category ?? '—' }} /
                {{ voucher.masked_score == null ? '—' : formatScore(voucher.masked_score) }}
              </td>
              <td>{{ voucher.materials_ready ? '齐全' : '未齐' }}</td>
              <td :class="{ 'error-text': voucher.abnormal }">{{ voucher.status }}</td>
              <td>{{ voucher.claimed_by ?? '—' }}</td>
              <td class="row-actions">
                <button class="link" type="button" :data-testid="`detail-${voucher.id}`" @click="openDetail(voucher.id)">
                  遮蔽对照
                </button>
                <button
                  v-if="voucher.status === '待回执'"
                  class="link" type="button" :data-testid="`receipt-${voucher.id}`"
                  @click="openReceipt(voucher)"
                >交回执</button>
                <button
                  v-if="voucher.status === '留待补算'"
                  class="link" type="button" :data-testid="`rework-${voucher.id}`"
                  @click="onRework(voucher.id)"
                >发起补算</button>
                <button class="link" type="button" :data-testid="`claim-${voucher.id}`" @click="onClaim(voucher.id)">
                  复核领取
                </button>
                <button class="link" type="button" :data-testid="`submit-review-${voucher.id}`" @click="openReviewSubmit(voucher)">
                  交回办理记录
                </button>
                <button class="link" type="button" :data-testid="`withdraw-${voucher.id}`" @click="onWithdraw(voucher.id)">
                  退回
                </button>
                <button class="link" type="button" :data-testid="`ghost-${voucher.id}`" @click="onGhostPending(voucher.id)">
                  登记未收件待办
                </button>
              </td>
            </tr>
            <tr v-if="!vouchers.length">
              <td colspan="10" class="empty-state">暂无遮蔽复算凭单</td>
            </tr>
          </tbody>
        </table>
      </div>
    </article>

    <div class="two-col">
      <article class="panel">
        <h3>模型收件簿</h3>
        <div class="table-scroll">
          <table class="data-table mini">
            <thead><tr><th>请求编号</th><th>凭单</th><th>投递</th><th>回执</th><th>遮蔽区间</th></tr></thead>
            <tbody>
              <tr v-for="row in inbox" :key="row.id">
                <td>{{ row.request_id }}</td>
                <td>{{ row.receipt_no }}</td>
                <td>{{ row.delivery_status }}</td>
                <td :class="{ 'error-text': row.receipt_status.includes('失败') }">{{ row.receipt_status }}</td>
                <td>[{{ row.mask_start }},{{ row.mask_end }})</td>
              </tr>
            </tbody>
          </table>
        </div>
      </article>

      <article class="panel">
        <h3>人工复核记录</h3>
        <div class="table-scroll">
          <table class="data-table mini">
            <thead><tr><th>凭单</th><th>状态</th><th>复核员</th><th>办理记录</th></tr></thead>
            <tbody>
              <tr v-for="row in reviews" :key="row.id">
                <td>{{ row.receipt_no }}</td>
                <td>{{ row.status }}</td>
                <td>{{ row.reviewer ?? '—' }}</td>
                <td>{{ row.record ?? '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </article>
    </div>

    <!-- 回执提交对话框：默认填入与原申请一致的数据，可模拟位置/请求/原文错配 -->
    <div v-if="receiptDraft" class="modal-backdrop" data-testid="receipt-modal" @click.self="receiptDraft = null">
      <form class="modal" @submit.prevent="onSubmitReceipt">
        <h3>提交模型回执（关联核对）</h3>
        <p class="hint">回执的请求编号、案例原文与遮蔽片段必须与原申请一致，否则留待补算。</p>
        <label class="create-field"><span>请求编号</span>
          <input v-model="receiptDraft.request_id" data-testid="receipt-request-id" />
        </label>
        <label class="create-field"><span>遮蔽片段原词</span>
          <input v-model="receiptDraft.masked_span" />
        </label>
        <div class="two-col">
          <label class="create-field"><span>遮蔽起点</span>
            <input v-model.number="receiptDraft.mask_start" type="number" />
          </label>
          <label class="create-field"><span>遮蔽终点</span>
            <input v-model.number="receiptDraft.mask_end" type="number" />
          </label>
        </div>
        <label class="create-field"><span>案例原文</span>
          <textarea v-model="receiptDraft.case_text" rows="3"></textarea>
        </label>
        <div class="two-col">
          <label class="create-field"><span>遮蔽预测类别</span>
            <input v-model="receiptDraft.masked_category" />
          </label>
          <label class="create-field"><span>遮蔽分数</span>
            <input v-model.number="receiptDraft.masked_score" type="number" step="0.01" />
          </label>
        </div>
        <div class="action-row">
          <button class="btn" type="button" @click="fillLockedPosition">填入凭单锁定位置（正确回执）</button>
          <button class="btn" type="button" @click="fillFirstPosition">填入第一处星海（新位置混搭）</button>
        </div>
        <div class="page-actions">
          <button class="btn" type="button" @click="receiptDraft = null">取消</button>
          <button class="btn primary" type="submit" data-testid="submit-receipt">提交回执</button>
        </div>
      </form>
    </div>

    <!-- 交回办理记录对话框 -->
    <div v-if="reviewDraft" class="modal-backdrop" data-testid="review-modal" @click.self="reviewDraft = null">
      <form class="modal" @submit.prevent="onSubmitReview">
        <h3>人工复核交回办理记录</h3>
        <p class="hint">
          凭单 {{ reviewDraft.receipt_no }}：须为已领取状态且两份材料齐全，
          系统不会改绑使用当前提取位置的其他凭单。
        </p>
        <label class="create-field"><span>办理记录</span>
          <textarea v-model="reviewRecord" rows="3" data-testid="review-record"></textarea>
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="reviewDraft = null">取消</button>
          <button class="btn primary" type="submit" data-testid="submit-review">交回</button>
        </div>
      </form>
    </div>

    <VoucherDetailModal :detail="voucherDetail" @close="voucherDetail = null" />
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  fetchInbox,
  fetchMaskingCases,
  fetchMaskingReviews,
  fetchVoucherDetail,
  fetchVouchers,
  maskingApi,
} from '@/api/masking-service'
import CaseText from './CaseText.vue'
import VoucherDetailModal from './VoucherDetailModal.vue'
import type {
  InboxRow,
  MaskingCase,
  MaskingReview,
  MaskingVoucher,
  VoucherDetail,
} from '@/data/masking-types'

type ReceiptDraft = {
  voucher_id: number
  request_id: string
  masked_span: string
  mask_start: number
  mask_end: number
  case_text: string
  masked_category: string
  masked_score: number
}

const cases = ref<MaskingCase[]>([])
const vouchers = ref<MaskingVoucher[]>([])
const inbox = ref<InboxRow[]>([])
const reviews = ref<MaskingReview[]>([])
const selectedCaseId = ref<number | null>(null)
const selectedOccurrence = ref<number | null>(null)
const errorMessage = ref('')
const infoMessage = ref('')
const receiptDraft = ref<ReceiptDraft | null>(null)
const reviewDraft = ref<MaskingVoucher | null>(null)
const reviewRecord = ref('')
const voucherDetail = ref<VoucherDetail | null>(null)

const currentCase = computed(() =>
  cases.value.find((item) => item.case_id === selectedCaseId.value) ?? null)

function formatScore(value: number | string) {
  return Number(value).toFixed(2)
}

function flash(ok: boolean, message: string) {
  if (ok) {
    infoMessage.value = message
    errorMessage.value = ''
  } else {
    errorMessage.value = message
    infoMessage.value = ''
  }
}

async function reloadAll() {
  try {
    const [caseRows, voucherRows, inboxRows, reviewRows] = await Promise.all([
      fetchMaskingCases(),
      fetchVouchers(),
      fetchInbox(),
      fetchMaskingReviews(),
    ])
    cases.value = caseRows
    vouchers.value = voucherRows
    inbox.value = inboxRows
    reviews.value = reviewRows
    if (selectedCaseId.value == null && caseRows.length) {
      selectedCaseId.value = caseRows[0].case_id
      selectedOccurrence.value = caseRows[0].occurrences[1]?.index ?? caseRows[0].occurrences[0]?.index ?? null
    }
  } catch (error) {
    flash(false, error instanceof Error ? error.message : '遮蔽试算数据读取失败')
  }
}

function onCaseChange() {
  selectedOccurrence.value = currentCase.value?.occurrences[1]?.index
    ?? currentCase.value?.occurrences[0]?.index ?? null
}

async function queryOriginal() {
  if (!currentCase.value) return
  try {
    const pred = await maskingApi.fetchOriginalPrediction(currentCase.value.case_no)
    flash(true, `原预测核对：${pred.预测类别} / ${formatScore(String(pred.置信度))}（试算未改写预测表）`)
  } catch (error) {
    flash(false, error instanceof Error ? error.message : '原预测查询失败')
  }
}

async function onCreateVoucher() {
  if (!currentCase.value || selectedOccurrence.value == null) return
  const result = await maskingApi.createVoucher(currentCase.value.case_id, selectedOccurrence.value)
  flash(result.ok, result.message)
  if (result.ok) await reloadAll()
}

async function onCorrectPosition(entityId: number) {
  const result = await maskingApi.correctPosition(entityId, 1)
  flash(result.ok, result.message)
  if (result.ok) await reloadAll()
}

function openReceipt(voucher: MaskingVoucher) {
  receiptDraft.value = {
    voucher_id: voucher.id,
    request_id: voucher.request_id,
    masked_span: voucher.masked_span,
    mask_start: voucher.mask_start,
    mask_end: voucher.mask_end,
    case_text: voucher.case_text_snapshot,
    masked_category: voucher.original_category,
    masked_score: Number((voucher.original_score - 0.13).toFixed(2)),
  }
}

function fillLockedPosition() {
  const voucher = vouchers.value.find((v) => v.id === receiptDraft.value?.voucher_id)
  if (!voucher || !receiptDraft.value) return
  receiptDraft.value.request_id = voucher.request_id
  receiptDraft.value.masked_span = voucher.masked_span
  receiptDraft.value.mask_start = voucher.mask_start
  receiptDraft.value.mask_end = voucher.mask_end
  receiptDraft.value.case_text = voucher.case_text_snapshot
}

function fillFirstPosition() {
  const voucher = vouchers.value.find((v) => v.id === receiptDraft.value?.voucher_id)
  const target = cases.value.find((c) => c.case_id === voucher?.case_id)
  if (!voucher || !target || !receiptDraft.value) return
  const first = target.occurrences[0]
  receiptDraft.value.mask_start = first.start
  receiptDraft.value.mask_end = first.end
}

async function onSubmitReceipt() {
  if (!receiptDraft.value) return
  const result = await maskingApi.submitReceipt(receiptDraft.value)
  receiptDraft.value = null
  flash(result.ok, result.message)
  await reloadAll()
}

async function onRework(voucherId: number) {
  const result = await maskingApi.rework(voucherId)
  flash(result.ok, result.message)
  if (result.ok) await reloadAll()
}

async function onClaim(voucherId: number) {
  const reviewer = window.prompt('复核人员姓名', '复核员乙')
  if (!reviewer) return
  const result = await maskingApi.claim(voucherId, reviewer)
  flash(result.ok, result.message)
  if (result.ok) await reloadAll()
}

function openReviewSubmit(voucher: MaskingVoucher) {
  reviewDraft.value = voucher
  reviewRecord.value = ''
}

async function onSubmitReview() {
  if (!reviewDraft.value) return
  const result = await maskingApi.submitReview(reviewDraft.value.id, reviewRecord.value || '遮蔽对照复核交回')
  reviewDraft.value = null
  flash(result.ok, result.message)
  if (result.ok) await reloadAll()
}

async function onWithdraw(voucherId: number) {
  const result = await maskingApi.withdraw(voucherId)
  flash(result.ok, result.message)
  if (result.ok) await reloadAll()
}

async function onGhostPending(voucherId: number) {
  const requestId = `GHOST-${voucherId}-${Date.now() % 100000}`
  const result = await maskingApi.registerUndelivered(voucherId, requestId, '模型端未收到该申请')
  flash(result.ok, `${result.message}（请求编号 ${requestId}）`)
  if (result.ok) await reloadAll()
}

async function openDetail(voucherId: number) {
  try {
    voucherDetail.value = await fetchVoucherDetail(voucherId)
  } catch (error) {
    flash(false, error instanceof Error ? error.message : '凭单详情读取失败')
  }
}

onMounted(reloadAll)
</script>

<style scoped>
.masking-page { display: flex; flex-direction: column; gap: 16px; }
.panel { background: #fff; border: 1px solid var(--border); border-radius: 12px; padding: 16px 18px; }
.panel h3 { margin: 0 0 12px; font-size: 15px; }
.case-picker { display: flex; align-items: center; gap: 8px; margin-bottom: 12px; font-size: 13px; }
.case-picker select { padding: 7px 10px; border: 1px solid #9eafa4; border-radius: 6px; }
.meta-line { font-size: 13px; color: var(--muted); margin: 10px 0; }
.pred-line { font-size: 13px; margin: 10px 0; display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.action-row { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 10px; }
.two-col { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
.data-table.mini th, .data-table.mini td { padding: 6px 8px; font-size: 12px; }
.error-banner { background: #fde8e8; color: #9c2618; border: 1px solid #c0392b; border-radius: 8px; padding: 10px 14px; }
.info-banner { background: #e3f5e8; color: #1f6b41; border: 1px solid #2f9e5e; border-radius: 8px; padding: 10px 14px; }
.hint { font-size: 12px; color: var(--muted); }
textarea { width: 100%; border: 1px solid #9eafa4; border-radius: 6px; padding: 8px; font: inherit; }
@media (max-width: 900px) { .two-col { grid-template-columns: 1fr; } }
</style>

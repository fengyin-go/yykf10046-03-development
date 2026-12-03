/** 遮蔽试算领域对象：凭单、模型收件簿、复核记录与案例出现位置。 */

import type { EntryRow } from './types'

export type Occurrence = {
  start: number
  end: number
  index: number
}

export type TimelineEvent = {
  at: string
  event: string
  detail?: string
  operator?: string
}

export type MaskingCase = {
  case_id: number
  case_no: string
  text: string
  prediction: {
    id: number
    案例编号: string
    预测类别: string
    置信度: number | string
    模型版本: string
    status: string
  }
  entities: EntryRow[]
  occurrences: Occurrence[]
}

export type MaskingVoucher = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  receipt_no: string
  case_id: number
  case_no: string
  entity_name: string
  occurrence_index: number
  mask_start: number
  mask_end: number
  masked_span: string
  case_text_snapshot: string
  masked_text: string
  request_id: string
  original_category: string
  original_score: number
  masked_category: string | null
  masked_score: number | null
  materials_ready: boolean
  claimed_by: string | null
  review_id: number | null
  timeline: TimelineEvent[]
}

export type InboxRow = {
  id: number
  request_id: string
  receipt_no: string
  voucher_id: number
  case_no: string
  mask_start: number
  mask_end: number
  masked_span: string
  case_text_snapshot: string
  delivery_status: string
  receipt_status: string
  attempt: number
  created_at: string
  received_at: string | null
}

export type MaskingReview = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  voucher_id: number
  receipt_no: string
  case_no: string
  reviewer: string | null
  record: string | null
  materials_ready_at_claim?: boolean
  timeline: TimelineEvent[]
}

export type MaskingResult = {
  ok: boolean
  message: string
  entry?: Record<string, unknown> | null
  data?: Record<string, unknown> | null
}

export type VoucherDetail = {
  voucher: MaskingVoucher
  reviews: MaskingReview[]
  inbox: InboxRow[]
}

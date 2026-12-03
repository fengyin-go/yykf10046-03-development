/** 遮蔽试算接口封装：凭单全生命周期、模型回执关联核对、复核领取/交回、位置更正、补算。 */
import { request } from './client'
import type {
  InboxRow,
  MaskingCase,
  MaskingResult,
  MaskingReview,
  MaskingVoucher,
  VoucherDetail,
} from '@/data/masking-types'

async function post(path: string, payload: Record<string, unknown>): Promise<MaskingResult> {
  const response = await request(`/api/masking${path}`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return (await response.json()) as MaskingResult
}

export async function fetchMaskingCases(): Promise<MaskingCase[]> {
  const response = await request('/api/masking/cases')
  if (!response.ok) throw new Error('遮蔽试算案例读取失败')
  return ((await response.json()).items as MaskingCase[]) || []
}

export async function fetchMaskingCaseDetail(caseId: number): Promise<MaskingCase> {
  const response = await request(`/api/masking/cases/${caseId}`)
  if (!response.ok) throw new Error('遮蔽案例详情读取失败')
  return (await response.json()) as MaskingCase
}

export async function fetchVouchers(caseId?: number): Promise<MaskingVoucher[]> {
  const query = caseId ? `?case_id=${caseId}` : ''
  const response = await request(`/api/masking/vouchers${query}`)
  if (!response.ok) throw new Error('遮蔽复算凭单读取失败')
  return ((await response.json()).items as MaskingVoucher[]) || []
}

export async function fetchVoucherDetail(voucherId: number): Promise<VoucherDetail>
{
  const response = await request(`/api/masking/vouchers/${voucherId}`)
  if (!response.ok) throw new Error('凭单详情读取失败')
  return (await response.json()) as VoucherDetail
}

export const maskingApi = {
  createVoucher: (caseId: number, occurrenceIndex: number, operator = '质检员') =>
    post('/vouchers', { case_id: caseId, occurrence_index: occurrenceIndex, operator }),
  correctPosition: (entityId: number, newOccurrenceIndex: number, operator = '提取人员') =>
    post('/correct-position', {
      entity_id: entityId,
      new_occurrence_index: newOccurrenceIndex,
      operator,
    }),
  submitReceipt: (payload: Record<string, unknown>) => post('/receipts', payload),
  rework: (voucherId: number) => post('/rework', { voucher_id: voucherId }),
  claim: (voucherId: number, reviewer: string) =>
    post('/reviews/claim', { voucher_id: voucherId, reviewer }),
  submitReview: (voucherId: number, record: string) =>
    post('/reviews/submit', { voucher_id: voucherId, record }),
  withdraw: (voucherId: number) => post('/reviews/withdraw', { voucher_id: voucherId }),
  registerUndelivered: (voucherId: number, requestId: string, note: string) =>
    post('/inbox/pending', { voucher_id: voucherId, request_id: requestId, note }),
  fetchOriginalPrediction: async (caseNo: string) => {
    const response = await request(`/api/masking/predictions/${encodeURIComponent(caseNo)}`)
    if (!response.ok) throw new Error('原预测查询失败')
    return (await response.json()) as Record<string, unknown>
  },
}

export async function fetchInbox(requestId?: string): Promise<InboxRow[]> {
  const query = requestId ? `?request_id=${encodeURIComponent(requestId)}` : ''
  const response = await request(`/api/masking/inbox${query}`)
  if (!response.ok) throw new Error('模型收件簿读取失败')
  return ((await response.json()).items as InboxRow[]) || []
}

export async function fetchMaskingReviews(voucherId?: number): Promise<MaskingReview[]> {
  const query = voucherId ? `?voucher_id=${voucherId}` : ''
  const response = await request(`/api/masking/reviews${query}`)
  if (!response.ok) throw new Error('遮蔽复核记录读取失败')
  return ((await response.json()).items as MaskingReview[]) || []
}

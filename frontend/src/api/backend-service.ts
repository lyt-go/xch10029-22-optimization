import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

/** 搬迁批次下的家庭单（一户一单，含签收与原回执）。 */
export type FamilyOrder = {
  家庭编号: string
  户主?: string
  人数?: number | string
  批次编号?: string
  隐患点编号?: string
  签收状态: string
  到达状态?: string
  安置地点: string
  签收回执编号?: string
  签收时间?: string
  签收经办人?: string
  跟进说明?: string
  [key: string]: unknown
}

export type ReceiptItem = {
  家庭编号: string
  回执编号: string
  签收时间: string
  安置地点: string
}

export type ConfirmationRecord = {
  确认编号: string
  请求编号?: string
  状态: string
  确认时间: string
  经办人: string
  批次编号: string
  隐患点编号: string
  确认范围: string[]
  签收回执: ReceiptItem[]
  凭单编号: string
  交割状态: string
  交割时间?: string
  重复认回?: boolean
}

export type VoucherScopeItem = {
  家庭编号: string
  户主?: string
  家庭人数?: number | string
  安置地点: string
  签收回执编号?: string
  签收时间?: string
}

export type HandoverVoucher = {
  id: number
  凭单编号: string
  凭单类型: string
  批次编号: string
  批次名称?: string
  隐患点编号: string
  状态: '待交割' | '已交割' | string
  出具时间: string
  登记时间?: string
  出具经办人?: string
  登记范围: VoucherScopeItem[]
  交割范围?: VoucherScopeItem[]
  交割时间?: string
  交割经办人?: string
  交割说明?: string
  留册家庭?: { 家庭编号: string; 户主?: string; 原因: string }[]
  冻结说明?: string
  流程记录?: { 时间: string; 动作: string; 操作人: string; 说明: string }[]
}

export type ProtectionObject = {
  家庭编号: string
  户主?: string
  家庭人数?: number | string
  保护状态: '在册保护' | '已交割解除' | string
  保护责任?: string
  交割凭单?: string
  交割时间?: string
  安置去向?: string
  关联单据?: string
}

export type CompletionState = {
  ok?: boolean
  batch: EntryRow
  搬迁编号: string
  家庭单: FamilyOrder[]
  确认记录: ConfirmationRecord[]
  凭单: HandoverVoucher[]
  最近确认: ConfirmationRecord | null
  全部签收: boolean
}

export type ProtectionState = {
  ok?: boolean
  hazard_point: EntryRow
  隐患点编号: string
  保护对象: ProtectionObject[]
  凭单: HandoverVoucher[]
}

export type ProtectionOverviewItem = {
  id: number
  隐患点编号: string
  地理位置: string
  保护对象: ProtectionObject[]
  已解除户数: number
  在册户数: number
  凭单: HandoverVoucher[]
}

export type WorkflowResult = ActionResult & {
  replayed?: boolean
  resumed?: boolean
  batch?: EntryRow
  family?: FamilyOrder
  confirmation?: ConfirmationRecord
  voucher?: HandoverVoucher
  hazard?: EntryRow
  released?: string[]
  remaining?: string[]
}

export type ConfirmRequestBody = {
  request_id?: string
  operator?: string
  remark?: string
}

export type SignFamilyBody = {
  signed_at?: string
  operator?: string
  location?: string
  receipt_no?: string
}

export type HandoverBody = {
  voucher_no?: string
  operator?: string
  remark?: string
}

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ── 搬迁完成确认 / 失败恢复 / 家庭单签收 ─────────────────────────

export async function getCompletion(entryId: number): Promise<CompletionState> {
  const response = await request(`/api/relocate_record/${entryId}/completion`)
  if (!response.ok) throw new Error('搬迁完成状态读取失败')
  return (await response.json()) as CompletionState
}

export async function confirmCompletion(
  entryId: number,
  body: ConfirmRequestBody = {},
): Promise<WorkflowResult> {
  const response = await request(`/api/relocate_record/${entryId}/completion/confirm`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  return (await response.json()) as WorkflowResult
}

/** 回包断开后回到搬迁页“继续原申请”：与确认同一幂等入口，复用同一请求号。 */
export async function resumeCompletion(
  entryId: number,
  body: ConfirmRequestBody = {},
): Promise<WorkflowResult> {
  const response = await request(`/api/relocate_record/${entryId}/completion/resume`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  return (await response.json()) as WorkflowResult
}

export async function signFamilyOrder(
  entryId: number,
  familyCode: string,
  body: SignFamilyBody = {},
): Promise<WorkflowResult> {
  const response = await request(
    `/api/relocate_record/${entryId}/families/${encodeURIComponent(familyCode)}/sign`,
    { method: 'POST', body: JSON.stringify(body) },
  )
  return (await response.json()) as WorkflowResult
}

// ── 隐患点保护交割凭单 / 保护对象 ───────────────────────────────

export async function listVouchers(filter: {
  batch?: string
  hazard_point?: string
  status?: string
  voucher_no?: string
} = {}): Promise<{ ok: boolean; total: number; items: HandoverVoucher[] }> {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(filter)) {
    if (value) query.set(key, value)
  }
  const suffix = query.toString() ? `?${query.toString()}` : ''
  const response = await request(`/api/protection-vouchers${suffix}`)
  if (!response.ok) throw new Error('保护交割凭单读取失败')
  return await response.json()
}

export async function getProtection(entryId: number): Promise<ProtectionState> {
  const response = await request(`/api/hazard_point/${entryId}/protection`)
  if (!response.ok) throw new Error('隐患点保护对象读取失败')
  return (await response.json()) as ProtectionState
}

export async function protectionOverview(): Promise<{ ok: boolean; items: ProtectionOverviewItem[] }> {
  const response = await request('/api/hazard-points/protection-overview')
  if (!response.ok) throw new Error('保护责任总览读取失败')
  return await response.json()
}

export async function handoverProtection(
  hazardEntryId: number,
  body: HandoverBody = {},
): Promise<WorkflowResult> {
  const response = await request(`/api/hazard_point/${hazardEntryId}/handover`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  return (await response.json()) as WorkflowResult
}

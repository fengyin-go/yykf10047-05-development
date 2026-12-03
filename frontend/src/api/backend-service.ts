import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  EntryRow,
  OverviewResult,
  PageResult,
  RecomputeResult,
  ReferenceItem,
} from '@/data/types'

export { moduleMeta }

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

// ---------------------------------------------------------------- 溶液标定
export async function correctSolution(
  id: number,
  payload: { new_value: string; new_unit: string; remark?: string },
): Promise<ActionResult> {
  const response = await request(`/api/solution/${id}/correction`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return await response.json()
}

// ---------------------------------------------------------------- 方法验证
export async function listReferences(id: number): Promise<ReferenceItem[]> {
  const response = await request(`/api/validation/${id}/references`)
  if (!response.ok) throw new Error('参考项读取失败')
  const payload: { items: ReferenceItem[] } = await response.json()
  return payload.items
}

export async function addReference(
  id: number,
  solutionId: number,
): Promise<ActionResult> {
  const response = await request(`/api/validation/${id}/references`, {
    method: 'POST',
    body: JSON.stringify({ solution_id: solutionId }),
  })
  return await response.json()
}

export async function removeReference(
  id: number,
  solutionId: number,
): Promise<ActionResult> {
  const response = await request(`/api/validation/${id}/references/${solutionId}`, {
    method: 'DELETE',
  })
  return await response.json()
}

export async function recomputeValidation(id: number): Promise<RecomputeResult> {
  const response = await request(`/api/validation/${id}/recompute`, { method: 'POST' })
  if (!response.ok) {
    const detail = await response.json().catch(() => ({ detail: '复算请求失败' }))
    throw new Error(detail.detail ?? '复算请求失败')
  }
  const payload: { result: RecomputeResult } = await response.json()
  return payload.result
}

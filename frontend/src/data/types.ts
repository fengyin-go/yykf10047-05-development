/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
  /** 已确认状态的叫法，凭证类模块用「已采用」。 */
  confirmedStatus?: string
  /** 只读模块不开放手工登记（凭证由业务动作自动生成）。 */
  readOnly?: boolean
  /** 除前三个字段外还需必填的字段。 */
  extraRequired?: string[]
}

export type ReferenceItem = {
  solution_id: number
  status: string
  reason: string
  adoption_id?: number
  凭证编号?: string
  solution?: EntryRow | null
}

export type RecomputeItem = {
  凭证编号: string
  标定记录: number
  原始浓度: string | number
  原始单位: string
  换算基准浓度: number
  基准单位: string
  实测浓度: number
  复算回收率: number
  签发回收率: number
  凭证一致: boolean
  复算一致: boolean
}

export type RecomputeResult = {
  validation_id: number
  口径: string
  consistent: boolean
  items: RecomputeItem[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

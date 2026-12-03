<template>
  <section class="domain-panel" data-testid="validation-panel">
    <h3 class="panel-title">标定采用凭证与回收率核对</h3>
    <p class="panel-hint">
      仅可领取「已确认」且未被更正的标定记录。签发验证确认时按 {{ BASE_UNIT }}
      同一口径逐条核对；单位不明或来源不清的参考项会被整批驳回并保留在下方，
      按本批范围注明不合格原因。已签发结论只按冻结凭证复算。
    </p>

    <label class="create-field picker">
      <span>选择验证记录</span>
      <select v-model="selectedId" data-testid="validation-picker" @change="onPick">
        <option value="" disabled>请选择验证记录</option>
        <option v-for="row in rows" :key="String(row.id)" :value="Number(row.id)">
          #{{ row.id }} {{ row['验证方法'] }}（{{ row.status }}）
        </option>
      </select>
    </label>

    <template v-if="selected">
      <div class="ref-head">
        <strong>验证记录 #{{ selected.id }} 的参考项</strong>
        <span :class="['status-chip', `chip-${selected.status}`]">{{ selected.status }}</span>
      </div>

      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>标定记录</th>
              <th>溶液名称</th>
              <th>标定浓度</th>
              <th>浓度单位</th>
              <th>核对状态</th>
              <th>原因 / 凭证</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="ref in references"
              :key="ref.solution_id"
              :data-testid="`reference-${ref.solution_id}`"
              :data-ref-status="ref.status"
            >
              <td>#{{ ref.solution_id }}</td>
              <td>{{ ref.solution?.['溶液名称'] ?? '—' }}</td>
              <td>{{ ref.solution?.['标定浓度'] ?? '—' }}</td>
              <td>
                <span :class="{ 'unit-bad': ref.status === '不合格' }">
                  {{ ref.solution?.['浓度单位'] ?? '—' }}
                </span>
              </td>
              <td>
                <span :class="['tag', ref.status === '不合格' ? 'tag-bad' : ref.status === '已采用' ? 'tag-ok' : 'tag-warn']">
                  {{ ref.status }}
                </span>
              </td>
              <td class="reason-cell">
                <span v-if="ref.reason" class="reason-text">{{ ref.reason }}</span>
                <span v-else-if="ref.凭证编号" class="reason-text">{{ ref.凭证编号 }}</span>
                <span v-else>—</span>
              </td>
              <td>
                <button
                  v-if="canRemove(ref)"
                  class="link"
                  type="button"
                  :data-testid="`remove-reference-${ref.solution_id}`"
                  @click="removeRef(ref.solution_id)"
                >
                  移除
                </button>
                <span v-else class="muted-text">{{ ref.status === '已采用' ? '已随凭证冻结' : '—' }}</span>
              </td>
            </tr>
            <tr v-if="!references.length">
              <td colspan="7" class="empty-state">尚未领取标定记录，请从下方选择参考项</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="!isIssued" class="adopt-bar">
        <label class="create-field picker">
          <span>领取已确认标定记录</span>
          <select v-model="pickedSolutionId" data-testid="solution-picker">
            <option value="" disabled>请选择标定记录</option>
            <option v-for="sol in adoptableSolutions" :key="String(sol.id)" :value="Number(sol.id)">
              #{{ sol.id }} {{ sol['溶液名称'] }}｜{{ sol['标定浓度'] }} {{ sol['浓度单位'] }}
            </option>
          </select>
        </label>
        <button
          class="btn primary"
          type="button"
          data-testid="add-reference"
          :disabled="!pickedSolutionId || busy"
          @click="addRef"
        >
          领取参考项
        </button>
      </div>

      <div v-if="snapshot.length" class="snapshot-box" data-testid="snapshot-box">
        <strong>签发时冻结的采用快照（口径：{{ selected['签发口径'] ?? BASE_UNIT }}）</strong>
        <ul>
          <li v-for="item in snapshot" :key="item.凭证编号">
            {{ item.凭证编号 }}：原值 {{ item.原始浓度 }} {{ item.原始单位 }}
            → 基准 {{ item.基准浓度 }} {{ item.基准单位 }}，回收率
            <strong>{{ Number(item.回收率).toFixed(4) }}%</strong>
          </li>
        </ul>
      </div>

      <div class="panel-actions">
        <button
          v-if="isIssued"
          class="btn"
          type="button"
          data-testid="recompute"
          :disabled="busy"
          @click="recompute"
        >
          凭原凭证复算回收率
        </button>
        <span v-if="panelMessage" class="panel-message" data-testid="panel-message">{{ panelMessage }}</span>
      </div>

      <div v-if="recomputeResult" class="recompute-box" data-testid="recompute-result">
        <strong :class="recomputeResult.consistent ? 'ok-text' : 'error-text'">
          复算{{ recomputeResult.consistent ? '一致' : '不一致' }}（口径：{{ recomputeResult.口径 }}）
        </strong>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>凭证</th>
                <th>原始浓度</th>
                <th>原单位</th>
                <th>换算基准</th>
                <th>实测</th>
                <th>复算回收率</th>
                <th>签发回收率</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in recomputeResult.items" :key="item.凭证编号">
                <td>{{ item.凭证编号 }}</td>
                <td>{{ item.原始浓度 }}</td>
                <td>{{ item.原始单位 }}</td>
                <td>{{ item.换算基准浓度 }} {{ item.基准单位 }}</td>
                <td>{{ item.实测浓度 }}</td>
                <td>{{ item.复算回收率.toFixed(4) }}%</td>
                <td>{{ item.签发回收率.toFixed(4) }}%</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <p v-if="errorMessage" class="error-text" data-testid="validation-panel-error">{{ errorMessage }}</p>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import {
  addReference,
  listEntries,
  listReferences,
  recomputeValidation,
  removeReference,
} from '@/api/backend-service'
import type { EntryRow, ReferenceItem, RecomputeResult } from '@/data/types'
import { BASE_CONCENTRATION_UNIT } from '@/data/units'

type SnapshotItem = {
  凭证编号: string
  原始浓度: string | number
  原始单位: string
  基准浓度: number
  基准单位: string
  回收率: number
}

const props = defineProps<{ rows: EntryRow[] }>()
const emit = defineEmits<{ changed: [] }>()

const BASE_UNIT = BASE_CONCENTRATION_UNIT
const selectedId = ref<number | ''>('')
const references = ref<ReferenceItem[]>([])
const solutions = ref<EntryRow[]>([])
const pickedSolutionId = ref<number | ''>('')
const busy = ref(false)
const errorMessage = ref('')
const panelMessage = ref('')
const recomputeResult = ref<RecomputeResult | null>(null)

const selected = computed<EntryRow | null>(
  () => props.rows.find((row) => Number(row.id) === selectedId.value) ?? null,
)
const isIssued = computed(() => selected.value?.status === '已确认')
const snapshot = computed<SnapshotItem[]>(() => {
  const value = selected.value?.adoption_snapshot
  return Array.isArray(value) ? (value as SnapshotItem[]) : []
})
const referencedIds = computed(() => new Set(references.value.map((ref) => ref.solution_id)))
const adoptableSolutions = computed(() =>
  solutions.value.filter(
    (sol) => sol.status === '已确认' && !sol.corrected && !referencedIds.value.has(Number(sol.id)),
  ),
)

watch(
  () => props.rows.map((row) => row.id).join(','),
  () => {
    if (selectedId.value && !props.rows.some((row) => Number(row.id) === selectedId.value)) {
      selectedId.value = ''
      references.value = []
      recomputeResult.value = null
    }
  },
)

// 主表动作（如验证确认）改变状态后，自动刷新参考项与快照，避免展示旧状态。
watch(
  () => selected.value?.status,
  (status, previous) => {
    if (selectedId.value !== '' && status && status !== previous) {
      void onPick()
    }
  },
)

async function loadSolutions() {
  try {
    const payload = await listEntries('solution', {})
    solutions.value = payload.items
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '标定记录读取失败'
  }
}

async function onPick() {
  recomputeResult.value = null
  panelMessage.value = ''
  errorMessage.value = ''
  references.value = []
  if (selectedId.value === '') return
  try {
    references.value = await listReferences(Number(selectedId.value))
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '参考项读取失败'
  }
}

function canRemove(ref: ReferenceItem): boolean {
  return !isIssued.value && ref.status !== '已采用'
}

async function addRef() {
  if (selectedId.value === '' || pickedSolutionId.value === '') return
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await addReference(Number(selectedId.value), Number(pickedSolutionId.value))
    if (!result.ok) throw new Error(result.message)
    pickedSolutionId.value = ''
    references.value = await listReferences(Number(selectedId.value))
    panelMessage.value = result.message
    emit('changed')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '领取失败'
  } finally {
    busy.value = false
  }
}

async function removeRef(solutionId: number) {
  if (selectedId.value === '') return
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await removeReference(Number(selectedId.value), solutionId)
    if (!result.ok) throw new Error(result.message)
    references.value = await listReferences(Number(selectedId.value))
    panelMessage.value = result.message
    emit('changed')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '移除失败'
  } finally {
    busy.value = false
  }
}

async function recompute() {
  if (selectedId.value === '') return
  busy.value = true
  errorMessage.value = ''
  try {
    recomputeResult.value = await recomputeValidation(Number(selectedId.value))
    panelMessage.value = '已按原采用凭证与原单位复算'
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '复算失败'
  } finally {
    busy.value = false
  }
}

void loadSolutions()
</script>

<style scoped>
.domain-panel {
  margin-top: 18px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 16px;
}
.panel-title { margin: 0 0 6px; font-size: 16px; }
.panel-hint { color: var(--muted); font-size: 12px; margin: 0 0 12px; line-height: 1.6; }
.picker { max-width: 360px; }
.picker select {
  width: 100%;
  border: 1px solid #9eafa4;
  border-radius: 6px;
  padding: 8px;
  font: inherit;
}
.ref-head { display: flex; align-items: center; gap: 10px; margin: 10px 0 8px; }
.status-chip { padding: 2px 10px; border-radius: 999px; font-size: 12px; }
.chip-已确认 { background: #d9ead3; color: #2f6b2f; }
.chip-草稿,
.chip-待确认 { background: #fdecc8; color: #8a5a00; }
.tag {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
  white-space: nowrap;
}
.tag-ok { background: #d9ead3; color: #2f6b2f; }
.tag-warn { background: #fdecc8; color: #8a5a00; }
.tag-bad { background: #f8d7d2; color: #b42318; }
.unit-bad { color: #b42318; font-weight: 700; }
.reason-cell { max-width: 320px; }
.reason-text { font-size: 12px; color: var(--muted); line-height: 1.5; }
.muted-text { color: var(--muted); font-size: 12px; }
.adopt-bar {
  display: flex;
  align-items: flex-end;
  gap: 12px;
  margin-top: 12px;
  padding: 12px;
  background: #fafbfc;
  border: 1px solid var(--border);
  border-radius: 8px;
}
.snapshot-box,
.recompute-box {
  margin-top: 12px;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: #fafbfc;
  font-size: 13px;
}
.snapshot-box ul { margin: 8px 0 0; padding-left: 18px; line-height: 1.8; }
.panel-actions { display: flex; align-items: center; gap: 12px; margin-top: 12px; }
.panel-message { color: var(--muted); font-size: 12px; }
.ok-text { color: #2f6b2f; }
.error-text { color: #b42318; }
</style>

<template>
  <section class="domain-panel" data-testid="solution-panel">
    <h3 class="panel-title">浓度单位与更正留痕</h3>
    <p class="panel-hint">
      本批可换算单位：<strong>{{ units.join('、') }}</strong>，统一到 {{ BASE_UNIT }} 口径。
      已确认标定记录冻结原值原单位；单位更正只标注原记录并另建新版本，不回写已签发凭证。
    </p>

    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>ID</th>
            <th>溶液名称</th>
            <th>标定浓度</th>
            <th>浓度单位</th>
            <th>状态</th>
            <th>版本/更正</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="String(row.id)" :data-testid="`solution-line-${row.id}`">
            <td>{{ row.id }}</td>
            <td>{{ row['溶液名称'] ?? '—' }}</td>
            <td>{{ row['标定浓度'] ?? '—' }}</td>
            <td>
              <span :class="{ 'unit-bad': !isKnownUnit(String(row['浓度单位'] ?? '')) }">
                {{ row['浓度单位'] ?? '—' }}
              </span>
            </td>
            <td>{{ row.status }}</td>
            <td>
              <span v-if="row.corrected" class="tag tag-warn" :data-testid="`corrected-${row.id}`">
                已更正 → 新版本 #{{ row.superseded_by }}
              </span>
              <span v-else-if="row.replaces" class="tag">
                新版本（替代 #{{ row.replaces }}）
              </span>
              <span v-else class="tag">原始版本</span>
            </td>
            <td>
              <button
                v-if="canCorrect(row)"
                class="link"
                type="button"
                :data-testid="`open-correction-${row.id}`"
                @click="openCorrection(row)"
              >
                单位更正
              </button>
              <span v-else class="muted-text">
                {{ row.status === '已确认' && row.corrected ? '已办理更正' : '确认后可更正' }}
              </span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="active" class="modal-backdrop" data-testid="correction-modal">
      <form class="modal" @submit.prevent="submitCorrection">
        <h3>标定记录 #{{ active.id }} 单位更正</h3>
        <p class="panel-hint">
          原值「{{ active['标定浓度'] }} {{ active['浓度单位'] }}」将原样冻结，
          更正后另建一笔新版本记录，已签发验证仍按原凭证复算。
        </p>
        <label class="create-field">
          <span>更正后标定浓度</span>
          <input v-model="form.new_value" data-testid="correction-value" required inputmode="decimal" />
        </label>
        <label class="create-field">
          <span>更正后浓度单位</span>
          <select v-model="form.new_unit" data-testid="correction-unit" required>
            <option v-for="unit in units" :key="unit" :value="unit">{{ unit }}</option>
          </select>
        </label>
        <label class="create-field">
          <span>更正说明</span>
          <input v-model="form.remark" data-testid="correction-remark" placeholder="例如：单位登记更正" />
        </label>
        <p v-if="errorMessage" class="error-text" data-testid="correction-error">{{ errorMessage }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="active = null">取消</button>
          <button class="btn primary" data-testid="submit-correction" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '建立新版本' }}
          </button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { reactive, ref } from 'vue'

import { correctSolution } from '@/api/backend-service'
import type { EntryRow } from '@/data/types'
import { BASE_CONCENTRATION_UNIT, CONCENTRATION_UNITS } from '@/data/units'

const props = defineProps<{ rows: EntryRow[] }>()
const emit = defineEmits<{ changed: [] }>()

const units = CONCENTRATION_UNITS
const BASE_UNIT = BASE_CONCENTRATION_UNIT
const active = ref<EntryRow | null>(null)
const submitting = ref(false)
const errorMessage = ref('')
const form = reactive({ new_value: '', new_unit: 'mg/L', remark: '' })

function isKnownUnit(unit: string): boolean {
  return (units as readonly string[]).includes(unit)
}

function canCorrect(row: EntryRow): boolean {
  return row.status === '已确认' && !row.corrected
}

function openCorrection(row: EntryRow) {
  active.value = row
  form.new_value = String(row['标定浓度'] ?? '')
  form.new_unit = isKnownUnit(String(row['浓度单位'] ?? '')) ? String(row['浓度单位']) : 'mg/L'
  form.remark = ''
  errorMessage.value = ''
}

async function submitCorrection() {
  if (!active.value) return
  submitting.value = true
  errorMessage.value = ''
  try {
    const result = await correctSolution(Number(active.value.id), {
      new_value: form.new_value,
      new_unit: form.new_unit,
      remark: form.remark,
    })
    if (!result.ok) throw new Error(result.message)
    active.value = null
    emit('changed')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '单位更正失败'
  } finally {
    submitting.value = false
  }
}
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
.tag {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  background: #e6ede7;
  font-size: 12px;
  white-space: nowrap;
}
.tag-warn { background: #fdecc8; color: #8a5a00; }
.unit-bad { color: #b42318; font-weight: 700; }
.muted-text { color: var(--muted); font-size: 12px; }
select {
  width: 100%;
  border: 1px solid #9eafa4;
  border-radius: 6px;
  padding: 8px;
  font: inherit;
}
</style>

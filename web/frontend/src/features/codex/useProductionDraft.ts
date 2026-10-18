import { onBeforeUnmount, ref, watch, type Ref } from 'vue'
import { readLocalState, writeLocalState } from '../../utils/localState'

export const PRODUCTION_DRAFT_KEY = 'jshs.production-draft.v1'
type FieldValue = string | number | { symbol: string; percent: number }[]
type Fields = Record<string, Ref<FieldValue>>

export function useProductionDraft(fields: Fields, selectedId: Ref<string>) {
  let stored = readLocalState<Record<string, unknown> | null>(PRODUCTION_DRAFT_KEY, null)
  let dirty = false
  const recoverable = ref(Boolean(stored && typeof stored === 'object' && !Array.isArray(stored)))
  const feedback = ref('')
  let applying = false
  function snapshot() {
    return Object.fromEntries(Object.entries(fields).map(([key, value]) => [key, value.value]))
  }
  function save() {
    if (applying || selectedId.value || recoverable.value) return
    feedback.value = writeLocalState(PRODUCTION_DRAFT_KEY, snapshot())
      ? '草稿已保存到本浏览器'
      : '浏览器无法保存草稿，请暂时保留此页面'
  }
  function offerRestore() {
    stored = readLocalState<Record<string, unknown> | null>(PRODUCTION_DRAFT_KEY, null)
    recoverable.value = Boolean(stored && typeof stored === 'object' && !Array.isArray(stored))
  }
  function restore() {
    if (!stored) return
    applying = true
    // Preserve the field order: dependent controls are restored after mode/engine watchers.
    for (const [key, field] of Object.entries(fields)) {
      const value = stored[key]
      if (Array.isArray(field.value)) {
        if (
          Array.isArray(value) &&
          value.length <= 100 &&
          value.every(
            (row) =>
              row && typeof row.symbol === 'string' && typeof row.percent === 'number' && Number.isFinite(row.percent),
          )
        ) {
          field.value = value.map((row) => ({ symbol: row.symbol, percent: row.percent }))
        }
      } else if (
        (typeof value === 'string' && value.length <= 12000) ||
        (typeof value === 'number' && Number.isFinite(value))
      ) {
        field.value = value
      }
    }
    applying = false
    recoverable.value = false
    feedback.value = '已恢复上次未提交的草稿'
  }
  function saveCurrent() {
    recoverable.value = false
    save()
  }
  function discard() {
    recoverable.value = false
    writeLocalState(PRODUCTION_DRAFT_KEY, null)
    feedback.value = ''
  }
  watch(
    snapshot,
    () => {
      if (!applying && !selectedId.value) dirty = true
      save()
    },
    { deep: true, flush: 'sync' },
  )
  onBeforeUnmount(() => {
    if (dirty) save()
  })
  return { recoverable, feedback, restore, discard, save, offerRestore, saveCurrent }
}

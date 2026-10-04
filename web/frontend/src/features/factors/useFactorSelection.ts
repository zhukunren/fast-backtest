import { computed, ref, watch, type MaybeRefOrGetter, toValue } from 'vue'
import type { FactorCatalogItem } from '../../types/factors'

export const FACTOR_COMPARE_SELECTION_KEY = 'factor-library:compare-selection'

function readSelection(): string[] {
  try {
    const value = JSON.parse(window.sessionStorage.getItem(FACTOR_COMPARE_SELECTION_KEY) || '[]')
    if (!Array.isArray(value)) return []
    return value
      .map((item) => String(item || '').trim())
      .filter(Boolean)
      .slice(0, 4)
  } catch {
    return []
  }
}

export function useFactorSelection(items: MaybeRefOrGetter<FactorCatalogItem[]>) {
  const selectedNames = ref<string[]>(readSelection())
  const selectedItems = computed(() => {
    const byName = new Map(toValue(items).map((item) => [item.name, item]))
    return selectedNames.value
      .map((name) => byName.get(name))
      .filter((item): item is FactorCatalogItem => Boolean(item))
  })

  function toggle(name: string) {
    if (selectedNames.value.includes(name)) {
      selectedNames.value = selectedNames.value.filter((item) => item !== name)
      return
    }
    if (selectedNames.value.length >= 4 || !toValue(items).some((item) => item.name === name)) return
    selectedNames.value = [...selectedNames.value, name]
  }

  function clear() {
    selectedNames.value = []
  }

  watch(
    selectedNames,
    (value) => {
      window.sessionStorage.setItem(FACTOR_COMPARE_SELECTION_KEY, JSON.stringify(value))
    },
    { deep: true },
  )

  return { selectedNames, selectedItems, toggle, clear }
}

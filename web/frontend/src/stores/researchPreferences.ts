import { computed, ref } from 'vue'
import { readLocalState, writeLocalState } from '../utils/localState'

export interface SavedResearchView {
  id: string
  kind: 'filters' | 'comparison'
  title: string
  values: Record<string, string>
}
const KEY = 'jshs.research-preferences.v1'
const favorites = ref<string[]>([])
const views = ref<SavedResearchView[]>([])
const feedback = ref('')
function persist() {
  feedback.value = writeLocalState(KEY, { favorites: favorites.value, views: views.value })
    ? ''
    : '浏览器无法保存偏好，本次操作仅在当前页面有效'
}
export function useResearchPreferences() {
  const saved = readLocalState<{ favorites?: unknown; views?: unknown } | null>(KEY, null)
  favorites.value = Array.isArray(saved?.favorites)
    ? saved.favorites.filter((item): item is string => typeof item === 'string').slice(0, 500)
    : []
  views.value = Array.isArray(saved?.views)
    ? saved.views
        .filter(
          (item): item is SavedResearchView =>
            item &&
            typeof item.id === 'string' &&
            typeof item.title === 'string' &&
            ['filters', 'comparison'].includes(item.kind) &&
            item.values &&
            typeof item.values === 'object' &&
            !Array.isArray(item.values) &&
            Object.values(item.values).every((value) => typeof value === 'string'),
        )
        .slice(0, 50)
    : []
  function toggleFavorite(name: string) {
    favorites.value = favorites.value.includes(name)
      ? favorites.value.filter((item) => item !== name)
      : [...favorites.value, name].slice(-500)
    persist()
  }
  function saveView(kind: SavedResearchView['kind'], title: string, values: Record<string, string>) {
    const cleanTitle = title.trim().slice(0, 60)
    if (!cleanTitle) return
    const old = views.value.find((item) => item.kind === kind && item.title === cleanTitle)
    views.value = [
      { id: old?.id || crypto.randomUUID(), kind, title: cleanTitle, values: { ...values } },
      ...views.value.filter((item) => item.id !== old?.id),
    ].slice(0, 50)
    persist()
  }
  function removeView(id: string) {
    views.value = views.value.filter((item) => item.id !== id)
    persist()
  }
  return {
    favorites: computed(() => favorites.value),
    views: computed(() => views.value),
    feedback,
    toggleFavorite,
    saveView,
    removeView,
  }
}

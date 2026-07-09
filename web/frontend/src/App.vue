<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, watchEffect } from 'vue'
import StrategyLibraryPage from './features/catalog/StrategyLibraryPage.vue'

const StrategyDetailPage = defineAsyncComponent(() => import('./features/detail/StrategyDetailPage.vue'))
const StrategyDetailModern = defineAsyncComponent(() => import('./features/detail/StrategyDetailModern.vue'))
const StrategyComparePage = defineAsyncComponent(() => import('./features/compare/StrategyComparePage.vue'))

type AppRoute =
  | { kind: 'catalog' }
  | { kind: 'detail'; name: string }
  | { kind: 'detailModern'; name: string }
  | { kind: 'compare'; names: string[] }

const route = ref<AppRoute>(resolveRoute(window.location.pathname))
const currentSectionLabel = computed(() => {
  if (route.value.kind === 'catalog') return '策略库'
  if (route.value.kind === 'compare') return '多策略对比'
  if (route.value.kind === 'detailModern') return '策略详情新版'
  return '策略详情'
})

watchEffect(() => {
  if (route.value.kind === 'catalog') {
    document.title = '策略库'
    return
  }
  if (route.value.kind === 'compare') {
    document.title = '策略对比'
    return
  }
  if (route.value.kind === 'detailModern') {
    document.title = '策略详情新版'
    return
  }
  document.title = '策略详情'
})

function resolveRoute(pathname: string): AppRoute {
  const modernMatch = pathname.match(/^\/strategy\/(.+)\/modern\/?$/)
  if (modernMatch?.[1]) {
    return {
      kind: 'detailModern',
      name: safeDecodeURIComponent(modernMatch[1]),
    }
  }
  const match = pathname.match(/^\/strategy\/([^/]+)\/?$/)
  if (match?.[1]) {
    return {
      kind: 'detail',
      name: safeDecodeURIComponent(match[1]),
    }
  }
  const path = pathname.replace(/\/+$/, '')
  if (path === '/compare') {
    const params = new URLSearchParams(window.location.search)
    const names = (params.get('names') || '')
      .split(',')
      .map(item => item.trim())
      .filter(Boolean)
    return {
      kind: 'compare',
      names,
    }
  }
  return { kind: 'catalog' }
}

function safeDecodeURIComponent(value: string): string {
  try {
    return decodeURIComponent(value)
  } catch {
    return value
  }
}

function syncRoute() {
  route.value = resolveRoute(window.location.pathname)
}

onMounted(() => {
  window.addEventListener('popstate', syncRoute)
})

onBeforeUnmount(() => {
  window.removeEventListener('popstate', syncRoute)
})
</script>

<template>
  <div class="app-shell" :class="{ 'app-shell-research-detail': route.kind === 'detail' }">
    <header class="app-topbar">
      <div class="app-topbar-brand">
        <p class="app-topbar-kicker">Quant Research Console</p>
        <h1 class="app-topbar-title">急速回测研究平台</h1>
      </div>
      <div v-if="route.kind === 'detail'" id="detail-topbar-breadcrumb" class="app-detail-breadcrumb-slot"></div>
      <div class="app-topbar-meta">
        <span class="app-topbar-chip">{{ currentSectionLabel }}</span>
        <span class="app-topbar-note">策略研究 · 回测执行 · 结果复盘</span>
      </div>
    </header>
    <main class="app-main">
      <StrategyDetailModern v-if="route.kind === 'detailModern'" :name="route.name" />
      <StrategyDetailPage v-else-if="route.kind === 'detail'" :name="route.name" />
      <StrategyComparePage v-else-if="route.kind === 'compare'" :names="route.names" />
      <StrategyLibraryPage v-else />
    </main>
  </div>
</template>

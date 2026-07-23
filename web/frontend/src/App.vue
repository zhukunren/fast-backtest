<script setup lang="ts">
import { defineAsyncComponent, onBeforeUnmount, onMounted, ref, watchEffect } from 'vue'
import StrategyLibraryPage from './features/catalog/StrategyLibraryPage.vue'

const StrategyDetailPage = defineAsyncComponent(() => import('./features/detail/StrategyDetailPage.vue'))
const StrategyComparePage = defineAsyncComponent(() => import('./features/compare/StrategyComparePage.vue'))

type AppRoute =
  | { kind: 'catalog' }
  | { kind: 'detail'; name: string }
  | { kind: 'compare'; names: string[] }

const route = ref<AppRoute>(resolveRoute(window.location.pathname, window.location.search))

watchEffect(() => {
  document.title = route.value.kind === 'detail'
    ? '策略回测结果'
    : route.value.kind === 'compare'
      ? '策略对比'
      : '策略库'
})

function resolveRoute(pathname: string, search = ''): AppRoute {
  const match = pathname.match(/^\/strategy\/([^/]+)\/?$/)
  if (match?.[1]) {
    return {
      kind: 'detail',
      name: safeDecodeURIComponent(match[1]),
    }
  }
  if (/^\/compare\/?$/.test(pathname)) {
    const params = new URLSearchParams(search)
    const names = params.getAll('names')
      .flatMap(value => value.split(','))
      .map(value => value.trim())
      .filter((value, index, values) => value && values.indexOf(value) === index)
    return { kind: 'compare', names }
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
  route.value = resolveRoute(window.location.pathname, window.location.search)
}

onMounted(() => window.addEventListener('popstate', syncRoute))
onBeforeUnmount(() => window.removeEventListener('popstate', syncRoute))
</script>

<template>
  <div class="site-shell">
    <header class="site-header">
      <a class="site-brand" href="/" aria-label="返回策略库首页">
        <span class="site-brand-mark">J</span>
        <span>急速回测</span>
      </a>
      <nav class="site-nav" aria-label="主导航">
        <a href="/" :aria-current="route.kind === 'catalog' ? 'page' : undefined">全部策略</a>
      </nav>
    </header>

    <main
      class="site-main"
      :class="{
        'site-main-catalog': route.kind === 'catalog',
        'site-main-compare': route.kind === 'compare',
      }"
    >
      <StrategyDetailPage v-if="route.kind === 'detail'" :name="route.name" />
      <StrategyComparePage v-else-if="route.kind === 'compare'" :names="route.names" />
      <StrategyLibraryPage v-else />
    </main>
  </div>
</template>

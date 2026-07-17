<script setup lang="ts">
import { defineAsyncComponent, onBeforeUnmount, onMounted, ref, watchEffect } from 'vue'
import StrategyLibraryPage from './features/catalog/StrategyLibraryPage.vue'

const StrategyDetailPage = defineAsyncComponent(() => import('./features/detail/StrategyDetailPage.vue'))

type AppRoute =
  | { kind: 'catalog' }
  | { kind: 'detail'; name: string }

const route = ref<AppRoute>(resolveRoute(window.location.pathname))

watchEffect(() => {
  document.title = route.value.kind === 'detail' ? '策略回测结果' : '策略库'
})

function resolveRoute(pathname: string): AppRoute {
  const match = pathname.match(/^\/strategy\/([^/]+)\/?$/)
  if (match?.[1]) {
    return {
      kind: 'detail',
      name: safeDecodeURIComponent(match[1]),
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

    <main class="site-main" :class="{ 'site-main-catalog': route.kind === 'catalog' }">
      <StrategyDetailPage v-if="route.kind === 'detail'" :name="route.name" />
      <StrategyLibraryPage v-else />
    </main>
  </div>
</template>

<script setup lang="ts">
import { Bot, FlaskConical, GitCompareArrows, LibraryBig, Settings } from '@lucide/vue'
import { defineAsyncComponent, onBeforeUnmount, onMounted, ref, watchEffect } from 'vue'
import soochowLogo from '../assets/soochow-securities.png'
import soochowLogoWhite from '../assets/soochow-securities-white.png'
import FactorLibraryPage from '../features/factors/FactorLibraryPage.vue'
import StrategyCatalogPage from '../features/catalog/StrategyLibraryPage.vue'
import ThemeToggle from '../components/ThemeToggle.vue'
import TaskCenterDrawer from '../components/TaskCenterDrawer.vue'
import { initTheme } from '../stores/themeStore'
import { isResearchPath, resolveResearchRoute } from './researchRoutes'

const FactorDetailPage = defineAsyncComponent(() => import('../features/factors/FactorDetailPage.vue'))
const FactorComparePage = defineAsyncComponent(() => import('../features/factors/FactorComparePage.vue'))
const StrategyDetailPage = defineAsyncComponent(() => import('../features/detail/StrategyDetailPage.vue'))
const StrategyComparePage = defineAsyncComponent(() => import('../features/compare/StrategyComparePage.vue'))
const AdminPage = defineAsyncComponent(() => import('../features/admin/AdminPage.vue'))
const CodexPage = defineAsyncComponent(() => import('../features/codex/CodexPage.vue'))

const route = ref(resolveResearchRoute(window.location.pathname, window.location.search))

watchEffect(() => {
  if (route.value.view === 'admin') document.title = '管理后台'
  else if (route.value.view === 'codex') document.title = 'Codex 策略生产'
  else if (route.value.workspace === 'factors')
    document.title =
      route.value.view === 'catalog' ? '因子研究' : route.value.view === 'detail' ? '因子详情' : '因子对比'
  else
    document.title =
      route.value.view === 'catalog' ? '策略研究' : route.value.view === 'detail' ? '策略回测结果' : '策略对比'
  document.title += ' | 东吴证券'
})

function syncRoute() {
  route.value = resolveResearchRoute(window.location.pathname, window.location.search)
}

function handleNavigation(event: MouseEvent) {
  if (event.defaultPrevented || event.button !== 0) return
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
  const source = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>('a[href]') : null
  if (!source || source.target || source.hasAttribute('download')) return
  const destination = new URL(source.href, window.location.href)
  if (destination.origin !== window.location.origin || !isResearchPath(destination.pathname)) return
  event.preventDefault()
  window.history.pushState(window.history.state, '', `${destination.pathname}${destination.search}${destination.hash}`)
  syncRoute()
  window.scrollTo({ top: 0 })
}

onMounted(() => {
  initTheme()
  window.addEventListener('popstate', syncRoute)
  document.addEventListener('click', handleNavigation)
})
onBeforeUnmount(() => {
  window.removeEventListener('popstate', syncRoute)
  document.removeEventListener('click', handleNavigation)
})
</script>

<template>
  <div class="research-shell" :data-workspace="route.workspace" :data-view="route.view">
    <header class="research-shell-header">
      <a class="research-brand" href="/strategies" aria-label="东吴证券量化研究工作台，进入策略研究">
        <img
          class="research-brand-logo research-brand-logo-light"
          :src="soochowLogo"
          alt="东吴证券 SOOCHOW SECURITIES"
          width="160"
          height="35"
        />
        <img
          class="research-brand-logo research-brand-logo-dark"
          :src="soochowLogoWhite"
          alt=""
          aria-hidden="true"
          width="160"
          height="35"
        />
        <span class="research-brand-product">量化研究</span>
      </a>
      <div class="repository-breadcrumb">
        <span>研究中心</span><i>/</i
        ><span>{{
          route.view === 'codex'
            ? '策略生产'
            : route.view === 'admin'
              ? '管理后台'
              : route.workspace === 'factors'
                ? '因子研究'
                : '策略仓库'
        }}</span>
      </div>
      <div class="research-header-right">
        <TaskCenterDrawer />
        <ThemeToggle />
        <a
          class="research-admin-link"
          href="/admin"
          title="管理后台"
          :aria-current="route.view === 'admin' ? 'page' : undefined"
          ><Settings :size="16" /><span>管理后台</span></a
        >
      </div>
    </header>
    <div class="repository-navigation">
      <nav class="research-workspace-switch" aria-label="研究工作区">
        <a
          href="/strategies"
          :aria-current="
            route.workspace === 'strategies' && ['catalog', 'detail'].includes(route.view) ? 'page' : undefined
          "
        >
          <LibraryBig :size="16" />策略库
        </a>
        <a
          href="/strategies/compare"
          :aria-current="route.workspace === 'strategies' && route.view === 'compare' ? 'page' : undefined"
        >
          <GitCompareArrows :size="16" />策略对比
        </a>
        <a href="/factors" :aria-current="route.workspace === 'factors' ? 'page' : undefined">
          <FlaskConical :size="16" />因子研究
        </a>
        <a href="/codex" :aria-current="route.view === 'codex' ? 'page' : undefined"><Bot :size="16" />策略生产</a>
      </nav>
      <span class="repository-navigation-note"><span></span>QUANTITATIVE RESEARCH</span>
    </div>

    <main class="research-shell-main" :class="[`is-${route.workspace}`, `is-${route.view}`]">
      <AdminPage v-if="route.view === 'admin'" />
      <CodexPage v-else-if="route.view === 'codex'" />
      <FactorDetailPage v-else-if="route.workspace === 'factors' && route.view === 'detail'" :name="route.name" />
      <FactorComparePage
        v-else-if="route.workspace === 'factors' && route.view === 'compare'"
        :names="route.names"
        :return-to="route.returnTo"
      />
      <FactorLibraryPage v-else-if="route.workspace === 'factors'" />
      <StrategyDetailPage v-else-if="route.view === 'detail'" :name="route.name" :return-to="route.returnTo" />
      <StrategyComparePage v-else-if="route.view === 'compare'" :names="route.names" :return-to="route.returnTo" />
      <StrategyCatalogPage v-else />
      <footer class="repository-page-footer">
        <span>东吴证券 · 量化策略研究</span><span>回测结果仅供研究使用</span>
      </footer>
    </main>
  </div>
</template>

<style src="./research-workspace.css"></style>

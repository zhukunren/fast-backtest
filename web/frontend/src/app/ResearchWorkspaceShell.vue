<script setup lang="ts">
import {
  ChevronRight,
  FlaskConical,
  GitCompareArrows,
  LibraryBig,
  LayoutDashboard,
  Settings2,
  Workflow,
} from '@lucide/vue'
import {
  computed,
  defineAsyncComponent,
  onBeforeUnmount,
  onBeforeMount,
  onMounted,
  ref,
  watch,
  watchEffect,
  type AsyncComponentLoader,
} from 'vue'
import soochowLogo from '../assets/soochow-securities.png'
import soochowLogoWhite from '../assets/soochow-securities-white.png'
import FactorLibraryPage from '../features/factors/FactorLibraryPage.vue'
import StrategyCatalogPage from '../features/catalog/StrategyLibraryPage.vue'
import ThemeToggle from '../components/ThemeToggle.vue'
import TaskCenterDrawer from '../components/TaskCenterDrawer.vue'
import { startWorkspaceTracking, stopWorkspaceTracking } from '../stores/workspaceTasks'
import { initTheme } from '../stores/themeStore'
import { startCacheExportTracking, stopCacheExportTracking } from '../stores/cacheExportStore'
import { isResearchPath, resolveResearchRoute, safeWorkspaceReturnTarget, type Workspace } from './researchRoutes'
import PageLoadState from './PageLoadState.vue'

function loadPage(loader: AsyncComponentLoader) {
  return defineAsyncComponent({
    loader,
    loadingComponent: PageLoadState,
    errorComponent: PageLoadState,
    delay: 200,
    timeout: 30_000,
  })
}
const ResearchOverviewPage = loadPage(() => import('../features/overview/ResearchOverviewPage.vue'))
const FactorDetailPage = loadPage(() => import('../features/factors/FactorDetailPage.vue'))
const FactorComparePage = loadPage(() => import('../features/factors/FactorComparePage.vue'))
const StrategyDetailPage = loadPage(() => import('../features/detail/StrategyDetailPage.vue'))
const StrategyComparePage = loadPage(() => import('../features/compare/StrategyComparePage.vue'))
const AdminPage = loadPage(() => import('../features/admin/AdminPage.vue'))
const CodexPage = loadPage(() => import('../features/codex/CodexPage.vue'))

const route = ref(resolveResearchRoute(window.location.pathname, window.location.search))
const detailTitle = ref('')
const navigation = computed(() => [
  { href: '/', label: '研究总览', icon: LayoutDashboard, active: route.value.view === 'overview' },
  {
    href: '/strategies',
    label: '策略库',
    icon: LibraryBig,
    active: route.value.workspace === 'strategies' && ['catalog', 'detail'].includes(route.value.view),
  },
  {
    href: '/strategies/compare',
    label: '策略对比',
    icon: GitCompareArrows,
    active: route.value.workspace === 'strategies' && route.value.view === 'compare',
  },
  { href: '/factors', label: '因子研究', icon: FlaskConical, active: route.value.workspace === 'factors' },
  { href: '/strategy-production', label: '策略生产', icon: Workflow, active: route.value.view === 'codex' },
])

watch(
  () => `${route.value.workspace}:${route.value.view}:${route.value.view === 'detail' ? route.value.name : ''}`,
  () => {
    detailTitle.value = ''
  },
  { flush: 'sync' },
)

function updatePageTitle(payload: { name: string; title: string }, workspace: Workspace) {
  if (route.value.view !== 'detail' || route.value.workspace !== workspace || route.value.name !== payload.name) return
  detailTitle.value = payload.title.trim()
}

const breadcrumbs = computed(() => {
  const current = route.value
  if (current.view === 'overview') return [{ label: '研究总览' }]
  if (current.view === 'admin' || current.view === 'codex')
    return [{ label: '研究总览', href: '/' }, { label: current.view === 'admin' ? '管理后台' : '策略生产' }]
  const catalogLabel = current.workspace === 'factors' ? '因子库' : '策略库'
  const catalogHref = current.workspace === 'factors' ? '/factors' : '/strategies'
  if (current.view === 'catalog') return [{ label: '研究总览', href: '/' }, { label: catalogLabel }]
  const returnTarget = safeWorkspaceReturnTarget(current.returnTo, current.workspace)
  const parentHref =
    returnTarget &&
    [catalogHref, `${catalogHref}/`, ...(current.workspace === 'strategies' ? ['/'] : [])].includes(
      new URL(returnTarget, window.location.origin).pathname,
    )
      ? returnTarget
      : catalogHref
  return [
    { label: parentHref === '/' ? '研究总览' : catalogLabel, href: parentHref },
    {
      label:
        current.view === 'compare'
          ? current.workspace === 'factors'
            ? '因子对比'
            : '策略对比'
          : detailTitle.value || (current.workspace === 'factors' ? '因子详情' : '策略详情'),
    },
  ]
})

watchEffect(() => {
  if (route.value.view === 'overview') document.title = '研究总览'
  else if (route.value.view === 'admin') document.title = '管理后台'
  else if (route.value.view === 'codex') document.title = '策略生产'
  else if (route.value.workspace === 'factors')
    document.title =
      route.value.view === 'catalog' ? '因子研究' : route.value.view === 'detail' ? '因子详情' : '因子对比'
  else
    document.title =
      route.value.view === 'catalog' ? '策略研究' : route.value.view === 'detail' ? '策略回测结果' : '策略对比'
  if (route.value.view === 'detail' && detailTitle.value) document.title = detailTitle.value
  document.title += ' | 东吴证券'
})

function syncRoute() {
  if (window.location.pathname === '/' && resolveResearchRoute('/', window.location.search).view === 'catalog') {
    window.history.replaceState(window.history.state, '', '/strategies' + window.location.search + window.location.hash)
  }
  if (/^\/codex\/?$/.test(window.location.pathname)) {
    window.history.replaceState(
      window.history.state,
      '',
      `/strategy-production${window.location.search}${window.location.hash}`,
    )
  }
  route.value = resolveResearchRoute(window.location.pathname, window.location.search)
}

function handleNavigation(event: MouseEvent) {
  if (event.defaultPrevented || event.button !== 0) return
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
  const source = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>('a[href]') : null
  if (!source || source.target || source.hasAttribute('download')) return
  const destination = new URL(source.href, window.location.href)
  if (destination.origin !== window.location.origin || !isResearchPath(destination.pathname)) return
  if (
    destination.hash &&
    destination.pathname === window.location.pathname &&
    destination.search === window.location.search
  )
    return
  event.preventDefault()
  window.history.pushState(window.history.state, '', `${destination.pathname}${destination.search}${destination.hash}`)
  window.dispatchEvent(new PopStateEvent('popstate'))
  window.scrollTo({ top: 0 })
}

onBeforeMount(() => {
  startCacheExportTracking()
  startWorkspaceTracking()
})
onMounted(() => {
  syncRoute()
  initTheme()
  window.addEventListener('popstate', syncRoute)
  document.addEventListener('click', handleNavigation)
})
onBeforeUnmount(() => {
  stopCacheExportTracking()
  stopWorkspaceTracking()
  window.removeEventListener('popstate', syncRoute)
  document.removeEventListener('click', handleNavigation)
})
</script>

<template>
  <div class="research-shell" :data-workspace="route.workspace" :data-view="route.view">
    <header class="workbench-masthead">
      <div class="masthead-inner">
        <a class="masthead-brand" href="/" aria-label="东吴证券量化研究工作台，进入研究总览">
          <img class="brand-logo-light" :src="soochowLogo" alt="" width="132" height="29" />
          <img class="brand-logo-dark" :src="soochowLogoWhite" alt="" width="132" height="29" />
        </a>
        <nav class="research-workspace-switch" aria-label="研究工作区">
          <a
            v-for="entry in navigation"
            :key="entry.href"
            :href="entry.href"
            :aria-label="entry.label"
            :aria-current="entry.active ? 'page' : undefined"
          >
            <component :is="entry.icon" :size="17" aria-hidden="true" /><span>{{ entry.label }}</span>
          </a>
        </nav>
        <div class="masthead-utilities">
          <TaskCenterDrawer /><ThemeToggle />
          <a
            class="workspace-settings"
            href="/admin"
            title="管理后台"
            aria-label="管理后台"
            :aria-current="route.view === 'admin' ? 'page' : undefined"
            ><Settings2 :size="17"
          /></a>
        </div>
      </div>
    </header>
    <main class="research-shell-main" :class="[`is-${route.workspace}`, `is-${route.view}`]">
      <nav
        v-if="route.view === 'detail' || route.view === 'compare'"
        class="repository-breadcrumb"
        aria-label="当前位置"
      >
        <template v-for="(crumb, index) in breadcrumbs" :key="index">
          <ChevronRight v-if="index" :size="13" aria-hidden="true" />
          <a v-if="crumb.href" :href="crumb.href">{{ crumb.label }}</a>
          <span v-else aria-current="page">{{ crumb.label }}</span>
        </template>
      </nav>
      <ResearchOverviewPage v-if="route.view === 'overview'" />
      <AdminPage v-else-if="route.view === 'admin'" />
      <CodexPage v-else-if="route.view === 'codex'" />
      <FactorDetailPage
        v-else-if="route.workspace === 'factors' && route.view === 'detail'"
        :name="route.name"
        @page-title="updatePageTitle($event, 'factors')"
      />
      <FactorComparePage
        v-else-if="route.workspace === 'factors' && route.view === 'compare'"
        :names="route.names"
        :return-to="route.returnTo"
      />
      <FactorLibraryPage v-else-if="route.workspace === 'factors'" />
      <StrategyDetailPage
        v-else-if="route.view === 'detail'"
        :name="route.name"
        :return-to="route.returnTo"
        @page-title="updatePageTitle($event, 'strategies')"
      />
      <StrategyComparePage v-else-if="route.view === 'compare'" :names="route.names" :return-to="route.returnTo" />
      <StrategyCatalogPage v-else />
      <footer class="repository-page-footer">
        <span>东吴证券 · 量化策略研究</span><span>回测结果仅供研究使用</span>
      </footer>
    </main>
  </div>
</template>

<style src="./research-workspace.css"></style>

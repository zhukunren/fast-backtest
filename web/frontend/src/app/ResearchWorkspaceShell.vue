<script setup lang="ts">
import { Bot, LibraryBig, Settings } from '@lucide/vue'
import {
  computed,
  defineAsyncComponent,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
  watchEffect,
  type AsyncComponentLoader,
} from 'vue'
import soochowLogo from '../assets/soochow-securities.png'
import soochowLogoWhite from '../assets/soochow-securities-white.png'
import FactorLibraryPage from '../features/factors/FactorLibraryPage.vue'
import StrategyResearchWorkbench from '../features/workbench/StrategyResearchWorkbench.vue'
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
const FactorDetailPage = loadPage(() => import('../features/factors/FactorDetailPage.vue'))
const FactorComparePage = loadPage(() => import('../features/factors/FactorComparePage.vue'))
const StrategyComparePage = loadPage(() => import('../features/compare/StrategyComparePage.vue'))
const AdminPage = loadPage(() => import('../features/admin/AdminPage.vue'))
const CodexPage = loadPage(() => import('../features/codex/CodexPage.vue'))

const locationSearch = ref(window.location.search)
const route = ref(resolveResearchRoute(window.location.pathname, window.location.search))
const detailTitle = ref('')

const strategyWorkbenchMode = computed<'workbench' | 'catalog'>(() => {
  if (route.value.workspace !== 'strategies' || route.value.view !== 'catalog') return 'workbench'
  const params = new URLSearchParams(locationSearch.value)
  const explicitView = params.get('view')
  if (explicitView === 'catalog' || explicitView === 'table') return 'catalog'
  const catalogQueryKeys = ['q', 'family', 'style', 'status', 'portfolio', 'evaluation_window', 'favorites', 'page']
  return catalogQueryKeys.some((key) => Boolean(params.get(key))) ? 'catalog' : 'workbench'
})

watch(
  () => `${route.value.workspace}:${route.value.view}:${route.value.view === 'detail' ? route.value.name : ''}`,
  () => {
    detailTitle.value = ''
  },
  { flush: 'sync' },
)

function updatePageTitle(payload: { name: string; title: string }, workspace: Workspace) {
  if (route.value.workspace !== workspace) return
  if (route.value.view === 'detail') {
    if (route.value.name !== payload.name) return
    detailTitle.value = payload.title.trim()
    return
  }
  if (workspace === 'strategies' && route.value.view === 'catalog' && strategyWorkbenchMode.value === 'workbench') {
    detailTitle.value = payload.title.trim()
  }
}

const showBreadcrumbs = computed(
  () => route.value.view === 'compare' || (route.value.workspace === 'factors' && route.value.view === 'detail'),
)

const breadcrumbs = computed(() => {
  const current = route.value
  if (current.view === 'admin' || current.view === 'codex')
    return [{ label: '研究中心', href: '/strategies' }, { label: current.view === 'admin' ? '管理后台' : '策略生产' }]
  const catalogLabel = current.workspace === 'factors' ? '因子库' : '策略研究'
  const catalogHref = current.workspace === 'factors' ? '/factors' : '/strategies'
  if (current.view === 'catalog') return [{ label: '研究中心', href: '/strategies' }, { label: catalogLabel }]
  const returnTarget = safeWorkspaceReturnTarget(current.returnTo, current.workspace)
  const parentHref =
    returnTarget &&
    [catalogHref, `${catalogHref}/`, ...(current.workspace === 'strategies' ? ['/'] : [])].includes(
      new URL(returnTarget, window.location.origin).pathname,
    )
      ? returnTarget
      : catalogHref
  return [
    { label: catalogLabel, href: parentHref },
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
  if (route.value.view === 'admin') document.title = '管理后台'
  else if (route.value.view === 'codex') document.title = '策略生产'
  else if (route.value.workspace === 'factors')
    document.title =
      route.value.view === 'catalog' ? '因子研究' : route.value.view === 'detail' ? '因子详情' : '因子对比'
  else
    document.title =
      route.value.view === 'catalog' ? '策略研究' : route.value.view === 'detail' ? '策略回测结果' : '策略对比'
  if (
    detailTitle.value &&
    (route.value.view === 'detail' ||
      (route.value.workspace === 'strategies' &&
        route.value.view === 'catalog' &&
        strategyWorkbenchMode.value === 'workbench'))
  ) {
    document.title = detailTitle.value
  }
  document.title += ' | 东吴证券'
})

function syncRoute() {
  if (/^\/codex\/?$/.test(window.location.pathname)) {
    window.history.replaceState(
      window.history.state,
      '',
      `/strategy-production${window.location.search}${window.location.hash}`,
    )
  }
  locationSearch.value = window.location.search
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
    destination.pathname === window.location.pathname &&
    destination.search === window.location.search &&
    destination.hash
  )
    return
  event.preventDefault()
  window.history.pushState(window.history.state, '', `${destination.pathname}${destination.search}${destination.hash}`)
  syncRoute()
  window.scrollTo({ top: 0 })
}

onMounted(() => {
  syncRoute()
  initTheme()
  startCacheExportTracking()
  startWorkspaceTracking()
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
      <nav class="research-workspace-switch" aria-label="研究工作区">
        <a
          href="/strategies"
          :aria-current="
            route.workspace === 'strategies' && ['catalog', 'detail'].includes(route.view) ? 'page' : undefined
          "
        >
          <LibraryBig :size="15" />策略研究
        </a>
        <a href="/strategy-production" :aria-current="route.view === 'codex' ? 'page' : undefined"
          ><Bot :size="15" />策略生产</a
        >
      </nav>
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
    <div v-if="showBreadcrumbs" class="repository-breadcrumb-strip">
      <nav class="repository-breadcrumb" aria-label="当前位置">
        <template v-for="(crumb, index) in breadcrumbs" :key="index">
          <i v-if="index" aria-hidden="true">›</i>
          <a v-if="crumb.href" :href="crumb.href">{{ crumb.label }}</a>
          <span v-else aria-current="page" :title="crumb.label">{{ crumb.label }}</span>
        </template>
      </nav>
    </div>

    <main
      class="research-shell-main"
      :class="[
        `is-${route.workspace}`,
        `is-${route.view}`,
        { 'is-workbench': route.workspace === 'strategies' && ['catalog', 'detail'].includes(route.view) },
      ]"
    >
      <AdminPage v-if="route.view === 'admin'" />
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
      <StrategyComparePage v-else-if="route.view === 'compare'" :names="route.names" :return-to="route.returnTo" />
      <StrategyResearchWorkbench
        v-else
        :strategy-name="route.view === 'detail' ? route.name : ''"
        :return-to="route.view === 'detail' ? route.returnTo : null"
        :initial-mode="strategyWorkbenchMode"
        @page-title="updatePageTitle($event, 'strategies')"
      />
      <footer class="repository-page-footer">
        <span>东吴证券 · 量化策略研究</span><span>回测结果仅供研究使用</span>
      </footer>
    </main>
  </div>
</template>

<style src="./research-workspace.css"></style>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ArrowRight, ArrowUpRight, Bookmark, CalendarDays, ChartColumn, ChevronRight, RefreshCw } from '@lucide/vue'
import { fetchLibraryCatalog } from '../../api/strategies'
import UserFacingMessage from '../../components/UserFacingMessage.vue'
import { useResearchPreferences } from '../../stores/researchPreferences'
import type { LibraryCatalogResponse } from '../../types/library'
import { deriveCatalogStatusCounts, recentValidBacktests } from '../catalog/catalogModel'
import RunSnapshot from './RunSnapshot.vue'
import CatalogCoverage from './CatalogCoverage.vue'
import { formatDateText } from '../detail/detailFormatters'

const catalog = ref<LibraryCatalogResponse | null>(null)
const loading = ref(true)
const error = ref('')
const selected = ref('')
const { favorites } = useResearchPreferences()
let request: AbortController | undefined
async function load() {
  request?.abort()
  const current = new AbortController()
  request = current
  loading.value = true
  error.value = ''
  try {
    const result = await fetchLibraryCatalog(current.signal)
    if (!current.signal.aborted) catalog.value = result
  } catch (cause) {
    if (!current.signal.aborted) error.value = cause instanceof Error ? cause.message : '策略目录暂不可用'
  } finally {
    if (!current.signal.aborted) loading.value = false
  }
}
onMounted(load)
onBeforeUnmount(() => request?.abort())
const items = computed(() => catalog.value?.items ?? [])
const counts = computed(() => deriveCatalogStatusCounts(items.value))
const recent = computed(() => recentValidBacktests(items.value, 5))
const active = computed(() => recent.value.find((item) => item.name === selected.value) ?? recent.value[0] ?? null)
const watched = computed(() => items.value.filter((item) => favorites.value.includes(item.name)))
const styles = computed(() =>
  (catalog.value?.filters.styles ?? [])
    .filter((item) => item.value !== 'all' && item.count != null)
    .sort((a, b) => (b.count ?? 0) - (a.count ?? 0) || a.label.localeCompare(b.label, 'zh-CN'))
    .slice(0, 5),
)
const available = computed(() => !loading.value && !error.value)
const detailHref = (name: string) => '/strategies/' + encodeURIComponent(name) + '?returnTo=%2F'
</script>

<template>
  <div class="overview-page">
    <header class="overview-cover">
      <div class="overview-cover-copy">
        <h1>研究总览</h1>
        <p v-if="available && catalog?.overview.latest_timestamp">
          <CalendarDays :size="15" aria-hidden="true" />最近回测 {{ formatDateText(catalog.overview.latest_timestamp) }}
        </p>
        <div class="overview-cover-actions">
          <a href="/strategies">浏览策略库<ArrowRight :size="16" /></a
          ><a href="/strategy-production">策略生产<ArrowUpRight :size="15" /></a>
        </div>
      </div>
    </header>
    <CatalogCoverage
      :total="items.length"
      :valid="counts.valid"
      :idle="counts.idle"
      :attention="counts.failed + counts.stale"
      :loading="loading"
      :unavailable="Boolean(error)"
    />
    <section v-if="error" class="overview-error" role="alert">
      <UserFacingMessage :message="error" /><button type="button" @click="load">
        <RefreshCw :size="14" />重新加载
      </button>
    </section>
    <section class="activity-section" aria-labelledby="activity-title">
      <header class="overview-section-heading">
        <h2 id="activity-title">最近回测</h2>
        <a href="/strategies?sort=updated_desc">按时间浏览<ArrowRight :size="14" /></a>
      </header>
      <div class="activity-board">
        <div class="activity-runs" role="group" aria-label="选择回测快照">
          <button
            v-for="item in available ? recent : []"
            :key="item.name"
            type="button"
            :aria-pressed="active?.name === item.name"
            @click="selected = item.name"
          >
            <span
              ><strong>{{ item.title || item.name }}</strong
              ><small
                >{{ formatDateText(item.timestamp) }}<i v-if="item.style_label"> · {{ item.style_label }}</i></small
              ></span
            ><ChevronRight :size="15" />
          </button>
          <p v-if="!available || !recent.length">
            {{ loading ? '正在读取运行记录…' : error ? '运行记录暂不可用' : '暂无带日期的有效回测' }}
          </p>
        </div>
        <RunSnapshot
          :item="active"
          :href="active ? detailHref(active.name) : ''"
          :loading="loading"
          :unavailable="Boolean(error)"
        />
      </div>
    </section>
    <div class="overview-research-lists">
      <section>
        <header class="overview-section-heading">
          <h2><Bookmark :size="17" />我的关注</h2>
          <a href="/strategies?favorites=1">查看全部<ArrowRight :size="14" /></a>
        </header>
        <ul v-if="available && watched.length" class="overview-watchlist">
          <li v-for="item in watched.slice(0, 5)" :key="item.name">
            <a :href="detailHref(item.name)"
              ><strong>{{ item.title || item.name }}</strong
              ><span>{{ item.style_label }}</span
              ><ArrowUpRight :size="14"
            /></a>
          </li>
        </ul>
        <p v-else class="overview-list-note">
          {{ loading ? '正在读取策略…' : error ? '关注策略暂不可用' : '在策略卡片上点星标，即可从这里回到档案。' }}
        </p>
      </section>
      <section>
        <header class="overview-section-heading">
          <h2><ChartColumn :size="17" />策略风格分布</h2>
          <a href="/strategies">浏览目录<ArrowRight :size="14" /></a>
        </header>
        <ul v-if="available && styles.length" class="overview-styles">
          <li v-for="style in styles" :key="style.value">
            <a :href="'/strategies?style=' + encodeURIComponent(style.value)"
              ><span>{{ style.label }}</span
              ><i aria-hidden="true"
                ><i :style="{ width: ((style.count || 0) / Math.max(1, styles[0]?.count || 0)) * 100 + '%' }"></i></i
              ><b>{{ style.count }}</b></a
            >
          </li>
        </ul>
        <p v-else class="overview-list-note">
          {{ loading ? '正在读取风格…' : error ? '风格数据暂不可用' : '暂无策略风格统计' }}
        </p>
      </section>
    </div>
  </div>
</template>

<style src="./research-overview.css"></style>

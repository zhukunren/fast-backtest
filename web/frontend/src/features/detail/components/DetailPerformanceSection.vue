<script setup lang="ts">
import { defineAsyncComponent } from 'vue'
import { Activity, ChartNoAxesCombined } from '@lucide/vue'
import CollapsiblePanel from './CollapsiblePanel.vue'
import DetailDataTable from './DetailDataTable.vue'
import DetailSectionHeader from './DetailSectionHeader.vue'
import { useDetailPageContext } from '../detailPageContext'

const DrawdownChartPanel = defineAsyncComponent(() => import('../../../components/DrawdownChartPanel.vue'))
const ReturnHeatmapPanel = defineAsyncComponent(() => import('../../../components/ReturnHeatmapPanel.vue'))
const TradeDistributionPanel = defineAsyncComponent(() => import('../../../components/TradeDistributionPanel.vue'))

const context = useDetailPageContext()
</script>

<template>
  <section
    id="performance"
    class="detail-section"
    tabindex="-1"
    aria-label="收益与风险"
  >
    <DetailSectionHeader
      title="收益与风险"
      description="区间收益、回撤路径、交易分布与风险指标。"
    >
      <template #icon><ChartNoAxesCombined :size="19" /></template>
      <template #actions>
        <span class="section-context-chip">{{ context.activeRangeOption.label }} · {{ context.visibleDateRangeText }}</span>
      </template>
    </DetailSectionHeader>

    <section class="panel performance-interval-panel performance-interval-wide">
      <header class="panel-head">
        <div>
          <h2 class="panel-title"><Activity :size="17" aria-hidden="true" />当前区间摘要</h2>
          <p class="panel-note">{{ context.visibleDateRangeText }}</p>
        </div>
        <span class="performance-interval-range">{{ context.activeRangeOption.label }}</span>
      </header>
      <div class="detail-metric-strip">
        <article v-for="item in context.performanceIntervalMetrics" :key="item.label">
          <span>{{ item.label }}</span>
          <strong :class="item.valueClass">{{ item.value }}</strong>
          <small>{{ item.note }}</small>
        </article>
      </div>
    </section>

    <div
      id="performance-distribution"
      class="detail-primary-grid performance-secondary-grid detail-subsection-anchor"
      tabindex="-1"
    >
      <DrawdownChartPanel
        :data="context.visibleNetValue"
        :baseline-value="context.activeRange === 'all' ? 1 : null"
      />

      <TradeDistributionPanel
        :trades="context.visibleTradeRecordsForDistribution"
        title="交易分布"
      />
    </div>

    <div v-if="context.isResearchMode" class="detail-drilldown-stack">
      <CollapsiblePanel
        id="performance-risk"
        class="detail-subsection-anchor"
        tabindex="-1"
        title="高级风险指标"
        summary="卡玛、索提诺、信息比率、修复期与交易质量"
        :model-value="context.expandedPanels.advancedMetrics"
        @update:model-value="context.setPanelExpanded('advancedMetrics', $event)"
      >
        <div class="detail-metric-strip performance-advanced-metrics">
          <article v-for="item in context.performanceMetricCells" :key="item.label">
            <span>{{ item.label }}</span>
            <strong :class="item.valueClass">{{ item.value }}</strong>
            <small>{{ item.note }}</small>
          </article>
        </div>
      </CollapsiblePanel>
      <CollapsiblePanel
        title="评分拆解"
        :summary="context.scoreDetailsSummary"
        :model-value="context.expandedPanels.scoreDetails"
        @update:model-value="context.setPanelExpanded('scoreDetails', $event)"
      >
        <div class="detail-subsection single-subsection">
          <div class="detail-subsection-head">
            <span class="panel-note">评分由收益、回撤、稳定性、交易质量、样本质量与市场状态稳健性加权生成。</span>
          </div>
          <DetailDataTable
            :columns="context.scoreComponentColumns"
            :rows="context.scoreComponentRows"
            empty-text="暂无评分拆解。"
            aria-label="评分拆解"
            sortable
            sticky-first-column
            compact
          />
        </div>
      </CollapsiblePanel>

      <CollapsiblePanel
        id="performance-cycles"
        class="detail-subsection-anchor"
        tabindex="-1"
        title="收益热力图"
        :summary="context.returnHeatmapSummary"
        :model-value="context.expandedPanels.returnHeatmap"
        @update:model-value="context.setPanelExpanded('returnHeatmap', $event)"
      >
        <ReturnHeatmapPanel
          :data="context.visibleNetValue"
          :baseline-value="context.activeRange === 'all' ? 1 : null"
          embedded
        />
      </CollapsiblePanel>

      <CollapsiblePanel
        title="市场状态切片"
        :summary="context.marketStateSummary"
        :model-value="context.expandedPanels.marketState"
        @update:model-value="context.setPanelExpanded('marketState', $event)"
      >
        <div class="detail-subsection single-subsection">
          <div class="detail-subsection-head">
            <span class="panel-note">按基准 20 日趋势切分上涨市、震荡市、下跌市；基准缺失时使用策略净值代用。</span>
          </div>
          <DetailDataTable
            :columns="context.marketStateColumns"
            :rows="context.marketStateRows"
            empty-text="暂无市场状态切片。"
            aria-label="市场状态切片"
            sortable
            sticky-first-column
            compact
          />
        </div>
      </CollapsiblePanel>

      <CollapsiblePanel
        title="年度表现"
        :summary="context.yearlyPerformanceSummary"
        :model-value="context.expandedPanels.yearlyPerformance"
        @update:model-value="context.setPanelExpanded('yearlyPerformance', $event)"
      >
        <div class="detail-subsection single-subsection">
          <div class="detail-subsection-head">
            <span class="panel-note">按净值点所在年度汇总收益、回撤和涨跌日数。</span>
          </div>
          <DetailDataTable
            :columns="context.researchYearlyColumns"
            :rows="context.researchYearlyRows"
            empty-text="暂无可展示的年度表现。"
            aria-label="年度表现"
            sortable
            sticky-first-column
            compact
          />
        </div>
      </CollapsiblePanel>
    </div>
  </section>
</template>

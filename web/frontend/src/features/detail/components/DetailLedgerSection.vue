<script setup lang="ts">
import { ref, watch } from 'vue'
import { Download, RefreshCw, Search } from '@lucide/vue'
import PanelSummaryCard from '../../../components/PanelSummaryCard.vue'
import DetailDataTable from './DetailDataTable.vue'
import { useDetailPageContext } from '../detailPageContext'

const context = useDetailPageContext()
const ledgerView = ref<'executions' | 'orders'>(context.expandedPanels.orderRecords ? 'orders' : 'executions')
function selectLedger(value: 'executions' | 'orders') {
  ledgerView.value = value
  context.setPanelExpanded('executionRecords', value === 'executions')
  context.setPanelExpanded('orderRecords', value === 'orders')
}
watch(
  () => context.expandedPanels.executionRecords,
  (value) => {
    if (value && ledgerView.value !== 'executions') selectLedger('executions')
  },
)
watch(
  () => context.expandedPanels.orderRecords,
  (value) => {
    if (value && ledgerView.value !== 'orders') selectLedger('orders')
  },
)
</script>

<template>
  <section id="details" class="detail-section ledger-reading-section" tabindex="-1" aria-label="成交账单">
    <div v-if="context.fullTradesLoading || !context.fullTradesLoaded" class="overview-holdings-loading">
      <span v-if="context.fullTradesLoading" class="strategy-data-spinner"></span
      ><span>{{ context.fullDataError || '正在载入交易记录…' }}</span
      ><button v-if="context.fullDataError" class="secondary-btn" @click="context.ensureFullDataForSection('details')">
        <RefreshCw :size="14" />重试
      </button>
    </div>
    <div
      v-else-if="!context.executionRows.length && !context.orderRows.length"
      id="details-summary"
      class="empty-state compact-empty-state"
    >
      当前策略没有可用的逐笔成交或订单记录。
    </div>
    <template v-else>
      <section id="details-summary" class="ledger-summary-panel" aria-label="交易概览">
        <div class="detail-metric-strip">
          <PanelSummaryCard
            v-for="card in context.ledgerSummaryCards"
            :key="card.label"
            :label="card.label"
            :value="card.value"
          />
        </div>
      </section>
      <div class="ledger-view-heading">
        <div class="ledger-view-tabs" role="tablist" aria-label="账本类型">
          <button role="tab" :aria-selected="ledgerView === 'executions'" @click="selectLedger('executions')">
            逐笔成交 <span>{{ context.executionRows.length }}</span></button
          ><button role="tab" :aria-selected="ledgerView === 'orders'" @click="selectLedger('orders')">
            订单流水 <span>{{ context.orderRows.length }}</span>
          </button>
        </div>
        <span>{{ context.ledgerDateRangeText }}</span>
      </div>
      <section
        v-show="ledgerView === 'executions'"
        id="details-executions"
        class="ledger-table-region"
        tabindex="-1"
        aria-label="逐笔成交记录"
      >
        <div class="ledger-toolbar">
          <label class="ledger-search-control"
            ><Search :size="14" /><input
              v-model="context.executionSearch"
              type="search"
              placeholder="搜索日期、代码、方向或状态"
              aria-label="搜索逐笔成交" /></label
          ><span>{{ context.executionPanelSummary }}</span
          ><button
            class="secondary-btn"
            title="导出当前筛选结果"
            :disabled="!context.canExportExecutionCsv"
            @click="context.exportExecutionRecordsCsv"
          >
            <Download :size="13" />导出 CSV
          </button>
        </div>
        <DetailDataTable
          stock-source="trades"
          :columns="context.executionColumns"
          :rows="context.filteredExecutionRows"
          :empty-text="context.executionRows.length ? '当前搜索没有匹配的逐笔成交记录。' : '暂无逐笔成交记录。'"
          :page-size="context.ledgerPageSize"
          aria-label="逐笔成交"
          sortable
          column-chooser
          sticky-first-column
        />
      </section>
      <section
        v-show="ledgerView === 'orders'"
        id="details-orders"
        class="ledger-table-region"
        tabindex="-1"
        aria-label="订单流水记录"
      >
        <div class="ledger-toolbar">
          <label class="ledger-search-control"
            ><Search :size="14" /><input
              v-model="context.orderSearch"
              type="search"
              placeholder="搜索日期、代码、方向或状态"
              aria-label="搜索订单流水" /></label
          ><span>{{ context.orderPanelSummary }}</span
          ><button
            class="secondary-btn"
            title="导出当前筛选结果"
            :disabled="!context.canExportOrderCsv"
            @click="context.exportOrderRecordsCsv"
          >
            <Download :size="13" />导出 CSV
          </button>
        </div>
        <DetailDataTable
          stock-source="trades"
          :columns="context.orderColumns"
          :rows="context.filteredOrderRows"
          :empty-text="context.orderRows.length ? '当前搜索没有匹配的订单流水。' : '当前策略没有订单流水数据。'"
          :page-size="context.ledgerPageSize"
          aria-label="订单流水"
          sortable
          column-chooser
          sticky-first-column
        />
      </section>
    </template>
  </section>
</template>

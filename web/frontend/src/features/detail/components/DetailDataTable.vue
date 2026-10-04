<script setup lang="ts">
import type { TableRow } from '../../../types/library'
import { inject } from 'vue'
import { STOCK_DRILLDOWN, stockSymbol, type StockSource } from '../stockDrilldown'
import DataTable from '../../../components/DataTable.vue'
import { detailTableCellPresentation } from '../tradingTablePresentation'

interface DetailDataTableColumn {
  key: string
  label: string
  align?: 'left' | 'center' | 'right'
  minWidth?: number | string
  sortable?: boolean
  defaultVisible?: boolean
}

defineOptions({ inheritAttrs: false })

defineProps<{
  columns: DetailDataTableColumn[]
  rows: TableRow[]
  stockSource?: StockSource
}>()
const openStock = inject(STOCK_DRILLDOWN, null)
</script>

<template>
  <DataTable v-bind="$attrs" :columns="columns" :rows="rows" :cell-presentation="detailTableCellPresentation">
    <template #cell="{ column, row, value }">
      <button
        v-if="openStock && stockSource && stockSymbol(column, value)"
        class="stock-drilldown-link"
        type="button"
        :aria-label="`查看 ${stockSymbol(column, value)} K线与成交`"
        @click="openStock(stockSymbol(column, value), row, stockSource)"
      >
        {{ value }}<span aria-hidden="true">↗</span>
      </button>
      <span
        v-else-if="detailTableCellPresentation(column, value, row)?.badgeClass"
        class="trade-tag"
        :class="detailTableCellPresentation(column, value, row)?.badgeClass"
        >{{ value ?? '-' }}</span
      >
      <span v-else>{{
        value == null || value === '' ? '-' : typeof value === 'boolean' ? (value ? '是' : '否') : value
      }}</span>
    </template>
  </DataTable>
</template>

<style scoped>
.stock-drilldown-link {
  border: 0;
  padding: 3px 0;
  background: transparent;
  color: var(--ui-primary);
  font: inherit;
  cursor: pointer;
  text-align: left;
  text-underline-offset: 3px;
}
.stock-drilldown-link span {
  margin-left: 6px;
  opacity: 0.5;
}
.stock-drilldown-link:hover {
  text-decoration: underline;
}
.stock-drilldown-link:focus-visible {
  outline: 2px solid var(--ui-primary);
  outline-offset: 3px;
  border-radius: 2px;
}
</style>

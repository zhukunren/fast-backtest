<script setup lang="ts">
import type { TableRow, TableValue } from '../types/library'

interface DataTableColumn {
  key: string
  label: string
  align?: 'left' | 'center' | 'right'
}

const props = withDefaults(defineProps<{
  columns: DataTableColumn[]
  rows: TableRow[]
  emptyText?: string
  compact?: boolean
}>(), {
  emptyText: '暂无数据',
  compact: false,
})

function formatCell(value: TableValue): string {
  if (value == null || value === '') return '-'
  if (typeof value === 'boolean') return value ? '是' : '否'
  return String(value)
}

function cellClass(column: DataTableColumn): string {
  if (column.align === 'center') return 'align-center'
  if (column.align === 'right') return 'align-right'
  return 'align-left'
}

function resolveBadgeClass(column: DataTableColumn, value: TableValue): string {
  const label = String(column.label || column.key || '').trim()
  const text = String(value || '').trim()
  if (!text || text === '-') return ''

  if (label === '方向') {
    if (text === '买入') return 'buy'
    if (text === '卖出') return 'sell'
    return ''
  }
  if (label === '来源') {
    return text === '风控' ? 'risk' : 'strategy'
  }
  if (label === '状态') {
    if (text === '已成交') return 'order-filled'
    if (text === '已拒绝') return 'order-rejected'
    if (text === '已跳过') return 'order-skipped'
    if (text === '已取消') return 'order-cancelled'
    return 'state-normal'
  }
  if (label === '风控原因') {
    return text.includes('恢复') ? 'risk-recover' : 'risk-trigger'
  }
  if (label === '价格类型') {
    if (text === 'open') return 'price-open'
    if (text === 'close') return 'price-close'
    return 'state-normal'
  }
  if (label === '净值风控' || label === '回撤风控') {
    if (text === 'WARNING') return 'state-warning'
    if (text === 'DANGER') return 'state-danger'
    if (text === 'LOCK') return 'state-lock'
    return 'state-normal'
  }
  if (label === '原仓位' || label === '目标仓位' || label === '仓位') {
    return 'ratio'
  }
  return ''
}

function parseSignedValue(value: TableValue): number | null {
  if (typeof value === 'number') {
    return Number.isFinite(value) ? value : null
  }
  const text = String(value || '').trim()
  if (!text || text === '-') return null
  const normalized = text.replaceAll(',', '').replace('%', '')
  const parsed = Number(normalized)
  return Number.isFinite(parsed) ? parsed : null
}

function isProfitLossColumn(column: DataTableColumn): boolean {
  const label = String(column.label || column.key || '').trim().toLowerCase()
  return label.includes('盈亏')
    || label.includes('收益率')
    || label.includes('收益')
    || label.includes('return')
    || label.includes('profit')
    || label.includes('pnl')
}

function valueStateClass(column: DataTableColumn, value: TableValue): string {
  if (!isProfitLossColumn(column)) return ''
  const numeric = parseSignedValue(value)
  if (numeric == null) return ''
  if (numeric > 0) return 'trade-profit'
  if (numeric < 0) return 'trade-loss'
  return 'trade-neutral'
}
</script>

<template>
  <div v-if="!rows.length" class="empty-state data-table-empty">{{ emptyText }}</div>
  <div v-else class="data-table-wrap" :class="{ compact }">
    <table class="data-table">
      <thead>
        <tr>
          <th
            v-for="column in columns"
            :key="column.key"
            :class="cellClass(column)"
          >
            {{ column.label }}
          </th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(row, rowIndex) in rows" :key="rowIndex">
          <td
            v-for="column in columns"
            :key="column.key"
            :class="[cellClass(column), valueStateClass(column, row[column.key])]"
            :data-label="column.label"
          >
            <span
              v-if="resolveBadgeClass(column, row[column.key])"
              class="trade-tag"
              :class="resolveBadgeClass(column, row[column.key])"
            >
              {{ formatCell(row[column.key]) }}
            </span>
            <span v-else>{{ formatCell(row[column.key]) }}</span>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

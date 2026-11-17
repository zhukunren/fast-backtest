<script setup lang="ts">
import { computed } from 'vue'
import { ChevronDown, LockKeyhole } from '@lucide/vue'
import type { Run } from './codexTypes'
import { runPresentation, type InputPolicy } from './codexPolicies'
const props = defineProps<{
  request: Run['request']
  modeLabel: string
  engineLabel: string
  inputPolicy?: InputPolicy
}>()
const mode = computed(() => props.request.run_mode || 'curve')
const presentation = computed(() => runPresentation(props.request, props.inputPolicy))
const fixed = computed(() => presentation.value.kind === 'fixed_weights')
const dynamic = computed(() => presentation.value.kind === 'target_weights')
const frequencyLabels: Record<string, string> = {
  daily: '每天',
  week_start: '周初',
  week_end: '周末决策',
  month_start: '月初',
  month_end: '月末决策',
}
function date(value: string) {
  return /^\d{8}$/.test(value)
    ? `${value.slice(0, 4)}.${value.slice(4, 6)}.${value.slice(6)}`
    : value.replaceAll('-', '.')
}
function percent(value?: number | null) {
  return typeof value === 'number' && Number.isFinite(value) ? `${Number((value * 100).toFixed(2))}%` : '未设置'
}
</script>
<template>
  <details class="production-brief" aria-label="生产配置概览">
    <summary>
      <LockKeyhole :size="14" /><span>当前任务条件</span><small>已固定</small><ChevronDown :size="15" />
    </summary>
    <div class="brief-body">
      <div class="brief-requirement">
        <h3>策略要求</h3>
        <p>{{ request.requirement || '按固定股票权重进行组合回测。' }}</p>
      </div>
      <dl>
        <div>
          <dt>回测区间</dt>
          <dd>{{ date(request.start_date) }} — {{ date(request.end_date) }}</dd>
        </div>
        <div>
          <dt>运行模式</dt>
          <dd>{{ modeLabel }}</dd>
        </div>
        <template v-if="mode !== 'single'">
          <div>
            <dt>组合方式</dt>
            <dd>{{ engineLabel }}</dd>
          </div>
          <template v-if="dynamic">
            <div>
              <dt>目标仓位 / 持仓上限</dt>
              <dd>{{ percent(request.target_exposure) }} / {{ request.max_positions ?? '—' }} 只</dd>
            </div>
          </template>
          <div v-else-if="fixed">
            <dt>固定股票权重</dt>
            <dd>
              <span v-for="(weight, symbol) in request.target_weights" :key="symbol" class="weight-item"
                >{{ symbol }} · {{ percent(weight) }}</span
              >
            </dd>
          </div>
          <div v-else-if="presentation.kind === 'slots'">
            <dt>组合 / 每组持仓</dt>
            <dd>{{ request.portfolio_num_j ?? '—' }} 组 × {{ request.portfolio_num_i ?? '—' }} 只</dd>
          </div>
          <div v-else>
            <dt>持仓配置</dt>
            <dd>历史记录未披露</dd>
          </div>
          <div v-if="fixed || dynamic">
            <dt>调仓频率</dt>
            <dd>{{ frequencyLabels[request.rebalance_frequency || ''] || '—' }}</dd>
          </div>
        </template>
        <div v-else>
          <dt>股票代码</dt>
          <dd>{{ request.single_stock_code || '—' }}</dd>
        </div>
        <template v-if="mode === 'curve'">
          <div>
            <dt>累计收益下限</dt>
            <dd>{{ percent(request.min_return) }}</dd>
          </div>
          <div>
            <dt>最大回撤上限</dt>
            <dd>{{ percent(request.max_drawdown) }}</dd>
          </div>
        </template>
        <div v-if="presentation.showWinRate && request.min_win_rate != null">
          <dt>实际交易胜率下限</dt>
          <dd>{{ percent(request.min_win_rate) }}</dd>
        </div>
        <div>
          <dt>有效回测上限</dt>
          <dd>{{ request.iterations ?? '—' }} 次</dd>
        </div>
      </dl>
    </div>
    <p class="brief-note">条件在本次任务中保持固定。可复用条件新建任务后调整。</p>
  </details>
</template>
<style scoped>
.production-brief {
  border: 1px solid var(--ui-border);
  border-radius: 8px;
  background: var(--ui-surface-subtle);
}
summary {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 14px 16px;
  color: var(--ui-text);
  font-size: 12px;
  cursor: pointer;
  list-style: none;
}
summary::-webkit-details-marker {
  display: none;
}
summary small {
  margin-left: auto;
  padding: 2px 5px;
  border-radius: 4px;
  background: var(--ui-surface);
  color: var(--ui-text-muted);
  font-size: 11px;
}
.production-brief[open] summary > svg:last-child {
  transform: rotate(180deg);
}
.brief-body {
  padding: 0 16px 16px;
}
.brief-requirement {
  padding-bottom: 16px;
  margin-bottom: 16px;
  border-bottom: 1px solid var(--ui-border);
}
.brief-requirement h3 {
  margin: 0 0 8px;
  color: var(--ui-text-faint);
  font-size: 12px;
  font-weight: 400;
}
.brief-requirement p {
  max-height: 180px;
  overflow-y: auto;
  margin: 0;
  font-size: 13px;
  line-height: 1.8;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.brief-note {
  margin: 0;
  padding: 0 16px 16px;
  color: var(--ui-text-faint);
  font-size: 11px;
  line-height: 1.8;
}
dl {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 18px 24px;
  margin: 0;
  font-size: 12px;
}
dl > div {
  min-width: 0;
}
dt {
  color: var(--ui-text-faint);
  margin-bottom: 7px;
}
dd {
  margin: 0;
  line-height: 1.7;
  overflow-wrap: anywhere;
  font-variant-numeric: tabular-nums;
}
.weight-item {
  display: block;
}
summary:focus-visible {
  outline: 2px solid var(--codex-brand);
  outline-offset: 3px;
}
@media (max-width: 1100px) {
  dl {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 480px) {
  dl {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>

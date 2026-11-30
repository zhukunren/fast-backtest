<script setup lang="ts">
import type { FactorDailyRecord } from '../../../types/factors'
import { FACTOR_SERIES_COLORS } from '../factorPresentation'
import FactorSeriesChart from './FactorSeriesChart.vue'

defineProps<{
  series: Array<{ name: string; title: string; records: FactorDailyRecord[] }>
  horizon: number | null
}>()
</script>

<template>
  <div class="factor-comparison-figure">
    <ul class="factor-chart-legend" aria-label="因子色标">
      <li v-for="(factor, index) in series" :key="factor.name">
        <i :style="{ background: FACTOR_SERIES_COLORS[index % FACTOR_SERIES_COLORS.length] }" aria-hidden="true" />{{
          factor.title
        }}
      </li>
    </ul>
    <FactorSeriesChart
      :comparison-series="series"
      :horizon="horizon"
      :label="`${horizon ?? '未选择'} 日各因子每日 RankIC，共享日期轴与数值刻度；缺失值保留断点`"
    />
    <p class="factor-analysis-note">
      各因子使用同一 {{ horizon ?? '未选择' }} 日标签周期；日期取实际记录并集，缺失记录保留断点，不补零或插值。
    </p>
  </div>
</template>

<script setup lang="ts">
import {
  Activity,
  BadgeCheck,
  ChartNoAxesCombined,
  ChevronRight,
  CircleCheck,
  CircleDollarSign,
  Info,
  ListChecks,
  Route,
  ReceiptText,
  ShieldCheck,
  Target,
  TriangleAlert,
  WalletCards,
} from '@lucide/vue'
import DetailSectionHeader from './DetailSectionHeader.vue'
import StrategyConditionTree from './StrategyConditionTree.vue'
import { useDetailPageContext } from '../detailPageContext'

const context = useDetailPageContext()
</script>

<template>
  <section class="detail-section analysis-panel" aria-label="决策总览研究摘要">
    <DetailSectionHeader
      title="决策总览"
      description="全周期研究质量、市场适应性与当前执行状态。"
    >
      <template #icon><Activity :size="19" /></template>
    </DetailSectionHeader>

    <section
      v-if="context.strategyLogicItems.length"
      id="overview-rules"
      class="panel strategy-logic-panel strategy-rules-panel detail-subsection-anchor"
      tabindex="-1"
      aria-labelledby="strategy-logic-title"
    >
      <header class="panel-head">
        <div>
          <h2 id="strategy-logic-title" class="panel-title"><ListChecks :size="17" aria-hidden="true" />交易规则说明</h2>
          <p class="panel-note">按实际交易顺序阅读：何时观察、如何入选、买哪些、何时成交、什么情况退出。</p>
        </div>
      </header>

      <section class="trade-workflow" aria-labelledby="trade-workflow-title">
        <header class="trade-workflow-head">
          <div>
            <h3 id="trade-workflow-title"><Route :size="16" aria-hidden="true" />一笔交易如何发生</h3>
            <p>先看流程，再到下方完整规则核对每个阈值。</p>
          </div>
        </header>
        <ol class="trade-workflow-steps">
          <li v-for="step in context.strategyTradeWorkflow.steps" :key="step.key" :class="`workflow-step-${step.key}`">
            <span class="trade-workflow-number">{{ step.number }}</span>
            <div>
              <small>{{ step.label }}</small>
              <h4>{{ step.title }}</h4>
              <ul>
                <li v-for="(item, index) in step.items" :key="`${step.key}-${index}-${item}`">{{ item }}</li>
              </ul>
            </div>
          </li>
        </ol>
      </section>

      <section v-if="context.strategyTradeWorkflow.exitGroups.length" class="exit-rule-summary" aria-labelledby="exit-rule-summary-title">
        <header class="exit-rule-summary-head">
          <div>
            <h3 id="exit-rule-summary-title"><Target :size="16" aria-hidden="true" />退出规则拆解</h3>
            <p>{{ context.strategyTradeWorkflow.priorityNote }}</p>
          </div>
        </header>
        <div class="exit-rule-grid">
          <article
            v-for="group in context.strategyTradeWorkflow.exitGroups"
            :key="group.key"
            class="exit-rule-group"
            :class="`is-${group.tone}`"
          >
            <h4>{{ group.label }}</h4>
            <ul>
              <li v-for="(item, index) in group.items" :key="`${group.key}-${index}-${item}`">{{ item }}</li>
            </ul>
          </article>
        </div>
      </section>

      <header class="complete-rules-head">
        <div>
          <h3>完整条件与阈值</h3>
          <p>“同时满足”必须全部成立；“任一满足”只需其中一个分支成立。</p>
        </div>
      </header>
      <dl class="strategy-logic-list">
        <div
          v-for="item in context.strategyLogicItems"
          :key="item.key"
          class="strategy-logic-item"
          :class="`strategy-logic-item-${item.key}`"
        >
          <dt>
            <CircleDollarSign v-if="item.key === 'buy'" :size="15" aria-hidden="true" />
            <ReceiptText v-else-if="item.key === 'sell'" :size="15" aria-hidden="true" />
            <Activity v-else-if="item.key === 'timing'" :size="15" aria-hidden="true" />
            <ShieldCheck v-else :size="15" aria-hidden="true" />
            {{ item.label }}
          </dt>
          <dd>
            <ul v-if="item.rules.length" class="strategy-rule-list">
              <StrategyConditionTree
                v-for="(rule, index) in item.rules"
                :key="`${item.key}-${index}-${rule.label || rule.text || rule.operator || 'condition'}`"
                :node="rule"
              />
            </ul>
            <span v-else>{{ item.value }}</span>
          </dd>
          <small v-if="item.note" class="strategy-logic-note">{{ item.note }}</small>
        </div>
      </dl>

      <section v-if="context.executionConstraintGroups.length" class="execution-constraints" aria-labelledby="execution-constraints-title">
        <header class="execution-constraints-head">
          <div>
            <h3 id="execution-constraints-title">执行约束</h3>
            <p>股票池、候选排序、仓位、成交假设和所需行情数据单独列出。</p>
          </div>
        </header>
        <div class="execution-constraint-grid">
          <article v-for="group in context.executionConstraintGroups" :key="group.key" class="execution-constraint-group">
            <h4>{{ group.label }}</h4>
            <ul>
              <li v-for="(item, index) in group.items" :key="`${group.key}-${index}-${item}`">{{ item }}</li>
            </ul>
          </article>
        </div>
      </section>

      <section v-if="context.strategyIndicators.length" class="strategy-indicators" aria-labelledby="strategy-indicators-title">
        <header class="strategy-indicators-head">
          <div>
            <h3 id="strategy-indicators-title">指标计算公式</h3>
            <p>按本策略源码的实际计算口径列示，用于复算条件和候选排序。</p>
          </div>
        </header>
        <div class="strategy-indicator-list">
          <article v-for="indicator in context.strategyIndicators" :key="indicator.name" class="strategy-indicator-item">
            <header>
              <h4>{{ indicator.name }}</h4>
              <p v-if="indicator.purpose">{{ indicator.purpose }}</p>
            </header>
            <div class="strategy-indicator-formula" aria-label="计算公式">
              <strong>计算公式</strong>
              <code v-for="line in indicator.formula" :key="line">{{ line }}</code>
            </div>
            <dl>
              <div v-if="indicator.variables?.length">
                <dt>变量定义</dt>
                <dd><ul><li v-for="line in indicator.variables" :key="line">{{ line }}</li></ul></dd>
              </div>
              <div v-if="indicator.parameters?.length">
                <dt>参数口径</dt>
                <dd><ul><li v-for="line in indicator.parameters" :key="line">{{ line }}</li></ul></dd>
              </div>
              <div v-if="indicator.usage?.length">
                <dt>本策略用途</dt>
                <dd><ul><li v-for="line in indicator.usage" :key="line">{{ line }}</li></ul></dd>
              </div>
              <div v-if="indicator.notes?.length">
                <dt>注意事项</dt>
                <dd><ul><li v-for="line in indicator.notes" :key="line">{{ line }}</li></ul></dd>
              </div>
            </dl>
          </article>
        </div>
      </section>

      <footer
        class="strategy-rule-provenance"
        :class="`is-${context.strategyRuleProvenance.status}`"
        aria-label="策略规则来源"
      >
        <CircleCheck v-if="context.strategyRuleProvenance.status === 'verified'" :size="16" aria-hidden="true" />
        <TriangleAlert v-else :size="16" aria-hidden="true" />
        <span>
          规则可信度：{{ context.strategyRuleProvenance.statusLabel }} · 来源 {{ context.strategyRuleProvenance.label }}
          <template v-if="context.strategyRuleProvenance.sourceFile !== '-'">
            · 对应策略文件 {{ context.strategyRuleProvenance.sourceFile }}
          </template>
        </span>
      </footer>
    </section>

    <div class="detail-primary-grid">
      <section class="panel risk-card insight-panel overview-risk-panel detail-grid-wide">
        <header class="panel-head">
          <div>
            <h2 class="panel-title"><ShieldCheck :size="18" aria-hidden="true" />研究质量与风险</h2>
            <p class="panel-note">基于全周期样本质量、交易表现与风险标签。</p>
          </div>
        </header>

        <div v-if="context.analysis" class="research-panel-body">
          <div class="risk-score-row">
            <div>
              <strong :class="context.researchScoreClass">{{ context.formatPlainNumber(context.researchScore?.value, 1) }}</strong>
              <span>研究评分</span>
            </div>
            <div>
              <strong :class="context.researchScoreClass">{{ context.researchScore?.grade || '-' }}</strong>
              <span>研究评级</span>
            </div>
          </div>

          <dl class="risk-fact-grid">
            <div v-for="item in context.researchFactCards" :key="item.label">
              <dt>{{ item.label }}</dt>
              <dd>{{ item.value }}</dd>
            </div>
          </dl>

          <div class="risk-diagnostic-block">
            <h3>诊断</h3>
            <div class="risk-diagnostic-list">
              <div
                v-for="item in context.displayResearchDiagnostics"
                :key="item.code"
                :class="`diagnostic-${item.severity || 'info'}`"
              >
                <TriangleAlert v-if="item.severity === 'danger' || item.severity === 'warning'" :size="16" aria-hidden="true" />
                <Info v-else :size="16" aria-hidden="true" />
                <span>{{ item.label }}</span>
              </div>
              <div v-for="item in context.researchWarnings" :key="item.code" class="diagnostic-info">
                <Info :size="16" aria-hidden="true" />
                <span>{{ item.label }}</span>
              </div>
              <div v-if="!context.displayResearchDiagnostics.length && !context.researchWarnings.length" class="diagnostic-ok">
                <BadgeCheck :size="16" aria-hidden="true" />
                <span>暂无显著风险标签</span>
              </div>
              <div class="diagnostic-ok">
                <CircleCheck :size="16" aria-hidden="true" />
                <span>样本数量 {{ context.analysis.sample_quality?.date_count ? '可用' : '待补充' }}</span>
              </div>
            </div>
          </div>

        </div>
        <div v-else class="empty-state detail-page-feedback">
          暂无研究分析缓存，请确认策略已完成回测并生成有效净值曲线。
        </div>
      </section>

      <section class="panel overview-regime-panel">
        <header class="panel-head">
          <div>
            <h2 class="panel-title"><ChartNoAxesCombined :size="17" aria-hidden="true" />市场适应性</h2>
            <p class="panel-note">全周期按市场状态拆分收益、超额与回撤。</p>
          </div>
        </header>
        <div v-if="context.marketStateBars.length" class="overview-regime-list">
          <article v-for="item in context.marketStateBars" :key="item.label" class="overview-regime-row">
            <div class="overview-regime-heading">
              <span><i :class="`is-${item.tone}`"></i>{{ item.label }}</span>
              <small>{{ item.dayCount }} 天 · {{ item.percentage.toFixed(1) }}%</small>
            </div>
            <dl class="overview-regime-metrics">
              <div>
                <dt>策略收益</dt>
                <dd :class="context.metricTrendClass(item.returnValue)">{{ item.returnText }}</dd>
              </div>
              <div>
                <dt>超额收益</dt>
                <dd>{{ item.excessReturnText }}</dd>
              </div>
              <div>
                <dt>最大回撤</dt>
                <dd class="metric-down">{{ item.maxDrawdownText }}</dd>
              </div>
            </dl>
            <div class="overview-regime-track" aria-hidden="true">
              <i :class="`is-${item.tone}`" :style="{ width: `${item.percentage}%` }"></i>
            </div>
          </article>
        </div>
        <div v-else class="empty-state detail-page-feedback">暂无市场状态切片。</div>
      </section>

      <section class="panel overview-execution-panel">
        <header class="panel-head">
          <div>
            <h2 class="panel-title"><Activity :size="17" aria-hidden="true" />当前执行状态</h2>
            <p class="panel-note">最新真实持仓日与最近一次买卖信号。</p>
          </div>
          <span class="overview-execution-state" :class="context.overviewExecutionState.tone">
            {{ context.overviewExecutionState.label }}
          </span>
        </header>
        <div v-if="context.supportingDataLoading" class="overview-holdings-loading">
          <span class="strategy-data-spinner" aria-hidden="true"></span>正在载入执行状态...
        </div>
        <template v-else>
          <div class="overview-execution-facts">
            <article v-for="fact in context.overviewExecutionFacts" :key="fact.label">
              <span>{{ fact.label }}</span>
              <strong :class="fact.valueClass">{{ fact.value }}</strong>
            </article>
          </div>
          <div v-if="context.latestSignalData.missingCode" class="overview-execution-note">
            交易记录缺少股票代码列，无法汇总最近信号。
          </div>
          <div v-else class="overview-execution-signals">
            <article v-for="card in context.latestSignalCards" :key="card.label" :class="card.kind">
              <span>{{ card.label }}</span>
              <strong>{{ card.signal.date || '暂无' }}</strong>
              <small>{{ card.signal.items.slice(0, 3).map(context.formatSignalItem).join(' / ') || card.emptyText }}</small>
            </article>
          </div>
        </template>
      </section>
    </div>

    <section class="panel overview-holdings-panel overview-holdings-wide overview-exposure-snapshot">
      <header class="panel-head">
        <div>
          <h2 class="panel-title"><WalletCards :size="17" aria-hidden="true" />组合暴露快照</h2>
          <p class="panel-note">持仓日 {{ context.latestHoldingDate || '-' }} · 扫描仓位、现金与集中度，不重复完整持仓表。</p>
        </div>
        <button class="secondary-btn" type="button" @click="context.scrollToSection('holdings')">
          查看持仓暴露<ChevronRight :size="16" aria-hidden="true" />
        </button>
      </header>
      <div v-if="context.supportingDataLoading" class="overview-holdings-loading">
        <span class="strategy-data-spinner" aria-hidden="true"></span>正在载入组合暴露...
      </div>
      <div v-else class="overview-exposure-body">
        <div class="overview-exposure-facts">
          <article v-for="fact in context.overviewExposureFacts" :key="fact.label">
            <span>{{ fact.label }}</span>
            <strong>{{ fact.value }}</strong>
          </article>
        </div>
        <div v-if="context.overviewExposureRows.length" class="overview-exposure-list" aria-label="持仓权重前五">
          <article v-for="row in context.overviewExposureRows" :key="row.key">
            <div>
              <strong>{{ row.label }}</strong>
              <span>{{ context.formatPercent(row.weight) }} · {{ row.value }}</span>
            </div>
            <div class="overview-exposure-track" aria-hidden="true">
              <i :style="{ width: `${Math.min(100, row.weight * 100)}%` }"></i>
            </div>
          </article>
        </div>
        <div v-else class="empty-state detail-page-feedback">
          {{ context.latestHoldingDate ? '最新持仓日为空仓。' : '当前没有可定位的持仓交易日。' }}
        </div>
      </div>
    </section>
  </section>
</template>

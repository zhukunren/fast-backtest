<script setup lang="ts">
import { computed } from 'vue'
import { ChevronDown, Download } from '@lucide/vue'
import { useDetailPageContext } from '../detailPageContext'

const context = useDetailPageContext()
const ruleCount = computed(() =>
  context.investorConditionSections.reduce(
    (total, section) => total + section.groups.reduce((count, group) => count + group.items.length, 0),
    0,
  ),
)
</script>

<template>
  <section id="rules" class="detail-section rules-section" tabindex="-1" aria-label="规则说明">
    <header class="rule-reading-head">
      <div>
        <h2>策略逻辑</h2>
        <p
          v-if="context.strategyDescription && context.strategyDescription !== '暂无策略简介'"
          class="rule-strategy-thesis"
        >
          {{ context.strategyDescription }}
        </p>
        <p v-else>按入场与离场顺序阅读，条件与指标来自当前策略的规则说明。</p>
      </div>
      <span>{{ ruleCount }} 项条件 · {{ context.investorIndicators.length }} 项指标</span>
    </header>
    <div v-if="context.investorConditionSections.length" id="rules-conditions" class="strategy-rules-panel">
      <div class="investor-condition-grid">
        <article
          v-for="section in context.investorConditionSections"
          :key="section.key"
          class="investor-condition-section"
          :class="'is-' + section.key"
          :aria-labelledby="'investor-' + section.key + '-title'"
        >
          <header class="investor-condition-head">
            <h3 :id="'investor-' + section.key + '-title'">{{ section.label }}</h3>
            <button
              class="secondary-btn"
              :aria-label="section.key === 'buy' ? '导出买入条件' : '导出卖出条件'"
              :disabled="!section.groups.some((group) => group.items.length)"
              @click="context.exportConditionCsv(section.key)"
            >
              <Download :size="13" />CSV
            </button>
          </header>
          <p class="investor-condition-summary">{{ section.summary }}</p>
          <section v-for="group in section.groups" :key="section.key + group.title" class="investor-condition-group">
            <header>
              <h4>{{ group.title }}</h4>
              <span v-if="group.logic">{{ group.logic }}</span>
            </header>
            <ul>
              <li v-for="(item, index) in group.items" :key="index" class="investor-condition-item">
                <strong v-if="item.title">{{ item.title }}</strong>
                <p>{{ item.description }}</p>
                <small v-if="item.example">{{ item.example }}</small>
              </li>
            </ul>
          </section>
        </article>
      </div>
      <section
        v-if="context.investorIndicators.length"
        class="strategy-indicator-section"
        aria-labelledby="strategy-indicators-title"
      >
        <header class="strategy-indicator-head">
          <div>
            <h3 id="strategy-indicators-title">指标说明</h3>
            <p>展开查看计算方式、参数与规则中的作用。</p>
          </div>
          <span class="strategy-indicator-count">{{ context.investorIndicators.length }} 项</span>
        </header>
        <div class="strategy-indicator-grid">
          <details
            v-for="(indicator, index) in context.investorIndicators"
            :key="indicator.name"
            class="strategy-indicator-card"
          >
            <summary>
              <span class="indicator-order">{{ String(index + 1).padStart(2, '0') }}</span>
              <div>
                <h4>{{ indicator.name }}</h4>
                <p v-if="indicator.purpose">{{ indicator.purpose }}</p>
              </div>
              <ChevronDown :size="15" />
            </summary>
            <div class="indicator-reading-body">
              <dl class="strategy-indicator-facts">
                <div v-if="indicator.formula.length">
                  <dt>计算方式</dt>
                  <dd>
                    <code v-for="line in indicator.formula" :key="line">{{ line }}</code>
                  </dd>
                </div>
                <div v-if="indicator.variables.length">
                  <dt>变量口径</dt>
                  <dd>
                    <span v-for="line in indicator.variables" :key="line">{{ line }}</span>
                  </dd>
                </div>
                <div v-if="indicator.parameters.length">
                  <dt>参数范围</dt>
                  <dd>
                    <span v-for="line in indicator.parameters" :key="line">{{ line }}</span>
                  </dd>
                </div>
              </dl>
              <div v-if="indicator.usage.length" class="strategy-indicator-list">
                <strong>在规则中的作用</strong>
                <ul>
                  <li v-for="line in indicator.usage" :key="line">{{ line }}</li>
                </ul>
              </div>
              <div v-if="indicator.notes.length" class="strategy-indicator-list is-note">
                <strong>阅读提示</strong>
                <ul>
                  <li v-for="line in indicator.notes" :key="line">{{ line }}</li>
                </ul>
              </div>
            </div>
          </details>
        </div>
      </section>
    </div>
    <div v-else class="empty-state">暂无可展示的策略条件。</div>
  </section>
</template>

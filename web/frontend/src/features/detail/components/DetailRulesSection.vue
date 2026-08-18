<script setup lang="ts">
import { computed } from 'vue'
import { CircleDollarSign, ListChecks, ReceiptText } from '@lucide/vue'
import CollapsiblePanel from './CollapsiblePanel.vue'
import DetailSectionHeader from './DetailSectionHeader.vue'
import { useDetailPageContext } from '../detailPageContext'

const context = useDetailPageContext()

const rulesSummary = computed(() => {
  const sections = context.investorConditionSections
  const groupCount = sections.reduce((total, section) => total + section.groups.length, 0)
  const itemCount = sections.reduce(
    (total, section) => total + section.groups.reduce((sectionTotal, group) => sectionTotal + group.items.length, 0),
    0,
  )
  return sections.length ? `${groupCount} 组 · ${itemCount} 项条件` : '暂无可展示条件'
})

const ruleOverviewCards = computed(() => context.investorConditionSections.map(section => ({
  ...section,
  groupCount: section.groups.length,
  itemCount: section.groups.reduce((total, group) => total + group.items.length, 0),
})))
</script>

<template>
  <section
    id="rules"
    class="detail-section rules-section"
    tabindex="-1"
    aria-label="策略规则"
  >
    <DetailSectionHeader
      index="02"
      title="策略规则"
      description="理解策略在什么情况下入场、如何选择候选以及何时离场。"
    >
      <template #icon><ListChecks :size="19" /></template>
    </DetailSectionHeader>

    <div v-if="ruleOverviewCards.length" class="rules-overview-grid" aria-label="策略规则摘要">
      <article
        v-for="section in ruleOverviewCards"
        :key="section.key"
        class="rule-overview-card"
        :class="`is-${section.key}`"
      >
        <span class="rule-overview-icon" aria-hidden="true">
          <CircleDollarSign v-if="section.key === 'buy'" :size="19" />
          <ReceiptText v-else :size="19" />
        </span>
        <div class="rule-overview-copy">
          <h3>{{ section.label }}</h3>
          <p>{{ section.summary }}</p>
        </div>
        <dl class="rule-overview-stats">
          <div><dt>条件组</dt><dd>{{ section.groupCount }}</dd></div>
          <div><dt>规则项</dt><dd>{{ section.itemCount }}</dd></div>
        </dl>
      </article>
    </div>

    <CollapsiblePanel
      v-if="context.investorConditionSections.length"
      id="rules-conditions"
      class="detail-subsection-anchor rules-collapsible-panel"
      tabindex="-1"
      title="完整买入与卖出条件"
      :summary="rulesSummary"
      :model-value="context.expandedPanels.strategyRules"
      @update:model-value="context.setPanelExpanded('strategyRules', $event)"
    >
      <div class="strategy-rules-panel">
        <div class="investor-condition-grid">
          <article
            v-for="section in context.investorConditionSections"
            :key="section.key"
            class="investor-condition-section"
            :class="`is-${section.key}`"
            :aria-labelledby="`investor-${section.key}-title`"
          >
            <header class="investor-condition-head">
              <span class="investor-condition-icon" aria-hidden="true">
                <CircleDollarSign v-if="section.key === 'buy'" :size="18" />
                <ReceiptText v-else :size="18" />
              </span>
              <div>
                <h3 :id="`investor-${section.key}-title`">{{ section.label }}</h3>
                <p>{{ section.summary }}</p>
              </div>
            </header>

            <div class="investor-condition-groups">
              <section v-for="group in section.groups" :key="`${section.key}-${group.title}`" class="investor-condition-group">
                <header>
                  <h4>{{ group.title }}</h4>
                  <span v-if="group.logic">{{ group.logic }}</span>
                </header>
                <ul>
                  <li
                    v-for="(item, index) in group.items"
                    :key="`${group.title}-${index}-${item.title || item.description}`"
                    class="investor-condition-item"
                  >
                    <strong v-if="item.title">{{ item.title }}</strong>
                    <p>{{ item.description }}</p>
                    <small v-if="item.example">{{ item.example }}</small>
                  </li>
                </ul>
              </section>
            </div>
          </article>
        </div>
      </div>
    </CollapsiblePanel>

    <div v-else class="panel compact-empty-panel empty-state detail-page-feedback">
      暂无可展示的策略条件。
    </div>
  </section>
</template>

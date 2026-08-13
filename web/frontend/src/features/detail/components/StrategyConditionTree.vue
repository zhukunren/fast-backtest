<script setup lang="ts">
import type { StrategyConditionNode } from '../../../types/library'

defineOptions({ name: 'StrategyConditionTree' })

defineProps<{
  node: StrategyConditionNode
}>()

function operatorLabel(operator: string | undefined): string {
  if (operator === 'or') return '任一满足'
  if (operator === 'not') return '不满足'
  if (operator === 'and') return '同时满足'
  return ''
}
</script>

<template>
  <li class="strategy-condition-node">
    <div class="strategy-condition-line">
      <strong v-if="node.label" class="strategy-condition-label">{{ node.label }}</strong>
      <span v-if="node.operator" class="strategy-condition-operator">
        {{ operatorLabel(node.operator) }}
      </span>
      <span v-if="node.text" class="strategy-condition-text">{{ node.text }}</span>
    </div>
    <ul v-if="node.children?.length" class="strategy-condition-children">
      <StrategyConditionTree
        v-for="(child, index) in node.children"
        :key="`${child.label || child.text || child.operator || 'condition'}-${index}`"
        :node="child"
      />
    </ul>
  </li>
</template>

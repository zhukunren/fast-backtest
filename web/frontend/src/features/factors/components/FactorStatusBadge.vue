<script setup lang="ts">
import type { FactorClassification, FactorStatus } from '../../../types/factors'

defineProps<{
  classification: FactorClassification
  status: FactorStatus
}>()
</script>

<template>
  <span class="factor-status" :class="[`is-${classification.toLowerCase()}`, `is-${status}`]">
    {{ status === 'stale' ? 'Stale' : classification }}
  </span>
</template>

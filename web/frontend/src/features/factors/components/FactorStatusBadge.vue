<script setup lang="ts">
import type { FactorClassification, FactorStatus } from '../../../types/factors'
import { factorStatusLabel } from '../factorPresentation'

defineProps<{
  classification: FactorClassification
  status: FactorStatus
}>()
</script>

<template>
  <span class="factor-status" :class="[`is-${classification.toLowerCase()}`, `is-${status}`]">
    {{ factorStatusLabel(classification, status) }}
  </span>
</template>

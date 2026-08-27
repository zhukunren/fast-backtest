<script setup lang="ts">
import StrategyComparePage from '../compare/StrategyComparePage.vue'

defineProps<{ names: string[]; returnTo?: string | null }>()
</script>

<template><StrategyComparePage :names="names" :return-to="returnTo" /></template>

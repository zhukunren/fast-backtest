<script setup lang="ts">
import StrategyDetailPage from '../detail/StrategyDetailPage.vue'

defineProps<{ name: string }>()
</script>

<template><StrategyDetailPage :name="name" /></template>

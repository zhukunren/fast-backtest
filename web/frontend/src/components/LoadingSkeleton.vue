<script setup lang="ts">
defineProps<{
  type?: 'card' | 'list' | 'detail'
  count?: number
}>()
</script>

<template>
  <div class="skeleton-wrapper">
    <!-- 卡片骨架屏 -->
    <div v-if="type === 'card'" class="skeleton-grid">
      <div v-for="i in (count || 3)" :key="i" class="skeleton-card">
        <div class="skeleton-header">
          <div class="skeleton-title"></div>
          <div class="skeleton-badge"></div>
        </div>
        <div class="skeleton-tags">
          <div class="skeleton-tag"></div>
          <div class="skeleton-tag"></div>
          <div class="skeleton-tag"></div>
        </div>
        <div class="skeleton-chart"></div>
        <div class="skeleton-metrics">
          <div class="skeleton-metric"></div>
          <div class="skeleton-metric"></div>
          <div class="skeleton-metric"></div>
        </div>
      </div>
    </div>

    <!-- 列表骨架屏 -->
    <div v-else-if="type === 'list'" class="skeleton-list">
      <div v-for="i in (count || 5)" :key="i" class="skeleton-list-item">
        <div class="skeleton-avatar"></div>
        <div class="skeleton-content">
          <div class="skeleton-line"></div>
          <div class="skeleton-line-short"></div>
        </div>
      </div>
    </div>

    <!-- 详情页骨架屏 -->
    <div v-else-if="type === 'detail'" class="skeleton-detail">
      <div class="skeleton-detail-header">
        <div class="skeleton-title-large"></div>
        <div class="skeleton-subtitle"></div>
      </div>
      <div class="skeleton-stats-grid">
        <div v-for="i in 6" :key="i" class="skeleton-stat"></div>
      </div>
      <div class="skeleton-section">
        <div class="skeleton-section-title"></div>
        <div class="skeleton-chart-large"></div>
      </div>
    </div>

    <!-- 默认骨架屏 -->
    <div v-else class="skeleton-default">
      <div class="skeleton-line"></div>
      <div class="skeleton-line"></div>
      <div class="skeleton-line-short"></div>
    </div>
  </div>
</template>

<style scoped>
.skeleton-wrapper {
  width: 100%;
}

/* 骨架屏动画 */
@keyframes skeleton-loading {
  0% {
    background-position: 200% 0;
  }
  100% {
    background-position: -200% 0;
  }
}

.skeleton-card,
.skeleton-list-item,
.skeleton-detail-header,
.skeleton-stat,
.skeleton-section,
.skeleton-line,
.skeleton-title,
.skeleton-badge,
.skeleton-tag,
.skeleton-chart,
.skeleton-metric,
.skeleton-avatar,
.skeleton-content > div {
  background: linear-gradient(
    90deg,
    #F1F5F9 0%,
    #E2E8F0 50%,
    #F1F5F9 100%
  );
  background-size: 200% 100%;
  animation: skeleton-loading 1.5s ease-in-out infinite;
  border-radius: 12px;
}

/* 卡片骨架屏 */
.skeleton-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(360px, 1fr));
  gap: 24px;
}

.skeleton-card {
  padding: 24px;
  min-height: 400px;
}

.skeleton-header {
  display: flex;
  justify-content: space-between;
  margin-bottom: 16px;
}

.skeleton-title {
  width: 60%;
  height: 24px;
}

.skeleton-badge {
  width: 80px;
  height: 24px;
}

.skeleton-tags {
  display: flex;
  gap: 8px;
  margin-bottom: 16px;
}

.skeleton-tag {
  width: 60px;
  height: 20px;
}

.skeleton-chart {
  width: 100%;
  height: 120px;
  margin-bottom: 16px;
}

.skeleton-metrics {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
}

.skeleton-metric {
  height: 60px;
}

/* 列表骨架屏 */
.skeleton-list {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.skeleton-list-item {
  display: flex;
  gap: 16px;
  padding: 16px;
}

.skeleton-avatar {
  width: 48px;
  height: 48px;
  border-radius: 50%;
  flex-shrink: 0;
}

.skeleton-content {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.skeleton-line {
  width: 100%;
  height: 16px;
}

.skeleton-line-short {
  width: 60%;
  height: 16px;
}

/* 详情页骨架屏 */
.skeleton-detail {
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.skeleton-detail-header {
  padding: 32px;
}

.skeleton-title-large {
  width: 40%;
  height: 36px;
  margin-bottom: 12px;
  background: linear-gradient(
    90deg,
    #F1F5F9 0%,
    #E2E8F0 50%,
    #F1F5F9 100%
  );
  background-size: 200% 100%;
  animation: skeleton-loading 1.5s ease-in-out infinite;
  border-radius: 12px;
}

.skeleton-subtitle {
  width: 30%;
  height: 20px;
  background: linear-gradient(
    90deg,
    #F1F5F9 0%,
    #E2E8F0 50%,
    #F1F5F9 100%
  );
  background-size: 200% 100%;
  animation: skeleton-loading 1.5s ease-in-out infinite;
  border-radius: 12px;
}

.skeleton-stats-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 16px;
  padding: 0 32px;
}

.skeleton-stat {
  height: 80px;
}

.skeleton-section {
  padding: 32px;
}

.skeleton-section-title {
  width: 30%;
  height: 28px;
  margin-bottom: 20px;
  background: linear-gradient(
    90deg,
    #F1F5F9 0%,
    #E2E8F0 50%,
    #F1F5F9 100%
  );
  background-size: 200% 100%;
  animation: skeleton-loading 1.5s ease-in-out infinite;
  border-radius: 12px;
}

.skeleton-chart-large {
  width: 100%;
  height: 300px;
  background: linear-gradient(
    90deg,
    #F1F5F9 0%,
    #E2E8F0 50%,
    #F1F5F9 100%
  );
  background-size: 200% 100%;
  animation: skeleton-loading 1.5s ease-in-out infinite;
  border-radius: 12px;
}

/* 默认骨架屏 */
.skeleton-default {
  padding: 24px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
</style>

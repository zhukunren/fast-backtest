<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { downloadAssistantFile, type AssistantFile } from '../../../api/strategyAssistant'
const props = defineProps<{ name: string; conversationId: string; files: AssistantFile[] }>()
const summaries = computed(() =>
  props.files.filter((file) => /(^|\/)summary\.json$/.test(file.path) && file.size <= 524288),
)
interface Summary {
  status: string
  error?: string
  evidence_limits?: string
  result?: { status?: string; start?: string; end?: string }
}
const results = ref<Record<string, Summary>>({}),
  errors = ref<Record<string, string>>({}),
  loading = ref<Record<string, boolean>>({})
let epoch = 0
watch(
  () => props.conversationId,
  () => {
    epoch += 1
    results.value = {}
    errors.value = {}
    loading.value = {}
  },
)
async function load(path: string) {
  if (loading.value[path] || results.value[path]) return
  const current = epoch
  loading.value[path] = true
  delete errors.value[path]
  try {
    const blob = await downloadAssistantFile(props.name, props.conversationId, path)
    if (blob.size > 524288) throw new Error('摘要较大，请下载文件查看。')
    const result = JSON.parse(await blob.text())
    if (result?.kind !== 'diagnostic_backtest' || typeof result.status !== 'string')
      throw new Error('此文件不是诊断回测摘要，请下载查看。')
    if (current === epoch) results.value[path] = result
  } catch (reason) {
    if (current === epoch) errors.value[path] = reason instanceof Error ? reason.message : '摘要暂不可用，请重试。'
  } finally {
    if (current === epoch) loading.value[path] = false
  }
}
const labels: Record<string, string> = {
  completed: '执行完成',
  success: '执行完成',
  cached: '执行完成',
  no_signal: '未产生信号',
  failed: '执行失败',
  error: '执行失败',
  config_failed: '配置失败',
}
</script>
<template>
  <div v-if="summaries.length" class="assistant-diagnostics" aria-label="诊断回测摘要">
    <details
      v-for="(file, index) in summaries"
      :key="file.path"
      @toggle="($event.target as HTMLDetailsElement).open && load(file.path)"
    >
      <summary>诊断回测 {{ index + 1 }} · 查看摘要</summary>
      <p v-if="loading[file.path]" role="status">正在读取诊断结果…</p>
      <div v-else-if="results[file.path]">
        <strong>{{ labels[results[file.path]!.status] || '执行状态待确认' }}</strong>
        <p v-if="results[file.path]!.result?.start">
          区间：{{ results[file.path]!.result?.start }} 至 {{ results[file.path]!.result?.end }}
        </p>
        <p>
          {{
            results[file.path]!.result?.status === 'available'
              ? '已生成可用净值，详细产物可在下方下载。'
              : '未确认可用净值，请查看执行反馈。'
          }}
        </p>
        <p v-if="results[file.path]!.error">{{ results[file.path]!.error }}</p>
        <small>{{ results[file.path]!.evidence_limits || '本次诊断结果单独保存。' }}</small>
      </div>
      <p v-if="errors[file.path]" role="status">
        {{ errors[file.path] }} <button type="button" @click="load(file.path)">重试</button>
      </p>
    </details>
  </div>
</template>
<style scoped>
.assistant-diagnostics {
  margin: 8px 24px;
  max-height: 220px;
  overflow: auto;
  font-size: 13px;
}
.assistant-diagnostics details {
  padding: 10px;
  border: 1px solid var(--ui-border);
  border-radius: 6px;
  margin-bottom: 6px;
}
.assistant-diagnostics summary {
  cursor: pointer;
  color: var(--ui-primary);
}
.assistant-diagnostics p {
  margin: 7px 0;
}
.assistant-diagnostics small {
  color: var(--ui-text-muted);
}
</style>

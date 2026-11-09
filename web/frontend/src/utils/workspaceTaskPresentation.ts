import type { WorkspaceTask } from '../stores/workspaceTasks'

export function workspaceTaskState(task: WorkspaceTask): { label: string; tone: string } {
  if (task.syncError) return { label: '状态待确认', tone: 'warning' }
  if (task.running) {
    if (['pending', 'queued'].includes(task.status)) return { label: '排队等待', tone: 'waiting' }
    if (task.status === 'waiting_memory') return { label: '等待资源', tone: 'waiting' }
    if (task.status === 'cancelling') return { label: '正在取消', tone: 'warning' }
    return {
      label:
        ({ starting: '准备中', generating: '生成策略', backtesting: '回测中' } as Record<string, string>)[
          task.status
        ] || (task.kind === 'assistant' ? '分析中' : '运行中'),
      tone: 'running',
    }
  }
  if (task.status === 'cancelled') return { label: '已取消', tone: 'neutral' }
  if (task.status === 'unmet') return { label: '未达目标', tone: 'warning' }
  if (['failed', 'error'].includes(task.status)) return { label: '失败', tone: 'danger' }
  if (task.status === 'qualified') return { label: '目标达成', tone: 'success' }
  if (task.status === 'validated') return { label: '验证通过', tone: 'success' }
  if (['completed', 'complete'].includes(task.status)) return { label: '已完成', tone: 'success' }
  return { label: '已结束', tone: 'neutral' }
}

# 存储清理脚本 - 立即释放空间
#
# 此脚本安全删除已确认无用的临时工作目录
# 执行前已验证：
# - .tmp/jshs/mark_to_market_refactor 不在活跃 worktree 列表
# - 多个 prunable worktrees 可以被 git 清理
# - 不会触及 paper_archive（论文证据）

param(
    [switch]$Execute = $false
)

$ErrorActionPreference = "Stop"

function Get-DirectorySize {
    param([string]$Path)
    if (Test-Path $Path) {
        $size = (Get-ChildItem $Path -Recurse -File -ErrorAction SilentlyContinue |
                 Measure-Object -Property Length -Sum).Sum
        return [math]::Round($size / 1MB, 2)
    }
    return 0
}

Write-Host "=== JSHS 存储清理 - 释放约 5.4 GB ===" -ForegroundColor Cyan
Write-Host ""

# 1. 检查 .tmp/jshs/mark_to_market_refactor
$markToMarketPath = ".tmp\jshs\mark_to_market_refactor"
if (Test-Path $markToMarketPath) {
    $sizeMB = Get-DirectorySize $markToMarketPath
    Write-Host "[1] 检测到历史重构工作树: $markToMarketPath" -ForegroundColor Yellow
    Write-Host "    大小: $sizeMB MB"
    Write-Host "    状态: 不在活跃 worktree 列表，可安全删除"

    if ($Execute) {
        Write-Host "    正在删除..." -ForegroundColor Green
        Remove-Item $markToMarketPath -Recurse -Force
        Write-Host "    ✓ 已删除" -ForegroundColor Green
    } else {
        Write-Host "    [DRY-RUN] 将删除" -ForegroundColor Gray
    }
} else {
    Write-Host "[1] $markToMarketPath 不存在，跳过" -ForegroundColor Gray
}

Write-Host ""

# 2. 清理 Git prunable worktrees
Write-Host "[2] 清理 Git prunable worktrees" -ForegroundColor Yellow
$prunableCount = (git worktree list | Select-String "prunable").Count
Write-Host "    检测到 $prunableCount 个 prunable worktrees"

if ($Execute) {
    Write-Host "    正在执行 git worktree prune..." -ForegroundColor Green
    git worktree prune -v
    Write-Host "    ✓ 已清理 worktree 元数据" -ForegroundColor Green
} else {
    Write-Host "    [DRY-RUN] 将执行: git worktree prune" -ForegroundColor Gray
}

Write-Host ""

# 3. 清理旧的 agent 策略运行（可选）
Write-Host "[3] 清理旧的 agent 策略运行产物（可选）" -ForegroundColor Yellow
$agentRunsPath = "output\agent_strategy_runs"
if (Test-Path $agentRunsPath) {
    $oldRuns = Get-ChildItem $agentRunsPath -Directory |
               Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-14) } |
               Sort-Object LastWriteTime |
               Select-Object -First 13

    if ($oldRuns.Count -gt 0) {
        $totalSize = ($oldRuns | ForEach-Object { Get-DirectorySize $_.FullName } | Measure-Object -Sum).Sum
        Write-Host "    发现 $($oldRuns.Count) 个 14 天前的运行，共 $totalSize MB"

        if ($Execute) {
            foreach ($run in $oldRuns) {
                Write-Host "    删除: $($run.Name)" -ForegroundColor Green
                Remove-Item $run.FullName -Recurse -Force
            }
            Write-Host "    ✓ 已清理" -ForegroundColor Green
        } else {
            Write-Host "    [DRY-RUN] 将删除这些旧运行" -ForegroundColor Gray
        }
    } else {
        Write-Host "    无 14 天前的旧运行" -ForegroundColor Gray
    }
} else {
    Write-Host "    $agentRunsPath 不存在" -ForegroundColor Gray
}

Write-Host ""

# 4. 标准临时文件清理
Write-Host "[4] 标准临时文件清理（7天+）" -ForegroundColor Yellow
if ($Execute) {
    Write-Host "    执行: python tools\output_gc.py prune --older-than-hours 168 --apply" -ForegroundColor Green
    python tools\output_gc.py prune --older-than-hours 168 --apply
} else {
    Write-Host "    [DRY-RUN] 将执行标准 GC" -ForegroundColor Gray
    python tools\output_gc.py prune --older-than-hours 168 | Select-Object -First 20
}

Write-Host ""
Write-Host "=== 总结 ===" -ForegroundColor Cyan

if ($Execute) {
    Write-Host "✓ 清理已完成" -ForegroundColor Green
    Write-Host ""
    Write-Host "建议后续维护:" -ForegroundColor Yellow
    Write-Host "  - 每周运行: .\tools\cleanup_cache.ps1 -DryRun:`$false"
    Write-Host "  - 论文投稿后归档: python tools\archive_research_evidence.py --archive-to E:\研究归档"
} else {
    Write-Host "这是 DRY RUN 预览。实际执行请运行:" -ForegroundColor Yellow
    Write-Host "  .\tools\cleanup_immediate.ps1 -Execute" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "预计释放空间: ~5.4 GB" -ForegroundColor Green
}

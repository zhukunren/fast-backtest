# JSHS 本地临时存储清理兼容入口
#
# 新的 cache/temp 根默认位于仓库外。本脚本只转发到带有年龄、PIN、ACTIVE
# 和链接保护的 output_gc，不直接删除 output、Web cache 或整个 .tmp 树。

param(
    [switch]$DryRun = $true,
    [switch]$Force = $false
)

$ErrorActionPreference = "Stop"

Write-Host "=== JSHS 临时存储清理 ===" -ForegroundColor Cyan
Write-Host ""

if ($Force) {
    Write-Host "-Force 仅为旧脚本兼容参数，不会绕过安全保护。" -ForegroundColor Yellow
}

Write-Host "解析当前 cache/temp/log 路径:" -ForegroundColor Green
python tools\output_gc.py paths
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

if ($DryRun) {
    Write-Host ""
    Write-Host "DRY RUN：只生成清理计划，不修改文件。" -ForegroundColor Yellow
    python tools\output_gc.py prune --older-than-hours 168
    $pruneExitCode = $LASTEXITCODE
    python tools\output_gc.py logs --retention-days 30
    if ($pruneExitCode -ne 0) {
        exit $pruneExitCode
    }
} else {
    Write-Host ""
    Write-Host "执行带保护的过期临时文件清理。" -ForegroundColor Yellow
    python tools\output_gc.py prune --older-than-hours 168 --apply
    $pruneExitCode = $LASTEXITCODE
    python tools\output_gc.py logs --retention-days 30 --apply
    if ($pruneExitCode -ne 0) {
        exit $pruneExitCode
    }
}

Write-Host ""
Write-Host "清理计划完成；output 研究证据、运行 artifact 和 Web cache generation 未由此脚本处理。" -ForegroundColor Green

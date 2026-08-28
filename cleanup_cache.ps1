# JSHS 缓存清理脚本
# 安全清理约 9.5 GB 的缓存和临时文件

param(
    [switch]$DryRun = $true,
    [switch]$Force = $false
)

$ErrorActionPreference = "Continue"

Write-Host "=== JSHS 缓存清理工具 ===" -ForegroundColor Cyan
Write-Host ""

if ($DryRun) {
    Write-Host "🔍 DRY RUN 模式 - 只显示将要删除的内容，不实际删除" -ForegroundColor Yellow
    Write-Host "   使用 -DryRun:`$false 参数来实际执行删除" -ForegroundColor Yellow
    Write-Host ""
}

# 要清理的目录列表
$cleanupTargets = @(
    @{
        Path = "output"
        Description = "回测输出结果缓存"
        KeepLast = 3
        Type = "generations"
    },
    @{
        Path = ".tmp"
        Description = "临时文件目录"
        KeepLast = 0
        Type = "full"
    },
    @{
        Path = "_pytest_tmp"
        Description = "Pytest临时文件"
        KeepLast = 0
        Type = "full"
    },
    @{
        Path = ".tmp_compare_old_8149de11"
        Description = "旧的对比临时目录"
        KeepLast = 0
        Type = "full"
    },
    @{
        Path = ".tmp_compare_32853ad1"
        Description = "对比临时目录"
        KeepLast = 0
        Type = "full"
    },
    @{
        Path = "web\strategy_library\*\web_cache"
        Description = "Web策略缓存（27个策略）"
        KeepLast = 1
        Type = "webcache"
    }
)

$totalSizeToClean = 0
$totalFilesToClean = 0

foreach ($target in $cleanupTargets) {
    Write-Host "分析: $($target.Description)" -ForegroundColor Green
    Write-Host "  路径: $($target.Path)"

    if ($target.Type -eq "webcache") {
        # 特殊处理Web缓存
        $cacheDirs = Get-ChildItem "web\strategy_library\*\web_cache" -Directory -ErrorAction SilentlyContinue
        foreach ($cacheDir in $cacheDirs) {
            $size = (Get-ChildItem $cacheDir -Recurse -File -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum).Sum
            $fileCount = (Get-ChildItem $cacheDir -Recurse -File -ErrorAction SilentlyContinue | Measure-Object).Count

            if ($size) {
                $sizeMB = [math]::Round($size / 1MB, 2)
                Write-Host "    $($cacheDir.Parent.Name): $sizeMB MB, $fileCount 文件" -ForegroundColor Yellow
                $totalSizeToClean += $size
                $totalFilesToClean += $fileCount

                if (-not $DryRun) {
                    if ($target.KeepLast -gt 0) {
                        # 保留最新的N个generation
                        $generations = Get-ChildItem "$cacheDir\artifact_generations\*\generations\*" -Directory -ErrorAction SilentlyContinue |
                            Sort-Object LastWriteTime -Descending

                        $toDelete = $generations | Select-Object -Skip $target.KeepLast
                        foreach ($gen in $toDelete) {
                            Write-Host "      删除旧generation: $($gen.Name)" -ForegroundColor Gray
                            Remove-Item $gen.FullName -Recurse -Force -ErrorAction SilentlyContinue
                        }
                    } else {
                        Write-Host "      完全清理" -ForegroundColor Red
                        Remove-Item $cacheDir -Recurse -Force -ErrorAction SilentlyContinue
                    }
                }
            }
        }
    } else {
        # 常规目录处理
        if (Test-Path $target.Path) {
            $size = (Get-ChildItem $target.Path -Recurse -File -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum).Sum
            $fileCount = (Get-ChildItem $target.Path -Recurse -File -ErrorAction SilentlyContinue | Measure-Object).Count

            if ($size) {
                $sizeMB = [math]::Round($size / 1MB, 2)
                Write-Host "  大小: $sizeMB MB, $fileCount 文件" -ForegroundColor Yellow
                $totalSizeToClean += $size
                $totalFilesToClean += $fileCount

                if (-not $DryRun) {
                    if ($target.KeepLast -eq 0) {
                        Write-Host "  完全清理目录" -ForegroundColor Red
                        Remove-Item $target.Path -Recurse -Force -ErrorAction SilentlyContinue
                    } else {
                        Write-Host "  保留最新 $($target.KeepLast) 个" -ForegroundColor Yellow
                        # 对于output目录，使用项目自带的清理工具
                        if ($target.Path -eq "output") {
                            Write-Host "  建议使用: python tools\output_gc.py prune --keep-last $($target.KeepLast) --apply"
                        }
                    }
                }
            }
        } else {
            Write-Host "  ✓ 目录不存在或已清理" -ForegroundColor Gray
        }
    }
    Write-Host ""
}

$totalSizeGB = [math]::Round($totalSizeToClean / 1GB, 2)
Write-Host "=== 统计汇总 ===" -ForegroundColor Cyan
Write-Host "可清理空间: $totalSizeGB GB ($totalFilesToClean 个文件)" -ForegroundColor Yellow

if ($DryRun) {
    Write-Host ""
    Write-Host "要实际执行清理，请运行：" -ForegroundColor Green
    Write-Host "  .\cleanup_cache.ps1 -DryRun:`$false" -ForegroundColor White
    Write-Host ""
    Write-Host "或者使用项目自带的工具：" -ForegroundColor Green
    Write-Host "  python tools\output_gc.py prune --older-than-hours 168 --apply" -ForegroundColor White
    Write-Host "  python tools\output_gc.py logs --retention-days 30 --apply" -ForegroundColor White
} else {
    Write-Host ""
    Write-Host "✅ 清理完成！" -ForegroundColor Green

    # 运行Python清理工具处理output目录
    Write-Host ""
    Write-Host "运行项目清理工具..." -ForegroundColor Cyan
    python tools\output_gc.py prune --older-than-hours 168 --apply
    python tools\output_gc.py logs --retention-days 30 --apply
}

Write-Host ""
Write-Host "=== 建议添加到.gitignore ===" -ForegroundColor Cyan
$gitignoreAdditions = @"

# Web策略缓存
**/web_cache/

# 临时对比目录
.tmp_compare_*/

"@

if (Test-Path ".gitignore") {
    $currentGitignore = Get-Content ".gitignore" -Raw
    if ($currentGitignore -notmatch '\*\*/web_cache/') {
        Write-Host "需要添加到.gitignore:" -ForegroundColor Yellow
        Write-Host $gitignoreAdditions -ForegroundColor Gray
    } else {
        Write-Host "✓ .gitignore 已包含必要的忽略规则" -ForegroundColor Green
    }
}

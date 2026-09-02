# 存储治理指南

## 问题现状 (2026-09-02)

```
output/          5100 MB  (25704 files)
  ├─ paper_archive       4942 MB  论文证据 (.bin 为主)
  ├─ tools                 62 MB  工具运行产物
  ├─ agent_strategy_runs   20 MB  Agent 策略回测
  └─ 其他                  76 MB  比对、调试等

.tmp/jshs/       5483 MB  (43880 files)
  └─ mark_to_market_refactor  全部  重构验证工作树

tools/             2.7 MB  (226 files) - 正常，源码目录
.cache/            1.3 MB  (18 files)  - 正常
```

**总计在仓库内**: ~10.6 GB

## 分类治理策略

### 1. 研究证据 (output/paper_archive, output/paper_experiments)

**性质**: 论文投稿所需的可复现实验证据，高价值资产

**当前规则**:
- `cleanup_cache.ps1` 和 `output_gc.py` **明确不处理**此类数据
- 已纳入 `.gitignore`

**治理方案**:


#### A. 归档到外部存储（推荐）

```powershell
# 1. 压缩归档
$archiveDate = Get-Date -Format "yyyyMMdd"
Compress-Archive -Path output\paper_archive `
  -DestinationPath "E:\研究归档\paper_archive_$archiveDate.zip" `
  -CompressionLevel Optimal

# 2. 验证完整性
$hash = Get-FileHash "E:\研究归档\paper_archive_$archiveDate.zip" -Algorithm SHA256
$hash.Hash | Out-File "E:\研究归档\paper_archive_$archiveDate.sha256"

# 3. 清空本地（确认归档后）
Remove-Item output\paper_archive -Recurse -Force
```

#### B. 保留关键样本

如果需要本地快速验证，只保留代表性实验：

```powershell
# 移动到归档，保留最新 3 个关键实验
python tools/archive_research_evidence.py --keep-recent 3 --strategy baseline,S9_mini_v3
```

**行动时机**: 论文投稿后、接收通知前，或空间紧张时

---

### 2. 临时工作树 (.tmp/jshs/*)

**性质**: 重构验证、对比测试的临时工作副本

**问题**: `.tmp/jshs/mark_to_market_refactor` 占 5.4 GB

**根因**: 这是 git worktree 或重构验证遗留的完整项目副本

**治理方案**:

#### A. 立即清理已验证的重构工作树

```powershell
# 检查是否还在使用
git worktree list

# 如果 mark_to_market_refactor 不在列表中，直接删除
Remove-Item .tmp\jshs\mark_to_market_refactor -Recurse -Force
```

#### B. 防止未来积累

在 `.tmp/jshs/` 下建立 `README.md` 说明其用途：

```markdown
# 临时工作树目录

用于 git worktree、重构验证和性能对比。
工作完成后必须手工清理，自动 GC 不处理此目录。
```

**行动**: **立即执行** - 这是安全可删除的

---

### 3. 自动化临时文件（已有机制）

**范围**: 
- `JSHS_TMP_ROOT` (系统临时目录覆盖根)
- `JSHS_CACHE_ROOT` (cache 覆盖根)
- 仓库内 `__pycache__`, `.pytest_cache`, 等

**现有工具**: `cleanup_cache.ps1` → `output_gc.py`

**默认规则**:
- 7 天未访问的 pytest 工作区、formal worktrees
- 30 天日志保留
- 保护有 `.PIN` / `.ACTIVE` 标记的目录

**维护频率**: 每周运行一次

```powershell
# Dry-run 查看计划
.\cleanup_cache.ps1

# 实际执行
.\cleanup_cache.ps1 -DryRun:$false
```

---

### 4. Web 缓存和用户工作区

**路径**:
- `web/data/` - 用户会话数据、审计证据
- `web/user_workspaces/` - 用户策略工作区
- `web/strategy_library/*/` - 生成的策略缓存

**治理**:
- `web/data/` 包含管理和审计证据，**不自动清理**
- 需要时手工归档或按业务规则清理

---

## 推荐操作流程

### 立即执行（释放 ~5.4 GB）

```powershell
# 1. 确认 mark_to_market_refactor 已完成
git worktree list
git log --oneline -5  # 确认重构已合并

# 2. 删除临时工作树
Remove-Item .tmp\jshs\mark_to_market_refactor -Recurse -Force

# 3. 清理其他旧的 .tmp 子项目
Get-ChildItem .tmp -Directory | Where-Object { 
  $_.Name -ne "jshs" -and $_.LastWriteTime -lt (Get-Date).AddDays(-7) 
} | Remove-Item -Recurse -Force
```

### 每周维护（自动化临时文件）

```powershell
# 每周一运行
.\cleanup_cache.ps1 -DryRun:$false
```

### 季度维护（研究证据）

```powershell
# 论文投稿后或每季度
# 1. 归档 paper_archive
$date = Get-Date -Format "yyyyMMdd"
Compress-Archive output\paper_archive `
  -DestinationPath "E:\研究归档\paper_archive_$date.zip"

# 2. 验证归档完整性
Get-FileHash "E:\研究归档\paper_archive_$date.zip"

# 3. 清空本地
Remove-Item output\paper_archive -Recurse -Force
```

---

## 预防措施

### 1. 添加工作树清理提醒

在 `.git/hooks/post-commit`（如果使用 worktree）：

```bash
#!/bin/bash
if [ -d .tmp/jshs ]; then
  echo "⚠️  Reminder: .tmp/jshs 包含临时工作树，完成后请手工清理"
fi
```

### 2. 定期监控

添加到 `tools/system_health_check.py`：

```python
def check_storage_usage():
    paths = {
        "output": Path("output"),
        ".tmp": Path(".tmp"),
        "web/data": Path("web/data"),
    }
    for name, path in paths.items():
        if path.exists():
            size_mb = sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1024 / 1024
            if size_mb > 1000:
                print(f"⚠️  {name}: {size_mb:.1f} MB")
```

### 3. 更新 .gitignore 注释

已有规则正确，但可以加强说明：

```gitignore
# 输出目录（包含大量实验数据，定期需归档）
output/
# 注意: output/paper_archive 和 output/paper_experiments 
# 是论文证据，见 docs/STORAGE_GOVERNANCE.md

# 临时文件（自动 GC 不处理 .tmp/jshs，需手工清理 worktree）
/.tmp/
```

---

## 工具索引

- **自动 GC**: `cleanup_cache.ps1` / `tools/output_gc.py`
- **路径查询**: `python tools/output_gc.py paths`
- **手工归档**: 见上文季度维护脚本
- **存储监控**: `tools/system_health_check.py` (待实现)

---

## 附录：各类目录生命周期

| 目录                     | 类型     | 自动GC | 手工清理 | 归档建议      |
|------------------------|--------|------|------|-----------|
| output/paper_*         | 证据     | ❌    | ✅    | 季度/投稿后   |
| output/tools           | 临时产物   | ❌    | ✅    | 按需        |
| output/logs            | 日志     | ✅    | -    | 30天自动    |
| .tmp/jshs/*            | 工作树    | ❌    | ✅    | 完成后立即    |
| .pytest_cache          | 测试缓存   | ✅    | -    | 7天自动     |
| __pycache__            | Python缓存 | ✅    | -    | 7天自动     |
| web/data               | 业务数据   | ❌    | ✅    | 按业务规则    |
| C:\...\Temp\jshs       | 系统临时   | ✅    | -    | 7天自动     |
| C:\...\Local\jshs      | 模型缓存   | 部分✅ | ✅    | partial 7天 |

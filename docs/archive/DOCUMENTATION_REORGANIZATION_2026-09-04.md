# 文档整理归档说明

## 归档日期
2026-09-04

## 归档内容

### 根目录清理（已移至 output/）

#### 性能报告（英文）→ `output/optimization_reports/2026-09-04/`
- BENCHMARK_RESULTS.md
- MULTICORE_OPTIMIZATION_FINAL_REPORT.md
- PANEL_PARALLELIZATION_REPORT.md
- PARALLELIZATION_SUMMARY.md
- benchmark_codex_strategy_results.json
- benchmark_parallel_results.json

#### 中文总结 → `output/paper_archive/chinese_summaries/`
- 完成总结.md
- codex策略测试总结.md
- codex策略多核优化指南.md
- codex策略基准测试结果.md

### Web 文档归档 → `web/docs/archive/`
- PRODUCT_V1_CLEAN_RELEASE_ACCEPTANCE_2026-07-24.md
- PRODUCT_V1_CLEAN_RELEASE_NOTES_2026-07-24.md

### 论文投稿归档 → `docs/paper_submission/archive/`
- ESWA_SUBMISSION_PLAN.md → ESWA_SUBMISSION_PLAN_V1.md（V3 是当前版本）

## 新建文档

### 快速开始与故障排查
1. **docs/QUICKSTART.md** - 5 分钟快速开始指南
2. **docs/TROUBLESHOOTING.md** - 故障排查指南
3. **CONTRIBUTING.md** - 贡献指南（更新）

### 开发指南
4. **docs/guides/VERIFICATION_GUIDE.md** - 验证指南
5. **docs/strategy_development/README.md** - 策略开发指南
6. **docs/TESTING.md** - 测试指南

### 架构与配置
7. **docs/architecture/MODULE_OWNERSHIP.md** - 模块所有权表
8. **docs/configuration/README.md** - 配置参考

### Web 相关
9. **web/frontend/ARCHITECTURE.md** - 前端架构文档
10. **web/SECURITY.md** - Web 安全模型

## 文档索引更新
- **docs/README.md** - 更新主文档索引，添加新文档链接，重新组织分类

## 归档原因

### 根目录清理
- 12 个性能报告和测试总结是已完成工作的临时产物
- 移至 output/ 保留历史证据，但不影响仓库导航
- 根目录现在更清晰，只保留核心文档

### 历史文档归档
- V1 发布验收文档（2026-07-24）已成为历史快照
- 旧版 ESWA 投稿计划被 V3 版本替代

## 影响

### 改进
✅ 根目录清理：移除 10 个临时文件，提升导航性  
✅ 新增 10 个关键指南：快速开始、故障排查、测试、配置等  
✅ 文档结构优化：清晰的入口和分类  
✅ 降低新用户门槛：5 分钟快速开始 + 故障排查  

### 兼容性
- 归档文件仍可访问（在 output/ 和 archive/ 目录）
- 旧链接可能失效，需更新外部引用
- Git 历史完整保留

## 后续建议

### 短期（已完成）
- [x] 清理根目录临时文件
- [x] 创建基础指南
- [x] 更新文档索引

### 中期（优先级 14-20）
- [ ] 创建 backtest 子目录 READMEs（allocation, broker, decisions, evaluation, metrics, reporting）
- [ ] 创建 docs/data/DATA_MANAGEMENT.md
- [ ] 创建 docs/guides/PERFORMANCE_TUNING.md
- [ ] 创建 docs/guides/ERROR_REFERENCE.md
- [ ] 创建 web/API_REFERENCE.md
- [ ] 创建 web/CACHE_LIFECYCLE.md
- [ ] 创建 docs/architecture/IMPORT_RULES.md

### 长期（优先级 21-24）
- [ ] 整合 strategies/templates/AI_STRATEGY_CONTRACT.md 和 ITERATIVE_TEMPLATE_DESIGN.md 到 strategies/API.md
- [ ] 合并或明确 tools/INDEX.md vs tools/README.md
- [ ] 审计并修复指向归档内容的交叉引用
- [ ] 压缩 output/paper_experiments/ 并移至外部存储（per STORAGE_GOVERNANCE.md）

## 验证

请运行以下命令确认文档结构：
```powershell
# 检查新文档是否存在
Test-Path docs/QUICKSTART.md
Test-Path docs/TROUBLESHOOTING.md
Test-Path CONTRIBUTING.md
Test-Path docs/guides/VERIFICATION_GUIDE.md
Test-Path docs/strategy_development/README.md
Test-Path docs/TESTING.md
Test-Path docs/configuration/README.md
Test-Path docs/architecture/MODULE_OWNERSHIP.md
Test-Path web/frontend/ARCHITECTURE.md
Test-Path web/SECURITY.md

# 检查归档目录
Test-Path output/optimization_reports/2026-09-04
Test-Path output/paper_archive/chinese_summaries
Test-Path web/docs/archive
Test-Path docs/paper_submission/archive

# 确认根目录清理
ls *.md | Should -Not -Contain "BENCHMARK_RESULTS.md"
```

## 参考
- 原始分析报告：C:\Users\11705\AppData\Local\Temp\claude\D-------------\23d39f8c-2dbe-49b3-9443-40b887ab013c\tasks\wv973qbrp.output
- 工作流运行 ID: wf_cc64507f-256

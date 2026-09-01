# JSHS 项目清理计划

## 问题诊断

### 核心问题
1. **101个工具脚本** - 功能重叠，维护困难
2. **27个Web策略副本** - 与主策略库重复
3. **历史债务** - 大量标记为DONE/ABANDONED的文档
4. **V2/V3项目** - 独立项目已迁移到上级目录，历史嵌入路径待从主仓库清除
5. **五个回测引擎** - 部分可能已过时
6. **文档过载** - 多层级索引，历史计划未归档

### 代码膨胀指标
- Python文件数：预估 300+ 文件
- 工具脚本：101个
- 策略重复：27个Web副本
- 文档文件：50+ markdown文件
- 测试文件：2429个测试通过

---

## 第一阶段：历史清理（1-2天，低风险）

### 1.1 归档历史文档
**目标：** 将已完成/废弃的计划移出活动文档树

```powershell
# 创建归档目录
mkdir docs\archive\2026-08-historical-plans

# 移动已关闭的计划文档
Move-Item docs\architecture\V1_UNIFIED_BREAKING_CUTOVER_PLAN_2026-07-28.md docs\archive\2026-08-historical-plans\
Move-Item docs\architecture\PANEL_HYBRID_EXECUTION_IMPLEMENTATION_PLAN_2026-08-05.md docs\archive\2026-08-historical-plans\
Move-Item docs\architecture\V1_DEBT_ARCHITECTURE_CLOSEOUT_2026-07-25.md docs\archive\2026-08-historical-plans\

# 移动论文相关的历史材料（保留submission目录）
Move-Item docs\paper_llm_agent_strategy_engine_draft.md docs\archive\2026-08-historical-plans\
```

**预期收益：** 减少15-20个活动文档文件

### 1.2 移除V2/V3项目
**目标：** 将独立项目移到单独仓库或完全删除

```powershell
# 2026-09-01 已完成：跟踪快照迁移到 ..\engine_v2 与 ..\engine_v3。
# 原目录已从主项目移除；受 ACL 阻塞的残余源树保留在
# ..\engine_v2_source_quarantine_20260901，待宿主用户确认后删除。
```

**预期收益：** 主仓库不再跟踪独立项目树；V2/V3 在 sibling 项目中独立测试和发布

### 1.3 清理临时目录
**目标：** 删除过期的临时文件

```powershell
# 清理临时对比目录
Remove-Item .tmp_compare_32853ad1 -Recurse -Force
Remove-Item .tmp_compare_old_8149de11 -Recurse -Force

# 清理临时工具文件
Remove-Item .tmp_check_tools.py
Remove-Item .tmp_complexity.json
Remove-Item .tmp_complexity2.json

# 使用项目自带的GC工具
python tools\output_gc.py prune --older-than-hours 168 --apply
python tools\output_gc.py logs --retention-days 30 --apply
```

**预期收益：** 清理数百MB的临时文件

---

## 第二阶段：工具整合（1周，中等风险）

### 2.1 工具分类审计
**已知工具类别：**
- Benchmark工具：`benchmark_v1_*.py`（至少5个）
- Migration工具：`strategy_migration_*.py`（至少6个）
- 审计工具：`audit_*.py`（至少10个）
- Codex工具：`codex_*.py`
- 数据工具：`build_*.py`、`manage_*.py`

### 2.2 工具整合策略
```
合并前：101个独立脚本
├── benchmark_v1_panel_native.py
├── benchmark_v1_financial_digest.py
├── benchmark_panel_fastpath.py
└── ...

合并后：按功能域组织
├── tools/
│   ├── benchmark/
│   │   ├── __main__.py          # 统一入口：python -m tools.benchmark
│   │   ├── panel_native.py
│   │   ├── financial_digest.py
│   │   └── fastpath.py
│   ├── migration/
│   │   ├── __main__.py
│   │   └── ...
│   ├── audit/
│   └── codex/
```

**实施步骤：**
1. 创建tools子包结构
2. 逐个类别迁移工具
3. 提供向后兼容的顶层包装脚本
4. 更新文档中的所有引用
5. 验证CI/CD流程仍然工作

**预期收益：** 
- 工具数量从101减少到约30-40个
- 更清晰的组织结构
- 共享代码提取到公共模块

---

## 第三阶段：策略去重（1-2周，高风险）

### 3.1 问题分析
README提到："27个panel模块是Web目录独立拥有的策略副本"

**当前结构：**
```
strategy_library/
├── builtin/
├── generated/
├── custom/
└── validated/

web/strategy_library/
├── strategy_01/
├── strategy_02/
├── ...
└── strategy_27/    # 27个独立副本
```

### 3.2 去重方案

**选项A：符号链接（快速，低风险）**
```powershell
# 将Web策略指向主策略库
foreach ($strategy in Get-ChildItem web\strategy_library) {
    # 创建符号链接而不是副本
}
```

**选项B：统一导入路径（推荐，中等风险）**
```python
# web/strategy_loader.py
from strategy_library.validated import strategy_01
# 而不是从 web/strategy_library/strategy_01 导入
```

**选项C：动态加载器（最佳，需要重构）**
```python
class StrategyRegistry:
    """统一的策略注册中心"""
    def register_strategy(self, name, module_path):
        # 动态加载策略，无需物理复制
        pass
```

**实施步骤：**
1. 审计27个Web策略与主库的差异
2. 确认它们是否真的完全相同
3. 如果有差异，理解原因
4. 选择合适的去重方案
5. 分批迁移，每批验证功能
6. 更新Web加载逻辑

**预期收益：** 消除27个策略文件的重复

---

## 第四阶段：引擎简化（2-3周，高风险）

### 4.1 引擎使用分析
**五个引擎：**
1. `legacy` - 原始实现
2. `slot` - 基于槽位的分配
3. `slot_broker` - 槽位+券商模拟
4. `broker` - 完整券商模拟
5. `fixed_rebalance` - 固定权重再平衡

**需要调查：**
- 哪些引擎在生产环境使用？
- 哪些引擎有完整的测试覆盖？
- `legacy` 是否可以废弃？
- `slot`、`slot_broker`、`broker` 是否有递进关系？

### 4.2 简化策略
```python
# 当前：五个独立引擎
engines = ['legacy', 'slot', 'slot_broker', 'broker', 'fixed_rebalance']

# 目标：2-3个核心引擎
core_engines = [
    'broker',            # 生产级券商模拟
    'fixed_rebalance'    # 固定权重
]
deprecated_engines = [
    'legacy',       # 向后兼容，标记为deprecated
    'slot',         # 合并到broker
    'slot_broker'   # 合并到broker
]
```

**实施步骤：**
1. 审计引擎使用情况（搜索配置文件、测试、文档）
2. 运行完整测试套件确定覆盖率
3. 标记废弃引擎为@deprecated
4. 提供迁移指南
5. 设置移除时间表（例如：3个月后）

**预期收益：** 
- 减少40%的引擎代码
- 简化测试和维护

---

## 第五阶段：文档重组（1周，低风险）

### 5.1 当前文档问题
```
docs/
├── README.md                    # 总索引
├── handbook.md                  # 运行手册（权威）
├── architecture/
│   ├── README.md                # 架构索引
│   ├── CURRENT_ARCHITECTURE.md  # 当前架构（权威）
│   ├── [10+ 历史计划文档]
├── agent/
│   ├── README.md                # Agent索引
│   └── [多个文档]
├── paper_submission/            # 论文材料
├── chinese_journal_submission/  # 中文期刊
├── full/                        # 完整发布
└── validation/                  # 验证协议
```

**问题：** 3层README索引，历史文档未归档

### 5.2 简化方案
```
docs/
├── README.md                    # 唯一入口，包含所有链接
├── handbook.md                  # 用户手册（安装、配置、运行）
├── architecture.md              # 架构概览（合并CURRENT_ARCHITECTURE.md）
├── development.md               # 开发指南（策略、测试、CI）
├── api/
│   ├── strategy-api.md
│   └── engine-api.md
├── archive/                     # 所有历史文档
│   ├── 2026-08-plans/
│   └── paper-submissions/
└── research/                    # 研究相关（可选保留）
    ├── reproducibility.md
    └── experiments/
```

**实施步骤：**
1. 创建新的扁平化文档结构
2. 合并重复内容
3. 移动历史文档到archive
4. 更新所有文档链接
5. 更新README的"从这里开始"部分

**预期收益：** 
- 文档文件减少30-40%
- 单一入口点，清晰导航

---

## 成功指标

### 量化目标
- [ ] Python文件数减少 20%（从300+到240左右）
- [ ] 工具脚本减少 60%（从101到40以内）
- [ ] 消除27个策略副本
- [ ] 文档文件减少 30%
- [ ] 归档所有DONE/ABANDONED计划文档
- [ ] 移除V2/V3独立项目

### 质量目标
- [ ] 测试覆盖率保持85%+
- [ ] 所有CI/CD流程正常运行
- [ ] 文档链接全部有效
- [ ] 向后兼容性保持（或提供迁移路径）

### 可维护性目标
- [ ] 新贡献者能在30分钟内理解项目结构
- [ ] 工具脚本有清晰的分类和命名
- [ ] 文档有单一真实来源（Single Source of Truth）
- [ ] 代码重复率 < 5%

---

## 风险管理

### 高风险项
1. **策略去重** - 可能破坏Web功能
   - 缓解：先做完整备份，分批迁移
2. **引擎简化** - 可能影响现有用户
   - 缓解：保持向后兼容，提供迁移期
3. **工具整合** - 可能破坏CI/CD
   - 缓解：保留顶层包装脚本

### 回滚策略
```powershell
# 每个阶段完成后打标签
git tag -a cleanup-phase-1 -m "完成历史清理"
git tag -a cleanup-phase-2 -m "完成工具整合"
# 如果出问题，可以回滚
git revert <commit>
```

---

## 实施时间表

```
Week 1: 第一阶段 - 历史清理
  ├── Day 1-2: 归档文档，移除V2/V3
  └── Day 3-4: 清理临时文件，验证

Week 2-3: 第二阶段 - 工具整合
  ├── Week 2: benchmark和audit工具
  └── Week 3: migration和codex工具

Week 4-5: 第三阶段 - 策略去重
  ├── Week 4: 审计差异，设计方案
  └── Week 5: 实施迁移，验证功能

Week 6-8: 第四阶段 - 引擎简化
  ├── Week 6: 使用分析，设计方案
  ├── Week 7: 标记废弃，提供迁移
  └── Week 8: 文档更新，最终验证

Week 9: 第五阶段 - 文档重组
  ├── 创建新结构
  └── 迁移内容，更新链接
```

**总计：约2个月全职工作**

---

## 下一步行动

1. **立即执行（今天）：**
   ```powershell
   # 创建清理分支
   git checkout -b cleanup/phase-1-historical
   
   # 开始第一阶段
   mkdir docs\archive\2026-08-historical-plans
   # ... 执行1.1节的命令
   ```

2. **本周完成：** 第一阶段所有任务

3. **评审点：** 每个阶段完成后，运行完整测试并评审代码

4. **文档更新：** 每个阶段完成后更新CHANGELOG.md

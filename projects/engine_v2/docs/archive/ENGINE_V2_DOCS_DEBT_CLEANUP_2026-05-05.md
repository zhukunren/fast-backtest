# Engine V2 文档债务清理记录

**文档状态**: completed cleanup record
**执行日期**: 2026-05-05
**执行人**: Claude (AI Assistant)

---

## 1. 清理目标

解决V2项目文档债务问题：
- 废弃未执行的过时计划文档
- 补充实际架构说明文档
- 明确文档入口层级
- 防止未来文档漂移

---

## 2. 发现的问题

### 2.1 核心问题

**PLUGGABLE_ENGINE_REFACTOR_PLAN_2026-04-05.md 状态错误**

- **文档状态**: `待执行`
- **实际情况**: 该计划提出的插件化架构**完全未被采纳**
- **实际路径**: V2采用了Policy-based DDD架构，而非插件化架构
- **影响**: 误导读者认为V2即将进行插件化重构

### 2.2 架构文档缺失

- V2实际采用的Policy-based DDD架构**没有专门的架构说明文档**
- 架构信息散落在代码、README、状态文档中
- 缺少"为什么不采用插件化"的明确说明

### 2.3 文档入口混乱

- 149份文档，大量历史计划文档
- 当前入口与历史文档边界不清晰
- 容易从过时计划推断当前状态

---

## 3. 执行的清理操作

### 3.1 废弃过时计划文档

**文件**: `docs/PLUGGABLE_ENGINE_REFACTOR_PLAN_2026-04-05.md`

**修改前**:
```markdown
**状态**: 待执行
```

**修改后**:
```markdown
**状态**: obsolete_not_executed
**废弃日期**: 2026-05-05
**废弃原因**: 本计划提出的插件化架构未被采纳。V2实际采用了Policy-based DDD架构
（domain/execution/portfolio/accounting/analytics），该架构更轻量、类型安全且更适合
回测引擎场景。本文档保留为历史审计，不代表当前或未来的架构方向。
```

### 3.2 更新历史索引

**文件**: `docs/ARCHIVE_INDEX.md`

**修改**:
```markdown
- `PLUGGABLE_ENGINE_REFACTOR_PLAN_2026-04-05.md` (16.2 KB) - **obsolete_not_executed**:
  插件化重构方案未被采纳，V2实际采用Policy-based DDD架构
```

### 3.3 创建架构总览文档

**新文件**: `docs/ENGINE_V2_ARCHITECTURE_OVERVIEW_2026-05-05.md`

**内容结构**:
1. 架构概述（Policy-based DDD）
2. 分层架构（domain/execution/portfolio/accounting/analytics/data/strategy/api/adapters）
3. 核心流程（回测主流程、Policy协议示例）
4. 与V1对比（架构模式、扩展性、类型安全等）
5. 当前状态（gate状态、已实现/待实现能力）
6. **为什么不采用插件化架构**（Policy模式优于插件模式、回测引擎不需要运行时插件）
7. 参考文档
8. 快速开始

### 3.4 更新文档入口

**文件**: `docs/README.md`

**修改**: 将架构总览文档置于入口第一位
```markdown
## 当前入口

1. `ENGINE_V2_ARCHITECTURE_OVERVIEW_2026-05-05.md` - **V2架构总览**
2. `ENGINE_V2_CURRENT_STATUS_2026-04-25.md` - 当前gate状态
3. `ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md` - 推进规则
```

**文件**: `docs/ARCHIVE_INDEX.md`

**修改**: 同步更新active entrypoints列表

**文件**: `README.md`

**修改**: 添加架构文档引用
```markdown
## Architecture

V2 采用 **Policy-based DDD (Domain-Driven Design)** 架构，而非插件化架构。详见：

- **`docs/ENGINE_V2_ARCHITECTURE_OVERVIEW_2026-05-05.md`** - 架构总览
```

### 3.5 归档历史文档

**操作**: 将早期历史文档物理移动到 `docs/archive/` 目录

**归档文档**:
1. `ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md` → `archive/`
2. `ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md` → `archive/`
3. `ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md` → `archive/`
4. `PLUGGABLE_ENGINE_REFACTOR_PLAN_2026-04-05.md` → `archive/`

**归档原因**:
- 早期规划草案（historical draft）已被后续实际演进替代
- 大型基线审计文档（447 KB, 150 KB）不作为日常参考
- 废弃的未执行计划（obsolete_not_executed）需要明确隔离

**新增文件**: `docs/archive/README.md` - 归档目录说明文档

**更新**: `ARCHIVE_INDEX.md` - 移除重复条目，添加归档文档说明

---

## 4. 清理效果

### 4.1 文档层级清晰

```
当前入口（4个）:
├─ ENGINE_V2_ARCHITECTURE_OVERVIEW_2026-05-05.md  [新增] 架构总览
├─ ENGINE_V2_CURRENT_STATUS_2026-04-25.md         [既有] Gate状态
├─ ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md   [既有] 推进规则
└─ ENGINE_V2_DOCS_DEBT_CLEANUP_2026-05-05.md      [新增] 清理记录

活跃审计（~150个）:
└─ docs/ 根目录保留最近的completed文档

归档文档（4个）:
└─ docs/archive/ 目录
   ├─ ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md [已归档]
   ├─ ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md [已归档]
   ├─ ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md [已归档]
   └─ PLUGGABLE_ENGINE_REFACTOR_PLAN_2026-04-05.md [已废弃]
```

### 4.2 架构说明完整

- ✅ 明确V2采用Policy-based DDD架构
- ✅ 详细说明分层设计和核心流程
- ✅ 对比V1架构优势
- ✅ 解释为何不采用插件化（Policy模式更优）
- ✅ 提供快速开始指南

### 4.3 防止文档漂移

- ✅ 过时计划明确标记为`obsolete_not_executed`
- ✅ 架构文档作为第一入口，防止误读
- ✅ 历史文档统一通过ARCHIVE_INDEX索引
- ✅ 早期历史文档物理移动到archive/目录
- ✅ 当前状态以manifest contract + 测试断言为准

### 4.4 文档数量优化

- **清理前**: 162个markdown文件在docs/根目录
- **清理后**: 158个文件在docs/根目录 + 4个文件在docs/archive/
- **归档文档总大小**: ~652 KB（包括2个大型基线文档）
- **效果**: 日常查阅文档时不再被大型历史文档干扰

---

## 5. 后续建议

### 5.1 文档维护规则

1. **只有3个文档允许`active*`状态**:
   - `ENGINE_V2_ARCHITECTURE_OVERVIEW_2026-05-05.md`
   - `ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
   - `ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md`

2. **新增计划文档必须明确状态**:
   - `active planning note` - 当前正在执行的计划
   - `completed` - 已完成的计划
   - `obsolete_not_executed` - 未执行的过时计划
   - `historical planning note` - 历史计划（已完成或已废弃）

3. **定期审查文档状态**:
   - 每月检查`active*`状态文档是否仍然有效
   - 将完成的计划降级为`completed`或`historical`
   - 将未执行的过时计划标记为`obsolete_not_executed`

### 5.2 架构演进规则

1. **架构变更必须更新架构文档**:
   - 如果Policy模式演进，更新`ENGINE_V2_ARCHITECTURE_OVERVIEW`
   - 如果分层调整，更新架构图
   - 如果新增核心概念，补充说明

2. **废弃架构方案必须明确标记**:
   - 状态改为`obsolete_not_executed`或`obsolete_superseded`
   - 说明废弃原因和替代方案
   - 在ARCHIVE_INDEX中添加废弃标注

3. **架构文档优先级高于计划文档**:
   - 架构文档描述"是什么"（what is）
   - 计划文档描述"将要做什么"（what to do）
   - 当前状态文档描述"做到哪里"（where we are）

---

## 6. 验证清单

- [x] PLUGGABLE_ENGINE_REFACTOR_PLAN状态改为`obsolete_not_executed`
- [x] ARCHIVE_INDEX添加废弃标注
- [x] 创建ENGINE_V2_ARCHITECTURE_OVERVIEW架构文档
- [x] docs/README.md更新入口列表
- [x] ARCHIVE_INDEX.md更新active entrypoints
- [x] 项目README.md添加架构文档引用
- [x] 架构文档包含"为何不采用插件化"说明
- [x] 架构文档包含与V1对比
- [x] 架构文档包含快速开始指南
- [x] 创建docs/archive/目录
- [x] 移动4个历史文档到archive/
- [x] 创建archive/README.md说明归档策略
- [x] 更新ARCHIVE_INDEX移除重复条目
- [x] 更新清理记录文档补充归档操作

---

## 7. 影响评估

### 7.1 对现有代码的影响

**无影响** - 本次清理仅涉及文档，不修改任何代码。

### 7.2 对现有测试的影响

**无影响** - 测试套件无需修改。

### 7.3 对开发流程的影响

**正面影响**:
- 新开发者可以快速理解V2架构
- 避免误读过时计划文档
- 明确架构演进方向（Policy-based DDD，而非插件化）

---

## 8. 总结

本次文档债务清理完成了以下目标：

1. ✅ **废弃过时计划**: PLUGGABLE_ENGINE_REFACTOR_PLAN标记为`obsolete_not_executed`
2. ✅ **补充架构文档**: 新增ENGINE_V2_ARCHITECTURE_OVERVIEW，明确Policy-based DDD架构
3. ✅ **明确文档入口**: 架构文档作为第一入口，防止误读
4. ✅ **防止文档漂移**: 建立文档维护规则和架构演进规则

**关键成果**: V2的实际架构（Policy-based DDD）现在有了清晰的文档说明，并明确解释了为何不采用插件化架构。过时的插件化重构计划已被标记为废弃，不会再误导读者。

---

## 附录：文档清理前后对比

### 清理前

```
问题1: PLUGGABLE_ENGINE_REFACTOR_PLAN状态为"待执行"
问题2: 没有专门的架构说明文档
问题3: 不清楚为何不采用插件化
问题4: 文档入口混乱（149份文档）
```

### 清理后

```
解决1: PLUGGABLE_ENGINE_REFACTOR_PLAN标记为"obsolete_not_executed"
解决2: 新增ENGINE_V2_ARCHITECTURE_OVERVIEW架构文档
解决3: 架构文档明确说明Policy模式优于插件模式
解决4: 当前入口收敛到3个文档，历史文档统一索引
```

---

**清理完成时间**: 2026-05-05
**清理状态**: ✅ 完成
**后续跟踪**: 建议每月审查文档状态，防止新的文档债务累积

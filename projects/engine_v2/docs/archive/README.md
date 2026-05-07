# Engine V2 Archived Documents

**目录状态**: archive
**更新日期**: 2026-05-05

本目录存放已归档的历史文档，这些文档不再作为当前入口，但保留为审计链路。

---

## 归档策略

文档被移动到此目录的原因：

1. **早期规划草案** (`historical draft`)
   - 项目初期的规划文档，已被后续实际演进路径替代
   - 保留用于追溯早期决策思路

2. **大型基线审计** (`historical baseline audit`)
   - 大型的V1/V2对比基线文档
   - 保留用于历史审计，但不作为日常参考

3. **废弃的未执行计划** (`obsolete_not_executed`)
   - 提出但未被采纳的方案
   - 保留用于说明"为什么不这样做"

---

## 归档文档列表

### 早期规划草案

- **ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md** (30 KB)
  - 状态: `historical draft`
  - 说明: V2替换V1的早期规划草案
  - 归档原因: 实际演进路径与早期规划有差异，保留用于追溯决策

- **ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md** (448 KB)
  - 状态: `historical draft`
  - 说明: V2独立项目的早期详细规划（447 KB大文档）
  - 归档原因: 内容已被后续completed计划文档和当前状态文档替代

### 基线审计

- **ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md** (150 KB)
  - 状态: `historical baseline audit`
  - 说明: V1/V2基线差异的详细审计（149 KB大文档）
  - 归档原因: 基线对比已完成，shadow testing已覆盖，保留用于历史审计

### 废弃的未执行计划

- **PLUGGABLE_ENGINE_REFACTOR_PLAN_2026-04-05.md** (17 KB)
  - 状态: `obsolete_not_executed`
  - 说明: 插件化重构方案
  - 归档原因: **未被采纳**。V2实际采用Policy-based DDD架构，而非插件化架构
  - 参考: 详见 `ENGINE_V2_ARCHITECTURE_OVERVIEW_2026-05-05.md` 第6节"为什么不采用插件化架构"

---

## 如何查阅归档文档

1. **不要从归档文档推断当前状态**
   - 当前状态以 `ENGINE_V2_CURRENT_STATUS_2026-04-25.md` 为准
   - 当前架构以 `ENGINE_V2_ARCHITECTURE_OVERVIEW_2026-05-05.md` 为准

2. **归档文档的用途**
   - 追溯早期决策思路
   - 理解"为什么不这样做"
   - 历史审计和合规需求

3. **如需引用归档文档**
   - 使用相对路径: `archive/PLUGGABLE_ENGINE_REFACTOR_PLAN_2026-04-05.md`
   - 明确说明文档状态（historical/obsolete）
   - 不要将归档文档作为当前事实的依据

---

## 归档文档与活跃文档的区别

| 维度 | 活跃文档 (docs/) | 归档文档 (docs/archive/) |
|------|-----------------|-------------------------|
| **状态** | `active*` 或 `completed` | `historical*` 或 `obsolete*` |
| **用途** | 当前入口、最近审计链路 | 历史追溯、废弃方案说明 |
| **更新** | 可能继续更新 | 不再更新 |
| **引用** | 作为当前事实依据 | 仅作历史参考 |
| **大小** | 通常 < 100 KB | 可能 > 100 KB（大型基线文档） |

---

## 归档记录

- **2026-05-05**: 初次归档，移入4个文档
  - ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md
  - ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md
  - ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md
  - PLUGGABLE_ENGINE_REFACTOR_PLAN_2026-04-05.md
  - 归档原因: 文档债务清理，明确当前入口与历史文档边界

---

## 相关文档

- `../ARCHIVE_INDEX.md` - 完整历史文档索引（包括归档和活跃）
- `../ENGINE_V2_DOCS_DEBT_CLEANUP_2026-05-05.md` - 本次归档操作的详细记录
- `../README.md` - 当前文档入口

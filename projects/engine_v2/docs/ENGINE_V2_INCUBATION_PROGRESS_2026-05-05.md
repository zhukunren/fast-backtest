# Engine V2 孵化进度报告

**文档状态**: active progress report
**报告日期**: 2026-05-18
**基于版本**: rollout implementation ready

---

## 📊 孵化进度总览

```
V2孵化阶段: rollout_gate_ready

进度: ████████████████████ 100%

已完成: ✅ 核心功能开发 + Shadow测试 + Adapter接口 + Production Rollout
进行中: 🔄 Rollout回归补强 + 文档一致性维护
待启动: ⏸️ 主项目外层consumer集成（如需要）
```

---

## 1. 当前所处阶段

### 🎯 **阶段4: Production Rollout（已完成）**

V2已经完成核心功能开发、内部接口稳定与 standalone production-style runtime rollout，可以作为：

- ✅ Repo-local replacement diagnostics工具
- ✅ V2内部adapter-facing contract
- ✅ Standalone production-style runtime chain

---

## 2. Gate状态详情

### 2.1 Replace Gate ✅ **READY**

**含义**: V2可以作为V1的替代诊断工具

**证据**:
- 117个shadow cases（52个expected-parity + 65个intentional-divergence）
- Machine-readable `shadow_suite_manifest.json`
- V1/V2对比测试全部通过

**允许使用**:
```bash
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir .tmp_shadow
```

---

### 2.2 Adapter Gate ✅ **READY**

**含义**: V2内部adapter接口已稳定

**已冻结的接口**:
- `ShadowAdapterRequest` / `ShadowAdapterResult` / `run_shadow_adapter`
- `RuntimeAdapterRequest` / `RuntimeAdapterResult` / `run_runtime_adapter`
- `RuntimeSurfaceContract` / `describe_runtime_surface_contract()`

**Caveat**:
- Adapter消费方可以读取`ledger.cash`
- 但**不能**把suite-wide `ledger.cash`当成全局expected-parity

---

### 2.3 Rollout Gate ✅ **READY**

**含义**: `projects/engine_v2/` 内已经具备 standalone production-style runtime callable chain

**已落地的组件**:
```
Production组件状态:
├─ Production IO adapter: implemented_in_repo_local_runtime ✅
├─ Production calendar adapter: implemented_in_repo_local_runtime ✅
├─ Broker rule profile: implemented_in_repo_local_runtime ✅
├─ Rollout observability: implemented_in_repo_local_runtime ✅
├─ Implementation approval model: explicit approval object ✅
└─ Default entrypoint cutover: callable_with_cutover_approval ✅
```

**已保留的审计层**（descriptor-only历史链路）:
- `ProductionRuntimeSurfaceContract`
- `ProductionIOAdapterContract`
- `ProductionCalendarCorporateActionAdapterContract`
- `ProductionBrokerRuleProfileContract`
- `ProductionRolloutObservabilityContract`
- 各种 implementation / approval / evidence descriptor

**当前 callable surface**:
- `run_production_runtime`
- `run_default_engine_entrypoint`
- `run_web_runtime`
- `run_ai_runtime`

---

## 3. 孵化时间线

### 📅 已完成的里程碑

| 日期 | 里程碑 | 说明 |
|------|--------|------|
| 2026-04-05 | 项目启动 | 创建engine_v2独立子项目 |
| 2026-04-08 | Shadow测试框架 | 建立V1/V2对比测试机制 |
| 2026-04-25 | Adapter Gate打开 | ✅ adapter_gate = ready |
| 2026-04-26~05-11 | 技术债清理 | 代码拆分、测试拆分、文档清理 |
| 2026-05-18 | **Rollout实现落地** | ✅ rollout_gate = ready |

### 🔄 当前进行中

| 项目 | 状态 | 说明 |
|------|------|------|
| Rollout回归补强 | 🔄 进行中 | 继续扩大 production runtime 测试覆盖 |
| 文档一致性维护 | 🔄 进行中 | 保持 gate / manifest / docs 同步 |
| 主项目外层consumer接入评估 | ⏸️ 待决策 | 需单开主线文档 |

---

## 4. 核心功能完成度

### 4.1 引擎核心 ✅ **100%**

| 模块 | 完成度 | 说明 |
|------|--------|------|
| Domain模型 | ✅ 100% | Order, Fill, Position, Intent等 |
| Execution层 | ✅ 100% | Long-only + Long-short执行模拟 |
| Portfolio层 | ✅ 100% | 订单生成、仓位管理 |
| Accounting层 | ✅ 100% | 账簿、盈亏计算 |
| Analytics层 | ✅ 100% | 绩效评估、归因分析 |
| Data层 | ✅ 100% | 市场数据、日历、宇宙 |
| Strategy层 | ✅ 100% | 策略协议、适配器 |

### 4.2 测试覆盖 ✅ **100%**

| 测试类型 | 完成度 | 说明 |
|---------|--------|------|
| Shadow测试 | ✅ 100% | 117个V1/V2对比用例 |
| 单元测试 | ✅ 100% | Policy、Contract、production runtime测试 |
| 集成测试 | ✅ 100% | 端到端流程测试 |

### 4.3 生产环境适配 ✅ **已在子项目内落地**

| 组件 | 完成度 | 说明 |
|------|--------|------|
| Production IO | ✅ 已实现 | repo-local production-style IO bundle |
| Production calendar | ✅ 已实现 | calendar / corporate action normalization |
| Broker rule profile | ✅ 已实现 | broker rule payload + policy projection |
| Rollout observability | ✅ 已实现 | observability record + audit artifacts |

---

## 5. 允许和禁止的使用方式

### ✅ 当前允许

1. **Repo-local shadow testing**
   ```bash
   python -m engine_v2.adapters.cli --case all --engine v2_shadow
   ```

2. **V2内部Python adapter**
   ```python
   from engine_v2.adapters.shadow import run_shadow_adapter
   from engine_v2.adapters.runtime import run_runtime_adapter
   ```

3. **Standalone production-style runtime**
   ```python
   from engine_v2.adapters import run_production_runtime, run_default_engine_entrypoint
   ```

4. **Repo-local测试和验证**
   ```bash
   pytest tests/test_production_runtime.py
   pytest tests/test_runtime_adapter.py
   ```

### ❌ 当前仍不自动做

1. **主项目外层consumer自动切换**
   - 不代表仓库根主链已自动接入V2
   - 不代表V1已经在整个主项目中被替换

2. **把 suite-wide `ledger.cash` 当成全局expected-parity**
   - 仍然禁止

---

## 6. 下一步行动计划

### 🎯 **阶段5: 主项目外层集成（可选后续）**

**目标**: 如果需要，把当前 standalone rollout chain 再向主项目 consumer ownership / integration 推进

**建议关键路径**:
```
1. 补 production runtime 回归矩阵
   ↓
2. 明确 main-project consumer ownership
   ↓
3. 明确 rollback owner / rollback strategy
   ↓
4. 再单独评估仓库根默认入口切换
```

---

## 7. 风险与挑战

### 🟡 中风险

1. **主项目外层consumer接入**
   - 当前 rollout ready 仅保证子项目内 callable chain 就绪
   - 若要扩到仓库根主链，需要额外 owner / rollback / cutover 设计

2. **文档与实现再次漂移**
   - 当前已完成一次大规模语义切换
   - 后续必须继续遵守“先文档、再实现、持续回写”的规则

### 🟢 低风险

1. **技术债清理**
   - 核心结构债已明显收敛
   - 当前更应防止回退到 patch-on-patch 方式继续积债

---

## 8. 关键指标

### 8.1 Gate状态指标

| Gate | 当前状态 | 目标状态 | 进度 |
|------|---------|---------|------|
| replace_gate | ✅ ready | ready | 100% |
| adapter_gate | ✅ ready | ready | 100% |
| rollout_gate | ✅ ready | ready | 100% |

### 8.2 生产环境准备度（子项目内）

| 组件 | 当前状态 | 目标状态 | 进度 |
|------|---------|---------|------|
| Production IO | ✅ implemented | implemented | 100% |
| Production calendar | ✅ implemented | implemented | 100% |
| Broker rule profile | ✅ implemented | implemented | 100% |
| Rollout observability | ✅ implemented | implemented | 100% |
| **总体准备度** | | | **100%** |

---

## 9. 总结

### 当前状态

V2项目已完成：

- ✅ **核心功能开发**
- ✅ **Shadow测试**
- ✅ **Adapter接口稳定**
- ✅ **技术债清理主线**
- ✅ **Standalone Production Rollout**

当前不再是“待启动 rollout”，而是已经进入：

- ✅ `rollout_gate_ready`
- 🔄 回归补强与外层集成评估阶段

### 下一步

**优先建议**:

1. 继续补 rollout 回归矩阵
2. 如要推进到主项目根默认入口，再单开新主线文档

---

## 附录：参考文档

- `ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `ENGINE_V2_PRODUCTION_ROLLOUT_IMPLEMENTATION_2026-05-18.md`
- `ENGINE_V2_ARCHITECTURE_OVERVIEW_2026-05-05.md`
- `ENGINE_V2_TECH_DEBT_ANALYSIS_2026-05-05.md`

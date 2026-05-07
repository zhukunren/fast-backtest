# Engine V2 技术债与结构债分析报告

**文档状态**: active analysis
**分析日期**: 2026-05-05
**基于版本**: 当前main分支（最新commit: ba1e54c 20260505升级）

---

## 执行摘要

V2项目经过多轮debt-stop清理，**结构债已得到显著改善**。当前主要剩余：
1. **生产环境rollout阻塞**（最大技术债）
2. **部分测试文件仍可继续拆分**（中等结构债）
3. **文档债务已基本清理**（本轮已完成）

---

## 1. 已完成的债务清理（2026-04-26 至 2026-05-05）

### 1.1 代码结构债清理 ✅

| 文件 | 清理前 | 清理后 | 改善 | 状态 |
|------|--------|--------|------|------|
| `adapters/cli.py` | 12,615行 | 106行 | **-99.2%** | ✅ 已收敛 |
| `adapters/shadow_runner.py` | N/A | 757行 | 新拆分 | ✅ 已收敛 |
| `execution/simulator.py` | 3,550行 | 749行 | **-78.9%** | ✅ 已收敛 |
| `execution/long_short_simulator.py` | N/A | 441行 | 新拆分 | ✅ 已收敛 |
| `tests/test_cli_shadow.py` | 8,500行 | 997行 | **-88.3%** | ✅ 已收敛 |
| `adapters/runtime.py` | 1,460行 | 340行 | **-76.7%** | ✅ 已收敛 |
| `adapters/gate_assessment.py` | 1,110行 | 640行 | **-42.3%** | ✅ 已收敛 |
| `adapters/shadow_case_registry.py` | 7,900行 | 270行 | **-96.6%** | ✅ 已收敛 |

**拆分出的新模块**（共15个）:
- `execution/order_control.py` - GTC控制订单
- `execution/orderbook_liquidity.py` - 订单簿流动性
- `execution/cash_margin_closeout.py` - 现金/保证金强平
- `execution/long_short_borrow_locate.py` - 融券定位
- `execution/long_short_maintenance_closeout.py` - 维持保证金强平
- `execution/fill_rejections.py` - 成交拒绝构造器
- `execution/attempt_orchestration.py` - 尝试编排
- `execution/run_end_orchestration.py` - 运行结束编排
- `execution/fill_state_transitions.py` - 成交状态转换
- `execution/attempt_decisions.py` - 尝试决策
- `execution/terminal_rejections.py` - 终端拒单编排
- `adapters/production_contracts.py` - 生产合约描述符
- `adapters/runtime_surfaces.py` - 运行时表面合约
- `adapters/gate_production_evidence.py` - 生产证据
- `adapters/shadow_cases/*.py` - Shadow用例家族（6个文件）

### 1.2 测试结构债清理 ✅

| 测试文件 | 清理前 | 清理后 | 拆分出的新文件 |
|---------|--------|--------|---------------|
| `test_cli_shadow.py` | 8,500行 | 997行 | 5个专项测试文件 |

**拆分出的测试文件**:
- `test_cli_shadow_manifest_contract.py` - Full-suite manifest合约
- `test_cli_shadow_selectors.py` - CLI selector合约
- `test_cli_shadow_control_cases.py` - GTC控制订单用例
- `test_cli_shadow_cash_cases.py` - 现金/结算用例
- `test_cli_shadow_orderbook_cases.py` - 订单簿/流动性用例

### 1.3 文档债务清理 ✅（本轮完成）

| 项目 | 清理前 | 清理后 | 改善 |
|------|--------|--------|------|
| 文档总数 | 162个 | 158个（根目录）+ 4个（归档） | 物理隔离 |
| 当前入口 | 不明确 | 4个核心文档 | 清晰 |
| 过时计划 | 状态混乱 | 明确标记废弃并归档 | 清晰 |
| 架构文档 | 缺失 | 新增完整架构总览 | 完整 |

---

## 2. 当前剩余的技术债

### 2.1 生产环境rollout阻塞（最大技术债）⚠️

**问题描述**:
- V2已完成核心功能开发和shadow testing（117个用例）
- 但**生产环境rollout仍然关闭**，无法替代V1

**阻塞原因**:
```
rollout_gate = not_ready

阻塞项:
├─ Production IO adapter: not_implemented
├─ Production calendar/corporate action adapter: not_implemented
├─ Broker rule profile: not_implemented
├─ Rollout observability: not_implemented
├─ Implementation execution approval: not_approved
└─ Default entrypoint cutover: blocked
```

**影响**:
- V2无法用于生产环境
- 无法集成到Web/AI/主项目
- 只能作为repo-local diagnostics工具

**优先级**: 🔴 **最高**（阻塞V2价值实现）

**建议行动**:
1. 明确rollout策略（灰度发布 vs 一次性切换）
2. 实现production IO adapter（MySQL/文件数据源）
3. 实现production calendar adapter（交易日历、公司行动）
4. 实现broker rule profile（券商规则配置）
5. 实现rollout observability（监控、回滚机制）
6. 获取implementation execution approval
7. 执行default entrypoint cutover

**预计工作量**: 10-15天（根据PLUGGABLE_ENGINE_REFACTOR_PLAN的类似估算）

---

### 2.2 测试文件可继续拆分（中等结构债）⚙️

**问题描述**:
- `test_cli_shadow.py` 从8,500行降到997行，但仍可继续拆分
- 剩余内容：trade-function adapter bridge / shadow diff helper 测试

**当前状态**:
```
tests/test_cli_shadow.py: 997行
├─ Pure trade-function adapter bridge tests
├─ Shadow diff helper tests
└─ 其他杂项测试
```

**影响**:
- 测试文件仍然较大
- 测试职责不够单一
- 但**不影响功能正确性**

**优先级**: 🟡 **中等**（可选优化）

**建议行动**:
1. 评估继续拆分的收益（是否值得再拆分）
2. 如果拆分，创建：
   - `test_cli_shadow_trade_function_bridge.py`
   - `test_cli_shadow_diff_helpers.py`
3. 保持测试覆盖率不变

**预计工作量**: 1-2天

---

### 2.3 Simulator文件可继续拆分（低优先级结构债）🟢

**问题描述**:
- `simulator.py` 从3,550行降到749行
- `long_short_simulator.py` 从N/A降到441行
- 剩余内容：pricing / fill metadata / state transition glue

**当前状态**:
```
execution/simulator.py: 749行
├─ Pricing logic
├─ Fill metadata construction
└─ State transition glue

execution/long_short_simulator.py: 441行
├─ Long-short specific pricing
├─ Long-short fill metadata
└─ Long-short state transition glue
```

**影响**:
- 文件仍然较大（但已从3,550行降到749行）
- 但**职责已经相对清晰**
- **不影响功能正确性**

**优先级**: 🟢 **低**（可选优化）

**建议行动**:
1. 评估继续拆分的收益（边际收益递减）
2. 当前状态已经可接受，**不建议继续拆分**
3. 除非未来有明确的扩展需求

**预计工作量**: 2-3天（如果拆分）

---

## 3. 当前剩余的结构债

### 3.1 临时产物管理（低优先级）🟢

**问题描述**:
- 清理前repo-local临时产物约247.36 MB
- 需要更明确的落盘和忽略策略

**当前状态**:
```
临时产物:
├─ .tmp_shadow/ - Shadow测试输出
├─ .tmp_pyc/ - Python字节码缓存
├─ manual_*/ - 手动验证产物
└─ out/ - 其他输出
```

**影响**:
- 占用磁盘空间
- 可能误提交到git
- 但**不影响功能**

**优先级**: 🟢 **低**

**建议行动**:
1. 确认`.gitignore`已覆盖所有临时目录
2. 添加清理脚本：`tools/clean_temp.sh`
3. 在CI中自动清理临时产物

**预计工作量**: 0.5天

---

### 3.2 Gate事实重复（低优先级）🟢

**问题描述**:
- 当前gate事实在代码、测试、README、长计划文档之间重复出现
- 应该以manifest contract + 当前状态快照为主

**当前状态**:
```
Gate事实来源:
├─ shadow_suite_manifest.json (machine-readable)
├─ ENGINE_V2_CURRENT_STATUS_2026-04-25.md (human-readable)
├─ README.md (简要说明)
├─ 各种计划文档 (历史记录)
└─ 测试断言 (contract enforcement)
```

**影响**:
- 信息重复
- 可能出现不一致
- 但**当前已有明确优先级**

**优先级**: 🟢 **低**

**建议行动**:
1. 明确单一事实来源：`shadow_suite_manifest.json` + `ENGINE_V2_CURRENT_STATUS`
2. 其他文档只引用，不重复描述
3. 定期检查一致性

**预计工作量**: 1天

---

## 4. 不是技术债的项目

### 4.1 架构设计（Policy-based DDD）✅

**状态**: **不是技术债，是正确的架构选择**

V2采用Policy-based DDD架构，而非插件化架构。这是**经过深思熟虑的设计决策**，不是技术债。

**理由**:
- Policy模式比插件模式更轻量、类型安全
- 回测引擎的扩展点在编译期确定，不需要运行时插件
- 详见：`ENGINE_V2_ARCHITECTURE_OVERVIEW_2026-05-05.md` 第6节

### 4.2 Shadow Testing（117个用例）✅

**状态**: **不是技术债，是质量保证机制**

117个shadow cases用于V1/V2对比测试，这是**有意设计的质量保证机制**，不是技术债。

**价值**:
- 确保V2与V1功能一致
- 发现intentional divergence
- 为rollout提供信心

---

## 5. 技术债优先级矩阵

| 债务类型 | 优先级 | 影响 | 工作量 | 建议行动 |
|---------|--------|------|--------|---------|
| **生产环境rollout阻塞** | 🔴 最高 | 阻塞V2价值实现 | 10-15天 | **立即执行** |
| 测试文件继续拆分 | 🟡 中等 | 代码可读性 | 1-2天 | 评估收益后决定 |
| Simulator文件继续拆分 | 🟢 低 | 代码可读性 | 2-3天 | **不建议**（边际收益低） |
| 临时产物管理 | 🟢 低 | 磁盘空间 | 0.5天 | 有空时处理 |
| Gate事实重复 | 🟢 低 | 信息一致性 | 1天 | 有空时处理 |

---

## 6. 建议的债务清理路线图

### 阶段1: 生产环境rollout（必须）🔴

**目标**: 打开rollout gate，让V2可用于生产环境

**步骤**:
1. 实现production IO adapter（3天）
2. 实现production calendar adapter（2天）
3. 实现broker rule profile（2天）
4. 实现rollout observability（3天）
5. 获取implementation execution approval（1天）
6. 执行default entrypoint cutover（1天）
7. 灰度发布与监控（3天）

**预计时间**: 15天

**验收标准**:
- `rollout_gate = ready`
- V2可用于生产环境
- Web/AI/主项目可集成V2

---

### 阶段2: 可选优化（可选）🟡

**目标**: 进一步改善代码结构

**步骤**:
1. 评估测试文件继续拆分的收益（0.5天）
2. 如果收益明显，执行拆分（1-2天）
3. 添加临时产物清理脚本（0.5天）
4. 统一gate事实来源（1天）

**预计时间**: 3-4天

**验收标准**:
- 测试文件职责更单一
- 临时产物自动清理
- Gate事实来源统一

---

## 7. 不建议的债务清理

### 7.1 Simulator文件继续拆分 ❌

**理由**:
- 已从3,550行降到749行（**-78.9%**）
- 边际收益递减
- 当前状态已经可接受
- 继续拆分可能过度工程化

**建议**: **保持现状**，除非未来有明确的扩展需求

---

## 8. 总结

### 8.1 债务清理成果 ✅

V2项目经过多轮debt-stop清理，**结构债已得到显著改善**：

- ✅ 代码结构债：8个大文件拆分为23个模块，平均减少**-85%**
- ✅ 测试结构债：1个大文件拆分为6个专项测试，减少**-88.3%**
- ✅ 文档债务：过时计划废弃并归档，新增架构总览文档

### 8.2 剩余债务 ⚠️

**最大技术债**: 生产环境rollout阻塞（🔴 最高优先级）

其他债务均为**可选优化**，不影响功能正确性。

### 8.3 建议行动 🎯

1. **立即执行**: 生产环境rollout（15天）
2. **评估后决定**: 测试文件继续拆分（1-2天）
3. **不建议**: Simulator文件继续拆分（边际收益低）
4. **有空时处理**: 临时产物管理、Gate事实统一（1-2天）

---

## 附录：参考文档

- `ENGINE_V2_CURRENT_STATUS_2026-04-25.md` - 当前gate状态
- `ENGINE_V2_ARCHITECTURE_OVERVIEW_2026-05-05.md` - 架构总览
- `ENGINE_V2_DOCS_DEBT_CLEANUP_2026-05-05.md` - 文档清理记录
- `ARCHIVE_INDEX.md` - 历史文档索引

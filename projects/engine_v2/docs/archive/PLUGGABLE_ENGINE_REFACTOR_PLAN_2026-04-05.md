# 可插拔回测引擎完全重构方案

**文档版本**: 1.0
**创建日期**: 2026-04-05
**状态**: obsolete_not_executed
**废弃日期**: 2026-05-05
**废弃原因**: 本计划提出的插件化架构未被采纳。V2实际采用了Policy-based DDD架构（domain/execution/portfolio/accounting/analytics），该架构更轻量、类型安全且更适合回测引擎场景。本文档保留为历史审计，不代表当前或未来的架构方向。  

## 目录

- [1. 概述](#1-概述)
- [2. 重构目标](#2-重构目标)
- [3. 核心设计](#3-核心设计)
- [4. 实施计划](#4-实施计划)
- [5. 验收标准](#5-验收标准)
- [6. 风险控制](#6-风险控制)

---

## 1. 概述

### 1.1 背景

当前回测引擎存在以下固化问题：

- **信号生成方式固定**: 必须是 buy_signal_raw/sell_signal_raw 列
- **状态机逻辑固定**: 买入→持有→卖出，无法支持做空、对冲
- **分配策略固定**: TopN + 滚动分配，无法支持其他分配算法
- **净值计算固定**: 等权/加权，无法支持杠杆、保证金
- **执行模式固定**: vectorized/broker 两种，扩展困难

### 1.2 重构方案

采用**可插拔架构**，将回测流程分解为独立的插件阶段。

每个阶段可以独立替换插件，支持：
- 期货/期权回测
- 做空/对冲策略
- 风险平价/Kelly 仓位
- 实时回测/实盘对接
- 第三方插件生态

### 1.3 向后兼容

通过兼容层保持旧接口不变，现有代码无需修改。

---

## 2. 重构目标

### 2.1 功能目标

- 支持多资产类型: 股票、期货、期权、债券
- 支持复杂交易逻辑: 做空、对冲、套利
- 灵活的风险管理: VaR、Kelly、风险平价
- 实时回测: 对接实盘交易
- 插件生态: 第三方可贡献插件

### 2.2 质量目标

- 功能一致性: 回归测试 100% 通过
- 性能不回退: < 基线 + 20%
- 向后兼容: 旧代码无需修改
- 测试覆盖: 新代码覆盖率 > 80%
- 文档完整: 架构、API、迁移指南齐全

### 2.3 非目标

- 不改变现有功能: 只重构架构，不修改业务逻辑
- 不优化性能: 性能优化是后续工作
- 不删除旧代码: 保留兼容层


---

## 3. 核心设计

### 3.1 数据容器

统一的数据容器，贯穿整个回测流程：

- **MarketData**: 市场数据容器（prices, calendar, universe）
- **SignalData**: 信号数据容器（signals, raw_signals）
- **AllocationData**: 分配数据容器（positions, trade_segments）
- **ExecutionData**: 执行结果容器（net_value, trades, holdings）
- **EvaluationData**: 评估结果容器（metrics, charts）

### 3.2 插件协议

所有插件必须实现对应的协议接口：

- **DataSourcePlugin**: 数据源（load_market_data, get_trading_calendar）
- **SignalGeneratorPlugin**: 信号生成（generate_signals, validate_signals）
- **AllocationPlugin**: 分配策略（allocate, get_allocation_params）
- **ExecutionPlugin**: 执行引擎（execute, get_execution_mode）
- **EvaluationPlugin**: 评估器（evaluate, get_metrics_list）

### 3.3 流水线引擎

BacktestPipeline 负责编排插件执行流程：

1. 添加阶段（add_stage）
2. 运行流水线（run）
3. 获取结果（get_result）

### 3.4 主引擎

PluggableBacktestEngine 是对外的主接口：

1. 构建上下文（build_context）
2. 构建流水线（build_pipeline）
3. 运行回测（run）

### 3.5 兼容层

保持旧接口不变，内部委托给新引擎。

---

## 4. 实施计划

### 4.1 阶段划分

| 阶段 | 内容 | 文件数 | 预计时间 |
|------|------|--------|---------|
| 阶段 0 | 准备工作 | - | 0.5天 |
| 阶段 1 | 核心抽象层 | 7 | 3天 |
| 阶段 2 | 数据源插件 | 2 | 1天 |
| 阶段 3 | 信号生成插件 | 1 | 1天 |
| 阶段 4 | 分配插件 | 2 | 2天 |
| 阶段 5 | 执行引擎插件 | 2 | 2天 |
| 阶段 6 | 评估插件 | 1 | 1天 |
| 阶段 7 | 兼容层 | 3 | 1天 |
| 阶段 8 | 测试迁移 | 10+ | 3天 |
| 阶段 9 | 文档更新 | 3 | 2天 |
| 阶段 10 | 验证与优化 | - | 2天 |
| **总计** | | **30+** | **18.5天** |

### 4.2 核心文件清单

**核心抽象层** (7 个文件):
```
backtest/core/
├── data_models.py      # 数据容器
├── protocols.py        # 插件协议
├── context.py          # 回测上下文
├── cache_manager.py    # 缓存管理
├── plugin_manager.py   # 插件管理
├── pipeline.py         # 流水线引擎
└── engine.py           # 主引擎
```

**默认插件** (8 个文件):
```
backtest/plugins/
├── __init__.py
├── data_source/
│   ├── mysql_source.py
│   └── local_source.py
├── signal/
│   └── strategy_signal_generator.py
├── allocation/
│   ├── topn_rolling_allocator.py
│   └── equal_weight_allocator.py
├── execution/
│   ├── vectorized_executor.py
│   └── broker_executor.py
└── evaluation/
    └── default_evaluator.py
```

**兼容层** (3 个文件):
```
backtest/engine.py      # 向后兼容接口
config/models.py        # 扩展配置模型
config/config.ini       # 新增配置段
```

**测试文件** (10+ 个文件):
```
tests/
├── test_core_*.py
├── test_plugin_*.py
├── test_refactor_regression.py
└── test_backward_compatibility.py
```

**文档文件** (3 个文件):
```
docs/
├── architecture/PLUGGABLE_ENGINE.md
├── api/PLUGIN_API.md
└── MIGRATION_GUIDE.md
```


### 4.3 详细执行步骤

#### 阶段 0: 准备工作 (0.5天)

**目标**: 冻结当前功能基线

**步骤**:
1. 创建重构分支 `refactor/pluggable-engine`
2. 运行完整测试套件，记录基线
3. 建立回归测试清单

**验收**:
```bash
git checkout -b refactor/pluggable-engine
pytest tests/ -v > baseline_tests.txt
python tools/perf_smoke.py > baseline_perf.json
python tools/check_topn_slice.py --date 2025-05-16 --top 10 > baseline_topn.txt
git add baseline_*.txt baseline_*.json
git commit -m "冻结重构前功能基线"
```

#### 阶段 1: 核心抽象层 (3天)

**目标**: 实现核心抽象层

**步骤**:
1. 创建 `backtest/core/data_models.py`
2. 创建 `backtest/core/protocols.py`
3. 创建 `backtest/core/context.py`
4. 创建 `backtest/core/cache_manager.py`
5. 创建 `backtest/core/plugin_manager.py`
6. 创建 `backtest/core/pipeline.py`
7. 创建 `backtest/core/engine.py`

**验收**:
```bash
pytest tests/test_core_*.py -v
```

#### 阶段 2-6: 插件迁移 (7天)

**目标**: 将现有功能迁移到插件系统

**步骤**:
- 阶段 2: 数据源插件 (1天)
- 阶段 3: 信号生成插件 (1天)
- 阶段 4: 分配插件 (2天)
- 阶段 5: 执行引擎插件 (2天)
- 阶段 6: 评估插件 (1天)

**验收**:
```bash
pytest tests/test_plugin_*.py -v
```

#### 阶段 7: 兼容层 (1天)

**目标**: 实现向后兼容

**步骤**:
1. 修改 `backtest/engine.py` 添加兼容层
2. 扩展 `config/models.py` 支持引擎配置
3. 更新 `config/config.ini` 新增配置段

**验收**:
```bash
pytest tests/test_backward_compatibility.py -v
```

#### 阶段 8: 测试迁移 (3天)

**目标**: 完整回归测试

**步骤**:
1. 创建 `tests/test_refactor_regression.py`
2. 创建 `tests/test_pluggable_engine.py`
3. 运行完整测试套件

**验收**:
```bash
pytest tests/test_refactor_regression.py -v
pytest tests/ -v
```

#### 阶段 9: 文档更新 (2天)

**目标**: 完善文档

**步骤**:
1. 创建 `docs/architecture/PLUGGABLE_ENGINE.md`
2. 创建 `docs/api/PLUGIN_API.md`
3. 创建 `docs/MIGRATION_GUIDE.md`
4. 更新 `README.md` 和 `CLAUDE.md`

**验收**:
- 文档可读性检查
- 示例代码可运行

#### 阶段 10: 验证与优化 (2天)

**目标**: 最终验收

**验收清单**:
```bash
# 1. 完整测试套件
pytest tests/ -v

# 2. 性能测试
python tools/perf_smoke.py

# 3. TopN 验证
python tools/check_topn_slice.py --date 2025-05-16 --top 10

# 4. CI 测试
python tools/ci_smoke.py

# 5. 代码质量
python -m black --check backtest/core/ backtest/plugins/
python -m flake8 backtest/core/ backtest/plugins/ --max-line-length=100
```

---

## 5. 验收标准

### 5.1 功能验收

| 项目 | 标准 | 验证方法 |
|------|------|---------|
| 单票回测结果 | 与旧引擎一致 | test_single_stock_result_matches_legacy |
| 组合回测结果 | 与旧引擎一致 | test_portfolio_result_matches_legacy |
| TopN 信号提取 | 与基线一致 | check_topn_slice.py |
| 分配结果 | 与基线一致 | test_allocation_result_unchanged |
| 净值曲线 | 与基线一致 | test_net_value_curve_unchanged |
| 评估指标 | 与基线一致 | test_metrics_unchanged |

### 5.2 性能验收

| 项目 | 标准 | 验证方法 |
|------|------|---------|
| 单票回测 | < 基线 + 20% | perf_smoke.py |
| 批量回测 | < 基线 + 20% | profile_backtest.py |
| 内存占用 | < 基线 + 20% | memory_profiler |
| 缓存命中率 | > 80% | cache_manager.get_stats() |

### 5.3 兼容性验收

| 项目 | 标准 | 验证方法 |
|------|------|---------|
| 旧配置文件 | 仍然可用 | test_legacy_config_works |
| 旧 API | 仍然可用 | test_legacy_api_works |
| 旧策略代码 | 无需修改 | test_legacy_strategy_works |
| 旧测试 | 全部通过 | pytest tests/ -v |

### 5.4 文档验收

| 项目 | 标准 | 验证方法 |
|------|------|---------|
| 架构文档 | 完整清晰 | 人工审查 |
| API 文档 | 完整清晰 | 人工审查 |
| 迁移指南 | 完整清晰 | 人工审查 |
| 示例代码 | 可运行 | 运行示例 |


---

## 6. 风险控制

### 6.1 风险识别

| 风险 | 概率 | 影响 | 应对措施 |
|------|------|------|---------|
| 功能回退 | 中 | 高 | 完整回归测试 |
| 性能下降 | 中 | 中 | 性能基准测试 |
| 测试覆盖不足 | 低 | 高 | 测试覆盖率 > 80% |
| 文档不完善 | 低 | 中 | 文档审查 |
| 时间超期 | 中 | 低 | 分阶段验收 |

### 6.2 回滚计划

如果重构失败，可以快速回滚：

```bash
# 1. 切换配置
sed -i 's/mode = pluggable/mode = legacy/' config/config.ini

# 2. 重启服务
python main.py

# 3. 验证
pytest tests/test_offline_smoke.py
```

### 6.3 渐进式迁移

采用**渐进式迁移**策略，降低风险：

**阶段 1: 并行运行** (1-2周)
- 新旧引擎并存
- 配置开关控制
- 验证功能一致性

**阶段 2: 逐步切换** (2-3周)
- 先切换非关键路径（评估器）
- 再切换中等风险路径（分配器）
- 最后切换核心路径（信号生成、执行引擎）

**阶段 3: 完全切换** (1周)
- 默认使用新引擎
- 旧引擎标记为 deprecated
- 更新文档和示例

---

## 7. 配置示例

### 7.1 配置文件

```ini
# config/config.ini

[engine]
# 引擎模式: legacy (旧引擎) / pluggable (新引擎)
mode = legacy

# 插件选择（仅在 pluggable 模式下生效）
data_source = mysql
signal_generator = strategy
allocator = topn_rolling
executor = vectorized
evaluator = default
```

### 7.2 使用示例

**基本用法**:
```python
from backtest.core.engine import PluggableBacktestEngine

engine = PluggableBacktestEngine(config)

result = engine.run(
    run_id='my_backtest',
    start_time='20200101',
    end_time='20201231',
    universe=['000001.SZ', '000002.SZ'],
    trade_func=strategy.trade_function,
    spec=spec,
)

print(result.metrics)
```

**自定义插件**:
```python
# 1. 实现插件协议
class MyCustomAllocator:
    def allocate(self, signal_data, market_data, ctx):
        # 自定义分配逻辑
        ...
        return AllocationData(...)
    
    def get_allocation_params(self):
        return {'strategy': 'custom'}

# 2. 注册插件
from backtest.core.plugin_manager import get_plugin_manager
pm = get_plugin_manager()
pm.register('allocator', 'my_custom', MyCustomAllocator)

# 3. 配置使用
config.engine.allocator = 'my_custom'

# 4. 运行
result = engine.run(...)
```

---

## 8. 扩展功能示例

### 8.1 期货支持

```python
# backtest/plugins/execution/futures_executor.py
class FuturesExecutor:
    def __init__(self, margin_ratio=0.15, leverage=1.0):
        self.margin_ratio = margin_ratio
        self.leverage = leverage
    
    def execute(self, allocation_data, market_data, ctx):
        # 期货执行逻辑：保证金、杠杆、强平
        ...
        return ExecutionData(...)

# 注册并使用
pm.register('executor', 'futures', FuturesExecutor)
config.engine.executor = 'futures'
```

### 8.2 做空支持

```python
# backtest/plugins/execution/long_short_executor.py
class LongShortExecutor:
    def execute(self, allocation_data, market_data, ctx):
        # 多空执行逻辑
        for pos in positions:
            if pos['side'] == 'long':
                # 做多：价格上涨盈利
                pnl = (price / entry_price - 1) * position_value
            else:
                # 做空：价格下跌盈利
                pnl = (1 - price / entry_price) * position_value
        ...
        return ExecutionData(...)
```

### 8.3 风险平价分配

```python
# backtest/plugins/allocation/risk_parity_allocator.py
class RiskParityAllocator:
    def allocate(self, signal_data, market_data, ctx):
        # 计算历史波动率
        volatilities = [calculate_volatility(code) for code in codes]
        
        # 风险平价：权重与波动率成反比
        inv_vol = 1.0 / np.array(volatilities)
        weights = inv_vol / inv_vol.sum()
        
        return AllocationData(positions=positions, ...)
```

---

## 9. 验收脚本

### 9.1 完整验收脚本

```bash
#!/bin/bash
# tools/validate_refactor.sh

set -e

echo "========================================="
echo "可插拔引擎重构验收"
echo "========================================="

# 1. 代码格式检查
echo "[1/10] 代码格式检查..."
python -m black --check backtest/core/ backtest/plugins/

# 2. 类型检查
echo "[2/10] 类型检查..."
python -m mypy backtest/core/ backtest/plugins/ --ignore-missing-imports

# 3. 单元测试
echo "[3/10] 单元测试..."
pytest tests/test_core_*.py tests/test_plugin_*.py -v

# 4. 回归测试
echo "[4/10] 回归测试..."
pytest tests/test_refactor_regression.py -v

# 5. 完整测试套件
echo "[5/10] 完整测试套件..."
pytest tests/ -v -x

# 6. 性能测试
echo "[6/10] 性能测试..."
python tools/perf_smoke.py

# 7. TopN 验证
echo "[7/10] TopN 验证..."
python tools/check_topn_slice.py --date 2025-05-16 --top 10

# 8. CI Smoke 测试
echo "[8/10] CI Smoke 测试..."
python tools/ci_smoke.py

# 9. 文档检查
echo "[9/10] 文档检查..."
test -f docs/architecture/PLUGGABLE_ENGINE.md
test -f docs/api/PLUGIN_API.md
test -f docs/MIGRATION_GUIDE.md

# 10. 向后兼容性检查
echo "[10/10] 向后兼容性检查..."
pytest tests/test_backward_compatibility.py -v

echo ""
echo "========================================="
echo "✅ 所有验收测试通过！"
echo "========================================="
```

### 9.2 执行验收

```bash
# 赋予执行权限
chmod +x tools/validate_refactor.sh

# 运行验收
./tools/validate_refactor.sh

# 如果全部通过，创建 PR
git push origin refactor/pluggable-engine
gh pr create \
  --title "feat: 可插拔回测引擎重构" \
  --body "完整重构方案见 projects/engine_v2/docs/PLUGGABLE_ENGINE_REFACTOR_PLAN_2026-04-05.md" \
  --base master \
  --head refactor/pluggable-engine
```

---

## 10. 总结

本重构方案采用**可插拔架构**，将回测流程分解为独立的插件阶段，实现：

✅ **功能扩展**: 支持期货、期权、做空、对冲  
✅ **灵活配置**: 可以自由组合不同插件  
✅ **向后兼容**: 旧代码无需修改  
✅ **插件生态**: 第三方可以贡献插件  
✅ **实盘对接**: 支持实时回测和实盘交易  

**预计工期**: 18.5 天  
**风险等级**: 中等（有完整回归测试和回滚计划）  
**收益**: 长期架构优化，支持未来扩展  

**建议执行时机**: 论文发表后，如需产品化或商业化时执行。

---

## 附录：参考文档

- [可插拔引擎架构文档](PLUGGABLE_ENGINE.md)
- [插件 API 参考](../api/PLUGIN_API.md)
- [迁移指南](../MIGRATION_GUIDE.md)
- [当前架构文档](CURRENT_ARCHITECTURE.md)
- [技术债清理计划](TECH_DEBT_REMEDIATION_PLAN_2026-04-04.md)


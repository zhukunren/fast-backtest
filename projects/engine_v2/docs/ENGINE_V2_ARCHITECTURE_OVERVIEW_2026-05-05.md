# Engine V2 Architecture Overview

**文档状态**: active architecture reference
**创建日期**: 2026-05-05
**适用范围**: `projects/engine_v2/` 独立子项目

---

## 1. 架构概述

Engine V2 采用 **Policy-based DDD (Domain-Driven Design)** 架构，而非插件化架构。这是一个清晰分层、类型安全、测试友好的现代回测引擎设计。

### 1.1 核心设计原则

- **Protocol-based Policy 模式**: 使用 Python Protocol 定义策略接口，比传统插件系统更轻量、类型安全
- **领域驱动设计**: 核心业务概念（Order, Fill, Position, Intent）作为不可变领域模型
- **清晰的职责分层**: domain → execution → portfolio → accounting → analytics
- **强类型约束**: 使用 dataclass + Protocol，编译期类型检查
- **渐进式演进**: 通过 adapter gate 控制 rollout 节奏，shadow testing 保证正确性

---

## 2. 分层架构

```
src/engine_v2/
├── domain/              # 领域模型层（不可变数据结构）
│   ├── enums.py         # 枚举类型（ExecutionSide, OrderType, TimeInForce等）
│   ├── orders.py        # Order 领域模型
│   ├── fills.py         # Fill 领域模型
│   ├── positions.py     # PositionLot 领域模型
│   ├── intents.py       # SignalIntent / TargetIntent 领域模型
│   ├── rejections.py    # OrderRejection 领域模型
│   ├── events.py        # OrderEvent 领域模型
│   ├── ledger.py        # CashLedger / LedgerTotals 领域模型
│   ├── snapshots.py     # DailyLedgerSnapshot 领域模型
│   └── instruments.py   # InstrumentId / InstrumentMeta 领域模型
│
├── execution/           # 执行层（订单执行模拟）
│   ├── protocols.py     # ExecutionPolicy 协议定义
│   ├── simulator.py     # Long-only 执行模拟器
│   ├── long_short_simulator.py  # Long-short 执行模拟器
│   ├── fill_model.py    # 成交模型（价格、滑点）
│   ├── slippage.py      # 滑点模型
│   ├── fees.py          # 手续费模型
│   ├── taxes.py         # 税费模型（印花税）
│   ├── tradability.py   # 可交易性检查（涨跌停、停牌）
│   ├── rejections.py    # 拒单逻辑
│   ├── margin.py        # 保证金计算
│   ├── borrow.py        # 融券借券
│   ├── orderbook_liquidity.py      # 订单簿流动性
│   ├── cash_margin_closeout.py    # 现金/保证金强平
│   ├── long_short_borrow_locate.py # 融券定位
│   ├── long_short_maintenance_closeout.py  # 维持保证金强平
│   ├── order_control.py            # GTC控制订单
│   ├── fill_rejections.py          # 成交拒绝构造器
│   ├── attempt_orchestration.py   # 尝试编排
│   ├── run_end_orchestration.py   # 运行结束编排
│   ├── fill_state_transitions.py  # 成交状态转换
│   ├── attempt_decisions.py       # 尝试决策
│   └── terminal_rejections.py     # 终端拒单编排
│
├── portfolio/           # 组合层（订单生成与仓位管理）
│   ├── protocols.py     # PortfolioPolicy 协议定义
│   ├── context.py       # PortfolioContext（持仓、现金状态）
│   ├── rebalance.py     # 再平衡逻辑
│   ├── order_builder.py # 订单构造器
│   ├── sizers.py        # 仓位sizing（等权、风险平价等）
│   ├── rankers.py       # 信号排序
│   ├── constraints.py   # 组合约束（最大持仓数、行业集中度等）
│   ├── normalizer.py    # 权重归一化
│   └── overlays.py      # 组合叠加层（风控、对冲等）
│
├── accounting/          # 会计层（账簿、盈亏计算）
│   ├── protocols.py     # AccountingPolicy 协议定义
│   ├── book.py          # 账簿（现金流、持仓记账）
│   ├── long_short_book.py  # 多空账簿
│   ├── lot_matcher.py   # 批次匹配（FIFO/LIFO）
│   ├── pnl.py           # 盈亏计算
│   ├── valuation.py     # 估值（市值、净值）
│   └── snapshots.py     # 账簿快照
│
├── analytics/           # 分析层（评估、归因、报告）
│   ├── protocols.py     # AnalyticsPolicy 协议定义
│   ├── assess.py        # 绩效评估（夏普、最大回撤等）
│   ├── curve.py         # 净值曲线
│   ├── attribution.py   # 收益归因
│   ├── diagnostics.py   # 诊断信息
│   ├── broker_report.py # 券商报告格式
│   ├── trade_log.py     # 交易日志
│   ├── order_events.py  # 订单事件分析
│   ├── replay.py        # 回放分析
│   └── reporters.py     # 报告生成器
│
├── data/                # 数据层（市场数据、日历、宇宙）
│   ├── bundle.py        # MarketDataBundle（价格面板）
│   ├── price_panel.py   # 价格面板（OHLCV）
│   ├── calendar.py      # 交易日历
│   ├── universe.py      # 股票池
│   ├── providers.py     # 数据提供者协议
│   ├── benchmark.py     # 基准数据
│   └── corporate_actions.py  # 公司行动（分红、拆股）
│
├── strategy/            # 策略层（策略协议与适配器）
│   ├── protocol.py      # Strategy 协议定义
│   ├── legacy_signal_adapter.py  # V1信号适配器
│   └── target_adapter.py         # 目标仓位适配器
│
├── api/                 # API层（对外接口）
│   ├── models.py        # EngineRequest / RunResult / RunSpec
│   ├── runner.py        # run_backtest_v2() 主入口
│   └── errors.py        # 异常定义
│
└── adapters/            # 适配器层（CLI、Web、Shadow测试）
    ├── cli.py           # CLI入口
    ├── shadow.py        # Shadow测试适配器
    ├── shadow_runner.py # Shadow运行器
    ├── shadow_v1_bridge.py  # V1桥接
    ├── shadow_diff.py   # V1/V2差异分析
    ├── shadow_contracts.py  # Shadow合约
    ├── shadow_case_registry.py  # Shadow用例注册表
    ├── shadow_cases/    # Shadow用例家族
    │   ├── basic.py
    │   ├── control.py
    │   ├── cash.py
    │   ├── microstructure.py
    │   └── trade_function.py
    ├── runtime.py       # 运行时适配器
    ├── runtime_surfaces.py  # 运行时表面合约
    ├── production_contracts.py  # 生产合约描述符
    ├── gate_assessment.py   # Gate评估
    ├── gate_production_evidence.py  # 生产证据
    ├── app.py           # 应用适配器
    ├── web.py           # Web适配器
    ├── ai.py            # AI适配器
    ├── mysql.py         # MySQL适配器
    ├── csv_export.py    # CSV导出
    └── plotting.py      # 绘图适配器
```

---

## 3. 核心流程

### 3.1 回测主流程

```python
# api/runner.py: run_backtest_v2()

1. Strategy.generate_intents()
   ↓ 生成交易意图（SignalIntent / TargetIntent）

2. PortfolioPolicy.build_orders()
   ↓ 根据意图构造订单（Order）

3. ExecutionPolicy.simulate()
   ↓ 模拟订单执行，生成成交（Fill）和拒单（OrderRejection）

4. AccountingPolicy.build_ledger()
   ↓ 根据成交构建账簿（CashLedger）和持仓（PositionLot）

5. AnalyticsPolicy.build_diagnostics()
   ↓ 生成诊断信息和绩效指标

6. 返回 RunResult
```

### 3.2 Policy 协议示例

```python
# execution/protocols.py
class ExecutionPolicy(Protocol):
    def simulate(
        self,
        orders: Sequence[Order],
        market_data: MarketDataBundle,
        run_spec: RunSpec,
    ) -> ExecutionResult:
        """模拟订单执行，返回成交和拒单"""
        ...

# portfolio/protocols.py
class PortfolioPolicy(Protocol):
    def build_orders(
        self,
        intents: Sequence[IntentLike],
        context: PortfolioContext,
    ) -> PortfolioBuildResult:
        """根据意图构造订单"""
        ...

# accounting/protocols.py
class AccountingPolicy(Protocol):
    def build_ledger(
        self,
        orders: Sequence[Order],
        fills: Sequence[Fill],
        rejections: Sequence[OrderRejection],
        market_data: MarketDataBundle,
        run_spec: RunSpec,
    ) -> tuple[Sequence[CashLedger], Sequence[PositionLot]]:
        """构建账簿和持仓"""
        ...
```

---

## 4. 与V1的对比

| 维度 | V1 (旧引擎) | V2 (新引擎) |
|------|------------|------------|
| **架构模式** | 过程式 + 固化流程 | Policy-based DDD |
| **扩展性** | 固化（buy/sell信号、TopN分配） | 灵活（可替换Policy） |
| **类型安全** | 弱类型（dict传递） | 强类型（dataclass + Protocol） |
| **测试策略** | 端到端测试 | Shadow testing（117个用例） |
| **支持资产** | 仅股票 | 股票 + 期货 + 期权（架构支持） |
| **支持策略** | 仅做多 | 做多 + 做空 + 对冲 |
| **执行模式** | vectorized / broker | 可插拔ExecutionPolicy |
| **账簿模式** | 简单现金账簿 | 支持保证金、融券、强平 |

---

## 5. 当前状态（2026-05-05）

### 5.1 Gate 状态

- `replace_gate = ready`: 可作为V1的替代诊断工具
- `adapter_gate = ready`: V2内部adapter接口已稳定
- `rollout_gate = not_ready`: 生产环境rollout仍关闭

### 5.2 已实现能力

✅ Long-only / long-short 执行模拟
✅ 保证金、融券、强平逻辑
✅ 117个shadow cases覆盖V1/V2对比
✅ GTC控制订单、订单簿流动性
✅ 现金结算、资金链、残量处理
✅ 差异驱动的payload投影

### 5.3 待实现能力（rollout gate关闭）

❌ 生产IO适配器（MySQL/文件数据源）
❌ 生产日历/公司行动适配器
❌ 券商规则配置
❌ Rollout可观测性（监控/回滚）
❌ 默认入口切换
❌ Web/AI/主项目集成

---

## 6. 为什么不采用插件化架构？

2026-04-05曾有一份`PLUGGABLE_ENGINE_REFACTOR_PLAN`提出插件化重构，但未被采纳，原因如下：

### 6.1 Policy模式优于插件模式

| 维度 | 插件模式 | Policy模式（V2采用） |
|------|---------|---------------------|
| **类型安全** | 运行时检查 | 编译期检查（Protocol） |
| **IDE支持** | 弱（动态加载） | 强（静态类型） |
| **测试复杂度** | 高（需要插件注册机制） | 低（直接依赖注入） |
| **学习曲线** | 陡峭（插件生命周期） | 平缓（标准Python） |
| **性能开销** | 高（动态查找） | 低（静态绑定） |

### 6.2 回测引擎不需要运行时插件

- 回测引擎的"扩展点"在**编译期**确定（选择哪个Policy实现）
- 不需要**运行时**动态加载插件（不像IDE、浏览器）
- Policy模式已经提供足够的灵活性

### 6.3 实际演进路径更优

V2实际采用的Policy-based DDD架构：
- 更轻量（无插件管理器、注册表）
- 更类型安全（Protocol静态检查）
- 更易测试（直接mock Policy）
- 更易理解（标准Python模式）

---

## 7. 参考文档

- `ENGINE_V2_CURRENT_STATUS_2026-04-25.md` - 当前gate状态
- `ENGINE_V2_CHANGE_WORKFLOW_RULE_2026-04-07.md` - 推进规则
- `ARCHIVE_INDEX.md` - 历史文档索引
- `PLUGGABLE_ENGINE_REFACTOR_PLAN_2026-04-05.md` - 已废弃的插件化方案（obsolete_not_executed）

---

## 8. 快速开始

### 8.1 运行Shadow测试

```powershell
cd projects/engine_v2
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir .tmp_shadow
```

### 8.2 运行测试套件

```powershell
python -m pytest tests/test_cli_shadow_manifest_contract.py -q
python -m pytest tests/test_cli_shadow_cash_cases.py -q
python -m pytest tests/test_cli_shadow_orderbook_cases.py -q
python -m pytest tests -q
```

### 8.3 使用V2 API

```python
from engine_v2.api.models import EngineRequest, RunSpec
from engine_v2.api.runner import run_backtest_v2

request = EngineRequest(
    run_spec=RunSpec(
        start_date="20200101",
        end_date="20201231",
        universe=("000001.SZ", "000002.SZ"),
        initial_cash=1_000_000.0,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
    ),
    strategy=my_strategy,
    portfolio_policy=my_portfolio_policy,
    execution_policy=my_execution_policy,
    accounting_policy=my_accounting_policy,
)

result = run_backtest_v2(request)
print(result.diagnostics)
```

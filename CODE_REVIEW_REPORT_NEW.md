# 急速回测系统 - 深度代码审查报告

**审查日期**: 2026-02-06
**系统**: 急速回测系统（高性能股票回测框架）
**范围**: 数据处理流程、架构设计、分层抽象

---

## 📋 执行摘要

该系统是一个设计良好的量化回测框架，采用模块化架构和多进程并行化。但在**数据处理流程**、**分层抽象**和**系统可靠性**方面存在多个值得改进的地方。

### 本次修复进展（2026-02-06）
- 统一状态机：策略与引擎全部改用 `backtest.state_machine.apply_trade_state_machine`，移除了旧版重复实现与 `stock_code` 形参不兼容的报错源。
- 信号合并判重：`backtest/signal_processor.py` 现在按 `trade_date + stock_code` 判重，避免跨标的同日信号被误报重复。
- 执行策略传递：`backtest_all_stocks` 支持显式传入 `execution_policy`，并由 `run_portfolio_backtest` 透传，便于不同策略/配置共存。
- 全局存储解耦：`core/global_store` 重写为实例化存储，取消模块级 dict 代理，`core/__init__` 仅保留兼容导出。

### 核心问题

1. **数据处理的隐性契约** - 多个地方依赖排序但缺少验证
2. **状态机逻辑重复** - 相同逻辑在3处独立实现
3. **接口契约不清晰** - 信号列命名和数据流动不一致
4. **全局状态管理混乱** - MemoryStore 和全局变量导致的耦合
5. **缺少防御性编程** - 浮点数比较和边界条件处理不足
6. **并发安全隐患** - Joblib 多进程与全局状态的冲突

### 影响程度

- **功能正确性**: ⚠️ 中等 - 大多数情况正确，但极端场景可能出现错误
- **可维护性**: ⚠️ 中等 - 代码重复导致维护成本高
- **可靠性**: ⚠️ 中等 - 缺少验证和错误处理
- **可测试性**: ⚠️ 低 - 全局状态使单元测试困难

---

## 🔧 已知BUG修复状态

### ✅ 已修复: apply_trade_state_machine 函数签名兼容性

**状态**: 已修复

**原问题**: 函数定义在 `backtest/state_machine.py:215`，但多个调用点传入了 `stock_code` 参数：
- `backtest/engine.py:784-790`
- `tests/test_state_machine.py:40-46, 51-56`
- `tests/test_execution_semantics.py:34-40`

**修复方案**: 在函数签名中添加了可选的 `stock_code` 参数（第221行）：
```python
def apply_trade_state_machine(
    buy_raw: np.ndarray,
    sell_raw: np.ndarray,
    trade_dates: np.ndarray | None = None,
    *,
    print_on_shift: bool = True,
    stock_code: str | None = None,  # ← 已添加，用于兼容旧调用
) -> Tuple[np.ndarray, np.ndarray]:
```

**验证**: 所有调用点均能正常工作，不会抛出 `TypeError`。

---

## 一、数据处理流程的不足

### 1.1 隐性排序依赖 - 缺少断言和验证

**问题位置**
```
backtest/engine.py:128-129           build_trades_from_signals()
backtest/trading_processor.py:218,354 save_paper_trading_data(), extract_trade_merage_segment_fast()
backtest/signal_processor.py:512,624  save_signal_data()
```

**问题描述**

系统在多个地方对数据的排序有隐性依赖，但仅在某些地方执行排序，之后完全假设数据已排序。

```python
# engine.py:128-129
df.sort_index(inplace=True)

# 之后的代码直接依赖排序，但没有验证
for i in range(n):
    sig = directions[i]
    if not holding and sig == 'buy':
        if i < n - 1:  # 假设 i+1 对应的是下一个交易日
            entry_idx = i + 1
            entry_price = opens[entry_idx]  # 使用未验证的索引
```

**风险分析**

- **数据重组但未重新排序**: 上游数据被 `reset_index()` 或重新组织后，索引顺序可能改变
- **T+1 执行错误**: 状态机会操作错误的日期对应的价格
- **无声的错误**: 不会抛出异常，只会产生错误的回测结果

**建议修复**

```python
def build_trades_from_signals(df, signal_df=None, stock_code=None, use_stop_loss=False):
    """从买卖信号构建交易详细记录（改进版）"""
    df = df.copy()
    df.columns = df.columns.astype(str).str.lower()

    # 步骤1: 规范化和排序
    if 'trade_date' in df.columns:
        df = df.set_index('trade_date')
    df.index = pd.to_datetime(df.index)
    df.sort_index(inplace=True)

    # ✅ 步骤2: 验证排序结果（新增）
    assert df.index.is_monotonic_increasing, (
        f"排序失败：DataFrame不是单调递增。"
        f"范围: {df.index[0]} → {df.index[-1]}"
    )
    assert not df.index.duplicated().any(), (
        f"存在重复的trade_date: {df.index[df.index.duplicated()].unique()}"
    )

    # 继续原逻辑...
```

---

### 1.2 日期规范化不一致

**问题位置**

```
backtest/signal_processor.py:507,512      .dt.normalize() 被调用
backtest/trading_processor.py:180         .dt.normalize() 被调用
backtest/trading_processor.py:211         缺少 .dt.normalize()
data/data_loader.py:87-92                 本地数据有特殊处理
```

**问题描述**

不同模块对 `trade_date` 的规范化处理不一致，某些地方调用 `.dt.normalize()`，某些地方不调用。时间戳可能包含或不包含时间部分。

**风险分析**

- **日期匹配失败**: `pd.Timestamp('2025-05-16 10:30:00') != pd.Timestamp('2025-05-16')`
- **跨模块数据不兼容**: 从一个模块传来的日期可能无法在另一个模块中使用
- **性能下降**: 日期查询可能失效，导致回退到较慢的比较算法

**建议修复**

```python
# core/data_utils.py
def normalize_trade_date(df: pd.DataFrame, col: str = 'trade_date') -> pd.DataFrame:
    """统一规范化 trade_date 列为纯日期格式（无时间部分）"""
    if col not in df.columns:
        return df.copy()

    df = df.copy()
    df[col] = pd.to_datetime(df[col], errors='raise')
    df[col] = df[col].dt.normalize()

    if df[col].isna().any():
        bad_rows = df[df[col].isna()][['trade_date']].head(5)
        raise ValueError(f"规范化后存在NaT值。示例:\n{bad_rows}")

    return df
```

---

### 1.3 浮点数比较缺少容差

**问题位置**

```
backtest/signal_processor.py:272-277      _precheck_tradable() 中的价格检查
backtest/constraints.py                   涨停判定逻辑
```

**问题描述**

系统在判定涨停、停牌等约束时，使用严格相等比较浮点数，这可能导致由于浮点数精度问题的错误判定。

**风险分析**

- **精度误差**: 浮点数运算可能有1e-15的误差
- **边界情况失手**: 恰好在涨停边界的股票可能判定错误
- **不一致的处理**: 不同机器、不同Python版本的结果可能不同

**建议修复**

```python
# core/constants.py
import math

FLOAT_TOLERANCE = 1e-9

def is_finite_price(price, min_val: float = 0.001) -> bool:
    """检查价格是否为有效的、有限的、正数浮点数"""
    try:
        p = float(price)
        return (
            math.isfinite(p) and
            p >= min_val and
            not math.isclose(p, 0, abs_tol=FLOAT_TOLERANCE)
        )
    except (ValueError, TypeError):
        return False

def price_gte(a: float, b: float, tolerance: float = FLOAT_TOLERANCE) -> bool:
    """浮点数价格大于等于比较（考虑容差）"""
    return a > b - tolerance
```

---

## 二、分层抽象的漏洞

### 2.1 状态机逻辑重复 - 代码破碎性

**问题位置**

```
backtest/engine.py:151-232           build_trades_from_signals() 中的状态机
backtest/engine.py:332-347           build_daily_equity_curve() 中的状态机
backtest/state_machine.py:98-157     _apply_trade_state_machine_py()
```

**问题描述**

系统中存在**3个独立的状态机实现**，逻辑相似但有细微差别。

**版本对比**

```python
# 版本1: engine.py:157-167 (交易记录构建)
for i in range(n):
    if not holding and sig == 'buy':
        if i < n - 1:
            entry_idx = i + 1

# 版本2: engine.py:334-341 (持仓状态计算)
for i in range(n):
    if prev == 0 and e:
        curr = 1 if not x else 0

# 版本3: state_machine.py:114-155 (纯粹T+1信号转换)
for i in range(n):
    if not in_trade:
        if buy_raw[i] and i < n - 1:
            buy_trade[i] = True
```

**风险分析**

- 三个版本的**状态转移规则不一致**
- 修改一个版本时容易遗漏其他版本
- 很难进行单元测试

---

### 2.2 信号列命名混乱 - 接口不清晰

**问题位置**

```
core/constants.py                  信号列常量定义
backtest/engine.py:751-801         信号列处理和转换
backtest/signal_processor.py:499   使用信号列
backtest/trading_processor.py:244  混合使用多种列
```

**问题描述**

系统定义了多个相似的信号列，但各自的含义和用途不够清晰：

```python
SIGNAL_COL_BUY_RAW = "buy_signal_raw"      # 策略输出的原始买入信号
SIGNAL_COL_SELL_RAW = "sell_signal_raw"    # 策略输出的原始卖出信号
SIGNAL_COL_BUY = "buy_signal"              # 应用状态机后的买入信号
SIGNAL_COL_SELL = "sell_signal"            # 应用状态机后的卖出信号
SIGNAL_COL_DIRECTION = "direction"         # 合并的方向指标
```

不同模块对这些列的理解不一致，导致数据流混乱。

---

### 2.3 执行策略(ExecutionPolicy)的泄漏

**问题位置**

```
backtest/engine.py:124,193,312      多处直接调用 get_execution_policy()
backtest/state_machine.py:18        同样直接调用
```

**问题描述**

执行策略以全局配置的形式被访问，导致多个模块都隐式依赖此全局状态。

**风险分析**

- **难以进行单元测试**: 需要复杂的mock来替换全局配置
- **隐性的模块依赖**: 改变执行策略时无法确定哪些模块会受影响
- **多进程环境下的混乱**: Joblib多进程时全局状态的同步问题

**建议修复**

将 ExecutionPolicy 作为参数传入而不是全局获取：

```python
def build_trades_from_signals(
    df: pd.DataFrame,
    signal_df: pd.DataFrame = None,
    stock_code: str = None,
    use_stop_loss: bool = False,
    execution_policy: ExecutionPolicy = None,  # ← 添加此参数
) -> pd.DataFrame:
    if execution_policy is None:
        execution_policy = get_execution_policy()
```

---

## 三、系统可靠性问题

### 3.1 全局状态管理混乱 - MemoryStore 和全局变量

**问题位置**

```
core/global_store.py:36-55          模块级全局变量
core/global_store.py:58-76          MemoryStore 类设计
backtest/engine.py:26-27            _STRATEGY_READY 和 _STRATEGY_TOKEN
```

**问题描述**

系统使用多种全局状态管理方式：

```python
# 方式1: 模块级全局变量
signal_data_dict: Dict[str, pd.DataFrame] = {}
stock_data_dict: Dict[str, pd.DataFrame] = {}

# 方式2: MemoryStore 试图包装全局状态
class MemoryStore:
    def __getattr__(self, name: str):
        if name in _STORE_FIELDS:
            return globals()[name]  # 直接访问全局变量

# 方式3: engine.py 中的全局策略状态
_STRATEGY_READY = False
_STRATEGY_TOKEN = None
```

**风险分析**

| 问题 | 影响 | 严重度 |
|------|------|-------|
| **并发不安全** | Joblib多进程时全局变量无法共享 | 🔴 高 |
| **难以调试** | 全局状态在多个模块间流转 | 🔴 高 |
| **测试困难** | 需要复杂的setUp/tearDown | 🔴 高 |
| **隐式依赖** | 模块间的依赖关系不明显 | 🟠 中 |

---

### 3.2 数据验证过于宽松 - "放行"而非"失败"

**问题位置**

```
backtest/signal_processor.py:253-263   _precheck_tradable() 中的buy信号检查
backtest/signal_processor.py:275-277   价格有效性检查
```

**问题描述**

系统在检查数据有效性时，选择了"宽松放行"的策略而不是"严格失败"。

**风险分析**

| 问题 | 后果 | 示例 |
|------|------|------|
| **静默错误** | 数据问题被标记为警告但信号仍被执行 | 涨停股票仍被TopN选中 |
| **难以定位** | TopN与实际可成交信号不匹配 | TopN显示8只，实际只成交3只 |
| **性能指标失真** | 回测收益率包含实际无法执行的交易 | 收益率虚高 |

---

### 3.3 缺少关键数据不变量检查

**问题位置**

```
backtest/engine.py:737-806           backtest_one_stock() 中的验证
core/validation.py                   分散的验证函数
```

**问题描述**

系统在多个地方有零散的验证，但缺少系统化的、可组合的、可复用的验证框架。

---

## 四、接口设计的改进空间

### 4.1 STRATEGY_META 的规范化

**问题位置**

```
strategies/base.py:12-22            BaseStrategy 抽象定义
各个策略实现                         STRATEGY_META 结构不一致
```

**问题描述**

`STRATEGY_META` 是一个普通字典，缺少类型检查和约束。

**建议修复**

使用 dataclass 定义类型安全的策略元数据：

```python
from dataclasses import dataclass

@dataclass(frozen=True)
class StrategyMetadata:
    """策略元数据 - 类型安全"""
    sort_spec: List[Tuple[str, bool]]
    portfolio_num_j: int
    portfolio_num_i: int
    use_index_timing: bool = False

    def __post_init__(self):
        if self.portfolio_num_j <= 0 or self.portfolio_num_i <= 0:
            raise ValueError("portfolio_num must be positive")
```

---

### 4.2 函数参数过多和混合职责

**问题位置**

```
backtest/engine.py:570-579           backtest_one_stock() 有8个参数
```

**问题描述**

多个布尔参数导致函数有2^4=16种行为组合，难以维护。

**建议修复**

使用配置对象和模式方法：

```python
from dataclasses import dataclass
from enum import Enum

class BacktestMode(Enum):
    METRICS_ONLY = "metrics_only"
    PAYLOAD_WITH_DATA = "payload_with_data"
    STATUS_REPORT = "status_report"

@dataclass
class BacktestConfig:
    verbose: bool = False
    mode: BacktestMode = BacktestMode.METRICS_ONLY

def backtest_one_stock(
    stock_code: str,
    start_time: str,
    end_time: str,
    trade_func: callable,
    config: BacktestConfig = None,
) -> BacktestResult:
    config = config or BacktestConfig()
```

---

## 五、性能和资源管理问题

### 5.1 缺少资源清理和生命周期管理

**问题位置**

```
backtest/engine.py:1049-1069         backtest_all_stocks() 中的 fast_pipeline 处理
```

**问题描述**

fast_pipeline 模式中，大量数据框存储在内存，对于数千只股票的回测，内存可能快速增长。

**建议修复**

添加资源管理和内存监控：

```python
import gc
from contextlib import contextmanager

@contextmanager
def managed_memory_store(max_memory_mb: int = 2000):
    """带内存限制的存储上下文"""
    store = create_store()
    try:
        yield store
    finally:
        store.clear()
        gc.collect()  # 显式清理
```

---

### 5.2 并发安全问题 - Joblib 与全局状态

**问题位置**

```
backtest/engine.py:979-1005         Joblib 并行执行
core/global_store.py:98             全局 store 实例
```

**问题描述**

Joblib 使用 loky 后端（多进程），但全局变量无法跨进程共享。

**风险分析**

- **多进程中全局变量无法共享** - 每个进程有独立的全局状态副本
- **序列化问题** - trade_func 可能无法正确序列化跨进程边界
- **隐性的并发bug** - 代码看似正确，但在并发时失败

---

## 六、优先修复清单

| 优先级 | 问题 | 影响范围 | 修复工作量 | 预期收益 |
|------|------|--------|----------|---------|
| 🔴 P0 | 数据排序验证 | 整个回测流程 | 中等 | 高 - 防止无声错误 |
| 🔴 P0 | 状态机统一 | engine.py, state_machine.py | 高 | 高 - 降低维护成本 |
| 🔴 P0 | 日期规范化 | 数据处理全流程 | 中等 | 高 - 防止日期匹配失败 |
| 🟠 P1 | MemoryStore/全局状态重构 | 系统架构 | 高 | 中 - 改进可测试性 |
| 🟠 P1 | 执行策略参数化 | 多个模块 | 中等 | 中 - 提高灵活性 |
| 🟠 P1 | 数据验证框架 | 信号处理 | 中等 | 中 - 改进可靠性 |
| 🟡 P2 | 浮点数比较 | 约束模块 | 低 | 低 - 边界情况改进 |
| 🟡 P2 | STRATEGY_META 类型化 | 策略接口 | 低 | 低 - 改进开发体验 |

---

## 七、分阶段改进方案

### 第一阶段：防守（1-2周）
**目标**: 防止已知的错误场景

1. 添加排序验证 (backtest/engine.py)
2. 创建日期规范化工具 (core/data_utils.py)
3. 改进浮点数比较 (core/constraints.py)

### 第二阶段：强化（2-3周）
**目标**: 统一实现，提高可维护性

1. 统一状态机实现 (backtest/unified_state_machine.py)
2. 规范化信号列处理 (core/signal_schema.py)
3. 建立数据验证框架 (core/invariants.py)

### 第三阶段：重构（3-4周）
**目标**: 改进架构，提高可测试性

1. 重构全局状态管理 (core/backtest_context.py)
2. 参数化执行策略 (backtest/execution_context.py)
3. 类型化策略接口 (strategies/strategy_spec.py)

---

## 八、总结

### 系统优点

- ✅ **模块化设计**: 层次清晰，职责分明
- ✅ **多进程并行化**: 使用 Joblib 提高效率
- ✅ **灵活的策略框架**: 支持自定义交易逻辑
- ✅ **完整的回测流程**: 从信号生成到净值计算

### 需要改进的地方

- ⚠️ **数据处理**: 隐性契约多，缺少验证
- ⚠️ **代码重复**: 状态机逻辑在多处实现
- ⚠️ **全局状态**: 难以追踪和测试
- ⚠️ **错误处理**: 倾向于放行而不是失败

### 建议

该系统的**核心逻辑是健全的**，主要改进空间在于：

1. **提高防御性编程** - 添加验证和断言
2. **统一实现** - 消除代码重复
3. **改进架构** - 使用显式参数替代全局状态
4. **类型化接口** - 提高代码的可维护性和可测试性

这些改进将显著降低维护成本，提高系统的可靠性和可测试性。

---

**报告完成**
**生成日期**: 2026-02-06
**审查工程师**: Claude Code

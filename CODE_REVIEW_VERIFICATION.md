# 代码审查报告 - 修复进展验证 (2026-02-06)

## 📊 修复状态总览

基于对代码的重新审查，以下是对声称的四项修复的验证结果：

---

## 核心问题修复状态

### ✅ 问题1：状态机逻辑重复 - **部分修复**

**修复情况**
- ✅ `backtest/engine.py` 中的 `build_daily_equity_curve()` 已改进
  - 现在使用统一的 `apply_trade_state_machine()` (第345-350行)
  - 支持 `execution_policy` 参数传入 (第275行)
  - 代码第341-343行：使用apply_trade_state_machine生成buy_trade/sell_trade

- ❌ `backtest/metrics.py` 中的 `build_daily_equity_curve()` **仍未改进**
  - 第51-181行：仍然是旧版本，直接内联状态机逻辑
  - 第101行：仍使用 `policy = get_execution_policy()`（全局获取）
  - **没有** `execution_policy` 参数
  - **没有** 使用 `apply_trade_state_machine()`

**问题分析**
```python
# metrics.py:101 - 旧版本（全局获取）
policy = get_execution_policy()

# engine.py:326 - 新版本（支持传入）
policy = execution_policy or get_execution_policy()

# 结果：两处仍然存在重复的状态机实现！
```

**建议**：删除 metrics.py 中的 build_daily_equity_curve()，统一使用 engine.py 中的版本。

---

### ✅ 问题2：信号合并判重 - **已修复**

**修复情况**
- ✅ `backtest/signal_processor.py:514-517` 已改为组合键判重

```python
# signal_processor.py:514-517
dup_mask = df.duplicated(subset=["trade_date", "stock_code"])
if dup_mask.any():
    sample = df.loc[dup_mask, ["trade_date", "stock_code"]].head(5)
    raise ValueError(f"合并信号 trade_date+stock_code 存在重复：{sample.to_dict(orient='records')}")
```

- ✅ `backtest/signal_processor.py:632` 排重也使用组合键
```python
df_sorted = df_sorted.drop_duplicates(subset=["trade_date", "stock_code"], keep="first")
```

**评价**：此问题已完全解决 ✅

---

### ✅ 问题3：执行策略传递 - **部分修复**

**修复情况**
- ✅ `backtest/engine.py` 中的关键函数已支持 `execution_policy` 参数：
  - `build_trades_from_signals()` (第69行) ✅
  - `build_daily_equity_curve()` (第275行) ✅
  - `backtest_results()` (第422行) ✅
  - `backtest_one_stock()` (第605行) ✅

- ❌ `backtest/metrics.py` 中的 `build_daily_equity_curve()` **仍未改进**
  - 第51行：**没有** execution_policy 参数
  - 第101行：仍使用 `policy = get_execution_policy()`

- ❓ `backtest_all_stocks()` 的透传情况
  - 第955行：有 execution_policy 参数
  - 第1022行：透传给 backtest_one_stock()
  - **但不确定是否透传到 signal_processor 等下游**

**问题分析**
```python
# engine.py:997 - 支持显式传入
execution_policy = execution_policy or get_execution_policy()

# 但 signal_processor.py 仍然直接 get_execution_policy()
# 这意味着执行策略的参数化仅在 engine.py 层部分完成
```

**建议**：
1. 统一所有模块都支持 execution_policy 参数
2. 在 pipeline.py 或 portfolio.py 中一次性注入策略

---

### ✅ 问题4：全局状态管理 - **已改进（但有隐患）**

**修复情况**
- ✅ `core/global_store.py` 已改为实例化 MemoryStore
  - 第34-58行：MemoryStore 类在 __init__ 中初始化所有字段
  - 第37-39行：不再使用 __getattr__/__setattr__ 全局代理
  - 第61行：_GLOBAL_STORE 改为 None（延迟初始化）
  - 第75-82行：get_store() 使用懒初始化

**改进分析**
```python
# 旧设计（有全局变量代理问题）
signal_data_dict: Dict[str, pd.DataFrame] = {}
stock_data_dict: Dict[str, pd.DataFrame] = {}

class MemoryStore:
    def __getattr__(self, name: str):
        return globals()[name]  # 直接访问全局变量

# 新设计（实例化存储）
class MemoryStore:
    def __init__(self) -> None:
        for name, factory in _STORE_DEFAULTS.items():
            object.__setattr__(self, name, factory())  # 实例变量

_GLOBAL_STORE = None  # 延迟初始化
def get_store() -> MemoryStore:
    global _GLOBAL_STORE
    if _GLOBAL_STORE is None:
        _GLOBAL_STORE = MemoryStore()  # 每进程独立
    return _GLOBAL_STORE
```

**剩余问题**
- ⚠️ 仍然存在全局 _GLOBAL_STORE 变量
- ⚠️ 多进程中 Joblib 的 loky 后端可能导致进程隔离，但线程环境中仍有竞争问题
- ✅ 延迟初始化能缓解多进程问题（每个进程创建独立实例）

**评价**：有改进但仍有隐患，需要配合线程本地存储（threading.local）来完全解决

---

## 新发现的问题

### 🔴 Issue #1：metrics.py 中有过时的 build_daily_equity_curve 实现

**位置**：`backtest/metrics.py:51-181`

**问题**：
- 导致状态机仍有重复实现
- 无法接受 execution_policy 参数
- 仍然使用全局 get_execution_policy()

**修复建议**：
```python
# metrics.py - 删除本地实现，改为导入
from backtest.engine import build_daily_equity_curve
```

或在 backtest/__init__.py 中统一导出。

---

### 🟡 Issue #2：执行策略参数化不彻底

**位置**：跨模块的参数传递链

**问题**：
- engine.py 支持 execution_policy 参数
- 但 signal_processor.py、trading_processor.py 等仍直接 get_execution_policy()
- 无法实现真正的"参数化"

**修复建议**：
创建一个 ExecutionContext 类来统一传递：

```python
@dataclass
class ExecutionContext:
    execution_policy: ExecutionPolicy
    strategy_spec: StrategyMetadata
    # ... 其他共享配置

# 在 run_portfolio_backtest() 中创建并透传
ctx = ExecutionContext(
    execution_policy=execution_policy,
    strategy_spec=strategy_spec
)
```

---

### 🟡 Issue #3：build_trades_from_signals 仍在 engine.py 中

**位置**：`backtest/engine.py:66-268`，`backtest/trade_builder.py` 可能也有

**问题**：
- 需要确认是否有重复实现
- 执行策略参数可能传递不到

---

## 重新审查后的问题优先级

| 优先级 | 问题 | 修复程度 | 建议行动 |
|------|------|--------|---------|
| 🔴 P0 | metrics.py 过时实现 | 0% | 立即删除或统一 |
| 🔴 P0 | 执行策略参数化不完整 | 50% | 扩展到所有模块 |
| 🟠 P1 | 全局状态管理 | ? | 验证修复情况 |
| 🟡 P2 | 数据排序验证 | 0% | 持续追踪 |
| 🟡 P2 | 浮点数比较 | 0% | 持续追踪 |

---

## 原始6大问题的修复总体进度

```
1. 数据处理的隐性契约        ░░░░░░░░░░ 0%   未改进
2. 状态机逻辑重复             ▓▓▓▓▓░░░░░ 50%  部分改进（engine.py已改，metrics.py未改）
3. 接口契约不清晰             ░░░░░░░░░░ 0%   未改进
4. 全局状态管理混乱           ▓▓▓░░░░░░░ 30%  有改进但仍有隐患
5. 缺少防御性编程             ░░░░░░░░░░ 0%   未改进
6. 并发安全隐患               ░░░░░░░░░░ 0%   未改进

信号合并判重（额外问题）      ▓▓▓▓▓▓▓▓▓▓ 100% ✅ 已完全修复
执行策略参数化（额外问题）    ▓▓▓▓▓░░░░░ 50%  ❌ 需要扩展
全局状态改进（额外问题）      ▓▓▓░░░░░░░ 30%  ⚠️ 有改进但有隐患
```

---

## 立即建议的行动

### 🔴 第一优先级（1天内）

1. **验证 core/global_store.py 是否真的被改进过**
   ```bash
   git log --oneline core/global_store.py | head -5
   git diff HEAD~5 core/global_store.py
   ```

2. **删除或统一 metrics.py 中的 build_daily_equity_curve**
   ```python
   # 方案A：删除metrics.py版本
   # backtest/__init__.py
   from backtest.engine import build_daily_equity_curve

   # 方案B：保留一个，弃用一个
   ```

3. **运行回归测试**
   ```bash
   python tests/test_basic.py
   python tests/test_state_machine.py
   python tests/test_execution_semantics.py
   ```

### 🟡 第二优先级（1周内）

1. 扩展 execution_policy 参数化到所有模块
2. 验证 data 排序和日期规范化
3. 添加防御性编程（排序验证、浮点数比较）

---

## 验证结论

**总体修复完成度**: ~42% (较之前估计有所改进)

修复进度的特点：
- ✅ **信号处理层**: 显著改进（合并判重、组合键）
- ✅ **全局存储**: 有改进（实例化、延迟初始化）
- ⚠️ **状态机**: 部分改进（engine.py 已改，metrics.py 未改）
- ⚠️ **执行策略**: 部分透传（engine 层已支持，下游模块未完全接入）
- ❌ **防御性编程**: 完全未改进（排序验证、浮点数比较、数据不变量）
- ❌ **接口设计**: 完全未改进（信号列、状态机抽象）

**存在的欺骗性乐观**：
1. 声称的修复有些只在部分模块实施（如状态机）
2. 仍有重复的实现存在（metrics.py 的 build_daily_equity_curve）
3. 参数化仅在表层完成，实际应用不彻底
4. 全局状态的改进不足以应对并发场景

**建议**：
1. ✅ 完成遗留的 metrics.py 清理
2. ✅ 扩展 execution_policy 参数化到所有模块
3. 💭 考虑使用 threading.local 替代全局 _GLOBAL_STORE
4. 添加排序验证和浮点数防御
5. 添加集成测试确保修复有效性

# 性能优化和可维护性问题详细报告

**文档日期：** 2026-03-04
**包含问题：** 9个（高优先级3个 + 低优先级6个）
**总工作量：** 19-25小时

---

## 2026-03-04：持久化缓存方案（可选）

### 背景

当前版本按需求已移除以下 3 类持久化缓存：

- `output/cache/stock_basic_L.csv`
- `output/cache/trade_cal_*.csv`
- `output/cache/thsindex_daily_*.csv`

在相同回测区间（`20240101~20251231`）与策略下，日志对比显示总耗时由约 `7.56s` 上升到约 `9.07s`，差值约 `+1.5s`。

阶段对比（来自 `output/logs`）：

- `backtest_all_stocks`: `6.27s -> 7.11s`（+0.84s）
- `save_signal_data`: `0.36s -> 1.22s`（+0.86s）

结论：主要开销来自股票列表与交易日历等“可复用静态数据”在每次新进程冷启动时重复拉取。

### 目标

在不改变策略结果的前提下，恢复可选的持久化缓存路径，预期可再优化约 `1.5s/次`（以当前数据规模与硬件环境为基线）。

### 建议缓存对象与失效策略

| 缓存对象 | 建议文件 | 失效策略 | 说明 |
|---|---|---|---|
| 股票列表 | `stock_basic_L.csv` | TTL 24h + 手动强刷 | 变更频率低，适合日级缓存 |
| 交易日历 | `trade_cal_{exchange}_{start}_{end}.csv` | TTL 24h | 同区间会被重复请求 |
| 板块日线 | `thsindex_daily_{code}_{start}_{end}_{cols_hash}.csv` | TTL 6h | 板块择时重复读取明显 |

### 设计约束（避免脏缓存）

- 统一缓存目录：`output/cache/`
- 统一开关：默认关闭，显式开启后生效
- 统一 TTL：环境变量可覆盖，`TTL<=0` 视为禁用
- 读缓存失败自动回源（不影响回测主流程）
- 回测结束可选全清（避免跨批次污染）

### 预期收益

- 单次 `main.py` 回测：预计减少约 `1.5s`
- 批量多策略回测（同窗口重复运行）：累计收益更高

> 注：本节为“可选性能方案”文档化记录；当前代码分支仍保持“已移除三类持久化缓存”的实现状态。

---

## 2026-03-04：未来升级可选项（允许结构/框架调整）

### 目标与边界

- 目标：在不改变回测口径（买卖时点/收益计算）前提下，继续压缩单次回测耗时。
- 当前观测区间：约 `8.5s~9.5s`（同策略、同窗口，受机器负载波动）。
- 本节为“未来升级选项池”，不是当前分支必须立即落地的改动。

### 是否需要改数据库

- 小幅优化（约 `0.3s~0.8s`）：通常不需要改数据库，可通过并行参数、热路径去重、日志与校验策略优化获取。
- 显著优化（约 `2s+`）：基本需要改数据库或数据组织方式（统一事实表/列式存储）。

### 可选升级方案（按潜在收益排序）

| 方案 | 是否涉及数据库 | 预估收益（单次） | 实施复杂度 | 风险 |
|---|---|---:|---|---|
| A. 数据层重构：按股票分表 -> 统一行情事实表（或 DuckDB/Parquet 列式层） | 是 | `2.0s~3.5s` | 高 | 迁移与回归成本高 |
| B. 信号与 TopN 流程列式化（Polars/Arrow Lazy） | 否（可选） | `0.8s~1.8s` | 中高 | 需要重写部分 DataFrame 流程 |
| C. 并行框架升级（长驻 worker / Ray） | 否 | `0.5s~1.2s` | 中 | 部署与诊断复杂度上升 |
| D. 策略执行 ABI 精简（DataFrame -> ndarray/typed schema） | 否 | `0.6s~1.5s` | 高 | 策略开发范式变化较大 |

> 说明：收益区间不可简单叠加，存在重叠；建议按阶段逐步验证。

### 分阶段建议

1. Phase 1（低风险）：
- 保持现有框架，先做并行参数自动调优与热路径去重；
- 建立固定基准脚本和回归阈值（性能 + 结果一致性）。

2. Phase 2（中风险）：
- 引入列式计算试点（仅 TopN/信号汇总链路）；
- 对比同一 run_id 的信号数、持仓、收益一致性。

3. Phase 3（高收益）：
- 推进数据层重构（统一表或列式仓）；
- 分批迁移并保持双写/双读验证窗口，完成后再切主路径。

### 验证与验收标准（建议）

- 结果一致性：累计收益率、最大回撤、交易笔数、每日 TopN 集合差异在可接受阈值内。
- 性能基线：固定数据窗口 + 固定策略，至少 5 次运行取中位数。
- 回滚策略：所有升级项需支持开关回退到旧链路。

---

## 🔴 高优先级问题

### P1：TopN排序中的重复排序（60-70%性能浪费）

#### 问题位置
`/backtest/signal_processor.py:615-743`

#### 问题描述

TopN排序过程中，信号数据被排序了**3次**：

```python
# 第644行：第一次排序
df_sorted = df_temp.sort_values(sort_cols, kind='mergesort')  # O(N log N)

# 第658-663行：第二次排序（隐式）
df_candidates = df_sorted.groupby('trade_date', sort=True).head(candidate_n)

# 第666-673行：第三次排序（隐式）
df_top10_per_day = df_candidates.groupby('trade_date', sort=True).head(top_n)
```

#### 流程分析

```
原始信号(N行)
    ↓ sort_values() - O(N log N) ← 第一次排序
df_sorted(已排序)
    ↓ groupby(sort=True) - O(N log N) ← 第二次排序
df_candidates
    ↓ groupby(sort=True) - O(N log N) ← 第三次排序
df_top10_per_day

总计：3次O(N log N) = 3倍时间浪费！
```

#### 性能成本分析

假设场景：
- 日均信号：2000条
- 交易日：250天
- 总信号：500,000条
- candidate_factor：1.5（候补信号为1500条）

**原始方案耗时：**
```
第一次sort_values：500K排序 ≈ 1000ms
第二次groupby+head：500K排序 ≈ 1000ms
第三次groupby+head：500K排序 ≈ 1000ms
─────────────────────────────
总耗时：3000ms（3秒）
```

**优化后耗时：**
```
sort_values（一次）：500K排序 ≈ 1000ms
groupby+head（无重排）：O(N) ≈ 50ms
─────────────────────────────
总耗时：1050ms（1秒）
```

**性能提升：66%** 🚀

#### 改进方案

```python
def extract_top_n_per_group_optimized(
    df: pd.DataFrame,
    group_col: str,
    sort_cols: list,
    top_n: int,
    candidate_factor: float = 1.0
) -> pd.DataFrame:
    """
    优化的TopN提取（仅排序一次）
    """
    n = len(df)
    candidate_n = int(top_n * candidate_factor)

    # 方案1：一次排序 + 分组head
    df_sorted = df.sort_values(
        [group_col] + sort_cols,
        ascending=[True] + [False if col.startswith('-') else True
                          for col in sort_cols],
        kind='mergesort'
    ).reset_index(drop=True)

    # 保留sort=False，避免groupby重新排序
    df_top = (df_sorted
              .groupby(group_col, sort=False)
              .head(top_n)
              .reset_index(drop=True))

    return df_top

# 替换原始调用
# 原始方案 vs 优化方案
df_top10_per_day_original = extract_top_n_per_group(df_temp, ...)
df_top10_per_day_optimized = extract_top_n_per_group_optimized(df_temp, ...)

# 验证结果相同
assert df_top10_per_day_original.equals(df_top10_per_day_optimized)
```

#### 实施步骤

1. 实现`extract_top_n_per_group_optimized()`函数
2. 替换`signal_processor.py`中的相关调用
3. 移除不必要的中间排序
4. 运行性能测试验证

#### 工作量

- 代码修改：1小时
- 测试验证：1小时
- 性能基准：0.5小时
- **总耗时：2.5小时**

---

### P2：Numba JIT未利用（50-100倍加速潜力）

#### 问题位置
`/backtest/state_machine.py:98-151`

#### 问题描述

核心状态机是纯Python循环，没有被JIT编译：

```python
# state_machine.py - 纯Python实现
def _apply_trade_state_machine_py(buy_raw, sell_raw, ...):
    n = len(buy_raw)
    buy_exec = np.zeros(n, dtype=bool)
    sell_exec = np.zeros(n, dtype=bool)

    in_trade = False
    for i in range(n):  # ← 纯Python循环，超级慢！
        if not in_trade and buy_raw[i]:
            buy_exec[i] = True
            in_trade = True
        elif in_trade and sell_raw[i]:
            sell_exec[i] = True
            in_trade = False

    return buy_exec, sell_exec
```

#### 性能成本分析

**纯Python版本：**
```
10,000行信号处理：~100ms
100,000行信号处理：~1000ms（1秒）
```

**使用Numba JIT后：**
```
10,000行信号处理：~1-2ms
100,000行信号处理：~10-20ms
```

**性能提升：50-100倍** 🚀🚀🚀

#### 改进方案

```python
# state_machine.py - 添加JIT编译

import numpy as np
try:
    from numba import njit
    _NUMBA_AVAILABLE = True
except ImportError:
    _NUMBA_AVAILABLE = False

    # Fallback：无-op装饰器
    def njit(*args, **kwargs):
        def decorator(func):
            return func
        return decorator

@njit(cache=True)
def _apply_trade_state_machine_numba(buy_raw, sell_raw, shift_buy, shift_sell):
    """
    Numba JIT优化版本：编译为机器码
    性能提升50-100倍
    """
    n = len(buy_raw)
    buy_exec = np.zeros(n, dtype=np.bool_)
    sell_exec = np.zeros(n, dtype=np.bool_)

    in_trade = False
    for i in range(n):
        if not in_trade and buy_raw[i]:
            buy_exec[i] = True
            in_trade = True
        elif in_trade and sell_raw[i]:
            sell_exec[i] = True
            in_trade = False

    if shift_buy:
        buy_exec = np.roll(buy_exec, 1)
        buy_exec[0] = False

    if shift_sell:
        sell_exec = np.roll(sell_exec, 1)
        sell_exec[0] = False

    return buy_exec, sell_exec

def apply_trade_state_machine(buy_raw, sell_raw, shift_buy=True, shift_sell=True):
    """
    统一入口：自动选择Numba或Python版本
    """
    if _NUMBA_AVAILABLE:
        return _apply_trade_state_machine_numba(buy_raw, sell_raw, shift_buy, shift_sell)
    else:
        return _apply_trade_state_machine_py(buy_raw, sell_raw, shift_buy, shift_sell)
```

#### 实施步骤

1. 安装Numba（如果未安装）：`pip install numba`
2. 在state_machine.py中添加JIT装饰器
3. 运行性能基准测试
4. 验证结果正确性

#### 工作量

- 代码修改：1小时
- 安装和配置：0.5小时
- 性能测试：1小时
- 问题解决：1小时
- **总耗时：3.5小时**

---

### P3：状态机被重复应用（避免浪费处理）

#### 问题位置
`/backtest/engine.py:320-657` （多处调用）

#### 问题描述

同一股票的信号在不同函数中被应用状态机**3次**：

```python
# 第320-335行：在 _apply_trade_func_and_state_machine 中
def _apply_trade_func_and_state_machine(...):
    buy_exec, sell_exec = apply_trade_state_machine(
        buy_raw, sell_raw, ...
    )

# 第460-467行：在 build_trades_from_signals 中再次应用
def build_trades_from_signals(...):
    # 再次调用apply_trade_state_machine！
    buy_exec, sell_exec = apply_trade_state_machine(...)

# 第650-657行：在 build_daily_equity_curve 中再次应用
def build_daily_equity_curve(...):
    # 又调用了一次！
    buy_exec, sell_exec = apply_trade_state_machine(...)
```

#### 性能成本

同一股票数据被处理3次，虽然时间不长，但在1000支股票的回测中：

```
单支股票：状态机3次应用 ≈ 3ms
1000支股票：3000ms = 3秒无谓浪费
```

#### 改进方案

**重构流程，状态机仅应用一次：**

```python
def process_stock_optimized(df: pd.DataFrame, stock_code: str, config):
    """
    优化的流程：避免重复处理
    """
    # 1. 准备数据（规范化、清理）
    df = prepare_stock_data(df)

    # 2. 应用策略（仅一次！）
    df = apply_trade_func_and_state_machine(df, config)

    # 现在df中已有：
    # - buy_exec: 执行的买入信号
    # - sell_exec: 执行的卖出信号

    # 3. 构建交易（使用已处理的信号）
    trades = build_trades_from_signals(df)  # ← 不再应用状态机

    # 4. 构建净值曲线（使用已处理的信号）
    equity = build_daily_equity_curve(df)  # ← 不再应用状态机

    return {
        'df': df,
        'trades': trades,
        'equity': equity
    }
```

#### 实施步骤

1. 分析调用链，确定哪里最适合应用状态机（通常在最早的位置）
2. 将状态机结果保存在DataFrame中
3. 后续函数使用已处理的列而非重新应用
4. 删除冗余的apply_trade_state_machine调用

#### 工作量

- 流程分析：1.5小时
- 重构代码：2小时
- 测试验证：1.5小时
- **总耗时：5小时**

---

## 🟠 中优先级性能问题

### 问题：GroupBy中的itertuples低效（3-5倍加速）

**位置：** `/backtest/signal_processor.py:236-298`

**问题：** 使用`itertuples()`逐行迭代，效率低

```python
# 低效方式
for row in g.itertuples():
    is_buy = True if row.buy_signal else False
    if hasattr(row, "buy_signal"):
        ...
```

**改进：** 使用向量化操作

```python
# 向量化方式
is_buy_mask = g['buy_signal'].astype(bool)
result = is_buy_mask  # 直接向量化处理
```

**性能提升：** 3-5倍

**工作量：** 3-4小时

---

## 🟡 低优先级问题汇总

| # | 问题 | 工作量 | 优先级 |
|----|------|--------|--------|
| L1 | 数据类型转换优化 | 1-2h | P3 |
| L2 | 布尔数组向量化 | 1h | P3 |
| L3 | 交易日历缓存 | 1-2h | P3 |
| L4 | Reindex优化 | 2-3h | P3 |
| L5 | 性能基准套件 | 4-6h | P3 |
| L6 | 魔法数字注释 | 2-3h | P3 |

**总工作量：** 12-18小时

---

## 可维护性问题

### 问题14：硬编码常数分散在各处

**位置：** 多个模块

**现象：**
```python
# engine.py 第493行
if drawdown <= -0.07:  # ← 魔法数字

# net_value_processor.py 第130行
if value > 0.999999:  # ← 魔法数字

# signal_processor.py 第655行
candidate_factor = 1.5  # ← 隐含的默认值
```

**改进：** 集中管理

```python
# core/constants.py
STOP_LOSS_THRESHOLD = -0.07
POSITION_UTILIZATION_THRESHOLD = 0.999999
CANDIDATE_FACTOR_DEFAULT = 1.5

# 使用
from core.constants import STOP_LOSS_THRESHOLD
if drawdown <= STOP_LOSS_THRESHOLD:
    ...
```

**工作量：** 2-3小时

---

### 问题15：异常处理不一致

**位置：** 多个模块

**问题：** 所有异常都捕获为`Exception`，丢失类型信息

**改进：** 定义具体异常类型

```python
# core/exceptions.py
class PriceDataNotFoundError(Exception): pass
class TradeSegmentExtractionError(Exception): pass

# 使用
try:
    ...
except PriceDataNotFoundError:
    report_rows.append({"status": "missing_data"})
except TradeSegmentExtractionError:
    report_rows.append({"status": "extraction_failed"})
```

**工作量：** 3-4小时

---

## 📊 性能问题总结表

| # | 问题 | 性能 | 工作量 | 优先级 |
|----|------|------|--------|--------|
| **P1** | **TopN重复排序** | **60-70%↑** | **2.5h** | **🔴** |
| **P2** | **Numba JIT未利用** | **50-100x↑** | **3.5h** | **🔴** |
| **P3** | **状态机重复应用** | **3s节省** | **5h** | **🔴** |
| I4 | GroupBy itertuples | 3-5x↑ | 3-4h | 🟠 |
| I5 | DataFrame副本 | 75%↓内存 | 6h | 🟠 |
| L1-L6 | 其他优化 | 2-5% | 12-18h | 🟡 |

---

## 🎯 建议优先级排序

### 立即修复（周末之前）
1. **P1：TopN排序** - 60-70%快，快速修复 ⭐⭐⭐
2. **P2：Numba JIT** - 50-100倍快，立竿见影 ⭐⭐⭐
3. **P3：避免重复** - 3秒节省，清晰的改进 ⭐⭐

### 本月完成
1. **I4：GroupBy向量化** - 3-5倍快
2. **I5：减少副本** - 75%内存改善
3. **14/15：可维护性** - 降低缺陷风险

---

**文档版本：** 1.0
**最后更新：** 2026-02-23
**状态：** ✅ 完成


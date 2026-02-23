# 可维护性和可读性问题详细报告

**文档日期：** 2026-02-23
**包含问题：** 6个
**总工作量：** 10-13小时

---

## 问题M1：硬编码常数分散在各处

### 🎯 问题描述

**位置：** 多个模块中散布的魔法数字

**检测到的硬编码常数：**

```python
# engine.py 第493行
if drawdown <= -0.07:  # ← 为什么是-0.07？

# net_value_processor.py 第130行
if value > 0.999999:  # ← 为什么是0.999999？

# signal_processor.py 第655行
candidate_factor = 1.5  # ← 为什么是1.5？

# constraints.py 第45行
LIMIT_UP_PCT_CYTECH = 19.8  # ← 这些应该集中管理

# engine.py 第482行
if i < n - 1:  # ← n-1的含义在哪里文档化？

# 其他地方
... 更多魔法数字
```

### 📍 为什么这是问题

1. **含义不明确** - 新开发者不知道这些数字的含义
2. **难以维护** - 修改需要在多个地方改
3. **容易不一致** - 某个地方忘记更新会导致bug
4. **难以测试** - 测试边界值时需要知道这些魔法数字

### 💡 改进方案

**集中管理所有常数：**

```python
# core/constants.py（新建或扩展）

"""
回测系统常数定义
所有魔法数字和配置常数应在此定义
"""

# ===== 风险管理常数 =====
STOP_LOSS_THRESHOLD = -0.07  # 止损阈值：-7%

# ===== 头寸管理常数 =====
POSITION_UTILIZATION_THRESHOLD = 0.999999  # 头寸利用率阈值
CANDIDATE_FACTOR_DEFAULT = 1.5  # 候补信号倍数

# ===== 涨跌停常数（按板块） =====
LIMIT_UP_PCT_MAIN = 9.8  # 主板涨停
LIMIT_UP_PCT_CYTECH = 19.8  # 创业板涨停
LIMIT_UP_PCT_BEIJING = 30.0  # 北交所涨停
LIMIT_UP_PCT_ST = 4.9  # ST股涨停

# ===== 时间序列常数 =====
T1_SHIFT_DAYS = 1  # T+1交割延迟
MIN_HOLDING_DAYS = 1  # 最小持仓天数

# ===== 数据质量常数 =====
FLOAT_TOLERANCE = 1e-6  # 浮点数比较容差
MAX_PRICE_CHANGE_PCT = 0.5  # 最大单日涨跌幅（异常检测）

# ===== 数值阈值 =====
MIN_VOLUME = 100  # 最小成交量
MIN_CLOSE_PRICE = 0.01  # 最小收盘价

# ===== 默认参数 =====
DEFAULT_SLIPPAGE = 0.002  # 默认滑点（0.2%）
DEFAULT_COMMISSION_RATE = 0.001  # 默认手续费率（0.1%）
```

**使用方式：**

```python
# 替代所有硬编码
from core.constants import STOP_LOSS_THRESHOLD, CANDIDATE_FACTOR_DEFAULT

# 改为
if drawdown <= STOP_LOSS_THRESHOLD:
    # 执行止损
    pass

candidate_n = int(top_n * CANDIDATE_FACTOR_DEFAULT)
```

### 📋 完整的常数迁移清单

```
□ engine.py - 查找所有魔法数字
□ net_value_processor.py - 查找所有阈值
□ signal_processor.py - 查找所有配置值
□ constraints.py - 迁移涨跌停相关常数
□ broker_engine.py - 迁移交易相关常数
□ 其他模块 - 全面扫描
```

### ⏳ 工作量估算

- 收集和定义常数：1小时
- 更新所有调用：1.5小时
- 文档编写：0.5小时
- **总耗时：3小时**

---

## 问题M2：异常处理不一致

### 🎯 问题描述

**位置：** 多个模块中的异常处理

**现象：**

```python
# signal_processor.py 第383-396行
try:
    price_df = _load_price_df(code)
    df_seg = extract_trade_segment(price_df, ...)
except Exception as e:
    # 问题：所有异常都同样处理，丢失类型信息
    report_rows.append({
        "status": "failed",
        "reason": str(e)
    })
    continue

# broker_engine.py 第110-127行
try:
    ... 某些操作
except ValueError as e:
    logger.error(f"Invalid value: {e}")
    raise

# engine.py 中根本没有try/except

# 结果：
# - 无法区分错误类型
# - 错误处理策略不一致
# - 调试困难
# - 无法自动恢复
```

### 📍 为什么这是问题

1. **无法区分错误类型** - `except Exception`捕获所有异常
2. **错误消息丢失上下文** - 只保存了错误文本，丢失了堆栈
3. **无法自动恢复** - 不知道哪些错误是可恢复的
4. **调试困难** - 无法跟踪错误的根本原因
5. **代码混乱** - 不清楚应该在哪里捕获异常

### 💡 改进方案

**定义Project-Specific异常类：**

```python
# core/exceptions.py（新建）

"""
回测系统的异常定义
"""

class BacktestError(Exception):
    """回测系统基础异常"""
    pass

class DataValidationError(BacktestError):
    """数据验证失败

    场景：
    - 数据格式错误
    - 列缺失
    - 类型不匹配
    - 值域超出范围
    """
    pass

class PriceDataError(BacktestError):
    """价格数据相关错误

    场景：
    - 价格文件不存在
    - 价格数据加载失败
    - 价格数据不完整
    """
    pass

class SignalExtractionError(BacktestError):
    """信号提取失败

    场景：
    - 信号计算错误
    - TopN提取失败
    - 信号验证失败
    """
    pass

class TradeSegmentError(BacktestError):
    """交易段提取失败

    场景：
    - 交易段数据缺失
    - 价格-信号对齐失败
    """
    pass

class ConfigurationError(BacktestError):
    """配置错误

    场景：
    - 配置参数无效
    - 必需的参数缺失
    - 参数值范围错误
    """
    pass

class StrategyError(BacktestError):
    """策略相关错误

    场景：
    - 策略加载失败
    - 策略执行异常
    - 策略验证失败
    """
    pass
```

**改进异常处理：**

```python
# signal_processor.py - 改进版本

def save_signal_data(signal_df, spec, ...):
    """
    保存信号数据 - 改进的异常处理
    """
    report_rows = []

    for code, g in signal_df.groupby("stock_code"):
        try:
            # 尝试加载价格数据
            price_df = _load_price_df(str(code).strip())
            if price_df is None:
                raise PriceDataError(f"No price data for {code}")

            if price_df.empty:
                raise PriceDataError(f"Empty price data for {code}")

            # 提取交易段
            try:
                df_seg = extract_trade_segment(price_df, ...)
            except Exception as e:
                raise TradeSegmentError(
                    f"Failed to extract segment for {code}: {e}"
                ) from e

            # 处理信号
            ...

        except PriceDataError as e:
            # 价格数据缺失 - 可能可以跳过并继续
            logger.warning(f"Price data missing for {code}: {e}")
            report_rows.append({
                COL_TRADE_DATE: date,
                COL_STOCK_CODE: code,
                "status": "price_missing",
                "reason": str(e)
            })
            continue

        except TradeSegmentError as e:
            # 交易段提取失败 - 记录但继续
            logger.error(f"Trade segment error for {code}: {e}")
            report_rows.append({
                COL_TRADE_DATE: date,
                COL_STOCK_CODE: code,
                "status": "segment_error",
                "reason": str(e)
            })
            continue

        except SignalExtractionError as e:
            # 信号提取失败 - 更严重，可能需要停止
            logger.error(f"Signal extraction error for {code}: {e}", exc_info=True)
            report_rows.append({
                COL_TRADE_DATE: date,
                COL_STOCK_CODE: code,
                "status": "signal_error",
                "reason": str(e)
            })
            raise  # 重新抛出，调用者决定是否继续

        except BacktestError as e:
            # 捕获所有backtest相关错误
            logger.error(f"Backtest error for {code}: {e}", exc_info=True)
            report_rows.append({
                COL_TRADE_DATE: date,
                COL_STOCK_CODE: code,
                "status": "error",
                "reason": str(e)
            })
            continue

        except Exception as e:
            # 捕获意外错误
            logger.exception(f"Unexpected error for {code}")
            report_rows.append({
                COL_TRADE_DATE: date,
                COL_STOCK_CODE: code,
                "status": "unexpected_error",
                "reason": f"Unexpected: {type(e).__name__}: {e}"
            })
            continue

    return report_df
```

### 📋 异常处理指南

**异常类型选择：**

```
数据问题 → DataValidationError / PriceDataError
交易问题 → TradeSegmentError / SignalExtractionError
配置问题 → ConfigurationError
策略问题 → StrategyError
其他 → BacktestError
```

**捕获策略：**

```
可恢复错误（数据、信号缺失）
  → except SpecificError as e
  → logger.warning()
  → continue

严重错误（配置、策略）
  → except CriticalError as e
  → logger.error()
  → raise

意外错误
  → except Exception as e
  → logger.exception()  # 记录堆栈
  → raise  或 graceful shutdown
```

### ⏳ 工作量估算

- 定义异常类：0.5小时
- 更新异常处理：2.5小时
- 文档和测试：1小时
- **总耗时：4小时**

---

## 问题M3：配置和默认值的优先级不清晰

### 🎯 问题描述

**位置：** `/config/app_config.py` 与各模块中的默认值

**现象：**
关键参数同时存在于多个地方，优先级不清楚：

```python
# 位置1：config.ini
[execution]
buy_timing = next_open

# 位置2：app_config.py
class ExecutionConfig:
    buy_timing: str = "next_open"

# 位置3：engine.py中的函数
def _default_execution_policy():
    return ExecutionPolicy(buy_timing="next_open")

# 位置4：环境变量
$env:EXECUTION_BUY_TIMING="next_open"

# 问题：哪个优先？都定义一遍很容易不一致！
```

### 📍 为什么这是问题

1. **优先级不明确** - 不知道应该用哪个值
2. **容易不一致** - 修改一个地方忘记修改其他
3. **新开发者困惑** - 不知道在哪里配置
4. **维护成本高** - 添加新参数需要改多处

### 💡 改进方案

**明确配置优先级和来源：**

```python
# config/app_config.py（添加文档）

"""
配置优先级（从高到低）：

1. 环境变量
   - EXECUTION_BUY_TIMING
   - EXECUTION_SELL_TIMING
   - ...

2. config.ini [execution] 部分
   - buy_timing = next_open
   - sell_timing = next_open
   - ...

3. 代码中的默认值
   - 在 get_execution_policy() 中定义
   - 作为最后的备选

配置管道：
env var → cfg.ini → 代码默认值
"""

def get_execution_policy(cfg) -> ExecutionPolicy:
    """
    构建执行策略 - 按优先级获取配置
    """
    # 优先级1：环境变量
    buy_timing = os.environ.get("EXECUTION_BUY_TIMING")

    # 优先级2：配置文件
    if buy_timing is None:
        buy_timing = getattr(cfg.execution, "buy_timing", None)

    # 优先级3：代码默认值
    if buy_timing is None:
        buy_timing = "next_open"  # 硬编码的最后备选

    # 验证有效性
    if buy_timing not in ["next_open", "next_close", "current_close"]:
        raise ConfigurationError(f"Invalid buy_timing: {buy_timing}")

    return ExecutionPolicy(buy_timing=buy_timing)
```

**配置文档：**

```markdown
# 执行策略配置

## 环境变量（最高优先级）

```bash
$env:EXECUTION_BUY_TIMING="next_open"      # 买入时机
$env:EXECUTION_SELL_TIMING="next_open"     # 卖出时机
$env:EXECUTION_SHIFT_T1_SELL="true"        # T+1卖出
$env:EXECUTION_ALLOW_INTRADAY="false"      # 允许日内
```

## config.ini（中等优先级）

```ini
[execution]
buy_timing = next_open
sell_timing = next_open
shift_t1_sell = true
allow_intraday = false
```

## 代码默认值（最低优先级）

在 `get_execution_policy()` 中定义

## 优先级规则

1. 环境变量覆盖config.ini
2. config.ini覆盖代码默认值
3. 某个参数缺失时自动降级到下一级
```

### ⏳ 工作量估算

- 文档编写：1.5小时
- 实现优先级逻辑：1小时
- **总耗时：2.5小时**

---

## 问题M4：缺乏统一的日志和输出格式

### 🎯 问题描述

**位置：** 多个模块中的日志输出

**现象：**
日志风格不一致：

```python
# engine.py 第74行 - 有标签和logger
log_info(f"[STRATEGY] TopN={int(spec.top_n)} ...", logger)

# signal_processor.py 第312行 - 仅有消息
log_info("预检结果：" + "，".join(parts) + "。")

# portfolio.py 第115行 - 格式不统一
log_info(f"出现买入信号的股票数量 {len(df_summary)}", logger)

# 结果：
# - 消息格式混乱
# - 难以解析和统计日志
# - 监控系统难以识别
```

### 💡 改进方案

**统一的日志工具函数：**

```python
# core/logging_utils.py（新建）

import logging
from typing import Any, Dict

logger = logging.getLogger(__name__)

def log_metric(metric_name: str, **kwargs) -> None:
    """
    记录指标 - 统一格式

    使用：log_metric("STRATEGY", topn=10, sort_spec=["score"])
    输出：[METRIC] STRATEGY topn=10 sort_spec=['score']
    """
    items = " ".join(f"{k}={v}" for k, v in kwargs.items())
    logger.info(f"[METRIC] {metric_name} {items}")

def log_stage(stage_name: str, status: str, duration_ms: float = None) -> None:
    """
    记录处理阶段

    使用：log_stage("SIGNAL_PRECHECK", "completed", 250)
    输出：[STAGE] SIGNAL_PRECHECK completed (250ms)
    """
    msg = f"[STAGE] {stage_name} {status}"
    if duration_ms is not None:
        msg += f" ({duration_ms:.0f}ms)"
    logger.info(msg)

def log_data_quality(source: str, **metrics) -> None:
    """
    记录数据质量

    使用：log_data_quality("SIGNAL", total=1000, valid=950)
    输出：[DATA] SIGNAL total=1000 valid=950 (95.0%)
    """
    items = " ".join(f"{k}={v}" for k, v in metrics.items())
    logger.info(f"[DATA] {source} {items}")

def log_warning_with_context(message: str, context: Dict[str, Any]) -> None:
    """
    记录警告并附加上下文
    """
    ctx_str = " ".join(f"{k}={v}" for k, v in context.items())
    logger.warning(f"{message} [{ctx_str}]")

# 使用示例
log_metric("STRATEGY", topn=10, sort_spec=["score"])
log_stage("SIGNAL_EXTRACTION", "completed", 250)
log_data_quality("SIGNAL", total=1000, valid=950, invalid=50)
```

### ⏳ 工作量估算

- 创建日志工具：1小时
- 更新调用：1.5小时
- **总耗时：2.5小时**

---

## 问题M5：类型提示不完整

### 🎯 问题描述

**位置：** 许多函数缺少完整的类型提示

**现象：**

```python
# engine.py 第164行
def _build_signal_payload(df: pd.DataFrame, spec) -> tuple[pd.DataFrame, pd.DataFrame]:
    # spec 缺少类型！

# engine.py 第366行
def build_trades_from_signals(df: pd.DataFrame, signal_df: pd.DataFrame = None,
                             stock_code: str = None, use_stop_loss: bool = False,
                             execution_policy=None) -> pd.DataFrame:
    # execution_policy 缺少类型！
```

### 💡 改进方案

```python
from typing import Optional, List, Dict, Tuple
from core import StrategySpec, ExecutionPolicy

# 改为完整的类型提示
def _build_signal_payload(
    df: pd.DataFrame,
    spec: StrategySpec
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    ...

def build_trades_from_signals(
    df: pd.DataFrame,
    signal_df: Optional[pd.DataFrame] = None,
    stock_code: Optional[str] = None,
    use_stop_loss: bool = False,
    execution_policy: Optional[ExecutionPolicy] = None
) -> pd.DataFrame:
    ...
```

### ⏳ 工作量估算

- 扫描并添加类型提示：2-3小时

---

## 问题M6：代码注释和文档不足

### 🎯 问题描述

**位置：** 某些复杂逻辑缺乏注释

**示例：**

```python
# engine.py 第477-482行 - 缺乏注释
if not holding and buy_exec[i]:
    if i < n - 1:  # ← 为什么？
        entry_idx = i + 1  # ← 为什么+1？
        entry_price = opens[entry_idx]
        holding = True
    else:
        skipped_last_buy += 1
```

### 💡 改进方案

```python
# 添加清晰的注释
if not holding and buy_exec[i]:
    # T+1交割规则：当日信号在次日成交
    # 如果信号在最后一天，没有后续交易日，无法成交
    has_next_bar = i < n - 1
    if has_next_bar:
        # 次日成交：使用次日开盘价
        entry_idx = i + 1  # T+1延迟
        entry_price = opens[entry_idx]
        holding = True
    else:
        # 最后一天的买信号无法执行
        skipped_last_buy += 1
```

### ⏳ 工作量估算

- 添加关键注释：2-3小时

---

## 📊 可维护性问题总结

| # | 问题 | 工作量 | 优先级 |
|----|------|--------|--------|
| M1 | 硬编码常数 | 3h | 中 |
| M2 | 异常处理不一致 | 4h | 中 |
| M3 | 配置优先级不清 | 2.5h | 中 |
| M4 | 日志格式不一致 | 2.5h | 低 |
| M5 | 类型提示不完整 | 2-3h | 低 |
| M6 | 注释文档不足 | 2-3h | 低 |

**总工作量：** 16-19小时

---

## 🎯 建议实施顺序

### 第1优先级（这周）
1. **M1：硬编码常数** - 基础，其他改进依赖
2. **M2：异常处理** - 影响整个系统

### 第2优先级（本周末）
1. **M3：配置优先级** - 文档化现有架构

### 第3优先级（本月）
1. **M4-M6：日志、类型、注释** - 代码整洁

---

**文档版本：** 1.0
**最后更新：** 2026-02-23
**状态：** ✅ 完成


# 急速回测框架 - 代码审查报告（状态跟踪版）

> **首次审查**: 2026-03-06  
> **上次重整**: 2026-03-09  
> **本次更新**: 2026-03-10  
> **范围**: 回测主路径、broker 路线、配置与运行时、指标层、测试覆盖  
> **说明**: 本文记录 2026-03-06 审查问题及其修复状态。截至 2026-03-10，正文问题均已修复，保留描述供回溯；历史记录请查看 Git 历史。

---

## 目录

- [当前结论](#当前结论)
- [主调用路径](#主调用路径)
- [一、正确性与一致性问题](#一正确性与一致性问题)
- [二、运行时与维护性问题](#二运行时与维护性问题)
- [三、指标层问题](#三指标层问题)
- [四、测试覆盖缺口](#四测试覆盖缺口)
- [五、建议修复顺序](#五建议修复顺序)
- [已移除内容说明](#已移除内容说明)

---

## 当前结论

截至 **2026-03-10**，本文列出的审查问题均已完成修复，当前未发现新的未修复 P0/P1。

本次增补修复包括：

1. broker 风控覆盖 `net_value` 后 `daily_return` 未同步更新
2. PrintHook 恢复 stdout 前未 flush 导致尾部输出丢失
3. pytest 临时目录在 Windows ACL 下不可用的问题（改为 `cmd mkdir` + `_pytest_tmp_access`）

### 2026-03-10 修复状态更新

以下条目已在本轮改造中完成（含 2026-03-09 与 2026-03-10 增补修复）：

1. broker `next_open` 预算未来函数（已修复）
2. broker `allow_missing_stock_data` 语义（已修复）
3. broker assess 旧 fills 污染（已修复）
4. `execution_policy` 解析/构造白名单不一致（已修复）
5. `PrintHook` 替换 `builtins.print`（已改为 stdout 包装，恢复前 flush）
6. `PLOTLY_RENDERER=browser` 入口硬编码（已移除）
7. `load_config()` 统一异常包装（已接入）
8. `_CONFIG_CACHE` 线程锁（已接入）
9. `validate_strategy()` 未接入主流程（已接入）
10. `BaseStrategy.STRATEGY_META` 抽象声明不一致（已修复为类属性契约）
11. KDJ/ATR/ADX/VWAP/SMA 指标语义与性能问题（已修复）
12. broker 边界回归（预算无未来函数、缺行情、stale fills）已补充
13. pytest 临时目录策略（已统一到 `_pytest_tmp/`，conftest.py 自动清理旧运行，测试不再向 `output/` 写入临时文件）
14. broker 风控覆盖 `net_value` 后 `daily_return` 未同步更新（已修复）

---

## 主调用路径

```text
main.py
-> app.run_application()
-> BacktestApplication.run()
-> backtest.run_portfolio_backtest()
-> PortfolioBacktestRunner.run()
   -> curve | assess | single
```

组合回测的关键分支为：

```text
批量单票回测
-> 信号合并 / TopN
-> legacy/slot: build_trade_segments() -> merge_net_value_from_trading_dfs()
-> broker: run_broker_portfolio()
```

---

## 一、正确性与一致性问题

**状态**: 以下问题已于 2026-03-09 修复，保留问题描述供回溯。

### 1. broker `next_open` 预算阶段使用当日 `close`，形成未来函数

| 属性 | 值 |
|---|---|
| 严重性 | P0 |
| 文件 | `backtest/broker/runner.py:103-112, 323-325, 413-415, 455-506` |
| 影响 | 开盘买入预算与仓位上限受当日收盘价影响，产生 look-ahead bias |

**现状**

`_build_close_map_for_codes()` 只读取给定交易日的 `close`，但该值在 broker 日循环开头就被用于 `mark_to_market()`，随后又被用于：

- `max_gross_exposure` 预算
- `max_single_position_pct` 上限判断
- 已有持仓的参考估值

同一批交易计划本身仍在 [backtest/broker/plan.py](D:/项目/急速回测_重构版/backtest/broker/plan.py) 中按 `entry_price_type="open"` 执行，因此预算阶段已经提前看到了当天收盘价。

**建议**

1. 将“预算估值”与“收盘估值”拆开。
2. `next_open` 的预算使用 `open` 或前收估值，不使用同日 `close`。
3. 增加回归测试，验证持仓股当日 `open=10, close=20` 时，新买单预算不受 `close` 变化影响。

---

### 2. `allow_missing_stock_data` 在 broker 路线不生效

| 属性 | 值 |
|---|---|
| 严重性 | P1 |
| 文件 | `README.md:67`, `backtest/allocation/allocator.py:47-58`, `backtest/broker/runner.py:305-306`, `backtest/broker/plan.py:40-53` |
| 影响 | 单个缺行情标的可中断整个 broker 回测，行为与 legacy/slot 不一致 |

**现状**

文档将 `allow_missing_stock_data` 描述为全局开关，但当前只有 legacy/slot 路线会透传该开关给 `PriceDataCache`。  
broker 启动时会无条件遍历 `signal_df` 中所有代码并调用 `load_price_df()`；一旦缺文件，直接抛 `PriceDataError` 并中断。

**建议**

1. broker 统一改为走 `PriceDataCache`，显式支持 `allow_missing_stock_data`。
2. 缺行情时记录 warning，并跳过对应 `TradePlan` / `stock_code`。
3. 若产品层决定 broker 必须严格模式，则需要同步改文档，而不是继续沿用当前描述。

---

### 3. broker assess 可能复用旧的 `portfolio_fills.csv`

| 属性 | 值 |
|---|---|
| 严重性 | P1 |
| 文件 | `backtest/evaluation/assess.py:104-111`, `backtest/broker/runner.py:278-279, 580-591` |
| 影响 | `assess` 结果可能被前一轮运行的 fills 污染 |

**现状**

`load_assess_broker_fills()` 在内存中没有 fills 时，会回退读取 `portfolio_fills.csv`。  
broker 在“无交易计划”分支会显式写空文件，但在正常结束分支只有 `broker.fills` 非空才会覆盖写盘。这样在：

- 本次零成交
- `clear_outputs=0`
- assess 依赖磁盘回退

这组条件下，会读取到上一次运行遗留的 fills。

**建议**

1. broker 每次运行都覆盖写出 `portfolio_orders.csv` 与 `portfolio_fills.csv`，哪怕为空。
2. fast pipeline 下也应显式返回空的 `PortfolioStageResult.portfolio_orders_df` / `portfolio_fills_df`。
3. 补回归测试：连续两次运行，第二次零成交，确认 assess 不会读取第一次的成交文件。

---

### 4. `execution_policy` 解析白名单与构造白名单不一致

| 属性 | 值 |
|---|---|
| 严重性 | P2 |
| 文件 | `core/execution_policy.py:21-27, 43-51` |
| 影响 | 配置解析与配置校验的错误语义不一致，增加排障成本 |

**现状**

`_normalize_timing()` 接受：

- `next_open`
- `signal_close`
- `next_close`
- `signal_open`

但 `get_execution_policy()` 最终只允许：

- `buy_timing == next_open`
- `sell_timing in {signal_close, next_open}`

这会导致“解析器接受、构造器再拒绝”的双阶段不一致。

**建议**

1. 统一白名单。
2. 若只支持当前两种卖出语义，直接在解析阶段报错。
3. 配套更新配置文档，避免用户看到“可写但不可运行”的值。

---

## 二、运行时与维护性问题

**状态**: 以下问题已于 2026-03-09 修复，保留问题描述供回溯。

### 1. `PrintHook` 替换全局 `builtins.print`

| 属性 | 值 |
|---|---|
| 文件 | `app/console.py:93-122` |
| 影响 | threading backend、异常中断或第三方库输出可能受影响 |

当前实现直接替换全局 `builtins.print`。这在单进程串行场景可工作，但它会扩大影响面：任何未预期的异常路径都可能让 hook 恢复逻辑失效，或者影响其他线程中的输出行为。

**建议**: 改为 logger / handler / contextvar 方案，避免修改全局内建函数。

---

### 2. `PLOTLY_RENDERER` 被硬编码为 `browser`

| 属性 | 值 |
|---|---|
| 文件 | `app/__init__.py:9` |
| 影响 | headless 环境、CI、远程服务器下容易触发浏览器相关问题 |

当前入口层在启动时执行：

```python
os.environ.setdefault("PLOTLY_RENDERER", "browser")
```

这属于环境假设，不应该在应用主入口里无条件硬编码。

**建议**: 仅在 `plot_net_value=1` 且本地交互环境下设置，或将 renderer 交给配置层控制。

---

### 3. `load_config()` 缺少统一异常包装

| 属性 | 值 |
|---|---|
| 文件 | `config/app_config.py` |
| 影响 | 用户配置错误时，异常栈容易直接落到深层解析函数 |

当前 `load_config()` 顺序调用多个 section builder，但没有统一包装成 `ConfigurationError`。  
用户设置非法环境变量时，错误信息会直接暴露为底层 `ValueError` / `TypeError`，可读性一般。

**建议**: 在 `load_config()` 外层统一包成 `ConfigurationError`，并附带 section / key 上下文。

---

### 4. `_CONFIG_CACHE` 无线程锁

| 属性 | 值 |
|---|---|
| 文件 | `config/app_config.py:43, 98-101` |
| 影响 | threading backend 下可能重复加载配置，存在竞态窗口 |

当前 `_CONFIG_CACHE` 为模块级全局变量，`get_config(reload=True)` 没有锁。  
虽然 `AppConfig` 本身是 frozen dataclass，最终数据大概率一致，但并发场景中仍可能出现重复初始化和不可预期的读取顺序。

**建议**: 为缓存增加轻量锁，或者明确声明只支持进程级隔离场景。

---

### 5. 策略校验函数已实现，但未接入主流程

| 属性 | 值 |
|---|---|
| 文件 | `strategies/strategy_loader.py:46-73` |
| 影响 | `STRATEGY_META` 错误只能在运行期暴露 |

`validate_strategy()` 已实现 `sort_spec`、`portfolio_num_j/i`、`top_n` 等约束校验，但 `load_strategy()` 返回前并未调用它。  
这导致策略模块即使元信息不合法，也往往在更晚的运行阶段才失败。

**建议**: 在 `load_strategy()` 成功构造策略实例后立即调用 `validate_strategy()`。

---

### 6. `BaseStrategy.STRATEGY_META` 的抽象声明与实际用法不一致

| 属性 | 值 |
|---|---|
| 文件 | `strategies/base.py:13-14` |
| 影响 | 接口契约语义混乱，IDE / 类型系统提示不准确 |

基类将 `STRATEGY_META` 声明为 `@property @abstractmethod`，但实际所有策略都以 **class attribute** 的形式提供。  
这虽然在 Python 运行时能工作，但接口语义并不准确。

**建议**: 二选一：

1. 将基类改成普通类属性约定。
2. 要求所有策略实现真正的 `@property`。

---

## 三、指标层问题

**状态**: 以下问题已于 2026-03-09 修复，保留问题描述供回溯。

### 1. KDJ 仍使用 O(n) Python 循环

| 属性 | 值 |
|---|---|
| 文件 | `indicators/indicator_utils.py` |
| 影响 | 多股票批量回测时性能不必要地受限 |

K、D 的递推本质上可转为 `ewm()` 或更紧凑的向量化实现；当前逐元素 Python 循环会放大单票指标计算成本。

---

### 2. ATR / ADX 重复计算 True Range

| 属性 | 值 |
|---|---|
| 文件 | `indicators/indicator_utils.py` |
| 影响 | 逻辑重复，维护时容易出现一处修复另一处遗漏 |

建议提取共享的 `_compute_true_range()`，避免 ATR 与 ADX 分别维护一套相同逻辑。

---

### 3. `compute_VWAP` 采用跨序列累积，语义偏离日内 VWAP

| 属性 | 值 |
|---|---|
| 文件 | `indicators/indicator_utils.py` |
| 影响 | 指标名与实际含义不完全一致，可能误导策略作者 |

当前实现更接近“历史累计均价”，而不是通常意义上按交易日重置的 VWAP。

---

### 4. `compute_SMA` 的 `min_periods=1` 与其他指标行为不一致

| 属性 | 值 |
|---|---|
| 文件 | `indicators/indicator_utils.py` |
| 影响 | 序列开头的指标行为不统一，策略作者不容易形成稳定预期 |

当前 SMA 在窗口未满时直接返回部分均值，而项目内其他指标不少采用“窗口未满返回 NaN”的约定。

---

## 四、测试覆盖缺口

**状态**: 以下问题已于 2026-03-10 修复，保留问题描述供回溯。

### 1. 现有一致性测试只覆盖“同引擎重复运行稳定”，未覆盖“跨引擎语义一致”

`tests/test_end_to_end_consistency.py` 当前只验证：

- legacy 重复两次结果一致
- slot 重复两次结果一致
- broker 重复两次结果一致

它并不验证三种引擎面对同一输入时是否得到一致或符合预期的结果边界。

---

### 2. 缺少 broker 预算无未来函数测试

建议新增：

- `tests/test_broker_budget_no_lookahead.py`

最小场景：

- 旧持仓股票当日 `open=10, close=20`
- 同日还有新买单
- 断言新买单预算不因 `close=20` 而扩大

---

### 3. 缺少 broker 对 `allow_missing_stock_data=1` 的测试

建议新增：

- `tests/test_broker_allow_missing_stock_data.py`

最小场景：

- 一个信号股票有行情
- 一个信号股票缺行情
- `allow_missing_stock_data=1`
- 断言 broker 仅跳过缺行情标的，而不是整轮失败

---

### 4. 缺少 broker assess 防旧 fills 污染测试

建议新增：

- `tests/test_assess_broker_stale_fills.py`

最小场景：

- 第一次 broker 运行有 fills
- 第二次 broker 运行零成交且不清空输出
- 断言 `build_assess_summary_from_broker()` 读取的是本次空结果

---

### 5. 当前测试环境的临时目录策略不稳定

本轮执行：

```powershell
python -m pytest -q tests/test_broker_weighting_merge.py tests/test_assess_broker_mode.py tests/test_window_end_next_open.py
```

其中已有 6 个测试通过，但 `tests/test_assess_broker_mode.py` 中依赖 `tmp_path` 的用例因系统 `%TEMP%` 目录权限问题报错。  
这说明测试体系除了业务断言本身，还需要一个 **repo 内可控的临时目录策略**。

**修复**: 已在 2026-03-15 统一到 `_pytest_tmp/`，conftest.py 自动清理旧运行（保留最近 5 次），所有测试文件不再向 `output/` 写入临时目录。

---

## 五、建议修复顺序

**状态**: 已完成，仅保留历史顺序以便复盘。

### 第一阶段：先修结果正确性

1. 修复 broker `next_open` 预算使用当日 `close`
2. 统一 broker 对 `allow_missing_stock_data` 的语义
3. 修复 broker assess 旧 fills 污染

### 第二阶段：统一配置与运行时行为

1. 统一 `execution_policy` 白名单
2. 移除全局 `print` hook 或至少缩小作用域
3. 移除 `PLOTLY_RENDERER=browser` 硬编码
4. 为 `get_config()` 增加线程安全保护和统一异常包装
5. 将 `validate_strategy()` 接入加载流程

### 第三阶段：清理指标与测试空白

1. 补 broker 三个关键回归测试
2. 统一测试临时目录策略
3. 处理 KDJ / VWAP / SMA 等指标语义与性能问题

---

## 已移除内容说明

本次重整已从正文删除以下内容：

- 已修复的历史 bug
- 已澄清、已判定不适用的旧条目
- 未在当前代码中重新验证、且存在过期风险的旧版结论

如需查看完整历史问题列表，请直接查阅：

- Git 历史中的旧版 `docs/code_review_20260306.md`
- 相关提交记录

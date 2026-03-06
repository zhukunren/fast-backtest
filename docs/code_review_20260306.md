# 急速回测框架 -- 代码审查报告（合并版）

> **审查日期**: 2026-03-06
> **审查范围**: 全部核心模块（引擎层、信号处理、交易分配、净值计算、策略加载、配置管理、测试体系）
> **审查基准**: commit `4731312` (HEAD) → 更新至 `aa5ca82` (perf/p2-roadmap)
> **合并来源**: `docs/code_review_20260306.md` + `code_review_20260306.md` + 按层深度审查（2026-03-06 追加）

---

## 目录

- [概述](#概述)
- [调用路径总览](#调用路径总览)
- [一、高严重性 Bug (P0)](#一高严重性-bug-p0)
- [二、中等严重性问题 (P1)](#二中等严重性问题-p1)
- [三、性能问题 (P2)](#三性能问题-p2)
- [四、设计改进建议 (P3)](#四设计改进建议-p3)
- [五、测试覆盖率缺口](#五测试覆盖率缺口)
- [六、修复优先级总览](#六修复优先级总览)
- [七、按层深度审查（2026-03-06 追加）](#七按层深度审查2026-03-06-追加)
- [附录A：逐函数审查摘要（主路径视角）](#附录a逐函数审查摘要主路径视角)
- [附录B：审查文件清单](#附录b审查文件清单)

---

## 概述

本次审查覆盖回测框架核心模块，共计 20+ 个源文件。合并两份审查结论后，标记为：

- **P0**: 7 项
- **P1**: 17 项
- **P2**: 9 项
- **P3**: 7 项

2026-03-06 追加按层深度审查，覆盖全部 112 个源文件（含 app/config/core/data/strategies/backtest/indicators/tests），新增 **架构级发现 26 项**（见[第七章](#七按层深度审查2026-03-06-追加)）。

问题主要集中在以下方面：

1. **净值/收益计算层** -- 多套并存的计算逻辑存在语义不一致
2. **状态机** -- T+1 卖出移位的边界条件处理不完善
3. **信号预检/合并** -- 过度严格或缺少异常处理，易形成单点故障
4. **全局状态** -- 影响并行性、可测试性和多策略切换
5. **测试体系** -- 滚动分配、净值合并、TopN 等核心模块覆盖不足

---

## 修复状态（更新至 2026-03-06）

| 编号 | 状态 | 说明 |
|------|------|------|
| P0-1 | 已修复 | 回测结果返回值不再内嵌百分比字符串，保留数值 |
| P0-2 | 已修复 | 同日买卖且 `allow_intraday=False` 时，卖出延迟到下一交易日 |
| P0-3 | 已修复 | `next_open` 末尾卖出标记为 `forced_final_exit` |
| P0-4 | 不适用 | 当前实现已在风控后回填 `cost_summary`（仍属脆弱点） |
| P0-5 | 已修复 | 合并后新增 `avg_position_value` 并明确语义 |
| P0-6 | 已修复 | T+1 shift 失败改为同日卖出兜底，不再丢失交易 |
| P0-7 | 已修复 | 预检单股异常不再中断全流程，改为告警放行 |
| P0-8 | 已修复 | 止损触发后的净值曲线使用覆盖后的信号 |
| P0-9 | 已修复 | broker next_open 卖出后同日买入预算使用更新后的持仓 |
| P1-1 | 已修复 | 基准收益改为 close-to-close |
| P1-2 | 已修复 | ST 判断改为按行读取 `stock_name` |
| P1-3 | 已澄清 | 增加注释说明 next_open 的 shift 对齐语义 |
| P1-4 | 不适用 | 未复现 exec_flags 不一致问题 |
| P1-5 | 已修复 | Sharpe 等使用 `equity_curve.daily_return` |
| P1-6 | 已修复 | 运行前重置全局缓存，避免跨运行污染 |
| P1-7 | 已修复 | `backtest_results` 复用一次状态机结果 |
| P1-8 | 已澄清 | 明确未激活槽位仅前导 NaN 填充为 1.0 |
| P1-9 | 已修复 | SQL 查询使用参数化 |
| P1-10 | 已修复 | 策略路径增加安全校验（可显式放行） |
| P1-11 | 已修复 | JIT 统计逻辑与 Python 路径一致化 |
| P1-12 | 不适用 | 未复现失败被 completed 覆盖问题 |
| P1-13 | 已修复 | 非 quiet 模式输出 `[TAG]` 日志 |
| P1-14 | 已修复 | 允许配置失败/空表容忍比例 |
| P1-15 | 已修复 | 将环境变量显式传入 worker |
| P1-16 | 已修复 | fast_pipeline 裁剪仅在不写输出时启用 |
| P1-17 | 已修复 | 新增 `avg_net_value`，保留 `sum_net_value` 兼容 |
| P1-18 | 已修复 | 滑点不再被重复扣减（broker/现金路径） |
| P2-1 | 已优化 | 预检向量化，批量判断可成交 |
| P2-2 | 已优化 | `backtest_results` 跳过重复排序（仍保留 copy） |
| P2-3 | 已修复 | 日期索引改为 `to_numpy()` |
| P2-4 | 已优化 | 分配器按可用槽位调度，减少无效循环 |
| P2-5 | 已修复 | 状态机统计不再二次扫描 |
| P2-6 | 已修复 | 去除中间 Series 生成 |
| P2-7 | 已修复 | TopN 候补填充改用预聚合映射 |
| P2-8 | 已优化 | fast_pipeline 可通过 `JOBLIB_BACKEND=threading` 避免序列化 |
| P2-9 | 已澄清 | 上游未保证去重，保留预检去重 |
| P3-1 | 已部分优化 | entry/exit 构建统一，next_open 与 close 共享 returns_calculator，补齐 close_jit 对齐测试 |
| P3-2 | 已部分优化 | MemoryStore 增加子存储分组并迁移调用点 |
| P3-3 | 已部分优化 | 关键路径统一为 BacktestError 子类（覆盖 strategy_spec/validators/signal_schema/mysql_support 等） |
| P3-4 | 已修复 | 策略接口文档与代码一致化 |
| P3-5 | 不适用 | 缓存 key 已包含日期范围 |
| P3-6 | 已修复 | MySQL 回退日志改为 logger 输出 |
| P3-7 | 已优化 | 板块择时逻辑抽出为独立函数 |

---

## 调用路径总览

```
main.py -> run_application()
  └─ BacktestApplication.run()
       ├─ get_config()                          # 配置加载
       ├─ validate_config()                     # 配置校验
       ├─ load_strategy()                       # 策略加载
       ├─ run_portfolio_backtest()              # 核心流程
       │    ├─ backtest_all_stocks()            # 阶段1: 批量单票回测
       │    │    └─ backtest_one_stock() x N    #   Joblib 并行
       │    │         ├─ _read_price_df()       #     MySQL 读取
       │    │         ├─ trade_func(df)         #     策略函数
       │    │         ├─ apply_trade_state_machine()  #  状态机
       │    │         └─ backtest_results()     #     指标计算
       │    ├─ save_signal_data()               # 阶段2: TopN 信号合并
       │    │    ├─ read_and_concat_signal_dict()
       │    │    ├─ precheck_tradable()         #     可成交预检
       │    │    └─ TopN 排序/去重/候补填充
       │    └─ _run_portfolio_stage()           # 阶段3: 组合净值
       │         ├─ build_trade_segments()      #     滚动持仓分配
       │         └─ merge_net_value_from_trading_dfs()  # 净值合并
       │              ├─ add_position_and_returns_close_auto()
       │              ├─ apply_risk_control()
       │              └─ 净值合并 + 利用率计算
       └─ _print_final_summary()               # 结果输出
```

---

## 一、高严重性 Bug (P0)

### P0-1: `backtest_results` 百分比格式化嵌入返回值

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/engine_metrics.py` |
| **行号** | 440-443 |
| **类型** | 设计 Bug |
| **影响** | 下游代码无法对返回值做数学运算 |

**问题描述**:

```python
result = {
    k: f"{v * 100:.2f}%" if k in percent_keys and isinstance(v, float) else v
    for k, v in result.items()
}
```

将 "累计收益率"、"胜率"、"最大回撤" 等数值字段格式化为字符串（如 "15.23%"）后返回。后续 `portfolio_runner.py:176` 需要对这些值做加权平均等数学运算，只能通过额外的 "单笔平均收益率*交易笔数" 乘积字段绕过。

**展示逻辑不应侵入计算层。**

**修复建议**: 返回原始数值，由展示层负责格式化。在返回字典中添加 `"_formatted"` 子字典，或提供单独的 `format_results()` 函数。

---

### P0-2: `add_position_and_returns_cash` 买卖同天 `allow_intraday=False` 逻辑缺陷

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/net_value_positions.py` |
| **行号** | 301-308 |
| **类型** | 逻辑 Bug |
| **影响** | 持仓可能永远无法关闭 |

**问题描述**:

```python
if prev_pos == 0 and e:
    if x and (not allow_intraday):
        buy_exec = True   # 只买，卖被忽略
    else:
        buy_exec = True
        sell_exec = bool(x)
```

当 `allow_intraday=False` 且同一天有买入和卖出信号时，代码只执行买入，**卖出信号被静默丢弃**。但持仓已建立，后续如果没有新的卖出信号，该持仓可能永远无法关闭。

**修复建议**: 在 `allow_intraday=False` 分支中，应将卖出信号延迟到下一个交易日，而非直接丢弃。可设置 `pending_sell = True` 标记。

---

### P0-3: `final_exit` 不区分 `sell_timing`

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/engine_metrics.py` |
| **行号** | 174-188 |
| **类型** | 逻辑 Bug |
| **影响** | 回测末尾持仓收益计算与执行策略语义不一致 |

**问题描述**:

```python
if holding:
    exit_idx = n - 1
    exit_price = closes[exit_idx]  # 永远用收盘价
    trades.append({
        ...
        "sell_reason": "final_exit",
    })
```

回测末尾未平仓的交易强制以收盘价退出，但当 `sell_timing="next_open"` 时，应该无法平仓（没有下一根 K 线），或至少应标注为特殊退出类型。

同理，`build_trades_from_signals` 中的正常卖出（行 152-158）在最后一根 K 线且 `sell_timing="next_open"` 时，也会退化为收盘价卖出。

**修复建议**:
1. 在 `final_exit` 中区分 `sell_timing`，对 `next_open` 模式标注 `"sell_reason": "forced_final_exit"`
2. 考虑对 `next_open` 模式的 `final_exit` 不计入正常交易统计

---

### P0-4: 成本汇总在 `apply_risk_control` 后可能丢失

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/net_value_merge.py` |
| **行号** | 220-238 |
| **类型** | Bug |
| **影响** | 成本报告数据不准确 |

**问题描述**:

```python
cost_summary = processed_df.attrs.get("cost_summary")
if risk_cfg.enabled:
    processed_df = apply_risk_control(processed_df, ...)
    # apply_risk_control 内部 df.copy() 不复制 attrs
    if cost_summary is not None:
        processed_df.attrs["cost_summary"] = cost_summary  # 手动恢复
```

`apply_risk_control` 内部的 `df.copy()` 会丢失 DataFrame 的 `attrs` 字典。虽然第 237 行尝试恢复，但这种修复依赖于事先保存到临时变量。

**风险**: 如果 `apply_risk_control` 的实现改变（如多次 copy、内部修改 attrs），恢复逻辑将失效。

**修复建议**: 在 `apply_risk_control` 内部保证 attrs 传递，或改用显式的返回值携带 cost_summary，不依赖 attrs 机制。

---

### P0-5: `position_value` 合并计算语义不明

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/net_value_merge.py` |
| **行号** | 415 |
| **类型** | Bug |
| **影响** | 合并后的持仓价值数值可能误导 |

**问题描述**:

```python
merged["position_value"] = (sum_pos / len(pos_cols)).to_numpy()
```

`sum_pos` 是所有组合持仓价值的总和，除以列数（组合数量）得到平均值。但：
- 与 `utilization_rate`（第 414 行：`sum_pos / sum_nv`）的维度不同
- 与 `net_value_positions.py:495` 中 `position_value = 持仓价值 / 初始资本` 的定义也不同
- 下游代码可能误用这个值

**修复建议**: 统一 `position_value` 的语义定义，并在代码和文档中明确记录。

---

### P0-6: 状态机 T+1 shift 失败时交易被默默丢弃

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/state_machine.py` |
| **行号** | 147-158 |
| **类型** | 逻辑 Bug |
| **影响** | 持仓泄漏（建仓但永不平仓） |

**问题描述**:

```python
if shift_t1_sell and i == buy_pos + 1:
    shift_pos = i + 1
    if shift_pos < n:
        sell_trade[shift_pos] = True
        blocked_buy_pos = shift_pos
    else:
        shift_fail += 1
        # 交易被丢弃，in_trade = False
```

当 T+1 卖出移位失败（数据末尾无法再延后一天）时，该笔交易的卖出信号被完全丢弃，`in_trade` 被设为 `False`。但对应的买入已经执行（`buy_trade[buy_pos] = True`），持仓已建立却永不平仓。

JIT 版本（行 201-211）同样存在此问题且无任何统计记录（`# else drop sell`）。

**修复建议**:
1. 当 shift 失败时，在当前位置 `i` 直接执行卖出（不移位），而非丢弃
2. 或在 `build_trades_from_signals` 中用 `final_exit` 机制兜底

---

### P0-7: `signal_precheck.py` 大循环无异常处理

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/signal_precheck.py` |
| **行号** | 57-155 |
| **类型** | 健壮性 |
| **影响** | 单只股票异常导致整个预检崩溃 |

**问题描述**:

```python
for code, g in df.groupby(COL_STOCK_CODE, sort=False):
    # ~100 行无 try-except 的处理逻辑
    price_df = price_cache.get(code, allow_missing=True)
    # ... 逐行判断 is_tradable ...
```

如果某只股票的行情数据异常（如列缺失、类型错误），会导致整个 `precheck_tradable` 函数抛出异常，所有股票的预检结果丢失。

**修复建议**: 在 `for code, g in ...` 循环内添加 try-except，对单只股票的异常记录日志后 continue。

---

### P0-8: 止损触发未反映到净值曲线

| 属性 | 值 |
|------|------|
| **文件** | `backtest/engine_metrics.py` |
| **类型** | 逻辑 Bug |
| **影响** | 净值曲线与止损成交不一致 |

**问题描述**:
`backtest_results` 在启用止损时会写入 `direction_override`，但仍把旧的 `buy_trade/sell_trade` 传给 `build_daily_equity_curve`。当传入 buy/sell 数组时，函数不会再读取 `direction`，导致止损卖出未进入净值曲线。

**修复**: 在止损覆盖后重新用覆盖后的 `direction` 运行一次状态机，生成新的 buy/sell 供净值曲线使用。

---

### P0-9: broker next_open 卖出后同日无法再买入

| 属性 | 值 |
|------|------|
| **文件** | `backtest/broker_runner.py` |
| **类型** | 资金约束错误 |
| **影响** | 同日卖出后的资金未计入买入预算，系统性欠配仓 |

**问题描述**:
`broker_runner` 在处理卖出前计算 `equity_before/invested_value`，卖出后现金增加，但买入预算仍用卖出前的 `invested_value`，导致 next_open 同日卖后买被错误限制。

**修复**: 卖出后重新 mark-to-market，并用更新后的 `equity/holding` 计算预算。

---

## 二、中等严重性问题 (P1)

### P1-1: 基准收益率混用开盘/收盘价

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/engine_metrics.py` |
| **行号** | 356-358 |
| **类型** | 计算错误 |

```python
start_price = df.loc[first_day, "open"]   # 开盘价
end_price = df.loc[last_day, "close"]     # 收盘价
benchmark_return = end_price / start_price - 1
```

标准做法应统一使用 close-to-close 或 open-to-open。混用会引入开盘跳空噪声，使基准收益率偏高或偏低。

---

### P1-2: ST 股票名称取第一行，不跟踪摘帽/戴帽变化

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/signal_precheck.py` |
| **行号** | 77-78 |
| **类型** | 数据错误 |

```python
p_stock_name = str(price_df["stock_name"].iloc[0]).strip() or None
```

ST 标识（影响涨跌幅阈值：4.9% vs 9.8%/19.8%）可能在回测期间变化。但代码始终按首行的 `stock_name` 判断。如果某股票在回测期间摘帽 ST，后续的涨跌幅判断将使用错误的阈值。

**修复建议**: 按行取 `stock_name`，或在 `_get_price_meta` 中缓存日期到名称的映射。

---

### P1-3: `next_open` 模式下两个模块的索引约定不一致

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/engine_metrics.py:153` vs `backtest/net_value_positions.py:439` |
| **类型** | 一致性问题 |

- `build_trades_from_signals`: 卖出信号在 `i`，执行在 `i+1`（`exit_idx = i + 1`）
- `add_position_and_returns_cash`: 卖出信号通过 `shift(1)` 延迟，执行在当前行（`open_arr[i]`）

两种方式在数学上等价，但**索引约定不同**，维护时容易引入偏差。

---

### P1-4: `_infer_exec_flags_next_open` 与 `add_position_and_returns` 的买卖标记逻辑不同

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/net_value_positions.py` |
| **行号** | 200-205 vs 44-110 |
| **类型** | 一致性问题 |

`_infer_exec_flags_next_open` 在成本计算时用于推断买卖执行标记，但其逻辑与 `add_position_and_returns` 中的循环逻辑可能产生不同的结果（尤其在边界条件下），导致成本计算与实际持仓不匹配。

---

### P1-5: 日收益率重复计算与口径差异

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/engine_metrics.py` |
| **行号** | 392 |
| **类型** | 冗余/精度 |

```python
daily_returns = equity_curve["equity"].pct_change().fillna(0)
```

`equity_curve` 已包含 `daily_return` 列（由 `build_daily_equity_curve` 计算）。这里从累计净值重新反推日收益率，因浮点精度差异，两种计算方式结果可能有 1e-15 级别的偏差，在计算 Sharpe 等指标时可能放大。

补充：Sharpe 使用 `pct_change` 而非对数收益率，属于口径选择，但需在文档中说明。

---

### P1-6: 全局可变状态影响并行和测试

| 属性 | 值 |
|------|-----|
| **文件** | 多处 |
| **类型** | 设计缺陷 |

以下全局变量在多进程 Joblib 并行时需要子进程重新初始化，且测试间可能相互污染：

| 文件 | 变量 | 用途 |
|------|------|------|
| `core/strategy_spec.py:317` | `_strategy_module_cache` | 策略模块缓存 |
| `backtest/state_machine.py:226` | `_USE_JIT_CACHED` | JIT 开关缓存 |
| `backtest/engine_single_stock.py:37-38` | `_STRATEGY_READY`, `_STRATEGY_TOKEN` | 策略就绪标记 |
| `backtest/net_value_positions.py:36` | `_NET_VALUE_JIT_WARNED` | JIT 警告标记 |
| `strategies/strategy_utils.py:18` | `_INDEX_TIMING_CACHE` | 择时缓存 |

---

### P1-7: `build_trades_from_signals` 和 `build_daily_equity_curve` 各自独立运行状态机

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/engine_metrics.py` |
| **行号** | 100-107 和 265-272 |
| **类型** | 冗余/一致性 |

`backtest_results` 调用这两个函数，它们各自独立运行 `apply_trade_state_machine`。理论上结果应一致，但：
1. 两次状态机运行产生重复的 T+1 统计副作用
2. 如果输入数据在两次调用间被修改（虽然当前代码没有），结果会不一致

**修复建议**: 运行一次状态机，将结果传递给两个函数。

---

### P1-8: `net_value_merge.py` ffill + fillna(1.0) 的矛盾逻辑

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/net_value_merge.py` |
| **行号** | 402-405 |
| **类型** | 逻辑/语义 |

```python
merged[value_cols] = merged[value_cols].ffill()
merged[value_cols] = merged[value_cols].fillna(1.0)
merged["sum_net_value"] = merged[value_cols].mean(axis=1, skipna=False)
```

注释说"避免 skipna 均值导致分母变化"。但 ffill 后只有序列开头（尚未激活的组合）才有 NaN，这些 NaN 被填为 1.0。如果某组合**中途暂停交易**，ffill 会向前填充最后一个有效净值（正确行为），但序列开头的 fillna(1.0) 假设"未激活 = 净值 1.0"在某些场景下不准确。

---

### P1-9: SQL 查询中日期参数使用 f-string 拼接

| 属性 | 值 |
|------|-----|
| **文件** | `data/market_data.py` |
| **行号** | 124-127, 248-251 |
| **类型** | 安全隐患 |

```python
where.append(f"`trade_date` >= '{start_ts.strftime('%Y%m%d')}'")
```

虽然日期经过 pandas 解析，但直接拼接到 SQL 字符串中仍有注入风险。应使用 SQLAlchemy 的 `text()` 配合绑定参数。

---

### P1-10: 策略动态加载无沙箱

| 属性 | 值 |
|------|-----|
| **文件** | `strategies/module_resolver.py` |
| **行号** | 40-44 |
| **类型** | 安全隐患 |

```python
spec = importlib.util.spec_from_file_location(module_name, path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
```

无路径验证、代码签名或沙箱。如果策略路径来自不受信任的来源（如用户输入、Web 接口），存在任意代码执行风险。

**当前风险可控**（路径由 config.ini 和环境变量控制），但应在安全文档中记录。

---

### P1-11: JIT 版本与 Python 版本统计不同步

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/state_machine.py` |
| **行号** | 250-263 |
| **类型** | 一致性 |

JIT 路径使用 `_count_t1_shifts()` 事后统计 T+1 移位次数。但 `_count_t1_shifts`（行 51-95）没有实现 `blocked_buy_pos` 机制，与实际 JIT 状态机（行 183-185）的逻辑不完全一致，可能导致统计偏差。JIT 路径也缺少 `orphan_sell` 统计。

---

### P1-12: 元数据写入竞态条件

| 属性 | 值 |
|------|-----|
| **文件** | `app/application.py` |
| **行号** | 56, 244, 278 |
| **类型** | 健壮性 |

元数据在运行过程中被多处修改：

```
_write_running_metadata()   -> meta["status"] = "running"
_run_backtest() 异常        -> meta["extra"]["status"] = "failed"
_write_completed_metadata() -> meta["extra"]["status"] = "completed"  (可能覆盖 "failed")
```

如果异常发生在中间状态，最终元数据可能覆盖真实的失败原因。

---

### P1-13: PrintHook 吞掉带 `[TAG]` 的日志

| 属性 | 值 |
|------|-----|
| **文件** | `app/console.py` |
| **行号** | 108-109 |
| **类型** | 可观测性 |

带 `[TAG]` 的 print（除 `[ERROR]`/`[FAIL]`）被收集但不直接输出，非 quiet 模式下用户看不到过程日志，调试体验下降。

---

### P1-14: 信号读取失败/空表导致全流程中断

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/signal_processor.py` |
| **行号** | 143-148 |
| **类型** | 健壮性 |

`read_report` 中存在 `failed/empty` 即直接抛错，单个股票失败即可中断全流程。建议增加容错阈值或降级为 warning。

---

### P1-15: loky 子进程环境变量传播不确定

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/engine_batch.py` |
| **行号** | 120-123 |
| **类型** | 一致性 |

`T1_LOG_AGG` 与 `OFFSET_CLAMP_LOG` 在创建 joblib 任务前设置。若 loky 复用已有 worker，环境变量可能不生效，导致统计与日志行为不一致。

---

### P1-16: fast_pipeline + 不算指标时裁剪价格序列

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/engine_one_stock.py` |
| **行号** | 174-179 |
| **类型** | 一致性 |

当 `fast_pipeline=True` 且 `compute_metrics=False` 时，`price_src` 裁剪到首次买入之后。若同时 `write_outputs=True`，用于生成交易记录的 `df_price` 可能不完整。

---

### P1-17: `sum_net_value` 命名误导（实际为均值）

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/net_value_merge.py` |
| **行号** | 405 |
| **类型** | 语义 |

`sum_net_value` 实际是对多个组合净值取均值，命名易误导下游使用。

---

### P1-18: 滑点重复扣减导致成本高估

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/broker.py`, `backtest/net_value_positions.py` |
| **类型** | 计算偏差 |

执行价已应用滑点后，现金扣减仍叠加 `slippage_cost`，导致滑点被重复扣减。

**修复**: 成本只保留佣金/印花税；滑点通过执行价体现，并单独记录 `slippage_cost` 供统计使用。

---

## 三、性能问题 (P2)

### P2-1: `signal_precheck.py` 逐行 Python 循环

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/signal_precheck.py` |
| **行号** | 105-151 |
| **影响** | 信号量大时（数万条买入信号）成为显著瓶颈 |

对每只股票的每个买入信号，逐行构建 dict 并调用 `is_tradable()` 函数。

**修复**: 已向量化 `is_tradable` 检查。预计算 next bar 的 numpy 数组，用布尔掩码批量判断涨停、停牌、缺数据等条件，避免逐行 dict 构建与函数调用。

---

### P2-2: `backtest_results` 内 DataFrame 被复制排序 3 次

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/engine_metrics.py` |
| **行号** | 44, 233, 318 |
| **影响** | 内存和 CPU 浪费 |

`backtest_results` 调用 `build_trades_from_signals` 和 `build_daily_equity_curve`，三个函数各自在开头执行 `df.copy()` + `sort_index()`。实际上输入 DataFrame 只需要在最外层预处理一次。

**建议**: 在 `backtest_results` 中预处理 df，将排序后的副本传入子函数，子函数跳过重复的 copy/sort。

---

### P2-3: `dates = df.index.to_list()` 比 `to_numpy()` 慢

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/engine_metrics.py` |
| **行号** | 71 |
| **影响** | 小幅性能损失 |

`to_list()` 创建 Python list 对象，比 numpy 数组慢。在后续循环中通过索引访问 `dates[entry_idx]`，numpy 数组访问更快。

---

### P2-4: `trading_allocator.py` 嵌套循环复杂度

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/trading_allocator.py` |
| **行号** | 326-449 |
| **影响** | O(交易日 x 槽位 x 候选)，Python 循环是瓶颈 |

主循环为三层嵌套：外层遍历交易日，中层遍历持仓槽位，内层搜索候选信号。虽然已做了 numpy searchsorted 优化，但 Python 层面的循环仍是瓶颈。

**修复**: 采用“可用槽位调度”，仅对 `last_date == 当前交易日` 的槽位执行分配逻辑，避免按日遍历全部槽位。

---

### P2-5: 状态机统计重复扫描

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/state_machine.py` |
| **行号** | 51-95, 257-263 |
| **影响** | 状态机执行后再扫描一遍信号，浪费 CPU |

JIT 路径执行完状态机后，又调用 `_count_t1_shifts()` 重新扫描 buy_raw/sell_raw 做统计。

**建议**: 在状态机执行时直接收集统计，而非事后扫描。

---

### P2-6: `net_value_positions.py` 中间 Series 对象冗余

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/net_value_positions.py` |
| **行号** | 242-262 |
| **影响** | 小幅内存和 CPU 浪费 |

```python
open_s = pd.to_numeric(df["open"], errors="coerce").fillna(0.0)  # Series
open_arr = open_s.to_numpy(dtype="float64", copy=False)           # ndarray
```

先转为 Series 再转为 ndarray，中间 Series 对象是多余的。可以直接链式调用。

---

### P2-7: TopN 候补填充逐日过滤

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/signal_processor.py` |
| **行号** | 379-402 |
| **影响** | O(N x D) 复杂度 |

`df_top10_per_day.loc[... == d]` 在每个交易日重复过滤，建议预先 groupby 或构建日期索引。

---

### P2-8: loky 进程间 DataFrame 序列化开销

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/engine_batch.py` |
| **行号** | 152-171 |
| **影响** | 并行时序列化/反序列化成本 |

loky 进程返回的 DataFrame 需要跨进程序列化，是当前架构下的性能代价。

**修复**: 默认仍使用 `loky` 以保持 CPU 并行；如需避免进程间序列化成本，可显式设置 `JOBLIB_BACKEND=threading`。

---

### P2-9: `dedup_by_trade_date` 在每股预检中可能冗余

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/signal_precheck.py` |
| **行号** | 67-73 |
| **影响** | 小幅性能损失 |

若上游 `PriceDataCache` 已保证去重，此处重复去重可省略。

**澄清**: `normalize_price_frame` 仅排序不去重，当前仍需保留 `dedup_by_trade_date` 以防重复行情导致的索引偏移。

---

## 四、设计改进建议 (P3)

### P3-1: 四套净值计算逻辑应统一

以下四个函数各自独立实现持仓/收益计算，逻辑存在微妙差异：

| 函数 | 文件 | 卖出语义 | 成本处理 | 持仓模式 |
|------|------|----------|----------|----------|
| `add_position_and_returns` | net_value_positions.py:44 | next_open | 外部 | 比例 |
| `add_position_and_returns_close` | net_value_positions.py:690 | signal_close | 外部 | 比例 |
| `add_position_and_returns_close_jit` | net_value_positions.py:585 | signal_close | 无 | 比例 |
| `add_position_and_returns_cash` | net_value_positions.py:208 | 可配置 | 内置 | 现金+股数 |

维护成本高，修改时容易遗漏某一版本。

**建议**: 抽取共享的核心逻辑（持仓状态转换、日收益计算）到 `core/returns_calculator.py`（已部分存在），各版本基于核心逻辑扩展。

**进展**: `add_position_and_returns` 已复用 `core.returns_calculator.compute_positions_and_returns`，与 `add_position_and_returns_close` 的 Python 版本共享核心逻辑；四个版本的 `entry/exit` 构建逻辑已统一；next_open 版本补齐 `buy_price/sell_price/trade_return` 输出以对齐字段；`trade_return` 计算抽取为公共逻辑，现金版在完全平仓日记录；JIT 路径补齐 direction 规范化，字段一致性对齐；现金版拆分为“执行层+会计层”，并可在启用成本时基于无成本执行得到 pre/post 净值；新增 close_jit 与 Python 输出一致性测试（numba 可用时执行）。

---

### P3-2: `MemoryStore` "上帝对象"

`MemoryStore` 被传递给几乎所有函数，承载所有中间数据（信号、行情、净值、报告等）。导致：

1. 函数签名复杂，难以理解某个函数需要/修改了 store 的哪些属性
2. 难以对单个模块进行独立测试
3. 存在隐式依赖（函数 A 写入 store.x，函数 B 读取 store.x，但无编译期检查）

**建议**: 拆分为功能明确的子存储（如 `SignalStore`, `PriceStore`, `NetValueStore`），通过类型系统约束访问。

**进展**: 新增 `SignalStore`/`PriceStore`/`PortfolioStore` 分组，并在 `MemoryStore` 中提供兼容属性；核心读写路径已迁移到 `store.signals/prices/portfolio` 访问，现有调用不受影响。

---

### P3-3: 错误处理不一致

| 来源 | 异常类型 | 场景 |
|------|----------|------|
| `engine_metrics.py` | `KeyError` | 缺少必要列 |
| `trading_allocator.py` | `ValueError` | 输入为空 |
| `signal_processor.py` | `RuntimeError` | 信号合并失败 |
| `engine_single_stock.py` | `DataValidationError` | 数据验证失败 |
| `engine_one_stock.py` | `StrategyError` | 策略执行失败 |
| `engine_one_stock.py` | `ConfigurationError` | 配置错误 |

自定义异常与内置异常混用，调用者难以确定哪些异常可恢复、哪些是致命的。

**建议**: 建立统一的异常层次结构：

```
BacktestError (base)
  +-- ConfigurationError
  +-- DataError
  |     +-- PriceDataError
  |     +-- DataValidationError
  +-- StrategyError
  +-- ExecutionError
```

**进展**: `signal_processor`、`trading_allocator`、`engine_metrics`、`net_value_merge`、`broker_runner`、`signal_helpers`、`signal_inputs`、`signal_segments`、`risk_control`、`portfolio_allocator`、`engine_single_stock`、`state_machine`、`core.invariants`、`core.schema`、`core.signal_schema`、`core.validators`、`core.strategy_spec`、`core.global_store`、`data.trade_calendar`、`data.universe_utils`、`data.mysql_support`、`data.local_source`、`core.models` 的输入校验统一为 `DataValidationError`/`SignalExtractionError`；数据源异常统一为 `DataSourceError`；`trading_segment` 失败路径统一为 `TradeSegmentError`，补齐 `broker_plan` 与 `net_value_positions` 相关异常类型一致性。

---

### P3-4: 策略接口文档与代码不一致

| 位置 | 描述 |
|------|------|
| `strategies/base.py:25-36` | 注释说输出 `buy_signal_raw` / `sell_signal_raw` |
| `CLAUDE.md:Strategy Interface` | 说输出 `direction` 列（buy/sell/"") |
| `engine_single_stock.py:361` | 实际要求 `buy_signal_raw` / `sell_signal_raw` |

**建议**: 统一文档和代码的接口描述，明确策略的输入/输出契约。

---

### P3-5: 择时缓存未在参数变化时自动失效

| 属性 | 值 |
|------|-----|
| **文件** | `strategies/strategy_utils.py` |
| **行号** | 18-23 |
| **类型** | 缓存失效问题 |

`_INDEX_TIMING_CACHE` 是模块级字典，仅通过 `clear_timing_cache()` 手动清除。如果在同一进程中用不同日期范围运行多次回测，可能使用到过期的择时数据。

---

### P3-6: MySQL 登录失败时凭据信息打印到 stdout

| 属性 | 值 |
|------|-----|
| **文件** | `data/mysql_support.py` |
| **行号** | 145-146 |
| **类型** | 安全 |

```python
print(f"[WARN] MySQL 登录失败(user={cfg.mysql.user}), 已回退到 config.ini 凭据 user={fallback_cfg.user}")
```

用户名信息泄露到 stdout。应使用 logging 模块，并在生产环境中控制日志级别。

---

### P3-7: 多板块择时逻辑嵌套过深

| 属性 | 值 |
|------|-----|
| **文件** | `backtest/signal_processor.py` |
| **行号** | 208-287 |
| **类型** | 可维护性 |

多板块择时在 `use_board_timing`/`require_board_member`/`reuse_precomputed_board_time` 三重条件下嵌套过深，建议拆分为独立函数提升可读性和可测试性。

**修复**: 已将板块择时与成分过滤抽取为 `_apply_board_filters`，主流程保持清晰，行为不变。

---

## 五、测试覆盖率缺口

### 完全无测试的核心模块

| 模块 | 文件 | 重要性 | 说明 |
|------|------|--------|------|
| 主入口 | `main.py`, `app/application.py` | **高** | 异常处理、配置验证 |

### 已补基础测试（仍缺边界）

| 模块 | 新增测试 | 说明 |
|------|----------|------|
| 滚动持仓分配 | `tests/test_trading_allocator_basic.py` | 基础路径与空槽位分配 |
| 净值合并 | `tests/test_net_value_merge.py` | 重复日期对齐与合并输出 |
| 净值计算（close_jit） | `tests/test_net_value_positions_close_jit.py` | close_jit 与 Python 输出一致性 |
| 行情读取回退 | `tests/test_read_ohlcv_fallback.py` | stock_name/volume 缺失时自动回退 |
| 指数行情回退 | `tests/test_read_thsindex_fallback.py` | ths index 缺失 volume 时自动回退 |
| TopN 信号提取 | `tests/test_signal_processor_topn.py` | 排序/去重/候补 |
| 交易计划构建 | `tests/test_broker_plan.py` | entry/exit 日期与价格类型 |
| broker 同日卖后买 | `tests/test_broker_same_day_rebuy.py` | next_open 同日卖后买预算 |
| broker 滑点扣减 | `tests/test_broker_slippage_cost.py` | 滑点不重复扣减 |
| 信号预检 | `tests/test_signal_precheck.py` | 停牌/无量过滤 |
| 无信号场景 | `tests/test_no_signals.py` | fast_pipeline 空信号报错 |
| 配置验证 | `tests/test_config_validation.py` | 日期范围/成本/引擎等校验 |

### 现有测试的不足

| 问题 | 说明 |
|------|------|
| 不使用 pytest | 所有测试用 `if __name__ == "__main__"` 手写 runner，无法自动发现、无覆盖率报告 |
| 无集成测试 | `test_end_to_end_consistency.py` 需要数据库连接，无法在 CI 中运行 |
| 无边界条件测试 | 缺少：无信号、空 TopN、配置冲突、日期异常等场景 |
| 无并发安全测试 | 全局状态在多进程 Joblib 中的行为未验证 |
| JIT 边界测试不足 | `add_position_and_returns_close_jit` 仅补基础一致性，缺少异常/性能边界 |

### 建议新增的测试文件

```
tests/
  test_main_entry.py             # main() 异常处理和退出码
```

---

## 六、修复优先级总览

### P0 -- 立即修复（影响计算正确性或系统稳定性）

| 编号 | 问题 | 文件 | 行号 |
|------|------|------|------|
| P0-1 | 百分比格式化嵌入返回值 | engine_metrics.py | 440-443 |
| P0-2 | 买卖同天 allow_intraday=False 丢卖出 | net_value_positions.py | 301-308 |
| P0-3 | final_exit 不区分 sell_timing | engine_metrics.py | 174-188 |
| P0-4 | 成本汇总 attrs 丢失 | net_value_merge.py | 220-238 |
| P0-5 | position_value 合并计算语义不明 | net_value_merge.py | 415 |
| P0-6 | T+1 shift 失败交易丢弃 | state_machine.py | 147-158 |
| P0-7 | 预检循环无异常处理 | signal_precheck.py | 57-155 |
| P0-8 | 止损交易未反映到净值曲线 | engine_metrics.py | 440-451 |
| P0-9 | broker 同日卖后买预算偏保守 | broker_runner.py | 265-405 |

### P1 -- 近期修复（影响计算精度、一致性或安全性）

| 编号 | 问题 | 文件 | 行号 |
|------|------|------|------|
| P1-1 | 基准收益率混用开盘/收盘价 | engine_metrics.py | 356-358 |
| P1-2 | ST 名称不跟踪变化 | signal_precheck.py | 77-78 |
| P1-3 | next_open 索引约定不一致 | engine_metrics.py / net_value_positions.py | 153 / 439 |
| P1-4 | exec_flags 推断逻辑不一致 | net_value_positions.py | 200-205 |
| P1-5 | 日收益率重复计算 | engine_metrics.py | 392 |
| P1-6 | 全局可变状态影响并行 | 多处 | -- |
| P1-7 | 状态机重复运行 | engine_metrics.py | 100/265 |
| P1-8 | ffill+fillna(1.0) 语义争议 | net_value_merge.py | 402-405 |
| P1-9 | SQL f-string 拼接 | market_data.py | 124-127 |
| P1-10 | 策略加载无沙箱 | module_resolver.py | 40-44 |
| P1-11 | JIT/Python 统计不同步 | state_machine.py | 250-263 |
| P1-12 | 元数据写入竞态 | application.py | 56/244/278 |
| P1-13 | PrintHook 吞掉带 TAG 日志 | console.py | 108-109 |
| P1-14 | 信号读取失败/空表导致中断 | signal_processor.py | 143-148 |
| P1-15 | loky 子进程环境变量传播不确定 | engine_batch.py | 120-123 |
| P1-16 | fast_pipeline 裁剪价格序列 | engine_one_stock.py | 174-179 |
| P1-17 | sum_net_value 命名误导 | net_value_merge.py | 405 |
| P1-18 | 滑点重复扣减 | broker.py / net_value_positions.py | 121/186 |

### P2 -- 性能优化

| 编号 | 问题 | 文件 | 行号 |
|------|------|------|------|
| P2-1 | 预检逐行循环（已优化） | signal_precheck.py | 105-151 |
| P2-2 | DataFrame 重复 copy+sort | engine_metrics.py | 44/233/318 |
| P2-3 | to_list() 替代 to_numpy() | engine_metrics.py | 71 |
| P2-4 | 分配器嵌套循环（已优化） | trading_allocator.py | 326-449 |
| P2-5 | 统计重复扫描 | state_machine.py | 51-95 |
| P2-6 | 中间 Series 冗余 | net_value_positions.py | 242-262 |
| P2-7 | TopN 候补逐日过滤 | signal_processor.py | 379-402 |
| P2-8 | loky 进程间序列化开销（已优化） | engine_batch.py | 152-171 |
| P2-9 | 预检去重可能冗余（已澄清） | signal_precheck.py | 67-73 |

### P3 -- 设计改进

| 编号 | 问题 |
|------|------|
| P3-1 | 四套净值计算逻辑统一（已部分优化） |
| P3-2 | MemoryStore 拆分（已部分优化） |
| P3-3 | 异常层次结构统一（已部分优化） |
| P3-4 | 策略接口文档统一 |
| P3-5 | 择时缓存自动失效 |
| P3-6 | 凭据信息不打印到 stdout |
| P3-7 | 多板块择时逻辑拆分（已优化） |

---

## 附录A：逐函数审查摘要（主路径视角）

> 说明：本附录以调用路径为视角的逐函数摘要。若与 P0/P1 的结论存在语义冲突，以 P0/P1 章节为准。

1. `main.py -> app/application.py`：入口简洁，异常处理放在 try/finally（无问题）。
2. `app/console.py`：`[TAG]` 日志被收集不直接输出（对应 P1-13）。
3. `backtest/engine_batch.py`：loky 环境变量传播不确定（P1-15），进程间序列化开销（P2-8）。
4. `backtest/engine_one_stock.py`：fast_pipeline 且不算指标时裁剪 `price_src`，在 write_outputs 下可能导致交易记录不完整（P1-16）。
5. `backtest/engine_single_stock.py`：策略输出契约与文档不一致（P3-4）。
6. `backtest/state_machine.py`：统计口径与 JIT 行为不同步（P1-11），shift 失败丢卖出为 P0（P0-6）。
7. `backtest/engine_metrics.py`：final_exit 语义在 `next_open` 下存在一致性争议（P0-3）；日收益率重算与 Sharpe 口径差异（P1-5）。
8. `backtest/signal_processor.py`：读取失败即中断（P1-14）；TopN 候补逐日过滤（P2-7）；多板块择时逻辑复杂（P3-7）。
9. `backtest/signal_precheck.py`：逐股循环无 try/except（P0-7）；ST 名称不跟踪变化（P1-2）；去重可能冗余（P2-9）。
10. `backtest/trading_allocator.py`：`seg_end == idx` 边界建议补测（测试缺口）。
11. `backtest/net_value_positions.py`：allow_intraday=False 丢卖出（P0-2）；中间 Series 冗余（P2-6）。
12. `backtest/net_value_merge.py`：position_value 语义不清（P0-5）；sum_net_value 命名误导（P1-17）；ffill+fillna 语义争议（P1-8）。
13. `backtest/broker_plan.py`：可用集合字面量简化（微小风格项）。

---

## 附录B：审查文件清单

| 文件 | 行数 | 审查深度 |
|------|------|----------|
| `backtest/engine.py` | 42 | 完整 |
| `backtest/engine_one_stock.py` | 270 | 完整 |
| `backtest/engine_single_stock.py` | 424 | 完整 |
| `backtest/engine_metrics.py` | 446 | 完整 |
| `backtest/signal_processor.py` | 451 | 完整 |
| `backtest/signal_precheck.py` | 173 | 完整 |
| `backtest/broker_plan.py` | 172 | 完整 |
| `backtest/trading_allocator.py` | 484 | 完整 |
| `backtest/trading_processor.py` | 14 | 完整 |
| `backtest/state_machine.py` | 277 | 完整 |
| `backtest/net_value_processor.py` | 25 | 完整 |
| `backtest/net_value_merge.py` | 434 | 完整 |
| `backtest/net_value_positions.py` | 765 | 完整 |
| `backtest/portfolio.py` | 9 | 完整 |
| `backtest/portfolio_runner.py` | 280 | 完整 |
| `core/strategy_spec.py` | 437 | 完整 |
| `core/returns_calculator.py` | 127 | 完整 |
| `strategies/base.py` | 40 | 完整 |
| `main.py` | 16 | 完整 |
| `tests/*.py` (33 files) | ~1500 | 覆盖率评估 |

---

## 七、按层深度审查（2026-03-06 追加）

> 本章基于对全部 112 个 `.py` 源文件的逐层深度阅读，补充前六章未涉及的架构级发现。
> 已在前六章中记录的问题不再重复，仅标注交叉引用。

### 7.0 全局统计

| 模块 | 文件数 | 类 | 函数 | 代码行（估） | 测试直接覆盖 |
|---|---:|---:|---:|---:|---|
| app/ | 4 | 4 | ~15 | ~450 | 0/4 |
| config/ | 5 | 13 | 21 | ~500 | 2/5 |
| core/ | 26 | 27 | 165 | ~3000 | 11/26 |
| data/ | 7 | 1 | 31 | ~800 | 2/7 |
| strategies/ | 6 | 2 | 27 | ~600 | 2/6 |
| backtest/ | 34 | 10 | 151 | ~5000 | 17/34 |
| indicators/ | 2 | 0 | 16 | ~190 | 0/2 |
| tests/ | 28 | — | — | ~2700 | — |
| **合计** | **112** | **57** | **426** | **~13000** | **34/80** |

### 7.1 跨层架构问题

#### A1. 模块依赖图存在循环

实际依赖关系（通过 AST 静态分析）：

```
config  (零依赖)
  ^
  |
core  --> config, strategies (!)
  ^
  |
data  --> config, core
  ^
  |
strategies --> config, core, data, backtest (!)
  ^
  |
backtest --> config, core, data, strategies
```

理想单向流 `config -> core -> data -> strategies -> backtest` 被两条反向引用打破：

| 反向路径 | 位置 | 方式 |
|---|---|---|
| core -> strategies | `core/global_store.py:237` -> `strategies.strategy_utils.clear_timing_cache` | lazy import |
| strategies -> backtest | `strategies/strategy_utils.py:28,34` -> `backtest.state_machine.reset_t1_stats / get_t1_stats` | lazy import |

**影响**: 虽然 lazy import 避免了运行时 ImportError，但模块边界语义模糊，重构和测试隔离困难。

**建议**:
1. `clear_timing_cache` 注册到 core 层 reset registry，移除 core -> strategies 引用
2. `reset_t1_stats`/`get_t1_stats` 兼容包装从 strategy_utils 移除，调用方直接引用 backtest.state_machine

---

#### A2. 全局缓存碎片化（扩展 P1-6）

> 与 P1-6 重叠，此处补充完整清单和改进方案。

至少 7 个独立全局缓存需手动管理，由 `app/application.py:96-137` 用 7 个 try/except 块逐个重置：

| 缓存 | 模块 | 重置函数 |
|---|---|---|
| `_USE_JIT_CACHED` | backtest/state_machine.py:226 | `reset_state_machine_cache()` |
| `_STATS` (threading.local) | backtest/state_machine.py:22 | `reset_t1_stats()` |
| `_STRATEGY_READY` / `_STRATEGY_TOKEN` | backtest/engine_single_stock.py | `reset_strategy_ready()` |
| board time cache | backtest/signal_helpers.py | `clear_board_time_cache()` |
| `_NET_VALUE_JIT_WARNED` | backtest/net_value_positions.py | `reset_net_value_jit_warning()` |
| `_strategy_module_cache` | core/strategy_spec.py:319 | `clear_strategy_module_cache()` |
| `_INDEX_TIMING_CACHE` | strategies/strategy_utils.py:18 | `clear_timing_cache()` |

**风险**: 新增缓存时忘记注册 -> 跨 run 污染；try/except 吞掉所有异常包括 SyntaxError，失败无日志。

**建议**: 实现 `Resettable` 注册机制：

```python
# core/cache_registry.py
_RESETTERS: list[Callable] = []

def register_resetter(fn: Callable) -> None:
    _RESETTERS.append(fn)

def reset_all() -> None:
    for fn in _RESETTERS:
        fn()
```

各模块在定义缓存时注册，`BacktestApplication` 调用 `reset_all()` 即可。

---

#### A3. 测试覆盖率详细缺口（扩展第五章）

**80 个源文件中 48 个无任何测试直接覆盖**：

<details>
<summary>完整未测试文件清单（点击展开）</summary>

**config/**:
- `config/models.py`, `config/parsing.py`, `config/sections.py`

**core/** (15 个):
- `core/data_utils.py`, `core/execution_context.py`, `core/invariants.py`
- `core/logging_utils.py`, `core/models.py`, `core/normalizers.py`
- `core/output_utils.py`, `core/pipeline_io.py`, `core/price_cache.py`
- `core/returns_calculator.py`, `core/run_logger.py`, `core/run_metadata.py`
- `core/signal_schema.py`, `core/tag_logger.py`, `core/timing.py`
- `core/validation.py`, `core/validators.py`

**data/** (5 个):
- `data/local_source.py`, `data/market_data.py`, `data/mysql_support.py`
- `data/trade_calendar.py`, `data/universe_utils.py`

**backtest/** (17 个):
- `backtest/broker.py`, `backtest/broker_market.py`, `backtest/broker_runner.py`
- `backtest/costs.py`, `backtest/engine.py`, `backtest/engine_batch.py`
- `backtest/engine_one_stock.py`, `backtest/engine_single_stock.py`
- `backtest/metrics.py`, `backtest/net_value_plot.py`, `backtest/order.py`
- `backtest/portfolio.py`, `backtest/portfolio_allocator.py`, `backtest/portfolio_runner.py`
- `backtest/signal_candidates.py`, `backtest/signal_helpers.py`
- `backtest/signal_inputs.py`, `backtest/signal_segments.py`
- `backtest/strategy_loader.py`, `backtest/trading_segment.py`

**strategies/** (4 个):
- `strategies/adapters.py`, `strategies/module_resolver.py`
- `strategies/strategy_loader.py`, `strategies/strategy_utils.py`

</details>

**测试模式不统一**: 28 个测试文件中，部分用 pytest 风格（`test_security_hardening.py`），部分用自定义 `main()` + `SystemExit`，部分用手动 pass/fail 框架。无统一 `pytest.ini` 或 test runner 配置。

---

### 7.2 Layer 0: 入口层 (main.py + app/)

#### A4. builtins.print 猴子补丁

| 属性 | 值 |
|---|---|
| **文件** | `app/console.py:93-117` |
| **类型** | 健壮性 |

`PrintHook.install()` 替换全局 `builtins.print`。在 joblib threading backend 或异常中断（restore 未执行）时，全局 print 永久被劫持。

**建议**: 改用 logging 模块或 contextvar，避免修改全局内建函数。

---

#### A5. PLOTLY_RENDERER 硬编码

| 属性 | 值 |
|---|---|
| **文件** | `app/application.py:32` |
| **类型** | 兼容性 |

```python
os.environ.setdefault("PLOTLY_RENDERER", "browser")
```

在 headless 环境（CI、远程服务器）会导致 plotly 尝试打开浏览器。应根据 `cfg.run.plot_net_value` 条件设置，或移至 config。

---

### 7.3 Layer 1: 配置层 (config/)

#### A6. load_config() 缺少异常包装

| 属性 | 值 |
|---|---|
| **文件** | `config/app_config.py:63-94` |
| **类型** | 用户体验 |

若用户设置无效环境变量（如 `EXEC_BUY_TIMING=invalid`），会抛出原始 `ValueError` 而非友好的 `ConfigurationError`，调用栈指向解析深处。

**建议**: 在 `load_config()` 外层 wrap:
```python
try:
    ...
except ValueError as e:
    raise ConfigurationError(f"配置解析失败: {e}") from e
```

---

#### A7. 布尔解析默认值不可达（代码清晰度）

| 属性 | 值 |
|---|---|
| **文件** | `config/sections.py` ~30 处 |
| **类型** | 代码清晰度 |

```python
exclude_bj = parse_bool(pick_env("EXCLUDE_BJ", parser.get(..., fallback="1")), True)
```

`pick_env()` 总返回非 None 字符串，`parse_bool` 的第二参数 `True` 永远不可达。约 30 处重复此模式。功能正确但对阅读者造成困惑。

---

#### A8. _CONFIG_CACHE 无线程锁

| 属性 | 值 |
|---|---|
| **文件** | `config/app_config.py:43-101` |
| **类型** | 线程安全 |

`_CONFIG_CACHE` 是模块级全局变量，`get_config(reload=True)` 无锁保护。在 joblib loky（进程隔离）下安全，但若切换到 threading backend 存在竞态。Config 是 frozen dataclass 所以最终状态一致，但可能导致 `load_config()` 被重复调用。

---

### 7.4 Layer 2: 核心层 (core/)

#### A9. 26 文件过度拆分，职责重叠

core/ 是文件数最多的模块（26 个），存在以下重叠：

| 重叠组 | 文件 | 问题 |
|---|---|---|
| 信号 schema | `schema.py` + `signal_schema.py` | 两者都处理信号列定义和规范化；`SignalSchema` dataclass 从未被实例化 |
| 验证 | `validation.py` + `validators.py` + `invariants.py` | 三套验证机制：Pydantic 行级、direction 规范化、DataFrame 断言 |
| 日志 | `logging_utils.py` + `run_logger.py` + `tag_logger.py` | 三套日志相关文件 |
| 工具 | `data_utils.py` + `normalizers.py` + `pipeline_io.py` + `output_utils.py` | 功能相近的工具模块 |

**建议**:
- 合并 `signal_schema.py` 到 `schema.py`（或删除未使用的 `SignalSchema`）
- 重命名 `validators.py` -> `direction_utils.py` 以区分 `validation.py`（Pydantic）和 `invariants.py`（DataFrame 断言）

---

#### A10. execution_policy 白名单不一致

| 属性 | 值 |
|---|---|
| **文件** | `core/execution_policy.py:26,54` |
| **类型** | 逻辑不一致 |

`_normalize_timing()` 接受 4 种值：`next_open`, `signal_close`, `next_close`, `signal_open`。
但 `get_execution_policy()` 硬编码仅允许 `buy_timing=next_open` 和 `sell_timing in {signal_close, next_open}`。

解析器接受但构建器拒绝的值（如 `signal_open`）会导致不一致的错误信息。建议统一白名单。

---

#### A11. RiskControlConfig 阈值符号不一致

| 属性 | 值 |
|---|---|
| **文件** | `core/constants.py:104-106` vs `core/models.py:310-317` |
| **类型** | 语义混淆 |

- `constants.py`: 负值 (`DEFAULT_WARN_DD = -0.05`, `DEFAULT_DANGER_DD = -0.08`, `DEFAULT_LOCK_DD = -0.12`)
- `models.py RiskControlConfig`: 正值 (`warn_drawdown: float = 0.1, ge=0, le=1`)

同一概念两种符号约定。`constants.py` 中回撤用负数（"回撤 5% = -0.05"），`models.py` 中用正数（"回撤 10% = 0.1"），且数值不对应。

---

#### A12. market_rules.py if 链可能覆盖判定

| 属性 | 值 |
|---|---|
| **文件** | `core/market_rules.py:72-80` |
| **类型** | 逻辑风险 |

```python
if is_kc or is_cy:
    up = LIMIT_UP_PCT_CYTECH
if is_bj:
    up = LIMIT_UP_PCT_BEIJING
if is_st and not (is_kc or is_cy or is_bj):
    ...
```

使用 `if` 而非 `elif`，若某股票同时满足多个条件（理论上不应发生但防御性编程应考虑），后续条件会覆盖前面的判定。建议改为 `elif` 链。

---

#### A13. normalize_direction_series NaN 转换风险

| 属性 | 值 |
|---|---|
| **文件** | `core/validators.py:47` |
| **类型** | 潜在 Bug |

```python
return series.fillna("").astype(str).str.strip().str.lower()
```

对 categorical dtype 的 Series，`fillna("").astype(str)` 可能将 NaN 转为字符串 `"nan"` 而非空字符串。

---

### 7.5 Layer 3: 数据层 (data/)

#### A14. __all__ 导出私有函数

| 属性 | 值 |
|---|---|
| **文件** | `data/data_loader.py:41-45` |
| **类型** | API 设计 |

```python
__all__ = [
    "_get_mysql_engine",
    "_is_access_denied",
    "_load_mysql_cfg_from_files",
    "_quote_sql_identifier",
]
```

以 `_` 开头的函数出现在 `__all__` 中，违反 Python "下划线 = 内部" 约定。这些函数被 `market_data.py` 直接引用，应重新评估是否真正需要导出。

---

#### A15. MySQL 连接管理问题

| 属性 | 值 |
|---|---|
| **文件** | `data/mysql_support.py:111-157`, `data/market_data.py:365-385` |
| **类型** | 资源管理 |

三个子问题：

1. **连接池瓶颈**: `pool_size=1, max_overflow=0` 在 joblib 并行下仅有一个连接（每 worker 进程各一个，但同一进程内串行）
2. **连接泄漏风险**: `read_thsindex_member_from_mysql` 在 context manager 外执行 `pd.read_sql()`
3. **未验证引擎缓存**: 主凭证失败后尝试回退，但未验证的主引擎已进入 `_MYSQL_ENGINE_CACHE`

---

#### A16. TableNotFoundError 游离于异常体系外

| 属性 | 值 |
|---|---|
| **文件** | `data/mysql_support.py:15` |
| **类型** | 异常层次 |

```python
class TableNotFoundError(Exception):
```

继承自 `Exception` 而非 `BacktestError`，不在 `core/exceptions.py` 的异常层次中。调用方难以用统一的 `except BacktestError` 捕获。

---

#### A17. LRU 缓存容量过小

| 属性 | 值 |
|---|---|
| **文件** | `data/trade_calendar.py:98` |
| **类型** | 性能 |

```python
@lru_cache(maxsize=32)
def _cached_trade_days(cal_start, cal_end, exchange):
```

`maxsize=32` 在大规模并行回测中可能不足，导致频繁的 Tushare API 调用。建议增加到 128+。

---

#### A18. 日期解析函数重复实现

| 属性 | 值 |
|---|---|
| **文件** | `data/trade_calendar.py:35-50` vs `data/universe_utils.py:73-85` |
| **类型** | DRY 违反 |

`_parse_date_yyyymmdd_or_iso()` 在两个文件中各有一份实现。逻辑相同但独立维护，修复一处时可能遗漏另一处。

---

### 7.6 Layer 4: 策略层 (strategies/)

#### A19. validate_strategy() 为死代码

| 属性 | 值 |
|---|---|
| **文件** | `strategies/strategy_loader.py:46-73` |
| **类型** | 死代码 / 验证缺口 |
| **严重性** | 高 |

`validate_strategy()` 实现了详细的 STRATEGY_META 验证（sort_spec 格式、portfolio_num_j/i 正整数、top_n 一致性），但**从未被任何代码调用**。策略 meta 错误只在运行时暴露。

**建议**: 在 `load_strategy()` 返回前调用 `validate_strategy()`，或彻底删除此函数。

---

#### A20. STRATEGY_META 声明与使用不匹配

| 属性 | 值 |
|---|---|
| **文件** | `strategies/base.py:13-14` |
| **类型** | 接口设计 |

```python
@property
@abstractmethod
def STRATEGY_META(self) -> Dict[str, Any]:
```

声明为 `@property @abstractmethod`，但所有实际策略都用 class attribute 赋值（非 property）。这依靠 Python 的宽容机制工作（class attribute 满足 abstract property 检查），但语义上不正确。

---

#### A21. 择时缓存无自动失效（扩展 P3-5）

| 属性 | 值 |
|---|---|
| **文件** | `strategies/strategy_utils.py:18` |
| **类型** | 缓存安全 |

`_INDEX_TIMING_CACHE` 是模块级字典，仅通过 `clear_timing_cache()` 手动清除。如果在同一进程中用不同日期范围运行多次回测，缓存不会自动失效。当前 cache key 已包含日期范围，但若配置变更（如切换指数代码）仍可能返回过期数据。

---

### 7.7 Layer 5: 回测层 (backtest/)

#### A22. 34 文件过度拆分与命名混淆

backtest/ 是最大模块（34 文件），存在以下问题：

| 问题 | 文件 | 说明 |
|---|---|---|
| **同义命名** | `engine_one_stock.py` vs `engine_single_stock.py` | 前者是公共 API（277 行），后者是内部 helper（430 行），名称无法区分 |
| **signal 6 文件** | `signal_processor/precheck/candidates/helpers/inputs/segments` | 平均 ~120 行/文件 |
| **net_value 4 文件** | `net_value_processor/merge/positions/plot` | 可合并为 2 个 |
| **broker 5 文件** | `broker/broker_engine/broker_runner/broker_market/broker_plan` | 部分未完整集成 |

**建议**: 合并同义文件（如 `engine_one_stock.py` + `engine_single_stock.py`），或至少重命名为 `engine_api.py` + `engine_helpers.py`。

---

#### A23. eval_mask 与状态机顺序导致回溯偏差

| 属性 | 值 |
|---|---|
| **文件** | `backtest/engine_single_stock.py:363-389` |
| **类型** | 计算正确性 |
| **严重性** | 高 |

```python
# 状态机在全量数据上运行（含 warmup）
buy_trade, sell_trade = apply_trade_state_machine(buy_raw, sell_raw, ...)
# 之后才截断
if eval_mask is not None:
    df = df.loc[eval_mask].copy()
```

warmup 期间的信号会影响 eval 期间的状态判定。例如 warmup 最后一天的 sell 信号可能阻止 eval 第一天的 buy 进入交易状态。

**建议**: 状态机仅应用于 eval 窗口内信号，warmup 期间仅用于指标计算。

---

#### A24. 状态机双重应用（扩展 P1-7）

| 属性 | 值 |
|---|---|
| **文件** | `backtest/engine_single_stock.py:390-411` + `backtest/engine_metrics.py:113-120` |
| **类型** | 冗余/一致性 |

状态机在信号生成阶段和指标计算阶段各执行一次。第二次是冗余的（输入已满足状态机约束），且会产生重复的 T+1 统计副作用。

---

#### A25. execution_policy 传播不一致

| 属性 | 值 |
|---|---|
| **文件** | `backtest/trading_allocator.py:44`, `backtest/net_value_positions.py:544` |
| **类型** | 参数传播 |

`execution_policy` 在 `engine_batch.py` 中显式传入，但 `trading_allocator.py` 和 `net_value_positions.py` 允许 `None` 并回退到全局 `get_execution_policy()`。用户传入的自定义 policy 可能在某些阶段被默认值替换。

**建议**: 在关键下游函数中将 `execution_policy` 设为必传参数（non-optional）。

---

#### A26. JIT 降级静默吞错

| 属性 | 值 |
|---|---|
| **文件** | `backtest/state_machine.py:269-270` |
| **类型** | 可观测性 |

```python
except Exception:
    pass  # fallback to Python impl silently
```

JIT 执行异常被完全吞掉，可能掩盖 numba 编译错误或数据类型问题。建议至少在首次失败时记录 warning 日志。

---

### 7.8 Layer 6: 指标层 (indicators/)

#### A27. KDJ 指标含 O(n) Python 循环

| 属性 | 值 |
|---|---|
| **文件** | `indicators/indicator_utils.py:96-98` |
| **类型** | 性能 |

```python
for i in range(1, len(close)):
    K.iloc[i] = (1 - 1/k_smooth) * K.iloc[i - 1] + (1/k_smooth) * rsv.iloc[i]
    D.iloc[i] = (1 - 1/d_smooth) * D.iloc[i - 1] + (1/d_smooth) * K.iloc[i]
```

对大数据集（2000+ 行 x 数千只股票）性能瓶颈明显。K 和 D 本质上是 EWM（指数加权移动平均），可用 `pandas.Series.ewm()` 向量化。

---

#### A28. ATR/ADX 重复计算 True Range

| 属性 | 值 |
|---|---|
| **文件** | `indicators/indicator_utils.py:76-80` 和 `111-114` |
| **类型** | DRY 违反 |

`compute_ATR` 和 `compute_ADX` 各自独立计算 True Range（完全相同的 3 行代码）。建议抽取为 `_compute_true_range(high, low, close)` 公共函数。

---

#### A29. compute_VWAP 跨序列累积

| 属性 | 值 |
|---|---|
| **文件** | `indicators/indicator_utils.py:189` |
| **类型** | 语义问题 |

```python
vwap = (typical_price * volume).cumsum() / volume.cumsum()
```

VWAP 标准定义按交易日重置。当前实现跨越整个序列累积，对日线数据而言，越往后的值越趋近于历史均价而非当日 VWAP。对单股日线回测影响有限，但语义不准确。

---

#### A30. compute_SMA 的 min_periods=1 与其他指标行为不一致

| 属性 | 值 |
|---|---|
| **文件** | `indicators/indicator_utils.py:143` |
| **类型** | 一致性 |

```python
return series.rolling(window=window, min_periods=1).mean()
```

SMA 前 `window-1` 个值基于不完整窗口计算（返回部分均值），而 Bollinger Bands 和 RSI 使用默认 `min_periods=window`（返回 NaN）。策略开发者可能未意识到 SMA 在序列开头的行为与其他指标不同。

---

### 7.9 改进优先级路线图

#### Phase 1: 影响正确性（建议立即处理）

| 项 | 编号 | 工作量 |
|---|---|---|
| 修复 eval_mask 与状态机顺序 | A23 | S |
| 启用或删除 validate_strategy() | A19 | S |
| 移除状态机重复应用 | A24 / P1-7 | S |
| execution_policy 必传（non-optional） | A25 | M |

#### Phase 2: 架构改善（建议近期处理）

| 项 | 编号 | 工作量 |
|---|---|---|
| 消除循环依赖 | A1 | M |
| 全局缓存统一注册机制 | A2 | M |
| 合并 backtest/ 同义文件 | A22 | M |
| 精简 core/ 重叠文件 | A9 | M |
| load_config 异常包装 | A6 | S |

#### Phase 3: 健壮性与测试

| 项 | 编号 | 工作量 |
|---|---|---|
| 补充关键路径测试覆盖 | A3 | L |
| MySQL 连接池优化 | A15 | S |
| 统一测试框架（pytest） | A3 | M |
| TableNotFoundError 纳入异常层次 | A16 | S |
| JIT 降级记录 warning | A26 | S |
| KDJ 向量化 | A27 | S |

---

### 7.10 架构亮点

以下设计值得肯定：

1. **config 零依赖** + frozen dataclass 确保多进程安全
2. **异常层次清晰**: `BacktestError` 基类 + 语义化子类（多继承 ValueError/FileNotFoundError）
3. **ExecutionPolicy frozen dataclass** 封装执行语义，避免散落的 timing 判断
4. **状态机 Python + Numba JIT 双路径**，有一致性测试保证（`test_state_machine.py`）
5. **T+1 统计用 `threading.local()`** 做线程隔离
6. **三引擎一致性测试**: legacy/slot/broker 通过 `test_end_to_end_consistency.py` 验证
7. **SQL 注入防护**: `_quote_sql_identifier` 用正则白名单 + 反引号包裹
8. **run_metadata 敏感信息脱敏**: `_safe_env_snapshot()` 屏蔽 API_KEY/PASSWORD
9. **PriceRecord Pydantic 模型**: high >= low, low <= close <= high 交叉验证
10. **indicators 零依赖**: 纯函数式设计，仅依赖 numpy/pandas

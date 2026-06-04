# Slot Broker 实施方案（2026-04-16）

## 1. 背景与目标

当前三条组合引擎语义分别为：

- `legacy`：无现金账户，偏收益率法
- `slot`：槽位资金管理，但缺少券商账单式 `orders/fills`
- `broker`：全局现金池 + 订单/成交流水，但不保留槽位独立资金语义

本轮目标不是把 `slot` 强行改造成 `broker`，而是新增一个**保留槽位资金逻辑、同时产出券商账单式流水**的新模式：

- 新模式名：`slot_broker`
- 语义：`slot` 的槽位分配 + 槽位级现金账户 + 槽位级订单/成交账单

核心要求：

1. 保持 `slot` 的槽位分配、补位、轮转、空仓重启语义
2. 保持每个槽位独立资金桶/子账户口径
3. 新增券商账单式产物：`portfolio_orders_df` / `portfolio_fills_df`
4. 后续支持把风控产生的减仓/加仓写入账单
5. 不破坏现有 `slot` / `broker` / `legacy` 结果与测试基线

## 2. 非目标

本方案明确不做以下事情：

- 不把 `slot_broker` 改成全局现金池；那是 `broker` 的职责
- 不把 V2 orderbook / IOC / FOK / GTC 等复杂执行语义直接搬回主链
- 不为统一而重写 `legacy/slot/broker` 三条路径
- 不在本轮引入分钟级/逐笔级行情撮合；账单仍基于当前 bar 级执行语义

## 3. 设计口径

### 3.1 模式定位

- `slot_broker` 属于 **slot-like engine**
- 它继续走 allocator 的槽位分配结果，而不是 broker 的全局账户分配
- 净值口径继续复用 `slot` 的现金账户计算
- 新增的账单产物来自槽位级现金执行明细聚合，而不是全局 broker 账户

### 3.2 最小可用账单字段

首版账单至少包含：

- `slot_id`
- `order_id`
- `trade_date`
- `stock_code`
- `side`
- `qty`
- `price`
- `commission`
- `stamp_tax`
- `slippage_cost`
- `total_cost`
- `cash_delta`
- `cash_before`
- `cash_after`
- `shares_before`
- `shares_after`
- `source`（首版先落 `strategy`，第 3 轮补 `risk`）
- `exec_price_type`

### 3.3 风险成交口径

`slot_broker` 的风控成交采用 **synthetic risk fills** 方案：

- 策略成交：直接来自槽位现金执行过程
- 风控成交：基于风控前持仓、风控后目标仓位、收盘价与成本模型推导
- 与现有 `broker` 的 synthetic risk fills 保持同一思路，但按槽位独立生成

### 3.4 主链接入边界

- `portfolio.engine=slot_broker` 需要被配置系统接受
- `slot_broker` 在净值/评估链路上按 `slot-like` 处理
- `slot_broker` 在 stage output 链路上按“带账单产物”的 engine 处理
- `broker` 仍是唯一走 `backtest/broker/runner.py` 的全局账户模式

## 4. 轮次实施计划

### 第 1 轮：模式骨架与主链接入

目标：

- 新增 `slot_broker` engine 常量与判定 helper
- 配置校验接受 `slot_broker`
- `merge_net_value_result_from_trading_dfs()` / `build_assess_summary()` 对 `slot_broker` 走 `slot` 的现金账户口径
- stage output 为后续账单产物预留写盘分支

完成标准：

- `slot_broker` 可以进入主链，不会被配置校验拒绝
- `curve/assess` 基础链路可跑
- 现有 `slot` / `broker` 行为不回退

### 第 2 轮：槽位级账单产物

目标：

- 在 `add_position_and_returns_cash()` 链路中显式采集槽位级成交事件
- 聚合每个槽位的 `orders/fills`
- 把账单产物挂到 `NetValueMergeResult` -> `PortfolioStageResult`
- `slot_broker` 写出 `portfolio_orders.csv` / `portfolio_fills.csv`

完成标准：

- `slot_broker` 能输出策略成交账单
- 账单包含槽位维度与现金/股数前后状态
- stage output 测试覆盖新 CSV 产物

### 第 3 轮：风控账单与文档口径收尾

目标：

- 为 `slot_broker` 生成 synthetic risk fills
- 将 `risk_fills_df` 挂到 `portfolio_fills_df.attrs`
- 收尾 README / handbook / architecture 文档口径
- 补回归测试，冻结新模式的最小行为契约

完成标准：

- 风控减仓/加仓进入 `portfolio_fills.csv`
- 输出链与读取链可以统一合并 strategy/risk fills
- 文档与测试同步完成

## 5. 执行纪律

本轮严格按以下顺序执行：

1. 先更新本方案文档
2. 再实施本轮代码
3. 代码改完后，重新阅读本方案文档和本轮涉及代码
4. 运行本轮对应测试
5. 测试通过后，才进入下一轮

若测试未通过，不得直接进入下一轮。

## 6. 测试策略

至少覆盖以下测试面：

- 配置校验：接受 `slot_broker`
- merge/assess：`slot_broker` 走 slot-like 现金口径
- stage outputs：`slot_broker` 输出账单 CSV
- 账单聚合：槽位 fills/orders 合并顺序稳定
- 风控账单：`risk_fills_df` 正确挂载并与 strategy fills 合并

建议优先回归：

```powershell
python -m pytest ..\tests\test_config_validation.py -q
python -m pytest ..\tests\test_net_value_merge.py -q
python -m pytest ..\tests\test_stage_output_writer.py -q
python -m pytest ..\tests\test_slot_cash_regressions.py -q
```

若涉及新文件或新边界，则追加对应定向测试模块。

## 7. 进度记录

### Round 0：文档建档

- 状态：completed
- 日期：2026-04-16
- 说明：完成 `slot_broker` 目标、边界、轮次与测试策略定义；后续每轮在本节增量更新

### Round 1：模式骨架与主链接入

- 状态：completed
- 日期：2026-04-16
- 代码：
  - 新增 `core/portfolio_engine.py`，统一 `slot_broker` / `slot-like` / `ledger-like` 判定
  - `core/config_validator.py` 接受 `portfolio.engine=slot_broker`
  - `backtest/netvalue/merge.py`、`backtest/evaluation/assess.py` 让 `slot_broker` 复用 `slot` 的现金账户口径
  - `backtest/portfolio_runner.py` 保持仅 `broker` 走全局 broker stage
  - `backtest/reporting/stage_outputs.py` 为 `slot_broker` 预留账单 CSV 写盘分支
- 测试：
  - `python -m pytest ..\tests\test_config_validation.py ..\tests\test_net_value_merge.py ..\tests\test_stage_output_writer.py ..\tests\test_slot_broker_engine.py -q`
  - 结果：`22 passed`

### Round 2：槽位级账单产物

- 状态：completed
- 日期：2026-04-16
- 代码：
  - `backtest/netvalue/positions.py` 在 `add_position_and_returns_cash()` 链路中显式采集槽位级策略成交事件，并挂到 `processed_df.attrs["slot_fills_df"]`
  - 新增 `backtest/slot_broker.py`，把各槽位 fills 聚合为组合级 `portfolio_orders_df` / `portfolio_fills_df`
  - `backtest/netvalue/result.py` 与 `backtest/results.py` 扩展 merge/stage 结果对象，允许 `slot_broker` 透传账单产物
  - `backtest/netvalue/merge.py` 在 `slot_broker` 模式下聚合槽位级账单并挂到 merge result
- 测试：
  - `python -m pytest ..\tests\test_config_validation.py ..\tests\test_slot_broker_engine.py ..\tests\test_stage_output_writer.py ..\tests\test_net_value_merge.py ..\tests\test_slot_cash_regressions.py -q`
  - 结果：`28 passed`

### Round 3：风控账单与文档口径收尾

- 状态：completed
- 日期：2026-04-16
- 代码：
  - `backtest/slot_broker.py` 新增 synthetic risk fills 生成逻辑，按槽位独立重建 shadow cash/qty，并把风控减仓/加仓写成 `source=risk` 的 fills
  - `backtest/netvalue/merge.py` 在 `slot_broker` 模式下把 `risk_fills_df` 挂到 `portfolio_fills_df.attrs`
  - `tests/test_stage_output_writer.py` 覆盖 `slot_broker` 风控 fills 写盘合并
  - `tests/test_slot_broker_engine.py` 冻结 `slot_broker` 风控账单最小行为
- 文档：
  - 更新 `README.md`、`docs/README.md`、`docs/handbook.md`、`docs/architecture/CURRENT_ARCHITECTURE.md`
  - 明确 `slot_broker` 的语义为“slot-like 资金分配 + 券商账单式 orders/fills + synthetic risk fills”
- 测试：
  - `python -m pytest ..\tests\test_config_validation.py ..\tests\test_slot_broker_engine.py ..\tests\test_stage_output_writer.py ..\tests\test_net_value_merge.py ..\tests\test_slot_cash_regressions.py ..\tests\test_documentation_contracts.py -q`
  - 结果：`33 passed`

## 8. 第二阶段：Web 账单接入与订单状态增强

### 8.1 背景

第一阶段已经让 `slot_broker` 具备：

- `slot` 资金语义
- 组合级 `portfolio_orders_df` / `portfolio_fills_df`
- synthetic risk fills

但对 Web 面板与账单可读性来说，当前还存在两个缺口：

1. Web 详情页只展示逐笔成交视角，尚未把 `portfolio_orders_df` 明确暴露出来
2. `slot_broker` 的 `orders_df` 目前主要由 fills 反推，只有 `filled`，缺少 `skipped/rejected` 等未成交订单状态

因此第二阶段目标是：

- 把 `portfolio_orders_df` 接到 Web 详情页
- 为 `slot_broker` 补齐更接近券商账单的订单状态口径
- 在不破坏现有 `fills`/风控账单/净值语义的前提下，增强明细可解释性

### 8.2 第二阶段非目标

- 不把 `slot_broker` 改成真正的撮合引擎或订单簿
- 不在本轮引入分钟级、逐笔级撤单语义
- 不强行修改 `broker` 主链订单模型
- 不重写 Web 详情页为全新页面结构；优先复用现有 detail panel

### 8.3 第二阶段设计口径

#### 8.3.1 订单状态口径

`slot_broker` 第二阶段订单状态优先落地：

- `filled`
- `skipped`
- `rejected`

其中：

- `filled`：发生了实际成交；若存在部分成交，继续记为 `filled`
- `skipped`：因停牌/无量、涨跌停封死、成交量约束、低于最小手数等原因未实际下出可成交订单
- `rejected`：已形成预算/股数意图，但因资金不足等原因被拒绝

`cancelled` 本轮先作为 **Web 展示层与 payload 契约预留状态**，当前主链暂无稳定生成场景；若后续出现撤单/改单语义，可直接接入。

#### 8.3.2 Web 展示口径

详情页“交易记录”面板升级为“账单记录”，分为两类视图：

- `成交记录`：沿用当前 `execution_records`
- `订单流水`：新增读取 `order_records`

其中：

- `成交记录` 继续承载策略成交 + 风控成交
- `订单流水` 主要承载 `portfolio_orders_df`
- `legacy/slot` 若无 orders 数据，则仅展示成交记录
- `broker/slot_broker` 若有 orders 数据，则展示视图切换

#### 8.3.3 Web payload 契约

`trades.json` 在保留旧字段兼容的前提下，新增：

- `order_columns`
- `order_records`
- `order_meta`

这样现有读侧若只消费 `execution_records`，不会被破坏；Web 新版详情页则可增量启用订单流水视图。

## 9. 第二阶段轮次实施计划

### Round 4：slot_broker 订单状态补齐

目标：

- 在 `add_position_and_returns_cash()` 链路中，除 `slot_fills_df` 外，再采集 `slot_orders_df`
- 为 `slot_broker` 聚合真实订单事件，而不是仅从 fills 反推 `filled`
- 补齐 `filled/skipped/rejected` 状态与原因字段

完成标准：

- `slot_broker` 的 `portfolio_orders_df` 不再只有 `filled`
- 测试覆盖典型跳过/拒绝场景

### Round 5：Web 账单接入

目标：

- `build_trades_payload()` 导出 `order_columns/order_records/order_meta`
- 详情页增加“成交记录 / 订单流水”切换
- 订单流水支持按状态筛选，成交记录继续按买入/卖出/风控筛选

完成标准：

- `broker/slot_broker` 在 Web 详情页可查看订单流水
- `legacy/slot` 仍兼容当前详情页

### Round 6：文档与回归收尾

目标：

- 更新 `README.md` / `web/README.md` / `docs/handbook.md` / `docs/README.md`
- 冻结第二阶段 payload 与 UI 口径
- 完成第二阶段回归测试

完成标准：

- 文档同步
- 回归通过
- 本方案文档完成收尾记录

## 10. 第二阶段进度记录

### Round 4：slot_broker 订单状态补齐

- 状态：completed
- 日期：2026-04-16
- 代码：
  - `backtest/netvalue/positions.py` 在槽位现金执行链路新增 `slot_orders_df` 采集，显式记录 `filled/skipped/rejected`、`reason`、`filled_qty` 与前后资金/股数状态
  - `backtest/slot_broker.py` 优先使用 `slot_orders_df` 聚合 `portfolio_orders_df`，不再只从 fills 反推 `filled`
  - `backtest/slot_broker.py` 在有真实 orders 时，把 fills 的 `order_id` 回绑到已成交订单，保证账单读侧可关联
- 测试：
  - `python -m pytest ..\tests\test_slot_broker_engine.py ..\tests\test_stage_output_writer.py ..\tests\test_net_value_merge.py ..\tests\test_slot_cash_regressions.py -q`
  - 结果：`26 passed`

### Round 5：Web 账单接入

- 状态：completed
- 日期：2026-04-16
- 代码：
  - `web/exporter.py` 为 `trades.json` 新增 `order_columns` / `order_records` / `order_meta`，兼容保留旧的 `execution_records`
  - `web/static/library.js` 为详情页账单面板增加“成交记录 / 订单流水”切换，并按视图切换筛选条件
  - `web/templates/index.html` 新增订单状态与价格类型 badge 样式，详情页账单面板升级为“账单记录”
- 测试：
  - `node --check web/static/library.js`
  - `python -m pytest web/tests/test_library_regressions.py web/tests/test_strategy_library_catalog.py -q`
  - 结果：`28 passed`

### Round 6：文档与回归收尾

- 状态：completed
- 日期：2026-04-16
- 文档：
  - 更新 `README.md`（Web 策略库）说明 `trades.json` 的 `order_records/order_meta` 与详情页订单流水视图
  - 更新 `../README.md` 明确 `slot_broker` 的 `portfolio_orders.csv` 现可表达 `filled/skipped/rejected`
  - 更新 `../docs/handbook.md`、`../docs/README.md`、`../docs/architecture/CURRENT_ARCHITECTURE.md` 同步第二阶段口径
- 测试：
  - `node --check web/static/library.js`
  - `python -m pytest ..\tests\test_config_validation.py ..\tests\test_slot_broker_engine.py ..\tests\test_stage_output_writer.py ..\tests\test_net_value_merge.py ..\tests\test_slot_cash_regressions.py ..\tests\test_documentation_contracts.py web/tests/test_library_regressions.py web/tests/test_strategy_library_catalog.py -q`
  - 结果：`63 passed`

## 11. 第三阶段：Risk Order 视图

### 11.1 背景

第二阶段已经让 `slot_broker` 具备：

- 真实策略订单流水
- Web 详情页的“成交记录 / 订单流水”切换
- `filled/skipped/rejected` 订单状态

但当前风控相关账单仍只有 `risk_fills_df`：

- 成交记录里能看到风控减仓/加仓
- 订单流水里还看不到对应的 risk order

这会导致 Web 的“订单流水”视图仍然只覆盖策略订单，无法完整表达“风控为何在该日生成了一笔 synthetic 订单并成交”。

### 11.2 第三阶段目标

- 为 `slot_broker` 增加 synthetic `risk_orders_df`
- 让 `portfolio_orders_df` 像 `portfolio_fills_df` 一样，支持通过 attrs 暴露风险账单
- 让 stage output / Web `trades.json` / 详情页订单流水都能看到 risk orders

### 11.3 设计口径

- risk order 与 risk fill 继续保持 synthetic 语义，不宣称为真实撮合回放
- 首版 risk order 默认记为 `status=filled`
- `reason` 优先承载 `risk_reason`
- `source=risk`
- `order_id` 与 risk fill 保持一致，便于账单读侧关联
- 输出侧继续采用“base df + attrs 中 risk df 合并”的方式，避免破坏现有接口签名

## 12. 第三阶段轮次实施计划

### Round 7：后端补充 risk order 数据结构

目标：

- 在 `slot_broker` 风控账单生成链路中补出 `risk_orders_df`
- 将其挂到 `portfolio_orders_df.attrs["risk_orders_df"]`
- `stage_outputs` 写盘时把 risk orders 合并到 `portfolio_orders.csv`

完成标准：

- `portfolio_orders.csv` 可看到 `source=risk` 的订单行
- 订单号与 risk fills 可关联

### Round 8：Web 接入 risk order 展示

目标：

- `trades.json` 订单流水合并 `risk_orders_df`
- `order_meta` 增加 risk 统计
- Web 订单流水能展示风险来源订单

完成标准：

- 详情页“订单流水”中可看到风控订单
- 现有成交记录视图不回退

### Round 9：文档与回归收尾

目标：

- 更新方案文档、README/handbook 相关口径
- 完成定向与整体验证

完成标准：

- 文档同步
- 回归通过

## 13. 第三阶段进度记录

### Round 7：后端补充 risk order 数据结构

- 状态：completed
- 日期：2026-04-16
- 代码：
  - `backtest/slot_broker.py` 新增 `build_slot_broker_risk_orders()`，基于 `risk_fills_df` 生成 synthetic `risk_orders_df`
  - `backtest/netvalue/merge.py` 在 `slot_broker` 分支把 `risk_orders_df` 挂到 `portfolio_orders_df.attrs["risk_orders_df"]`
  - `backtest/reporting/stage_outputs.py` 新增 orders 合并 helper，写盘 `portfolio_orders.csv` 时会统一合并 strategy/risk orders
  - `tests/test_slot_broker_engine.py`、`tests/test_stage_output_writer.py` 补齐 risk order 的最小行为与写盘断言
- 测试：
  - `python -m pytest ..\tests\test_slot_broker_engine.py ..\tests\test_stage_output_writer.py tests\test_library_regressions.py -q`
  - 结果：`42 passed`

### Round 8：Web 接入 risk order 展示

- 状态：completed
- 日期：2026-04-16
- 代码：
  - `web/exporter.py` 导出订单流水时会合并 `portfolio_orders_df.attrs["risk_orders_df"]`，并在 `order_meta` 中新增 `risk_count`
  - `web/static/library.js` 订单流水说明文案增加风控订单统计展示
  - `web/tests/test_library_regressions.py` 覆盖 `order_records/order_meta` 中的 risk order 合并行为
- 测试：
  - `node --check web/static/library.js`
  - `python -m pytest ..\tests\test_slot_broker_engine.py ..\tests\test_stage_output_writer.py tests\test_library_regressions.py -q`
  - 结果：`42 passed`

### Round 9：文档与回归收尾

- 状态：completed
- 日期：2026-04-16
- 代码：
  - `backtest/netvalue/merge.py` 在净值合并前清空临时 net/position frame 的 attrs，避免 `slot_broker` 处理后的 DataFrame 携带 `risk_fills_df` / `risk_orders_df` 等 DataFrame-valued attrs 时触发 `pd.concat()` attrs 比较异常
  - `tests/test_net_value_merge.py` 改为按 `slot-like` 语义选择 patch 目标，并补充带 attrs 的回归场景，冻结该问题
- 文档：
  - 已同步更新 `README.md`、`../README.md`、`../docs/README.md`、`../docs/handbook.md`、`../docs/architecture/README.md`、`../docs/architecture/CURRENT_ARCHITECTURE.md` 的第三阶段口径
- 测试：
  - `python -m pytest ..\tests\test_net_value_merge.py ..\tests\test_documentation_contracts.py -q`
  - 结果：`11 passed`
  - `node --check static\\library.js`
  - `python -m pytest ..\tests\test_config_validation.py ..\tests\test_slot_broker_engine.py ..\tests\test_stage_output_writer.py ..\tests\test_net_value_merge.py ..\tests\test_slot_cash_regressions.py ..\tests\test_documentation_contracts.py tests\test_library_regressions.py tests\test_strategy_library_catalog.py -q`
  - 结果：`66 passed`

## 14. 真实策略验收记录（2026-04-16）

### 14.1 验收目标

用一条真实带风控的策略，在 `slot_broker` 口径下完整跑通一次 Web 导出与 stage output，确认第三阶段新增的 risk order 不是仅停留在单元测试层面，而是能在真实回测结果中稳定落地。

### 14.2 验收样本

- 策略：`codex_focus_medium_frontier_ge2`
- 模块：`strategy_library.builtin.codex_focus_medium_frontier_ge2`
- 原策略库配置：`portfolio.engine=broker`
- 验收覆盖：强制覆写为 `portfolio.engine=slot_broker`
- 回测区间：`20240101 ~ 20260323`
- 输出目录：`manual_validation/slot_broker_risk_order_codex_focus_medium_frontier_ge2_20260416`
- Web 导出 run id：`20260416_152703_997778_79932`

### 14.3 执行命令

以 repo root 为 import root，执行一次 inline Python：

```powershell
@'
from pathlib import Path
from config import get_config
from web.execution import execute_web_backtest
from web.run_config import build_library_run_overrides
from web import library

name = "codex_focus_medium_frontier_ge2"
...
overrides["portfolio.engine"] = "slot_broker"
execution = execute_web_backtest(base_cfg=get_config(reload=True), overrides=overrides)
'@ | python -
```

随后调用 `web.library._persist_library_outputs()` 把 `portfolio_orders.csv` / `portfolio_fills.csv` 落到验收目录。

### 14.4 验收结果

- 运行状态：`completed`
- `final_net_value=1.8658506922868474`
- `max_drawdown=0.07970590644280409`
- `actual_segment_trade_count=139`
- `trades.json -> execution_meta={'count': 351, 'fill_count': 278, 'risk_count': 73}`
- `trades.json -> order_meta={'count': 351, 'filled_count': 351, 'rejected_count': 0, 'skipped_count': 0, 'cancelled_count': 0, 'risk_count': 73}`
- `portfolio_orders.csv` 已写出，共 `351` 行，其中 `source=risk` 共 `73` 行
- `portfolio_fills.csv` 已写出，共 `351` 行，其中 `source=risk` 共 `73` 行

### 14.5 风控订单样例

Web `trades.json` 中命中的第一条 risk order：

- `订单号=risk_324`
- `组合=2-1`
- `日期=2026-03-19`
- `股票代码=301226.SZ`
- `方向=卖出`
- `委托股数/成交股数=4500/4500`
- `价格类型=close`
- `原因=回撤风控触发`
- `备注=回撤风控触发；风控调仓 槽位仓位 0.9379 -> 0.3000；净值风控 NORMAL；回撤风控 LOCK`

stage output `portfolio_orders.csv` 中命中的第一条 risk order：

- `order_id=risk_279`
- `slot_id=df_1_1`
- `trade_date=2024-08-20`
- `side=sell`
- `qty/filled_qty=1900/1900`
- `status=filled`
- `reason=回撤风控触发`
- `source=risk`

### 14.6 验收结论

第三阶段新增的 risk order 视图已经在真实 `slot_broker` 策略回测中跑通：

1. `risk_orders_df` 能随真实风控调仓生成
2. `trades.json` 订单流水能合并并展示风控订单
3. `order_meta.risk_count` 会正确反映风险订单数量
4. `portfolio_orders.csv` / `portfolio_fills.csv` 的写盘结果与 Web 导出口径一致

## 15. 审查回修记录（2026-04-16）

### Round 10：slot_broker 审查缺陷修复

- 状态：completed
- 日期：2026-04-16
- 已确认问题：
  - `slot` / `slot_broker` 现金执行链路里，`max_single_position_pct` 之前只做配置校验，未真正截断买入预算
  - Web `execution_records` 从 `portfolio_fills_df` 导出时，未读取 fill 自带的 `slot_id`，导致槽位标签丢失
  - Web `order_records` 虽先按 `order_id` 数字后缀排过序，但最终又按字符串 `订单号` 二次排序，导致同日 `order_10` / `order_2` 先后错误
- 本轮修复口径：
  - `slot` / `slot_broker` 在下单预算阶段对 `max_single_position_pct` 生效，并按组合总初始资金换算单标的绝对上限
  - `execution_records` 优先把 `slot_id` 显示为 `1-1/2-1` 等槽位标签；仅无槽位时保留“组合”
  - `order_records` 保留按日期 + 数字后缀 + 事件序号的稳定排序，不再被字符串排序破坏
- 代码：
  - `backtest/netvalue/positions.py`、`backtest/netvalue/merge.py`、`backtest/evaluation/assess.py` 为 slot-like 现金执行链路补齐组合级 `max_single_position_pct` 预算截断
  - `web/exporter.py` 修复成交记录槽位标签导出，并去掉订单流水被字符串 `订单号` 破坏的二次排序
  - `tests/test_slot_broker_engine.py`、`web/tests/test_library_regressions.py` 新增针对仓位上限、execution 槽位标签、order 数字后缀排序的回归用例
- 测试：
  - `python -m pytest ..\\tests\\test_slot_broker_engine.py tests\\test_library_regressions.py ..\\tests\\test_net_value_merge.py ..\\tests\\test_execution_policy_propagation.py ..\\tests\\test_documentation_contracts.py -q`
  - 结果：`51 passed`

### Round 11：slot-like 单票上限回修为槽位滚动语义

- 状态：completed
- 日期：2026-04-16
- 背景归因：
  - 审查 `legacy` vs `slot_broker` 主盈利槽位时确认：`slot` / `slot_broker` 虽已开始在现金执行链路上应用 `max_single_position_pct`，但 Round 10 的实现仍把上限冻结成“按组合总初始资金换算的固定绝对金额”
  - 对 slot-like engine 来说，这会让盈利槽位后续无法继续滚动复利，导致 `df_1_1` 等主盈利槽位与 `legacy` 拉开明显差距
- 本轮修复口径：
  - `slot` / `slot_broker` 不再把 `max_single_position_pct` 解释为单槽位固定金额上限
  - 改为先按隐含槽位数折算成单槽位权益的滚动上限比例，再对当前槽位权益做预算截断
  - 结果上等价于：`slot_cap_ratio = min(max_single_position_pct * implicit_slot_count, 1.0)`，实际单票上限 = `当前槽位权益 * slot_cap_ratio`
  - 例如总资金 `1000000`、4 槽位、`max_single_position_pct=0.25` 时，单槽位现在可按自身权益 `100%` 滚动；槽位盈利后，后续买入预算会随槽位权益同步放大
- 代码：
  - `backtest/netvalue/positions.py` 新增 `_resolve_slot_like_single_position_ratio()`，把组合级 `max_single_position_pct` 折算为 slot-like 现金执行链路使用的滚动比例上限
  - `_simulate_cash_execution()` 改为按 `equity_est * max_single_position_ratio` 截断买入预算，而不是使用固定绝对金额
  - `tests/test_slot_broker_engine.py` 新增 `slot` / `slot_broker` 共享回归：验证盈利后再次建仓时，单票上限会随槽位权益滚动放大
- 文档：
  - `README.md`、`docs/handbook.md`、`docs/README.md` 同步更新为“槽位权益滚动上限”口径
- 测试：
  - `python -m pytest tests\\test_slot_broker_engine.py tests\\test_slot_cash_regressions.py tests\\test_net_value_merge.py tests\\test_documentation_contracts.py -q`

# Engine V2 Grid Rebalance Rule Implementation

**文档状态**: completed implementation note
**日期**: 2026-05-21
**范围**: `engine_v2.rules` / long-only portfolio DSL / `GridRebalancePortfolioPolicy`

## 背景

V2 的目标是让 Codex/template authoring 在模板约束下生成交易规则 DSL，再由 V2 编译器落地到可回测 runtime。`topn_equal_weight`、`sequential_entry` 与融资模板已经证明主链可用，但还缺少一个真正体现“状态型交易规则可扩展”的 production family。

本轮选择 `grid_rebalance` 作为第一条状态型交易规则：它比单纯 TopN 更接近用户自然语言里的“网格交易”，同时仍可限定在 long-only、日频、信号触发的安全边界内。

## 第一版语义

`grid_rebalance` 第一版只覆盖 long-only 网格：

- 无持仓且收到 `long` 信号：建立基础仓。
- 已有持仓且收到 `long` 信号：
- 当前价格低于 `cost_basis * (1 - grid_step_pct)` 时，加仓。
- 当前价格高于 `cost_basis * (1 + grid_step_pct)` 时，减仓。
  - 未触发阈值时不下单，并记录 portfolio rejection。
- 收到 `exit_long` 信号：全量退出。

`max_add_count` 在第一版中按持仓 metadata 与本次 portfolio build 内的触发次数约束；执行层会把 `grid_*` 订单 metadata 透传到 fill，会计层会把 `grid_add_count` 写回新开 long lot，供 interleaved 下一轮组合构建读取。

第一版不做：

- 多层 grid state 持久化。
- 做空网格。
- 高频/盘中网格。
- 自行复制 execution / accounting 账本逻辑。

## DSL 字段

新增 production 字段：

```text
portfolio.policy = grid_rebalance
portfolio.entry_mode = grid_rebalance
portfolio.add_position_mode = grid
portfolio.max_add_count = 1
portfolio.add_sizing_mode = fixed_pct
portfolio.reduce_mode = grid
portfolio.rebalance_mode = grid
portfolio.grid_step_pct = positive number
portfolio.grid_add_pct = positive number
portfolio.grid_reduce_pct = positive number in (0, 1]
```

默认模板 `cn_a_share_grid_v1`：

- `grid_step_pct = 0.05`
- `grid_add_pct = 0.25`
- `grid_reduce_pct = 0.25`
- `top_n = 4`
- `max_positions = 4`

## 验收

- `RuleProfileSpec` schema 接受并校验 grid 字段。
- `compile_rule_profile()` 编译出 `MaxPositionsPortfolioPolicy(GridRebalancePortfolioPolicy)`。
- authoring contract 把 `grid_rebalance` 标记为 `implemented`，并提供可编译示例。
- portfolio policy 覆盖基础仓、跌破加仓、涨过减仓、未触发拒单。
- V2 docs index / validation note 更新当前 production 可编译规则族。
- `MaxPositionsPortfolioPolicy` 已改为按持仓数量追踪容量，部分 grid reduce 不会误释放固定槽位。

## 验证命令

```powershell
python -m pytest tests/test_portfolio_policy.py tests/test_rule_profile_schema.py tests/test_rule_profile_semantics.py tests/test_rule_profile_templates.py tests/test_rule_profile_catalog.py tests/test_rule_profile_compiler.py tests/test_rule_profile_authoring_contract.py -q -p no:cacheprovider
```

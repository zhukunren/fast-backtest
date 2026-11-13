# 指数、板块择时与组合风控

Status: canonical reference

## 指数、板块与市场状态

默认模板省略未启用的择时函数；选择相应能力的 scaffold 会生成 hooks 和公共 helper 装配。

只有假设需要且固定模式支持时，才声明 `use_index_timing=True`、`index_code` 和
`index_timing_columns`，实现 `build_index_timing_signal(index_df) -> aligned bool Series`，通过公共
`build_index_time_ok` 装配。板块路径使用 `use_board_timing`、显式 `board_index_codes`、
`board_timing_columns` 和 `build_board_timing_signal` / `build_board_time_ok`。

这里不指定择时公式、窗口或标的。先确认服务实际提供的代码、历史与字段；接口可用不等于输入可用。
`require_board_member` 是独立的成员过滤。timing hook 只阻止新买入，不清算已有持仓；公式内嵌的市场
条件即使没有打开 timing hook，也可能构成择时。诊断中的开关不是贡献证据。

## 风控参数

Use these capabilities only when the hypothesis requires portfolio NAV or drawdown scaling. The engine owns
the state machine and exposure application; the strategy declares thresholds and ratios and keeps its own
entry/exit logic separate.

## NAV scaling

动态目标权重的 `curve/assess` 也支持以下参数。该路径观察实际账户收盘状态，形成次日开盘的
绝对敞口限制和必要减仓；具体目标、重试与恢复合同见[动态目标权重](target_weight.md#实际账户-navdd-风控)。

- Threshold order: `0 <= nv_clear <= nv_danger <= nv_warn`.
- `nv_ratios` contains exactly four finite, non-negative values in
  `(normal, warning, danger, clear)` state order.
- The state becomes warning below `nv_warn`, danger below `nv_danger`, and clear below `nv_clear`.

## Drawdown scaling

- Drawdown values are zero or negative. Threshold order:
  `lock_dd <= danger_dd <= warn_dd <= 0`.
- `dd_ratios` contains exactly four finite, non-negative values in
  `(normal, warning, danger, lock)` state order.
- The state becomes warning at or below `warn_dd`, danger at or below `danger_dd`, and lock at or below
  `lock_dd`.

When both controls are enabled, the stricter (smaller) active ratio wins. Ratios are exposure multipliers,
not signal thresholds or exit conditions. Validate the resulting state columns and exposure path in artifacts;
do not reproduce this state machine inside a strategy module.

动态目标模式的互斥限制见 [目标权重](target_weight.md)。能力查询按实际引擎/模式返回状态；字段和指数必须实际提供。

# Engine V2 shadow legacy trade_function order-intent runtime bridge 实施计划

**文档状态**: completed
**创建日期**: 2026-04-15
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已把 real legacy `trade_function(df)` -> `LegacySignalAdapter` 的 open-only parity / orderbook / funding-path 证据补到较清晰边界后，继续把 replace-gate 从“adapter-generated 输入能稳定重建 direction/score”推进到“adapter-generated 输入也能稳定携带最小 order intent runtime 语义”，让 fixed shadow 不再只能依赖 `fixed_orders` 才能覆盖 FOK / resting GTC 这类 runtime contract

---

## 1. 当前阶段判断

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_OPEN_ONLY_PARITY_CLOSURE_PLAN_2026-04-15.md` 完成后：

- fixed shadow suite = `86 / 47 / 39`
- remaining non-fixed open-only parity base case 已闭环
- 真实 legacy adapter 输入下的：
  - funding-path blind spot
  - settlement runtime blind spot
  - pure orderbook blind spot
  - representative benign parity surface
  - remaining non-fixed open-only parity base case
  已都有 fixed evidence

但当前 adapter-generated shadow line 仍有一个明确边界错误：

- **现在 adapter path 只能稳定重建 `direction/score`，却还不能稳定携带 `order_type / time_in_force / limit_price` 这一层最小 order intent runtime 语义。**

结果就是：

1. 一旦 fixed shadow case 依赖 `FOK / IOC / DAY / GTC / limit_price`
2. 当前 suite 仍必须退回 `fixed_orders`
3. 于是 replace-gate 能回答的是：
   - “shared adapter path 会不会误伤 open-only / orderbook / funding-path”
4. 却还回答不了：
   - “shared adapter path 能不能把 legacy 输入中的最小 order intent runtime 语义也带进 shared V2 path”

这就是本轮选题。

---

## 2. 为什么现有边界本身就不对

当前边界的问题，不是 suite 没有 FOK / GTC 证据，而是：

1. **FOK / later-bar GTC 目前都只在 `fixed_orders` 路径上成立。**
2. `fixed_orders` 虽然能冻结 runtime contract，但它跳过了：
   - `trade_function(df)` 输出
   - `LegacySignalAdapter`
   - `SignalIntent.metadata`
   - signal-driven portfolio order build
3. 这意味着当前 suite 还没有证明：
   - legacy adapter 输入如果要表达 “这是一笔 FOK buy”
   - 或 “这是一笔 limit GTC buy，limit=10.0”
   - shared path 会不会把这层 runtime 语义稳定带到 V2 订单层
4. 如果本轮不补这层 bridge，当前边界仍会把：
   - “adapter-generated 输入下 direction/score 能稳定重建”
   - 错当成
   - “adapter-generated 输入下 order intent runtime 语义也能稳定重建”

这条推断仍然过早。

所以当前更高收益的下一步，不是继续机械补 benign open-only 变体，而是：

- **先把最小 order-intent runtime bridge 接通**
- 再冻结两条最有代表性的 adapter-generated runtime evidence

---

## 3. 本轮最高 ROI 选题

### 3.1 目标

给 signal-driven shared path 补最小 order intent bridge，让 legacy `trade_function(df)` 输出除了 `direction/score` 之外，还能最小表达：

1. `requested_order_type`
2. `requested_time_in_force`
3. `requested_limit_price`

并据此新增两条 adapter-generated intentional-divergence case：

1. `legacy_next_open_trade_function_fok_insufficient_depth_divergence`
2. `legacy_next_open_trade_function_limit_gtc_later_bar_cross_divergence`

### 3.2 为什么只选这两条

这两条不是机械扩 case，而是当前 order-intent runtime 面上收益最高的两个代表点：

1. `FOK insufficient depth`
   - 覆盖 full-or-kill runtime kill path
   - 证明 adapter-generated 输入不仅能触发下单，还能触发“必须全成，否则整体失效”的 execution contract

2. `limit GTC later-bar cross`
   - 覆盖 resting order + later-bar re-attempt + later execution path
   - 证明 adapter-generated 输入不仅能触发 limit order，还能触发跨 bar 挂单延续语义

这两条合起来，正好把当前 order-intent runtime bridge 从：

- “只会 market / day-like shared signal path”

推进到：

- “至少已经能承接 FOK 与 resting GTC 这两条代表性 runtime branch”

---

## 4. 本轮实施对象

### 4.1 代码范围

1. `projects/engine_v2/src/engine_v2/portfolio/order_builder.py`
   - 从 `SignalIntent.metadata` 解析最小 order intent override
   - 支持按 intent 覆盖：
     - `order_type`
     - `time_in_force`
     - `limit_price`
     - 可选 `reason`

2. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 让 shadow 的 legacy trade_function hint path 可以输出 order intent hint columns
   - 新增两条 adapter-generated runtime divergence cases
   - 把两条 case 注册到 fixed shadow registry
   - 更新 case manifest / suite manifest 输入摘要

3. `projects/engine_v2/tests/test_portfolio_policy.py`
   - 新增 signal-intent metadata -> Order override contract 测试

4. `projects/engine_v2/tests/test_cli_shadow.py`
   - 更新 stable registry tuple
   - 更新 suite summary / reason counts / coverage counts
   - 新增两条 dedicated CLI assertions

### 4.2 文档范围

实施后同步回写：

1. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_ORDER_INTENT_RUNTIME_PLAN_2026-04-15.md`
2. `projects/engine_v2/docs/README.md`
3. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
4. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
5. `projects/engine_v2/README.md`
6. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
7. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
8. `docs/README.md`（只提交 V2 对应 hunk）

---

## 5. 预期 contract

### 5.1 signal-driven order-intent override contract

shared signal path 在本轮后应满足：

1. `SignalIntent.metadata["requested_order_type"] = "market" | "limit"` 时，订单层会使用对应 `OrderType`
2. `SignalIntent.metadata["requested_time_in_force"] = "day" | "ioc" | "fok" | "gtc"` 时，订单层会使用对应 `TimeInForce`
3. `SignalIntent.metadata["requested_limit_price"]` 在 `limit` 订单时会落到 `Order.limit_price`
4. 若未提供 override，则行为保持当前默认：
   - buy / sell 都仍是 `market + day`

### 5.2 shadow case contract

本轮新增两条 case 至少冻结：

1. `legacy_next_open_trade_function_fok_insufficient_depth_divergence`
   - `signal_input_mode = legacy_trade_function`
   - `raw_signal_count = 0`
   - `signal_count = 1`
   - `requested_time_in_force = fok`
   - V1 保留一笔 buy fill
   - V2 无 fill，且 `rejections[0].reason_code = fok_expired`

2. `legacy_next_open_trade_function_limit_gtc_later_bar_cross_divergence`
   - `signal_input_mode = legacy_trade_function`
   - `raw_signal_count = 0`
   - `signal_count = 1`
   - `requested_order_type = limit`
   - `requested_time_in_force = gtc`
   - `requested_limit_price = 10.0`
   - V1 仍在更早 bar 买入
   - V2 只在 later bar cross 时成交，并保持 `is_resting_order = true`

---

## 6. 预期 suite 变化

本轮完成后，fixed shadow suite 预期从：

- `86 / 47 / 39`

变为：

- `88 / 47 / 41`

至少包含这些计数变化：

1. `comparison_type_counts.intentional_divergence`
   - `39 -> 41`
2. `intentional_divergence_reason_counts.fok_insufficient_depth`
   - `1 -> 2`
3. `intentional_divergence_reason_counts.later_bar_gtc_limit_cross`
   - `1 -> 2`
4. `coverage_counts.portfolio_shape.single_symbol_fok_insufficient_depth`
   - `1 -> 2`
5. `coverage_counts.portfolio_shape.single_symbol_limit_gtc_later_bar_cross`
   - `1 -> 2`
6. `coverage_counts.trade_pattern.fok_insufficient_depth`
   - `1 -> 2`
7. `coverage_counts.trade_pattern.limit_gtc_later_bar_cross`
   - `1 -> 2`
8. `coverage_counts.orderbook_shape.fok_multi_level_ask_depth`
   - `1 -> 2`
9. `coverage_counts.orderbook_shape.later_bar_limit_cross`
   - `1 -> 2`

---

## 7. 执行步骤

### Step 1 - 落盘本轮计划

- 写清为什么当前 adapter path 仍缺 order-intent runtime bridge
- 明确本轮只做最小 bridge，不重开 `Phase 4`
- 明确本轮只选 FOK / resting GTC 两条代表 case

### Step 2 - 接通最小 order-intent bridge

- 在 signal-driven portfolio order builder 中增加 metadata-based order request override
- 保持现有默认行为不变
- 不把范围扩到 short / margin / cancel/replace/modify

### Step 3 - 新增 adapter-generated runtime divergence cases

- 通过 legacy trade_function hint path 生成：
  - FOK insufficient-depth divergence
  - limit GTC later-bar-cross divergence
- 将其注册到 shadow registry

### Step 4 - 收口测试与文档

- 更新 portfolio policy tests、CLI shadow tests、suite counts 与文档索引/评估
- 回写实际结果与风险

### Step 5 - 验证与提交

- 跑 targeted unit tests、docs contract、full CLI shadow suite
- 回写验证结果
- 提交保存

---

## 8. 风险与边界

### 当前风险

1. signal-driven order intent bridge 如果设计过宽，容易误把 Phase 4 扩成“通用订单协议”
2. `requested_limit_price` / `requested_time_in_force` 解析必须严格，不能 silently 容忍非法值
3. 新 case 必须保持在 V2 子项目内自洽，不触碰主项目优化线

### 本轮明确不做

1. IOC / DAY buy/sell 全矩阵 adapter-generated closure
2. cancel / replace / modify 的 signal-driven order-intent bridge
3. `Phase 4 forced-closeout / house-rule`
4. production IO / rollout gate

---

## 9. 完成判定

本轮只有在以下条件同时满足时才算完成：

1. signal-driven order builder 已支持最小 order intent metadata override
2. 两条 adapter-generated runtime divergence case 已进入 fixed shadow registry
3. suite summary 已更新到 `88 / 47 / 41`
4. 文档与索引已同步回写
5. 验证已完成并记录
6. 本轮改动已提交保存

---

## 10. 实施进度

- [x] Step 1 已完成：本轮 order-intent runtime bridge 计划已落盘
- [x] Step 2 已完成：`projects/engine_v2/src/engine_v2/portfolio/order_builder.py` 已接通 signal-driven 最小 order intent metadata override
- [x] Step 3 已完成：`projects/engine_v2/src/engine_v2/adapters/cli.py` 已新增两条 adapter-generated runtime divergence case，并补齐 case manifest 的最小 order-intent 输入摘要
- [x] Step 4 已完成：`projects/engine_v2/tests/test_portfolio_policy.py`、`projects/engine_v2/tests/test_cli_shadow.py` 与相关 V2 文档已同步更新
- [x] Step 5 已完成：targeted unit tests、direct harness、docs contract 与 full CLI shadow suite 已跑通

---

## 11. 验证结果

实际执行：

```powershell
python -m pytest projects/engine_v2/tests/test_portfolio_policy.py -q --basetemp projects/engine_v2/manual_pytest_order_intent_policy -p no:cacheprovider
python -m pytest projects/engine_v2/tests/test_legacy_signal_adapter.py -q --basetemp projects/engine_v2/manual_pytest_order_intent_adapter -p no:cacheprovider
python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_order_intent -p no:cacheprovider
$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_order_intent_runtime
python -  # direct harness，顺序执行 registry / 新增两条 case / suite manifest 断言
```

- `python -m pytest projects/engine_v2/tests/test_portfolio_policy.py -q --basetemp projects/engine_v2/manual_pytest_order_intent_policy -p no:cacheprovider` -> `9 passed in 1.05s`
- `python -m pytest projects/engine_v2/tests/test_legacy_signal_adapter.py -q --basetemp projects/engine_v2/manual_pytest_order_intent_adapter -p no:cacheprovider` -> `3 passed in 1.00s`
- `python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_order_intent -p no:cacheprovider` -> `3 passed in 0.10s`
- direct case smoke 已确认：
  - `legacy_next_open_trade_function_fok_insufficient_depth_divergence`：`signal_input_mode = legacy_trade_function`、`signal_count = 1`、`requested_order_type_counts = {"market": 1}`、`requested_time_in_force_counts = {"fok": 1}`、V1 保留 `buy 5 @ 10.0`、V2 `fills = []` 且 `rejections[0].reason_code = fok_expired`
  - `legacy_next_open_trade_function_limit_gtc_later_bar_cross_divergence`：`signal_input_mode = legacy_trade_function`、`signal_count = 1`、`requested_order_type_counts = {"limit": 1}`、`requested_time_in_force_counts = {"gtc": 1}`、`requested_limit_price_count = 1`、V1 于 `2024-01-03` 买入、V2 于 `2024-01-04` 以 `9.5` 成交且 `is_resting_order = true`
- `python -` direct harness（顺序执行 `test_shadow_case_registry_is_stable`、`test_trade_function_fok_insufficient_depth_divergence_freezes_adapter_generated_runtime_rejection`、`test_trade_function_limit_gtc_later_bar_cross_divergence_freezes_adapter_generated_resting_runtime_evidence`、`test_shadow_suite_manifest_summarizes_coverage_contract`）-> `4 targeted validation calls passed`
- `$env:PYTHONPATH=(Resolve-Path "projects/engine_v2/src").Path; python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_order_intent_runtime` -> `shadow_suite_manifest.json` 已稳定落 `case_count = 88`、`comparison_status_counts.verified = 88`、`comparison_type_counts.expected_parity = 47`、`comparison_type_counts.intentional_divergence = 41`、`unexpected_diff_case_count = 0`、`unexpected_diff_total = 0`；并确认 `intentional_divergence_reason_counts.fok_insufficient_depth = 2`、`intentional_divergence_reason_counts.later_bar_gtc_limit_cross = 2`、`coverage_counts.portfolio_shape.single_symbol_fok_insufficient_depth = 2`、`coverage_counts.portfolio_shape.single_symbol_limit_gtc_later_bar_cross = 2`、`coverage_counts.trade_pattern.fok_insufficient_depth = 2`、`coverage_counts.trade_pattern.limit_gtc_later_bar_cross = 2`、`coverage_counts.cash_shape.fok_full_or_kill = 2`、`coverage_counts.cash_shape.full_fill = 60`、`coverage_counts.orderbook_shape.fok_multi_level_ask_depth = 2`、`coverage_counts.orderbook_shape.later_bar_limit_cross = 2`

---

## 12. 当前判断

- fixed shadow 现已不再只是“真实 legacy adapter 输入下能否稳定重建 direction/score”，也开始冻结“真实 legacy adapter 输入下最小 order-intent runtime 语义能否稳定传导”
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前仍不需要重开 `Phase 4`；在 adapter-generated order-intent runtime bridge 已补通后，后续如继续补 fixed shadow，应回到更一般 runtime / portfolio surface 或真实 shadow diff 暴露的新 contract gap，而不是机械补 IOC / DAY 全矩阵变体

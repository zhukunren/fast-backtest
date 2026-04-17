# Engine V2 Shadow Legacy Trade-Function Exact-Order Parity Surface Plan

**文档状态**: completed
**创建日期**: 2026-04-17
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（fixed shadow replace-gate evidence 扩充）

---

## 1. 背景

上一轮 `exact-order run-end carry` 已把 exact-order adapter path 从中途资金消费，一直推进到了 terminal cash split：

- legacy `trade_function(df)` exact-order path 已证明 `requested_quantity` 与 `requested_order_sequence` 可以稳定穿过 adapter；
- 也已证明 exact-order blind spot 不只停在 funding-source、settlement-runtime、mixed-source reentry，中间与 terminal `pending_proceeds` carry 也都能继续稳定暴露；
- exact-order bridge 因此已经不再只证明“能把 order 发出来”，也开始证明“能把 blind spot 一直投影到 run end”。

但当前 exact-order supporting line 仍有一个高 ROI 的结构性缺口：

- 它已经积累了一串 exact-order divergence evidence；
- 却还没有证明 exact-order adapter path 在原本就应该 parity 的 benign surface 上，会不会也继续保持 parity；
- 换句话说，当前 exact-order line 仍更像“只会暴露 divergence 的桥”，还没有被证明成“不会制造伪 diff 的桥”。

---

## 2. 为什么现有边界本身就不对

当前边界的问题，不是 exact-order bridge “已经足够成熟，只差更多 blind spot 数量”，而是它只冻结了 exact-order 的差异面，没有冻结 exact-order 的稳定面。

### 2.1 只冻结 exact-order divergence，不等于 exact-order bridge 已可信

上一轮之前，exact-order line 已经冻结：

- pending-bucket-order；
- settled-cash-precedence；
- settlement-mix；
- settlement-lag-runtime；
- mixed-source reentry；
- run-end carry。

这些都很有价值，但它们回答的是：

- exact-order bridge 是否能把已知 blind spot 投影出来。

它们还没有回答：

- exact-order bridge 会不会在 benign surface 上引入新的伪 diff；
- signal hint -> fixed-order V1 bridge 与 passthrough V2 bridge 会不会只在 divergence case 上“看起来成立”，但在本应 parity 的 exact-order slice 上漂移；
- `requested_quantity / requested_order_sequence` 注入之后，shared path 会不会把原本应该稳定的 same-day proceeds rotation 误伤成 divergence。

如果只冻结 divergence，而不冻结 benign parity surface，就仍然不能证明 exact-order bridge 本身可靠。

### 2.2 现有 benign surface 证据仍偏向 non-exact-order path

现在已经有的 benign surface，主要是：

- legacy adapter-generated hold parity；
- neutral bid/ask round-trip parity；
- single-symbol open-only round-trip parity；
- multi-symbol same-day proceeds round-trip parity；
- multi-symbol rank-competition round-trip parity；
- 以及 exact-order fixed-order multi-order cash-chain partial-fill parity。

但它们回答的仍是：

- generic adapter path 会不会在 benign surface 上制造伪 diff；
- fixed-order exact-order path 会不会在 cash-chain partial-fill parity 上制造伪 diff。

它们还没有回答：

- 当 legacy side 已经隐含 policy-generated exact order stream，而不是 fixed-order 手写 stream 时，same-day proceeds benign surface 是否仍稳定保持 parity。

也就是说，当前还缺一条更接近 exact-order blind-spot family 本身的 benign parity base case。

### 2.3 如果现在停下，exact-order line 仍停在“只会暴露差异，不会证明稳定”

当前 exact-order bridge 已经证明：

- multi-day funding-source blind spot；
- downstream settlement-runtime blind spot；
- later mixed-source consumption blind spot；
- terminal run-end carry blind spot。

如果现在停下，边界会变成：

- exact-order bridge 已经很会暴露问题；
- 但还不能证明它在 benign surface 上不会制造问题；
- exact-order line 仍缺一个更接近 same-day proceeds family 的 parity base case；
- 我们仍无法回答“这个桥到底是在可靠地复现 exact-order contract，还是只是在 divergence family 上看起来有效”。

所以本轮收益最高的动作，是给 exact-order line 补上一条更贴近其 blind-spot family 的 benign parity surface。

---

## 3. 本轮目标

本轮只做一件事：

**把 legacy adapter-generated exact-order runtime，从“只冻结 divergence blind spot”，推进到“也冻结 benign parity surface”。**

---

## 4. 本轮范围

### 4.1 要做

1. 新增 1 个 adapter-generated exact-order parity case：
   - same-day proceeds round-trip parity。
2. 继续复用现有 exact-order hint helper，不重写 quantity / order sequence 注入逻辑。
3. 继续让 repo-local V1 bridge 走 signal-hint -> fixed-order materialization，保持 V1 对照稳定。
4. 更新 tests、suite summary、assessment 与索引文档。

### 4.2 明确不做

- 不顺手再补多个 exact-order parity surface；
- 不改默认 `TopNEqualWeightPortfolioPolicy` 行为；
- 不把 passthrough policy 推到主项目默认入口；
- 不重开 `Phase 4`。

---

## 5. 预期产物

### 5.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 1 个 exact-order same-day proceeds parity shadow case。
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 1 个 case test；
   - 更新 registry / suite summary。

### 5.2 文档

1. 本计划文档回写进度与验证结果；
2. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
4. `projects/engine_v2/docs/README.md`
5. `projects/engine_v2/README.md`
6. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
7. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
8. `docs/README.md`

---

## 6. 实施步骤

### Step 1. 新增 exact-order same-day proceeds parity case

目标：把 benign same-day proceeds rotation 接到 exact-order adapter path 上，并验证 shared bridge 不会制造伪 diff。

完成标准：

- parity case 稳定 `expected_parity + match`；
- case 显式表现 `portfolio_policy_mode = signal_passthrough` 与 `v1_bridge_mode = fixed_orders_from_signal_hints`；
- case 显式冻结 `requested_quantity_count`、`requested_order_sequence_count` 与 same-day proceeds reuse 的最小资金证据。

### Step 2. 更新验证与文档

目标：同步 suite summary、assessment 与索引。

完成标准：

- suite count 从 98 提升到 99；
- expected-parity 从 48 提升到 49；
- `coverage_counts.portfolio_shape.multi_symbol_exact_order_rotation` 从 6 提升到 7；
- `unexpected_diff_case_count = 0`；
- 文档准确记录本轮为何继续补 exact-order parity surface。

---

## 7. 验证计划

### 7.1 目标测试

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "exact_order or same_day_proceeds_round_trip_parity or registry_is_stable or summarizes_coverage_contract" --basetemp projects/engine_v2/manual_pytest_exact_order_parity_surface -p no:cacheprovider
python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_parity_surface -p no:cacheprovider
```

### 7.2 直接 case smoke

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -c "from pathlib import Path; from engine_v2.adapters.cli import run_shadow_case; root = Path('projects/engine_v2/manual_validation_exact_order_parity_surface'); case_id = 'legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity'; artifacts = run_shadow_case(case_id=case_id, engine_mode='v2_shadow', output_root=root / case_id); print(case_id, artifacts.shadow_diff['comparison_type'], artifacts.shadow_diff['unexpected_diff_count'])"
```

### 7.3 全量 suite

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_parity_surface
```

目标结果：

- `case_count = 99`
- `expected_parity = 49`
- `intentional_divergence = 50`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`

---

## 8. 风险与约束

1. 本轮应继续复用现有 exact-order hint bridge，而不是扩张新的 signal DSL。
2. exact-order parity case 必须证明“同一 benign surface 不依赖 `top_n` sizing 也能稳定 parity”，而不是引入语义不同的新 slice。
3. 仍然只推进 V2 supporting line；忽略主项目其它修改与优化线。
4. 环境里已有权限受限 temp 目录，验证仍优先用 targeted pytest + direct smoke + full suite。

---

## 9. 进度记录

- [x] 2026-04-17：制定本轮实施计划，明确 exact-order bridge 当前虽然已覆盖 run-end carry blind spot，但仍未证明 benign surface 也稳定保持 parity。
- [x] Step 1. 新增 exact-order same-day proceeds parity case
- [x] Step 2. 更新验证与文档
- [x] Step 3. 提交保存
- [x] 2026-04-17：新增 `legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity`，并固定 `portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`、`requested_quantity_count = 4`、`requested_order_sequence_count = 4`。
- [x] 2026-04-17：shadow suite summary 已更新到 `case_count = 99`、`expected_parity = 49`、`intentional_divergence = 50`、`unexpected_diff_case_count = 0`、`unexpected_diff_total = 0`。
- [x] 2026-04-17：本轮实现与文档已提交保存 `ac42a1a`（`feat(engine_v2): extend exact-order parity surface shadow`）。

## 10. 实际验证结果

- `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
- 直接 `run_shadow_case(...)` 验证新增 case -> `comparison_type = expected_parity`、`unexpected_diff_count = 0`、`requested_quantity_count = 4`、`requested_order_sequence_count = 4`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_parity_surface` -> `case_count=99`、`expected_parity=49`、`intentional_divergence=50`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
- `python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_parity_surface -p no:cacheprovider` -> `3 passed`
- shadow suite coverage 继续稳定为 `coverage_counts.portfolio_shape.multi_symbol_exact_order_rotation = 7`、`coverage_counts.trade_pattern.round_trip = 18`、`coverage_counts.cash_shape.same_day_proceeds_reuse = 3`、`coverage_counts.orderbook_shape.open_only = 62`
- `projects/engine_v2/tests/test_cli_shadow.py` 的相关目标子集在当前 Windows 环境仍可能于 pytest session finish 阶段触发 `basetemp` 清理 `PermissionError [WinError 5]`；本轮继续以 direct case smoke、full suite manifest assertion、文档契约与语法编译共同覆盖相同 contract

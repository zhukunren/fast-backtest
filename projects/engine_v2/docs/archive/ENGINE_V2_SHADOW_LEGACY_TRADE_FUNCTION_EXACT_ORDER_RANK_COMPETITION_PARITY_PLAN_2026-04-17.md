# Engine V2 Shadow Legacy Trade-Function Exact-Order Rank-Competition Parity Plan

**文档状态**: completed
**创建日期**: 2026-04-17
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（fixed shadow replace-gate evidence 扩充）

---

## 1. 背景

上一轮 `exact-order parity surface` 已把 exact-order adapter path 从“只会暴露 divergence blind spot”，推进到了“也能冻结一条 benign parity surface”：

- legacy `trade_function(df)` exact-order path 已证明 `requested_quantity` 与 `requested_order_sequence` 不只会把 funding / settlement / carry blind spot 投影出来；
- 也已证明同一条 exact-order hint bridge 在 multi-symbol same-day proceeds round-trip base case 上，可以继续保持 `expected_parity + match`；
- exact-order bridge 因此已经不再只是“会暴露 blind spot 的桥”，也开始证明“不会把 benign same-day proceeds surface 误伤成伪 diff 的桥”。

但当前 exact-order supporting line 仍有一个高 ROI 的 benign-surface 缺口：

- 它已经证明 same-day proceeds reuse 这条 benign base case 不会漂移；
- 却还没有证明当 raw frame 里同时存在同日多候选 buy rows、但 exact-order hint 只应保留其中 winner order stream 时，shared hint bridge 会不会把 losing candidate 误泄漏回来；
- 换句话说，当前 exact-order line 还没有冻结“policy-resolved candidate set 已经先被 materialize 成 fixed orders 后，raw frame 里剩余候选行不会重新制造伪 diff”这条 benign surface。

---

## 2. 为什么现有边界本身就不对

当前边界的问题，不是 exact-order bridge “已经有一条 benign parity，就足够可信”，而是它还只证明了一个同家族 base case，不足以证明 hint injection 对未选中候选行也稳定无害。

### 2.1 same-day proceeds parity 不能替代 candidate-leak 边界

上一轮已经补的是：

- policy-generated exact order stream；
- same-day proceeds reuse；
- benign round-trip end state；
- `requested_quantity / requested_order_sequence` 不制造伪 diff。

但 rank-competition benign surface 更一般的问题不是“已选中的 order stream 会不会漂移”，而是：

- raw frame 中未被选中的同日候选行会不会在 hint bridge 后被误重新发射；
- `fixed_orders_from_signal_hints` 与 `signal_passthrough` 会不会只在已选中的 fills 上看起来一致，但在 candidate filtering 边界上重新分叉；
- same-day one-slot competition 这种更接近 policy resolution 边界的 benign slice，会不会在 exact-order path 上重新冒出 BBB 之类本不该成交的 loser candidate。

如果只冻结 same-day proceeds parity，而不冻结 rank-competition parity，就仍然没有证明 exact-order hint bridge 对“未选中候选行”也是稳定无害的。

### 2.2 现有 rank-competition parity 证据仍偏向 non-exact-order adapter path

现在已经有的 rank-competition benign surface，主要是：

- generic multi-symbol rank-competition parity；
- legacy `trade_function(df)` adapter-generated multi-symbol rank-competition parity。

但它们回答的仍是：

- raw signal -> policy selection -> order emission 这条 generic adapter path 会不会制造伪 diff。

它们还没有回答：

- 当 policy selection 已先被 materialize 成 exact-order hints，而 raw frame 里 loser candidate rows 仍留在数据里时，exact-order hint bridge 是否仍只会发出 winner order stream，而不会把 loser candidate 泄漏回 runtime。

也就是说，当前还缺一条更贴近 exact-order hint injection 本身的 rank-competition benign parity base case。

### 2.3 如果现在停下，exact-order benign evidence 仍过于 same-day-proceeds-specific

当前 exact-order bridge 已经证明：

- multi-day funding-source blind spot；
- downstream settlement-runtime blind spot；
- later mixed-source reentry blind spot；
- terminal run-end carry blind spot；
- same-day proceeds benign parity base case。

如果现在停下，边界会变成：

- exact-order bridge 已证明一个 same-day proceeds benign slice 不会漂移；
- 但还不能证明 raw frame 里残留的 losing candidate rows 不会重新泄漏成多余 order；
- exact-order benign evidence 仍停在“已选 order stream 不漂移”，而不是“未选 candidate rows 也不会误伤 runtime”；
- 我们仍无法回答“这条桥到底只是对 same-day proceeds benign，还是对 policy-resolved candidate filtering 也 benign”。

所以本轮收益最高的动作，是给 exact-order line 补上一条带 loser candidate row 的 rank-competition benign parity surface。

---

## 3. 本轮目标

本轮只做一件事：

**把 legacy adapter-generated exact-order runtime，从 only-selected-stream benign parity，推进到 candidate-filter benign parity。**

---

## 4. 本轮范围

### 4.1 要做

1. 新增 1 个 adapter-generated exact-order parity case：
   - multi-symbol rank-competition round-trip parity。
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
   - 新增 1 个 exact-order rank-competition parity shadow case。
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

### Step 1. 新增 exact-order rank-competition parity case

目标：把带 loser candidate row 的 one-slot rank competition 接到 exact-order adapter path 上，并验证 hint bridge 不会把未选中候选泄漏成伪 order。

完成标准：

- parity case 稳定 `expected_parity + match`；
- case 显式表现 `portfolio_policy_mode = signal_passthrough` 与 `v1_bridge_mode = fixed_orders_from_signal_hints`；
- case 显式冻结 `requested_quantity_count`、`requested_order_sequence_count`，并证明 only winner symbol `AAA.SZ` 成交、loser symbol `BBB.SZ` 不会出现在 fills 中。

### Step 2. 更新验证与文档

目标：同步 suite summary、assessment 与索引。

完成标准：

- suite count 从 99 提升到 100；
- expected-parity 从 49 提升到 50；
- `coverage_counts.portfolio_shape.multi_symbol_exact_order_rank_competition` 新增为 1；
- `coverage_counts.trade_pattern.round_trip` 从 18 提升到 19；
- `unexpected_diff_case_count = 0`；
- 文档准确记录本轮为何继续补 exact-order rank-competition parity surface。

---

## 7. 验证计划

### 7.1 目标测试

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "exact_order and rank_competition or registry_is_stable or summarizes_coverage_contract" --basetemp projects/engine_v2/manual_pytest_exact_order_rank_competition -p no:cacheprovider
python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_rank_competition -p no:cacheprovider
```

### 7.2 直接 case smoke

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -c "from pathlib import Path; from engine_v2.adapters.cli import run_shadow_case; root = Path('projects/engine_v2/manual_validation_exact_order_rank_competition'); case_id = 'legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity'; artifacts = run_shadow_case(case_id=case_id, engine_mode='v2_shadow', output_root=root / case_id); print(case_id, artifacts.shadow_diff['comparison_type'], artifacts.shadow_diff['unexpected_diff_count'])"
```

### 7.3 全量 suite

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_rank_competition
```

目标结果：

- `case_count = 100`
- `expected_parity = 50`
- `intentional_divergence = 50`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`

---

## 8. 风险与约束

1. 本轮应继续复用现有 exact-order hint bridge，而不是扩张新的 signal DSL。
2. exact-order parity case 必须证明“未选中 candidate row 不会被 exact-order hint bridge 误泄漏”，而不是只再补一条 end_equity 一样的表面 parity。
3. 仍然只推进 V2 supporting line；忽略主项目其它修改与优化线。
4. 环境里已有权限受限 temp 目录，验证仍优先用 targeted pytest + direct smoke + full suite。

---

## 9. 进度记录

- [x] 2026-04-17：制定本轮实施计划，明确 exact-order bridge 当前虽已覆盖 one-path benign parity，但仍未证明 loser candidate rows 也不会误泄漏回 runtime。
- [x] 2026-04-17：功能与文档主提交已保存：`9ab9478`（`feat(engine_v2): extend exact-order rank-competition shadow`）。
- [x] Step 1. 新增 exact-order rank-competition parity case
- [x] Step 2. 更新验证与文档
- [x] Step 3. 提交保存

## 10. 实际验证结果

- `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过。
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "rank_competition or exact_order or registry_is_stable or summarizes_coverage_contract" --basetemp projects/engine_v2/manual_pytest_exact_order_rank_competition -p no:cacheprovider` -> case 本身通过，但当前 Windows 环境仍会在 pytest session finish 阶段触发 `PermissionError: [WinError 5]`，因此不作为本轮唯一验收依据。
- 直接 case smoke：`legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity` -> `comparison_type = expected_parity`、`unexpected_diff_count = 0`、`signal_count = 2`、`requested_quantity_count = 2`、`requested_order_sequence_count = 2`、`directions = [buy, sell]`、`fills = [AAA.SZ, AAA.SZ]`。
- 全量 suite：`python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_rank_competition` -> `case_count = 100`、`expected_parity = 50`、`intentional_divergence = 50`、`coverage_counts.portfolio_shape.multi_symbol_exact_order_rank_competition = 1`、`coverage_counts.trade_pattern.round_trip = 19`、`coverage_counts.cash_shape.full_fill = 61`、`coverage_counts.orderbook_shape.open_only = 63`、`unexpected_diff_case_count = 0`、`unexpected_diff_total = 0`。
- 文档契约：`python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_rank_competition -p no:cacheprovider` -> `3 passed`。

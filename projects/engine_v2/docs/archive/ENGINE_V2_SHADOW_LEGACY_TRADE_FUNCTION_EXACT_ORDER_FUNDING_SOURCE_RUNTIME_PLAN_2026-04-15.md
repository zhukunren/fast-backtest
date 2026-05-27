# Engine V2 Shadow Legacy Trade-Function Exact-Order Funding-Source Runtime Plan

**文档状态**: completed
**创建日期**: 2026-04-15
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（fixed shadow replace-gate evidence 扩充）

---

## 1. 背景

上一轮 `trade_function multi-order runtime` 已把一个关键边界补平：

- legacy `trade_function(df)` 不再只证明 `direction/score` 或最小 `order_type/tif/limit_price` 能穿过 adapter；
- 也开始证明 `requested_quantity` 能穿过 adapter，并在 V2 侧形成 exact-order runtime；
- same-day multi-order cash-chain parity 与 funding-chain divergence 已能走 real legacy adapter path。

但这条 supporting line 现在还停在“同一 execution day 的 exact-order continuity”。

也就是说，当前 exact-order bridge 只回答了：

- earlier order 改写后的 funding state，会不会被 same-day later order 继承。

它还没有回答：

- 当 funding source 不再只是 same-day residual，而是跨日期累积的多个 pending bucket 时，exact-order adapter path 会不会仍保持 release-date consumption order；
- 当 funding source 同时包含 `settled_cash + pending_proceeds` 时，exact-order adapter path 会不会仍先消费 settled cash，再保留较新的 pending bucket。

---

## 2. 为什么现有边界本身就不对

当前边界的问题不是“缺两个 case”这么简单，而是 exact-order supporting line 仍然只覆盖了 funding-path 的第一层。

### 2.1 same-day chain 不是 funding-source runtime 的闭环

上一轮补的是：

- second later order 是否继承 first later order 改写后的 state；
- same-day multi-order chain 会不会退化回 aggregate buying-power 视角。

但 funding-source runtime 更一般的问题并不止于 same-day continuity，还包括：

- stacked pending buckets 的 release-date ordering；
- partial mixed-source consumption 的 source precedence；
- settlement timing 如何把这些差异投影到后续 ledger row。

如果 exact-order bridge 只补到 same-day continuity，就还是停留在 runtime surface 的局部。

### 2.2 现有 legacy adapter 证据仍偏向 `top_n` policy-generated path

这两类 blind spot 现在虽然已经有 legacy `trade_function(df)` adapter-generated evidence，但它们仍主要建立在：

- `LegacySignalAdapter` 重建 signal；
- `TopNEqualWeightPortfolioPolicy` 再根据 score / slot / budget 生成订单。

这条路径回答的是“policy-generated funding-source blind spot 是否稳定”。

它还没有回答：

- 如果 legacy side 已经隐含了 exact order stream，而不是把 order emission 留给 top_n sizing，source-precedence / bucket-order blind spot 是否仍稳定成立。

### 2.3 exact-order bridge 如果不继续推进，就会卡在半对半错的边界

上一轮已经证明：

- exact quantity 能穿过 adapter；
- same-day multi-order runtime 能走 exact-order bridge。

如果现在停下，边界会变成：

- exact-order bridge 只覆盖同日链路；
- 更一般 multi-day funding-source runtime 仍只有 `top_n` policy-generated 证据；
- 我们仍无法回答“blind spot 到底依赖 top_n policy，还是只是更一般的 exact-order portfolio/runtime contract”。

所以本轮收益最高的动作，是把 exact-order bridge 从 same-day continuity 再推进到更一般的 funding-source runtime surface。

---

## 3. 本轮目标

本轮只做一件事：

**把 legacy adapter-generated exact-order runtime，从 same-day funding chain，推进到 multi-day funding-source blind spot。**

---

## 4. 本轮范围

### 4.1 要做

1. 新增一个 helper，把现有 policy-generated shadow case materialize 成 exact-order hint frame：
   - 从 base case 先 materialize 出真实 order stream；
   - 把 `requested_quantity / requested_order_type / requested_time_in_force / requested_limit_price / requested_reason` 回填进 legacy hint frame；
   - 再用 `SignalPassthroughPortfolioPolicy` 走 real legacy trade-function exact-order path。
2. 新增 2 个 adapter-generated exact-order funding-source runtime case：
   - pending-bucket release-order divergence；
   - settled-cash precedence divergence。
3. 让 repo-local V1 bridge 继续走 signal-hint -> fixed-order materialization，保持 V1 对照稳定。
4. 更新 tests、suite summary、assessment 与索引文档。

### 4.2 明确不做

- 不继续机械补 settlement-mix / mixed-source reentry / run-end carry 全套 exact-order 镜像；
- 不改默认 `TopNEqualWeightPortfolioPolicy` 行为；
- 不把 passthrough policy 推到主项目默认入口；
- 不重开 `Phase 4`。

---

## 5. 预期产物

### 5.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 policy-generated case -> exact-order legacy hint frame helper；
   - 新增 2 个 shadow case。
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 2 个 case tests；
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

### Step 1. 补 policy-generated -> exact-order hint helper

目标：把已有 multi-symbol portfolio/runtime case 自动投影成 exact-order legacy hint frame，而不是手工重写每条 quantity。

完成标准：

- helper 能从 base case materialize orders；
- 能把 `requested_quantity` 与已有 `requested_*` metadata 回填进 legacy hint frame；
- 不改 base case 原有行为。

### Step 2. 新增 2 个 exact-order funding-source runtime case

目标：把更一般的 funding-source blind spot 接到 exact-order adapter path 上。

完成标准：

- `pending_bucket_order` case 稳定 `intentional_divergence + verified`；
- `settled_cash_precedence` case 稳定 `intentional_divergence + verified`；
- 两个 case 都显式表现 `portfolio_policy_mode = signal_passthrough` 与 `v1_bridge_mode = fixed_orders_from_signal_hints`。

### Step 3. 更新验证与文档

目标：同步 suite summary、assessment 与索引。

完成标准：

- suite count 从 92 提升到 94；
- intentional-divergence 从 44 提升到 46；
- `unexpected_diff_case_count = 0`；
- 文档准确记录本轮为何继续补这两个 blind spot。

---

## 7. 验证计划

### 7.1 目标测试

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "pending_bucket_order or settled_cash_precedence or registry_is_stable or summarizes_coverage_contract" --basetemp projects/engine_v2/manual_pytest_exact_order_funding_source -p no:cacheprovider
python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_funding_source -p no:cacheprovider
```

### 7.2 直接 case smoke

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -c "from pathlib import Path; from engine_v2.adapters.cli import run_shadow_case; root = Path('projects/engine_v2/manual_validation_exact_order_funding_source'); cases = ('legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence', 'legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence');
for case_id in cases:
    artifacts = run_shadow_case(case_id=case_id, engine_mode='v2_shadow', output_root=root / case_id)
    print(case_id, artifacts.shadow_diff['comparison_type'], artifacts.shadow_diff['unexpected_diff_count'])"
```

### 7.3 全量 suite

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_funding_source
```

目标结果：

- `case_count = 94`
- `expected_parity = 48`
- `intentional_divergence = 46`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`

---

## 8. 风险与约束

1. helper 必须保持 repo-local shadow diagnostics 定位，不能演变成生产级 signal DSL。 
2. exact-order variant 必须证明“同一 blind spot 不依赖 top_n sizing 也成立”，而不是引入一条语义不同的新 case。 
3. 仍然只推进 V2 supporting line；忽略主项目其它修改与优化线。 
4. 环境里已有权限受限 temp 目录，验证仍优先用 targeted pytest + direct smoke + full suite。 

---

## 9. 进度记录

- [x] 2026-04-15：制定本轮实施计划，明确 exact-order bridge 当前仍只覆盖 same-day continuity 的边界问题。
- [x] Step 1. 补 policy-generated -> exact-order hint helper
- [x] Step 2. 新增 2 个 exact-order funding-source runtime case
- [x] Step 3. 更新验证与文档
- [x] 2026-04-15：`SignalPassthroughPortfolioPolicy` 现支持按 `requested_order_sequence` 排序，并把 `requested_order_sequence` 回写进 materialized order metadata；shadow CLI 现也新增 shared helper，把 policy-generated case materialize 后反向注入 `legacy_order_sequence_hint / legacy_requested_quantity_hint / legacy_order_type_hint / legacy_time_in_force_hint / legacy_reason_hint`。
- [x] 2026-04-15：新增 `legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence` 与 `legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence`，并把两者都固定为 `portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`、`requested_quantity_count = 6`、`requested_order_sequence_count = 6`。
- [x] 2026-04-15：shadow suite summary 已更新到 `case_count = 94`、`expected_parity = 48`、`intentional_divergence = 46`、`unexpected_diff_case_count = 0`、`unexpected_diff_total = 0`。
- [x] Step 4. 提交保存

## 10. 实际验证结果

- `python -m pytest projects/engine_v2/tests/test_portfolio_policy.py -q --basetemp projects/engine_v2/manual_pytest_passthrough_portfolio -p no:cacheprovider` -> `11 passed`
- `python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_funding_source -p no:cacheprovider` -> `3 passed`
- 直接 `run_shadow_case(...)` 验证两条新增 case -> 两者都返回 `comparison_type = intentional_divergence` 且 `unexpected_diff_count = 0`
- `run_shadow_suite(engine_mode='v2_shadow')` -> `case_count=94`、`expected_parity=48`、`intentional_divergence=46`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
- `projects/engine_v2/tests/test_cli_shadow.py` 目标子集在当前 Windows 环境仍会于 pytest session finish 阶段触发 `basetemp` 清理 `PermissionError [WinError 5]`；本轮因此用 direct case smoke、full suite manifest 断言和语法编译共同覆盖相同 contract，而不是把该环境清理噪声误判成 case 失败

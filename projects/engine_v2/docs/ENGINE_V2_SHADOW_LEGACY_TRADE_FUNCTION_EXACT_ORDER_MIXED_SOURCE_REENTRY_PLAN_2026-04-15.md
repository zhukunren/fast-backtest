# Engine V2 Shadow Legacy Trade-Function Exact-Order Mixed-Source Reentry Plan

**文档状态**: completed
**创建日期**: 2026-04-15
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（fixed shadow replace-gate evidence 扩充）

---

## 1. 背景

上一轮 `exact-order settlement runtime` 已把 exact-order adapter path 从 fill-time funding source，一直推进到了 downstream settlement projection：

- legacy `trade_function(df)` exact-order path 已证明 `requested_quantity` 与 `requested_order_sequence` 不只是能穿过 adapter；
- 也已证明 partial-reuse settlement mix 与 settlement-lag carry blind spot，能继续投影到后续 ledger row；
- exact-order bridge 因此已经不再只证明 same-day continuity，也不再只证明 fill metadata。 

但当前 exact-order supporting line 仍有一个高 ROI 缺口：

- 它已经证明 older bucket 会 settle、newer bucket 会继续 pending；
- 也已经证明 intermediate mixed row 会显式表现为 `cash > 0 + pending_proceeds > 0`；
- 却还没有证明 exact-order adapter path 上，后续 reentry buy 是否会真实消费这组 mixed source，并把 blind spot 从 “mixed row 存在” 再推进到 “mixed source 被 later buy 消费”。

---

## 2. 为什么现有边界本身就不对

当前边界的问题，不是 exact-order bridge “只差最后一个装饰 case”，而是它仍然停在 mixed funding state 的静态观测，而不是 mixed funding state 的动态消费。

### 2.1 mixed runtime row 不等于 mixed-source reentry 已闭环

上一轮已经补的是：

- partial reuse 之后 older bucket settle 成 cash；
- newer bucket 仍保留在 `pending_proceeds`；
- intermediate ledger row 显式暴露 mixed `cash + pending_proceeds`；
- 更晚 settlement 日还能重新 convergence。

但 mixed-source blind spot 更一般的问题不是“这行 mixed row 在不在”，而是：

- later buy 是否真的同时消费 `settled_cash + pending_proceeds`；
- `buying_power_before` 是否仍表现为两者之和；
- mixed row 是否只是瞬时中间态，还是能继续驱动 downstream order funding path；
- exact-order bridge 会不会在真正 reentry 时退化回 aggregate buying-power 或单一 source 视角。

如果只冻结 mixed row，而不冻结后续 reentry consumption，就仍然没有把 mixed-source blind spot 闭环。

### 2.2 现有 mixed-source reentry 证据仍偏向 non-exact-order path

`same_day_proceeds_partial_reuse_mixed_source_reentry` 现在已经有：

- policy-generated top_n path 证据；
- legacy `trade_function(df)` adapter-generated path 证据。

但这两条路径回答的仍是：

- blind spot 在 top_n sizing 或 generic adapter emission 下会不会出现。

它们还没有回答：

- 如果 legacy side 已经隐含 exact order stream，而不是把 later buy 的 sizing / ordering 留给 `TopNEqualWeightPortfolioPolicy`，mixed-source reentry blind spot 是否仍稳定成立。

也就是说，当前 exact-order bridge 仍没有回答“mixed source 不只是会被看见，还会不会被 later buy 真正消费”。

### 2.3 如果现在停下，exact-order supporting line 仍停在“看见 mixed row，但没证明 reentry”

当前 exact-order bridge 已经证明：

- same-day exact-order continuity；
- multi-day funding-source blind spot；
- settlement-mix intermediate row；
- settlement-lag carry / convergence。

如果现在停下，边界会变成：

- exact-order bridge 已能证明 mixed state 的存在；
- 但还不能证明 later buy 会不会消费 mixed state；
- mixed-source reentry 仍只有 non-exact-order 或 generic adapter-generated 证据；
- 我们仍无法回答“exact-order bridge 到底只是把 mixed state 投影出来，还是已经足以把 mixed state 继续带入 later funding action”。

所以本轮收益最高的动作，是把 exact-order bridge 从 settlement-runtime blind spot，再推进到 mixed-source reentry blind spot。

---

## 3. 本轮目标

本轮只做一件事：

**把 legacy adapter-generated exact-order runtime，从 settlement-runtime blind spot，推进到 mixed-source reentry blind spot。**

---

## 4. 本轮范围

### 4.1 要做

1. 新增 1 个 adapter-generated exact-order mixed-source reentry case：
   - partial-reuse mixed row 之后的 later CCC buy，同时消费 `settled_cash + pending_proceeds` 的 divergence。
2. 继续复用现有 exact-order hint helper，不重写 quantity / order sequence 注入逻辑。
3. 继续让 repo-local V1 bridge 走 signal-hint -> fixed-order materialization，保持 V1 对照稳定。
4. 更新 tests、suite summary、assessment 与索引文档。

### 4.2 明确不做

- 不顺手补 exact-order run-end carry；
- 不改默认 `TopNEqualWeightPortfolioPolicy` 行为；
- 不把 passthrough policy 推到主项目默认入口；
- 不重开 `Phase 4`。

---

## 5. 预期产物

### 5.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 1 个 exact-order mixed-source reentry shadow case。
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

### Step 1. 新增 exact-order mixed-source reentry case

目标：把 later reentry buy 对 mixed `settled_cash + pending_proceeds` 的真实消费接到 exact-order adapter path 上。

完成标准：

- mixed-source reentry case 稳定 `intentional_divergence + verified`；
- case 显式表现 `portfolio_policy_mode = signal_passthrough` 与 `v1_bridge_mode = fixed_orders_from_signal_hints`；
- case 显式冻结 later reentry buy 的 `settled_cash_before / pending_proceeds_before / buying_power_before` 与消费后的 source 清空结果。

### Step 2. 更新验证与文档

目标：同步 suite summary、assessment 与索引。

完成标准：

- suite count 从 96 提升到 97；
- intentional-divergence 从 48 提升到 49；
- `same_day_proceeds_partial_reuse_mixed_source_reentry` 相关 coverage / reason count 从 2 提升到 3；
- `unexpected_diff_case_count = 0`；
- 文档准确记录本轮为何继续补 mixed-source reentry blind spot。

---

## 7. 验证计划

### 7.1 目标测试

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "mixed_source_reentry or registry_is_stable or summarizes_coverage_contract" --basetemp projects/engine_v2/manual_pytest_exact_order_mixed_source_reentry -p no:cacheprovider
python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_mixed_source_reentry -p no:cacheprovider
```

### 7.2 直接 case smoke

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -c "from pathlib import Path; from engine_v2.adapters.cli import run_shadow_case; root = Path('projects/engine_v2/manual_validation_exact_order_mixed_source_reentry'); case_id = 'legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence'; artifacts = run_shadow_case(case_id=case_id, engine_mode='v2_shadow', output_root=root / case_id); print(case_id, artifacts.shadow_diff['comparison_type'], artifacts.shadow_diff['unexpected_diff_count'])"
```

### 7.3 全量 suite

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_mixed_source_reentry
```

目标结果：

- `case_count = 97`
- `expected_parity = 48`
- `intentional_divergence = 49`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`

---

## 8. 风险与约束

1. 本轮应继续复用现有 exact-order hint bridge，而不是扩张新的 signal DSL。
2. exact-order variant 必须证明“同一 mixed-source blind spot 不依赖 `top_n` sizing 也成立”，而不是引入一条语义不同的新 case。
3. 仍然只推进 V2 supporting line；忽略主项目其它修改与优化线。
4. 环境里已有权限受限 temp 目录，验证仍优先用 targeted pytest + direct smoke + full suite。

---

## 9. 进度记录

- [x] 2026-04-15：制定本轮实施计划，明确 exact-order bridge 当前虽然已覆盖 settlement runtime，但仍未闭环到 mixed-source reentry blind spot。
- [x] Step 1. 新增 exact-order mixed-source reentry case
- [x] Step 2. 更新验证与文档
- [x] Step 3. 提交保存
- [x] 2026-04-17：本轮文档回写已完成，并已提交保存 `bd05749`（`docs(engine_v2): finalize mixed-source reentry round`）。
- [x] 2026-04-17：新增 `legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence`，并固定 `portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`、`requested_quantity_count = 6`、`requested_order_sequence_count = 6`。
- [x] 2026-04-17：shadow suite summary 已更新到 `case_count = 97`、`expected_parity = 48`、`intentional_divergence = 49`、`unexpected_diff_case_count = 0`、`unexpected_diff_total = 0`。

## 10. 实际验证结果

- `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
- 直接 `run_shadow_case(...)` 验证新增 case -> `comparison_type = intentional_divergence`、`unexpected_diff_count = 0`
- `run_shadow_suite(engine_mode='v2_shadow')` -> `case_count=97`、`expected_parity=48`、`intentional_divergence=49`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
- `python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_mixed_source_reentry -p no:cacheprovider` -> `3 passed`
- `projects/engine_v2/tests/test_cli_shadow.py` 的相关目标子集在当前 Windows 环境仍可能于 pytest session finish 阶段触发 `basetemp` 清理 `PermissionError [WinError 5]`；本轮继续以 direct case smoke、full suite manifest assertion 与语法编译共同覆盖相同 contract

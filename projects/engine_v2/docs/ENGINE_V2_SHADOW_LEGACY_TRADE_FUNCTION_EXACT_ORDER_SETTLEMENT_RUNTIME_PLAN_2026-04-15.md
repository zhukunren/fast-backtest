# Engine V2 Shadow Legacy Trade-Function Exact-Order Settlement Runtime Plan

**文档状态**: completed
**创建日期**: 2026-04-15
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（fixed shadow replace-gate evidence 扩充）

---

## 1. 背景

上一轮 `exact-order funding-source runtime` 已把一个关键 blind spot 补平：

- legacy `trade_function(df)` exact-order path 已不再只证明 `requested_quantity` 能穿过 adapter；
- 也已证明 `requested_order_sequence` 能稳定驱动 exact-order emission ordering；
- pending-bucket release-order 与 settled-cash precedence 两类 funding-source blind spot，现都能走 real legacy adapter exact-order path。

但这条 supporting line 现在仍停在“fill-time funding-source blind spot 已稳定”。

也就是说，当前 exact-order bridge 已经回答了：

- later buy 在 fill 时刻会不会看到正确的 `settled_cash / pending_proceeds / buying_power`；
- multiple pending buckets 会不会按 release-date 顺序被消费；
- mixed-source partial consumption 会不会先吃 settled cash。

它还没有回答：

- exact-order adapter path 经过 settlement lag 之后，会不会仍把 blind spot 投影到后续 ledger row；
- partial reuse 之后的 intermediate mixed row，是否仍会表现为 `cash > 0 + pending_proceeds > 0`；
- 这些 blind spot 是否仍然不依赖 `top_n` sizing，而只是更一般的 exact-order settlement/runtime contract。

---

## 2. 为什么现有边界本身就不对

当前边界的问题，不是 exact-order bridge “已经够用了，只差文档补充”，而是它仍然停在 funding-source blind spot 的前半程。

### 2.1 fill-time 正确，不等于 settlement runtime 已闭环

上一轮补的是：

- later buy 之前的 funding source 长什么样；
- later buy 消费之后的 source precedence 是否正确。

但 runtime blind spot 的一般性并不只在 fill metadata，还包括：

- older bucket 什么时候真正 settle 成 cash；
- newer bucket 什么时候仍必须保持在 `pending_proceeds`；
- intermediate ledger row 是否会暴露 mixed `cash + pending_proceeds`；
- 最终 convergence 之前，中间行是否会继续显式携带 divergence。

如果 exact-order bridge 只冻结 fill-time source precedence，就还是没有把 blind spot 的 settlement 投影闭环。

### 2.2 现有 downstream runtime evidence 仍偏向非 exact-order path

`settlement_lag_runtime` 与 `settlement_mix` 现在虽然已经有：

- fixed-order path 证据；
- policy-generated path 证据；
- legacy `trade_function(df)` adapter-generated path 证据。

但它们仍没有回答：

- 当 legacy side 已经隐含 exact order stream，而不是把 order emission 留给 `TopNEqualWeightPortfolioPolicy` 时，settlement-runtime blind spot 是否仍稳定成立。

也就是说，当前 exact-order bridge 虽已补上 funding source，却还没继续补到 settlement projection。

### 2.3 如果现在停下，exact-order supporting line 仍会停在“半程”

现在已经证明：

- exact quantity 能穿过 adapter；
- exact order sequence 能穿过 adapter；
- fill-time funding source blind spot 不依赖 `top_n` sizing。

如果现在停下，边界会变成：

- exact-order bridge 只冻结 fill-time source contract；
- downstream ledger runtime blind spot 仍只有 non-exact-order 或 generic adapter-generated 证据；
- 我们仍无法回答“exact-order bridge 到底只是把 order 发出来，还是已经足以把 blind spot 一直投影到 settlement runtime”。

所以本轮收益最高的动作，是把 exact-order bridge 从 fill-time funding-source blind spot，再推进到 settlement-runtime blind spot。

---

## 3. 本轮目标

本轮只做一件事：

**把 legacy adapter-generated exact-order runtime，从 funding-source blind spot，推进到 settlement-runtime blind spot。**

---

## 4. 本轮范围

### 4.1 要做

1. 新增 2 个 adapter-generated exact-order settlement-runtime case：
   - settlement-lag carry / later convergence divergence；
   - settlement-mix intermediate-row divergence。
2. 继续复用上一轮 exact-order hint helper，不重写 quantity / order sequence 注入逻辑。
3. 继续让 repo-local V1 bridge 走 signal-hint -> fixed-order materialization，保持 V1 对照稳定。
4. 更新 tests、suite summary、assessment 与索引文档。

### 4.2 明确不做

- 不继续机械补 mixed-source reentry / run-end carry 全套 exact-order 镜像；
- 不改默认 `TopNEqualWeightPortfolioPolicy` 行为；
- 不把 passthrough policy 推到主项目默认入口；
- 不重开 `Phase 4`。

---

## 5. 预期产物

### 5.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 2 个 exact-order settlement-runtime shadow case。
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

### Step 1. 新增 2 个 exact-order settlement-runtime case

目标：把 downstream ledger runtime blind spot 接到 exact-order adapter path 上。

完成标准：

- `settlement_lag_runtime` case 稳定 `intentional_divergence + verified`；
- `settlement_mix` case 稳定 `intentional_divergence + verified`；
- 两个 case 都显式表现 `portfolio_policy_mode = signal_passthrough` 与 `v1_bridge_mode = fixed_orders_from_signal_hints`。

### Step 2. 更新验证与文档

目标：同步 suite summary、assessment 与索引。

完成标准：

- suite count 从 94 提升到 96；
- intentional-divergence 从 46 提升到 48；
- `unexpected_diff_case_count = 0`；
- 文档准确记录本轮为何继续补 settlement-runtime blind spot。

---

## 7. 验证计划

### 7.1 目标测试

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "settlement_lag_runtime or settlement_mix or registry_is_stable or summarizes_coverage_contract" --basetemp projects/engine_v2/manual_pytest_exact_order_settlement_runtime -p no:cacheprovider
python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_settlement_runtime -p no:cacheprovider
```

### 7.2 直接 case smoke

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -c "from pathlib import Path; from engine_v2.adapters.cli import run_shadow_case; root = Path('projects/engine_v2/manual_validation_exact_order_settlement_runtime'); cases = ('legacy_next_open_trade_function_exact_order_same_day_proceeds_settlement_lag_runtime_divergence', 'legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settlement_mix_divergence');
for case_id in cases:
    artifacts = run_shadow_case(case_id=case_id, engine_mode='v2_shadow', output_root=root / case_id)
    print(case_id, artifacts.shadow_diff['comparison_type'], artifacts.shadow_diff['unexpected_diff_count'])"
```

### 7.3 全量 suite

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_settlement_runtime
```

目标结果：

- `case_count = 96`
- `expected_parity = 48`
- `intentional_divergence = 48`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`

---

## 8. 风险与约束

1. 本轮应继续复用上一轮 exact-order hint bridge，而不是扩张新的 signal DSL。
2. exact-order variant 必须证明“同一 settlement blind spot 不依赖 `top_n` sizing 也成立”，而不是引入一条语义不同的新 case。
3. 仍然只推进 V2 supporting line；忽略主项目其它修改与优化线。
4. 环境里已有权限受限 temp 目录，验证仍优先用 targeted pytest + direct smoke + full suite。

---

## 9. 进度记录

- [x] 2026-04-15：制定本轮实施计划，明确 exact-order bridge 当前仍停在 fill-time funding-source blind spot，而未闭环到 settlement-runtime blind spot。
- [x] Step 1. 新增 2 个 exact-order settlement-runtime case
- [x] Step 2. 更新验证与文档
- [x] 2026-04-15：新增 `legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settlement_mix_divergence` 与 `legacy_next_open_trade_function_exact_order_same_day_proceeds_settlement_lag_runtime_divergence`，并把两者都固定为 `portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`、`requested_quantity_count = 4`、`requested_order_sequence_count = 4`。
- [x] 2026-04-15：shadow suite summary 已更新到 `case_count = 96`、`expected_parity = 48`、`intentional_divergence = 48`、`unexpected_diff_case_count = 0`、`unexpected_diff_total = 0`。
- [x] Step 3. 提交保存

## 10. 实际验证结果

- 直接 `run_shadow_case(...)` 验证两条新增 case -> 两者都返回 `comparison_type = intentional_divergence` 且 `unexpected_diff_count = 0`
- `run_shadow_suite(engine_mode='v2_shadow')` -> `case_count=96`、`expected_parity=48`、`intentional_divergence=48`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
- `python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_settlement_runtime -p no:cacheprovider` -> `3 passed`
- `projects/engine_v2/tests/test_cli_shadow.py` 的目标子集在当前 Windows 环境仍可能于 pytest session finish 阶段触发 `basetemp` 清理 `PermissionError [WinError 5]`；本轮仍以 direct case smoke、full suite manifest 断言和语法编译共同覆盖相同 contract，而不是把该环境清理噪声误判成 case 失败

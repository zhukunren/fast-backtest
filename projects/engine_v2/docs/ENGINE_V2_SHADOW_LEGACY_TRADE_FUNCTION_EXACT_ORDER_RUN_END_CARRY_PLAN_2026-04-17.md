# Engine V2 Shadow Legacy Trade-Function Exact-Order Run-End Carry Plan

**文档状态**: completed
**创建日期**: 2026-04-17
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（fixed shadow replace-gate evidence 扩充）

---

## 1. 背景

上一轮 `exact-order mixed-source reentry` 已把 exact-order adapter path 从“看见 mixed `cash + pending_proceeds`”推进到了“later buy 真正消费 mixed source”：

- legacy `trade_function(df)` exact-order path 已证明 `requested_quantity` 与 `requested_order_sequence` 可以稳定穿过 adapter；
- 也已证明 partial-reuse 之后的 later CCC buy，会真实消费 `settled_cash + pending_proceeds`；
- exact-order bridge 因此已经不再只证明 same-day continuity、multi-day funding-source 或 settlement projection，也开始证明 downstream mixed-source consumption。

但当前 exact-order supporting line 仍有一个紧邻且高 ROI 的缺口：

- 它已经证明 reentry buy 之前会看到正确的 mixed source；
- 也已经证明 reentry buy 会把 mixed source 真实消费掉；
- 却还没有证明 exact-order adapter path 在最后一笔 sell 结束后，会不会仍把 terminal proceeds 留在 `pending_proceeds`、让 run-end `cash = 0 + pending_proceeds > 0 + buying_power > 0` 的 blind spot 继续成立。

---

## 2. 为什么现有边界本身就不对

当前边界的问题，不是 exact-order bridge “已经够完整，只差一个尾巴”，而是它仍然停在终态之前一拍：证明了后续资金如何被消费，但还没有证明 terminal carry 如何收尾。

### 2.1 mixed-source reentry 已闭环，不等于 terminal carry 已闭环

上一轮已经补的是：

- older bucket settle 成 cash；
- newer bucket 保持为 `pending_proceeds`；
- later buy 真实消费 `settled_cash + pending_proceeds`；
- mixed source 在买后被一起清空。

但 run-end carry 更一般的问题不是“later buy 前后 source 对不对”，而是：

- final sell 之后 proceeds 是否仍保留在 `pending_proceeds`；
- run-end `cash / available_cash / buying_power` 是否仍稳定表现为 cash split；
- exact-order bridge 会不会在 terminal row 退化回“看起来像 V1 settled cash”的聚合结果；
- blind spot 是否只在中间资金链条里成立，而在真正 run end 被 exact-order 路径意外抹平。

如果只冻结 mixed-source reentry，而不冻结 terminal carry，就仍然没有把 exact-order cash-runtime blind spot 闭环。

### 2.2 现有 run-end carry 证据仍偏向 non-exact-order path

`same_day_proceeds_run_end_carry` 现在已经有：

- policy-generated top_n path 证据；
- legacy `trade_function(df)` adapter-generated path 证据。

但这两条路径回答的仍是：

- blind spot 在 top_n sizing 或 generic adapter emission 下会不会出现。

它们还没有回答：

- 如果 legacy side 已经隐含 exact order stream，而不是把最后这段 order emission 留给 `TopNEqualWeightPortfolioPolicy`，run-end carry blind spot 是否仍稳定成立。

也就是说，当前 exact-order bridge 仍没有回答“exact-order path 不只是能重建资金消费过程，还会不会把 terminal carry 一直带到最后一行 ledger”。

### 2.3 如果现在停下，exact-order supporting line 仍停在“中途闭环，终态未闭环”

当前 exact-order bridge 已经证明：

- same-day exact-order continuity；
- multi-day funding-source blind spot；
- settlement-runtime blind spot；
- mixed-source reentry blind spot。

如果现在停下，边界会变成：

- exact-order bridge 已能证明中间资金链是对的；
- 但还不能证明 terminal cash split 会不会继续保留下来；
- run-end carry 仍只有 non-exact-order 或 generic adapter-generated 证据；
- 我们仍无法回答“exact-order bridge 到底只是把过程投影出来，还是已经足以把 blind spot 一直投影到 run end”。

所以本轮收益最高的动作，是把 exact-order bridge 从 mixed-source reentry blind spot，再推进到 terminal run-end carry blind spot。

---

## 3. 本轮目标

本轮只做一件事：

**把 legacy adapter-generated exact-order runtime，从 mixed-source reentry blind spot，推进到 run-end carry blind spot。**

---

## 4. 本轮范围

### 4.1 要做

1. 新增 1 个 adapter-generated exact-order run-end carry case：
   - final BBB sell 之后 proceeds 保留在 `pending_proceeds`，run-end 继续表现为 `cash = 0 + pending_proceeds > 0 + buying_power > 0` 的 divergence。
2. 继续复用现有 exact-order hint helper，不重写 quantity / order sequence 注入逻辑。
3. 继续让 repo-local V1 bridge 走 signal-hint -> fixed-order materialization，保持 V1 对照稳定。
4. 更新 tests、suite summary、assessment 与索引文档。

### 4.2 明确不做

- 不顺手补新的 exact-order parity surface；
- 不改默认 `TopNEqualWeightPortfolioPolicy` 行为；
- 不把 passthrough policy 推到主项目默认入口；
- 不重开 `Phase 4`。

---

## 5. 预期产物

### 5.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 1 个 exact-order run-end carry shadow case。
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

### Step 1. 新增 exact-order run-end carry case

目标：把 final sell 之后的 terminal `pending_proceeds` carry 接到 exact-order adapter path 上。

完成标准：

- run-end carry case 稳定 `intentional_divergence + verified`；
- case 显式表现 `portfolio_policy_mode = signal_passthrough` 与 `v1_bridge_mode = fixed_orders_from_signal_hints`；
- case 显式冻结 final ledger row 的 `cash / pending_proceeds / available_cash / buying_power` split。

### Step 2. 更新验证与文档

目标：同步 suite summary、assessment 与索引。

完成标准：

- suite count 从 97 提升到 98；
- intentional-divergence 从 49 提升到 50；
- `same_day_proceeds_run_end_carry` 相关 coverage / reason count 从 2 提升到 3；
- `unexpected_diff_case_count = 0`；
- 文档准确记录本轮为何继续补 run-end carry blind spot。

---

## 7. 验证计划

### 7.1 目标测试

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "run_end_carry or registry_is_stable or summarizes_coverage_contract" --basetemp projects/engine_v2/manual_pytest_exact_order_run_end_carry -p no:cacheprovider
python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_run_end_carry -p no:cacheprovider
```

### 7.2 直接 case smoke

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -c "from pathlib import Path; from engine_v2.adapters.cli import run_shadow_case; root = Path('projects/engine_v2/manual_validation_exact_order_run_end_carry'); case_id = 'legacy_next_open_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence'; artifacts = run_shadow_case(case_id=case_id, engine_mode='v2_shadow', output_root=root / case_id); print(case_id, artifacts.shadow_diff['comparison_type'], artifacts.shadow_diff['unexpected_diff_count'])"
```

### 7.3 全量 suite

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_run_end_carry
```

目标结果：

- `case_count = 98`
- `expected_parity = 48`
- `intentional_divergence = 50`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`

---

## 8. 风险与约束

1. 本轮应继续复用现有 exact-order hint bridge，而不是扩张新的 signal DSL。
2. exact-order variant 必须证明“同一 terminal carry blind spot 不依赖 `top_n` sizing 也成立”，而不是引入一条语义不同的新 case。
3. 仍然只推进 V2 supporting line；忽略主项目其它修改与优化线。
4. 环境里已有权限受限 temp 目录，验证仍优先用 targeted pytest + direct smoke + full suite。

---

## 9. 进度记录

- [x] 2026-04-17：制定本轮实施计划，明确 exact-order bridge 当前虽然已覆盖 mixed-source reentry，但仍未闭环到 run-end carry blind spot。
- [x] Step 1. 新增 exact-order run-end carry case
- [x] Step 2. 更新验证与文档
- [x] Step 3. 提交保存
- [x] 2026-04-17：新增 `legacy_next_open_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence`，并固定 `portfolio_policy_mode = signal_passthrough`、`v1_bridge_mode = fixed_orders_from_signal_hints`、`requested_quantity_count = 4`、`requested_order_sequence_count = 4`。
- [x] 2026-04-17：shadow suite summary 已更新到 `case_count = 98`、`expected_parity = 48`、`intentional_divergence = 50`、`unexpected_diff_case_count = 0`、`unexpected_diff_total = 0`。
- [x] 2026-04-17：本轮实现与文档已提交保存 `35a453f`（`feat(engine_v2): extend exact-order run-end carry shadow`）。

## 10. 实际验证结果

- `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
- 直接 `run_shadow_case(...)` 验证新增 case -> `comparison_type = intentional_divergence`、`unexpected_diff_count = 0`
- `run_shadow_suite(engine_mode='v2_shadow')` -> `case_count=98`、`expected_parity=48`、`intentional_divergence=50`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`
- `python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_run_end_carry -p no:cacheprovider` -> `3 passed`
- `projects/engine_v2/tests/test_cli_shadow.py` 的相关目标子集在当前 Windows 环境仍可能于 pytest session finish 阶段触发 `basetemp` 清理 `PermissionError [WinError 5]`；本轮继续以 direct case smoke、full suite manifest assertion 与语法编译共同覆盖相同 contract

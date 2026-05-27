# Engine V2 Shadow Legacy Trade-Function Exact-Order Open-Only Liquidity Closure Plan

**文档状态**: completed
**创建日期**: 2026-04-20
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（fixed shadow replace-gate evidence 扩充）

---

## 1. 背景

上一轮 `exact-order open-only liquidity runtime` 已经补上了一组高 ROI 的代表性 pair：

- `legacy_next_open_trade_function_exact_order_zero_volume_hold_divergence`
- `legacy_next_open_trade_function_exact_order_sell_volume_cap_round_trip_parity`

这一步已经证明：

- exact-order hint bridge 不只会保留 order-intent/runtime 与 pure price-path/runtime；
- 它也能把 buy-side `zero_volume` hard rejection 投影到 runtime；
- 并且不会把相邻的 sell-side `open-only volume-cap partial exit` benign surface 误伤成伪 diff。

但这仍然只是“代表性 pair”，还不是“边界闭环”。

当前 exact-order open-only liquidity surface 实际上仍缺两块：

1. buy-side `open + volume + partial_fill_volume_cap`
2. sell-side `open + no_volume + hard rejection + buy-leg retention`

也就是说，exact-order supporting line 现在已经从“完全没有 open-only liquidity evidence”推进到了“有一组代表性 pair”，但还没有推进到“最小矩阵闭环”。

---

## 2. 为什么现有边界本身就不对

问题不在于当前没有 exact-order runtime 证据，而在于当前边界把“代表性 pair”误当成了“完整边界”。

### 2.1 open-only liquidity surface 不是单一 guardrail，而是两个方向、两类结果

这条 surface 至少有两条天然正交轴：

- buy / sell
- `partial_fill_volume_cap` / `no_volume`

上一轮补的是：

- buy + `no_volume`
- sell + `partial_fill_volume_cap`

它回答了“两个方向都已经碰到过”，但没有回答“同一条 exact-order bridge 会不会在另两个象限退化”。

如果只停在代表性 pair，边界其实仍然是“抽样边界”，不是“合同边界”。

### 2.2 buy-side partial fill 与 sell-side hard rejection 不是已有 pair 的镜像冗余

它们并不只是把上一轮 case 交换方向那么简单。

buy-side `volume_cap` 仍回答一个独立问题：

- 当 policy materialize 后再回灌 legacy hint frame，exact-order path 会不会把 open-only volume guardrail 退化回 legacy full fill；
- 也就是 exact-order bridge 除了保留 buy-side `no_volume`，是否也保留 buy-side `partial_fill_volume_cap`。

sell-side `zero_volume` 也回答一个独立问题：

- 当 exit leg 本应在空成交量 open bar 上被硬拒绝时，exact-order path 会不会错误成交，或者错误清掉 buy leg；
- 也就是 exact-order bridge 除了保留 sell-side partial exit benign parity，是否也保留 sell-side `no_volume` hard rejection 与 position retention。

这两条都不是已有 pair 能替代的。

### 2.3 当前边界仍然把“price-path fidelity”看得比“guardrail closure”更完整

现在 exact-order line 已经覆盖：

- funding-source / settlement-runtime / mixed-source reentry / run-end carry
- same-day proceeds benign parity
- rank-competition benign parity
- FOK / IOC / DAY / resting GTC order-intent runtime
- ask-side spread partial fill
- sell-side bid-depth VWAP exit
- buy-side zero-volume hard rejection
- sell-side open-only volume-cap parity

问题在于，这个边界已经足够证明“exact-order bridge 很会保留 runtime”，却还不够证明“它把 open-only liquidity guardrail 作为一个完整 contract 保留下来”。

换句话说，当前边界还是偏：

- intent/runtime
- price-path/runtime
- representative guardrail/runtime

而不是：

- guardrail closure/runtime

这就是边界本身不对的地方。

### 2.4 如果现在停下，replace-gate 结论仍会过早乐观

如果现在停在 108-case 阶段，结论会容易滑成：

- exact-order bridge 已经覆盖了 open-only liquidity runtime

但更准确的说法其实是：

- exact-order bridge 已经覆盖了 open-only liquidity runtime 的一组高信号 pair
- 仍未闭合买侧 partial-fill 与卖侧 hard-rejection 的另两象限

这会让 replace-gate assessment 在“是否已经足够证明 exact-order bridge 完整保留 open-only liquidity contract”这个问题上，提前给出过强判断。

---

## 3. 本轮目标

本轮只做一件事：

**把 legacy adapter-generated exact-order open-only liquidity surface，从代表性 pair，推进到最小矩阵闭环。**

具体就是新增两条 remaining closure case：

1. `legacy_next_open_trade_function_exact_order_volume_cap_hold_parity`
2. `legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence`

---

## 4. 为什么这两条 case 收益最高

这两条正好补上上一轮没有覆盖的剩余两象限：

- buy-side `partial_fill_volume_cap`
- sell-side `no_volume`

收益最高，原因有四点：

1. 它们和上一轮 pair 一起构成最小闭环  
   上一轮已经补了 buy hard rejection 与 sell partial exit；这一轮补 buy partial fill 与 sell hard rejection，刚好闭环。

2. 它们验证的是 exact-order bridge 的剩余 guardrail fidelity  
   当前不是继续扩更多 price-path，而是补 exact-order hint injection 在 open-only liquidity 上还没被证明的剩余 runtime contract。

3. 它们同时覆盖 remaining guardrail surface 的两种真实结论  
   实测结果证明：buy-side `volume_cap` 在 exact-order bridge 下是 benign parity，而 sell-side `zero_volume` 仍是 structured-rejection divergence；这比预先假设“两条都 divergence”更有信息量。

4. 它们会让 replace-gate assessment 的说法从“已有代表性证据”升级成“已有最小闭环证据”  
   这是边界质量上的提升，不只是 case 数量上的增加。

---

## 5. 本轮范围

### 5.1 要做

1. 新增 2 个 adapter-generated exact-order open-only liquidity closure case：
   - buy-side volume-cap hold parity
   - sell-side zero-volume round-trip divergence
2. 更新 `projects/engine_v2/src/engine_v2/adapters/cli.py` registry 与 factory
3. 更新 `projects/engine_v2/tests/test_cli_shadow.py`：
   - registry tuple
   - suite summary / coverage / reason counts
   - 2 个新增 case test
4. 跑 targeted validation、full shadow suite 与 docs contracts
5. 把实测结果回写到相关计划、assessment、README 与索引文档

### 5.2 明确不做

- 不重开 `Phase 4`
- 不扩主项目入口
- 不处理非 V2 文件
- 不把 exact-order line 扩成更大的 orderbook matrix
- 不顺手处理与本轮 closure 无关的 benign parity 扩张

---

## 6. 预期产物

### 6.1 代码

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`

### 6.2 文档

1. 本计划文档
2. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
4. `projects/engine_v2/docs/README.md`
5. `projects/engine_v2/README.md`
6. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
7. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
8. `docs/README.md`

---

## 7. 实施步骤

### Step 1. 新增 exact-order open-only liquidity closure case

完成标准：

- `legacy_next_open_trade_function_exact_order_volume_cap_hold_parity`
  - `expected_parity + verified`
  - `portfolio_policy_mode = signal_passthrough`
  - `v1_bridge_mode = fixed_orders_from_signal_hints`
  - `requested_order_type_counts = {"market": 1}`
  - `requested_time_in_force_counts = {"day": 1}`
  - V1/V2 都稳定表现为 `partial_fill_volume_cap`
  - V2 buy fill 仍为 5 股、`reference_price_source = open`、`liquidity_pool = volume`

- `legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence`
  - `intentional_divergence + verified`
  - `portfolio_policy_mode = signal_passthrough`
  - `v1_bridge_mode = fixed_orders_from_signal_hints`
  - `requested_order_type_counts = {"market": 2}`
  - `requested_time_in_force_counts = {"day": 2}`
  - V2 sell leg 仍稳定表现为 `no_volume`
  - buy leg retention 保持不变，最终 `end_equity = 20.0`

### Step 2. 更新 suite summary 与相关文档

实测结果：

- `case_count = 110`
- `expected_parity = 52`
- `intentional_divergence = 58`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`
- `intentional_divergence_reason_counts.open_only_volume_cap = 2`
- `intentional_divergence_reason_counts.sell_zero_volume_rejection = 3`
- `coverage_counts.portfolio_shape.single_symbol = 28`
- `coverage_counts.trade_pattern.hold = 16`
- `coverage_counts.trade_pattern.round_trip = 22`
- `coverage_counts.cash_shape.full_fill = 67`
- `coverage_counts.orderbook_shape.open_only_volume_cap = 12`
- `coverage_counts.orderbook_shape.sell_zero_volume_open_only = 3`
- `legacy_next_open_trade_function_exact_order_volume_cap_hold_parity` 的真实结果从原计划预估的 divergence 修正为 `expected_parity + match`
- `legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence` 的真实结果为 `intentional_divergence + verified`，且 divergence 已收口到 structured rejection，而不再扩散到 fill / summary

---

## 8. 验证计划

### 8.1 目标测试

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "exact_order and (volume_cap or sell_zero_volume or registry_is_stable or summarizes_coverage_contract)" --basetemp projects/engine_v2/manual_pytest_exact_order_open_only_liquidity_closure -p no:cacheprovider
python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_open_only_liquidity_closure -p no:cacheprovider
```

### 8.2 直接 case smoke

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -c "from pathlib import Path; from engine_v2.adapters.cli import run_shadow_case; root = Path('projects/engine_v2/manual_validation_exact_order_open_only_liquidity_closure');
for case_id in ('legacy_next_open_trade_function_exact_order_volume_cap_hold_parity', 'legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence'):
    artifacts = run_shadow_case(case_id=case_id, engine_mode='v2_shadow', output_root=root / case_id)
    print(case_id, artifacts.shadow_diff['comparison_type'], artifacts.shadow_diff['unexpected_diff_count'])"
```

### 8.3 全量 suite

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_open_only_liquidity_closure_20260420
```

---

## 9. 风险与约束

1. 本轮只补 exact-order open-only liquidity closure，不扩到其它 supporting line
2. 如果新增 case 暴露的是 bridge bug，而不是预期 divergence，需要先修正文档再决定是否改实现
3. `docs/README.md` 如果有非 V2 脏改动，提交时只能 stage V2 hunk
4. 当前工作区有非 V2 脏文件，本轮一律忽略

---

## 10. 进度记录

- [x] 已确认上一轮 exact-order open-only liquidity runtime 已完成并冻结在 108-case 阶段
- [x] 已识别当前 remaining closure pair 为 buy `volume_cap` + sell `zero_volume`
- [x] 已新建本轮实施计划文档
- [x] 已实现 `legacy_next_open_trade_function_exact_order_volume_cap_hold_parity` 与 `legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence`
- [x] 已完成 `py_compile`、manual test invocation、direct case smoke、full shadow suite 与 manual docs-contract invocation
- [x] 已按实测结果修正文档中的 parity/divergence 判断与 suite summary
- [x] 已提交保存

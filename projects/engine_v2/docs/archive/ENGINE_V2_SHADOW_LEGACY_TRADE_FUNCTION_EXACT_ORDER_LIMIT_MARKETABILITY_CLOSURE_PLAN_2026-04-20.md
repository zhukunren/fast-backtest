# Engine V2 Shadow Legacy Trade-Function Exact-Order Limit-Marketability Closure Plan

**文档状态**: completed
**创建日期**: 2026-04-20
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（fixed shadow replace-gate evidence 扩充）

---

## 1. 背景

此前 `exact-order limit-marketability runtime` 已经补上两条高信号 case：

- `legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence`
- `legacy_next_open_trade_function_exact_order_limit_day_sell_not_marketable_divergence`

这一步已经证明：

- policy-generated exact-order hint bridge 不只会保留 `requested_order_type / requested_time_in_force / requested_limit_price`；
- 它也会把 buy-side `limit + IOC` ask-side expiry 与 sell-side `limit + DAY` bid-side expiry 投影到 runtime；
- exact-order path 不会在这两条代表性 marketability branch 上退化回 legacy open-price fill。

但这仍然只是代表性 pair，不是最小闭环。

当前 exact-order side-specific limit-marketability surface 仍缺两个象限：

1. buy-side `limit + DAY` ask-side single-bar expiry
2. sell-side `limit + IOC` bid-side immediate expiry

---

## 2. 为什么现有边界本身就不对

问题不在于 exact-order line 没有 marketability 证据，而在于当前边界把“每种 TIF 只验证一边”误当成“marketability surface 已覆盖”。

### 2.1 `IOC` 与 `DAY` 都是双侧合同，不是单侧样本

当前只冻结了：

- buy-side `IOC`
- sell-side `DAY`

它回答的是：

- exact-order bridge 已经碰到过 immediate-expiry；
- exact-order bridge 已经碰到过 single-bar-expiry。

但它还没有回答：

- sell-side `IOC` 的 bid-side immediate-cancel 分支会不会漂移；
- buy-side `DAY` 的 ask-side single-bar-expiry 分支会不会漂移。

如果只停在一边一条，边界仍然是样本边界，不是合同边界。

### 2.2 buy-side `DAY` 与 sell-side `IOC` 不是已有码面的镜像冗余

它们不是简单把 side 反过来而已。

buy-side `DAY` 仍回答一个独立问题：

- 当 buy 订单在 next-open ask 仍高于 limit 时，exact-order bridge 会不会继续保留 ask-side `limit_not_reached` 合同，而不是错误退化回 legacy open-price fill。

sell-side `IOC` 也回答一个独立问题：

- 当 sell 订单在 next-open bid 仍低于 limit 时，exact-order bridge 会不会继续保留 bid-side `ioc_expired` 合同，而不是错误走到 same-bar legacy exit。

这两条都涉及不同的：

- `reference_price_source`
- `observed_price`
- expiry reason code
- immediate-vs-single-bar cancellation path

因此不能用现有 pair 代替。

### 2.3 当前边界仍然只证明“asymmetric pair 成立”，还没证明“marketability closure 成立”

现在 exact-order line 已经覆盖：

- minimum order-intent runtime fidelity
- buy-side `IOC` ask-side expiry
- sell-side `DAY` bid-side expiry
- pure orderbook price-path runtime fidelity
- open-only liquidity runtime 与 closure

问题在于，limit-marketability 这一层本身仍没有闭环。

如果现在停下，结论会容易滑成：

- exact-order hint bridge 已经覆盖 side-specific limit-marketability runtime fidelity

但更准确的说法其实是：

- exact-order hint bridge 已经覆盖了 side-specific limit-marketability 的一组代表性 pair
- 仍未闭合买-side `DAY` 与 sell-side `IOC` 这两个剩余 branch

这会让 replace-gate 在“是否已经完整证明 exact-order bridge 保留了 side-specific limit-marketability contract”这个问题上，提前给出过强判断。

---

## 3. 本轮目标

本轮只做一件事：

**把 legacy adapter-generated exact-order side-specific limit-marketability surface，从代表性 pair，推进到最小闭环。**

具体新增两条 remaining closure case：

1. `legacy_next_open_trade_function_exact_order_limit_day_buy_not_marketable_divergence`
2. `legacy_next_open_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence`

---

## 4. 为什么这两条 case 收益最高

这两条正好补上当前缺失的剩余两象限：

- buy-side `DAY`
- sell-side `IOC`

收益最高，原因有三点：

1. 它们和现有 pair 一起构成 `IOC / DAY × buy / sell` 的最小闭环
2. 它们继续验证 exact-order hint bridge 的 side-specific runtime fidelity，而不是重复去补已经闭合的 open-only liquidity 或 pure price-path
3. 它们都应当是 intentional divergence，因此可以直接进入 suite reason summary，而不会引入新的 benign-surface 歧义

---

## 5. 本轮范围

### 5.1 要做

1. 新增 2 个 adapter-generated exact-order limit-marketability closure case：
   - buy-side `limit + DAY` not-marketable divergence
   - sell-side `limit + IOC` not-marketable divergence
2. 更新 `projects/engine_v2/src/engine_v2/adapters/cli.py` registry 与 factory
3. 更新 `projects/engine_v2/tests/test_cli_shadow.py`
   - registry tuple
   - suite summary / coverage / reason counts
   - 2 个新增 case test
4. 跑 targeted validation、full shadow suite 与 docs contracts
5. 把实测结果回写到相关计划、assessment、README 与索引文档

### 5.2 明确不做

- 不重开 `Phase 4`
- 不扩主项目入口
- 不处理非 V2 文件
- 不顺手继续扩别的 execution matrix
- 不处理 margin / short / house-rule 组合状态空间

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

### Step 1. 新增 exact-order side-specific limit-marketability closure case

完成标准：

- `legacy_next_open_trade_function_exact_order_limit_day_buy_not_marketable_divergence`
  - `intentional_divergence + verified`
  - `portfolio_policy_mode = signal_passthrough`
  - `v1_bridge_mode = fixed_orders_from_signal_hints`
  - `requested_order_type_counts = {"limit": 1}`
  - `requested_time_in_force_counts = {"day": 1}`
  - `requested_limit_price_count = 1`
  - V2 稳定落到 `limit_not_reached`
  - `reference_price_source = ask_price`

- `legacy_next_open_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence`
  - `intentional_divergence + verified`
  - `portfolio_policy_mode = signal_passthrough`
  - `v1_bridge_mode = fixed_orders_from_signal_hints`
  - `requested_order_type_counts = {"market": 1, "limit": 1}`
  - `requested_time_in_force_counts = {"day": 1, "ioc": 1}`
  - `requested_limit_price_count = 1`
  - V2 稳定落到 `ioc_expired`
  - `reference_price_source = bid_price`

### Step 2. 更新 suite summary 与相关文档

实测结果：

- `case_count = 112`
- `expected_parity = 52`
- `intentional_divergence = 60`
- `unexpected_diff_case_count = 0`
- `unexpected_diff_total = 0`
- `intentional_divergence_reason_counts.day_buy_limit_not_marketable = 2`
- `intentional_divergence_reason_counts.ioc_sell_limit_not_marketable = 2`
- `coverage_counts.portfolio_shape.single_symbol_limit_day_buy_not_marketable = 2`
- `coverage_counts.portfolio_shape.single_symbol_limit_ioc_sell_not_marketable = 2`
- `coverage_counts.trade_pattern.limit_day_buy_not_marketable = 2`
- `coverage_counts.trade_pattern.limit_ioc_sell_not_marketable = 2`
- `coverage_counts.cash_shape.day_single_bar_expiry = 5`
- `coverage_counts.cash_shape.ioc_immediate_cancel = 5`
- `coverage_counts.orderbook_shape.day_ask_above_limit = 2`
- `coverage_counts.orderbook_shape.ioc_bid_below_limit = 2`
- `legacy_next_open_trade_function_exact_order_limit_day_buy_not_marketable_divergence` 真实结果为 `intentional_divergence + verified`，并稳定收口为 `limit_not_reached + reference_price_source = ask_price`
- `legacy_next_open_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence` 真实结果为 `intentional_divergence + verified`，并稳定收口为 `ioc_expired + reference_price_source = bid_price`

---

## 8. 验证计划

### 8.1 目标测试

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "exact_order and (limit_day_buy or limit_ioc_sell or registry_is_stable or summarizes_coverage_contract)" --basetemp projects/engine_v2/manual_pytest_exact_order_limit_marketability_closure -p no:cacheprovider
python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_exact_order_limit_marketability_closure -p no:cacheprovider
```

### 8.2 直接 case smoke

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -c "from pathlib import Path; from engine_v2.adapters.cli import run_shadow_case; root = Path('projects/engine_v2/manual_validation_exact_order_limit_marketability_closure');
for case_id in ('legacy_next_open_trade_function_exact_order_limit_day_buy_not_marketable_divergence', 'legacy_next_open_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence'):
    artifacts = run_shadow_case(case_id=case_id, engine_mode='v2_shadow', output_root=root / case_id)
    print(case_id, artifacts.shadow_diff['comparison_type'], artifacts.shadow_diff['unexpected_diff_count'])"
```

### 8.3 全量 suite

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_exact_order_limit_marketability_closure_20260420
```

---

## 9. 风险与约束

1. 本轮只补 exact-order limit-marketability closure，不扩到其它 supporting line
2. 如果新增 case 暴露的是 bridge bug，而不是预期 divergence，需要先修正文档再决定是否改实现
3. `docs/README.md` 如有非 V2 脏改动，提交时只能 stage V2 hunk
4. 当前工作区有非 V2 脏文件与本地 debug 目录，本轮一律忽略

---

## 10. 进度记录

- [x] 已确认上一轮 exact-order open-only liquidity closure 已完成并提交
- [x] 已识别当前 remaining closure pair 为 buy `DAY` + sell `IOC`
- [x] 已新建本轮实施计划文档
- [x] 已实现 `legacy_next_open_trade_function_exact_order_limit_day_buy_not_marketable_divergence` 与 `legacy_next_open_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence`
- [x] 已完成 `py_compile`、manual test invocation、direct case smoke、full shadow suite 与 manual docs-contract invocation
- [x] 已按实测结果回写 suite summary、replace-gate assessment、README 与索引文档
- [x] 已提交保存

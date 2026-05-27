# Engine V2 Shadow Legacy Trade-Function Multi-Order Runtime Plan

**文档状态**: completed
**创建日期**: 2026-04-15
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（fixed shadow replace-gate evidence 扩充）

---

## 1. 背景

截至 `legacy trade_function order-intent runtime + side-specific marketability` 这一轮完成后，fixed shadow 已经把两类 adapter-generated 证据补得比较完整：

- 单标的 benign parity surface；
- 单标的 orderbook / order-intent runtime divergence；
- multi-symbol `top_n` / same-day proceeds runtime surface。

但当前 legacy `trade_function(df)` supporting line 仍留着一个不对的边界：

- generic same-day multi-order cash/runtime blind spot 还只存在于 `fixed_orders` 路径；
- legacy adapter-generated multi-symbol runtime 目前主要靠 `top_n` policy-generated 路径代表；
- `fixed_orders` 能证明 execution/accounting/runtime，但会绕过 `LegacySignalAdapter -> portfolio policy -> order emission`；
- `top_n` policy-generated case 又会先做重排序 / 预算 sizing，不能替代“exact order stream 连续性”本身。

这会造成一个假象：看起来 legacy adapter surface 已经覆盖 portfolio/runtime，但实际上 generic multi-order same-day chain 仍没有经过真实 adapter-generated exact-order emission 路径。

---

## 2. 为什么现有边界本身就不对

问题不在于“case 数量还不够”，而在于边界划分错了。

### 2.1 `fixed_orders` 证明不了 adapter bridge

`fixed_orders` case 可以冻结：

- partial fill / pending bucket / same-day funding chain；
- later order 是否继承 earlier order 改写后的 funding state；
- runtime ledger 是否最终 convergence。

但它绕过了：

- `LegacySignalAdapter` 从 legacy raw frame 重建 intent；
- portfolio 层把 intent 变成订单；
- exact quantity 是否能不被 `top_n` sizing 改写。

因此它证明的是 runtime，本身不是 adapter-generated runtime。

### 2.2 `top_n` policy-generated case 也替代不了 exact-order continuity

`top_n` supporting line 很有价值，但它回答的是：

- ranking / slot competition / same-day funding chain 在真实 `TopNEqualWeightPortfolioPolicy` 路径上是否稳定；
- partial mixed-source state 会不会被 later policy-generated order 继续消费。

它回答不了：

- 一个 real legacy trade_function 如果已经隐含了 exact quantity / exact order stream，portfolio 层会不会先把它重 sizing 掉；
- generic multi-order same-day chain 是否只有在 `top_n` 这类 policy-generated 语义下才成立。

也就是说，`top_n` evidence 不能替代 generic exact-order runtime evidence。

### 2.3 当前真正缺的是“adapter-generated exact-order runtime bridge”

收益最高的下一步不是继续机械补 `IOC / DAY / side` 矩阵，而是把这条错位边界补平：

- 让 legacy `trade_function(df)` 输出除了 `direction / score / order_type / tif / limit_price` 之外，
  还能带最小 `requested_quantity`；
- 让 V2 有一个最小 passthrough portfolio policy，把 signal metadata 直接落成 exact order；
- 让 generic multi-order same-day cash/runtime blind spot 也能走真实 adapter-generated 路径；
- 同时保留 repo-local fixed-order V1 bridge，继续把 V1 对照基线固定住。

这条线补上之后，legacy adapter supporting evidence 才不是“只覆盖 symbol-level order intent + top_n policy-generated runtime”，而是开始覆盖更一般的 exact-order portfolio/runtime surface。

---

## 3. 本轮目标

本轮只做一件事：

**把 generic multi-order same-day cash/runtime blind spot，从 `fixed_orders` 独占，推进到 real legacy `trade_function(df)` adapter-generated exact-order runtime 路径。**

---

## 4. 本轮范围

### 4.1 要做

1. 在 V2 portfolio 层新增最小 `SignalIntent` passthrough policy：
   - 从 intent metadata 读取 `requested_quantity`；
   - 继续复用已有 `requested_order_type / requested_time_in_force / requested_limit_price / requested_reason`；
   - 不做 equal-weight sizing，不把 exact order stream 改写成 budget-sized order。
2. 在 shadow CLI 中新增 legacy hint bridge：
   - `legacy_requested_quantity_hint -> requested_quantity`；
   - case manifest 补最小 requested-quantity input summary。
3. 在 repo-local shadow bridge 中新增“从 signal hints materialize fixed orders”的最小能力：
   - 让 V1 对照仍能继续走 fixed-order baseline；
   - 不把 V1 broker path 改造成新的 portfolio 语义。
4. 新增 2 个 adapter-generated fixed shadow case：
   - legacy trade_function multi-order cash-chain partial-fill parity；
   - legacy trade_function multi-order same-day funding-chain divergence。
5. 更新 supporting docs / assessment / README / index。

### 4.2 明确不做

- 不改默认 portfolio policy；
- 不把 passthrough policy 接入主项目默认入口；
- 不重开 `Phase 4 forced-closeout / house-rule`；
- 不顺手扩更多 `IOC / DAY / GTC / FOK` 组合；
- 不把 generic signal metadata 扩成完整 DSL。

---

## 5. 预期产物

### 5.1 代码

1. `projects/engine_v2/src/engine_v2/portfolio/order_builder.py`
   - 新增最小 passthrough portfolio policy。
2. `projects/engine_v2/src/engine_v2/portfolio/__init__.py`
   - 导出新 policy。
3. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 legacy quantity hint bridge；
   - 新增 signal-hint -> fixed-order materialization；
   - 新增 2 个 shadow case；
   - manifest summary 增加 requested-quantity 统计。
4. `projects/engine_v2/tests/test_portfolio_policy.py`
   - 新增 passthrough policy contract tests。
5. `projects/engine_v2/tests/test_cli_shadow.py`
   - 新增 2 个 case tests；
   - 更新 suite registry / summary counts。

### 5.2 文档

1. 本计划文档回写完成状态与验证结果；
2. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
4. `projects/engine_v2/docs/README.md`
5. `projects/engine_v2/README.md`
6. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
7. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
8. `docs/README.md`

---

## 6. 实施步骤

### Step 1. 加 passthrough portfolio policy

目标：让 V2 能从 signal metadata 直接落 exact order，而不是强制走 `TopNEqualWeightPortfolioPolicy` sizing。

完成标准：

- policy 能接受 long / exit_long `SignalIntent`；
- `requested_quantity` 为必填；
- 订单仍保留 `order_sequence` / `requested_*` metadata；
- 有独立单元测试。

### Step 2. 加 legacy quantity hint bridge 与 fixed-order materialization

目标：让 shadow supporting line 能把 legacy trade_function hints 同时投给：

- V2 passthrough portfolio policy；
- repo-local V1 fixed-order bridge。

完成标准：

- CLI 能从 legacy frame 重建带 `requested_quantity` 的 intents；
- manifest 能看到 requested-quantity count；
- V1 对照仍稳定跑在 fixed-order baseline 上。

### Step 3. 新增 2 个 adapter-generated multi-order runtime case

目标：把 generic same-day multi-order parity + divergence 一起推进到 real legacy adapter path。

完成标准：

- cash-chain partial-fill parity case 稳定 `expected_parity + match`；
- same-day funding-chain case 稳定 `intentional_divergence + verified`；
- suite summary 无 unexpected diff。

### Step 4. 更新文档与评估

目标：把 supporting line status、replace-gate assessment 与项目索引同步回写。

完成标准：

- 新 case 数量、coverage counts、assessment 文案同步；
- 明确记录“当前边界为何错、这轮如何补平”；
- 文档索引可追溯到本轮计划。

---

## 7. 验证计划

优先使用当前环境更稳定的验证方式：

### 7.1 单元/契约

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m pytest projects/engine_v2/tests/test_portfolio_policy.py -q --basetemp projects/engine_v2/manual_pytest_passthrough_portfolio -p no:cacheprovider
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q --basetemp projects/engine_v2/manual_pytest_shadow_multi_order_runtime -p no:cacheprovider
python -m pytest tests/test_documentation_contracts.py -q --basetemp projects/engine_v2/manual_pytest_docs_multi_order_runtime -p no:cacheprovider
```

### 7.2 直接 case smoke

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -c "from pathlib import Path; from engine_v2.adapters.cli import run_shadow_case; root = Path('projects/engine_v2/manual_validation_trade_function_multi_order_runtime'); cases = ('legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity', 'legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence');
for case_id in cases:
    artifacts = run_shadow_case(case_id=case_id, engine_mode='v2_shadow', output_root=root / case_id)
    print(case_id, artifacts.shadow_diff['comparison_status'], artifacts.shadow_diff['unexpected_diff_count'])"
```

### 7.3 全量 suite

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_trade_function_multi_order_runtime
```

目标结果：

- `case_count` 从 90 提升到 92；
- `expected_parity` 从 47 提升到 48；
- `intentional_divergence` 从 43 提升到 44；
- `unexpected_diff_case_count = 0`；
- `unexpected_diff_total = 0`。

---

## 8. 风险与约束

1. passthrough policy 必须保持“最小 exact-order bridge”定位，不能偷渡成新的通用 portfolio DSL。
2. V1 对照路径仍以 repo-local fixed-order baseline 为主，不能借这轮把 V1 broker semantics 再改宽。
3. 文档和实现要同步说明：本轮补的是 adapter-generated exact-order runtime bridge，不代表 rollout gate 已打开。
4. 环境里已有多个 temp/manual 目录，验证时只新增本轮目录，不回收旧目录。

---

## 9. 进度记录

- [x] 2026-04-15：制定本轮实施计划，明确当前边界错误点与最小修复路径。
- [x] Step 1. 加 passthrough portfolio policy
- [x] Step 2. 加 legacy quantity hint bridge 与 fixed-order materialization
- [x] Step 3. 新增 2 个 adapter-generated multi-order runtime case
- [x] Step 4. 更新文档与评估
- [x] Step 5. 验证并提交保存

---

## 10. 完成后预期结论

如果本轮完成，V2 supporting line 将不再只回答：

- legacy adapter-generated single-symbol orderbook / order-intent blind spot 是否稳定；
- legacy adapter-generated `top_n` portfolio runtime blind spot 是否稳定。

它还会开始回答：

- 一个 real legacy `trade_function(df)` 如果已经隐含 exact order quantity，V2 是否能不经 equal-weight sizing 改写，直接把这条 order stream 投进 same-day cash/runtime surface；
- generic multi-order cash chain 与 funding chain 是否也能在 adapter-generated path 上保持固定证据。

这正是当前 replace-gate supporting line 缺的那块更一般 portfolio/runtime surface。


---

## 11. 实际结果

- 已新增 `SignalPassthroughPortfolioPolicy`，让 V2 可以从 `SignalIntent.metadata.requested_quantity` 直接 materialize exact order，而不再强制走 equal-weight sizing。
- shadow CLI 已补 `legacy_requested_quantity_hint -> requested_quantity` bridge，并支持从 signal hints 反向 materialize repo-local V1 fixed orders。
- fixed shadow 已新增 2 个 adapter-generated multi-order runtime case：
  - `legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity`
  - `legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence`
- fixed shadow suite 已从 90 个 case 扩到 92 个 case，其中 expected-parity 从 47 提升到 48，intentional-divergence 从 43 提升到 44。

## 12. 验证结果

- `python -m pytest projects/engine_v2/tests/test_portfolio_policy.py -q --basetemp projects/engine_v2/manual_pytest_passthrough_portfolio -p no:cacheprovider` -> `11 passed`
- 直接 case smoke：
  - `legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity` -> `unexpected_diff_count = 0`
  - `legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence` -> `unexpected_diff_count = 0`，`intentional_divergence_explanation.status = verified`
- `run_shadow_suite(engine_mode='v2_shadow')` -> `case_count = 92`、`expected_parity = 48`、`intentional_divergence = 44`、`unexpected_diff_case_count = 0`、`unexpected_diff_total = 0`

## 13. 本轮结论

本轮把“legacy adapter 只覆盖 symbol-level order-intent / top_n runtime，而 generic multi-order runtime 仍停留在 fixed_orders”这条错误边界补平了一步：

- 现在 exact-quantity same-day cash-chain parity 已能走 real legacy trade_function path；
- same-day funding-chain divergence 也已能走 real legacy trade_function path；
- 因此 replace-gate supporting evidence 不再只证明 adapter 能重建 signal 和最小 order intent，也开始证明 adapter-generated exact-order runtime continuity。

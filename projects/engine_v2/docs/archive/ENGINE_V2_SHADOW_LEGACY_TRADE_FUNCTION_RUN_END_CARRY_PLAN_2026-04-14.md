# Engine V2 shadow legacy trade_function run-end carry blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-14
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入下的 single-symbol buy/sell execution blind spot 之后，继续把 replace-gate 从“adapter-generated 输入下局部 execution-runtime blind spot 是否稳定成立”推进到“adapter-generated 输入下 multi-symbol same-day proceeds run-end cash split 是否也稳定成立”这一条更一般 portfolio cash-runtime blind spot

---

## 1. 78-case 审计结论

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_BUY_ZERO_VOLUME_PLAN_2026-04-14.md` 完成后，fixed shadow suite 已有：

- `case_count = 78`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 36`

当前 replace-gate 已冻结的真实 legacy adapter 输入 evidence，已经覆盖：

1. top_n same-day funding-chain continuity
2. pending-bucket release-order blind spot
3. settled-cash source-precedence blind spot
4. settlement-lag carry / convergence blind spot
5. settlement-mix intermediate-row blind spot
6. mixed-source reentry fill-time funding-path blind spot
7. single-symbol buy-side ask-spread cash-limit partial-fill blind spot
8. single-symbol buy-side open-only volume-cap partial-fill blind spot
9. single-symbol buy-side zero-volume hard-rejection blind spot
10. single-symbol sell-side bid-depth VWAP exit blind spot
11. single-symbol sell-side open-only volume-cap partial-exit blind spot
12. single-symbol sell-side zero-volume hard-rejection blind spot

但这 78 个 case 之后，adapter-generated multi-symbol cash/runtime matrix 仍留下一条高价值、低成本、且更一般的缺口：

- **当前 suite 虽然已经冻结了 multi-symbol same-day proceeds run-end cash split，也冻结了多条 legacy trade_function adapter-generated funding / settlement blind spot，但还没有单独冻结“同样的 adapter-generated 输入在 multi-symbol same-day proceeds rotation 上是否仍会稳定表现为 run-end `cash = 0` + `pending_proceeds > 0` 的 portfolio cash split”这条更一般 runtime blind spot。**

也就是说，当前 suite 已能回答：

- adapter-generated 输入下，多 symbol funding-chain / pending-bucket / source-precedence / settlement-lag / settlement-mix / mixed-source reentry blind spot 会不会仍稳定成立
- adapter-generated 输入下，single-symbol execution-runtime buy/sell blind spot 会不会仍稳定成立

但还不能回答：

- **如果 blind spot 不落在 single-symbol execution surface，而落在 multi-symbol same-day proceeds 的 run-end cash-state split：raw frame 不再预写 `direction/score`，而是由真实 legacy `trade_function(df)` 生成 AAA/BBB 的 buy/sell 信号后，经 `LegacySignalAdapter` 重建 effective signals；此时 V2 的 `pending_proceeds` run-end carry、`available_cash = 0`、`buying_power = 1200.0` 与 V1 的 settled-cash run-end baseline 是否仍稳定暴露。**

这就是本轮选题。

---

## 2. 压缩版差距清单

### A. 当前 adapter-generated portfolio cash-runtime 线上的最高 ROI 缺口

1. `legacy trade_function adapter-generated multi-symbol same-day proceeds run-end carry divergence`
   - 当前状态：**未冻结**
   - 问题：真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转换后，two-symbol rotation slice 是否仍稳定暴露：
     - `signal_input_mode = legacy_trade_function`
     - `raw_signal_count = 0`
     - `signal_count = 4`
     - V1 `summary.end_equity = 1200.0`
     - V1 `ledger[-1].cash = 1200.0`
     - V2 `fills[2].metadata.pending_proceeds_before = 1000.0`
     - V2 `fills[2].metadata.buying_power_before = 1000.0`
     - V2 `fills[3].metadata.pending_proceeds_after = 1200.0`
     - V2 `ledger[-1].cash = 0.0`
     - V2 `ledger[-1].pending_proceeds = 1200.0`
     - V2 `ledger[-1].available_cash = 0.0`
     - V2 `ledger[-1].buying_power = 1200.0`
   - 本轮动作：**直接补**

### B. 本轮仍不重开的更大状态空间

1. `Phase 4 forced-closeout / house-rule`
2. margin / short / borrow / locate blind spot
3. 主项目 `app/ / web/ / ai/` 接入
4. production IO / artifact surface

### C. 当前最高 ROI 结论

- 在“真实 legacy adapter 输入 + multi-symbol run-end cash-runtime divergence”这条线上，**收益最高的下一轮**就是：
  - `legacy trade_function adapter-generated same_day_proceeds_run_end_carry divergence`

原因：

1. 它直接把 adapter-generated 证据从 single-symbol execution 局部 blind spot 推进到更一般的 portfolio cash-runtime blind spot
2. 它直接补 current cash/runtime matrix 中最薄的一块：base case 已冻结，但真实 adapter-generated 输入版本仍缺位
3. 它仍完全停留在 repo-local `v2_shadow` 内，不会把 V2 滑向主项目接入或 `Phase 4`
4. 现有 `_case_legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence()` 是现成 base case
5. 现有 `_clone_shadow_case_with_legacy_trade_function_input(...)` 可直接复用，且 multi-symbol legacy trade_function 已有 broker bridge 语义边界，无需新增重 bridge helper

---

## 3. 为什么现有边界仍然不对

当前边界的问题，不是“已经有多条 legacy adapter 输入资金 blind spot”，而是：

1. **已经冻结 adapter-generated funding-chain / pending-bucket / settlement-lag / settlement-mix / mixed-source reentry blind spot，不等于已经冻结 adapter-generated multi-symbol run-end cash split blind spot。**
2. 如果 replace-gate 只看到：
   - legacy adapter 输入下 funding state 会被 later buy 正确消费
   - legacy adapter 输入下 intermediate ledger rows 会暴露 `pending_proceeds` / `cash + pending_proceeds`
   - legacy adapter 输入下 single-symbol buy/sell execution blind spot 已冻结
   - 就把它误当成
   - legacy adapter 输入下 multi-symbol final run-end cash-state split 也已经正确
   - 这条推断本身就是错的
3. portfolio cash-runtime blind spot 的关键，不只是中间 row 是否分叉，而是：
   - final BBB sell 在 run end 是否仍保留于 `pending_proceeds`
   - `available_cash` 是否仍保持 `0.0`
   - `buying_power` 是否仍把 carried pending proceeds 投影为 `1200.0`
   - V1/V2 即使 end_equity 收敛，run-end ledger contract 会不会仍保持原本 intentional divergence
4. 因此，如果本轮不补这条 adapter-generated multi-symbol run-end carry case，当前边界仍会把：
   - “legacy adapter 输入下 funding-path / intermediate runtime blind spot 已冻结”
   - 错当成
   - “legacy adapter 输入下 final run-end cash split 也已经冻结”

所以当前边界仍然不对，缺的不是继续重复 single-symbol execution 局部变体，而是**把 adapter-generated fixed evidence 正式推进到 multi-symbol same-day proceeds run-end cash-runtime divergence**。

---

## 4. 本轮实施对象

### 4.1 目标 case

- 计划新增：
  - `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence`

### 4.2 复用基座

- 直接复用现有 base case：
  - `_case_legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence()`
- 直接复用现有 helper：
  - `_clone_shadow_case_with_legacy_trade_function_input(...)`

### 4.3 本轮预期冻结的关键证据

至少冻结：

1. `signal_input_mode = legacy_trade_function`
2. `raw_signal_count = 0`
3. `signal_count = 4`
4. `v1_result.fills = [AAA buy, AAA sell, BBB buy, BBB sell]`
5. `v2_result.fills = [AAA buy, AAA sell, BBB buy, BBB sell]`
6. `v2_result.fills[2].metadata.pending_proceeds_before = 1000.0`
7. `v2_result.fills[2].metadata.buying_power_before = 1000.0`
8. `v2_result.fills[3].metadata.pending_proceeds_after = 1200.0`
9. `v1_result.summary.end_equity = 1200.0`
10. `v2_result.summary.end_equity = 1200.0`
11. `v1_result.ledger[-1].cash = 1200.0`
12. `v2_result.ledger[-1].cash = 0.0`
13. `v2_result.ledger[-1].pending_proceeds = 1200.0`
14. `v2_result.ledger[-1].available_cash = 0.0`
15. `v2_result.ledger[-1].buying_power = 1200.0`

---

## 5. 预期变更范围

### 必改

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 adapter-generated multi-symbol run-end carry case factory
   - 把 case 注册到 fixed shadow registry

2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 更新 stable registry tuple
   - 更新 suite summary / reason counts / coverage counts
   - 新增针对 adapter-generated multi-symbol run-end carry blind spot 的固定断言

3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_RUN_END_CARRY_PLAN_2026-04-14.md`
   - 持续回写实施进度、验证结果与最终结论

### 实施后需同步回写

1. `projects/engine_v2/docs/README.md`
2. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
3. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
4. `projects/engine_v2/README.md`
5. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
6. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
7. `docs/README.md`（只提交 V2 对应 hunk）

---

## 6. 预期 suite 变化

本轮完成后，预期 fixed shadow suite 从：

- `78 / 42 / 36`

变为：

- `79 / 42 / 37`

并至少新增这些计数变化：

1. `intentional_divergence_reason_counts.same_day_proceeds_run_end_carry`
   - `1 -> 2`
2. `coverage_counts.trade_pattern.same_day_proceeds_run_end_carry`
   - `1 -> 2`
3. `coverage_counts.cash_shape.same_day_proceeds_run_end_carry`
   - `1 -> 2`
4. `coverage_counts.portfolio_shape.multi_symbol_topn_rotation`
   - `12 -> 13`

---

## 7. 执行步骤

### Step 1 - 落盘本轮计划

- 把 78-case 审计结论写进本文
- 明确为什么 adapter-generated single-symbol execution blind spot 已冻结仍不够
- 明确本轮选题是 adapter-generated multi-symbol same-day proceeds run-end carry blind spot

### Step 2 - 新增 adapter-generated case

- 基于现有 multi-symbol same-day proceeds run-end carry divergence case，新增 1 个 raw frame 自身不写 `direction/score` 的 legacy trade_function variant
- 由 legacy `trade_function(df)` 输出真实 AAA/BBB buy/sell signal rows
- 冻结 adapter-generated 输入下的 multi-symbol run-end `pending_proceeds` carry + `buying_power` cash split evidence

### Step 3 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary、reason counts、coverage axis counts
- 新增 CLI assertions，固定：
  - `signal_input_mode`
  - raw signal count vs effective signal count
  - adapter-generated multi-symbol run-end cash split evidence

### Step 4 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回写实际结果、风险与下一步建议
- 完成后提交保存

---

## 8. 实施进度

- [x] Step 1 已完成：78-case 审计、当前 multi-symbol run-end carry 缺口与本轮选题已落盘
- [x] Step 2 已完成：`legacy_next_open_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence` 已加入 fixed shadow registry，并复用既有 base case + legacy trade_function input clone path
- [x] Step 3 已完成：stable registry、suite summary、reason counts、coverage axis counts 与 dedicated CLI assertions 已全部收口到 `79 / 42 / 37`
- [x] Step 4 已完成：targeted / full tests、文档合同测试与 CLI shadow suite 已通过，相关文档已回写，本轮改动已提交保存

---

## 9. 验证结果

已执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or run_end or carry or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_run_end_carry
```
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or run_end or carry or registry_is_stable or summarizes_coverage_contract"` -> `19 passed, 71 deselected, 180 warnings in 30.53s`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `90 passed, 180 warnings in 51.45s`
- `python -m pytest projects/engine_v2/tests -q` -> `252 passed, 504 warnings in 57.91s`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.15s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_run_end_carry` -> 产物 `shadow_suite_manifest.json` 已稳定落 `case_count=79`、`comparison_status_counts.verified=79`、`comparison_type_counts.intentional_divergence=37`、`unexpected_diff_case_count=0`、`unexpected_diff_total=0`，并确认 `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence` 的 `signal_input_mode=legacy_trade_function`、`raw_signal_count=0`、`signal_count=4`、`v2_result.ledger[-1].cash=0.0`、`v2_result.ledger[-1].pending_proceeds=1200.0`、`v2_result.ledger[-1].available_cash=0.0`、`v2_result.ledger[-1].buying_power=1200.0`；临时输出目录随后已清理


---

## 10. 风险与遗留项

### 当前风险

1. multi-symbol legacy trade_function case 走的是 broker bridge，不是 single-symbol 的 old single-stock bridge；因此本轮要确认新增 blind spot 确实是 adapter-generated cash-runtime divergence，而不是 bridge 路由噪声
2. suite summary / coverage counts 更新后，`same_day_proceeds_run_end_carry` 相关 reason 和 axis 计数都需要同步，否则文档契约和 coverage contract 会失配
3. 顶层 `docs/README.md` 仍有非 V2 脏改动，提交时必须只暂存 V2 hunk

### 本轮完成后仍明确不解决

1. `Phase 4 forced-closeout / house-rule`
2. margin / short / borrow / locate blind spot
3. production adapter / IO / rollout gate

---

## 11. 完成判定

本轮只有在以下条件同时满足时才算完成：

1. `legacy_next_open_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence` 已加入 fixed shadow registry
2. dedicated test 已固定 adapter-generated multi-symbol run-end cash split evidence
3. suite summary 已更新到 `79 / 42 / 37`
4. 文档索引、assessment、standalone/baseline diff 与顶层 `docs/README.md` 的 V2 hunk 已同步更新
5. targeted / full tests、doc contracts、CLI shadow suite 已跑通
6. 本轮改动已提交保存，才允许进入下一轮主线

本轮现已满足以上 1-6。

---

## 12. 当前结论

- 本轮已把 fixed shadow 从 `78 / 42 / 36` 推进到 `79 / 42 / 37`，并把真实 legacy `trade_function(df)` -> `LegacySignalAdapter` 输入证据正式推进到 multi-symbol same-day proceeds 的 final run-end cash split
- 新增 case 证明：即使 raw frame 不再预写 `direction/score`，而是由真实 legacy `trade_function(df)` 生成 AAA/BBB buy/sell rows，V2 仍会在 run end 稳定表现为 `cash = 0.0 / pending_proceeds = 1200.0 / available_cash = 0.0 / buying_power = 1200.0`，而 V1 仍表现为 `cash = 1200.0`
- 这轮新增的仍是 repo-local supporting evidence，不是 production rollout gate，也不代表 V2 已可直接替换 V1 主链
- 当前更合理的后续顺序仍是：继续只补真实 adapter-generated 输入下尚未冻结的更一般 runtime / portfolio blind spot，`Phase 4` 继续 deferred

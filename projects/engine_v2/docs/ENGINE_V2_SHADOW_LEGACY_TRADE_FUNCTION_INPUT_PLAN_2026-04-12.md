# Engine V2 shadow legacy trade_function input blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-12
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow 已冻结 real `TopNEqualWeightPortfolioPolicy` 生成路径上的 same-day funding-chain continuity 之后，继续把 replace-gate 从“repo-local signal rows 直接写进 `ShadowCase.frame` 也能复现 blind spot”推进到“真实 legacy `trade_function(df)` adapter 路径生成的信号输入，也会暴露同一 funding-chain blind spot”这一条更接近真实 adapter input 的 shadow evidence

---

## 1. 66-case 审计结论

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_TOPN_FUNDING_CHAIN_PLAN_2026-04-11.md` 完成后，fixed shadow suite 已有：

- `case_count = 66`
- `expected_parity_verified = 42`
- `intentional_divergence_verified = 24`

当前 replace-gate 已能稳定冻结的高价值 evidence 已包括：

1. fixed-order same-day funding-chain continuity
2. real `TopNEqualWeightPortfolioPolicy` 生成路径上的 same-day funding-chain continuity
3. partial-reuse settlement mix / mixed-source reentry / settled-cash precedence / pending-bucket order
4. run-end `pending_proceeds` carry、settlement-lag carry + later convergence
5. buy/sell-side open-only liquidity / rejection、depth-driven orderbook divergence
6. buy/sell `DAY` / `IOC` / `FOK` / later-bar `GTC` runtime divergence

但这 66 个 case 仍有一个边界缺口：

- **当前 signal-driven cases 虽然已经不再只停留在 `fixed_orders` harness，但输入仍主要是把 `direction/score` 直接预写进 `ShadowCase.frame`；它们没有冻结“真实 legacy `trade_function(df)` 输出 -> `LegacySignalAdapter` -> V1 broker signal df / V2 intents”这条 adapter-generated input path。**

也就是说，当前 suite 已经能回答：

- repo-local annotated signal rows 下，top_n-generated same-day funding chain 是否正确

但还不能回答：

- **如果信号不是预先写死在 frame 里，而是由真实 legacy `trade_function(df)` 在 per-symbol frame 上输出，再经过 `LegacySignalAdapter` 转成 intents / broker signals，这条更接近真实迁移边界的 input path 会不会仍稳定暴露同一个 blind spot。**

这就是本轮选题。

---

## 2. 压缩版差距清单

### A. 当前更真实 shadow input 的最高 ROI 缺口

1. `legacy trade_function adapter input`
   - 当前状态：**未冻结**
   - 问题：真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转换后，是否仍会在 top_n-generated same-day funding-chain 路径上暴露同一 blind spot
   - 本轮动作：**直接补**

### B. 本轮仍不重开的更大状态空间

1. app / web / ai 主项目 adapter 接入
2. 真实生产 IO / artifact surface
3. 更广义的 broker / adapter integration matrix
4. forced-closeout / house-rule 组合

### C. 当前最高 ROI 结论

- 在“更真实 broker / adapter shadow input”这条线上，**收益最高的下一轮**就是：
  - `legacy trade_function adapter-generated top_n funding chain`

原因：

1. 它直接命中当前 synthetic 输入边界的薄弱点
2. 它不需要把 V2 滑向主项目 adapter 接入
3. 它能以最低成本验证：blind spot 不只在 annotated frame 下成立，也在真实 legacy adapter 输入路径上成立

---

## 3. 为什么现有边界仍然不对

即使我们现在已经知道：

- fixed-order same-day funding-chain continuity 已冻结
- real `TopNEqualWeightPortfolioPolicy` 生成路径上的 same-day funding-chain continuity 已冻结

如果边界仍画成：

- “只要 signal-driven case 不是 `fixed_orders` 就够真实”
- “只要 `ShadowCase.frame` 里把 `direction/score` 写好，adapter 输入边界也算覆盖”

这个边界还是不对，因为：

1. **annotated frame 仍然绕开了真实 legacy 输入面**
   - 当前大多数 signal-driven cases 直接把 `direction/score` 放进 `ShadowCase.frame`
   - 这并不等价于真实 legacy `trade_function(df)` 在 per-symbol frame 上生成输出
2. **adapter 本身也可能改变 runtime shape**
   - `LegacySignalAdapter` 会处理 fallback symbol、trade_date/symbol 排序、direction 规整、score 转换
   - 如果 replace-gate 不冻结这条输入链，就会把“adapter 输入路径正确”误当成已覆盖
3. **V1 broker bridge 当前也主要吃 repo-local signal rows**
   - 这让 V1 / V2 在很多 case 上共享的是“预写好的信号结果”
   - 而不是“同一 legacy `trade_function(df)` 输出经过 adapter 后的共享输入”

所以当前更合理的边界应该是：

- 不只冻结 annotated signal rows 下的 blind spot；
- 还要冻结 **真实 legacy `trade_function(df)` 输出经 `LegacySignalAdapter` 转成共享 shadow input 后，top_n-generated same-day funding-chain blind spot 是否仍稳定成立。**

---

## 4. 目标

**新增 1 个 legacy `trade_function(df)` adapter-generated intentional-divergence case，把“raw frame 本身不写 `direction/score`，而是由真实 legacy trade_function 输出再驱动 V1 broker signal df 与 V2 intents”这条更真实 shadow input evidence 冻结下来。**

本轮完成后应做到：

1. 新增 case：
   - 暂定 `legacy_next_open_multi_symbol_trade_function_topn_same_day_funding_chain_divergence`
2. fixed shadow suite 从 `66` 个 case 扩到 `67` 个 case
3. `intentional_divergence_verified` 从 `24` 增到 `25`
4. replace-gate 能同时回答：
   - annotated signal rows 下 top_n same-day funding-chain 是否正确
   - legacy `trade_function(df)` adapter-generated input 下，同一 blind spot 是否也正确暴露
5. manifest 要能显式区分：
   - raw frame signal rows
   - adapter-generated effective signals

---

## 5. 本轮范围

### 5.1 要做

1. 为 `ShadowCase` 增加最小 legacy `trade_function(df)` 输入支持
2. 让 V1 broker bridge 与 V2 request 都能复用同一条 adapter-generated signal path
3. 在 manifest 里显式冻结最小输入面事实，至少包括：
   - `signal_input_mode`
   - raw signal row count
   - effective signal count
4. 新增 1 个 legacy trade_function-driven top_n same-day funding-chain intentional-divergence case
5. 更新 registry、suite summary、reason counts、coverage axis counts 与 CLI tests
6. 更新：
   - `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
   - `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
   - `projects/engine_v2/docs/README.md`
   - `projects/engine_v2/README.md`
   - `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
   - `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
   - `docs/README.md`（仅 V2 hunk）

### 5.2 不做

- 不把 CLI shadow 扩成主项目 adapter
- 不接 app / web / ai
- 不直接引入真实生产 signal artifact / DB / IO
- 不重开 `Phase 4 forced-closeout / house-rule`

---

## 6. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_LEGACY_TRADE_FUNCTION_INPUT_PLAN_2026-04-12.md`
4. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
5. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
6. `projects/engine_v2/docs/README.md`
7. `projects/engine_v2/README.md`
8. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
9. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
10. `docs/README.md`

---

## 7. 分步计划

### Step 1 - 选题落盘

- 把 66-case 审计结论写进本文
- 明确当前 synthetic 输入边界为什么不够
- 明确本轮选题是 legacy `trade_function(df)` adapter-generated input

### Step 2 - 先锁定共享输入路径

- 为 shadow harness 增加最小 legacy trade_function 输入支持
- 让 V1 broker bridge 与 V2 request 共享同一条 adapter-generated signal path
- 锁定 manifest 里的输入面 summary 字段

### Step 3 - 新增 adapter-generated case

- 新增 1 个 raw frame 自身不写 `direction/score` 的 multi-symbol `top_n=2` case
- 由 legacy `trade_function(df)` 输出真实 signal rows
- 冻结 adapter-generated input 下的 top_n same-day funding-chain evidence

### Step 4 - 收口测试与 suite contract

- 更新 stable registry tuple、suite summary、reason counts、coverage axis counts
- 新增 CLI assertions，固定：
  - `signal_input_mode`
  - raw signal count vs effective signal count
  - adapter-generated top_n same-day funding-chain evidence

### Step 5 - 验证、回写与提交

- 跑 targeted shadow tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回写实际结果、风险与下一步建议
- 完成后提交保存

---

## 8. 实施进度

- [x] Step 1 已完成：66-case 审计、输入边界缺口与本轮选题已落盘
- [x] Step 2 已完成：共享 adapter-generated signal path、V1 broker bridge 输入复用与 manifest 输入摘要已实现
- [x] Step 3 已完成：legacy trade_function-driven case 已新增并冻结
- [x] Step 4 已完成：registry / summary / CLI assertions 已更新到 `67 / 42 / 25`
- [x] Step 5 已完成：验证、回写与提交已完成

---

## 9. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or topn_same_day_funding_chain or registry_is_stable or summarizes_coverage_contract"
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_input
```

实际结果：

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "trade_function or topn_same_day_funding_chain or registry_is_stable or summarizes_coverage_contract"` -> `4 passed, 73 deselected, 154 warnings in 22.55s`
- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `77 passed, 154 warnings in 44.12s`
- `python -m pytest projects/engine_v2/tests -q` -> `239 passed, 478 warnings in 44.61s`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed in 0.12s`
- `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_legacy_trade_function_input` -> 全 67 个 case `unexpected_diffs=0`，临时输出目录已清理

---

## 10. 风险与遗留项

1. 即使 legacy trade_function adapter input 已冻结，也不代表更广义的 broker / adapter integration matrix 已闭环
2. 当前仍未覆盖真实生产 signal artifact / IO surface
3. suite-wide `ledger.cash` parity 仍继续 deferred
4. 本轮仍是 replace-gate evidence 扩充，不是 production rollout gate

---

## 11. 完成判定

完成必须同时满足：

1. 新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `67 / 42 / 25`
3. assessment 已明确 legacy trade_function adapter-generated input blind spot 已冻结
4. CLI shadow / V2 tests / doc-contract tests 均通过
5. 本文档已回填实际结果
6. 本轮改动已提交保存

---

## 12. 完成后回填区

- 实际新增 case：`legacy_next_open_multi_symbol_trade_function_topn_same_day_funding_chain_divergence`
- 是否新增 bridge helper：是；shadow harness 现新增 shared adapter-aware signal helper、broker 专用 effective-signal price-frame overlay，以及 `signal_input_mode` / `raw_signal_count` / `signal_count` manifest 摘要
- suite summary 实际更新为：`case_count = 67`、`expected_parity_verified = 42`、`intentional_divergence_verified = 25`
- 实际验证结果：targeted shadow tests `4 passed`；`test_cli_shadow.py` 全量 `77 passed`；`projects/engine_v2/tests` 全量 `239 passed`；文档合同 `3 passed`；全量 CLI shadow `67` 个 case `unexpected_diffs=0`
- 关键冻结结果：
  - raw frame 在新 case 中仍保持 `direction=""` / `score=0.0`，manifest 会稳定冻结 `signal_input_mode = legacy_trade_function`、`raw_signal_count = 0`、`signal_count = 8`
  - V1 broker bridge 与 V2 request 现都会复用同一条 adapter-generated signal path，而不再把“raw frame 预写 direction/score”误当成已经覆盖真实 legacy 输入面
  - repo-local V1 broker bridge 现会把 adapter 生成的 effective signals 回投到 broker price frames，因此 legacy `trade_function(df)` 路径下也能稳定复现与 policy-generated top_n case 相同的 same-day funding-chain evidence
  - `topn_same_day_multi_order_funding_chain` reason count 已从 `1` 增到 `2`，说明 replace-gate 现已同时覆盖 policy-generated path 与 legacy adapter-generated path
- 下一步建议：继续优先补更一般 portfolio / execution runtime blind spot 或真实 shadow diff 暴露的新 contract gap，而不是提前滑向主项目 adapter / IO 接入

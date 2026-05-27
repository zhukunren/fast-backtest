# Engine V2 Shadow Portfolio Runtime Contract Closure Plan

**文档状态**: completed
**创建日期**: 2026-04-21
**适用范围**: `projects/engine_v2/`
**关联阶段**: `Phase 3` supporting line（更一般 runtime / portfolio blind spot 收口）

---

## 1. 背景

上一轮已经完成：

- `projects/engine_v2/docs/ENGINE_V2_SHADOW_CASH_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`

那一轮把已有 cash-runtime family 收口成了 machine-readable contract surface：

- `--case cash_runtime_contract`
- `case_manifest.json -> cash_runtime_contract`
- `shadow_suite_manifest.json -> cash_runtime_contract_*`

但这并不等于更一般的 runtime / portfolio surface 也已经 machine-readable。

当前 fixed shadow 里，仍有一批更一般的 portfolio-level evidence 只存在于：

1. individual case ids
2. `coverage.portfolio_shape / trade_pattern / cash_shape`
3. 零散的 tests / docs 叙事

而没有被正式收口成“replace-gate 可直接读取的 portfolio runtime contract”。

最明显的剩余 family 是：

- benign parity 邻近面
  - `same_day_cash_chain_partial_fill`
  - `rank_competition_candidate_filter`
- divergence-then-convergence 路径
  - `same_day_multi_order_funding_chain`
  - `topn_same_day_multi_order_funding_chain`

也就是说，当前 replace-gate 虽然已经有这些证据，但还不能直接从 manifest 读出：

1. 哪些 portfolio-level cases 是 benign parity surface
2. 哪些 portfolio-level cases 会先分叉、再 later convergence
3. 当前更一般 runtime / portfolio family 到底已经冻结了多少条 case

因此，本轮不再继续补单标 execution，也不直接进入 exact-order generic multi-order closure；而是先把**现有的更一般 portfolio runtime evidence 收口成 machine-readable contract surface**。

---

## 2. 本轮目标

本轮主线目标：

1. 引入 `portfolio_runtime_contract` selector
2. 在 case manifest 中显式暴露 `portfolio_runtime_contract`
3. 在 suite manifest 中汇总 portfolio runtime contract family
4. 冻结当前最小 portfolio runtime contract closure：
   - `portfolio_runtime_contract_case_count = 9`
   - `benign_parity = 5`
   - `divergence_then_convergence = 4`

当前计划覆盖的 focus：

1. `same_day_cash_chain_partial_fill = 2`
2. `rank_competition_candidate_filter = 3`
3. `same_day_multi_order_funding_chain = 2`
4. `topn_same_day_multi_order_funding_chain = 2`

---

## 3. 为什么这是下一条更合适的主线

### 3.1 为什么这轮比继续补 execution matrix 更值

因为当前真正缺的不是更多 case，而是更清晰的 portfolio runtime contract 边界。

现有问题是：

- multi-order cash-chain partial-fill parity 已有
- rank-competition candidate-filter parity 已有
- fixed-order / policy-generated / legacy adapter-generated funding-chain divergence 也已有

但它们仍只是“若干已知案例”，而不是 manifest 可直接消费的 contract family。

所以这轮更高 ROI 的点，在于提升 replace-gate 判断力，而不是继续堆 case 数量。

### 3.2 为什么现有边界本身就不对

当前边界不对，核心不在于覆盖不足，而在于“合同形状没有被正式定义”：

1. 只看 `coverage.portfolio_shape / trade_pattern / cash_shape`
   - 能看出案例属于哪个切片
   - 但不能直接回答这是 benign parity，还是 divergence-then-convergence
2. 只看 tests / docs
   - 证据存在
   - 但 replace-gate 仍不能直接 machine-readably 消费
3. 如果现在直接滑向 exact-order generic multi-order closure
   - 会跨到新的 supporting line
   - 但当前非 exact-order 的更一般 portfolio runtime family 还没先被正式收口

所以本轮更合理的顺序，是先把**已经存在的更一般 runtime / portfolio evidence**收口成 contract surface，再进入下一条新增 blind spot。

---

## 4. 本轮范围

### 4.1 要做

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 增加 `portfolio_runtime_contract` selector
   - 增加 per-case portfolio runtime contract manifest
   - 增加 suite-level portfolio runtime contract summary
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 增加 representative contract checks
   - 增加 suite summary checks
   - 增加 selector smoke
3. V2 文档
   - 新建本轮计划文档
   - 回写 README / assessment / next-step / standalone plan

### 4.2 不做

1. 不新增 V2 engine runtime 语义
2. 不扩 fixed shadow case 数量
3. 不把 exact-order generic multi-order cash/runtime closure 一并带进来
4. 不重开 `Phase 4`
5. 不处理非 V2 文件

---

## 5. 实施步骤

### Step 1 - 文档落盘

- 新建本实施文档
- 锁定范围为 portfolio runtime contract closure

### Step 2 - 实现 selector 与 contract manifest

- 增加 `--case portfolio_runtime_contract`
- `case_manifest.json` 增加 `portfolio_runtime_contract`
- `shadow_suite_manifest.json` 增加 `portfolio_runtime_contract_*`

### Step 3 - 固化测试合同

- representative per-case checks
- suite summary closure checks
- selector smoke

### Step 4 - 验证与回写

- `py_compile`
- 文档合同测试
- manual harness 验证
- 回填实际结果

### Step 5 - 单独提交本轮 V2 变更

- 仅提交本轮 V2 文件
- 不触碰非 V2 改动

---

## 6. 验证计划

至少执行：

```powershell
python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py
python tests/test_documentation_contracts.py
```

再用 manual harness 覆盖：

1. representative case contract checks
2. full `112-case` suite summary checks
3. `main(["--case", "portfolio_runtime_contract", ...])` selector smoke

---

## 7. 完成判定

本轮完成必须同时满足：

1. `portfolio_runtime_contract` selector 已可用
2. case manifest 已显式冻结 `portfolio_runtime_contract`
3. suite manifest 已显式冻结 portfolio runtime contract summary
4. 文档已回写
5. 本轮 V2 变更已单独提交

---

## 8. 实施进度

- [x] Step 1 已完成：本轮实施文档已落盘
- [x] Step 2 已完成：portfolio runtime contract selector 与 case/suite manifest 汇总已落地
- [x] Step 3 已完成：contract closure tests / manual harness 合同已补齐
- [x] Step 4 已完成：已完成 `py_compile + docs contracts + manual harness` 验证，并已回写文档
- [ ] Step 5 未完成：等待本轮 V2 变更统一提交

---

## 9. 完成后回填区

- 实际实现文件：
  - `projects/engine_v2/src/engine_v2/adapters/cli.py`
  - `projects/engine_v2/tests/test_cli_shadow.py`
  - `projects/engine_v2/docs/ENGINE_V2_SHADOW_PORTFOLIO_RUNTIME_CONTRACT_CLOSURE_PLAN_2026-04-21.md`
  - `projects/engine_v2/docs/README.md`
  - `projects/engine_v2/README.md`
  - `docs/README.md`
  - `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
  - `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
  - `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- 实际新增 selector：
  - `portfolio_runtime_contract`
- 实际新增 manifest 字段：
  - `case_manifest.json -> portfolio_runtime_contract.kind / focus / summary`
  - `shadow_suite_manifest.json -> summary.portfolio_runtime_contract_case_count`
  - `shadow_suite_manifest.json -> summary.portfolio_runtime_contract_counts`
  - `shadow_suite_manifest.json -> summary.portfolio_runtime_contract_focus_counts`
  - `shadow_suite_manifest.json -> cases[*].portfolio_runtime_contract`
- 实际 contract summary：
  - `portfolio_runtime_contract_case_count = 9`
  - `benign_parity = 5`
  - `divergence_then_convergence = 4`
  - focus counts：
    - `same_day_cash_chain_partial_fill = 2`
    - `rank_competition_candidate_filter = 3`
    - `same_day_multi_order_funding_chain = 2`
    - `topn_same_day_multi_order_funding_chain = 2`
- 实际验证结果：
  - `python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py` -> 通过
  - `python tests/test_documentation_contracts.py` -> 通过
  - manual harness validation -> 通过，已覆盖：
    - representative case-manifest contract checks（`not_applicable / benign_parity / divergence_then_convergence`）
    - 全量 `112-case` `run_shadow_suite(engine_mode="v2_shadow")` portfolio-runtime summary 验证
    - `main(["--case", "portfolio_runtime_contract", "--engine", "v1"])` selector smoke
  - 当前 Windows 环境下 pytest `tmp_path` / session cleanup 仍可能触发 `PermissionError [WinError 5]`，因此本轮继续以 `py_compile + docs contracts + manual harness` 作为主验收依据
- 风险与遗留项：
  - 本轮只把已有更一般 portfolio-runtime family 收口成 machine-readable contract surface，并未引入新的 exact-order generic multi-order runtime evidence
  - `portfolio_runtime_contract` selector 当前只覆盖 9 条既有 portfolio-runtime cases，不包含 cash-runtime contract family，也不包含尚未开启的 exact-order generic multi-order closure
  - Windows 下 pytest 临时目录清理问题仍未处理；当前不影响 repo-local shadow contract 正确性，但会继续影响常规 pytest 收尾体验

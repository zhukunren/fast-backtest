# Engine V2 shadow adapter-gate / rollout-gate 边界计划

**文档状态**: completed
**创建日期**: 2026-04-22
**适用范围**: `projects/engine_v2/` 独立子项目
**主线主题**: 在 `replace_gate_contract` 已闭环之后，正式拆开 `replace_gate`、`adapter_gate` 与 `rollout_gate` 三层边界，并把当前阶段判断落成 machine-readable manifest contract

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_CONTRACT_CLOSURE_PLAN_2026-04-22.md` 完成后，fixed shadow suite 已把：

- `ledger_runtime_contract` / `execution_runtime_contract` / `control_runtime_contract` 收口成 `runtime_contract`；
- `runtime_contract` 的 `111` 条 broader runtime cases 与 `6` 条 baseline parity floor 再向上收口成 `replace_gate_contract`；
- `shadow_suite_manifest.json` 已能 machine-readably 回答当前 `117` 条 fixed shadow cases 是否构成独立的 top-level replace-gate boundary。

但此时仍有一个高风险错位：

1. `replace_gate_contract` 回答的是 fixed shadow diagnostics boundary 是否闭环；
2. 用户接下来的自然问题却会变成“那现在能不能接 adapter / 替换 V1”；
3. 如果没有再把 `adapter_gate` / `rollout_gate` 单独冻结出来，就很容易把“replace-gate 已闭环”误读成“已经具备接主链或切默认入口的成熟度”。

因此，本轮 ROI 最高的不是再机械补 selector，也不是仓促重开 `Phase 4`，而是先把这三个 gate 的边界关系写清楚，并把当前阶段判断压成 machine-readable contract。

---

## 2. 目标

本轮要完成三件事：

1. 正式定义 `replace_gate`、`adapter_gate`、`rollout_gate` 三层 gate 的职责边界；
2. 把当前阶段判断写成单点文档，明确 `replace_gate = ready`、`adapter_gate = not_ready`、`rollout_gate = not_ready` 的原因；
3. 让 `shadow_suite_manifest.json` 直接产出 machine-readable `gate_assessment`，不再要求调用方只靠长文档人工解释当前成熟度。

---

## 3. 本轮范围

### 3.1 要做

- 新增本轮 gate 计划文档并持续回写进度
- 在 `projects/engine_v2/src/engine_v2/adapters/cli.py` 中新增 top-level `gate_assessment`
- 让 `gate_assessment` 至少覆盖：
  - `replace_gate`
  - `adapter_gate`
  - `rollout_gate`
- 明确 gate assessment 只在 `engine_mode = v2_shadow` 且覆盖全量 fixed suite 时才给出正式阶段判断；其他场景必须显式标成 `not_evaluated`
- 为 `replace_gate` / `adapter_gate` / `rollout_gate` 提供稳定的 status、summary、blocking reason contract
- 更新 CLI shadow 测试与 V2 文档索引 / README / assessment / sequence / standalone plan
- 如涉及协议描述，同步更新 `docs/validation/pydantic.md`

### 3.2 不做

- 不新增 shadow case
- 不改 execution / accounting / bridge runtime 语义
- 不新增新的 case selector family
- 不把 V2 接入主项目 `app/ / web/ / ai/` 默认链路
- 不把 `adapter_gate` 错写成 rollout approval
- 不重开 `Phase 4` forced-closeout / house-rule 组合

---

## 4. 为什么现有边界本身就不对

当前最容易被误解的点，不是“证据不够多”，而是“边界命名错位”：

1. `replace_gate_contract` 已经是 fixed shadow 顶层边界，但它仍只是**诊断器成熟度**，不是**接入成熟度**；
2. `all` 是 CLI convenience selector，`replace_gate_contract` 是 fixed-suite contract surface，这两者都不能直接推导出 `adapter_gate`；
3. `adapter_gate` 关心的是：是否允许把 V2 作为受控 adapter 候选去接更真实的消费入口；
4. `rollout_gate` 关心的是：是否允许替换 V1 主链或默认入口；
5. 如果继续把这三层问题压在一个“replace gate”名下，调用方就会把“fixed shadow 已闭环”误判成“已经接近 cutover”。

所以当前真正缺的不是更多 case，而是把“fixed shadow 诊断闭环”与“adapter 接入闭环”以及“production rollout 闭环”明确拆开。

---

## 5. 涉及文件

- `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_ROLLOUT_GATE_PLAN_2026-04-22.md`
- `projects/engine_v2/src/engine_v2/adapters/cli.py`
- `projects/engine_v2/tests/test_cli_shadow.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- `docs/validation/pydantic.md`

---

## 6. 分步计划

1. 新建本计划文档，冻结本轮目标、边界与非目标
2. 在 CLI shadow manifest 中新增 `gate_assessment` 结构与 helper
3. 为 full-suite `v2_shadow` 场景冻结正式 gate status；为 partial selector / non-shadow 场景冻结 `not_evaluated`
4. 为 `replace_gate` / `adapter_gate` / `rollout_gate` 增补测试
5. 回写 README / 索引 / assessment / sequence / standalone plan / validation 协议说明
6. 执行 `py_compile`、文档契约检查与 direct harness 验证
7. 按验证结果把本文档更新到最终状态

---

## 7. 实施进度

- [x] 已创建本轮计划文档并冻结范围
- [x] CLI `gate_assessment` 已实现，并冻结 `replace_gate` / `adapter_gate` / `rollout_gate` 三层 status、summary、blocking reason 与 evidence
- [x] `projects/engine_v2/tests/test_cli_shadow.py` 已补 full-suite、partial selector 与 non-shadow mode 的 gate contract assertions
- [x] README / docs 索引 / replace-gate assessment / sequence / standalone plan / `docs/validation/pydantic.md` 已同步回写
- [x] 验证已执行，详见下方记录

---

## 8. 验证记录

已执行：

```powershell
python -m py_compile projects/engine_v2/src/engine_v2/adapters/cli.py projects/engine_v2/tests/test_cli_shadow.py
python -m pytest tests/test_documentation_contracts.py -q -p no:cacheprovider
```

- 结果：
  - `py_compile` 通过
  - `tests/test_documentation_contracts.py` 通过（`4 passed`）

direct harness 已执行：

- full-suite `run_shadow_suite(engine_mode="v2_shadow")` 的 `gate_assessment`
- subset selector / `engine_mode="v1"` 下的 `not_evaluated` 行为
- single-case `engine_mode="v2"` 下的 `not_evaluated` 行为

- 实测结果：
  - full-suite `v2_shadow` -> `case_count = 117`、`stage = replace_gate_ready_adapter_gate_closed`、`replace_gate = ready`、`adapter_gate = not_ready`、`rollout_gate = not_ready`、`unexpected_diff_total = 0`
  - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`，`replace_gate.blocking_reasons = [shadow_diff_required, full_suite_required]`
  - `main(["--case", "legacy_next_open_hold", "--engine", "v2"])` -> `evaluation_scope = not_evaluated`，`replace_gate.blocking_reasons = [shadow_diff_required, full_suite_required]`

尝试执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q -k "shadow_suite_manifest_summarizes_coverage_contract or cli_writes_formal_and_shadow_artifacts_for_v1_and_v2_modes or cli_selector_supports_cash_runtime_contract_group" -p no:cacheprovider
```

- 结果：仍因 Windows `tmp_path` 基础目录权限触发 `PermissionError [WinError 5]`，与前几轮一致，因此本轮继续以 `py_compile + docs contracts + direct harness` 作为主验收依据

---

## 9. 风险与遗留项

1. Windows `tmp_path` 仍可能触发 `PermissionError [WinError 5]`，因此本轮主验收仍以 `py_compile + docs contracts + direct harness` 为主
2. 本轮新增的是 gate maturity contract，不代表主项目 adapter 已经打开；当前只是在 manifest 中把“为何未打开”写成 machine-readable contract
3. 即使 `replace_gate = ready`，`ledger.cash` suite-wide parity、production IO、margin/short/house-rule、更广 calendar/corporate-action 边界仍未被冻结

---

## 10. 完成判定

本轮完成情况：

- [x] `shadow_suite_manifest.json` 已新增稳定 `gate_assessment`
- [x] `replace_gate` / `adapter_gate` / `rollout_gate` 的 status 与 blocker contract 已冻结
- [x] partial selector / non-shadow 模式不会误报正式 gate judgment
- [x] README / assessment / sequence / standalone plan 已同步回写
- [x] 验证已执行并记录结果

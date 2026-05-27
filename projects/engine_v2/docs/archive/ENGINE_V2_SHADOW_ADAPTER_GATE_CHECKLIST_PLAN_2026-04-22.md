# Engine V2 shadow adapter-gate checklist 冻结计划

**文档状态**: completed
**创建日期**: 2026-04-22
**适用范围**: `projects/engine_v2/` 独立子项目
**主线主题**: 在 `gate_assessment` 已拆开 `replace_gate / adapter_gate / rollout_gate` 之后，继续把 `adapter_gate` 从“只有 blocker 原因”推进到“可持续跟踪的 machine-readable checklist contract”

---

## 1. 背景

上一轮 `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_ROLLOUT_GATE_PLAN_2026-04-22.md` 已经完成：

- full-suite `v2_shadow` 现在会输出 `gate_assessment`
- 当前阶段判断已冻结为：
  - `replace_gate = ready`
  - `adapter_gate = not_ready`
  - `rollout_gate = not_ready`

但当前 `adapter_gate` 仍只有 blocker 列表，这仍有一个明显缺口：

1. blocker 只能说明“为什么现在不能开 gate”；
2. 但它不能说明“哪些前置项已经满足、哪些仍 blocked、哪些是 deferred”；
3. 因而下一轮继续推进时，调用方仍要靠长文档人工判断 adapter-gate 到底推进到了哪一步。

所以当前更高 ROI 的不是再开新 case，也不是直接碰主项目接入，而是把 `adapter_gate` 的成熟度继续压成更细的 machine-readable checklist。

---

## 2. 目标

本轮要完成：

1. 新增 `adapter_gate` 的 machine-readable checklist contract；
2. 让 checklist 至少区分：已满足、blocked、deferred；
3. 让 `rollout_gate` 也具备同风格 checklist，避免它继续只剩粗粒度 blocker 文案；
4. 同步回写 V2 文档，使“下一步到底该推进哪条 checklist item”不再只存在于叙事里。

---

## 3. 本轮范围

### 3.1 要做

- 新建本轮计划文档并持续回写进度
- 在 `projects/engine_v2/src/engine_v2/adapters/cli.py` 中为 `gate_assessment` 新增 checklist item 结构
- `adapter_gate` 至少冻结以下 checklist item：
  - `replace_gate_boundary_closed`
  - `fixed_shadow_only_boundary_lifted`
  - `suite_wide_ledger_cash_policy_decided`
  - `non_cli_adapter_contract_frozen`
- `rollout_gate` 至少冻结以下 checklist item：
  - `adapter_gate_open`
  - `production_runtime_surfaces_closed`
  - `default_entrypoint_cutover_approved`
- 对 `not_evaluated` 场景给出稳定空 checklist 或等价 contract
- 更新测试、README、索引、assessment、sequence、standalone plan 与 `docs/validation/pydantic.md`

### 3.2 不做

- 不新增 shadow case
- 不改变 runtime / bridge / accounting 语义
- 不真正打开 adapter gate
- 不做主项目接入
- 不重开 `Phase 4`

---

## 4. 为什么现有边界本身还不够对

上一轮虽然已经把 gate 分层了，但现在的 `adapter_gate` 仍只有“结果”和“原因”，缺少“进度坐标”。

这会带来三个问题：

1. 看不出 `replace_gate` 已完成这件事到底有没有被记成 adapter-gate 的已满足前置项；
2. 看不出 `suite_wide_ledger_cash` 是 blocked 还是明确 deferred；
3. 看不出下一轮应该优先推进哪一个 adapter-gate gap，而不是继续把注意力打散到别的 surface。

所以这轮要修正的，不是 case 覆盖本身，而是 gate-progress 表达层级还不够细。

---

## 5. 涉及文件

- `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_GATE_CHECKLIST_PLAN_2026-04-22.md`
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

1. 新建本计划文档，冻结 checklist 主线范围
2. 为 `gate_assessment` 新增 checklist helper 与 item contract
3. 为 full-suite `v2_shadow` 冻结 adapter/rollout checklist 内容
4. 为 non-shadow / partial selector 冻结 `not_evaluated` checklist contract
5. 更新测试与文档
6. 执行验证并回写本文档

---

## 7. 实施进度

- [x] 已创建本轮计划文档
- [x] checklist contract 已实现
- [x] 测试已回写
- [x] 文档已同步
- [x] 验证已执行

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

- full-suite `run_shadow_suite(engine_mode="v2_shadow")` 的 checklist 输出
- partial selector / `v1` / `v2` 模式的 `not_evaluated` checklist 行为

- 实测结果：
  - full-suite `v2_shadow` -> `stage = replace_gate_ready_adapter_gate_closed`
  - `adapter_gate.readiness_items = [(replace_gate_boundary_closed, ready), (fixed_shadow_only_boundary_lifted, blocked), (suite_wide_ledger_cash_policy_decided, deferred), (non_cli_adapter_contract_frozen, blocked)]`
  - `rollout_gate.readiness_items = [(adapter_gate_open, blocked), (production_runtime_surfaces_closed, blocked), (default_entrypoint_cutover_approved, blocked)]`
  - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`，`replace_gate.readiness_items = []`

---

## 9. 风险与遗留项

1. 这轮仍是 gate contract hardening，不代表 adapter gate 已经打开
2. Windows `tmp_path` 仍可能影响 targeted pytest，因此 direct harness 仍是主验收路径之一
3. checklist 只能让 progress 更可追踪，不会自动消除 `ledger.cash`、production IO、house-rule 等真实缺口

---

## 10. 完成判定

- [x] `gate_assessment` 已新增稳定 checklist contract
- [x] `adapter_gate` 与 `rollout_gate` 的 checklist item/status 已冻结
- [x] `not_evaluated` 场景行为稳定
- [x] 文档已回写
- [x] 验证已执行并记录

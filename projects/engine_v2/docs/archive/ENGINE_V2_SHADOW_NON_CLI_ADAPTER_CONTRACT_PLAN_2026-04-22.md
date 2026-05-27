# Engine V2 shadow non-CLI adapter contract checklist 冻结计划

**文档状态**: completed
**创建日期**: 2026-04-22
**适用范围**: `projects/engine_v2/` 独立子项目
**主线主题**: 把 `adapter_gate.readiness_items` 中过于粗粒度的 `non_cli_adapter_contract_frozen` 拆成更细的 machine-readable adapter contract checklist

---

## 1. 背景

上一轮 `projects/engine_v2/docs/ENGINE_V2_SHADOW_ADAPTER_GATE_CHECKLIST_PLAN_2026-04-22.md` 已完成：

- full-suite `v2_shadow` 的 `gate_assessment` 已具备 `replace_gate / adapter_gate / rollout_gate` 三层 maturity judgment；
- `adapter_gate.readiness_items` 也已开始显式区分 `ready / blocked / deferred`；
- 但其中仍保留了一个过大的 blocked item：`non_cli_adapter_contract_frozen`。

这个 item 虽然能说明“非 CLI adapter contract 还没冻结”，但还不能说明到底是哪一类 contract 没冻结：

1. 是 adapter 输入面没冻结；
2. 还是 adapter 输出面没冻结；
3. 还是调用边界/消费边界没冻结；
4. 还是由谁触发、谁拥有运行时目录与 artifact 生命周期这类 invocation ownership 没冻结。

结果就是：`adapter_gate` 虽然已经有 checklist，但这一块仍是“一个 blocked 大口袋”，后续推进仍然要靠人工阅读长文判断。

---

## 2. 目标

本轮要完成：

1. 把 `non_cli_adapter_contract_frozen` 拆成多个更小的 machine-readable checklist item；
2. 让这些 item 能直接表达“到底是哪一层 adapter contract 还没冻结”；
3. 保持当前结论不变：`adapter_gate` 仍然 `not_ready`，`rollout_gate` 仍然 `not_ready`；
4. 同步测试、README、索引、assessment、standalone 总计划与 validation 文档。

---

## 3. 本轮范围

### 3.1 要做

- 新建本轮计划文档并持续回写进度
- 在 `projects/engine_v2/src/engine_v2/adapters/cli.py` 中，把 `adapter_gate.readiness_items` 的非 CLI adapter contract 项拆细
- 至少冻结以下更细粒度 item：
  - `adapter_input_contract_frozen`
  - `adapter_output_contract_frozen`
  - `adapter_consumer_boundary_frozen`
  - `adapter_invocation_ownership_frozen`
- 保持 `blocking_reasons` 与 gate 顶层状态逻辑稳定，不把 checklist 拆细误写成 gate 已打开
- 更新测试、README、索引、assessment、sequence、standalone plan 与 `docs/validation/pydantic.md`

### 3.2 不做

- 不新增 shadow case
- 不改变 runtime / bridge / accounting 语义
- 不真正实现 CLI 之外的 adapter
- 不接入主项目默认入口
- 不打开 adapter gate 或 rollout gate

---

## 4. 为什么现有边界本身就不对

问题不在于“还差一个 blocker”，而在于当前这个 blocker 的边界本身就混了多种不同层级：

1. **输入 contract**  
   调用方交给 adapter 的 run-spec、selector、artifact policy、错误处理入口，和输出 contract 不是一回事。

2. **输出 contract**  
   adapter 向调用方暴露哪些 summary / manifest / artifact / diagnostic 字段，与输入怎么调用也不是一回事。

3. **消费边界**  
   “repo-local CLI-only `v2_shadow`” 只是当前消费边界，不等于未来所有 adapter caller 的 contract。

4. **调用 ownership**  
   谁负责创建运行目录、管理 artifact 生命周期、组织 shadow/full-suite 触发策略、决定失败语义，这又是另一层 contract。

把这四层混成一个 `non_cli_adapter_contract_frozen`，会带来三个直接问题：

1. 任意一个子问题稍有推进，manifest 仍然只能显示“整项 blocked”，进度不可见；
2. 后续主线无法判断优先冻结哪一层 contract，只能继续依赖长文叙事；
3. 调用方会误以为这是一个单点 blocker，但实际上它是四个不同边界未拆开。

所以这轮要修正的不是 V2 功能能力，而是 `adapter_gate` 中这条 contract gap 的建模方式本身不对。

---

## 5. 涉及文件

- `projects/engine_v2/docs/ENGINE_V2_SHADOW_NON_CLI_ADAPTER_CONTRACT_PLAN_2026-04-22.md`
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

1. 新建本计划文档，冻结本轮 contract-splitting 主线范围
2. 在 CLI gate assessment 中拆细 `non_cli_adapter_contract_frozen`
3. 回写 full-suite `v2_shadow` checklist contract 与测试断言
4. 更新 README / docs index / assessment / sequence / standalone 总计划
5. 执行验证并回写本文档

---

## 7. 实施进度

- [x] 已创建本轮计划文档
- [x] checklist 拆细已实现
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

- full-suite `run_shadow_suite(engine_mode="v2_shadow")`
- `main(["--case", "cash_runtime_contract", "--engine", "v1"])`

- 实测结果：
  - full-suite `v2_shadow` -> `case_count = 117`
  - `unexpected_diff_total = 0`
  - `stage = replace_gate_ready_adapter_gate_closed`
  - `replace_gate = ready`
  - `adapter_gate = not_ready`
  - `rollout_gate = not_ready`
  - `adapter_gate.readiness_items = [(replace_gate_boundary_closed, ready), (fixed_shadow_only_boundary_lifted, blocked), (suite_wide_ledger_cash_policy_decided, deferred), (adapter_input_contract_frozen, blocked), (adapter_output_contract_frozen, blocked), (adapter_consumer_boundary_frozen, blocked), (adapter_invocation_ownership_frozen, blocked)]`
  - `rollout_gate.readiness_items = [(adapter_gate_open, blocked), (production_runtime_surfaces_closed, blocked), (default_entrypoint_cutover_approved, blocked)]`
  - `main(["--case", "cash_runtime_contract", "--engine", "v1"])` -> `evaluation_scope = not_evaluated`，`replace_gate.readiness_items = []`

---

## 9. 风险与遗留项

1. 这轮只是在 manifest 中把 non-CLI adapter gap 拆细，不代表已经实现任何新的 non-CLI adapter surface
2. `adapter_gate` 仍然明确关闭，当前 checklist 只是把 blocked 原因从“一个大项”改成“四个 contract gap”
3. Windows `tmp_path` 权限问题仍未处理，targeted `pytest` 仍继续不作为本轮主验收路径

---

## 10. 完成判定

- [x] `adapter_gate.readiness_items` 已拆细非 CLI adapter contract 项
- [x] full-suite `v2_shadow` 的 machine-readable item id / status 已冻结
- [x] `adapter_gate` 顶层结论仍保持 `not_ready`
- [x] 文档已回写
- [x] 验证已执行并记录

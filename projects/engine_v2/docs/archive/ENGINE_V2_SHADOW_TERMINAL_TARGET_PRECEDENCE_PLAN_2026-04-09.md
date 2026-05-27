# Engine V2 shadow terminal target-precedence blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-09
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow suite 中继续补 terminal lineage 之后的 target-resolution precedence 证据，优先冻结 `incompatible_target` / `future_target` 不会在 post-cancel 场景下退化成 `inactive_target`

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_BOUNDARY_PLAN_2026-04-09.md` 完成并提交后，fixed shadow suite 已有：

- `case_count = 34`
- `expected_parity_verified = 26`
- `intentional_divergence_verified = 8`
- 已覆盖 `23` 类最小 parity blind-spot slice

上一轮已经把 terminal inactive-target boundary 的 action coverage 补齐：

- `cancel` / `modify` / `replace` 在 post-cancel terminal branch 之后都已能稳定产出 `inactive_target`
- terminal boundary 也不再只是 action-centric 的局部证据

但这还不是 target-resolution 的最终正确边界。

当前仍缺一层更细的 precedence 证据：

1. 当 terminal branch 之后的 control request 同时满足“target 已终止”和“symbol/side 不兼容”时，系统应优先落成 `incompatible_target`，而不是被吞成 `inactive_target`
2. 当 terminal branch 之后的 control request 指向一个更晚才出现的 target order 时，系统应优先落成 `future_target`，而不是被误判成 `inactive_target`

如果这层 precedence 不冻结，现有边界依然不够对：

- 看起来像“所有 terminal 之后的 control request 都叫 inactive target”
- 但真实合同应该是：先做 target 分类，再决定它是不是 inactive
- 否则 terminal branch 之后的 target-resolution 仍然是“结果相似但原因混淆”

因此下一轮收益最高的 supporting line，不是机械继续扩 case 数，而是先把 `incompatible_target` / `future_target` 相对 `inactive_target` 的 precedence 冻结出来。

---

## 2. 目标

**把 fixed shadow 再扩 2 个 expected-parity cases，补齐 terminal target-precedence 的高信号固定证据。**

本轮完成后应做到：

1. 新增 2 个 `expected_parity` shadow cases：
   - `legacy_next_open_gtc_replace_cancel_then_incompatible_stale_root_replace_rejected_parity`
   - `legacy_next_open_gtc_post_cancel_future_target_cancel_rejected_parity`
2. fixed shadow suite 从 `34` 个 case 扩到 `36` 个 case
3. `expected_parity_verified` 从 `26` 增到 `28`
4. parity blind-spot slice 从 `23` 类增到 `25` 类
5. fixed shadow 对 terminal target-resolution precedence 至少补齐到：
   - post-cancel `incompatible_target` 优先于 `inactive_target`
   - post-cancel `future_target` 优先于 `inactive_target`

---

## 3. 本轮范围

### 3.1 要做

1. 新增 `replace -> cancel -> incompatible stale-root replace rejected` parity case
2. 新增 `post-cancel future-target cancel rejected` parity case
3. 让 repo-local fixed-order V1 bridge 的 control-target classification 先区分：
   - `missing_target`
   - `unsupported_target`
   - `future_target`
   - `incompatible_target`
   - `inactive_target`
4. 更新 fixed shadow registry / manifest contract / 覆盖计数 / CLI tests
5. 更新 V2 文档索引、replace-gate assessment、next-step sequence 与 standalone plan 的进度快照

### 3.2 不做

- 不重开 `Phase 4 forced-closeout / house-rule`
- 不把 fixed shadow 扩成完整 control-target matrix
- 不顺手扩 missing-target parity case，只在本轮所需 helper 中保持兼容
- 不扩 Web / AI / 主项目默认入口
- 不把 repo-local V1 bridge 演变成通用 replay / resolution framework

---

## 4. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_PRECEDENCE_PLAN_2026-04-09.md`
4. `projects/engine_v2/docs/README.md`
5. `projects/engine_v2/README.md`
6. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
7. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
8. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
9. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
10. `docs/README.md`

---

## 5. 分步计划

### Step 1 - 文档落盘并锁定 blind spot

- 新建本实施文档
- 明确本轮只做 terminal target-precedence，不扩完整 target matrix
- 先更新文档索引，再进入代码改动

### Step 2 - 收口 repo-local target classification

- 为 fixed shadow bridge 补最小 control-target classification helper
- 优先保证 `future / incompatible / inactive` precedence 与当前 V2 simulator 合同一致
- 不扩成新的通用 abstraction layer

### Step 3 - 扩 fixed shadow cases 与测试

- 新增 2 个 expected-parity cases
- 更新 suite manifest summary / coverage counts / CLI assertions

### Step 4 - 验证、回写与提交

- 跑 fixed shadow targeted tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 回填实际结果、风险与下一步建议
- 完成后提交保存，再进入下一轮主线

---

## 6. 实施进度

- [x] Step 1 已完成：本轮 blind spot 已定义为 terminal `future / incompatible` target precedence
- [x] Step 2 已完成：为 fixed shadow bridge 补了最小 target classification helper
- [x] Step 3 已完成：新增 2 个 parity cases 并更新了 suite contract
- [x] Step 4 已完成：验证、文档回写与提交保存已完成

---

## 7. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_target_precedence
```

通过门槛：

- 新增 2 个 terminal target-precedence parity case 通过
- fixed shadow 全量 `unexpected_diffs=0`
- 文档合同测试通过
- 无非预期旧 case 回归

---

## 8. 风险与遗留项

1. 本轮即使补齐 `future / incompatible` precedence，也不代表 missing / unsupported / inactive 的完整矩阵已做完
2. 如果 repo-local V1 bridge 需要补 helper，应控制在“先分类、后复用既有 rejection builder”的最小范围内
3. terminal branch 之后的 target-resolution 仍然只在 fixed shadow evidence 层冻结，不代表 runtime-scale coverage 已打开

---

## 9. 完成判定

完成必须同时满足：

1. 2 个新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `36` / `28` / `8`
3. CLI shadow / V2 tests / doc-contract tests 均通过
4. 本文档已回填实际结果、风险与下一步建议
5. 本轮改动已提交保存

---

## 10. 完成后回填区

### 10.1 实际新增 case

- `legacy_next_open_gtc_replace_cancel_then_incompatible_stale_root_replace_rejected_parity`
- `legacy_next_open_gtc_post_cancel_future_target_cancel_rejected_parity`

### 10.2 实际实现结果

- fixed shadow suite 已从 `34` 个 case 扩到 `36` 个 case
- `expected_parity_verified` 已从 `26` 增到 `28`
- `intentional_divergence_verified` 保持 `8`
- parity blind-spot slice 已从 `23` 类增到 `25` 类
- `replace -> cancel(new leaf)` 之后，更晚再来的 stale-root wrong-side `replace` request 现稳定冻结为 `incompatible_control_target`
- post-cancel terminal branch 之后，更晚再来的 future-order `cancel` request 现稳定冻结为 `future_target`

### 10.3 bridge 结果

- 本轮已补最小 repo-local V1 bridge target classification helper
- fixed shadow control target 现已先区分 `missing / unsupported / future / incompatible / inactive`
- 随后复用既有 structured rejection builder 落成 `invalid_control_target` / `incompatible_control_target`
- 这说明 terminal target-resolution 已开始从“只看最终 inactive 结果”，收口到“先分类、后拒绝”的 precedence contract

### 10.4 实际验证结果

已执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_target_precedence
```

实际结果：

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `46 passed`
- `python -m pytest projects/engine_v2/tests -q` -> `208 passed`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
- 全量 fixed shadow CLI suite -> `36` 个 case 全部 `unexpected_diffs=0`

### 10.5 下一步建议

下一轮若继续沿 fixed shadow supporting line 推进，优先级最高的方向应转向：

1. `missing_target` / `unsupported_target` 在 terminal branch 后的固定证据
2. 更深 multi-branch future/incompatible crossover
3. 继续保持 `Phase 4` deferred，不主动扩大 forced-closeout / house-rule 状态空间

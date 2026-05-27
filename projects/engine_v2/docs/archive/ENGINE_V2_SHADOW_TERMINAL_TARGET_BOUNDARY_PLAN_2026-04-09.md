# Engine V2 shadow terminal target-boundary blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-09
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow suite 中继续补 terminal lineage 进入 cancel terminal branch 之后的 target-boundary 证据，优先冻结 post-cancel `replace` action 对 stale root 与 cancelled leaf 的 inactive-target rejection parity

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_POST_CANCEL_TARGET_RESOLUTION_PLAN_2026-04-09.md` 完成并提交后，fixed shadow suite 已有：

- `case_count = 32`
- `expected_parity_verified = 24`
- `intentional_divergence_verified = 8`
- 已覆盖 `21` 类最小 parity blind-spot slice

上一轮已经把 post-cancel target-resolution 的两条关键边界冻结出来：

- `replace -> cancel(new leaf)` 之后，指向旧 root 的 `cancel` 应该是 `invalid_control_target`
- `replace -> modify(active leaf) -> cancel` 之后，指向已取消 leaf 的 `modify` 应该是 `invalid_control_target`

但当前 fixed shadow 的 terminal boundary 仍有一个结构性缺口：

- inactive-target rejection 已在 `cancel` / `modify` action 上有证据；
- 但 `replace` action 仍没有对应的 fixed parity evidence；
- 这会让“terminal target boundary”看起来像是按 action 分裂出来的偶然结果，而不是先按 target state 分类、再由 action 继承同一 inactive-target contract。

换句话说，现有边界本身仍然不够对：

1. 现在看起来更像“`cancel`/`modify` 在 post-cancel 场景下被特判了”，而不是“terminal lineage 后所有 control action 都先经过同一 target-resolution gate”
2. 如果 `replace` action 没有固定证据，target-boundary 仍然是 action-centric 的，而不是 target-state-centric 的
3. 这样会让后续更深的 inactive / missing / incompatible / future crossover 难以判断到底是在扩 target state，还是只是在补 action 漏洞

因此下一轮最高收益的 supporting line，不是直接重开更大矩阵，而是先把 `replace` 这条 action coverage 补齐，让 terminal inactive-target boundary 真正按 target state 收口。

---

## 2. 目标

**把 fixed shadow 再扩 2 个 expected-parity cases，补齐 post-cancel terminal inactive-target boundary 的 replace-action coverage。**

本轮完成后应做到：

1. 新增 2 个 `expected_parity` shadow cases：
   - `legacy_next_open_gtc_replace_cancel_then_stale_root_replace_rejected_parity`
   - `legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_replace_rejected_parity`
2. fixed shadow suite 从 `32` 个 case 扩到 `34` 个 case
3. `expected_parity_verified` 从 `24` 增到 `26`
4. parity blind-spot slice 从 `21` 类增到 `23` 类
5. fixed shadow 对 post-cancel terminal boundary 的 action coverage 至少补齐到：
   - stale root terminal `cancel`
   - inactive leaf terminal `modify`
   - stale root terminal `replace`
   - inactive leaf terminal `replace`

---

## 3. 本轮范围

### 3.1 要做

1. 新增 `replace -> cancel -> stale-root replace rejected` parity case
2. 新增 `replace -> modify -> cancel -> inactive-leaf replace rejected` parity case
3. 更新 fixed shadow registry / manifest contract / 覆盖计数 / CLI tests
4. 如有需要，只补 repo-local V1 bridge 的最小 terminal inactive-target handling，不扩成更大 target matrix
5. 更新 V2 文档索引、replace-gate assessment、next-step sequence 与 standalone plan 的进度快照

### 3.2 不做

- 不重开 `Phase 4 forced-closeout / house-rule`
- 不一次性扩 missing / incompatible / future target 的完整 fixed shadow 矩阵
- 不扩 Web / AI / 主项目默认入口
- 不把 fixed shadow 演变成 runtime-scale coverage
- 不为了后续 blind spot 预先引入新的通用 bridge framework

---

## 4. 涉及文件

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
2. `projects/engine_v2/tests/test_cli_shadow.py`
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_TERMINAL_TARGET_BOUNDARY_PLAN_2026-04-09.md`
4. `projects/engine_v2/docs/README.md`
5. `projects/engine_v2/README.md`
6. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
7. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
8. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
9. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
10. `docs/README.md`

---

## 5. 分步计划

### Step 1 - 文档落盘并锁定边界

- 新建本实施文档
- 明确本轮只做 terminal inactive-target boundary 的 `replace` action coverage
- 先更新文档索引，再进入代码改动

### Step 2 - 扩 fixed shadow cases

- 在 CLI shadow registry 中新增 2 个 expected-parity cases
- 复用现有 post-cancel target-resolution 最小结构，不扩大状态树
- 优先保持 signal 更集中，避免一次性混入 missing / incompatible / future target

### Step 3 - 收口测试合同

- 更新 suite registry、manifest summary、coverage axis counts
- 为两个新 case 各自补充 CLI-level assertions

### Step 4 - 验证与回写

- 跑 fixed shadow targeted tests、全量 V2 tests、文档合同测试与全量 CLI shadow suite
- 把实际结果、风险与下一步建议回写到本计划文档
- 完成后提交保存，再进入下一轮主线

---

## 6. 实施进度

- [x] Step 1 已完成：本轮 blind spot 已定义为 terminal inactive-target boundary 的 `replace` action coverage
- [x] Step 2 已完成：新增 2 个 post-cancel `replace` rejection parity cases
- [x] Step 3 已完成：suite contract / coverage counts / CLI tests 已同步更新
- [x] Step 4 已完成：验证、文档回写与提交保存已完成

---

## 7. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_target_boundary
```

通过门槛：

- 新增 2 个 terminal target-boundary parity case 通过
- fixed shadow 全量 `unexpected_diffs=0`
- 文档合同测试通过
- 无非预期旧 case 回归

---

## 8. 风险与遗留项

1. 本轮如果没有新增 bridge helper，也不代表 terminal target matrix 已完成；它只说明当前 inactive-target branch 的 `replace` action 也能沿用同一 contract
2. 本轮完成后，仍然没有 fixed evidence 覆盖 missing / incompatible / future target 在 terminal branch 后的 crossover
3. 如果新增 case 触发的是桥接层异常而不是 parity diff，仍应优先用最小 helper 收口，而不是把 repo-local V1 bridge 扩成通用 replay 系统

---

## 9. 完成判定

完成必须同时满足：

1. 2 个新 case 已写入 fixed shadow registry
2. suite summary 已更新到 `34` / `26` / `8`
3. CLI shadow / V2 tests / doc-contract tests 均通过
4. 本文档已回填实际结果、风险与下一步建议
5. 本轮改动已提交保存

---

## 10. 完成后回填区

### 10.1 实际新增 case

- `legacy_next_open_gtc_replace_cancel_then_stale_root_replace_rejected_parity`
- `legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_replace_rejected_parity`

### 10.2 实际实现结果

- fixed shadow suite 已从 `32` 个 case 扩到 `34` 个 case
- `expected_parity_verified` 已从 `24` 增到 `26`
- `intentional_divergence_verified` 保持 `8`
- parity blind-spot slice 已从 `21` 类增到 `23` 类
- `replace -> cancel(new leaf)` 之后，更晚再来的 stale-root `replace` request 现稳定冻结为 `invalid_control_target`
- `replace -> modify(active leaf) -> cancel` 之后，更晚再来的 leaf-target `replace` request 现稳定冻结为 `invalid_control_target`

### 10.3 bridge 结果

- 本轮未再新增 repo-local V1 bridge helper
- 上一轮补的最小 invalid-control rejection helper 已足以跨 `cancel / modify / replace` action 复用
- 这说明 terminal inactive-target boundary 已开始从 action-centric 证据，收口为 target-state-centric contract

### 10.4 实际验证结果

已执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_terminal_target_boundary
```

实际结果：

- `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `44 passed`
- `python -m pytest projects/engine_v2/tests -q` -> `206 passed`
- `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
- 全量 fixed shadow CLI suite -> `34` 个 case 全部 `unexpected_diffs=0`

### 10.5 下一步建议

下一轮若继续沿 fixed shadow supporting line 推进，优先级最高的方向应转向：

1. terminal lineage 后 `missing / incompatible / future target` 与已冻结 inactive-target contract 的 crossover
2. 继续保持 `Phase 4` deferred，不主动扩大 forced-closeout / house-rule 状态空间

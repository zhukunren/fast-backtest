# Engine V2 shadow post-cancel target-resolution blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-09
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow suite 中继续补 post-cancel target-resolution 的剩余高信号 blind spot，优先冻结 `replace -> cancel` 后 stale root 不再被当作 stale-ignore，以及 `replace -> modify -> cancel` 后 inactive leaf control 被显式拒绝的 parity evidence

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_MIXED_LINEAGE_CANCEL_RUNTIME_PLAN_2026-04-09.md` 完成并提交后，fixed shadow suite 已有：

- `case_count = 30`
- `expected_parity_verified = 22`
- `intentional_divergence_verified = 8`
- 已覆盖 `19` 类最小 parity blind-spot slice

最近两轮已经把 mixed `replace + modify + cancel` runtime 补进 fixed shadow，但 replace gate 还缺一个更细的 target-resolution blind spot：

- 当 active leaf 已经被 `cancel` 终止后，后续 control request 再指向同一 lineage 时，系统是否会从“stale ignore”正确切换到“invalid inactive target rejection”；
- `replace -> cancel(new leaf)` 之后，如果又来了指向旧 root 的 control request，是否仍会误被当作 stale ancestor ignore；
- `replace -> modify(active leaf) -> cancel` 之后，如果又来了指向刚被取消 leaf 的 control request，是否会稳定产出 `invalid_control_target`，而不是 silent no-op 或错误 ack。

如果这块继续空着，fixed shadow 仍无法稳定回答：

1. stale-lineage ignore 与 inactive-target rejection 在 cancel terminal branch 之后是否真的有清晰边界；
2. 现有 replace / modify / cancel / stale-lineage supporting lines 是否能在 post-cancel target-resolution 上正确拼接，而不是只在各自单独切片中成立。

---

## 2. 目标

**把 fixed shadow 再扩 2 个 expected-parity cases，补上 post-cancel target-resolution blind spot。**

本轮完成后应做到：

1. 新增 2 个 `expected_parity` shadow cases：
   - `legacy_next_open_gtc_replace_cancel_then_stale_root_rejected_parity`
   - `legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_rejected_parity`
2. fixed shadow suite 从 `30` 个 case 扩到 `32` 个 case；
3. `expected_parity_verified` 从 `22` 增到 `24`；
4. parity blind-spot slice 从 `19` 类增到 `21` 类；
5. repo-local fixed-order V1 bridge 如遇 post-cancel invalid-target gap，只允许补最小结构化 rejection helper，不扩成通用 control-replay 框架。

---

## 3. 范围

### 3.1 要做

1. 新增 `replace -> cancel -> stale-root control rejected` parity case
2. 新增 `replace -> modify -> cancel -> inactive-leaf control rejected` parity case
3. 更新 fixed shadow registry / manifest contract / 覆盖计数 / CLI tests
4. 如有需要，补 repo-local V1 bridge 的 post-cancel `invalid_control_target` 最小 rejection helper
5. 更新 V2 文档索引、replace gate assessment、next-step sequence 与 standalone plan 的进度快照

### 3.2 不做

- 不重开 `Phase 4 forced-closeout / house-rule`
- 不扩 Web / AI / 主项目默认入口
- 不顺手把 fixed shadow 扩成 baseline 大重构
- 不扩 unrelated payload / report surface
- 不把 stale-target / invalid-target 全量矩阵一次性做完

---

## 4. 为什么现在做这条线

### 4.1 这是 mixed cancel runtime 的自然下一跳

上一轮已经证明：

- same-day `modify -> replace -> cancel(new leaf)` 可以 parity；
- `replace -> modify(active leaf) -> cancel` residual continuation 可以 parity。

但这些 case 仍停在 cancel terminal branch 当下，没有继续验证 terminal branch 之后的 control target-resolution 是否正确。

### 4.2 这能补齐 stale-ignore 与 inactive-reject 的边界证据

当前 fixed shadow 已有：

- stale ancestor cancel ignored
- stale ancestor modify ignored
- competing stale replace ignored
- same-day replace -> cancel(new leaf)
- mixed replace -> modify -> cancel residual

下一步最有价值的不是重复这些独立动作，而是验证：

- cancel 之前是 stale ignore；
- cancel 之后则应变成 inactive-target rejection。

### 4.3 这比继续扩更深状态树更高收益

先把 target-resolution 的边界做清楚，收益比直接跳到更深 multi-branch lineage tree 更高，因为：

- 信号更集中；
- 容易归因；
- 一旦失败，几乎可以直接定位在 active-leaf / lineage-root / inactive-target 合同，而不是被更大状态空间放大。

---

## 5. 实施设计

### 5.1 Case A - `legacy_next_open_gtc_replace_cancel_then_stale_root_rejected_parity`

**目的**

冻结 `replace -> cancel(new leaf)` 之后，旧 root 再被 control request 命中时应转为 `invalid_control_target` 的最小 parity evidence。

**最小结构**

- 单 symbol / next-open / buy-side / GTC
- root 先被 replace 成 leaf
- leaf 随后被 cancel
- 更晚再来一个指向旧 root 的 `cancel`
- V1 shadow 与 V2 都应输出：
  - `replace_acknowledged`
  - `cancel_acknowledged`
- 且更晚那笔 stale-root control request 应显式产出：
  - `invalid_control_target`
  - `target_lookup_status = inactive_target`
- 不能再被当作 stale ancestor ignore

**想冻结的问题**

- cancel terminal branch 之后，stale target 与 inactive target 的边界是否稳定；
- stale-root request 不会在 lineage 已终止后被继续 silent ignore。

### 5.2 Case B - `legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_rejected_parity`

**目的**

冻结 `replace -> modify(active leaf) -> cancel` 之后，针对已取消 leaf 的后续 control request 会被稳定拒绝。

**最小结构**

- 单 symbol / next-open / buy-side / GTC
- root 先部分成交，再 replace 到 leaf
- leaf 再部分成交，并收到 `modify`
- leaf 随后被 `cancel`
- 更晚再来一笔指向该 leaf 的 `modify`
- V1 shadow 与 V2 都应保持：
  - `replace_acknowledged`
  - `modify_acknowledged`
  - `cancel_acknowledged`
- 更晚那笔 control request 应显式产出：
  - `invalid_control_target`
  - `target_lookup_status = inactive_target`

**想冻结的问题**

- active leaf 一旦进入 cancel terminal branch，后续 control 是否稳定被视为 inactive target；
- repo-local V1 bridge 是否需要最小 invalid-target rejection helper 才能和 V2 保持 parity。

### 5.3 边界约束

本轮仍是 fixed shadow supporting line，不做：

- future-target / missing-target / incompatible-target 的全量 fixed shadow 矩阵
- 更深三步以上 multi-replace tree
- forced-closeout / house-rule
- multi-symbol / short-side 扩展
- 通用 replay 框架抽象

---

## 6. 预期改动点

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 2 个 shadow cases
   - 视需要补 post-cancel invalid-target rejection helper
2. `projects/engine_v2/tests/test_cli_shadow.py`
   - 更新 registry / manifest / coverage contract
   - 新增 2 个 case tests
3. `projects/engine_v2/docs/README.md`
4. `projects/engine_v2/README.md`
5. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
6. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
7. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
8. `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
9. `docs/README.md`

---

## 7. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_post_cancel_target_resolution
```

通过门槛：

- 新增 2 个 post-cancel parity case 通过
- fixed shadow 全量 `unexpected_diffs=0`
- 文档合同测试通过
- 无非预期旧 case 回归

---

## 8. 完成后文档状态

本轮完成后，文档应回填为：

- fixed shadow suite 已从 `30` 个 case 扩到 `32` 个 case
- `expected_parity_verified = 24`
- `intentional_divergence_verified = 8`
- blind-spot slice 扩到 `21` 类
- 下一步推荐转向更深的 post-cancel target-resolution blind spot，优先仍是 terminal lineage 之后与 inactive / missing / incompatible / future target 边界交叉的固定证据；若此类 blind spot 价值下降，再评估是否继续保持 deferred 状态

本轮实际回填结果：

- fixed shadow 已新增：
  - `legacy_next_open_gtc_replace_cancel_then_stale_root_rejected_parity`
  - `legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_rejected_parity`
- repo-local fixed-order V1 bridge 已补最小 invalid-control rejection helper，使 post-cancel inactive target 能结构化落成 `invalid_control_target`
- `projects/engine_v2/tests/test_cli_shadow.py -q` 已通过，现为 `42 passed`
- `projects/engine_v2/tests -q` 已通过，现为 `204 passed`
- `tests/test_documentation_contracts.py -q` 已通过，现为 `3 passed`
- 全量 fixed shadow CLI suite 已通过，`unexpected_diffs=0`

---

## 9. 完成状态

- [x] 已确定下一轮 supporting mainline 聚焦 post-cancel target-resolution blind spot
- [x] 已新增 `legacy_next_open_gtc_replace_cancel_then_stale_root_rejected_parity`
- [x] 已新增 `legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_rejected_parity`
- [x] 已补齐测试与文档
- [x] 已完成验证并提交保存

# Engine V2 shadow mixed-lineage cancel-runtime blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-09
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow suite 中继续补 mixed `replace + modify + cancel` lineage runtime 的剩余高信号 blind spot，优先冻结同日 `modify -> replace -> cancel(new leaf)` 与跨日 `replace -> modify(active leaf) -> cancel` 两类 parity evidence

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_MIXED_LINEAGE_RUNTIME_PLAN_2026-04-09.md` 完成并提交后，fixed shadow suite 已有：

- `case_count = 28`
- `expected_parity_verified = 20`
- `intentional_divergence_verified = 8`
- 已覆盖 `17` 类最小 parity blind-spot slice

最近一轮已经把 mixed `replace + modify` runtime 补进 fixed shadow，但 replace gate 仍缺一个很具体的 blind spot：

- mixed lineage runtime 进入 `cancel` 终止分支后，active leaf 是否仍然和 V1 保持同样的 target / remaining / terminal facts；
- 同日 `modify -> replace` 之后立刻 `cancel(new leaf)` 时，是否仍能证明 control sequence 是先 modify、再 replace、再 cancel，而不是把 cancel 误打到旧 lineage target；
- 跨日 `replace -> modify(active leaf)` 之后再 cancel 时，是否仍能证明 cancel 的 remaining quantity 继承 lineage-total residual，而不是回退成 leaf-local 口径。

如果这块继续空着，fixed shadow 仍无法稳定回答：

1. mixed replace+modify runtime 一旦走到 cancel terminal branch，V2 是否仍与 V1 保持同一条最小 lineage evidence；
2. 现有 replace / modify / cancel supporting lines 是否真的能在 mixed runtime 上正确拼接，而不是只在各自独立切片里成立。

---

## 2. 目标

**把 fixed shadow 再扩 2 个 expected-parity cases，补上 mixed `replace + modify + cancel` lineage runtime 的 cancel terminal branch。**

本轮完成后应做到：

1. 新增 2 个 `expected_parity` shadow cases：
   - `legacy_next_open_gtc_modify_replace_cancel_same_day_parity`
   - `legacy_next_open_gtc_replace_modify_cancel_residual_parity`
2. fixed shadow suite 从 `28` 个 case 扩到 `30` 个 case；
3. `expected_parity_verified` 从 `20` 增到 `22`；
4. parity blind-spot slice 从 `17` 类增到 `19` 类；
5. 如 fixed shadow 暴露 repo-local fixed-order V1 bridge 缺口，只允许补最小 supporting helper，不扩成通用 lineage replay framework。

---

## 3. 范围

### 3.1 要做

1. 新增同日 `modify -> replace -> cancel(new leaf)` parity case
2. 新增跨日 `replace -> modify(active leaf) -> cancel` residual parity case
3. 更新 fixed shadow registry / manifest contract / 覆盖计数 / CLI tests
4. 如有需要，补 repo-local V1 bridge 对 mixed cancel runtime 的最小 lineage helper
5. 更新 V2 文档索引、replace gate assessment、next-step sequence 与 standalone plan 的进度快照

### 3.2 不做

- 不重开 `Phase 4 forced-closeout / house-rule`
- 不扩 Web / AI / 主项目默认入口
- 不把 fixed shadow supporting line 膨胀成 baseline 大重构
- 不顺手扩 unrelated payload / report surface

---

## 4. 为什么现在做这条线

### 4.1 这是 mixed lineage runtime 的自然下一跳

上一轮已经证明：

- same-day `modify -> replace` crossover 可以 parity；
- `replace -> modify(active leaf)` residual continuation 可以 parity。

但这两类 case 都没有把 runtime 走到 `cancel` terminal branch，所以仍缺少 mixed runtime 的完整闭环证据。

### 4.2 这比重开 forced-closeout 更高收益

当前 replace gate 仍处在 fixed shadow blind-spot 收口阶段。相比重开更大的状态空间，先补 mixed cancel terminal branch：

- 信号更集中；
- 归因更清楚；
- 如果 V1 bridge 或 V2 runtime 有问题，也更容易锁定在 lineage/control 合同，而不是被 forced-closeout 噪声放大。

### 4.3 这能直接验证现有边界是否真的拼得起来

当前 supporting lines 已分别冻结了：

- replace runtime
- modify runtime
- cancel runtime
- stale lineage ignore
- lineage-total residual

下一步最有价值的不是重复单动作 case，而是验证这些合同在 mixed runtime 上能否闭环组合。

---

## 5. 实施设计

### 5.1 Case A - `legacy_next_open_gtc_modify_replace_cancel_same_day_parity`

**目的**

冻结同日 `modify -> replace -> cancel(new leaf)` 的最小 parity evidence。

**最小结构**

- 单 symbol / next-open / buy-side / GTC
- 旧 root 在当天 attempt 后先收到 `modify`
- 同日随后收到 `replace`
- 同日最后再 `cancel` 新 leaf
- V1 shadow 与 V2 都应输出：
  - `modify_acknowledged`
  - `replace_acknowledged`
  - `cancel_acknowledged`
- cancel target 必须是 replacement leaf，而不是旧 root
- 终态不应再出现后续 fill

**想冻结的问题**

- same-day mixed control sequence 是否稳定；
- replace 之后的 active leaf 是否立刻成为 cancel target；
- modify 事件不会把后续 cancel target 弄回旧 lineage id。

### 5.2 Case B - `legacy_next_open_gtc_replace_modify_cancel_residual_parity`

**目的**

冻结跨日 `replace -> modify(active leaf) -> cancel` 的 lineage-total residual cancel parity。

**最小结构**

- 单 symbol / next-open / buy-side / GTC
- root 先发生部分成交
- 后续 replace 到新 leaf
- 新 leaf 再发生部分成交
- 之后对 active leaf 做 `modify`
- 同日或下一日 `cancel` active leaf
- V1 shadow 与 V2 都应保持：
  - `replace_acknowledged`
  - `modify_acknowledged`
  - `cancel_acknowledged`
- cancel 前后的 remaining quantity 必须服从 lineage-total residual，而不是 leaf-local reopened quantity

**想冻结的问题**

- mixed runtime 进入 cancel terminal branch 后，remaining / rejection metadata / terminal order facts 是否仍一致；
- repo-local V1 bridge 是否需要最小 lineage helper 才能正确描述 cancel terminal branch。

### 5.3 边界约束

本轮仍是 fixed shadow supporting line，不做：

- 更深三步以上 multi-replace tree；
- forced-closeout / house-rule；
- multi-symbol / short-side 扩展；
- 通用 replay 框架抽象。

---

## 6. 预期改动点

1. `projects/engine_v2/src/engine_v2/adapters/cli.py`
   - 新增 2 个 shadow cases
   - 如有需要，补 repo-local fixed-order V1 bridge 的 mixed cancel lineage helper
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
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_mixed_cancel_runtime
```

通过门槛：

- 新增 2 个 mixed cancel parity case 通过
- fixed shadow 全量 `unexpected_diffs=0`
- 文档合同测试通过
- 无非预期旧 case 回归

---

## 8. 完成后文档状态

本轮完成后，文档应回填为：

- fixed shadow suite 已从 `28` 个 case 扩到 `30` 个 case
- `expected_parity_verified = 22`
- `intentional_divergence_verified = 8`
- blind-spot slice 扩到 `19` 类
- 下一步推荐转向更深的 mixed lineage runtime，优先 mixed cancel terminal branch 之后再叠加 stale-target crossover 这类尚未冻结的 blind spot；若此类 blind spot 价值下降，再考虑是否继续保持 deferred 状态

本轮实际回填结果：

- fixed shadow 已新增：
  - `legacy_next_open_gtc_modify_replace_cancel_same_day_parity`
  - `legacy_next_open_gtc_replace_modify_cancel_residual_parity`
- `projects/engine_v2/tests/test_cli_shadow.py -q` 已通过，现为 `40 passed`
- `projects/engine_v2/tests -q` 已通过，现为 `202 passed`
- `tests/test_documentation_contracts.py -q` 已通过，现为 `3 passed`
- 全量 fixed shadow CLI suite 已通过，`unexpected_diffs=0`
- repo-local fixed-order V1 bridge 这轮未再新增 lineage helper，说明现有 active-leaf / lineage-total residual 合同已足以承载 mixed cancel terminal branch

---

## 9. 完成状态

- [x] 已确定下一轮 supporting mainline 聚焦 mixed `replace + modify + cancel` lineage runtime
- [x] 已新增 `legacy_next_open_gtc_modify_replace_cancel_same_day_parity`
- [x] 已新增 `legacy_next_open_gtc_replace_modify_cancel_residual_parity`
- [x] 已补齐测试与文档
- [x] 已完成验证并提交保存

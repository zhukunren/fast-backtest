# Engine V2 shadow mixed-lineage runtime blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-09
**完成日期**: 2026-04-09
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow suite 中继续补 mixed replace+modify lineage runtime 的剩余高信号 blind spot，优先冻结 same-day `modify -> replace` crossover 与 `replace -> modify(active leaf)` residual continuation 两类 parity evidence

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_LINEAGE_RUNTIME_PLAN_2026-04-09.md` 完成后，fixed shadow suite 已有：

- `case_count = 26`
- `expected_parity = 18`
- `intentional_divergence = 8`
- 已补 15 类最小 parity blind-spot slice：
  - same-day proceeds
  - same-day cash-chain partial fill
  - rank competition
  - shared bar liquidity queue
  - sell-side position-limit partial fill
  - GTC resting-priority queue
  - GTC replacement-leaf priority reset
  - GTC cancel acknowledged
  - GTC modify in place
  - GTC replace-then-cancel-new-leaf
  - GTC multi-modify-then-cancel
  - GTC stale-cancel-ignored
  - GTC stale-competing-replace-ignored
  - GTC stale-modify-ignored
  - GTC multi-replace-chain

当前 replace-gate assessment 已把下一步建议收敛为：

- 更深或 mixed replace+modify lineage runtime

其中最有价值、且已经有 baseline 参考但还没有 fixed shadow parity evidence 的两块是：

1. same-day `modify -> replace` crossover；
2. `replace -> modify(active leaf)` 之后，remaining quantity 是否继续遵守 lineage-total residual。

如果这两块继续空着，fixed shadow 仍然无法稳定回答：

- modify 的状态是否会在 later same-day replace 时被正确冻结进 replacement terminal facts；
- replacement leaf 在被 modify 后，后续 fill / residual 是否还是沿 lineage-total 而不是 leaf-local reopen。

---

## 2. 本轮目标

本轮只推进一个 supporting mainline：

**把 fixed shadow 扩到 mixed replace+modify lineage runtime，并补 2 条新的 parity evidence。**

具体目标：

1. 新增 2 个 `expected_parity` shadow cases：
   - `legacy_next_open_gtc_modify_then_replace_same_day_parity`
   - `legacy_next_open_gtc_replace_modify_residual_parity`
2. 冻结 same-day `modify -> replace` crossover 的最小合同：
   - `modify_acknowledged` 与 `replace_acknowledged` 顺序稳定
   - replacement terminal facts 继承 modify 后的 requested quantity / limit-price
3. 冻结 `replace -> modify(active leaf)` residual continuation 的最小合同：
   - active leaf modify 仍只作用于当前 leaf
   - later fill / residual 继续按 lineage-total 口径推进
4. 如 fixed shadow 暴露 repo-local fixed-order V1 bridge 缺口，只允许补最小 supporting helper，不扩通用 lineage replay framework

---

## 3. 为什么现在做这个，而不是做别的

### 3.1 为什么不是继续机械扩更多 replace-only case

replace-only blind spot 已经补到：

- replace priority reset
- replace-then-cancel-new-leaf
- stale competing replace ignore
- multi-replace chain

继续堆类似 replace-only case 的收益已经明显下降。

### 3.2 为什么先做 same-day `modify -> replace`

这个 blind spot 直接验证 mixed control sequencing：

1. same-day control timing 之前已经在 shadow 里修正；
2. 但还没有 fixed evidence 证明 modify 后的状态会被 later same-day replace 正确继承；
3. 如果这一点不冻结，`replace_acknowledged` / terminal rejection / later fill 都可能带错 quantity 语义。

### 3.3 为什么同时做 `replace -> modify(active leaf)` residual continuation

这条线正好补另一半：

1. replace 已经发生；
2. 后续 modify 命中的是当前 active leaf；
3. 需要证明 remaining quantity 继续沿 lineage-total，而不是把 modified leaf 当成新的 reopen size。

所以这两个 case 组合起来，能把 mixed replace+modify runtime 从“有 baseline 但无 shadow gate”推进到“有 fixed parity evidence”。

---

## 4. 本轮范围

### 4.1 要做

1. 在 fixed shadow registry 中新增 2 个 parity cases；
2. 为这 2 个 case 补专项测试与 suite manifest contract；
3. 更新 V2 README / docs 索引 / replace-gate assessment / sequence snapshot / standalone plan / baseline diff；
4. 如有必要，仅在 repo-local fixed-order V1 bridge 中补最小 supporting helper

### 4.2 明确不做

本轮明确不做：

- 不重开 `Phase 4`
- 不扩通用 lineage graph / replay framework
- 不新增主项目接入
- 不扩写和 fixed shadow 无关的 baseline / web / ai 主线
- 不把这轮工作滑向 mixed long/short forced-closeout 组合空间

---

## 5. 关键设计决定

### 5.1 `modify -> replace` 只冻结最小顺序与 terminal facts

本轮不去做完整 control-history replay。
只冻结最小必需事实：

1. `modify_acknowledged`
2. `replace_acknowledged`
3. root terminal `order_replaced` 的 residual / terminal facts 已吸收 modify 后状态
4. later fill 只来自 replacement leaf

### 5.2 `replace -> modify(active leaf)` 只冻结 active-leaf residual continuation

本轮不再重新证明 stale modify ignore。
那一块上一轮已经补过。
本轮只验证：

1. modify target 是当前 active leaf；
2. fill path 继续按 lineage-total residual 推进；
3. later fill 不会把 leaf 当作全新 open quantity。

### 5.3 仍以 fixed shadow supporting line 为边界

即使本轮完成，结论也仍然只是：

- replace gate 对 mixed lineage runtime 的解释更完整；
- fixed shadow 盲区继续缩小；
- 但 rollout gate 仍然没有打开。

---

## 6. 目标合同

### 6.1 `legacy_next_open_gtc_modify_then_replace_same_day_parity`

至少冻结：

- `comparison_type = expected_parity`
- 单 symbol / next-open / buy-side / GTC same-day mixed control sequence
- `events` 稳定为：
  - `modify_acknowledged`
  - `replace_acknowledged`
- target terminal `order_replaced` 要冻结 modify 后 quantity / limit-price 事实
- later fills 只来自 replacement leaf

### 6.2 `legacy_next_open_gtc_replace_modify_residual_parity`

至少冻结：

- `comparison_type = expected_parity`
- 单 symbol / next-open / buy-side / GTC replace-then-modify active leaf
- `events` 稳定为：
  - `replace_acknowledged`
  - `modify_acknowledged`
- later fills 继续按 lineage-total residual 推进
- final fills 只来自 active leaf

### 6.3 suite 合同

本轮完成后，fixed shadow suite 至少应变为：

- `case_count = 28`
- `expected_parity = 20`
- `intentional_divergence = 8`

---

## 7. 涉及文件

预计涉及：

- `projects/engine_v2/src/engine_v2/adapters/cli.py`
- `projects/engine_v2/tests/test_cli_shadow.py`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_MIXED_LINEAGE_RUNTIME_PLAN_2026-04-09.md`
- `docs/README.md`

---

## 8. 验证门槛

至少完成：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_mixed_lineage_runtime
```

完成标准：

- registry / suite manifest contract 更新通过
- 新增 2 个 mixed-lineage parity case 通过
- full suite `unexpected_diffs = 0`

---

## 9. 完成后文档回写要求

完成后至少同步：

1. 本文档状态改为 `completed`，补完成日期与实际结果
2. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md` 增加阶段快照
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md` 更新 blind-spot 数量与下一步建议
4. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md` / `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md` 回写本轮完成记录

---

## 10. 实际完成结果

### 10.1 已完成实现

- fixed shadow registry 已从 26 个 case 扩到 28 个 case，新增：
  - `legacy_next_open_gtc_modify_then_replace_same_day_parity`
  - `legacy_next_open_gtc_replace_modify_residual_parity`
- same-day `modify -> replace` parity 现已冻结：
  - `modify_acknowledged -> replace_acknowledged` 顺序
  - target terminal `order_replaced` 与 later fill 轨迹
  - later fill 只来自 replacement leaf `buy-gtc-replacement`
- `replace -> modify(active leaf)` residual parity 现已冻结：
  - `replace_acknowledged -> modify_acknowledged` 顺序
  - fills 稳定表现为 `buy-gtc-root:3 -> buy-gtc-leaf:2 -> buy-gtc-leaf:3`
  - later residual 继续按 lineage-total 口径推进

### 10.2 实际 bridge 修正

- repo-local fixed-order V1 bridge 本轮只补了 1 个最小 helper 修正：
  - active leaf modify 的 `filled_quantity_before_modify` 现按 lineage-total filled quantity 计算
- 同时把 repo-local V1 bridge 的 curve max-drawdown 口径改成与 V2 一致的负值口径，避免 fixed shadow 因 summary sign convention 产生假 diff
- 除此以外，本轮没有扩写新的通用 lineage replay / graph helper

### 10.3 suite 结果

- `case_count = 28`
- `expected_parity = 20`
- `intentional_divergence = 8`
- parity blind-spot slice 已补到 17 类：
  - same-day proceeds
  - same-day cash-chain partial fill
  - rank competition
  - shared bar liquidity queue
  - sell-side position-limit partial fill
  - GTC resting-priority queue
  - GTC replacement-leaf priority reset
  - GTC cancel acknowledged
  - GTC modify in place
  - GTC replace-then-cancel-new-leaf
  - GTC multi-modify-then-cancel
  - GTC stale-cancel-ignored
  - GTC stale-competing-replace-ignored
  - GTC stale-modify-ignored
  - GTC multi-replace-chain
  - GTC modify-then-replace-same-day
  - GTC replace-modify-residual

### 10.4 验证结果

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
# 38 passed

python -m pytest projects/engine_v2/tests -q
# 200 passed

python -m pytest tests/test_documentation_contracts.py -q
# 3 passed

$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_mixed_lineage_runtime
# 28 cases, unexpected_diffs = 0
```

### 10.5 完成检查

- [x] 已新增 same-day `modify -> replace` parity case
- [x] 已新增 `replace -> modify(active leaf)` residual parity case
- [x] 已补最小 V1 bridge residual helper 与 drawdown sign normalization
- [x] 已更新 suite manifest contract
- [x] 已回写 sequence / assessment / standalone / baseline diff
- [x] 已完成验证并确认 full suite `unexpected_diffs = 0`

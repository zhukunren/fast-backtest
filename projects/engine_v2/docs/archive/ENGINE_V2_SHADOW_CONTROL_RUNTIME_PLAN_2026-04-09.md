# Engine V2 shadow control-runtime blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-09
**完成日期**: 2026-04-09
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 修正 repo-local fixed-order V1 bridge 的 control timing 边界，并在 fixed shadow suite 中补 richer lineage / multi-step control runtime 的最小 parity evidence

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTROL_EVENT_PLAN_2026-04-09.md` 完成后，V2 fixed shadow suite 已有：

- `case_count = 20`
- `expected_parity = 12`
- `intentional_divergence = 8`
- 已补 9 类最小 parity blind-spot slice：
  - same-day proceeds
  - same-day cash-chain partial fill
  - rank competition
  - shared bar liquidity queue
  - sell-side position-limit partial fill
  - GTC resting-priority queue
  - GTC replacement-leaf priority reset
  - GTC cancel acknowledged
  - GTC modify in place

但当前 replace-gate assessment 仍明确写着，fixed shadow 还不能稳定回答：

- richer lineage runtime
- `replace->cancel(new leaf)`
- multi-revision modify runtime
- stale-lineage 相关 control runtime

更关键的是，这一轮 probe 已经暴露出一个更根本的问题：

- 当前 repo-local fixed-order V1 bridge 把 same-day control request 处理成了“pre-open control phase”；
- 但 V2 当前冻结出来的 runtime 边界并不是这个语义；
- V2 的 same-day control 更接近：
  - 旧 pending order 先完成该 trade date 对应的 next-open attempt；
  - 然后同日 control action 再改变后续 active pending state；
  - same-day modify 不会回写已经拥有的当天 attempt；
  - same-day replace 会立刻激活新 leaf，允许更晚 sequence 的同日 cancel 指向这个新 leaf。

这意味着：当前 V1 bridge 的边界本身就不对。
前一轮 control-event cases 之所以还能过，是因为选的 slice 还不足以暴露 timing 问题；如果继续在错误边界上补 richer lineage case，只会制造假 parity 或假 diff。

---

## 2. 本轮目标

本轮只推进一个 supporting mainline：

**把 fixed-order V1 bridge 的 same-day control runtime 调整到与 V2 当前 shadow 边界一致，并补两条最值钱的 multi-step control parity evidence。**

具体目标：

1. 去掉 repo-local fixed-order V1 bridge 中“先 control、后 execution”的错误边界；
2. 改为：
   - 先处理当日已排到 next-open 的 pending execution
   - 再按 `order_sequence` 处理当日 order submissions / control actions
3. 新增 2 个 `expected_parity` shadow cases：
   - `legacy_next_open_gtc_replace_then_cancel_new_leaf_parity`
   - `legacy_next_open_gtc_multi_modify_then_cancel_parity`
4. 让 fixed shadow 开始能回答：
   - active new leaf 是否能被同日更晚 control request 正确 target
   - multi-revision modify 是否能保留 identity，并在 later cancel 前冻结正确 fill/event trail

---

## 3. 为什么现在做这个，而不是做别的

### 3.1 为什么不是先做 stale-lineage

stale-lineage 很重要，但它更依赖“当前 active pending runtime 到底怎么走”的边界先是对的。
如果 same-day control timing 还错着，先做 stale-lineage 只会把“timing bug”误写成“lineage bug”。

### 3.2 为什么不是继续扩更多简单 cancel/modify case

简单 cancel/modify ack 已经补过。
再补相似 slice 的边际收益很低，而 richer runtime 仍然没有固定证据。

### 3.3 为什么必须先改 V1 bridge timing

因为当前错误不在“少一个 case”，而在“bridge runtime 边界就不对”：

1. 它把 same-day control 当成 pre-open；
2. 它会让 modify/cancel 过早影响同日 attempt；
3. 它无法正确表达“replace 后新 leaf 立刻可被同日更晚 control target”；
4. 它会把真实 runtime diff 污染成 bridge artifact。

所以本轮先修边界，再补 case，收益最高。

---

## 4. 本轮范围

### 4.1 要做

1. 重排 repo-local fixed-order V1 bridge 的当日处理顺序：
   - 当日 executable pending orders
   - 当日按 sequence 排序的 submissions / control actions
2. 保留 control actions 的最小 synthetic event/rejection 合同
3. 新增 2 个 parity cases：
   - same-day `replace -> cancel(new leaf)`
   - multi-revision `modify -> modify -> cancel`
4. 更新 tests / suite manifest / 阶段文档

### 4.2 明确不做

本轮明确不做：

- 不补 stale-lineage ignored parity case
- 不补 competing stale replacement parity case
- 不补 event metadata 的更厚 mirror
- 不做通用 pending-order replay framework
- 不重开 `Phase 4`

---

## 5. 关键设计决定

### 5.1 same-day control 采用 post-attempt 语义

repo-local fixed-order V1 bridge 本轮改成：

1. 旧 pending GTC 若该日拥有 next-open attempt，先尝试执行；
2. 执行结束后，再按当日 `order_sequence` 处理：
   - new submission
   - modify
   - replace
   - cancel

### 5.2 replace 要立即激活新 leaf

同日 replace 发生后，新 leaf 必须立刻进入 active pending map，
这样同日更晚 sequence 的 cancel 才能正确 target 新 leaf。

### 5.3 modify 只影响后续 attempt

same-day modify 不回写已经发生的当日 attempt；
它只更新后续 active pending state 与后续 attempt 的 requested quantity / limit。

### 5.4 仍只做 repo-local supporting helper

这轮对 V1 bridge 的 timing 修正：

- 只服务 fixed shadow
- 不是主项目 V1 broker 语义重构
- 不是新的通用 control runtime layer

---

## 6. 目标合同

### 6.1 `legacy_next_open_gtc_replace_then_cancel_new_leaf_parity`

至少冻结：

- `comparison_type = expected_parity`
- 单 symbol / next-open / buy-side / GTC lineage
- 同日先 `replace_acknowledged`，再 `cancel_acknowledged`
- `cancel_acknowledged.metadata.target_order_id` 指向新 leaf，而不是旧 root
- `rejections` 显式输出：
  - `order_replaced`
  - `order_cancelled`
- V1 / V2 无 fills
- `summary.end_equity` 一致

### 6.2 `legacy_next_open_gtc_multi_modify_then_cancel_parity`

至少冻结：

- `comparison_type = expected_parity`
- 单 symbol / next-open / buy-side / GTC pending
- `events` 顺序为：
  - `modify_acknowledged`
  - `modify_acknowledged`
  - `cancel_acknowledged`
- fills 表现为：
  - `4.0`
  - `3.0`
  - `1.0`
- `rejections` 显式输出：
  - `order_cancelled`
- later cancel 的 residual 与 end equity 保持 parity

### 6.3 suite 合同

本轮完成后，fixed shadow suite 至少应变为：

- `case_count = 22`
- `expected_parity = 14`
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
- `docs/README.md`

---

## 8. 验证门槛

至少完成：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_control_runtime
```

完成标准：

- registry / suite manifest contract 更新通过
- 新增 2 个 control-runtime parity case 通过
- full suite `unexpected_diffs = 0`

---

## 9. 完成后预期阶段变化

如果本轮完成，则 replace-gate 判断会从：

- “已开始覆盖最小 control-event blind spot”

推进到：

- “已开始覆盖最小 multi-step control runtime blind spot”

但结论仍不变化：

- V2 仍然是成熟的 fixed-slice diagnostics
- 仍然不能直接替换 V1 主链

---

## 10. 实际完成结果

- repo-local fixed-order V1 bridge 的 same-day control runtime 已改为：
  - 先执行当日已到 next-open 的 pending attempts
  - 再按当日 `order_sequence` 处理 submissions / `modify` / `replace` / `cancel`
- same-day `replace` 现会立刻激活新 leaf，因此同日更晚 sequence 的 `cancel` 可以正确 target 新 leaf
- same-day `modify` 现只影响后续 attempts，不会回写已经发生的当日 attempt；`modify -> modify -> cancel` 路径已能与 V2 冻结的 runtime 边界对齐
- fixed shadow registry 已从 `20 -> 22`，suite manifest 已更新为：
  - `case_count = 22`
  - `expected_parity = 14`
  - `intentional_divergence = 8`
- 为避免 V1/V2 rejection 原始顺序不同导致假 diff，`shadow_diff` 现对 `rejections` 采用 canonical sorted compare；artifact 原始输出顺序不变
- 实际验证结果：
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `32 passed`
  - `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - `python -m pytest projects/engine_v2/tests -q` -> `194 passed`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_control_runtime` -> `22` 个 case 全部 `unexpected_diffs = 0`

## 11. 完成状态

- [x] 已明确当前 V1 fixed-order bridge 的 timing 边界错误
- [x] 已定义本轮的 control-runtime parity 目标
- [x] 已明确本轮非目标
- [x] 已修正 repo-local fixed-order V1 bridge 的 same-day control timing
- [x] 已新增 2 个 control-runtime parity shadow case
- [x] 已更新测试与阶段文档
- [x] 已完成验证并提交保存

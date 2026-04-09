# Engine V2 shadow control-event blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-09
**完成日期**: 2026-04-09
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow suite 中补最小 cancel/modify control-event 证据，并把 shadow diff 从纯 broker-fact 对照推进到最小 control-event 对照

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTROL_ORDER_PLAN_2026-04-09.md` 完成后，V2 fixed shadow suite 已有：

- `case_count = 18`
- `expected_parity = 10`
- `intentional_divergence = 8`
- 已补 7 类高信号 parity blind-spot slice：
  - same-day proceeds
  - same-day cash-chain partial fill
  - rank competition
  - shared bar liquidity queue
  - sell-side position-limit partial fill
  - GTC resting-priority queue
  - GTC replacement-leaf priority reset

但当前 assessment 仍明确写着：

- fixed shadow 还不能稳定回答 `modify / cancel ack / stale-lineage / richer lineage` 这类更复杂 control-order 语义在 shadow 场景下的 replace gate；
- 当前 shadow diff 仍以 `orders / fills / rejections / ledger` 为主，control-event 还没有进入固定对照面。

因此，本轮最值钱的下一步，不是继续扩更多相似的 queue/liquidity case，也不是重开 `Phase 4`，而是把 control-order 里最小、最直接、且能用 fixed slice 明确冻结的 **cancel/modify event blind spot** 补上。

---

## 2. 本轮目标

本轮只推进一个 supporting mainline：

**让 fixed shadow 具备最小 control-event parity evidence：补 cancel ack / modify ack，并把 `events` 纳入 shadow diff。**

具体目标：

1. 为 V1 fixed-order bridge 增加最小 synthetic `events` 合同；
2. 为 shadow diff 新增 `events` section；
3. 新增 2 个 `expected_parity` shadow cases：
   - `legacy_next_open_gtc_cancel_acknowledged_parity`
   - `legacy_next_open_gtc_modify_in_place_parity`
4. 让 fixed shadow 不再只能回答“最终 broker facts 是否一致”，也能回答“最小 control-event 是否发生、是否发生在正确对象上”。

---

## 3. 为什么现在做这个，而不是做别的

### 3.1 为什么不是继续扩 portfolio / execution blind spot

portfolio blind spot、execution guardrail blind spot、control-order queue blind spot 这三条线已经各补了一轮。继续补相似 case 的边际收益已经下降。

### 3.2 为什么不是直接做 richer lineage / stale-lineage

这类 slice 当然重要，但如果还没有把最基础的 `cancel_acknowledged` / `modify_acknowledged` 固定下来，直接去补更复杂 lineage，会让问题定位变混。

### 3.3 为什么要把 `events` 纳入 shadow diff

当前 fixed shadow 虽然已能比对：

- orders
- fills
- rejections
- ledger

但 cancel / modify 的核心价值不只在终态 rejection，还在于：

- 是否真的产生了 control-event；
- 事件是否指向正确 target；
- modify 是否正确暴露了新 quantity / price 等最小事实。

不把 `events` 纳入最小 diff，control-order 的 replace-gate 仍有明显盲区。

---

## 4. 本轮范围

### 4.1 要做

1. 在 V1 shadow payload 中统一补 `events` 字段（至少 fixed-order bridge 支持非空事件；其他 V1 path 允许为空列表）
2. 为 shadow diff 新增 `events` section
3. 为 repo-local fixed-order V1 bridge 增加最小 cancel / modify helper：
   - cancel -> synthetic `cancel_acknowledged`
   - modify -> synthetic `modify_acknowledged`
4. 新增 2 个 parity cases：
   - basic pending GTC cancel acknowledged
   - basic pending GTC modify in place acknowledged
5. 更新 tests / suite manifest / 文档

### 4.2 明确不做

本轮明确不做：

- 不补 event-level intentional-divergence case
- 不把 shadow diff 扩到更厚的 control metadata 全量对照
- 不补 stale-lineage ignored parity case
- 不补 replace->cancel(new leaf) parity case
- 不补 multi-revision modify shadow parity
- 不重开 `Phase 4`
- 不把 repo-local bridge 演化成通用 event replay framework

---

## 5. 关键设计决定

### 5.1 `events` 仍只做最小合同

本轮新增 `events` section，但只比较最小必需字段，例如：

- `event_type`
- `order_id`
- `metadata.target_order_id`

对于 modify case，可再最小增加：

- `metadata.new_requested_quantity`
- `metadata.new_limit_price`

如果实现后发现仍需要 1~2 个最小字段来防止假阳性，可按 diff-driven 原则补齐；但不做全量 metadata 镜像。

### 5.2 V1 synthetic events 只服务 fixed shadow

repo-local V1 fixed-order bridge 允许生成 synthetic `events`，但必须明确：

- 只服务 fixed shadow supporting line
- 不是主项目事件系统
- 不是新的通用 V1 control replay framework

### 5.3 modify helper 只支持最小 in-place modify

本轮 modify helper 只需要支持：

- active pending GTC target
- in-place quantity / limit-price 更新
- priority preserved

但不追求：

- multi-revision modify 链
- partial-fill-before-modify 的全状态空间
- richer lineage projection

---

## 6. 目标合同

### 6.1 `legacy_next_open_gtc_cancel_acknowledged_parity`

至少冻结：

- `comparison_type = expected_parity`
- 单 symbol / next-open / buy-side / GTC pending
- V1 / V2 `events` 都出现 1 条：
  - `cancel_acknowledged`
- `metadata.target_order_id` 都指向被取消的 pending GTC
- V1 / V2 `rejections` 都显式输出：
  - `order_cancelled`
- V1 / V2 无 fills
- `summary.end_equity` 一致

### 6.2 `legacy_next_open_gtc_modify_in_place_parity`

至少冻结：

- `comparison_type = expected_parity`
- 单 symbol / next-open / buy-side / GTC pending
- V1 / V2 `events` 都出现 1 条：
  - `modify_acknowledged`
- `metadata.target_order_id` 一致
- `metadata.new_requested_quantity` 一致
- `metadata.new_limit_price` 一致
- modify 后的 fills / rejections / ledger 保持 parity

### 6.3 suite 合同

本轮完成后，fixed shadow suite 至少应变为：

- `case_count = 20`
- `expected_parity = 12`
- `intentional_divergence = 8`

---

## 7. 涉及文件

预计涉及：

- `projects/engine_v2/src/engine_v2/adapters/cli.py`
- `projects/engine_v2/tests/test_cli_shadow.py`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/README.md`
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
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_control_events
```

完成标准：

- registry / suite manifest / events section contract 更新通过
- 新增 control-event parity case 通过
- full suite `unexpected_diffs = 0`

---

## 9. 完成后预期阶段变化

如果本轮完成，则当前 replace-gate 判断将从：

- “已开始覆盖最小 control-order blind spot”

推进到：

- “已开始覆盖最小 control-event blind spot”

但结论仍不变化：

- V2 仍然是成熟的 fixed-slice diagnostics
- 仍然不能直接替换 V1 主链

---

## 10. 实际完成结果

- fixed shadow suite 已从 `18 -> 20`，其中：
  - `expected_parity = 12`
  - `intentional_divergence = 8`
- repo-local V1 fixed-order bridge 已补最小 synthetic `events` 合同：
  - `cancel_acknowledged`
  - `modify_acknowledged`
  - 既有 `replace_acknowledged` 也已纳入统一 diff 面
- `shadow_diff` 已新增 `events` section，当前最小对照字段包括：
  - `event_type`
  - `order_id`
  - `metadata.target_order_id`
  - `metadata.new_requested_quantity`
  - `metadata.new_limit_price`
  - `metadata.modify_priority_preserved`
- 本轮已新增 2 个 `expected_parity` case：
  - `legacy_next_open_gtc_cancel_acknowledged_parity`
  - `legacy_next_open_gtc_modify_in_place_parity`
- 验证结果已通过：
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q`
  - `python -m pytest projects/engine_v2/tests -q`
  - `python -m pytest tests/test_documentation_contracts.py -q`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_control_events`

---

## 11. 完成状态

- [x] 已定义本轮 control-event blind spot 的最小目标
- [x] 已明确本轮非目标与 bridge 边界
- [x] 已实现 repo-local fixed-order V1 bridge 的最小 cancel / modify helper
- [x] 已把 `events` 纳入 shadow diff
- [x] 已新增 2 个 control-event parity shadow case
- [x] 已更新测试与阶段文档
- [x] 已完成验证并提交保存

# Engine V2 Phase 3 diff-driven payload 实施文档

**文档状态**: completed
**创建日期**: 2026-04-08
**当前状态**: completed
**主线主题**: diff-driven `broker_report` / `execution_replay` / orderbook payload hardening for CLI shadow diagnostics

---

## 1. 背景

Phase 2 已经完成 repo-local CLI-only `v2_shadow`：

- 同一 fixed case 可以同时产出 V1 正式结果与 V2 shadow 结果；
- `shadow_diff.json` 已能稳定落 `summary` / `orders` / `fills` / `rejections` / `ledger` / `curve`；
- 当前固定 V1 bridge 对 broker lifecycle / ledger detail 仍然是 `not_yet_supported`。

但 CLI shadow 真正开始可用后，新的盲区也已经变得更具体：

1. `v2_result.json` 目前只落：
   - `summary`
   - `assess`
   - `orders`
   - `fills`
   - `events`
   - `rejections`
   - `ledger`
   - `curve`
   没有把 `execution_replay` / `broker_report` 一起冻结到 shadow artifact。

2. `execution_replay` 当前虽然已经能解释 priority / residual / closeout 的一部分事实，但它仍缺少一批真正用于 shadow diff 诊断的字段，例如：
   - `order_type` / `time_in_force`
   - `attempted_execution_dates`
   - `lineage_path` / `target_lineage_path` / `control_lineage_path`
   - `remaining_order_quantity` / `remaining_target_quantity`
   - `bar_liquidity_before` / `bar_liquidity_after`
   - `depth_levels_consumed` / `depth_level_count_consumed`
   - `closeout_executable_quantity_before` / `closeout_liquidity_gap_before` / `closeout_cash_gap_before`

3. 上述字段很多已经在 `broker_report` 里有了，但如果 `execution_replay` 和 `broker_report` 的 payload 继续漂移，后续 shadow diff 一旦出现 bug / intentional divergence，仍然需要回到 raw metadata 手工重建解释链。

所以 Phase 3 的目标不是“把报表做厚”，而是：

**只补 shadow diff 真正需要的最小解释 payload，并把它稳定留在 V2 本地 artifact 里。**

---

## 2. 本轮目标

本轮只推进一个主线：

**按 CLI shadow 的诊断需要，补齐最小 diff-driven payload。**

完成后应满足：

1. `v2_result.json` 稳定包含：
   - `execution_replay`
   - `broker_report`
2. `execution_replay` 不再只保留 priority / residual 骨架，而是能直接解释 queue / residual / orderbook / closeout 关键事实
3. `execution_replay` 与 `broker_report` 对共享 payload 的投影边界保持一致，减少后续漂移
4. 新增字段都有明确的 shadow-diff 诊断用途，而不是“顺手做厚”

---

## 3. 本轮范围

### 3.1 要做

1. 明确 Phase 3 只服务于 CLI shadow 诊断，不扩主项目入口
2. 补 `execution_replay` 缺失的最小 queue / residual / orderbook / closeout payload
3. 把 `execution_replay` / `broker_report` 落进 `v2_result.json`
4. 增加 analytics regression，冻结这些字段的存在性与含义
5. 增加 CLI regression，冻结 shadow artifact 中新增 payload 的落盘合同
6. 回写 README / docs index / sequence plan / standalone plan

### 3.2 明确不做

- 不扩 V1 bridge 的 broker lifecycle 适配
- 不把 `shadow_diff.json` 扩成新的通用报表格式
- 不接入 `app/ / web/ / ai/`
- 不开启 `forced-closeout / house-rule` 新语义主线
- 不为了“统一抽象”而大规模重写 analytics 结构

---

## 4. 目标合同

### 4.1 V2 shadow artifact 合同

本轮后 `v2_result.json` 至少新增：

- `execution_replay`
- `broker_report`

这两个字段必须直接来自 V2 diagnostics，不允许由 CLI 层二次拼装领域语义。

### 4.2 replay payload 合同

`execution_replay` 至少要稳定投影以下字段，用于解释 shadow diff：

- queue / control：
  - `order_type`
  - `time_in_force`
  - `attempted_execution_dates`
  - `queue_sequence`
  - `priority_*`
  - `control_action_*`
- lineage / residual：
  - `lineage_path`
  - `target_lineage_path`
  - `control_lineage_path`
  - `order_requested_quantity`
  - `target_requested_quantity`
  - `remaining_order_quantity`
  - `remaining_target_quantity`
  - `lineage_*`
- orderbook / liquidity：
  - `reference_price_source`
  - `limit_price`
  - `liquidity_pool`
  - `bar_liquidity_before`
  - `bar_liquidity_after`
  - `depth_levels_consumed`
  - `depth_level_count_consumed`
- closeout：
  - `closeout_executable_quantity_before`
  - `closeout_liquidity_gap_before`
  - `closeout_cash_gap_before`

### 4.3 一致性合同

如果某个字段已经是 `broker_report` / `execution_replay` 的共享解释字段，本轮应尽量通过共享 projection 或等价收口，避免两个 view 再次漂移。

如果实施时发现需要新增字段，必须先改本文档，再改代码。

---

## 5. 涉及文件

预计涉及：

- `projects/engine_v2/src/engine_v2/analytics/replay.py`
- `projects/engine_v2/src/engine_v2/analytics/broker_report.py`
- `projects/engine_v2/src/engine_v2/adapters/cli.py`
- `projects/engine_v2/tests/test_analytics_policy.py`
- `projects/engine_v2/tests/test_cli_shadow.py`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- `docs/README.md`

如需新增 supporting helper，也必须保持在 `projects/engine_v2/` 内。

---

## 6. 分步计划

1. 明确当前 shadow diff 真正缺的解释 payload
2. 收口 `execution_replay` / `broker_report` 的共享 projection
3. 把 replay / broker report 落进 `v2_result.json`
4. 补 analytics regression
5. 补 CLI regression
6. 回写 README / docs / sequence
7. 完成验证并提交保存

---

## 7. 实施进度

- [x] 已确认下一条主线为 Phase 3 diff-driven payload
- [x] 已落盘本实施文档
- [x] replay payload 缺口已收口
- [x] `v2_result.json` 已落 replay / broker report
- [x] analytics regression 已冻结
- [x] CLI regression 已冻结
- [x] 文档索引与总计划已回写
- [x] 全量验证通过

当前结论：

- Phase 3 已完成，`execution_replay` 与 `broker_report` 的最小共享解释 payload 已收口
- `v2_shadow` 现在会把 `execution_replay` / `broker_report` 一起冻结进 `v2_result.json`
- 下一条潜在主线仍然是 `Phase 4 - forced-closeout / house-rule` 组合，但继续保持 deferred，只有在 shadow diff 提供明确证据时才重开

---

## 8. 验证记录

已执行并通过：

```powershell
python -m pytest projects/engine_v2/tests/test_analytics_policy.py -q
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

CLI smoke 已执行并通过：

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case legacy_next_open_round_trip --engine v2_shadow --output-dir projects/engine_v2/.tmp_phase3_shadow
```

结果：

- `legacy_next_open_round_trip` shadow run 返回 `unexpected_diffs=0`
- `v2_result.json` 已包含 `execution_replay` / `broker_report`
- 临时输出目录 `projects/engine_v2/.tmp_phase3_shadow` 已清理

---

## 9. 风险与遗留项

1. 最大风险是把 Phase 3 做成“analytics 做厚工程”，而不是 shadow diff 诊断增强
2. `execution_replay` 与 `broker_report` 如果继续各自复制字段，后续仍会漂移
3. 不能因为要补 payload 就顺手去扩主项目入口或默认引擎切换
4. V1 bridge 的 broker lifecycle 缺口依然存在；本轮不解决它，只解决 V2 侧解释盲区

---

## 10. 完成状态

- [x] `execution_replay` 已补最小 diff-driven payload
- [x] `broker_report` / `execution_replay` 共享解释字段已收口
- [x] `v2_result.json` 已落 replay / broker report
- [x] analytics / CLI regression 已冻结
- [x] 文档已更新到最终状态
- [x] 本轮已提交保存

# Engine V2 shadow control-order blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-09
**当前状态**: completed
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow suite 中补最小 control-order / GTC replace-gate 证据，并冻结本轮实现边界

---

## 1. 背景

截至 `ENGINE_V2_SHADOW_EXECUTION_GUARDRAILS_PLAN_2026-04-09.md` 完成后，V2 fixed shadow suite 已有：

- `case_count = 16`
- `expected_parity = 8`
- `intentional_divergence = 8`
- 已覆盖 5 类高信号 parity blind-spot slice：
  - same-day proceeds
  - same-day cash-chain partial fill
  - rank competition
  - shared bar liquidity queue
  - sell-side position-limit partial fill

这让 V2 已足够成熟，作为 fixed-slice replace-gate diagnostics 使用；但 assessment 也明确写清：

- 当前 fixed shadow 还不能稳定回答更复杂的 `GTC / replace / modify / lineage` 控制语义在 shadow 场景下的 replace gate
- 这不是 `Phase 4` forced-closeout / house-rule 问题，而是仍属于 Phase 3 supporting line 的 blind spot

因此，本轮最有价值的下一步，不是继续机械扩 portfolio case 数量，也不是重开 `Phase 4`，而是把 control-order 里最小、最高信号、且仍能保持 repo-local bridge 边界的两类 slice 补齐。

---

## 2. 本轮目标

本轮只做一件事：

- 在 fixed shadow suite 中新增最小 `GTC / replace` parity evidence，让 replace-gate 不再完全缺少 control-order 级固定切片

更具体地说，本轮要补的最小 blind spot 是：

1. **resting GTC vs later same-bar demand**
   - 证明 older pending GTC 会先吃共享 bar liquidity，而不是被后到的当日订单抢先
2. **replacement leaf priority reset**
   - 证明 replacement leaf 会丢失旧 queue age，因而在共享 bar liquidity 下输给更早挂着的 resting demand

---

## 3. 为什么现在做这个，而不是做别的

### 3.1 为什么不是继续扩 portfolio parity case

portfolio blind spot 目前已至少补到 3 类，且最近一轮已补 execution-guardrail blind spot；继续扩相似 portfolio case 的边际收益已经下降。

### 3.2 为什么不是重开 `Phase 4`

assessment 与 next-step sequence 都已经写明：

- 当前 shadow 还没有暴露必须靠 forced-closeout / house-rule 才能解释的新 diff
- 如果现在主动扩大状态空间，会把 attention 从更高价值的 replace-gate blind spot 挪走

### 3.3 为什么是 control-order / GTC

当前 assessment 里仍最显眼的一条空白就是：

- fixed shadow 还不能稳定回答 `GTC / replace / modify / lineage` 控制语义

而在这条线里，`resting priority` 与 `replace resets priority` 是：

- 最小可固定
- 最能产生真实执行后果
- 最贴近 replace-gate 风险
- 不必立刻把 repo-local bridge 扩成完整 broker replay framework

---

## 4. 本轮范围

### 4.1 要做

1. 扩 fixed-order shadow case 表达能力，使其能承载最小 GTC / replace 控制切片
2. 扩 repo-local fixed-order V1 bridge，使其具备最小 pending GTC + shared-bar queue + replace priority reset 能力
3. 新增 2 个 `expected_parity` shadow cases：
   - `legacy_next_open_gtc_resting_priority_queue_parity`
   - `legacy_next_open_gtc_replace_priority_reset_parity`
4. 更新 `case_manifest.json` / `shadow_suite_manifest.json` contract 与测试
5. 回写 assessment / next-step sequence / README，让当前阶段判断同步到“control-order blind spot 已开始收口”

### 4.2 明确不做

本轮明确不做：

- 不补 `modify` shadow parity
- 不补 `cancel ack` / `replace ack` 的 event 级 shadow diff
- 不把 shadow diff 扩到 `events` section
- 不把 repo-local V1 bridge 演化成通用 pending-order framework
- 不重开 `Phase 4` forced-closeout / house-rule 组合
- 不接入主项目默认入口

---

## 5. 设计约束

### 5.1 repo-local bridge 仍必须是 supporting helper

允许在 `projects/engine_v2/src/engine_v2/adapters/cli.py` 内为 fixed shadow case 增加最小 pending GTC / replace helper；但必须明确：

- 它只服务 fixed shadow supporting line
- 不是新的主项目 broker adapter
- 不是通用 replay engine
- 不承担和 V1 主工程同等级的可扩展性目标

### 5.2 只做 open-only 最小合同

为了收口复杂度，本轮 control-order shadow 只冻结：

- `next_open`
- single-symbol
- buy-side
- open-only price reference
- shared bar liquidity queue
- GTC pending + replace priority reset

即：

- 不引入 ask/bid spread
- 不引入 depth VWAP
- 不引入 short / margin / closeout
- 不引入 multi-symbol runtime

### 5.3 优先冻结“执行后果”，不是“事件颗粒度”

当前 shadow diff 的价值仍以最小 broker facts 为主：

- orders
- fills
- rejections
- ledger

本轮优先冻结：

- 哪个订单先成交
- 谁被部分成交
- 谁因为 replace / expiry 留下何种最小 rejection fact
- equity / ledger 是否保持 parity

而不是先把 event diff 做厚。

---

## 6. 计划实现

### 6.1 case / manifest 扩展

计划新增最小输入摘要字段，用于让 case manifest 能读出 control-order shape，例如：

- `gtc_order_count`
- `control_request_count`
- `replace_request_count`

如实现后发现现有 `fixed_order_count + uses_fixed_orders + max_volume_fraction` 已足够表达，可只补必要最小字段，不强行为 manifest 膨胀。

### 6.2 fixed-order V1 bridge 扩展

计划把当前“同日 next-open 即时执行”的 fixed-order bridge，最小扩到：

1. **pending GTC queue**
   - GTC limit 订单在未成交时跨日保留
2. **bar-level queue priority**
   - older resting order 先消耗共享 bar liquidity
3. **replace request handling**
   - replace request 终止旧 active leaf
   - 新 leaf 用 fresh queue age 进入后续竞争
4. **run-end cleanup**
   - 对未成交的 pending GTC 产出最小 `gtc_expired` rejection fact

但本轮不追求：

- 通用 modify/cancel 生态
- 完整 lineage graph
- event replay

### 6.3 新增 shadow cases

#### Case A - `legacy_next_open_gtc_resting_priority_queue_parity`

目标：

- older resting GTC 在 execution bar 上先成交
- later day order 只能吃剩余流动性并触发 `partial_fill_volume_cap`

预期：

- V1/V2 fills 顺序一致
- V1/V2 quantities 一致
- V1/V2 `partial_fill_volume_cap` 一致

#### Case B - `legacy_next_open_gtc_replace_priority_reset_parity`

目标：

- replacement leaf 失去旧 queue age
- older resting order 先吃共享流动性
- replacement leaf 只拿到剩余量，并在 run end 或 leaf terminal 产出最小终态 rejection fact

预期：

- V1/V2 fills 顺序一致
- V1/V2 quantities 一致
- V1/V2 `order_replaced` / `gtc_expired` 等最小终态事实保持一致

---

## 7. 文档回写点

实现完成后，至少同步回写：

- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md`
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
- `docs/README.md`（只提交 V2 相关 hunk）

---

## 8. 验证门槛

至少完成：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_control_order
```

完成标准：

- registry / suite manifest contract 更新通过
- 新增 control-order shadow case 通过
- full suite `unexpected_diffs = 0`

---

## 9. 完成后预期阶段变化

如果本轮完成，则当前 replace-gate 判断将从：

- “只覆盖 portfolio blind spot + execution guardrail blind spot”

推进到：

- “开始覆盖最小 control-order blind spot”

但结论仍然不变：

- V2 仍然是 **成熟的 fixed-slice diagnostics**
- 仍然 **不能直接替换 V1 主链**

---

## 10. 完成状态

- [x] 已定义本轮 control-order blind spot 的最小目标
- [x] 已明确本轮非目标与 bridge 边界
- [x] 已实现 repo-local fixed-order V1 bridge 的最小 pending GTC / replace helper
- [x] 已新增 2 个 control-order parity shadow case
- [x] 已更新测试与阶段文档
- [x] 已完成验证
- [ ] 本轮提交保存待完成

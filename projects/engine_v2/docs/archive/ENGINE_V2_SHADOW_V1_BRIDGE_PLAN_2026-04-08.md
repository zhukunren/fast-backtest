# Engine V2 shadow V1 bridge 实施文档

**文档状态**: completed
**创建日期**: 2026-04-08
**当前状态**: completed
**主线主题**: promote the repo-local V1 shadow bridge from summary-only payloads to minimal structured facts

---

## 1. 背景

截至当前，V2 的 repo-local shadow 已经具备：

- fixed case registry
- `shadow_diff.json`
- intentional-divergence reason/evidence 合同
- unsupported section 的 bridge-gap 合同
- case/suite coverage 与 status summary

但在“是否足够成熟替换 V1”的判断里，当前仍有一个最关键的 replace-gate 缺口没有收口：

1. V1 bridge 目前仍只稳定暴露：
   - `metrics`
   - `trades`
   - `curve`
2. `orders` / `fills` / `rejections` / `ledger` 在 `shadow_diff.json` 里仍主要表现为 `not_yet_supported`
3. 这意味着当前 shadow 虽然已经能解释：
   - coverage
   - suite status
   - divergence reason
   但仍然不能直接把 V1 与 V2 放到“最小结构化 broker facts”层级对比

如果不把 repo-local V1 bridge 继续推进一步，那么 V2 的成熟度评估就会长期停留在：

- summary / curve 可比
- 结构化 lifecycle facts 不可比

所以这轮目标不是扩新语义，而是把 V1 bridge 从“只有 summary/trades/curve”推进到“有最小结构化事实”。

---

## 2. 本轮目标

本轮只推进一个 supporting mainline：

**为 fixed shadow cases 落最小 repo-local V1 structured bridge，并把 shadow diff 的 unsupported sections 尽量收窄成真实剩余缺口。**

完成后应满足：

1. V1 fixed shadow result 至少新增最小结构化：
   - `orders`
   - `fills`
   - `rejections`
   - `ledger`
2. 这些结构化事实允许来自 repo-local derivation，而不是要求改主项目主链
3. `shadow_diff.json` 不再把上述 4 个 section 全部简单标为 unsupported，而是优先比较最小可比字段
4. 若仍有无法可靠比较的字段，只保留真实剩余 bridge gap，而不是整段 `not_yet_supported`

---

## 3. 本轮范围

### 3.1 要做

1. 定义 repo-local V1 structured bridge 的最小 shape
2. 基于 `trades` / `curve` / fixed case 输入派生 V1 `orders/fills/rejections/ledger`
3. 让 `shadow_diff.json` 对 4 个 section 做最小结构化比较
4. 补 CLI regression，冻结 parity / divergence / bridge residual 合同
5. 回写 README / docs index / standalone plan / baseline diff

### 3.2 明确不做

- 不修改主项目 V1 核心执行链
- 不要求 V1 真的暴露完整 broker lifecycle
- 不扩到 `app/ / web / ai`
- 不重开 `Phase 4`
- 不把 repo-local V1 bridge 膨胀成通用 V1 adapter DSL

---

## 4. 目标合同

### 4.1 repo-local V1 bridge 合同

本轮派生的 V1 结构化事实至少应满足：

- `fills` 有最小：
  - `fill_id`
  - `order_id`
  - `trade_date`
  - `side`
  - `quantity`
  - `price`
- `orders` 有最小：
  - `order_id`
  - `side`
  - `requested_quantity`
  - `filled_quantity`
  - `status`
- `rejections` 对当前 fixed cases 至少能稳定表达为空列表，而不是 `None`
- `ledger` 有最小：
  - `trade_date`
  - `equity`
  - `cash`
  - `market_value_long`
  - `position`

### 4.2 shadow diff 合同

`shadow_diff.json.sections.orders/fills/rejections/ledger` 至少要能比较：

- 记录数
- side sequence
- 关键价格 / 数量
- 最小账本快照

parity case 必须保持：

- `unexpected_diff_count == 0`

intentional-divergence case 必须保持：

- 差异进入 `intentional_divergence`
- 不因 bridge 收窄而把已知 divergence 误记成 bug

---

## 5. 涉及文件

预计涉及：

- `projects/engine_v2/src/engine_v2/adapters/cli.py`
- `projects/engine_v2/tests/test_cli_shadow.py`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
- `docs/README.md`

---

## 6. 分步计划

1. 先定义 V1 derived orders/fills/rejections/ledger 的最小 shape
2. 落地 repo-local V1 structured bridge
3. 把 shadow diff 从 unsupported section 改成最小结构化比较
4. 补 regression 并跑验证
5. 回写文档并提交保存

---

## 7. 实施进度

- [x] 已确认本轮继续沿 shadow supporting line 推进
- [x] 已落盘本实施文档
- [x] repo-local V1 structured bridge 已落地
- [x] shadow diff unsupported section 已收窄
- [x] CLI regression 已冻结
- [x] 文档已回写
- [x] 验证通过并提交保存

当前结论：

- fixed shadow 的 V1 result 现已稳定落最小结构化 `orders/fills/rejections/ledger`
- `shadow_diff.json` 现会优先比较最小 broker facts，而不是把 4 个 section 全部直接标成 `not_yet_supported`
- fixed suite 的 `unsupported_section_counts` / `bridge_gap_reason_counts` 已回落为 `{}`，说明这轮 bridge 已把最关键的 replace-gate 缺口收窄到真实剩余差异

---

## 8. 验证记录

已执行并通过：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

CLI smoke 已执行并通过：

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_v1_bridge
```

结果：

- `legacy_next_open_hold` 的 V1 bridge 已稳定派生 1 笔 buy `fill`、1 笔 `order`、空 `rejections` 与 3 条 `ledger` 快照
- `legacy_next_open_round_trip` 的 parity 现已能在 `fills/orders/ledger` 上直接对齐最小结构化字段
- fixed suite 的 `shadow_suite_manifest.json` 已稳定落：
  - `unsupported_section_counts = {}`
  - `bridge_gap_reason_counts = {}`
- 临时输出目录 `projects/engine_v2/.tmp_shadow_v1_bridge` 已清理

---

## 9. 风险与遗留项

1. 最大风险是把 repo-local derived bridge 误写成“像 broker，但并不真实”的伪精确模型
2. `final_exit` 这类 V1 summary-only 事实不能直接伪装成与 V2 等价的 broker fill
3. 这轮 bridge 只服务于 fixed shadow case 的最小结构化对照，不代表 V1 真正具备完整 lifecycle API

---

## 10. 完成状态

- [x] V1 fixed shadow result 已稳定落最小结构化 `orders/fills/rejections/ledger`
- [x] `shadow_diff.json` 已能比较最小结构化 broker facts
- [x] parity / divergence case regression 已稳定通过
- [x] 文档已更新到最终状态
- [x] 本轮已提交保存

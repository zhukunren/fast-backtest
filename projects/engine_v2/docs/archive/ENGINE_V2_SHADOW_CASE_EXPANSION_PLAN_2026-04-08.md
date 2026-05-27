# Engine V2 shadow case 扩展实施文档

**文档状态**: completed
**创建日期**: 2026-04-08
**当前状态**: completed
**主线主题**: expand repo-local fixed shadow cases with intentional-divergence evidence while keeping Phase 4 deferred

---

## 1. 背景

截至当前：

- Phase 0/1/2/3 已完成；
- `Phase 4 - forced-closeout / house-rule` 组合仍保持 deferred；
- `v2_shadow` 已经具备：
  - `v1 | v2_shadow | v2` selector
  - `case_manifest.json` / `v1_result.json` / `v2_result.json` / `shadow_diff.json`
  - `execution_replay` / `broker_report` 与最小 orderbook payload

但当前 fixed shadow registry 仍然过窄：

1. 只有 2 个 case：
   - `legacy_next_open_hold`
   - `legacy_next_open_round_trip`
2. 这 2 个 case 都是 `expected_parity`
3. 它们还不能稳定给出：
   - orderbook depth / VWAP 导致的 intentional divergence
   - bid/ask spread 导致的 intentional divergence

如果没有这些 intentional-divergence fixed cases，后续就仍然缺少一层很关键的证据：

- 哪些 diff 本来就应该被归类为 `intentional_divergence`
- V2 的 `execution_replay` / `broker_report` 是否真的足够解释这些差异

所以这轮不应该急着重开 Phase 4，而应该先把：

**repo-local fixed shadow cases 扩到能稳定产生“可解释的 intentional divergence 证据”。**

---

## 2. 本轮目标

本轮只推进一个主线：

**扩展 fixed shadow case registry，补 2 个 orderbook-driven intentional-divergence cases。**

完成后应满足：

1. shadow registry 至少新增 2 个 `intentional_divergence` case
2. 新 case 仍然保持：
   - repo-local
   - fixed input
   - 同一输入可同时驱动 V1 与 V2
3. `shadow_diff.json` 对这些 case 会把 summary / curve 差异归类为 `intentional_divergence`，而不是 `bug`
4. `v2_result.json` 中的 `execution_replay` / `broker_report` 能直接解释这些 intentional divergence 的 orderbook 根因

---

## 3. 本轮范围

### 3.1 要做

1. 扩展 fixed shadow case registry
2. 新增 2 个 intentional-divergence cases，优先覆盖：
   - multi-level depth / VWAP
   - bid/ask spread round-trip
3. 补 CLI regression，冻结 intentional-divergence 的分类合同
4. 回写 README / docs index / standalone plan / baseline diff

### 3.2 明确不做

- 不扩 V1 bridge 的 broker lifecycle
- 不重开 `forced-closeout / house-rule` 组合
- 不把 shadow case 演变成广义 V1 输入翻译层
- 不接入主项目默认入口

---

## 4. 目标合同

### 4.1 case 合同

本轮新增 case 必须仍然是：

- `ShadowCase`
- `projects/engine_v2/src/engine_v2/adapters/cli.py` 内 repo-local registry
- 可复现 fixed frame

### 4.2 分类合同

对新增 intentional-divergence cases：

- `shadow_diff.json.sections.summary.category == "intentional_divergence"`
- `shadow_diff.json.sections.curve.category == "intentional_divergence"`
- `unexpected_diff_count == 0`

也就是说，这些差异必须被视为“已知且被解释的语义差异”，而不是 regression bug。

### 4.3 解释合同

V2 artifact 至少要能从 `execution_replay` / `broker_report` 里看出 divergence 根因，例如：

- `reference_price_source`
- `liquidity_pool`
- `depth_levels_consumed`
- `depth_level_count_consumed`
- `bar_liquidity_before` / `bar_liquidity_after`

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

1. 设计 2 个 fixed intentional-divergence cases
2. 落地 shadow registry
3. 冻结 CLI regression
4. 回写文档
5. 完成验证并提交保存

---

## 7. 实施进度

- [x] 已确认当前应优先扩 fixed shadow cases，而不是重开 Phase 4
- [x] 已落盘本实施文档
- [x] intentional-divergence cases 已落地
- [x] CLI regression 已冻结
- [x] 文档已回写
- [x] 全量验证通过

当前结论：

- fixed shadow registry 已扩展到 4 个 case，其中 2 个为 orderbook-driven intentional divergence
- `shadow_diff.json` 对这些新增 case 已稳定落 `intentional_divergence`，且 `unexpected_diff_count=0`
- `Phase 4` 仍继续 deferred；当前不需要因为“继续推进”而强行重开更复杂状态空间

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
python -m engine_v2.adapters.cli --case legacy_next_open_bid_ask_round_trip_divergence --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_expand_smoke
```

结果：

- 新增 intentional-divergence case 返回 `unexpected_diffs=0`
- `summary` / `curve` section 已稳定归类为 `intentional_divergence`
- 临时输出目录 `projects/engine_v2/.tmp_shadow_expand_smoke` 已清理

---

## 9. 风险与遗留项

1. 最大风险是 shadow case 选得过大，重新滑向“广义输入翻译”
2. 当前 fixed V1 runner 仍不支持 forced-closeout / short / broker lifecycle；因此这轮新增 case 应继续收敛在 legacy next-open long-only frame
3. intentional divergence 必须是“被解释的差异”，不能用它掩盖真实 bug

---

## 10. 完成状态

- [x] shadow registry 已新增 intentional-divergence cases
- [x] diff 分类合同已冻结
- [x] orderbook divergence 解释链已可复现
- [x] 文档已更新到最终状态
- [x] 本轮已提交保存

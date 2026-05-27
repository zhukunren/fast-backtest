# Engine V2 shadow rejection / liquidity case 实施文档

**文档状态**: completed
**创建日期**: 2026-04-08
**当前状态**: completed
**主线主题**: extend fixed shadow coverage with high-signal rejection and liquidity divergence cases while keeping Phase 4 deferred

---

## 1. 背景

截至当前，V2 的 repo-local shadow 已经具备：

- fixed shadow case registry
- `shadow_diff.json`
- intentional-divergence reason/evidence 合同
- coverage / suite status summary
- repo-local V1 structured bridge

但在 fixed shadow suite 里，当前还有两个很明显的诊断盲区：

1. 当前 structured `rejections` coverage 仍然过窄
   已有 case 里，只有 ask-spread cash-limit divergence 会稳定落 V2 rejection；还没有覆盖：
   - next-open `no_volume`
   - open-only volume-cap partial fill
2. 当前 liquidity divergence 仍偏向 orderbook-driven case
   现在已经有：
   - bid/ask spread
   - ask-depth VWAP
   - ask-spread cash-limit
   但还没有把最基础、最常见的“open-only bar 自身流动性约束”冻结成 fixed shadow case。

如果不补这两类 case，那么 shadow 虽然已经能做最小 broker-fact 对照，但对下面两类高频 replace-gate 问题仍然缺少固定切片：

- V2 明确拒单，而 V1 仍按 legacy 路径继续成交
- V2 因 next-open volume cap 发生 partial fill，而 V1 仍按 full-fill 假设推进

所以这轮目标不是重开 `Phase 4`，而是在当前 shadow supporting line 上继续补最有价值的固定证据。

---

## 2. 本轮目标

本轮只推进一个 supporting mainline：

**新增 2 个 fixed shadow cases，冻结 open-only rejection / liquidity divergence 的最小合同。**

完成后应满足：

1. fixed shadow registry 至少新增：
   - 1 个 `no_volume` intentional-divergence case
   - 1 个 `partial_fill_volume_cap` intentional-divergence case
2. 新 case 仍严格留在：
   - repo-local CLI shadow
   - `projects/engine_v2/`
   - legacy next-open long-only frame
3. `shadow_diff.json` 与 `shadow_suite_manifest.json` 会稳定反映新增 divergence reason / coverage
4. `Phase 4` 仍保持 deferred，不扩大 forced-closeout / house-rule 状态空间

---

## 3. 本轮范围

### 3.1 要做

1. 设计 2 个新的 single-symbol fixed shadow cases
2. 为新 case 冻结 explicit reason/evidence expectation
3. 更新 CLI regression 与 suite manifest 断言
4. 回写 README / docs index / standalone plan / baseline diff

### 3.2 明确不做

- 不重开 `Phase 4`
- 不把 shadow 扩到 `app/ / web / ai/`
- 不把 fixed shadow registry 扩成通用场景 DSL
- 不引入 multi-symbol / multi-order shadow harness 重构

---

## 4. 目标合同

### 4.1 zero-volume divergence 合同

新增 zero-volume case 至少应冻结：

- `comparison_type = intentional_divergence`
- V2 `rejections[0].reason_code == "no_volume"`
- V2 buy leg不应产生 fill
- 差异必须进入 `intentional_divergence`，而不是 `bug`

### 4.2 volume-cap divergence 合同

新增 volume-cap case 至少应冻结：

- `comparison_type = intentional_divergence`
- V2 `rejections[0].reason_code == "partial_fill_volume_cap"`
- V2 buy fill quantity 小于 V1 bridged quantity
- `shadow_diff.sections.fills` / `rejections` 必须归类为 `intentional_divergence`

### 4.3 suite 合同

新增 case 后，suite manifest 至少要能稳定反映：

- `case_count`
- updated `comparison_type_counts`
- updated `intentional_divergence_reason_counts`
- updated `coverage_counts.orderbook_shape`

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

1. 先定义 2 个新增 fixed shadow case 的 frame 与 expectation
2. 扩 CLI shadow registry 与 suite summary coverage
3. 冻结 regression
4. 回写文档
5. 跑验证并提交保存

---

## 7. 实施进度

- [x] 已确认继续沿 shadow supporting line 推进
- [x] 已确认本轮仍保持 `Phase 4` deferred
- [x] 已落盘本实施文档
- [x] 新增 rejection / liquidity cases 已落地
- [x] CLI regression 已冻结
- [x] 文档已回写
- [x] 验证通过并提交保存

当前结论：

- fixed shadow registry 现已从 6 个 case 扩到 8 个 case
- intentional-divergence 覆盖已从“主要是 orderbook spread/depth”扩展到：
  - ask-spread cash-limit
  - bid/ask round-trip spread
  - ask-depth VWAP
  - open-only volume-cap partial fill
  - zero-volume rejection
- `Phase 4` 仍保持 deferred；这轮只是继续补 replace-gate 需要的高信号 fixed evidence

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
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_rejection_liquidity
```

结果：

- 8 个 fixed shadow cases 全部 `unexpected_diffs = 0`
- `shadow_suite_manifest.json` 已稳定落：
  - `case_count = 8`
  - `comparison_type_counts.expected_parity = 3`
  - `comparison_type_counts.intentional_divergence = 5`
  - `intentional_divergence_reason_counts.open_only_volume_cap = 1`
  - `intentional_divergence_reason_counts.zero_volume_rejection = 1`
- 临时输出目录 `projects/engine_v2/.tmp_shadow_rejection_liquidity` 已清理

---

## 9. 风险与遗留项

1. 最大风险是把“简单的 single-symbol divergence”误扩成更大 scope 的 shadow harness 重构
2. 新 case 必须继续保持 fixed、可复现、legacy next-open long-only 边界
3. 这轮只补 open-only rejection / liquidity 证据，不代表已经覆盖更复杂的 multi-symbol buying-power 链

---

## 10. 完成状态

- [x] fixed shadow registry 已新增 2 个高信号 divergence case
- [x] new reason/evidence 合同已冻结
- [x] suite manifest 已稳定汇总新增 coverage / reason counts
- [x] 文档已更新到最终状态
- [x] 本轮已提交保存

# Engine V2 shadow sell-side liquidity case 实施文档

**文档状态**: completed
**创建日期**: 2026-04-08
**当前状态**: completed
**主线主题**: extend fixed shadow coverage with sell-side open-only liquidity and rejection divergence cases while keeping Phase 4 deferred

---

## 1. 背景

截至当前，V2 的 fixed shadow suite 已经覆盖：

- parity 基础切片
- orderbook spread / depth intentional divergence
- buy-side ask-spread cash-limit partial fill
- buy-side open-only volume-cap partial fill
- buy-side zero-volume rejection
- repo-local V1 structured bridge

但还有一个很明显的 coverage 不对称没有补上：

1. 当前 open-only rejection / liquidity divergence 主要仍集中在 buy side
2. sell side 虽然已经有 bid/ask round-trip spread case，但那是 orderbook 引用差异，不是最基础的 open-only bar tradability / liquidity 差异
3. 这意味着 fixed shadow 还不能稳定回答：
   - V2 在 sell leg 遇到 next-open volume cap 时，是否会稳定 partial fill 并留下 rejection 证据
   - V2 在 sell leg 遇到 next-open zero volume 时，是否会稳定拒单并保留持仓

如果不补这两个 case，那么当前 fixed shadow 虽然已经开始覆盖 open-only rejection / liquidity divergence，但仍然偏 buy-side，replace-gate 的高频卖侧风险还没有固定切片。

所以这轮目标不是重开 `Phase 4`，而是继续沿 shadow supporting line 把最基础的 sell-side evidence 补齐。

---

## 2. 本轮目标

本轮只推进一个 supporting mainline：

**新增 2 个 sell-side open-only fixed shadow cases，冻结卖侧 liquidity / rejection divergence 合同。**

完成后应满足：

1. fixed shadow registry 至少新增：
   - 1 个 sell-side `partial_fill_volume_cap` intentional-divergence case
   - 1 个 sell-side `no_volume` intentional-divergence case
2. 新 case 仍严格留在：
   - repo-local CLI shadow
   - `projects/engine_v2/`
   - single-symbol legacy next-open long-only
3. suite manifest 会直接汇总新增 sell-side reason / coverage
4. `Phase 4` 仍保持 deferred

---

## 3. 本轮范围

### 3.1 要做

1. 设计 2 个 round-trip sell-side fixed shadow cases
2. 冻结 explicit reason/evidence expectation
3. 更新 CLI regression 与 suite manifest 断言
4. 回写 README / docs index / standalone plan / baseline diff

### 3.2 明确不做

- 不重开 `Phase 4`
- 不扩到 `app/ / web / ai/`
- 不引入 multi-symbol shadow harness
- 不把 sell-side liquidity case 扩成更大的 forced-closeout 语义组

---

## 4. 目标合同

### 4.1 sell-side volume-cap divergence 合同

新增 case 至少应冻结：

- `comparison_type = intentional_divergence`
- V2 `rejections[0].reason_code == "partial_fill_volume_cap"`
- V2 第二笔 fill 为 `sell`
- V2 sell fill quantity 小于 V1 bridged sell quantity
- V2 sell fill 来自 `liquidity_pool = volume`

### 4.2 sell-side zero-volume divergence 合同

新增 case 至少应冻结：

- `comparison_type = intentional_divergence`
- V2 `rejections[0].reason_code == "no_volume"`
- V2 summary `fill_count == 1`
- V2 summary `rejection_count == 1`
- V2 sell leg不应产生 fill

### 4.3 suite 合同

新增 case 后，suite manifest 至少要能稳定反映：

- `case_count`
- updated `comparison_type_counts`
- updated `intentional_divergence_reason_counts`
- updated `coverage_counts.trade_pattern`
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

1. 定义 2 个 sell-side fixed shadow case 的 frame 与 expectation
2. 扩 CLI shadow registry 与 suite coverage/reason summary
3. 冻结 regression
4. 回写文档
5. 跑验证并提交保存

---

## 7. 实施进度

- [x] 已确认继续沿 shadow supporting line 推进
- [x] 已确认本轮仍保持 `Phase 4` deferred
- [x] 已落盘本实施文档
- [x] 新增 sell-side liquidity cases 已落地
- [x] CLI regression 已冻结
- [x] 文档已回写
- [x] 验证通过并提交保存

当前结论：

- fixed shadow registry 现已从 8 个 case 扩到 10 个 case
- intentional-divergence 覆盖现已不再只在 buy side 冻结 open-only rejection / liquidity 证据
- `Phase 4` 仍保持 deferred；这轮只是继续补 replace-gate 所需的卖侧 fixed evidence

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
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_sell_liquidity
```

结果：

- 10 个 fixed shadow cases 全部 `unexpected_diffs = 0`
- `shadow_suite_manifest.json` 已稳定落：
  - `case_count = 10`
  - `comparison_type_counts.expected_parity = 3`
  - `comparison_type_counts.intentional_divergence = 7`
  - `intentional_divergence_reason_counts.sell_open_only_volume_cap = 1`
  - `intentional_divergence_reason_counts.sell_zero_volume_rejection = 1`
- 临时输出目录 `projects/engine_v2/.tmp_shadow_sell_liquidity` 已清理

---

## 9. 风险与遗留项

1. 最大风险是把 sell-side liquidity case 误扩成更大 scope 的 broker-state 重构
2. 新 case 必须继续保持 fixed、可复现、single-symbol、legacy next-open long-only 边界
3. 这轮只补 sell-side open-only rejection / liquidity 证据，不代表已经进入 forced-closeout / margin closeout 状态空间

---

## 10. 完成状态

- [x] fixed shadow registry 已新增 2 个 sell-side高信号 divergence case
- [x] new reason/evidence 合同已冻结
- [x] suite manifest 已稳定汇总新增 sell-side coverage / reason counts
- [x] 文档已更新到最终状态
- [x] 本轮已提交保存

# Engine V2 shadow sell bid-depth case 实施文档

**文档状态**: completed
**创建日期**: 2026-04-08
**当前状态**: completed
**主线主题**: add a sell-side bid-depth VWAP shadow case and write a replace-gate assessment while keeping Phase 4 deferred

---

## 1. 背景

截至当前，V2 的 fixed shadow suite 已经具备：

- 3 个 parity case
- 7 个 intentional-divergence case
- buy-side open-only volume / zero-volume divergence
- sell-side open-only volume / zero-volume divergence
- bid/ask spread divergence
- ask-depth VWAP divergence
- repo-local V1 structured bridge

但还有两个紧挨着的缺口没有收口：

1. 当前 depth-driven divergence 仍偏 buy side
   已有 ask-depth VWAP case，但 sell side 仍缺“bid-depth 多档成交”的固定切片
2. 当前 fixed shadow 虽然已经扩到 10 个 case，但 replace-gate 的阶段判断还没有单点文档
   也就是：
   - 现在这 10 个 case 到底证明了什么
   - 还缺哪些能力，为什么仍不能替换 V1
   还没有一份独立、可引用的判断文档

如果不补这两个点，那么 fixed shadow 的 orderbook-depth 证据仍然不对称，而“是否成熟到可替换”的讨论也仍然只能分散在 README 和实施记录里。

所以这轮目标不是重开 `Phase 4`，而是继续沿 shadow supporting line：

- 补 sell-side bid-depth fixed evidence
- 把 replace-gate 的阶段判断正式落盘

---

## 2. 本轮目标

本轮只推进一个 supporting mainline：

**新增 1 个 sell-side bid-depth VWAP fixed shadow case，并新增一份 replace-gate 阶段判断文档。**

完成后应满足：

1. fixed shadow registry 至少新增：
   - 1 个 sell-side bid-depth VWAP intentional-divergence case
2. 新 case 仍严格留在：
   - repo-local CLI shadow
   - `projects/engine_v2/`
   - single-symbol legacy next-open long-only
3. 新增一份 replace-gate assessment 文档，明确：
   - 当前 fixed shadow 已覆盖什么
   - 当前仍缺什么
   - 为什么 `Phase 4` 仍继续 deferred
4. 不扩大 forced-closeout / house-rule 状态空间

---

## 3. 本轮范围

### 3.1 要做

1. 设计 sell-side bid-depth round-trip fixed shadow case
2. 为该 case 冻结 explicit reason/evidence expectation
3. 更新 CLI regression 与 suite manifest 断言
4. 新增 replace-gate assessment 文档
5. 回写 README / docs index / standalone plan / baseline diff

### 3.2 明确不做

- 不重开 `Phase 4`
- 不扩到 `app/ / web / ai/`
- 不引入 multi-symbol shadow harness
- 不把 replace-gate assessment 扩成主项目 rollout 文档

---

## 4. 目标合同

### 4.1 sell-side bid-depth divergence 合同

新增 case 至少应冻结：

- `comparison_type = intentional_divergence`
- V2 第二笔 fill 为 `sell`
- V2 第二笔 fill 的 `liquidity_pool == "bid_depth"`
- V2 第二笔 fill 的 `reference_price_source == "bid_price_1"`
- V2 第二笔 fill 至少消费 2 档 bid depth

### 4.2 assessment 合同

新增 replace-gate assessment 文档至少要回答：

1. 当前 fixed shadow 的 coverage 边界
2. 当前可确认的 parity / intentional-divergence 范围
3. 当前仍未覆盖的 replace risks
4. 为什么现阶段仍不能替换 V1 主链
5. 后续推荐顺序仍为何保持 `Phase 4` deferred

---

## 5. 涉及文件

预计涉及：

- `projects/engine_v2/src/engine_v2/adapters/cli.py`
- `projects/engine_v2/tests/test_cli_shadow.py`
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
- `docs/README.md`

---

## 6. 分步计划

1. 先定义 sell-side bid-depth fixed case 的 frame 与 expectation
2. 扩 CLI shadow registry 与 suite summary coverage
3. 新增 replace-gate assessment 文档
4. 回写文档
5. 跑验证并提交保存

---

## 7. 实施进度

- [x] 已确认继续沿 shadow supporting line 推进
- [x] 已确认本轮仍保持 `Phase 4` deferred
- [x] 已落盘本实施文档
- [x] 新增 sell-side bid-depth case 已落地
- [x] replace-gate assessment 文档已落地
- [x] CLI regression 已冻结
- [x] 文档已回写
- [x] 验证通过并提交保存

当前结论：

- fixed shadow registry 现已从 10 个 case 扩到 11 个 case
- depth-driven orderbook divergence 现已不再只覆盖 buy side，sell side 也有固定 VWAP evidence
- replace-gate 阶段判断现已有单点文档，不再散落在 README 与历史实施记录里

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
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_sell_bid_depth
```

结果：

- 11 个 fixed shadow cases 全部 `unexpected_diffs = 0`
- `shadow_suite_manifest.json` 已稳定落：
  - `case_count = 11`
  - `comparison_type_counts.expected_parity = 3`
  - `comparison_type_counts.intentional_divergence = 8`
  - `intentional_divergence_reason_counts.sell_bid_depth_vwap = 1`
- 临时输出目录 `projects/engine_v2/.tmp_shadow_sell_bid_depth` 已清理

---

## 9. 风险与遗留项

1. 最大风险是把“sell-side bid-depth evidence”误扩成更大 scope 的 orderbook simulator 重构
2. assessment 文档应总结当前 fixed shadow 的边界，而不是夸大为“已可替换主项目”
3. 这轮只补 sell-side depth evidence 与阶段判断，不代表已经进入 forced-closeout / margin / portfolio-level shadow

---

## 10. 完成状态

- [x] fixed shadow registry 已新增 1 个 sell-side bid-depth divergence case
- [x] replace-gate assessment 文档已新增并回写
- [x] suite manifest 已稳定汇总新增 coverage / reason counts
- [x] 文档已更新到最终状态
- [x] 本轮已提交保存

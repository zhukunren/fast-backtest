# Engine V2 shadow reason/evidence 实施文档

**文档状态**: completed
**创建日期**: 2026-04-08
**当前状态**: completed
**主线主题**: freeze reason/evidence contracts for fixed shadow intentional-divergence cases

---

## 1. 背景

截至当前：

- Phase 0/1/2/3 已完成；
- supporting shadow line已经补了 2 个 `intentional_divergence` fixed cases；
- `shadow_diff.json` 已经能把这些 case 的 `summary` / `curve` 差异归类成 `intentional_divergence`；
- `execution_replay` / `broker_report` 也已经能提供 queue / residual / orderbook / closeout 的最小解释 payload。

但当前 shadow artifact 仍然缺一层关键合同：

1. intentional-divergence case 现在虽然能“分类正确”，但还没有把：
   - 这类差异为什么是 intentional
   - 应该从 V2 artifact 里看到哪些证据
   显式冻结到 `shadow_diff.json`
2. 这意味着一旦后续 case 继续扩展，仍然要靠人手工打开：
   - `v2_result.json`
   - `execution_replay`
   - `broker_report`
   才能判断这次 diff 是否仍然符合预期
3. 如果将来 intentional-divergence case 退化成“分类还在，但关键 evidence 已丢”，当前 CLI smoke 也不会直接把它算成 unexpected diff

所以这轮不应该重开新的语义主线，而应该先把：

**fixed shadow case 的 reason/evidence 合同也冻结下来。**

---

## 2. 本轮目标

本轮只推进一个主线：

**为 fixed intentional-divergence cases 增加 reason/evidence 合同，并把它们直接写进 `shadow_diff.json`。**

完成后应满足：

1. intentional-divergence case 不只会标 `intentional_divergence`
2. `shadow_diff.json` 还会显式落：
   - `reason_code`
   - `summary`
   - `evidence_checks`
3. evidence check 会直接从 `v2_result.json` / V2 artifact 中取值验证
4. 如果 intentional-divergence case 的关键 evidence 丢失，CLI shadow 会把它计入 unexpected diff

---

## 3. 本轮范围

### 3.1 要做

1. 为 fixed shadow case 增加 reason/evidence metadata 合同
2. 为 intentional-divergence case 落 path-based evidence checks
3. 在 `shadow_diff.json` 中新增 explanation block
4. 让 failed evidence checks 进入 unexpected diff 统计
5. 增加 CLI regression
6. 回写 README / docs / standalone plan

### 3.2 明确不做

- 不改 V1 bridge
- 不新增新的 execution / accounting 语义
- 不重开 `Phase 4`
- 不把 shadow reason/evidence 做成通用规则引擎

---

## 4. 目标合同

### 4.1 case expectation 合同

intentional-divergence case 至少要定义：

- `reason_code`
- `summary`
- `evidence_checks`

其中 `evidence_checks` 至少支持最小 path-based 检查，例如：

- 等于某个值
- 大于等于某个值

### 4.2 shadow diff explanation 合同

`shadow_diff.json` 对 intentional-divergence case 至少新增：

- `intentional_divergence_explanation.reason_code`
- `intentional_divergence_explanation.summary`
- `intentional_divergence_explanation.status`
- `intentional_divergence_explanation.checks`

每条 check 至少要包含：

- `path`
- `comparison`
- `expected`
- `actual`
- `status`
- `category`
- `explanation`

### 4.3 unexpected diff 合同

如果 intentional-divergence case 的 evidence check 失败：

- 该 check 必须按 `bug` 计类
- `unexpected_diff_count` 必须增加

也就是说，“分类还是 intentional_divergence，但 evidence 已经丢了”不能再静默通过。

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

1. 定义 fixed case 的 reason/evidence metadata 形状
2. 落地 shadow diff explanation block
3. 让 evidence failure 进入 unexpected diff 统计
4. 补 CLI regression
5. 回写文档
6. 完成验证并提交保存

---

## 7. 实施进度

- [x] 已确认当前缺口是 intentional-divergence 的 reason/evidence 合同
- [x] 已落盘本实施文档
- [x] case expectation 合同已落地
- [x] shadow diff explanation block 已落地
- [x] evidence failure 已进入 unexpected diff 统计
- [x] CLI regression 已冻结
- [x] 文档已回写
- [x] 全量验证通过

当前结论：

- intentional-divergence case 现已不再只是“分类正确”，而是会把 `reason_code` / `summary` / `evidence_checks` 直接冻结进 `shadow_diff.json`
- evidence check 失败现会被记成 `bug` 并进入 `unexpected_diff_count`
- `Phase 4` 仍继续 deferred；当前不需要因为 supporting line 完成而重开新的复杂语义主线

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
python -m engine_v2.adapters.cli --case legacy_next_open_depth_vwap_hold_divergence --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_reason
```

结果：

- shadow run 返回 `unexpected_diffs=0`
- `intentional_divergence_explanation.reason_code == orderbook_depth_vwap`
- `intentional_divergence_explanation.status == verified`
- 临时输出目录 `projects/engine_v2/.tmp_shadow_reason` 已清理

---

## 9. 风险与遗留项

1. 最大风险是把 reason/evidence 做成过度抽象的规则系统
2. path-based evidence 只应该服务于 fixed shadow cases，不应膨胀成全量 adapter DSL
3. evidence failure 要能暴露真实退化，但不能把合理的 intentional-divergence 又误判成 bug

---

## 10. 完成状态

- [x] intentional-divergence case 已冻结 reason/evidence 合同
- [x] shadow diff explanation 已稳定落盘
- [x] evidence failure 已进入 unexpected diff 统计
- [x] 文档已更新到最终状态
- [x] 本轮已提交保存

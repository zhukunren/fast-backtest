# Engine V2 shadow lineage-runtime blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-09
**完成日期**: 2026-04-09
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow suite 中继续补齐 lineage 相关的剩余高信号 blind spot，优先冻结 stale modify ignore 与 multi-replace lineage chain 两类 parity evidence

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_STALE_LINEAGE_PLAN_2026-04-09.md` 完成后，fixed shadow suite 已有：

- `case_count = 24`
- `expected_parity = 16`
- `intentional_divergence = 8`
- 已补 13 类最小 parity blind-spot slice：
  - same-day proceeds
  - same-day cash-chain partial fill
  - rank competition
  - shared bar liquidity queue
  - sell-side position-limit partial fill
  - GTC resting-priority queue
  - GTC replacement-leaf priority reset
  - GTC cancel acknowledged
  - GTC modify in place
  - GTC replace-then-cancel-new-leaf
  - GTC multi-modify-then-cancel
  - GTC stale-cancel-ignored
  - GTC stale-competing-replace-ignored

当前 replace-gate assessment 仍明确写着，fixed shadow 还不能稳定回答：

- stale modify ignored runtime
- 更长 replacement lineage chain runtime

上一轮已经先把 stale ancestor cancel ignore 与 competing stale replace ignore 冻结成 fixed parity evidence。
因此这一轮的最高收益项不再是“stale lineage 是不是存在”，而是：

- stale modify request 在 ancestor 已 stale、但 active descendant 仍存在时，是否也会稳定 ignore；
- replacement lineage 如果跨 2 次 replace 延续，fixed shadow 是否仍能冻结正确的 active leaf / event / fill 轨迹。

如果这两类 lineage blind spot 继续空着，fixed shadow 对 replace gate 的解释仍会卡在“只验证单步 replace 或 stale cancel”这一层，无法回答更接近真实 runtime 的多 revision lineage 行为。

---

## 2. 本轮目标

本轮只推进一个 supporting mainline：

**把 fixed shadow 扩到最小 lineage-runtime continuation，并补 2 条新的 parity evidence。**

具体目标：

1. 新增 2 个 `expected_parity` shadow cases：
   - `legacy_next_open_gtc_stale_modify_ignored_parity`
   - `legacy_next_open_gtc_multi_replace_chain_parity`
2. 冻结 stale modify ignore 的最小合同：
   - stale modify 不产出 `modify_acknowledged`
   - stale modify 不改变 active leaf
3. 冻结 multi-replace lineage chain 的最小合同：
   - 两次 replace 只留下最后一个 active leaf
   - `events` / `rejections` / `fills` 维持稳定 lineage 轨迹
4. 如固定切片暴露 repo-local fixed-order V1 bridge 的缺口，只允许补最小 supporting helper，不扩写通用 lineage framework

---

## 3. 为什么现在做这个，而不是做别的

### 3.1 为什么不是直接重开 `Phase 4`

`Phase 4` 关注的是 forced-closeout / house-rule 组合状态空间。
当前 replace-gate assessment 仍明确要求它继续 deferred。
lineage blind spot 还没有收口前，重开 `Phase 4` 只会把更复杂 closeout 噪声引进 shadow diff。

### 3.2 为什么先做 stale modify ignored

上一轮已经证明 stale cancel 和 stale competing replace 会被 ignore。
但 modify 仍是 control request 的最后一个空白点：

1. 如果 stale modify 错误地产生 `modify_acknowledged`，会直接污染 `events` diff；
2. 如果 stale modify 错误改写 active leaf，会把后续 fill / residual / priority 事实全部带偏。

所以它比继续机械扩展相似 replace/cancel case 更值钱。

### 3.3 为什么同时补 multi-replace lineage chain

只补 stale modify 还不够，因为 fixed shadow 仍会停留在“单步 replace + ignore”层面。
multi-replace chain 能回答：

1. lineage root 是否会跨多次 replace 保持一致；
2. 旧 leaf 被 replace 后是否会正确退出 active set；
3. 最终 fill 是否只归属于最后一个 active leaf。

这正好与 stale modify ignored 形成互补：一个验证 stale control ignore，一个验证 active lineage continuation。

---

## 4. 本轮范围

### 4.1 要做

1. 在 fixed shadow registry 中新增 2 个 parity cases；
2. 为这 2 个 case 补最小专项测试与 suite manifest contract；
3. 更新 V2 README / docs 索引 / replace-gate assessment / sequence snapshot / standalone plan / baseline diff；
4. 如有必要，仅在 repo-local fixed-order V1 bridge 中补最小 lineage supporting helper

### 4.2 明确不做

本轮明确不做：

- 不重开 `Phase 4`
- 不引入通用 lineage graph / replay framework
- 不扩厚 `events` / `broker_report` payload
- 不接入主项目默认入口
- 不触碰 `projects/engine_v2/` 之外的非 V2 实现

---

## 5. 关键设计决定

### 5.1 stale modify ignored 继续沿用最小 stale-lineage helper

如果 target 已不在 active set，但同 lineage 仍有 active leaf，则 stale modify 与 stale cancel / stale competing replace 一样统一 ignore。

这轮不单独引入新的 lineage 状态结构，优先复用上一轮补好的最小 helper。

### 5.2 multi-replace chain 只冻结最小 runtime 事实

这轮不追求“任意长度 lineage replay”。
只冻结最小必需事实：

1. replace #1 acknowledged
2. replace #2 acknowledged
3. 只有最后一个 leaf 会 fill
4. earlier root / mid leaf 不会重新进入 executable set

### 5.3 这仍是 fixed shadow supporting line，不是 rollout gate 打开

即使本轮完成，结论仍然只是：

- fixed shadow 的 lineage blind spot 更少了；
- replace gate 诊断更稳了；
- 但这仍不代表 V2 已可替换 V1 主链。

---

## 6. 目标合同

### 6.1 `legacy_next_open_gtc_stale_modify_ignored_parity`

至少冻结：

- `comparison_type = expected_parity`
- 单 symbol / next-open / buy-side / GTC replacement lineage
- `events` 只保留真正 active request 的 `replace_acknowledged`
- stale modify request 不产生：
  - `modify_acknowledged`
  - 新的 active pending leaf
- later fills 只来自 active replacement leaf
- `summary.end_equity` 一致

### 6.2 `legacy_next_open_gtc_multi_replace_chain_parity`

至少冻结：

- `comparison_type = expected_parity`
- 单 symbol / next-open / buy-side / GTC multi-replace lineage
- `events` 至少稳定为两条 `replace_acknowledged`
- `rejections` 至少稳定为两条 `order_replaced`
- later fills 只来自最后一个 active leaf
- intermediate leaf 不会被错误执行

### 6.3 suite 合同

本轮完成后，fixed shadow suite 至少应变为：

- `case_count = 26`
- `expected_parity = 18`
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
- `projects/engine_v2/docs/ENGINE_V2_SHADOW_LINEAGE_RUNTIME_PLAN_2026-04-09.md`
- `docs/README.md`

---

## 8. 验证门槛

至少完成：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_lineage_runtime
```

完成标准：

- registry / suite manifest contract 更新通过
- 新增 2 个 lineage-runtime parity case 通过
- full suite `unexpected_diffs = 0`

---

## 9. 完成后文档回写要求

完成后至少同步：

1. 本文档状态改为 `completed`，补完成日期与实际结果
2. `projects/engine_v2/docs/ENGINE_V2_NEXT_STEP_SEQUENCE_PLAN_2026-04-08.md` 增加阶段快照
3. `projects/engine_v2/docs/ENGINE_V2_SHADOW_REPLACE_GATE_ASSESSMENT_2026-04-08.md` 更新 blind-spot 数量与下一步建议
4. `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md` / `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md` 回写本轮完成记录

---

## 10. 实际完成结果

### 10.1 已完成实现

- fixed shadow registry 已从 24 个 case 扩到 26 个 case，新增：
  - `legacy_next_open_gtc_stale_modify_ignored_parity`
  - `legacy_next_open_gtc_multi_replace_chain_parity`
- stale-modify parity 现已冻结：
  - stale modify request 不会额外产出 `modify_acknowledged`
  - `events` 只保留真正 active request 的 `replace_acknowledged`
  - later fills 只来自 active leaf `buy-gtc-leaf`
- multi-replace-chain parity 现已冻结：
  - V1 / V2 都会输出 2 条 `replace_acknowledged`
  - V1 / V2 都会输出 2 条 `order_replaced`
  - later fills 只来自最终 active leaf `buy-gtc-leaf`

### 10.2 实际设计落点

- 本轮没有继续扩写新的通用 lineage helper
- stale modify ignore 直接复用了上一轮 stale-lineage helper
- multi-replace lineage chain 直接复用了现有 lineage-root / active-leaf tracking
- 这说明当前 repo-local fixed shadow runtime 的最小 lineage helper 已足以承载本轮两个 blind spot

### 10.3 suite 结果

- `case_count = 26`
- `expected_parity = 18`
- `intentional_divergence = 8`
- parity blind-spot slice 已补到 15 类：
  - same-day proceeds
  - same-day cash-chain partial fill
  - rank competition
  - shared bar liquidity queue
  - sell-side position-limit partial fill
  - GTC resting-priority queue
  - GTC replacement-leaf priority reset
  - GTC cancel acknowledged
  - GTC modify in place
  - GTC replace-then-cancel-new-leaf
  - GTC multi-modify-then-cancel
  - GTC stale-cancel-ignored
  - GTC stale-competing-replace-ignored
  - GTC stale-modify-ignored
  - GTC multi-replace-chain

### 10.4 验证结果

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
# 36 passed

python -m pytest projects/engine_v2/tests -q
# 198 passed

python -m pytest tests/test_documentation_contracts.py -q
# 3 passed

$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_lineage_runtime
# 26 cases, unexpected_diffs = 0
```

### 10.5 完成检查

- [x] 已新增 stale modify ignored parity case
- [x] 已新增 multi-replace lineage chain parity case
- [x] 已更新 suite manifest contract
- [x] 已回写 sequence / assessment / standalone / baseline diff
- [x] 已完成验证并确认 full suite `unexpected_diffs = 0`

# Engine V2 shadow stale-lineage blind spot 实施计划

**文档状态**: completed
**创建日期**: 2026-04-09
**完成日期**: 2026-04-09
**适用范围**: `projects/engine_v2/` 独立子项目
**用途**: 在 fixed shadow suite 中补最小 stale-lineage ignore runtime evidence，并让 repo-local fixed-order V1 bridge 能区分 stale-lineage ignore 与 truly inactive target

---

## 1. 背景

截至 `projects/engine_v2/docs/ENGINE_V2_SHADOW_CONTROL_RUNTIME_PLAN_2026-04-09.md` 完成后，V2 fixed shadow suite 已有：

- `case_count = 22`
- `expected_parity = 14`
- `intentional_divergence = 8`
- 已补 11 类最小 parity blind-spot slice：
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

但当前 replace-gate assessment 仍明确写着，fixed shadow 还不能稳定回答：

- stale-lineage ignore runtime
- competing stale replacement ignore
- 更长 replacement lineage chain runtime

上一轮已经先修正了 repo-local fixed-order V1 bridge 的 same-day control timing。
因此这一轮的最高收益 blind spot 不再是 timing，而是：

- 当 target 已不是 active leaf，但同一 lineage 仍有 active descendant 时，
- repo-local fixed-order V1 bridge 能否像 V2 一样把 stale control / stale replacement request 识别为 **ignore**，
- 而不是误判为 invalid target、错误 ack，或错误把 competing stale replacement 放进 executable set。

如果这个边界不先冻结，后续继续补 richer lineage chain 也会把“stale-lineage ignore 错误”污染成“lineage chain runtime 错误”。

---

## 2. 本轮目标

本轮只推进一个 supporting mainline：

**把 fixed shadow 扩到最小 stale-lineage ignore runtime，并补 2 条最值钱的 parity evidence。**

具体目标：

1. 让 repo-local fixed-order V1 bridge 能识别“target 已 stale，但同 lineage 仍有 active leaf”的 ignore 语义；
2. 不为 stale-lineage request 生成错误 `cancel_acknowledged` / `replace_acknowledged` / rejection；
3. 新增 2 个 `expected_parity` shadow cases：
   - `legacy_next_open_gtc_stale_cancel_ignored_parity`
   - `legacy_next_open_gtc_stale_competing_replace_ignored_parity`
4. 让 fixed shadow 开始能回答：
   - stale ancestor cancel request 是否会被稳定 ignore
   - competing stale replacement request 是否不会变成 active leaf，也不会进入后续 executable set

---

## 3. 为什么现在做这个，而不是做别的

### 3.1 为什么不是先做更长 lineage chain runtime

更长 lineage chain 很重要，但它依赖 stale-lineage ignore 边界先是对的。
否则 later-chain diff 很容易只是 stale target 被错误处理后的连锁噪声。

### 3.2 为什么不是先补 stale modify ignored

stale modify ignored 也有价值，但当前更值钱的是：

1. stale cancel ignored，能证明不会错误终止 active descendant；
2. competing stale replace ignored，能证明不会生成“从未真正 active 的错误 competing leaf”。

这两条能同时覆盖 stale **control request ignore** 与 stale **replacement submission ignore** 两个方向，收益更高。

### 3.3 为什么必须先让 V1 bridge 能区分 stale ignore 与 truly inactive

因为 fixed shadow 的价值不只是“有个 diff”，而是“diff 能被正确解释”：

1. stale-lineage target 应是 intentional ignore，不是 invalid target；
2. competing stale replacement 应是 no-op ignore，不是可执行新单；
3. 如果 bridge 把这两类都直接抛成错误或执行掉，就会制造假 diff / 假 parity。

---

## 4. 本轮范围

### 4.1 要做

1. 为 repo-local fixed-order V1 bridge 增加最小 lineage-root / active-leaf 跟踪；
2. 在 fixed shadow helper 中识别 stale-lineage ignore：
   - stale ancestor cancel ignored
   - stale competing replacement ignored
3. 新增 2 个 parity cases：
   - stale ancestor cancel ignored
   - competing stale replacement ignored
4. 更新 tests / suite manifest / 阶段文档

### 4.2 明确不做

本轮明确不做：

- 不补 stale modify ignored parity case
- 不补 longer lineage chain parity case
- 不扩更厚的 lineage metadata mirror
- 不改主项目 V1 broker 语义
- 不重开 `Phase 4`

---

## 5. 关键设计决定

### 5.1 stale-lineage ignore 的判定只依赖最小 lineage-root 事实

repo-local fixed-order V1 bridge 本轮只补最小 helper：

1. original order submission 建立 lineage root
2. acknowledged replacement leaf 继承 lineage root
3. 若 target 已 inactive，但同 lineage 仍存在其他 active leaf，则该 target 视为 stale-lineage target

### 5.2 stale cancel / stale competing replace 一律 ignore

当前 supporting helper 语义固定为：

- stale ancestor cancel request -> ignore
- stale competing replacement request -> ignore

即：

- 不产出错误 ack
- 不产出新的 rejection
- 不改变 active pending set

### 5.3 truly inactive target 仍不是这轮的主题

这轮不是在 fixed shadow 里重做一套通用 invalid-target contract。
本轮只补 stale-lineage ignore 所需的最小识别边界。

---

## 6. 目标合同

### 6.1 `legacy_next_open_gtc_stale_cancel_ignored_parity`

至少冻结：

- `comparison_type = expected_parity`
- 单 symbol / next-open / buy-side / GTC replacement lineage
- `events` 只出现：
  - `replace_acknowledged`
- stale cancel request 不产生：
  - `cancel_acknowledged`
  - `order_cancelled`
- 后续 active leaf 仍会在 later bar 正常 fill
- `summary.end_equity` 一致

### 6.2 `legacy_next_open_gtc_stale_competing_replace_ignored_parity`

至少冻结：

- `comparison_type = expected_parity`
- 单 symbol / next-open / buy-side / GTC replacement lineage
- 同一 stale root 上只有第一条 replace request 成为 active leaf
- `events` 只出现：
  - `replace_acknowledged`
- competing stale replacement request 不产生：
  - 第二个 `replace_acknowledged`
  - 第二条 `order_replaced`
- later fills 只来自真正 active 的 replacement leaf

### 6.3 suite 合同

本轮完成后，fixed shadow suite 至少应变为：

- `case_count = 24`
- `expected_parity = 16`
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
- `docs/README.md`

---

## 8. 验证门槛

至少完成：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_stale_lineage
```

完成标准：

- registry / suite manifest contract 更新通过
- 新增 2 个 stale-lineage parity case 通过
- full suite `unexpected_diffs = 0`

---

## 9. 完成后预期阶段变化

如果本轮完成，则 replace-gate 判断会从：

- “已开始覆盖最小 multi-step control runtime blind spot”

推进到：

- “已开始覆盖最小 stale-lineage ignore runtime blind spot”

但结论仍不变化：

- V2 仍然是成熟的 fixed-slice diagnostics
- 仍然不能直接替换 V1 主链

---

## 10. 实际完成结果

- repo-local fixed-order V1 bridge 现已补最小 stale-lineage helper：
  - original submission 建立 lineage root
  - replacement leaf 继承 lineage root
  - 当 stale target 所在 lineage 仍有 active leaf 时，stale `cancel` / competing stale `replace` 会被 ignore
- 新增的 2 个 parity cases 已落地：
  - `legacy_next_open_gtc_stale_cancel_ignored_parity`
  - `legacy_next_open_gtc_stale_competing_replace_ignored_parity`
- stale-cancel case 现已证明：
  - stale ancestor `cancel` request 不会错误产出 `cancel_acknowledged`
  - later fill 仍只来自 active leaf
- stale-competing-replace case 现已证明：
  - 同一 stale root 上只有第一条 replacement request 会成为 active leaf
  - competing stale replacement 不会进入 executable set
- suite manifest 已更新为：
  - `case_count = 24`
  - `expected_parity = 16`
  - `intentional_divergence = 8`
- 实际验证结果：
  - `python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q` -> `34 passed`
  - `python -m pytest projects/engine_v2/tests -q` -> `196 passed`
  - `python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`
  - `python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_stale_lineage` -> `24` 个 case 全部 `unexpected_diffs = 0`

## 11. 完成状态

- [x] 已明确本轮 stale-lineage blind spot 的目标
- [x] 已明确本轮非目标
- [x] 已为 repo-local fixed-order V1 bridge 增加最小 stale-lineage ignore helper
- [x] 已新增 2 个 stale-lineage parity shadow case
- [x] 已更新测试与阶段文档
- [x] 已完成验证并提交保存

# Engine V2 shadow bridge gap 实施文档

**文档状态**: completed
**创建日期**: 2026-04-08
**当前状态**: completed
**主线主题**: freeze V1 bridge gap contracts in `shadow_diff.json` and extend fixed shadow coverage

---

## 1. 背景

截至当前，V2 的 repo-local shadow 已经具备：

- parity cases
- intentional-divergence cases
- diff-driven payload
- reason/evidence contracts

但还有两个紧挨着的缺口没有收口：

1. `shadow_diff.json` 里的 `orders` / `fills` / `rejections` / `ledger` 仍然只是：
   - `category = not_yet_supported`
   - 一句 explanation
   还没有把“为什么 unsupported、缺的是哪一侧、V2 侧已经有哪些对应证据”冻结成显式 bridge gap 合同。

2. fixed shadow coverage 虽然已经有 4 个 case，但还缺两类很有价值的切片：
   - 带显式 orderbook 列、但仍然应该 parity 的 neutral orderbook parity case
   - ask-side spread + cash-limit partial fill 的 divergence case

如果不补上这两点，shadow 继续推进时仍然会有两个问题：

- `not_yet_supported` 容易退化成“知道缺，但不知道缺口边界”的黑盒
- fixed shadow coverage 还不能同时覆盖：
  - neutral orderbook parity
  - partial-fill cash-limit divergence

所以这轮目标不是开启新语义，而是继续把 shadow 的边界说明做实。

---

## 2. 本轮目标

本轮只推进一个 supporting mainline：

**为 `not_yet_supported` section 增加显式 V1 bridge gap 合同，并补 2 个更有价值的 fixed shadow cases。**

完成后应满足：

1. `shadow_diff.json.sections.orders/fills/rejections/ledger` 都会显式落：
   - `reason_code`
   - `bridge_gap`
2. `bridge_gap` 至少说明：
   - 缺口在 V1 bridge 哪一侧
   - 当前 V1 现有 payload 是什么
   - V2 当前已经有哪些对应 evidence path
   - 下一步 enablement hint 是什么
3. fixed shadow registry 至少新增：
   - 1 个 neutral orderbook parity case
   - 1 个 ask-spread cash-limit divergence case
4. CLI regression 会同时冻结：
   - unsupported bridge gap 合同
   - 新增 parity / divergence case 合同

---

## 3. 本轮范围

### 3.1 要做

1. 为 unsupported sections 增加 V1 bridge gap 合同
2. 新增 neutral orderbook parity case
3. 新增 ask-spread cash-limit divergence case
4. 补 CLI regression
5. 回写 README / docs index / standalone plan / baseline diff

### 3.2 明确不做

- 不扩 V1 bridge 真实 broker lifecycle
- 不改变 `not_yet_supported` 的整体分类结论
- 不重开 `Phase 4`
- 不把 fixed shadow registry 扩成广义输入翻译层

---

## 4. 目标合同

### 4.1 bridge gap 合同

unsupported section 至少新增：

- `reason_code`
- `bridge_gap.missing_from`
- `bridge_gap.v1_current_payload`
- `bridge_gap.required_v1_payload`
- `bridge_gap.available_v2_paths`
- `bridge_gap.next_enablement`

### 4.2 coverage 合同

新增 parity case 必须保持：

- `summary.category == expected_parity`
- `curve.category == expected_parity`
- `unexpected_diff_count == 0`

新增 divergence case 必须保持：

- `summary.category == intentional_divergence`
- `curve.category == intentional_divergence`
- `unexpected_diff_count == 0`

并且 divergence case 要有显式 reason/evidence。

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

1. 定义 unsupported section 的 bridge gap shape
2. 扩 2 个 fixed shadow cases
3. 冻结 CLI regression
4. 回写文档
5. 完成验证并提交保存

---

## 7. 实施进度

- [x] 已确认本轮是 shadow bridge gap + case coverage supporting mainline
- [x] 已落盘本实施文档
- [x] bridge gap 合同已落地
- [x] 新增 parity / divergence cases 已落地
- [x] CLI regression 已冻结
- [x] 文档已回写
- [x] 全量验证通过

当前结论：

- `not_yet_supported` section 已不再只是 explanation，而是会显式落 `reason_code + bridge_gap`
- fixed shadow registry 已扩到 6 个 case：
  - 3 个 parity
  - 3 个 intentional divergence
- `Phase 4` 仍继续 deferred；这轮只是把 shadow 本身的解释边界和 coverage 做完整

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
python -m engine_v2.adapters.cli --case legacy_next_open_ask_spread_cash_limit_hold_divergence --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_bridge_gap
```

结果：

- shadow run 返回 `unexpected_diffs=0`
- unsupported section 已显式落 `reason_code` / `bridge_gap`
- 新增 ask-spread cash-limit divergence case 已稳定归类为 `intentional_divergence`
- 临时输出目录 `projects/engine_v2/.tmp_shadow_bridge_gap` 已清理

---

## 9. 风险与遗留项

1. 最大风险是把 bridge gap 合同做成过度抽象的 schema
2. 新增 case 仍必须留在 legacy next-open long-only frame 内
3. `not_yet_supported` 需要更可解释，但不能伪装成“已经支持”

---

## 10. 完成状态

- [x] shadow unsupported section 已冻结 bridge gap 合同
- [x] fixed shadow coverage 已扩到 6 个 case
- [x] CLI regression 已覆盖 bridge gap + 新 case
- [x] 文档已更新到最终状态
- [x] 本轮已提交保存

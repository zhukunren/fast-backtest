# Engine V2 shadow suite status 实施文档

**文档状态**: completed
**创建日期**: 2026-04-08
**当前状态**: completed
**主线主题**: freeze suite-level shadow health statuses and reason-code summaries

---

## 1. 背景

截至当前，V2 的 repo-local shadow 已经具备：

- fixed shadow case 的 machine-readable `coverage` contract
- root-level `shadow_suite_manifest.json`
- intentional-divergence `reason/evidence` 合同
- unsupported section 的 V1 bridge-gap 合同

但 suite artifact 还有一层很关键的信息没有冻结：

1. suite summary 目前能汇总 case 数、coverage counts、unsupported section counts，但还不能直接回答：
   - 当前这些 case 是 `expected_parity_verified`、`intentional_divergence_verified`，还是出现了 unexpected diff
   - intentional-divergence 覆盖了哪些 `reason_code`
   - unsupported section 当前具体冻结了哪些 bridge-gap `reason_code`
2. per-case row 目前也还缺最小 health/status 归纳：
   - 只有 `unexpected_diff_count`
   - 只有 `unsupported_sections`
   还没有显式落：
   - case status
   - comparison status
   - intentional-divergence explanation status
   - unsupported reason-code map
   - unexpected bug check 摘要

如果不补这层，suite manifest 虽然已经有 coverage 聚合，但“运行状态”和“理由覆盖”仍然要靠人工继续翻每个 `shadow_diff.json`。

所以这轮目标不是补新执行语义，而是继续把 shadow suite 的状态合同做扎实。

---

## 2. 本轮目标

本轮只推进一个 supporting mainline：

**为 `shadow_suite_manifest.json` 冻结 suite-level status / reason summary，并为 per-case row 增加最小 health 合同。**

完成后应满足：

1. per-case row 会显式落：
   - `case_status`
   - `comparison_status`
   - `intentional_divergence_status`
   - `unsupported_reason_codes`
   - `unexpected_bug_checks`
2. suite summary 至少会新增：
   - `case_status_counts`
   - `comparison_status_counts`
   - `intentional_divergence_status_counts`
   - `intentional_divergence_reason_counts`
   - `bridge_gap_reason_counts`
3. selector 运行 `v1` / `v2` / `v2_shadow` 时，suite manifest 的 status 合同都保持稳定

---

## 3. 本轮范围

### 3.1 要做

1. 为 suite per-case row 增加 health/status fields
2. 为 suite summary 增加 status / reason-code 聚合
3. 补 CLI regression，冻结上述 suite-status 合同
4. 回写 README / docs index / standalone plan / baseline diff

### 3.2 明确不做

- 不新增 execution / accounting / forced-closeout 语义
- 不扩 V1 bridge 的真实 broker lifecycle 支持
- 不重开 `Phase 4`
- 不把 suite status 做成新的通用报表系统
- 不改变现有 fixed shadow case registry

---

## 4. 目标合同

### 4.1 per-case status 合同

每个 `shadow_suite_manifest.json.cases[*]` 至少新增：

- `case_status`
- `comparison_status`
- `intentional_divergence_status`
- `unsupported_reason_codes`
- `unexpected_bug_checks`

### 4.2 suite summary 合同

`shadow_suite_manifest.json.summary` 至少新增：

- `case_status_counts`
- `comparison_status_counts`
- `intentional_divergence_status_counts`
- `intentional_divergence_reason_counts`
- `bridge_gap_reason_counts`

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

1. 先定义 suite-level case status / reason summary shape
2. 在 `shadow_suite_manifest.json` 落 per-case status 与 summary counters
3. 补 CLI regression，覆盖 `v1` / `v2` / `v2_shadow`
4. 跑验证
5. 回写文档并提交保存

---

## 7. 实施进度

- [x] 已确认本轮继续沿 shadow supporting line 推进
- [x] 已落盘本实施文档
- [x] per-case status 合同已落地
- [x] suite summary status/reason 合同已落地
- [x] CLI regression 已冻结
- [x] 文档已回写
- [x] 验证通过

当前结论：

- `shadow_suite_manifest.json` 现已能直接表达 verified / not_run / unexpected diff 等 suite-level 状态，而不再只停留在 coverage 计数
- intentional-divergence reason coverage 与 bridge-gap reason coverage 现都已能在 suite summary 中直接汇总
- 当前仍不需要重开 `Phase 4`；这轮只是继续把 supporting shadow 线的 suite 诊断合同做完整

---

## 8. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_suite_status
```

已执行并通过：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
```

CLI smoke 已执行并通过：

```powershell
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_suite_status
```

结果：

- suite summary 已稳定落 `case_status_counts` / `comparison_status_counts`
- suite summary 已稳定落 `intentional_divergence_reason_counts` / `bridge_gap_reason_counts`
- per-case row 已稳定落 `unsupported_reason_codes` / `unexpected_bug_checks`
- 临时输出目录 `projects/engine_v2/.tmp_shadow_suite_status` 已清理

---

## 9. 风险与约束

1. 最大风险是把 suite status 合同做成过度抽象的状态机
2. status / reason summary 只应服务于 fixed shadow suite，不应膨胀成通用诊断平台
3. 新增状态字段要能解释现有 shadow 结果，但不能伪装成“bridge gap 已解决”

---

## 10. 完成标准

- [x] suite per-case row 已稳定落 status / reason fields
- [x] suite summary 已稳定落 status / reason counters
- [x] regression 已覆盖新的 suite-status 合同
- [x] 文档已更新到最终状态
- [x] 本轮已提交保存

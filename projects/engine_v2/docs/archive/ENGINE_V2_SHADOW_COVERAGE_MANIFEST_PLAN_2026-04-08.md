# Engine V2 shadow coverage manifest 实施文档

**文档状态**: completed
**创建日期**: 2026-04-08
**当前状态**: completed
**主线主题**: freeze machine-readable shadow coverage contracts and suite-level summary artifacts

---

## 1. 背景

截至当前，V2 的 repo-local shadow 已经具备：

- 6 个 fixed shadow cases
- parity / intentional-divergence 分类
- reason/evidence 合同
- unsupported section 的 V1 bridge gap 合同

但 shadow supporting 线还有一个明显缺口没有冻结：

1. `case_manifest.json` 目前只记录 case 基本信息与输入摘要，还没有显式回答：
   - 这个 case 覆盖的是哪类 legacy surface
   - 它属于 hold 还是 round-trip
   - 它是 plain open、neutral orderbook、bid/ask spread 还是 depth VWAP
   - 它有没有 cash-limit partial-fill 语义
2. 当 CLI 跑 `--case all` 时，当前只会分 case 落 artifact，没有 root-level 的 suite summary：
   - 无法直接看出当前 fixed shadow 一共覆盖了哪些语义面
   - 无法直接汇总 comparison type / unexpected diff / unsupported sections
   - coverage 仍然主要靠 README 和人工记忆维护

如果不把这些信息也冻结成 machine-readable artifact，shadow line 虽然已经有 6 个 case，但“覆盖了什么”仍然容易重新退化成只存在于文档里的隐式知识。

所以这轮目标不是补新执行语义，而是继续把 shadow 的 coverage contract 做扎实。

---

## 2. 本轮目标

本轮只推进一个 supporting mainline：

**为 fixed shadow case 冻结 coverage manifest，并新增 root-level suite summary artifact。**

完成后应满足：

1. 每个 `case_manifest.json` 都会显式落最小 coverage contract
2. `main()` 驱动的 shadow run 会在 output root 额外落一个 suite-level manifest
3. suite manifest 至少能汇总：
   - case 数量
   - parity / divergence 数量
   - unexpected diff 总量
   - unsupported section 覆盖情况
   - fixed shadow 覆盖的关键 axes
4. regression 会冻结上述 contract

---

## 3. 本轮范围

### 3.1 要做

1. 为 `ShadowCase` 增加最小 coverage metadata
2. 为 `case_manifest.json` 增加 coverage block
3. 为 CLI run 增加 root-level `shadow_suite_manifest.json`
4. 补 CLI regression，冻结 coverage / suite manifest 合同
5. 回写 README / docs index / standalone plan

### 3.2 明确不做

- 不新增 execution / accounting 语义
- 不扩 V1 bridge 的 broker lifecycle 真正支持
- 不重开 `Phase 4`
- 不把 shadow suite manifest 做成通用报表系统
- 不把 fixed shadow case 演变成广义输入 DSL

---

## 4. 目标合同

### 4.1 case coverage 合同

每个 `case_manifest.json` 至少新增：

- `coverage.legacy_surface`
- `coverage.portfolio_shape`
- `coverage.trade_pattern`
- `coverage.orderbook_shape`
- `coverage.cash_shape`

### 4.2 suite summary 合同

root-level `shadow_suite_manifest.json` 至少新增：

- `selected_case_ids`
- `summary.case_count`
- `summary.comparison_type_counts`
- `summary.unexpected_diff_total`
- `summary.unexpected_diff_case_count`
- `summary.coverage_counts`
- `summary.unsupported_section_counts`
- `cases[*].artifacts`
- `cases[*].coverage`

---

## 5. 涉及文件

预计涉及：

- `projects/engine_v2/src/engine_v2/adapters/cli.py`
- `projects/engine_v2/tests/test_cli_shadow.py`
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/README.md`
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- `docs/README.md`

---

## 6. 分步计划

1. 先定义 fixed shadow 的最小 coverage shape
2. 给 `case_manifest.json` 落 coverage block
3. 给 CLI run 落 suite-level manifest
4. 补 regression 并跑验证
5. 回写文档，完成后提交保存

---

## 7. 实施进度

- [x] 已确认本轮继续沿 shadow supporting line 推进
- [x] 已落盘本实施文档
- [x] case coverage 合同已落地
- [x] suite summary 合同已落地
- [x] CLI regression 已冻结
- [x] 文档已回写
- [x] 验证通过

当前结论：

- fixed shadow case 现不再只是靠 case id / README 文字表达 coverage，而是会在 `case_manifest.json` 里显式落 coverage axes
- CLI run 现也不再只有逐 case artifact，而是会在 output root 落 `shadow_suite_manifest.json` 汇总 coverage / unsupported sections / unexpected diffs
- 当前仍不需要重开 `Phase 4`；这轮只是继续把 supporting shadow 线的解释边界和 coverage 边界做完整

---

## 8. 验证计划

至少执行：

```powershell
python -m pytest projects/engine_v2/tests/test_cli_shadow.py -q
python -m pytest projects/engine_v2/tests -q
python -m pytest tests/test_documentation_contracts.py -q
$env:PYTHONPATH=(Resolve-Path 'projects/engine_v2/src').Path
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_suite_manifest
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
python -m engine_v2.adapters.cli --case all --engine v2_shadow --output-dir projects/engine_v2/.tmp_shadow_suite_manifest
```

结果：

- `shadow_suite_manifest.json` 已稳定落盘
- `case_manifest.json` 已稳定落 `coverage` block
- suite summary 已稳定汇总 `comparison_type_counts` / `coverage_counts` / `unsupported_section_counts`
- 临时输出目录 `projects/engine_v2/.tmp_shadow_suite_manifest` 已清理

---

## 9. 风险与约束

1. 最大风险是把 coverage manifest 做成过度抽象的 schema
2. coverage 只应服务于 fixed shadow case catalog，不应膨胀成通用配置语言
3. suite manifest 只应该汇总当前 fixed shadow 的 contract，不应伪装成完整运营报表

---

## 10. 完成标准

- [x] `case_manifest.json` 已稳定落最小 coverage block
- [x] `shadow_suite_manifest.json` 已稳定落 root-level summary
- [x] regression 已覆盖 coverage / suite manifest 合同
- [x] 文档已更新到最终状态
- [x] 本轮已提交保存

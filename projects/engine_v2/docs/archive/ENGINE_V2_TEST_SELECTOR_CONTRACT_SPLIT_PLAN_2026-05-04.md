# Engine V2 test selector contract split plan

**文档状态**: completed
**创建日期**: 2026-05-04
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: debt-stop / no-behavior-change test structure cleanup

---

## 1. 背景

上一轮已把 full-suite `shadow_suite_manifest.json` 合同断言拆到
`tests/test_cli_shadow_manifest_contract.py`，`tests/test_cli_shadow.py` 从约 `8.5k`
行收敛到约 `7.1k` 行。

当前 `tests/test_cli_shadow.py` 底部仍集中承载 13 个 CLI selector group 回归，覆盖
`cash_runtime_contract`、`portfolio_runtime_contract`、`execution_runtime_contract`、
`control_runtime_contract`、`runtime_contract`、`replace_gate_contract`、`ledger_runtime_contract`
以及 exact-order selector family。这些测试本质上是 CLI selector / suite manifest contract，
与 case-level execution behavior 断言边界不同。

## 2. 目标

- 把 CLI selector group 回归从 `tests/test_cli_shadow.py` 拆到聚焦测试模块。
- 保持 selector case id 顺序、suite manifest summary 计数、gate assessment 语义不变。
- 继续降低 `tests/test_cli_shadow.py` 的混合职责，方便后续按 case family 拆分。

## 3. 本轮范围

- 新增 `tests/test_cli_shadow_selectors.py`。
- 从 `tests/test_cli_shadow.py` 迁移所有 `test_cli_selector_*` 测试。
- 更新当前文档入口与状态快照。

## 4. 非目标 / 不做项

- 不修改 `src/engine_v2/` adapter、runtime、execution 或 production descriptor 代码。
- 不改变 CLI selector 行为、case id、排序或 manifest schema。
- 不打开 production callable entrypoint。
- 不改变 `rollout_gate = not_ready`。
- 不拆其它 case-level shadow 行为测试。

## 5. 涉及文件

- `tests/test_cli_shadow.py`
- `tests/test_cli_shadow_selectors.py`
- `README.md`
- `docs/README.md`
- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `docs/ENGINE_V2_TEST_SELECTOR_CONTRACT_SPLIT_PLAN_2026-05-04.md`

## 6. 分步计划

1. 新增本实施文档，锁定 no-behavior-change 范围。
2. 机械迁移 `test_cli_selector_*` 测试到新模块。
3. 保持测试名和断言内容不变，避免 pytest selector 语义漂移。
4. 更新 README / docs 当前入口和状态快照。
5. 运行 targeted selector 测试与全量 tests 验证。

## 7. 实施进度

- [x] 建立本轮实施文档。
- [x] 迁移 CLI selector contract 测试模块。
- [x] 更新当前文档入口。
- [x] 完成验证。

## 8. 验证记录

已执行：

```powershell
python -m py_compile tests/test_cli_shadow.py tests/test_cli_shadow_selectors.py
```

结果：通过。

```powershell
python -m pytest tests/test_cli_shadow_selectors.py -q
```

首次 3 分钟工具窗口超时；确认后以更长窗口重跑。结果：`13 passed`，仅有既有 `pytest_freezegun` deprecation warning。

```powershell
python -m pytest tests/test_cli_shadow.py::test_shadow_suite_manifest_surfaces_unexpected_bug_checks tests/test_cli_shadow_manifest_contract.py -q
```

结果：`2 passed`，仅有既有 `pytest_freezegun` deprecation warning。

待执行：
无。

补充验证：

```powershell
python -m pytest tests -q
```

结果：`403 passed`，仅有既有 `pytest_freezegun` deprecation warning。

## 9. 风险与遗留项

- 本轮只拆 selector group 回归，不降低 case-level execution behavior 测试数量。
- 后续可继续评估 cash / trade_function / GTC control case family 测试拆分。

## 10. 完成状态

已完成。

本轮只做测试承载面拆分：

- `tests/test_cli_shadow.py` 从约 `7.1k` 行降到约 `6.4k` 行。
- 新增 `tests/test_cli_shadow_selectors.py` 承接 CLI selector contract 断言。
- selector case id 顺序、suite manifest summary 计数与 gate assessment 语义不变。

下一步建议：继续评估 cash / trade-function / GTC control case family 测试拆分收益；仍不恢复 production entrypoint 或主项目消费面孵化。

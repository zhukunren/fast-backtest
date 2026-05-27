# Engine V2 test manifest contract split plan

**文档状态**: completed
**创建日期**: 2026-05-04
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: debt-stop / no-behavior-change test structure cleanup

---

## 1. 背景

当前 `tests/test_cli_shadow.py` 已超过 8k 行，其中 full-suite `shadow_suite_manifest.json`
合同断言单独占用约 1.3k 行，并与大量 case-level 行为断言混在同一个测试文件中。

这会带来两个问题：

- 后续修改 manifest / gate contract 时，很难快速定位 suite-level 断言边界。
- case-level 行为回归与 suite-level manifest contract 回归在同一文件中继续膨胀。

## 2. 目标

- 把 full-suite manifest contract 断言从 `tests/test_cli_shadow.py` 拆到聚焦测试模块。
- 保持测试断言内容、shadow manifest、gate assessment、case id 顺序与 production rollout gate 语义不变。
- 为后续继续拆分 case family / selector 测试留下明确边界。

## 3. 本轮范围

- 新增 `tests/test_cli_shadow_manifest_contract.py`。
- 从 `tests/test_cli_shadow.py` 迁移 `test_shadow_suite_manifest_summarizes_coverage_contract`。
- 更新当前文档入口，标记本轮清债主线。

## 4. 非目标 / 不做项

- 不修改 `src/engine_v2/` runtime、execution、adapter 或 production descriptor 行为。
- 不打开 production callable entrypoint。
- 不改变 `rollout_gate = not_ready`。
- 不改 case id、manifest schema、gate readiness item 内容或计数。
- 不拆其它 case-level 测试。

## 5. 涉及文件

- `tests/test_cli_shadow.py`
- `tests/test_cli_shadow_manifest_contract.py`
- `README.md`
- `docs/README.md`
- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `docs/ENGINE_V2_TEST_MANIFEST_CONTRACT_SPLIT_PLAN_2026-05-04.md`

## 6. 分步计划

1. 新增本实施文档，锁定 no-behavior-change 范围。
2. 机械迁移 full-suite manifest contract 测试到新模块。
3. 保持原测试名不变，避免 pytest selector 语义漂移。
4. 更新 docs 当前入口和状态快照，记录本轮清债。
5. 运行 targeted pytest 与全量 tests 验证。

## 7. 实施进度

- [x] 建立本轮实施文档。
- [x] 迁移 suite manifest contract 测试模块。
- [x] 更新当前文档入口。
- [x] 完成验证。

## 8. 验证记录

已执行：

```powershell
python -m pytest tests/test_cli_shadow_manifest_contract.py -q
```

结果：`1 passed`，仅有既有 `pytest_freezegun` deprecation warning。

```powershell
python -m pytest tests/test_cli_shadow.py::test_shadow_case_registry_is_stable tests/test_cli_shadow.py::test_cli_selector_supports_runtime_contract_group -q
```

结果：`2 passed`，仅有既有 `pytest_freezegun` deprecation warning。

待执行：
无。

补充验证：

```powershell
python -m pytest tests -q
```

首次前台执行因 10 分钟工具窗口超时，未返回失败详情；确认无遗留 pytest 进程后改为后台日志方式重新执行。

后台全量结果：`403 passed`，仅有既有 `pytest_freezegun` deprecation warning。

## 9. 风险与遗留项

- 本轮只降低 `tests/test_cli_shadow.py` 的 suite-level 断言负担，不解决 case-level 测试仍然过长的问题。
- 后续可继续按 case family 或 selector group 拆出 focused test modules。

## 10. 完成状态

已完成。

本轮只做测试承载面拆分：

- `tests/test_cli_shadow.py` 从约 `8.5k` 行降到约 `7.1k` 行。
- 新增 `tests/test_cli_shadow_manifest_contract.py` 承接 full-suite manifest contract 断言。
- manifest / gate assessment / rollout gate 语义不变。

下一步建议：继续评估 case family / selector group 测试拆分收益；仍不恢复 production entrypoint 或主项目消费面孵化。

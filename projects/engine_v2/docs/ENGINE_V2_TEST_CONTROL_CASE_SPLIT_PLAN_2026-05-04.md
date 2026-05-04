# Engine V2 test control case split plan

**文档状态**: completed
**创建日期**: 2026-05-04
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: debt-stop / no-behavior-change test structure cleanup

---

## 1. 背景

前两轮已把 full-suite manifest contract 与 CLI selector contract 分别拆到
`tests/test_cli_shadow_manifest_contract.py` 和 `tests/test_cli_shadow_selectors.py`，
`tests/test_cli_shadow.py` 从约 `8.5k` 行降到约 `6.4k` 行。

当前 `tests/test_cli_shadow.py` 中仍有一段连续的 GTC control-order case family，覆盖
resting priority、cancel / modify / replace ack、stale lineage、replace chain、post-cancel target
resolution 与 terminal rejection matrix。这些用例已经与 `execution/order_control.py` 和
`execution/terminal_rejections.py` 的职责边界高度相关，适合独立承载。

## 2. 目标

- 把连续 `test_gtc_*` control-order case-level 回归从 `tests/test_cli_shadow.py` 拆到聚焦测试模块。
- 保持 case id、manifest 断言、V1/V2 diff 断言与 gate 语义不变。
- 继续降低 `tests/test_cli_shadow.py` 的混合职责，为后续 cash / trade-function family 拆分留出边界。

## 3. 本轮范围

- 新增 `tests/test_cli_shadow_control_cases.py`。
- 从 `tests/test_cli_shadow.py` 迁移连续 `test_gtc_*` 测试块。
- 更新 README、docs 索引、当前状态快照和本轮计划文档。

## 4. 非目标 / 不做项

- 不修改 `src/engine_v2/` adapter、runtime、execution 或 production descriptor 代码。
- 不改变 GTC / control-order 执行语义、case id、manifest schema 或 gate readiness。
- 不迁移普通 limit-GTC resting runtime 用例；该类仍归 execution/orderbook family 后续评估。
- 不打开 production callable entrypoint。
- 不改变 `rollout_gate = not_ready`。

## 5. 涉及文件

- `tests/test_cli_shadow.py`
- `tests/test_cli_shadow_control_cases.py`
- `README.md`
- `docs/README.md`
- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `docs/ENGINE_V2_TEST_CONTROL_CASE_SPLIT_PLAN_2026-05-04.md`

## 6. 分步计划

1. 新增本实施文档，锁定 no-behavior-change 范围。
2. 机械迁移连续 `test_gtc_*` block 到新模块。
3. 保持测试名和断言内容不变，避免 pytest selector 语义漂移。
4. 更新 README / docs 当前入口和状态快照。
5. 运行 targeted control-case 测试与全量 tests 验证。

## 7. 实施进度

- [x] 建立本轮实施文档。
- [x] 迁移 GTC control case 测试模块。
- [x] 更新当前文档入口。
- [x] 完成验证。

## 8. 验证记录

已执行：

```powershell
python -m py_compile tests/test_cli_shadow.py tests/test_cli_shadow_control_cases.py
```

结果：通过。

```powershell
python -m pytest tests/test_cli_shadow_control_cases.py -q
```

结果：`34 passed`，仅有既有 `pytest_freezegun` deprecation warning。

```powershell
python -m pytest tests/test_cli_shadow.py::test_shared_bar_liquidity_queue_case_freezes_queue_partial_fill_parity tests/test_cli_shadow.py::test_sell_position_limit_case_freezes_partial_exit_parity -q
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

- 本轮只拆 GTC / control-order case family，不处理普通 execution / orderbook 或 trade-function case family。
- 后续可继续评估 cash / trade-function / orderbook family 测试拆分。

## 10. 完成状态

已完成。

本轮只做测试承载面拆分：

- `tests/test_cli_shadow.py` 从约 `6.4k` 行降到约 `4.6k` 行。
- 新增 `tests/test_cli_shadow_control_cases.py` 承接 GTC control-order case family 断言。
- case id、manifest 断言、V1/V2 diff 断言与 gate assessment 语义不变。

下一步建议：继续评估 cash / trade-function / orderbook case family 测试拆分收益；仍不恢复 production entrypoint 或主项目消费面孵化。

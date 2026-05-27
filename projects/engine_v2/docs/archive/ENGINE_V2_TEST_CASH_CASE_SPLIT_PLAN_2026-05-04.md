# Engine V2 test cash case split plan

**文档状态**: completed
**创建日期**: 2026-05-04
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: debt-stop / no-behavior-change test structure cleanup

---

## 1. 背景

前几轮已把 full-suite manifest contract、CLI selector contract 与 GTC control-order
case family 从 `tests/test_cli_shadow.py` 拆到聚焦测试模块。`tests/test_cli_shadow.py`
仍集中承载大量 same-day proceeds、pending proceeds、settlement lag 与 cash-chain
case-level 回归，和普通 orderbook / trade-function execution 回归混在一起。

这些 cash runtime 用例已经在 `execution/run_end_orchestration.py`、
`execution/fill_state_transitions.py` 与 `execution/cash_margin_closeout.py` 等模块中有
较清晰的代码边界，适合继续拆出独立测试承载面。

## 2. 目标

- 把 cash / proceeds / settlement-lag / funding-chain case-level 回归从
  `tests/test_cli_shadow.py` 拆到聚焦模块。
- 保持 case id、manifest 断言、V1/V2 diff 断言与 gate 语义不变。
- 继续降低 `tests/test_cli_shadow.py` 的混合职责，为后续 trade-function / orderbook
  family 拆分留出边界。

## 3. 本轮范围

- 新增 `tests/test_cli_shadow_cash_cases.py`。
- 迁移 cash runtime contract 参数化断言，以及同日卖出回款、pending proceeds、
  settlement lag、funding chain 与 cash-chain partial-fill 相关 case-level 测试。
- 更新 README、docs 索引、当前状态快照和本轮计划文档。

## 4. 非目标 / 不做项

- 不修改 `src/engine_v2/` adapter、runtime、execution 或 production descriptor 代码。
- 不改变 cash settlement、pending proceeds、ledger、broker report、case id、manifest schema
  或 gate readiness。
- 不迁移纯 orderbook / limit / FOK / volume-cap case family；该类后续单独评估。
- 不打开 production callable entrypoint。
- 不改变 `rollout_gate = not_ready`。

## 5. 涉及文件

- `tests/test_cli_shadow.py`
- `tests/test_cli_shadow_cash_cases.py`
- `README.md`
- `docs/README.md`
- `docs/ARCHIVE_INDEX.md`
- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `docs/ENGINE_V2_TEST_CASH_CASE_SPLIT_PLAN_2026-05-04.md`

## 6. 分步计划

1. 新增本实施文档，锁定 no-behavior-change 范围。
2. 机械迁移 cash case 测试到新模块，保持测试名和断言内容不变。
3. 更新 README / docs 当前入口和状态快照。
4. 运行 targeted cash-case 测试、剩余 CLI shadow 冒烟与全量 tests 验证。
5. 回写验证结果、风险与完成状态。

## 7. 实施进度

- [x] 建立本轮实施文档。
- [x] 迁移 cash case 测试模块。
- [x] 更新当前文档入口。
- [x] 完成验证。

## 8. 验证记录

已执行：

```powershell
python -m py_compile tests/test_cli_shadow.py tests/test_cli_shadow_cash_cases.py
```

结果：通过。

```powershell
python -m pytest tests/test_cli_shadow_cash_cases.py -q
```

结果：`45 passed`，仅有既有 `pytest_freezegun` deprecation warning。

```powershell
python -m pytest tests/test_cli_shadow.py -q
```

结果：`123 passed`，仅有既有 `pytest_freezegun` deprecation warning。

```powershell
python -m pytest tests -q
```

结果：`403 passed`，仅有既有 `pytest_freezegun` deprecation warning。

待执行：
无。

## 9. 风险与遗留项

- 本轮只拆 cash runtime case family，不处理普通 trade-function / orderbook execution case family。
- 若 pytest nodeid 被外部脚本硬编码，需要后续把调用方改到新模块；当前 V2 repo 内无该依赖。

## 10. 完成状态

已完成。

本轮只做测试承载面拆分：

- `tests/test_cli_shadow.py` 从约 `4.6k` 行降到约 `2.9k` 行。
- 新增 `tests/test_cli_shadow_cash_cases.py` 承接 cash / proceeds / settlement case family 断言。
- cash runtime contract、case-level manifest、V1/V2 diff 断言与 gate assessment 语义不变。

下一步建议：继续评估 trade-function / orderbook case family 测试拆分收益；仍不恢复 production entrypoint 或主项目消费面孵化。

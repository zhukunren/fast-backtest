# Engine V2 test orderbook case split plan

**文档状态**: completed
**创建日期**: 2026-05-05
**适用范围**: `projects/engine_v2/` 独立子项目
**本轮性质**: debt-stop / no-behavior-change test structure cleanup

---

## 1. 背景

前几轮已把 full-suite manifest contract、CLI selector contract、GTC control-order case family
与 cash / proceeds / settlement case family 从 `tests/test_cli_shadow.py` 拆到聚焦模块。
当前 `tests/test_cli_shadow.py` 仍承载大量 orderbook / liquidity / price-path / limit-marketability
case-level 回归，和 trade-function adapter bridge、diff helper 回归混在一起。

这些用例主要冻结 orderbook depth、bid/ask price reference、volume cap、zero volume、FOK 与
limit order marketability 行为，和 `execution/orderbook_liquidity.py`、`execution/terminal_rejections.py`
的职责边界高度相关，适合继续独立承载。

## 2. 目标

- 把 orderbook / liquidity / price-path / limit-marketability case-level 回归从
  `tests/test_cli_shadow.py` 拆到聚焦模块。
- 保持 case id、manifest 断言、V1/V2 diff 断言与 gate 语义不变。
- 继续降低 `tests/test_cli_shadow.py` 的混合职责，为后续 trade-function adapter family
  拆分留出边界。

## 3. 本轮范围

- 新增 `tests/test_cli_shadow_orderbook_cases.py`。
- 迁移 execution runtime contract 参数化断言、exact-order execution runtime contract 参数化断言，
  以及 ask-spread、bid/ask、depth VWAP、FOK、limit marketability、volume cap、zero volume、
  sell-side depth / liquidity 与 shared-bar liquidity queue 相关 case-level 测试。
- 更新 README、docs 索引、当前状态快照和本轮计划文档。

## 4. 非目标 / 不做项

- 不修改 `src/engine_v2/` adapter、runtime、execution 或 production descriptor 代码。
- 不改变 orderbook pricing、liquidity cap、limit/FOK rejection、case id、manifest schema 或 gate readiness。
- 不迁移 pure adapter benign trade-function bridge / shadow diff helper tests；该类后续单独评估。
- 不打开 production callable entrypoint。
- 不改变 `rollout_gate = not_ready`。

## 5. 涉及文件

- `tests/test_cli_shadow.py`
- `tests/test_cli_shadow_orderbook_cases.py`
- `README.md`
- `docs/README.md`
- `docs/ARCHIVE_INDEX.md`
- `docs/ENGINE_V2_CURRENT_STATUS_2026-04-25.md`
- `docs/ENGINE_V2_TEST_ORDERBOOK_CASE_SPLIT_PLAN_2026-05-05.md`

## 6. 分步计划

1. 新增本实施文档，锁定 no-behavior-change 范围。
2. 机械迁移 orderbook case 测试到新模块，保持测试名和断言内容不变。
3. 更新 README / docs 当前入口和状态快照。
4. 运行 targeted orderbook-case 测试、剩余 CLI shadow 冒烟与全量 tests 验证。
5. 回写验证结果、风险与完成状态。

## 7. 实施进度

- [x] 建立本轮实施文档。
- [x] 迁移 orderbook case 测试模块。
- [x] 更新当前文档入口。
- [x] 完成验证。

## 8. 验证记录

已执行：

```powershell
python -m py_compile tests/test_cli_shadow.py tests/test_cli_shadow_orderbook_cases.py
```

结果：通过。

```powershell
python -m pytest tests/test_cli_shadow_orderbook_cases.py -q
```

结果：`52 passed`，仅有既有 `pytest_freezegun` deprecation warning。

```powershell
python -m pytest tests/test_cli_shadow.py -q
```

结果：`71 passed`，仅有既有 `pytest_freezegun` deprecation warning。

```powershell
python -m pytest tests -q
```

结果：`403 passed`，仅有既有 `pytest_freezegun` deprecation warning。

待执行：
无。

## 9. 风险与遗留项

- 本轮只拆 orderbook / liquidity / limit-marketability case family，不处理 pure trade-function adapter bridge / shadow diff helper tests。
- 若 pytest nodeid 被外部脚本硬编码，需要后续把调用方改到新模块；当前 V2 repo 内无该依赖。

## 10. 完成状态

已完成。

本轮只做测试承载面拆分：

- `tests/test_cli_shadow.py` 从约 `2.9k` 行降到约 `1.0k` 行。
- 新增 `tests/test_cli_shadow_orderbook_cases.py` 承接 orderbook / liquidity / limit-marketability case family 断言。
- execution runtime contract、exact-order execution runtime contract、case-level manifest、V1/V2 diff 断言与 gate assessment 语义不变。

下一步建议：继续评估 pure trade-function adapter bridge / shadow diff helper 测试拆分收益；仍不恢复 production entrypoint 或主项目消费面孵化。

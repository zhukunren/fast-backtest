# 测试指南

Status: active
Last verified: 2026-11-10

测试要求由 [项目手册](handbook.md#11-验证)、[变更路由](CHANGE_RECIPES.md)和
[验证合同](validation/pydantic.md)共同维护。本页提供测试组织与定位入口。

## 测试组织

- `tests/` 按配置、行情、策略、账户、执行、研究、发布和架构等职责分组。`tests/test_offline_smoke.py` 同时保留为可直接运行的脚本。
- `tests/web/` 收集 Web 服务、任务生命周期、维护台、缓存和业务接口回归。
- `tests_support/`：共享合成输入、策略清单与跨测试辅助；具体 fixture 也可位于测试文件内。
- 根 `conftest.py`：测试运行环境隔离与公共 fixture。
- `web/frontend/`：前端单元测试、类型和构建，命令见其 [README](../web/frontend/README.md)。

`pytest.ini` 的 `testpaths` 为 `tests`。标记包含 unit、integration、e2e、slow 和 external_evidence；
标记不承诺固定耗时，也不由文件名后缀决定。普通 required 产品验证与外部证据的分工由 CI/门禁配置拥有。

## 默认本地流程

先运行 `python tools/verify_changed.py` 选择本次最小充分验证，再按计划执行。
规划与执行区别见 [验证指南](guides/VERIFICATION_GUIDE.md)。

文档合同和无需外部行情的执行链可分别运行：

```powershell
python -m pytest tests/architecture/test_documentation_contracts.py -q
python tests/test_offline_smoke.py
```

定位具体失败时使用测试文件或完整 node id：

```powershell
python -m pytest tests/data/test_update_panel_online.py -q
python -m pytest tests/web/test_server_panel_online.py::test_dry_run_needs_neither_credentials_nor_an_online_request -q
```

测试名称以当前源码为准；可用 `--collect-only -q` 查看，不根据历史测试数量裁剪覆盖。
`pytest.ini` 关闭 cacheprovider，因此不要依赖 `--lf` 保存上次失败清单。

## 当前专项入口

- 行情更新：`tests/data/test_update_panel_online.py`、`tests/data/test_panel_daily_cache.py`、
  `tests/data/test_panel_online_stream.py`、`tests/web/test_server_panel_online.py`。
- 数据和账户：`tests/data/test_panel_snapshot.py`、`tests/data/test_pit_universe_causality.py`、
  `tests/backtest/test_offline_accounting_invariants.py`、`tests/portfolio/test_quote_exhaustion.py`。
- 验证路由与登记：`tests/architecture/test_verify_changed.py`、`tests/architecture/test_module_inventory.py`。
- 作者能力：完整 `tools/llm_authoring_gate.py` 拥有其测试清单及 offline 步骤，单个 compile 或回测不能替代。
- 前端：在 `web/frontend` 运行 `npm run test:unit`；发布时同时完成该目录规定的类型、构建和 bundle 检查。

这些入口帮助定位；具体任务仍以规划器、所属合同和实际消费者确定范围。

## 测试数据与断言

需要文件格式或边界行为时，使用 `tmp_path` 写出真实的 CSV/Parquet fixture，保留键、类型、行序及 OHLCV 检查。
供应商、模型调用和数据库网络可用注入的本地响应隔离；不要用返回成功的空 mock 替代金融执行合同。

文件与标的列表稳定排序，shift/rolling 前按股票及交易日期排序。
时间因果、缺行情、停牌、涨跌停、T+1、费用、现金、持仓与期末估值应按触及的行为覆盖。
比较金融结果时使用对应合同的精确值或 canonical digest，不能用宽松浮点容差隐藏语义变化。

合成数据只证明覆盖的工程合同；真实全历史、PIT 资格、容量、配对性能和独立复现结论需要各自正式证据。

## Windows 测试环境

为当前 PowerShell 会话及子进程统一 UTF-8：

```powershell
$env:PYTHONUTF8 = "1"
python -m pytest tests/architecture/test_documentation_contracts.py -q
```

只给外层解释器加 `-X utf8` 不会自动把该命令行参数传给子解释器；进程环境变量会由子进程继承。
`WinError 1314` 在符号链接测试中表示当前进程缺少所需系统权限；管理员账户的普通进程也可能不具备该权限。保留失败，在具备权限的进程中复跑。
可以在经 Windows UAC 授权的管理员 PowerShell 中运行同一门禁，使符号链接特权仅用于该验收进程：

```powershell
# 先进入本项目根目录，再执行以下命令。
$env:PYTHONUTF8 = '1'
& .venv/Scripts/python.exe -B -X utf8 tools/llm_authoring_gate.py --json-out output/tools/authoring_gate_elevated.json
```

先复测原失败用例，再执行完整门禁；保留普通进程的失败记录和管理员进程的完整结果。
不要通过删除用例、改变断言或把失败改为通过消除该环境限制。
2026-11-17 的本地复验已在单独的 UAC 管理员 Python 进程中运行原九项符号链接用例及四个完整文件，分别为 9 项、54 项全部通过；探针确认创建的是实际文件和目录符号链接。详情及原始证据位置见[六引擎收尾记录](validation/ENGINE_COMPOSITION_CLOSEOUT_2026-11-17.md#windows-符号链接本地复验)。该方式不要求开启开发者模式或持久授予账户特权。
详细定位见 [故障排查](TROUBLESHOOTING.md#windows-测试环境)。

## 记录与交付

记录运行命令、退出码、报告位置以及失败/skip 原因。需要机器报告时使用
`--junitxml=output/tools/<task>/tests.xml`；时间、资源与源码身份按对应证据协议记录。
本地成功不能替代 required CI，quick 诊断也不能替代 canonical 性能比较。

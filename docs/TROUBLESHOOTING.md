# 故障排查指南

Status: active
Last verified: 2026-11-10

从首个失败步骤和原始输出定位；使用当前命令的 `--help` 核对参数。
项目入口见 [快速开始](QUICKSTART.md)，验证范围见 [验证指南](guides/VERIFICATION_GUIDE.md)。

## 导入与安装

`ModuleNotFoundError` 出现时，先确认使用项目 Python 环境、依赖已安装且工作目录是项目根目录。
常规回测入口为 `python main.py`，Web 为 `python -m web`。

```powershell
python -m pip install -r requirements.txt
python tests/test_offline_smoke.py
```

离线 smoke 通过说明合成执行链可运行；真实数据准备仍需单独检查。

## 配置

配置解析失败时检查错误中的 section/字段和 `config/config.local.ini` 等本机覆盖。
实际 section 与环境变量映射见 [配置参考](configuration/README.md)和 `config/sections_*.py`。
只使用当前 CLI 明确支持的参数；未知字段或已删除的选项应按错误修正，不依赖旧文档示例。

## 行情和 sidecar

运行数据入口检查：

```powershell
python tools/data_quality_audit.py --target local-source
```

确认 `[panel] path` 指向所需 Parquet，并同时提供股票主表和官方交易日历。
`LOCAL_DATA_DIR` / `SAMPLE_DATA_DIR` 会覆盖整个本地数据目录；`STOCK_BASIC_PATH`、`TRADE_CALENDAR_PATH`
分别覆盖单个 sidecar。运行时不从价格行推导官方日历，也不自动下载缺失的 sidecar。
需要重建时按 [数据接入说明](full/data_onboarding.md)准备，而非手工拼凑不同身份的数据包。

更新脚本的检查计划：

```powershell
python tools/update_panel_online.py --mode full --start-date 20240101 --end-date 20251231 --output data/panel_cache/stock_daily.parquet --dry-run
```

- token/权限错误：维护环境显式提供 `TUSHARE_TOKEN` 或 `TS_TOKEN`，按实际接口权限处理，不把错误当空表。
- 分页、重复键、日期或 OHLCV 错误：保留失败输出，按错误对应接口核对输入，不用丢行或填零掩盖。
- 旧成交量单位错误：该增量输入与当前采集单位不兼容，按重建约定处理，不能只修改 manifest 声明。
- 名称缺失或冲突：历史名称不以最新主表名称代填；缺失统计不代表历史资格已经完备。
- 发布中断：核对 CSV、Parquet 与 manifest 的一致性；单文件替换不代表整包事务已经回滚。

断点、重取、日期和低内存参数见 [工具说明](../tools/README.md#panel-重建与更新)。

## 性能与资源

先检查真实运行配置、阶段计时、实际 worker 及内存准入日志，不关闭资源保护来获得成功状态。
离线测量链可使用：

```powershell
python tools/profile_backtest.py --case offline_smoke
```

需要 quick 诊断时按规划器选择 perf/hotpath；其通过只表示测量链完成。
正式性能结论仍依赖共同输入身份、结果一致性及 canonical 配对报告。

## Windows 测试环境

子进程读取 UTF-8 文本却报 GBK 解码失败时，在当前 PowerShell 会话设置：

```powershell
$env:PYTHONUTF8 = "1"
python -m pytest tests/architecture/test_documentation_contracts.py -q
```

然后复跑实际失败的测试文件或 node id。环境变量覆盖后续子进程；外层 `-X utf8` 参数不会自行传给子解释器。

若 `Path.symlink_to()` 报 `WinError 1314`，当前账户缺少创建符号链接的系统权限。
在具备所需权限的环境复跑对应测试，记录本地失败；不要删除、跳过或改写断言来声称门禁通过。

## 验证失败与报告

规划器默认仅生成计划。执行时从首个失败 gate 定位，再用 `python -m pytest <当前测试文件> -q` 复现。
完整门禁、作者门禁、目标回测和正式证据各有范围，不能互相替代。
测试文件与结果记录见 [测试指南](TESTING.md)，交易和数据约束见 [验证合同](validation/pydantic.md)。

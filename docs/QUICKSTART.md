# 快速开始指南

Status: active
Last verified: 2026-11-10

在项目根目录执行以下命令。完整运行规则见 [项目手册](handbook.md)，当前目录入口见 [文档索引](README.md)。

## 1. 安装与离线检查

使用项目 Python 环境安装依赖：

```powershell
python -m pip install -r requirements.txt
python -m pip install --no-deps -e .
python tests/test_offline_smoke.py
```

离线 smoke 自带合成价格、股票资料与交易日历，不要求 TuShare token、MySQL 或真实行情。
它验证安装和执行链，不能证明真实数据或策略绩效合格。

## 2. 准备配置与本地行情

先阅读 [配置参考](configuration/README.md)，在 `config/config.local.ini` 保存本机覆盖。
日常回测从 `[panel] path` 指向的本地 Parquet 读取；同目录应有 `stock_basic.csv`、`trade_calendar.csv`。
维护者可从 [数据接入说明](full/data_onboarding.md)使用按日在线采集全量重建本地 Parquet panel。
按日在线重建的计划示例：

```powershell
python tools/update_panel_online.py --mode full --start-date 20240101 --end-date 20251231 --output data/panel_cache/stock_daily.parquet --dry-run
```

真实下载使用维护环境的 TuShare token；`--dry-run` 只输出计划。
完整模式、字段、日期与低内存参数见 [工具说明](../tools/README.md#panel-重建与更新)。

## 3. 运行已配置的回测

确认策略、区间与行情配置后运行：

```powershell
python main.py
```

运行模式、组合引擎和支持限制见 [项目手册](handbook.md) 与 [执行政策](architecture/CURRENT_ARCHITECTURE.md#execution-policies)。
指数与基准在没有本地 fixture 时可能通过 AkShare 联网；本地价格不代表全部请求都已离线。

## 4. 使用 Web

```powershell
python -m web
```

按启动日志显示的地址访问。部署、令牌、运行模式与维护台见 [Web 说明](../web/README.md)。

## 开发与验证

```powershell
python tools/verify_changed.py
```

该命令默认只规划。需要执行已选本地验证时加 `--execute`；人工目标回测与 required CI 仍按输出完成。
普通 generated 策略迭代使用本轮真实目标回测；模板、公共作者能力和作者资料修改须运行完整作者门禁。
详细条件见 [验证指南](guides/VERIFICATION_GUIDE.md)，具体作者命令统一见 [策略作者入口](../strategies/templates/README.md)。

## 常见入口

- [故障排查](TROUBLESHOOTING.md)：导入、配置、数据、编码与符号链接权限。
- [工具说明](../tools/README.md)：行情维护和诊断命令。
- [测试指南](TESTING.md)：真实测试文件、pytest 标记与证据边界。

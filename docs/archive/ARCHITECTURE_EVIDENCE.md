# 历史架构验收记录

这些记录对应各自日期的源码、数据窗口与设备。完整的原始说明可用以下命令取回。

```powershell
git show b13981d3:docs/architecture/CURRENT_ARCHITECTURE.md
```

## Web 缓存与发布

2026-07-16 已完成 14/14
真实策略全量重建与严格健康检查，耗时 `1085.47s`、generation 总大小 `25,261,630 bytes`、
进程树峰值 RSS `8,317,964,288 bytes`。READY generation 的显式回切只验证 cache reader/writer
原语，仍不能替代独立的旧 release rollback 验收。

2026-07-24 的 Web 产品 V1 clean release 已完成独立验收：最终候选
`82817a77f8b8a3ecf6b310732ca99efcfee9a28e` 在 clean worktree 下通过 full quality
gate、14/14 Web cache 重建、`legacy + slot_broker` 两个产品 engine 的真实数据 A/B，
以及旧 Web release rollback drill。该结论只覆盖 Web 策略库产品面；历史五引擎 formal
历史全引擎 release protocol 仍作为归档证据保留，不因本产品验收而改变。

2026-08-07 使用
本地 Parquet 的有效窗口 `2026-01-01..2026-07-22` 经真实
`web.library_runtime._run_single -> web.execution.execute_web_backtest` 链隔离复测，结果为
`21 completed / 0 failed / 0 config_failed`。

## 依赖与覆盖率基线

- 2026-10-04 的依赖升级采用 Numba 0.68.0 / llvmlite 0.50.0，支持当前 Python 3.12 的 NumPy 2.5.3；
  CI 保留 NumPy 2.4.6 以覆盖 Python 3.11。原生后端导入、专项 exact 与作者门禁均须按升级后环境重新验证。
  安装与支持范围见 `README.md`，锁定闭包与依赖漏洞审计仍使用既有 required gate。

`config/coverage-groups-v1.json` 当前审计 371 个 tracked 或未忽略 untracked 产品文件，其中 315 个唯一
  归入六组，56 个 generated、Web 快照或 Web 测试文件具名排除。2026-08-07 fresh
  statement/branch/combined 为 `27247/31876 (85.48%)`、`7666/10870 (70.52%)`、
  `34913/42746 (81.68%)`，活动 overall floor 为 `84.70 / 70.30 / 81.05`；策略组实测
  `83.98 / 65.30 / 79.34`，floor 提高到 `83.80 / 65.10 / 79.10`。PIT、目标权重、行为因果性、
  trade segment 和不完整 OHLCV 均有直接契约测试，不再靠排除获得覆盖率。

## Codex 隔离验收

正式 Web 配对验收使用完整 29-owner 冻结清单。每个 owner 独立绑定旧版/候选源码、原语义配置及有效窗口；
全量价格、股票池、日历和指数输入共享只读冻结快照。金融 exact 与逐场景耗时/内存非回退分别判断，
3 对原样保留，噪声场景可补至 7 对；原 G3 15 对门槛不变。资源不足保留待验并支持原协议续跑。

2026-10-12 的隔离改造首批已接入显式公开作者合同、仓库外 SDK 工作目录、最小进程环境、
模型/用户结果投影和独立用户身份。任务归属由用户 ID 校验，进程 lease owner 仍只负责执行所有权。
普通账号新建/重跑仍拒绝，本人的已完成合格任务可以保存；其他维护 API 继续要求管理权限。

真实 SDK/容器基础闭环已有证据；基础 hook、标准图和自定义图在四个信号引擎的 curve/assess 全金融产物 exact 已通过。

高级能力、Web27、正式性能及完整发布门禁仍待完成；冻结基线复现的 broker 分配缺陷已修复，175 项金融定向回归通过，原 golden 未改。
P6 原生基础闭环、无效/未达标修复、恢复/追问和取消已有真实证据；实验复用父 EOF 工作进程，输入队列等待 SDK 确认。
2026-11-14 当前源码真实模型 8 项、真实隔离专项 54 项及已保存产物回放已通过；完整本地门禁
随后按用户要求暂停，代码完成、专项通过与完整验收状态分别保留。

详见[隔离实施与待验收项](../architecture/CODEX_WEB_STRATEGY_ISOLATION_EXECUTION_PLAN_2026-10-12.md)。

## 冻结输入与旧版取回

逐股批量信号路径在切换至 panel-native 数组合同后退役。历史配对报告和冻结输入保存在当时的
`output/` 或外部 release 归档中。现行运行合同见[当前架构](../architecture/CURRENT_ARCHITECTURE.md)。

- 历史恢复边界：pre-panel-native 代码可从 Git commit `f56c006` 恢复；候选链为
  `6f45740 -> 6321d84 -> aba47ed`，保留于 `codex/v1-panel-native-formal-candidate-20260806`。
  这些 commit 均未跟踪 `data/panel_cache`，所以旧冻结 panel 不能从 Git 恢复；只能从外部归档取回，
  或显式建立新的冻结输入并重跑完整 evidence series。

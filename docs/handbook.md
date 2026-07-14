# 项目手册

## 1. 项目定位

本项目是性能优先的 A 股日线级回测系统。主项目只保留 V1 引擎，不再把研究脚本、生成式 Web 链路或 replacement 逻辑混入主执行链。

V2 位于 `projects/engine_v2/`，作为独立项目维护；主项目不依赖它的文件。

## 2. 目录

```text
main.py                  # CLI 入口
app/                     # 会话编排：配置校验、策略加载、执行、摘要、元数据
config/                  # dataclass 配置、INI/env 解析、显式覆盖
core/                    # 基础设施：日志、异常、schema、运行元数据、策略协议、缓存基础
core/caching/            # RuntimeCache / PriceDataCache / SharedPriceFrameCache / Parquet L2
runtime_lifecycle/       # 进程级 reset 边界
trading/                 # 市场规则与策略信号 guardrails
strategies/              # 策略运行时契约、loader、校验、templates
strategy_library/        # builtin / generated / custom / validated 具体策略
data/                    # 本地 CSV、MySQL、交易日历、股票池、panel 读取
backtest/                # V1 回测域：单票、批量、TopN、组合、broker、净值、评估
backtest/metrics/        # 交易、权益曲线和指标计算
backtest/reporting/      # 诊断、benchmark、market state、artifact 写盘
web/                     # 策略库浏览、回测、对比
tools/                   # smoke、性能、数据、策略校验和运维脚本
tools/strategy_authoring/ # 本地策略 authoring 安全校验 helper
tests/                   # 回归与 smoke
projects/engine_v2/      # 独立 V2 项目，不侵入主项目
```

## 3. 主调用链

```text
main.py
-> app.run_application()
-> app.backtest_session_service.run_backtest_session()
-> app.runtime_bootstrap_service.RuntimeBootstrapService
-> strategies.load_strategy()
-> strategy_library.<family>.<module>.Strategy
-> backtest.portfolio_runner.run_portfolio_backtest_result()
-> PortfolioBacktestRunner.run()
```

`run_mode` 支持：

- `curve`：批量信号 -> TopN -> 组合净值。
- `assess`：批量信号 -> 交易段评估。
- `single`：单票净值和可选图表。

结果统一返回 `backtest.results.PortfolioRunResult`。运行产物通过 `PortfolioRunResult.artifacts` 和 `PortfolioArtifacts.*_or_none()` 读取，不从运行时缓存回读。

## 4. 策略契约

策略模块必须导出：

```python
from strategies.base import BaseStrategy

class Strategy(BaseStrategy):
    STRATEGY_META = {
        "top_n": 10,
        "sort_spec": ["-score"],
    }

    def trade_function(self, df):
        ...
        return df
```

要求：

- `trade_function(df)` 输出 `buy_signal_raw` / `sell_signal_raw` 或可由模板生成的等价列。
- rolling / shift 前必须按 `trade_date` 排序。
- `sort_spec` 所需列必须存在且可排序。
- 交易状态机在引擎内执行，策略只发原始信号。

模板入口：`strategies/templates/template.py`，模板说明和 AI 自检清单见 `strategies/templates/README.md`。具体策略模块放在 `strategy_library/`，例如 `strategy_library.builtin.offline_smoke`。

## 5. 缓存和生命周期

- `RuntimeCache`：单 run、单进程价格帧与诊断容器，生命周期跟随 `BacktestContext`。
- `PriceDataCache`：单对象读取 facade，优先显式 frames / runtime cache，其次对象内缓存，再可选 Parquet L2 或数据源读取。
- `SharedPriceFrameCache`：跨进程共享内存缓存，owner 负责 `cleanup()` / `close()`，worker 只 attach/read slice。
- `runtime_lifecycle.reset`：只清理遗留进程级状态和测试隔离，不提供同进程多 run 并发安全。

并发运行应依赖独立 `BacktestContext` / `RuntimeCache` / 显式数据对象，而不是依赖 reset 回调。

## 6. 性能原则

- 热路径优先局部变量、显式参数、结构化结果对象，不为抽象牺牲日线批量速度。
- `FAST_PIPELINE=1` 默认内存模式。
- Pydantic 行级校验默认关闭，仅在审计和排查中开启。
- 本地 Parquet panel 用于减少 MySQL 维护和读取成本。
- 需要保留 `panel.source=off` 旧表路径时，可用 `SOURCE_OFF_PRELOAD=1` 先构建 `SharedPriceFrameCache`，再执行逐股策略和状态机；真实收益需用 `tools/profile_backtest.py --case mysql_real --panel-source off` 对比。

## 7. A 股交易语义

- `portfolio.engine=legacy` 与 `portfolio.engine=broker` 是两套独立、受支持的 V1 组合引擎。`legacy` 使用历史向量化/收益率口径，`broker` 使用现金、订单、成交和持仓账本口径。
- 两套引擎不是 parity 实现，成交、收益、回撤、交易数和资金利用率不要求一致。候选、基线或回归比较必须绑定相同 engine、相同 protocol hash、相同 resolved config 和相同 data identity。
- 默认验真协议中的 `broker_replay_full` 只是可选跨引擎观察，不是 legacy/broker 数值一致性 gate，也不替代同引擎比较。
- 默认 `run.signal_available_at=after_close`；收盘后生成或收盘后才可见的信号必须使用 `exec_buy_timing=next_open`。
- `exec_buy_timing=signal_close` 只适用于收盘前已经可见并可下单的信号，需显式设置 `signal_available_at=before_close`，否则配置校验会报错。
- `portfolio.force_close_mode=mark_to_market` 是默认窗口末处理：持仓按收盘价估值，不写出卖出成交。
- `portfolio.force_close_mode=tradable_only` 会在窗口末尝试普通卖出，并继续遵守停牌、无量、涨跌停和成交量约束。
- `portfolio.force_close_mode=force` 保留旧强平行为，会绕过窗口末可交易性检查，仅用于复现旧基线。
- T+1 顺延失败时不再回退为同日卖出；状态机会记录 `shift_fail`，持仓交由窗口末估值或后续扩展行情处理。

常用性能命令：

```powershell
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python tools/profile_backtest.py --case offline_smoke
python tools/benchmark_panel_fastpath.py --repeats 3 --stock-limit 500
```

`perf_smoke.py` 默认正式采样 3 次取中位数，并优先比较 `profile.backtest_elapsed_sec`，用于跟踪回测内核耗时；报告中仍保留端到端 `elapsed_sec` 和 setup 耗时，便于区分引擎回归与 Windows 文件系统/fixture 准备波动。

## 8. Web 策略库

启动：

```powershell
python -m web
```

Web 只负责策略库：

- 策略列表、详情、回测、对比。
- 读取 `web/strategy_library/<name>/config.ini` 和 `strategy.py`。
- 通过主项目 V1 session facade 执行回测。

Web 不再包含生成终端、替代引擎接口或研究脚本入口。

## 9. Codex 策略工厂

Codex 是仓库内唯一主动策略研究 agent：

- `python tools/codex_strategy.py backtest ...`：隔离执行单候选 discovery 回测。
- `python tools/codex_strategy.py validate ...`：隔离执行 diagnostic 或 sealed validation。
- `python tools/codex_campaign.py protocol-hash/init/status/freeze ...`：预注册 sealed protocol，登记候选预算、查询状态和冻结 shortlist。

`integrations/agent_runtime/`、`integrations/openclaw/` 和 MCP 入口只保留 deprecated compatibility，不能作为新工作流或决策权来源。完整操作顺序、一次 sealed holdout 与 Bonferroni 规则见 `docs/agent/CODEX_ONLY_WORKFLOW.md`。

## 10. 验证

最小 smoke：

```powershell
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

热路径变更追加：

```powershell
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

固定回归：

```powershell
python tools/run_curated_regression.py --group unit
python tools/run_curated_regression.py --group integration
python tools/run_curated_regression.py --group e2e
```

默认策略验真协议中的两个 half case 是可重复 diagnostic，不是 sealed OOS。真正 holdout 必须在 campaign shortlist 和候选源码冻结后，用未查看的 `sealed_holdout` protocol 执行一次；详见 `docs/validation/strategy_validation.md`。

# 急速回测

面向 A 股日线级策略的轻量回测系统。主项目只保留 V1 引擎，目标是稳定、快、容易维护。

## 当前边界

- 主入口：`python main.py`
- 主引擎：`backtest.portfolio_runner.run_portfolio_backtest_result()`
- 策略契约：`strategies/` 只保留运行时契约、加载、校验和模板；具体策略放在 `strategy_library/`
- 具体策略模块导出 `class Strategy(BaseStrategy)`，实现 `trade_function(df)`
- Web：只作为策略库浏览、回测、对比面板
- V2：仅保留在 `projects/engine_v2/`，作为独立项目孵化，不由主项目配置、CLI、Web 或策略 loader 调用
- 研究实验和生成式 Web 链路：不属于当前主系统

## 快速开始

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python tests/test_offline_smoke.py
python main.py
```

选择策略：

```powershell
$env:STRATEGY_MODULE="strategy_library.builtin.offline_smoke"
python main.py
```

常用配置在 `config/config.ini`。本地私有配置可放在 `config/config.local.ini`，不要提交秘钥。

## 公开包 Alpha

产品化开源重构已启动，当前公开包入口位于 `src/jshs/`，提供最小离线 API：

```powershell
python examples/quickstart.py
$env:PYTHONPATH="src"; python -m jshs.doctor
```

该入口目前是 `0.1.0a0` 骨架，用于冻结 `Strategy` / `Backtest` / `Broker` 的公开边界；主项目生产入口仍是 `python main.py`。

公开包治理文件已启动：`LICENSE`、`SECURITY.md`、`CONTRIBUTING.md`、`CHANGELOG.md`、`CODE_OF_CONDUCT.md`、`ROADMAP.md`，并通过 `tools/audit_open_source.py` 与 `tools/audit_public_hygiene.py` 检查发布表面和公开候选文件卫生。
公开用户文档入口见 `docs/public/README.md`。
发布前构建检查：

```powershell
python -m ruff check src/jshs examples tests/test_public_api.py tests/test_public_release_surface.py tests/test_documentation_contracts.py tools/audit_open_source.py tools/audit_public_hygiene.py tools/check_release_artifacts.py tools/export_public_repo.py tools/smoke_installed_wheel.py
python -m mypy src/jshs
python -m pytest tests/test_public_api.py tests/test_public_release_surface.py tests/test_documentation_contracts.py --cov=src/jshs --cov-report=term-missing --cov-fail-under=85 -q
python tools/audit_public_hygiene.py
python tools/export_public_repo.py --target output/public_repo_check --clean
python -m build --outdir dist_public
python tools/check_release_artifacts.py dist_public
python tools/smoke_installed_wheel.py
```

## A 股交易语义

- 默认组合引擎为 `portfolio.engine=broker`，比 `legacy` 更接近真实现金和成交账本口径。
- 默认 `run.signal_available_at=after_close` 且 `exec_buy_timing=next_open`，避免用收盘后才生成的信号按当日收盘价买入。
- 只有信号在收盘前已可见且可下单时，才应同时设置 `SIGNAL_AVAILABLE_AT=before_close` 与 `EXEC_BUY_TIMING=signal_close`。
- `portfolio.force_close_mode=mark_to_market` 表示窗口末仍持仓时只按收盘价估值，不生成强制卖出成交。
- 如需复现旧强平行为，可临时设 `PORTFOLIO_FORCE_CLOSE_MODE=force`；该模式会绕过窗口末可交易性检查，不建议用于严格 A 股回测。

## 性能路径

- `FAST_PIPELINE=1` 默认走内存结果链，减少落盘。
- 行情读取优先显式 `cfg` 和 run 级 `RuntimeCache`，避免隐式全局状态。
- 本地 Parquet panel 可通过 `tools/update_panel_cache.py` 刷新，用于真实大股票池回测提速。
- `SOURCE_OFF_PRELOAD=1` 可在 `panel.source=off` 时先把旧单股行情表读入共享缓存，适合对比旧路径批量回测速度。
- Pydantic 行级校验默认关闭，只在数据审计和排查时开启。

## 验证

每次代码或架构修改后至少运行：

```powershell
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

触及缓存、状态机、行情切片、panel、批量调度、净值或 Web 导出时追加：

```powershell
python tools/hotpath_smoke.py
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

固定回归入口：

```powershell
python tools/run_curated_regression.py --group unit
python tools/run_curated_regression.py --group integration
python tools/run_curated_regression.py --group e2e
```

## 文档

- `docs/ACTIVE_ENTRYPOINTS.md`：最短入口
- `docs/handbook.md`：运行、配置、目录和验证手册
- `docs/architecture/CURRENT_ARCHITECTURE.md`：当前真实架构
- `docs/architecture/PROJECT_9_SCORE_READINESS.md`：9 分目标边界
- `strategies/templates/README.md`：AI 策略模板、功能选择和自检清单
- `tools/README.md`：工具速查
- `web/README.md`：策略库 Web

# Validation 文档

本目录包含数据校验与数据契约相关文档。

- `pydantic.md`：Pydantic 模型与运行时校验说明
- `long_window.md`：真实数据长窗口 profile、预算和夜间验证说明
- `docs/architecture/V1_D4_D5_RELEASE_EVIDENCE_2026-07-17.md`：冻结 D4 数据身份、canonical/长窗口、TopN、五引擎性能和 rollback 报告 SHA
- `docs/architecture/V1_D4_SCOPE_EXCEPTION_LEDGER_2026-07-17.json`：未认证 Web cache/integration 范围和退出里程碑
- `performance_budget.example.json`：`tools/performance_budget.py` 的示例预算
- `strategy_validation.md`：统一策略验真入口、协议结构与报告输出说明
- `strategy_validation_protocol_template.json`：默认策略验真协议模板
- `docs/agent/CODEX_ONLY_WORKFLOW.md`：Codex campaign、冻结 shortlist、一次 sealed holdout 与 Bonferroni 主合同
- `tools/codex_strategy.py`：Codex 隔离 backtest / validate 主入口
- `tools/codex_campaign.py`：Codex campaign protocol-hash / init / status / freeze 主入口
- `tools/data_quality_audit.py --target panel-manifest`：审计 Parquet panel manifest、hash、覆盖范围和字段
- `tools/data_quality_audit.py --target point-in-time`：审计 `available_at <= trade_date` 的点时间约束
- `constraints-ci.txt`：固定 CI/发布验证所用的直接依赖版本；运行元数据同时记录关键库版本
- `tools/build_validation_protocol.py`：生成 rolling / walk-forward 诊断窗口；不会自动赋予 OOS 身份

默认协议中的 `diagnostic_first_half` / `diagnostic_second_half` 是可重复诊断窗口，不是 OOS。
协议生成器只划分窗口，不自动赋予 sealed 身份。真正 sealed holdout 必须先预注册候选预算、冻结
shortlist 与源码，再通过独立未查看协议运行一次；统计门槛使用
`familywise_alpha / max_candidates`。

`legacy` 和 `broker` 是独立、受支持的引擎，结果不要求一致。比较必须绑定相同 engine 和相同
protocol/config/data identity；`broker_replay_full` 只作可选跨引擎观察。

长窗口工具：`tools/run_long_window_validation.py`

长窗口验证入口：

```powershell
python tools/run_long_window_validation.py --case mysql_real --start-date 20240101 --end-date 20251231 --stock-limit 500
```

夜间固定窗口任务由 `.github/workflows/nightly-long-window.yml` 在具备本地
数据快照和私有配置的 self-hosted runner 上执行；运行要求见 `long_window.md`。
本次 V1 D4 external harness 与 generic nightly wrapper 的边界和冻结 SHA 同样记录在该文档中。

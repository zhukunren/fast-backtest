# Validation 文档

本目录包含数据校验与数据契约相关文档。

- `pydantic.md`：Pydantic 模型与运行时校验说明
- `long_window.md`：真实数据长窗口 profile、预算和夜间验证说明
- `performance_budget.example.json`：`tools/performance_budget.py` 的示例预算
- `strategy_validation.md`：统一策略验真入口、协议结构与报告输出说明
- `strategy_validation_protocol_template.json`：默认策略验真协议模板
- `tools/data_quality_audit.py --target panel-manifest`：审计 Parquet panel manifest、hash、覆盖范围和字段
- `tools/data_quality_audit.py --target point-in-time`：审计 `available_at <= trade_date` 的点时间约束
- `tools/build_validation_protocol.py`：生成 rolling OOS / walk-forward 策略验真协议

长窗口工具：`tools/run_long_window_validation.py`

长窗口验证入口：

```powershell
python tools/run_long_window_validation.py --case mysql_real --start-date 20240101 --end-date 20251231 --stock-limit 500
```

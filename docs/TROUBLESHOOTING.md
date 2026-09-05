# 故障排查指南

## 常见错误

### 导入错误

**错误：** `ModuleNotFoundError: No module named 'backtest'`

**原因：** Python 路径未设置或从错误目录运行

**解决方案：**
```powershell
# 从项目根目录执行
python -m backtest.cli ...
```

---

### 配置错误

**错误：** `ConfigError: Missing required section [runtime]`

**原因：** `config/config.ini` 不存在或不完整

**解决方案：** 检查 `config/config.ini` 存在且包含所有必需部分（见 `config/models.py`）

---

### 数据错误

**错误：** `PanelNotFoundError: No panel data for period YYYY-MM-DD`

**原因：** 请求时段的数据未生成

**解决方案：**
```powershell
python tools/build_panel_parquet.py --start YYYY-MM-DD --end YYYY-MM-DD
```

**错误：** `FileNotFoundError: stock_basic.csv not found`

**原因：** 缺少股票池基础数据

**解决方案：**
```powershell
# 从 TuShare 下载（需要 token）
python tools/download_stock_basic.py

# 或使用示例数据
cp examples/sample_data/stock_basic.csv data/
```

---

### 性能问题

**症状：** 回测耗时过长

**诊断：**
```powershell
python tools/profile_backtest.py --strategy <策略名>
```

**常见原因：**
- Panel 未缓存：运行 `python web/cache_generation.py`
- 标的过多：使用 `--universe-filter` 限制范围
- 调试模式开启：检查 `config.ini` 中 `debug=false`
- 未启用 Panel 纯计算 wave：检查 `config.ini` 中 `kernel_threads > 1`、Panel 行数达到 `parallel_partition_threshold`，并确认策略节点声明了适用的安全 backend/scope；普通 Python/Pandas hook 会保持顺序执行

---

### 验证失败

**错误：** `AssertionError` 在 `test_e2e_smoke_single_mode.py`

**诊断：** 运行特定测试并查看详细输出
```powershell
pytest tests/test_e2e_smoke_single_mode.py -v -s
```

**常见原因：**
- 数据过期：重新生成测试 fixtures
- 配置漂移：检查 `config/config.ini` 是否符合测试预期
- 导入边界违规：运行 `python tools/test_import_boundaries.py`

---

**错误：** `LLMAuthoringGateError: Strategy template validation failed`

**原因：** 策略代码违反 API 合同

**解决方案：** 查看 `strategies/API.md` 和 `strategies/templates/README.md` 了解要求

**常见违规：**
- 未返回正确的 `SignalBatch` 结构
- 直接修改框架列（如 `direction`, `buy_signal`）
- 时序操作前未排序（`sort_values(['stock_code', 'trade_date'])`）
- 引用未来数据（look-ahead bias）

---

### 回测结果异常

**症状：** 收益率异常高或异常低

**检查清单：**
1. 检查信号逻辑是否存在前视偏差
```powershell
python tools/check_lookahead_bias.py --strategy <策略名>
```

2. 检查交易成本设置
```python
# config.ini
[backtest]
transaction_cost = 0.0003  # 默认万三
```

3. 检查停牌/涨跌停处理
```powershell
# 查看诊断报告
cat output/backtests/<策略名>/diagnostic_projection.json
```

---

**症状：** 持仓为空或交易数为 0

**常见原因：**
- 信号条件过于严格，无标的满足
- `sort_spec` 列缺失，TopN 选择失败
- 可交易性过滤过严（停牌、涨跌停、成交量）

**诊断：**
```powershell
# 查看信号生成详情
python tools/inspect_signals.py --strategy <策略名> --date 2024-01-15
```

---

### Web 界面问题

**错误：** `Connection refused` 或无法访问

**检查：**
```powershell
# 确认服务是否运行
netstat -ano | findstr :8080

# 检查防火墙
# 检查 config.ini 中的 host/port 设置
```

**错误：** 策略列表为空

**原因：** Web catalog 未生成或路径配置错误

**解决方案：**
```powershell
python web/cache_generation.py --rebuild
```

---

### Git 相关

**错误：** `git status` 显示大量未跟踪文件

**原因：** 输出目录或缓存文件未在 `.gitignore` 中

**清理：**
```powershell
# 清理输出目录
python tools/output_gc.py --dry-run  # 先查看
python tools/output_gc.py            # 确认后执行

# 清理缓存
python tools/clear_cache.py
```

---

## 日志诊断

### 启用详细日志

```powershell
# 环境变量
$env:LOG_LEVEL="DEBUG"
python -m backtest.cli ...

# 或修改 config.ini
[runtime]
log_level = DEBUG
```

### 日志位置

- 回测日志：`output/backtests/<策略名>/backtest.log`
- Web 日志：`web/logs/web.log`
- 系统日志：`.tmp/jshs/logs/system.log`

---

## 性能分析工具

### CPU 性能分析

```powershell
python -m cProfile -o profile.stats tools/codex_strategy.py backtest ...
python tools/analyze_profile.py profile.stats
```

### 内存分析

```powershell
python -m memory_profiler tools/codex_strategy.py backtest ...
```

---

## 获取帮助

1. 查看本故障排查指南
2. 阅读 `docs/handbook.md` 了解系统行为
3. 检查 `docs/architecture/CURRENT_ARCHITECTURE.md` 了解模块职责
4. 搜索 `docs/guides/ERROR_REFERENCE.md`（即将创建）查找特定错误码
5. 在 issues 中搜索类似问题
6. 提交新 issue，附上完整错误跟踪和环境详情

---

## 快速诊断命令

```powershell
# 全面健康检查
python tools/health_check.py

# 验证数据完整性
python tools/validate_panel_data.py --date 2024-01-01

# 检查配置
python tools/validate_config.py

# 测试导入边界
python tools/test_import_boundaries.py

# 检查依赖版本
pip list | findstr -i "pandas numpy"
```

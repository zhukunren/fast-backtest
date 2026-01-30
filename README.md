# 全市场回测系统（重构版）

高效的股票回测系统，支持全市场批量回测、TopN 组合与净值输出。

---

## 文档入口

- 文档索引与规范：`docs/README.md`
- 合并版使用手册：`docs/handbook.md`
- Pydantic 校验文档：`docs/validation/pydantic.md`
- AI 工作流文档：`docs/ai/README.md`

---

## 快速开始

### 1) 使用数据库数据（默认）
```powershell
# 配置 config/config.ini 中的 MySQL
$env:STRATEGY_MODULE="strategies.builtin.sma_cross"
python main.py
```

### 2) 离线样例数据（无需 DB/Tushare）
```powershell
$env:LOCAL_DATA_DIR="data/sample"
$env:STRATEGY_MODULE="strategies.builtin.offline_smoke"
$env:FAST_PIPELINE="1"
$env:PORTFOLIO_ENGINE="legacy"
python tests/test_offline_smoke.py
```

---

## 常用命令

```
python main.py
python tests/test_basic.py
python tests/test_schema.py
python tools/ci_smoke.py
```

---

## 策略开发（摘要）

- `trade_function` 必须输出：`buy_signal_raw`/`sell_signal_raw`、`direction`、`trade_date`、`stock_code`
- `sort_spec` 必填，`top_n` 由 `portfolio_num_j * portfolio_num_i` 自动推导

完整策略开发规范见：`docs/handbook.md`

---

## 详细说明

更多配置、执行语义、引擎与输出细节请参考：
`docs/handbook.md`。

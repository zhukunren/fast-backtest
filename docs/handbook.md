# 项目使用手册（合并版）

本手册整合了原 `README.md` 与 `AGENTS.md` 中重复的“项目结构/运行流程/配置/验证”等内容，
作为**唯一的综合说明**。其余文档保持为索引或专用主题文档。

---

## 1. 项目定位

全市场批量回测系统（重构版），支持：
- 全市场/分板块股票池
- TopN 选股与滚动组合
- T+1 执行语义
- 风控、交易成本、成交约束（可选）
- 组合引擎（legacy/slot/broker）
- FAST_PIPELINE 内存模式
- AI 策略生成
- 离线样例数据回归

---

## 2. 快速开始

### 2.1 使用数据库数据（默认）
1. 配置 `config/config.ini` 中的 MySQL 信息  
2. 选择策略模块（`STRATEGY_MODULE` 或 `config.ini`）  
3. 运行：
```powershell
python main.py
```

### 2.2 离线样例数据回归
无需 DB / Tushare：
```powershell
$env:LOCAL_DATA_DIR="data/sample"
$env:STRATEGY_MODULE="strategies.builtin.offline_smoke"
$env:FAST_PIPELINE="1"
$env:PORTFOLIO_ENGINE="legacy"
python tests/test_offline_smoke.py
```

### 2.3 一键 Smoke
```powershell
python tools/ci_smoke.py
```

---

## 3. 项目结构

```
全市场回测_重构版/
├── main.py                  # 主入口
├── backtest/                # 回测核心
├── strategies/              # 策略层
├── data/                    # 数据层（含本地样例）
├── core/                    # 核心协议/常量/校验/元信息
├── config/                  # 配置加载与默认配置
├── tests/                   # 测试脚本
├── tools/                   # 工具脚本
├── output/                  # 回测输出（gitignore）
├── ai/                      # AI 策略工作流（文档位于 docs/ai）
└── docs/                    # 文档索引与归档
```

---

## 4. 数据流与执行流程

```
data/ -> strategy.trade_function -> backtest/engine
       -> signal_processor (TopN)
       -> trading_processor (rolling portfolio)
       -> net_value_processor (net value)
```

`main.py` 会完成：
1. 加载配置与策略
2. 批量回测（信号）
3. TopN 汇总
4. 滚动组合 & 净值

---

## 5. 交易执行语义（T+1）

- `trade_function` 仅输出 raw 信号（`buy_signal_raw`/`sell_signal_raw`）
- 状态机统一处理：
  - 买入：**T+1 开盘**成交
  - 卖出：默认 **信号日收盘**成交
  - 买入后次日卖出信号触发会顺延，避免 T+1 违规

---

## 6. 策略开发要求

策略输出必须包含：
- `trade_date`, `stock_code`
- `buy_signal_raw` / `sell_signal_raw`
- `direction`
- 排序列（`sort_spec` 对应）

`top_n` 由 `portfolio_num_j * portfolio_num_i` 自动推导，不再手动指定。

---

## 7. 配置与常用环境变量

### 7.1 配置优先级
环境变量 > `config/config.local.ini` > `config/config.ini`

### 7.2 常用变量（示例）
```
FAST_PIPELINE=1
CLEAR_OUTPUTS=1
STATE_MACHINE_JIT=1
EXEC_SELL_TIMING=signal_close
PYDANTIC_VALIDATE=1
LOCAL_DATA_DIR=data/sample
```

---

## 8. 数据源

### 8.1 MySQL（默认）
从 `config/config.ini` 读取 DB 连接信息。

### 8.2 Tushare
用于股票列表 / 交易日历。

### 8.3 本地样例数据
设置 `LOCAL_DATA_DIR` 使用 `data/sample/`。

---

## 9. 组合引擎

- `legacy`：最快，不处理资金/成本  
- `slot`：槽位级现金管理  
- `broker`：资金池 + 订单撮合  

配置项：`[portfolio] engine`

---

## 10. 交易成本与约束

交易成本配置在 `[transaction_cost]`。  
成交约束配置在 `[trade_constraints]`。  

注意：成交约束仅在 `slot` / `broker` 引擎生效。

---

## 11. FAST_PIPELINE 与输出

### 11.1 FAST_PIPELINE=1
- 中间数据保存在 `core/global_store` 内存中
- 大量 CSV 不会落盘，速度更快

### 11.2 FAST_PIPELINE=0
- 信号、交易、净值等写入 `output/`
- 便于回归对比与调试

### 11.3 输出目录
- `output/signal_data/`：单票信号
- `output/stock_data/`：行情切片
- `output/trade_data/`：交易明细
- `output/return_date/` & `output/return_date_with_returns/`
- `output/net_value_unique_date/`
- `output/run_meta/`：运行元数据
- `output/logs/`：日志

---

## 12. Pydantic 数据校验（可选）

默认关闭，启用后在关键边界做抽样校验：
```
PYDANTIC_VALIDATE=1
PYDANTIC_VALIDATE_SAMPLE=200  # <=0 为全量
```
详细说明见 `docs/validation/pydantic.md`。

---

## 13. 性能与确定性

- 任何 `os.listdir` 使用 `sorted(..., key=str.casefold)`  
- 任何 `shift` / rolling 之前必须先按 `trade_date` 排序  
- `STATE_MACHINE_JIT` 与 `NET_VALUE_JIT` 可显著加速  
- `build_trade_segments=1` 会明显拖慢回测

---

## 14. 测试与回归

### 14.1 基础脚本
```
python tests/test_basic.py
python tests/test_schema.py
python tests/test_state_machine.py
```

### 14.2 离线 smoke
```
python tests/test_offline_smoke.py
```

### 14.3 TopN 固定日期切片
```
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

---

## 15. AI 策略工作流

AI 文档已统一到 `docs/ai/`：
- `docs/ai/README.md`
- `docs/ai/AI_ARCHITECTURE.md`
- `docs/ai/WEB_GUIDE.md`
- `docs/ai/LOGGING_GUIDE.md`

---

## 16. 安全与配置注意事项

- 密钥不要提交 git，使用 `config.local.ini` 或环境变量  
- `CLEAR_ALL_TABLES=1` 会删除仓库内所有 CSV/XLSX（慎用）  
- 运行日志/元信息仍视为内部数据

---

## 17. 常见问题

- `plot_net_value=1` 需要安装 `plotly`  
- 无 DB 时可使用 `LOCAL_DATA_DIR`  
- TopN 为空会直接跳过组合回测  
- 风控配置在策略 `STRATEGY_META["risk_control"]`

---

## 18. 文档入口

文档索引与规范：`docs/README.md`

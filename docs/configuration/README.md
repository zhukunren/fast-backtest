# 配置参考

## 配置源（优先级顺序）

1. **环境变量**（最高优先级）
2. **`config/config.ini`**（运行时设置）
3. **代码默认值**（最低优先级）

---

## 环境变量

### 核心运行时

```powershell
# 在项目根目录执行
$env:BACKTEST_ROOT = (Get-Location).Path

# Panel 数据目录
$env:DATA_PATH = "D:\data\panels"

# 缓存存储位置
$env:CACHE_PATH = ".tmp\cache"

# 日志级别 (DEBUG, INFO, WARNING, ERROR)
$env:LOG_LEVEL = "INFO"

# 本地数据目录（覆盖整个本地数据目录）
$env:LOCAL_DATA_DIR = "D:\data\local"

# 示例数据目录
$env:SAMPLE_DATA_DIR = "examples\sample_data"

# 股票池路径（单独覆盖）
$env:STOCK_BASIC_PATH = "D:\data\stock_basic.csv"

# 交易日历路径（单独覆盖）
$env:TRADE_CALENDAR_PATH = "D:\data\trade_calendar.csv"
```

### 性能

```powershell
# 多策略 Supervisor 进程数（1=顺序，-1=全部核心）
$env:OUTER_WORKERS = "4"

# 单策略 Panel 纯计算 wave 线程预算（1=顺序，-1=全部核心）
$env:KERNEL_THREADS = "4"

# Panel 纯计算并行 wave 启用阈值（行数）
$env:PARALLEL_PARTITION_THRESHOLD = "100000"

# 回测输出锁超时（秒）
$env:BACKTEST_OUTPUT_LOCK_TIMEOUT_SEC = "300"
```

### Web

```powershell
# Web 服务器端口（默认：8080）
$env:WEB_PORT = "8080"

# Web 服务器主机（默认：localhost）
$env:WEB_HOST = "localhost"

# 启用 CORS (true/false)
$env:ENABLE_CORS = "false"

# 静态文件缓存 TTL（秒）
$env:STATIC_CACHE_TTL = "3600"
```

### 数据库

```powershell
# TuShare token（仅维护环境需要）
$env:TUSHARE_TOKEN = "your_token_here"
```

### 清理

```powershell
# 清理所有输出表（仅清理 config.paths.* 输出目录内的 CSV/XLSX）
$env:CLEAR_ALL_TABLES = "1"

# 允许缺少 next_bar（仅记录告警，不过滤）
$env:require_next_bar = "0"
```

---

## config.ini 部分

见 `config/models.py` 了解权威 schema。

### [runtime]

```ini
[runtime]
data_root = ./data
cache_enabled = true
log_level = INFO
```

**字段：**
- `data_root` - 数据根目录
- `cache_enabled` - 启用缓存（true/false）
- `log_level` - 日志级别（DEBUG/INFO/WARNING/ERROR）

---

### [backtest]

```ini
[backtest]
default_universe = all
default_period = 2020-01-01:2024-12-31
transaction_cost = 0.0003
initial_capital = 1000000
```

**字段：**
- `default_universe` - 默认股票池（all/hs300/zz500 等）
- `default_period` - 默认回测时段
- `transaction_cost` - 交易成本（默认万三：0.0003）
- `initial_capital` - 初始资金（默认 100 万）

---

### [performance]

```ini
[performance]
outer_workers = 1
kernel_threads = 1
parallel_partition_threshold = 100000
parallel_partition_max = 32
```

**字段：**
- `outer_workers` - 多策略 Supervisor 的实际策略进程数（-1 = CPU 核心数）
- `kernel_threads` - 单策略 Panel 纯计算 wave 的线程预算（-1 = CPU 核心数）
- `parallel_partition_threshold` - 达到该 Panel 行数后才允许受控 stock/date/row wave
- `parallel_partition_max` - 单策略最大并行工作单元/线程数；各 wave 仍受内存预算约束

---

### 动态目标仓位配置

`target_weight` 不使用 `[fixed_rebalance]` 的静态 `target_weights` 表。它由策略的
`STRATEGY_META["portfolio_construction"]` 在每个调仓日依据实际账户生成绝对权重。

```ini
[run]
run_mode = curve  # curve or assess
signal_available_at = after_close
exec_buy_timing = next_open
exec_sell_timing = next_open
exec_shift_t1 = 1
exec_allow_intraday = 0
exec_allow_after_hours_fixed_price_sell = 0

[portfolio]
engine = target_weight
force_close_mode = mark_to_market
position_size_method = equal

[portfolio_signal_allocation]
enable_group_diversify = 0

[trade_constraints]
enable_volume_limit = 0
```

策略 metadata 必须使用 `execution_mode="panel"` 与
`portfolio_construction.mode="target_weight"`；它只实现 `compute_features()` 和内置 allocation 或
`build_target_weights(context)`，不得声明 TopN/槽位元数据或 `compute_signals()`。它只接受
`run_mode=curve/assess`，且严格路径固定为收盘后决策、下一官方交易日开盘执行和 T+1。`assess` 从实际
fills 和窗口末实际持仓标记构建交易段摘要。`enable_volume_limit=1` 会被拒绝，因为日终成交量在开盘时不可知。
风险覆盖、`position_policy`、auxiliary/reference、择时/板块与 grouping 等组合仍不支持；checked-in Web
reference 仍只提供 `curve`。

完整 authoring contract 见 `strategies/API.md`；CLI 可执行参考为
`strategy_library/generated/target_weight_reference.py`，Web 参考由
`web/strategy_library/target_weight_reference/strategy.py` 独立拥有。

---

### [web]

```ini
[web]
port = 8080
host = localhost
enable_cache_generation = true
enable_cors = false
allowed_origins = http://localhost:5173
```

**字段：**
- `port` - Web 服务器端口
- `host` - Web 服务器主机（localhost 或 0.0.0.0）
- `enable_cache_generation` - 启用缓存生成
- `enable_cors` - 启用 CORS
- `allowed_origins` - 允许的 CORS origins（逗号分隔）

---

### [paths]

```ini
[paths]
panel_path = data/panels
output_path = output
cache_path = .tmp/cache
```

**字段：**
- `panel_path` - Panel 数据路径
- `output_path` - 输出目录
- `cache_path` - 缓存目录

---

### [execution]

```ini
[execution]
# 执行时点：收盘后信号、次日开盘买入（默认）
signal_time = close
execution_time = open

# 盘后固定价格卖出（科创板/创业板）
after_hours_sell_enabled = false
```

**字段：**
- `signal_time` - 信号生成时点（open/close）
- `execution_time` - 订单执行时点（open/close）
- `after_hours_sell_enabled` - 启用盘后固定价格卖出假设

**注意：** 执行时点默认是收盘后信号、次日开盘买入。科创板/创业板股票池可显式开启盘后固定价格卖出假设，具体约束和回测局限见 `docs/handbook.md`。

---

### [risk]

```ini
[risk]
# NAV 阈值：0 ≤ nv_clear ≤ nv_danger ≤ nv_warn
nv_clear = 0.0
nv_danger = 0.8
nv_warn = 0.9

# 回撤阈值：lock_dd ≤ danger_dd ≤ warn_dd ≤ 0
lock_dd = -0.20
danger_dd = -0.15
warn_dd = -0.10
```

**字段：**
- `nv_clear` - NAV 清仓阈值
- `nv_danger` - NAV 危险阈值
- `nv_warn` - NAV 警告阈值
- `lock_dd` - 回撤锁定阈值
- `danger_dd` - 回撤危险阈值
- `warn_dd` - 回撤警告阈值

**注意：** 这些是引擎级风控参数，比率是仓位乘数而非信号阈值。

---

## 配置加载

配置通过 `config/__init__.py` 加载：

1. 加载 `config/config.ini`
2. 按 `config/models.py` schemas 解析各部分
3. 环境变量覆盖（如存在）
4. 缓存在 `config/config_cache.py` 供运行时访问

---

## 验证配置

运行配置验证：
```powershell
pytest tests/test_config_sections.py
```

检查配置值：
```python
from config import get_config

config = get_config()
print(config.runtime.log_level)
print(config.backtest.transaction_cost)
```

---

## 示例

### 覆盖数据路径

```powershell
$env:DATA_PATH = "D:\data\alternative_panels"
python -m backtest.cli --strategy my_strategy
```

### 禁用多核用于调试

```powershell
$env:KERNEL_THREADS = "1"
python tools/profile_backtest.py --strategy my_strategy
```

### 自定义 Web 端口

```powershell
$env:WEB_PORT = "9000"
python -m web
# 访问 http://localhost:9000
```

### 使用示例数据

```powershell
$env:SAMPLE_DATA_DIR = "examples\sample_data"
$env:STOCK_BASIC_PATH = "examples\sample_data\stock_basic.csv"
$env:TRADE_CALENDAR_PATH = "examples\sample_data\trade_calendar.csv"
python -m backtest.cli --strategy test_strategy
```

---

## 配置文件位置

- **主配置：** `config/config.ini`
- **模型定义：** `config/models.py`
- **运行时缓存：** `config/config_cache.py`
- **变更影响：** `config/change-impact.json`
- **模块清单：** `config/module_inventory.json`

---

## 部署场景

### 本地开发

```ini
[runtime]
log_level = DEBUG

[performance]
outer_workers = 1
kernel_threads = 1
parallel_partition_threshold = 100000
parallel_partition_max = 32

[web]
host = localhost
port = 8080
```

### 生产环境

```ini
[runtime]
log_level = WARNING

[performance]
outer_workers = 8
kernel_threads = 1
parallel_partition_threshold = 100000
parallel_partition_max = 32

[web]
host = 0.0.0.0
port = 8080
enable_cors = true
allowed_origins = http://internal-dashboard.company.local
```

---

## 相关文档

- **环境变量完整列表：** `config/models.py`
- **运行时合同：** `docs/handbook.md`
- **Web 配置：** `web/README.md`
- **安全配置：** `web/SECURITY.md`（即将创建）

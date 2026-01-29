# 全市场回测系统 (重构版)

高效的股票回测系统，支持全市场批量回测。

## 项目结构

```
全市场回测_重构版/
├── config/                 # 配置层
│   ├── app_config.py      # 配置管理
│   └── config.ini         # 默认配置
├── core/                   # 核心层
│   ├── global_store.py    # 全局内存存储
│   └── strategy_spec.py   # 策略元信息
├── data/                   # 数据层
│   └── data_loader.py     # MySQL/Tushare数据读取
├── indicators/             # 指标层
│   └── indicator_utils.py # 技术指标函数
├── ai/                     # AI 策略工作流
│   └── output/             # AI 生成输出 (ai_runs 等)
├── strategies/             # 策略层
│   ├── base.py            # 策略基类
│   ├── strategy_loader.py # 策略动态加载
│   ├── strategy_utils.py  # 策略通用工具
│   ├── templates/         # 策略模板
│   ├── generated/         # 临时/AI策略（默认忽略）
│   └── builtin/           # 内置策略示例
├── backtest/               # 回测层
│   ├── engine.py          # 单股/批量回测入口
│   ├── signal_processor.py   # 信号处理
│   ├── trading_processor.py  # 交易处理
│   ├── net_value_processor.py # 净值处理
│   └── portfolio.py       # 组合回测编排
├── docs/                   # 文档/归档说明（系统总结、回测汇总等）
├── main.py                 # 主入口
├── tests/                  # 简单测试脚本
└── output/                 # 回测输出目录 (signals/trades/net_value + run_meta/logs)
```

## 快速开始

1. 配置数据库连接
   编辑 `config/config.ini`，设置MySQL连接信息。

2. 选择策略
   在 `config/config.ini` 的 `[strategy] module` 中指定策略模块路径，
   或设置环境变量 `STRATEGY_MODULE`。

   示例（PowerShell）:
   ```powershell
   $env:STRATEGY_MODULE="strategies.builtin.sma_cross"
   python main.py
   ```

3. 运行回测
   ```bash
   python main.py
   ```

## 策略开发

策略模块支持两种形式:
1. 定义 `Strategy` 类 (继承 `BaseStrategy`)
2. 直接提供 `STRATEGY_META` + `trade_function(df)`（系统会自动包装为策略类）
说明：`top_n` 不再显式配置，默认等于 `portfolio_num_j * portfolio_num_i`；`sort_spec` 必填，需在 trade_function 输出中提供对应排序列；策略必须输出 `buy_signal_raw/sell_signal_raw`（小写），状态机由回测引擎统一处理；系统会自动使用 `stock_code` 作为稳定排序的最后一层；风控通过 `STRATEGY_META["risk_control"]` 配置（`enable_nv` / `enable_dd` 独立开关）。

示例（类形式）:
```python
from strategies.base import BaseStrategy

class Strategy(BaseStrategy):
    STRATEGY_META = {
        "sort_spec": ["-score"],
        "portfolio_num_j": 4,
        "portfolio_num_i": 2,
    }

    def trade_function(self, df):
        df["buy_signal_raw"] = False
        df["sell_signal_raw"] = False
        df["direction"] = ""  # 可选：原始方向，用于调试
        df["score"] = 0.0
        return df
```

示例（函数形式）:
```python
STRATEGY_META = {
    "sort_spec": ["-score"],
    "portfolio_num_j": 4,
    "portfolio_num_i": 2,
    "risk_control": {
        "enable_nv": True,
        "enable_dd": False,
        "warn_dd": -0.05,
        "danger_dd": -0.08,
        "lock_dd": -0.12,
        "nv_ratio_normal": 1.0,
        "nv_ratio_warning": 0.8,
        "nv_ratio_danger": 0.5,
        "nv_ratio_clear": 0.3,
        "dd_ratio_normal": 1.0,
        "dd_ratio_warning": 0.8,
        "dd_ratio_danger": 0.5,
        "dd_ratio_lock": 0.3,
    },
}

def trade_function(df):
    df["buy_signal_raw"] = False
    df["sell_signal_raw"] = False
    df["direction"] = ""  # 可选：原始方向，用于调试
    df["score"] = 0.0
    return df
```

内置策略示例:
- `strategies.builtin.rsi30_rsi75d`
- `strategies.builtin.sma_cross`
- `strategies.builtin.breakout_20`
- `strategies.builtin.mean_reversion_rsi`
- `strategies.builtin.iter_121_trade_function_jf`
- `strategies.builtin.trade_template_top8_4x2` (完整模板：TopN=8, portfolio=4x2)

## 交易执行与 T+1 语义

- `trade_function` 仅输出原始信号（raw）；回测引擎先用状态机生成最终买卖信号。
- 买入信号在 **T+1 开盘** 成交；卖出信号在 **信号日收盘** 成交。
- 若买入后次日触发卖出信号，状态机会 **顺延到下一交易日收盘**，避免违反 T+1。
- 净值计算与回测指标均基于状态机处理后的 `direction`。

## AI 策略迭代（Qwen）

1. 配置 `config/config.ini` 的 `[ai]`：
   - `api_key` 或 `api_key_env`（默认 `QWEN_API_KEY`）
   - `model`（如 `qwen-plus`）
   - `max_iters`、`temperature`、`max_tokens` 可按需调整
2. 运行（自然语言 + 明确目标约束）：
   ```powershell
   python -m ai.strategy_workflow --request "生成趋势+动量策略，累计收益率>100%，最大回撤<10%"
   ```
3. 常用参数：
   - `--request-file` 从文件读取需求
   - `--start-time/--end-time` 限定回测区间
   - `--fast-pipeline` 开启内存模式加速
   - `--promote` 成功后复制到 `strategies/builtin/`
   - `--update-config` 成功后写入 `config.ini` 的 `strategy.module`
4. 输出目录：`ai/output/ai_runs/<时间戳_名称>/`（每轮迭代策略代码 + 指标 JSON）

## 配置说明

主要配置项 (`config/config.ini`):

- 配置优先级：环境变量 > `config.local.ini` > `config/config.ini`
- 可选使用 `config/config.local.ini` 覆盖本机参数（已在 .gitignore 忽略）
- `fast_pipeline`: 1=内存模式(快), 0=文件模式
- `compute_metrics`: 1=计算指标, 0=仅生成信号
- `offset_days`: 数据预热交易日数（指标/择时使用；输出仍裁剪到 start/end）
- `n_jobs`: 并行进程数 (auto=自动)
- `batch_size`: Joblib 批大小 (auto=自动)
- `state_machine_jit`: 1=启用状态机 JIT (需要 numba), 0=关闭
- `exec_buy_timing`: 买入执行口径（默认 `next_open`）
- `exec_sell_timing`: 卖出执行口径（默认 `signal_close`，可选 `next_open`）
- `exec_shift_t1`: 1=买入后次日卖出信号顺延，避免 T+1 违规
- `exec_allow_intraday`: 1=允许同日进出（仅在 `signal_close` 生效），0=禁用
- `check_trade_calendar`: 1=启用交易日历与行情缺失检查
- `trade_calendar_missing_warn_ratio`: 缺失占比阈值，超过则报警
- 风控参数已迁移至策略 `STRATEGY_META["risk_control"]`（净值/回撤独立开关）

## 性能优化

- FAST_PIPELINE模式: 全内存操作，避免CSV I/O
- Joblib并行: 多进程批量回测
- 状态机可选Numba加速: `performance.state_machine_jit=1` 或 `STATE_MACHINE_JIT=1`

## 常见变慢原因

- MySQL 逐股读取耗时：可缩短日期范围或减少股票池
- `build_trade_segments=1` 会对每个信号提取交易段落，明显增加耗时
- `check_trade_calendar=1` 会逐股对齐交易日历，适合排查问题时开启

## 运行元信息与日志

- 回测元信息：`output/run_meta/<run_id>.json`
- 回测日志：`output/logs/backtest_<run_id>.log`
- 风控摘要（策略 `STRATEGY_META["risk_control"]` 启用）：`output/net_value_unique_date/risk_control_summary.csv`（或 FAST_PIPELINE 内存）
- 风控事件（触发/持续/恢复）：`output/net_value_unique_date/risk_control_events.csv`（或 FAST_PIPELINE 内存）

## 测试

无统一测试框架，可运行基础检查脚本：
```powershell
python tests/test_basic.py
python tests/test_state_machine.py
python tests/test_schema.py
python tests/test_end_to_end_consistency.py
python tests/test_segment_order.py
python tests/test_risk_config.py
```

## 复现检查（固定日期切片）

用于验证重构后 TopN/组合输出是否稳定。

1. 清理输出并运行回测（建议关闭 FAST_PIPELINE，确保落盘）:
   ```powershell
   $env:FAST_PIPELINE="0"
   $env:CLEAR_OUTPUTS="1"
   python main.py
   ```
2. 查看 TopN 切片（示例日期 2025-05-16）:
   ```powershell
python tools/check_topn_slice.py --date 2025-05-16 --top 10
   ```
3. 与原项目相同日期的 TopN/return_date 输出对比，确认一致性。

## 数据偏差与完整性提醒

- 幸存者偏差：股票池使用 `tushare.stock_basic(list_status='L')` 和当前 ST/BJ 标记筛选，
  历史回测可能存在幸存者偏差。若需要严格历史成分，请接入历史成分/退市列表。
- 行情完整性：可通过 `check_trade_calendar=1` 启用交易日历对齐检查，超过缺失阈值会报警。

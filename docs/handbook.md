# 项目使用手册（合并版）

本手册整合 “使用/配置/流程/验证” 说明，作为**唯一综合入口**。架构图与索引请见 `docs/README.md`。

---

## 1. 项目定位
全市场批量回测系统，支持：
- 全市场/分板块股票池与 TopN 滚动组合
- A 股 T+1 执行语义，可配置卖出时点、同日进出、T+1 顺延
- 组合引擎：`legacy`（无资金成本）、`slot`（槽位现金管理）、`broker`（订单撮合、部分成交、批量约束）
- 交易成本 / 涨跌停 / 停牌 / 成交量约束（`slot`/`broker`）
- FAST_PIPELINE 内存模式与磁盘落盘双路线
- 策略元信息驱动的指数/板块择时与净值/回撤风控
- AI 生成策略（Qwen），离线样例数据可回归

---

## 2. 环境与依赖
- Python 3.9+（建议 3.10+）
- MySQL（行情库/指数库，可选）与 Tushare Token（交易日历）
- 本地覆盖配置：`config/config.local.ini`（已 gitignore）
- 可通过环境变量覆盖任意配置；示例见第 11 节

---

## 3. 快速开始
### 3.1 数据库模式（默认）
1) 配置 `config/config.ini` 或 `config/config.local.ini` 的 MySQL / Tushare  
2) 选择策略：`$env:STRATEGY_MODULE="strategies.builtin.sma_cross"`  
3) 运行：`python main.py`

### 3.2 离线样例（无 DB/Tushare）
```powershell
$env:LOCAL_DATA_DIR="data/sample"
$env:STRATEGY_MODULE="strategies.builtin.offline_smoke"
$env:FAST_PIPELINE="1"
$env:PORTFOLIO_ENGINE="legacy"
python tests/test_offline_smoke.py
```

### 3.3 一键冒烟 / CI
```powershell
python tools/ci_smoke.py
```

---

## 4. 项目结构
```
全市场回测_重构版/
├── main.py                  # 主入口
├── backtest/                # 回测核心流水线
├── strategies/              # 策略层（builtin/custom/templates/generated）
├── data/                    # 数据层（含 sample / 板块成分字典）
├── core/                    # 协议、校验、元信息、全局存储
├── config/                  # 配置与加载
├── tests/                   # 测试
├── tools/                   # 工具脚本
├── output/                  # 回测输出（gitignore）
├── ai/                      # AI 工作流（文档见 docs/ai）
└── docs/                    # 文档
```

---

## 5. 回测流程（数据流）
```
data_loader -> trade_function (策略)
            -> signal_precheck（涨跌停/停牌预检，候补截取）
            -> backtest/signal_processor.py (TopN 合并/交易日校验)
            -> backtest/trading_processor.py 或 broker_engine.py (滚动组合)
            -> backtest/net_value_processor.py (净值/收益合并)
            -> output/* 或 core/global_store (FAST_PIPELINE)
```
预检说明：
- `[run] precheck_tradable_topn=1` 默认开启，对买入信号检查“次日开盘涨停/停牌无量”，提前过滤；缺少 next_bar/行情默认视为不可成交，可用 `[trade_constraints] require_next_bar=0` 放行（仅告警）。
- `[run] topn_candidate_factor>1` 时按 `top_n * factor` 取候选，回落到最终 TopN，生成 `merged_signals.csv` 与候选 `merged_signals_candidates.csv`（FAST_PIPELINE 对应内存缓存）。
`main.py` 负责配置校验、策略加载、执行策略、记录 run_meta / 日志。

---

## 6. 执行语义（Execution Policy）
- 配置项（`[run]`）：  
  - `exec_buy_timing`：仅支持 `next_open`（买入信号 T+1 开盘成交）  
  - `exec_sell_timing`：`signal_close`（默认，信号日收盘）或 `next_open`  
  - `exec_shift_t1`：1=买入后次日出现卖出信号则顺延至再下一日，防止 T+1 违规  
  - `exec_allow_intraday`：1=允许同日进出（仅在 sell=signal_close 时合法）  
- 处理位置：统一由状态机 / execution_policy 控制，策略侧仅输出原始信号。

---

## 7. 策略开发要求
- `trade_function` 输出必含：`trade_date`、`stock_code`、`buy_signal_raw`、`sell_signal_raw`、`direction`（buy/sell/""），以及排序字段。
- `STRATEGY_META` 关键字段：  
  - `sort_spec`（必填）：支持 "-score" / ["-score"] / [("score", False)]，TopN 时自动带上 `stock_code` 作稳定排序  
  - `portfolio_num_j` × `portfolio_num_i`：滚动仓位 × 子仓位，系统自动 `top_n = j * i`  
  - 择时：`use_index_timing`，`use_board_timing`，`board_index_codes`（列表或逗号分隔），`require_board_member`  
  - 风控：`risk_control` → `enable_nv/enable_dd`，阈值 `warn_dd/danger_dd/lock_dd`（负值），对应仓位比例 `nv_ratio_* / dd_ratio_*`  
- 择时应用位置：`apply_timing_in_trade_function`（默认 1）为“策略内过滤”；置 0 时改在 TopN 阶段统一应用。  
- 板块成分：从 `data/ths_index_member_dict.json` 读取，`get_board_members()` / `get_all_board_codes()` 提供缓存。  
- 推荐在 `trade_function` 内：先 `normalize_columns` → `parse_trade_date` → 校验 → 计算信号 → `apply_timing_filter`。

### 7.1 多因子框架改造方向（规划，未落地）
目标：在现有 TopN 信号框架上，引入“多因子横截面排序”的标准化流程（仅规划，尚未实现）。

**方向 A：轻量多因子 TopN（低成本）**
- 因子由 `trade_function` 计算并合成 `score`，`sort_spec=["-score"]`。
- 不做横截面标准化/中性化，适合快速迭代与线上验证。
- 仅策略层改动，无需改动回测流水线。

**方向 B：标准横截面多因子（中性化）**
- 在 TopN 合并阶段（`backtest/signal_processor.py`）对同日候选集做横截面处理：rank/z-score/去极值。
- 可接入市值/行业数据做中性化（分组 z-score 或回归残差化）。
- 需要保证同日因子可比性，并处理缺失值/对齐策略。

**方向 C：全市场横截面多因子（研究级）**
- 新增“全量因子面板”输出（`backtest/engine.py` 增加 `*_factor.csv` 或内存存储）。
- 用全市场日度因子面板做横截面标准化/中性化，再生成 `score_cs` 用于 TopN。
- 数据量大、IO 成本高，但研究质量更高。

---

## 8. 股票池与数据源
- MySQL：股票/指数日线，连接信息位于 `[mysql]`，可通过 `*_env` 覆盖。
- Tushare：交易日历、指数信息，token 通过 `tushare.token` 或环境变量设置。
- 本地样例：`LOCAL_DATA_DIR=data/sample` 时所有行情/信号均走本地 CSV。
- 股票池过滤：`universe_prefixes=300,301,688`（创业板/科创板）；`exclude_bj`、`exclude_st` 开关。
- 预热窗口：`offset_days`（交易日数）自动向前扩展日期，适配均线等指标。
- 交易日校验：`check_trade_calendar=1` 时对照 Tushare 日历，缺失占比超过 `trade_calendar_missing_warn_ratio` 警告。

---

## 9. 组合引擎
- `legacy`：最快，忽略资金/成本/约束，用于快速验证信号。
- `slot`：槽位平均分配资金，支持交易成本与成交约束。
- `broker`：订单级撮合，支持部分成交（`allow_partial_fill`）、一手股数（`lot_size`），交易计划基于信号日→执行日映射。

配置：`[portfolio] engine`，`initial_capital`，`position_size_method`（equal/score_weighted），`max_positions`（0=自动 j×i），`max_single_position_pct`，`max_gross_exposure`，`cash_buffer_pct`，`allow_partial_fill`，`lot_size`。

### 9.1 信号预检与候补（TopN 前置过滤）
- 开关：`[run] precheck_tradable_topn=1`（默认开启）。对买入信号执行“次日开盘涨停/停牌无量”预检，板块化涨跌停幅：科/创 19.8%、北交所 29.8%、ST 4.9%（默认 10%）；`[trade_constraints] require_next_bar` 控制缺 next_bar 时是否直接过滤（默认 1=过滤）。  
- 候补：`[run] topn_candidate_factor>1` 时按 `top_n * factor` 取候选并写出 `merged_signals_candidates.csv`（FAST_PIPELINE 写入内存 `store.merged_signals_candidates_df`），再回落到最终 TopN `merged_signals.csv`。  
- 目的：减少 TopN 信号与撮合/净值结果的偏差，为状态机/成交约束失败时提供递补空间（引擎仍保留底层约束校验）。  
- legacy/slot 路线也在滚动分配阶段应用停牌/涨跌停约束，按候补顺序尝试递补；若全部候选不可成交，则该槽位留空等待下一交易日。broker 路线同样会读取候补信号，并按日内排序优先级决定下单顺序。  

---

## 10. 交易成本与成交约束
- 成本（`[transaction_cost]`，仅 slot/broker）：`enable`，`commission_rate`，`min_commission`，`stamp_duty_rate`，`slippage_bps`，`include_buy_commission`，`include_sell_commission`。
- 约束（`[trade_constraints]`，仅 slot/broker）：  
  - `enable_no_trade_day`（停牌/无量不可成交）  
  - `enable_limit`（涨跌停约束，默认开）  
  - 涨跌停幅：可不在配置中填写，系统自动推断——主板 ±10%，创业/科创 ±19.8%，北交所 ±29.8%，ST ±4.9%；如需强制覆盖，可设置环境变量 `TC_LIMIT_UP_PCT` / `TC_LIMIT_DOWN_PCT`  
  - `enable_volume_limit` + `max_participation_rate`

---

## 11. FAST_PIPELINE 与输出
- FAST_PIPELINE=1：  
  - 中间表写入 `core/global_store`；必要的 `stock_data` 会缓存到内存  
  - `trade_data/` 等 CSV 不落盘，适合大批量回测
- FAST_PIPELINE=0：  
  - 输出目录：`signal_data/`、`stock_data/`、`trade_data/`、`return_date/`、`return_date_with_returns/`、`net_value_unique_date/`  
  - `output/run_meta/<run_id>.json`：配置、策略 spec、执行状态与结果  
  - `output/logs/backtest_<run_id>.log`：运行日志  
- 控制台输出：以 `[TAG]` 开头的行不再逐条打印，统一输出汇总；详细内容写入日志（`[ERROR]`/`[FAIL]` 仍会直接输出）。  
- 净值合并文件：`output/net_value_unique_date/merged_net_value_with_sum.csv`
- `build_trade_segments=1` 会生成逐段交易切片（性能开销大）。

---

## 12. 配置优先级与环境变量
- 优先级：环境变量 > `config/config.local.ini` > `config/config.ini`
- 常用环境变量（均支持小写）：  
  - 路径/模式：`FAST_PIPELINE`，`CLEAR_OUTPUTS`，`CLEAR_ALL_TABLES`（仅清理输出目录内 CSV/XLSX），`RUN_QUIET`，`LOCAL_DATA_DIR`  
  - 执行：`STRATEGY_MODULE`，`PORTFOLIO_ENGINE`，`EXEC_SELL_TIMING`，`EXEC_SHIFT_T1`，`EXEC_ALLOW_INTRADAY`  
  - 性能：`STATE_MACHINE_JIT`，`NET_VALUE_JIT`，`N_JOBS`，`BATCH_SIZE`，`PROFILE_TIMING`  
  - 校验：`PYDANTIC_VALIDATE`，`PYDANTIC_VALIDATE_SAMPLE`  
  - 数据：`UNIVERSE_PREFIXES`，`OFFSET_DAYS`，`CHECK_TRADE_CALENDAR`  
  - AI：`QWEN_API_KEY` / `AI_MODEL` / `AI_MAX_ITERS` / `AI_OUTPUT_DIR`

---

## 13. 性能与确定性
- 任何 `os.listdir` 均使用 `sorted(..., key=str.casefold)`；任何 `shift` / rolling 前先按 `trade_date` 排序。
- `STATE_MACHINE_JIT` / `NET_VALUE_JIT` 可显著提速（依赖 numba）。
- `profile_timing=1` 打印阶段耗时；`compute_metrics=1` 输出单票回测统计。
- `quiet=1` 仅输出必要信息；带 `[TAG]` 的日志统一汇总到控制台，详情进日志。
- `n_jobs` / `batch_size` 控制并行；`build_trade_segments=1` 与 `compute_metrics=1` 会放慢。
- `apply_timing_in_trade_function=0` 可避免策略侧遗漏择时（推荐测试阶段关闭策略内过滤，统一后处理）。

---

## 14. 数据校验（Pydantic）
- 开关：`PYDANTIC_VALIDATE=1`（抽样行数 `PYDANTIC_VALIDATE_SAMPLE`，<=0 全量）。
- 触发点：`normalize_signal_frame`、`normalize_price_frame`、`build_trades_from_signals`、`backtest_results` 等关键边界。
- 模型与示例详见 `docs/validation/pydantic.md`。

---

## 15. 测试与回归
- 基础：`python tests/test_basic.py`，`python tests/test_schema.py`
- 执行语义：`python tests/test_state_machine.py`，`python tests/test_execution_semantics.py`
- 风控/约束：`python tests/test_risk_control.py`，`python tests/test_risk_config.py`，`python tests/test_segment_order.py`
- 一致性：`python tests/test_end_to_end_consistency.py`
- 离线 smoke：`python tests/test_offline_smoke.py`
- 冒烟集合：`python tools/ci_smoke.py`
- TopN 切片对比：`python tools/check_topn_slice.py --date 2025-05-16 --top 10`

---

## 16. 工具脚本
- `tools/check_topn_slice.py`：指定日期的 TopN 对比
- `tools/ci_smoke.py`：编译 + schema + offline smoke
- `tools/grid_search_manual.py`：参数网格搜索
- `tools/add_trade_date_indexes.py`：为输出添加交易日索引列

---

## 17. AI 策略工作流
- Qwen OpenAI 兼容接口，默认模型 `qwen3-max`（配置 `[ai]`）。
- 入口：`docs/ai/README.md`，`docs/ai/AI_ARCHITECTURE.md`，`docs/ai/WEB_GUIDE.md`，`docs/ai/LOGGING_GUIDE.md`。
- 生成的策略可选择自动提升到 `strategies/builtin/` 并直接用回测主链路。

---

## 18. 安全与注意事项
- 密钥/密码请放 `config.local.ini` 或环境变量，勿提交到 git。
- `CLEAR_ALL_TABLES=1` 仅清理 `config.paths.*` 输出目录内 CSV/XLSX。
- 回测日志与 run_meta 属于内部数据，注意脱敏。

---

## 19. 常见问题
- `plot_net_value=1` 需安装 `plotly`；无 GUI 时请关闭。
- TopN 为空将跳过组合回测（可能因择时/信号全部被过滤）。
- 卖出配置：`exec_allow_intraday=1` 仅在 `exec_sell_timing=signal_close` 时有效。
- 交易日缺口：开启 `check_trade_calendar` 以定位缺失行情。

---

## 20. 文档入口
- 索引与规范：`docs/README.md`

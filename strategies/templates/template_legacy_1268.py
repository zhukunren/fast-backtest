"""AI_STRATEGY_CONTRACT

本文件是给 AI 策略作者使用的 V1 日线 TopN 策略模板。即使不能阅读回测框架，
AI 也必须只根据本契约和下方 `<editable>` 区域生成策略。

SCOPE:
- 本模板只用于生成 V1 日线 TopN 股票策略。
- AI 不应通过本模板实现新的成交模型、资金曲线、组合状态机、手续费模型、撮合逻辑或数据库管线。
- 如果需求涉及这些能力，应修改回测框架而不是策略模板。

AI_EXECUTION_MAP:
1. 回测框架导入本模块，并读取 Strategy、STRATEGY_META、STRATEGY_SEMANTICS、
   STRATEGY_DESCRIPTION 与 STRATEGY_LIMITS。
2. 若 STRATEGY_META["use_market_features"] = True，框架常规路径会对每只股票单独调用
   build_market_features(single_stock_df)，再拼接全市场结果；用 market_rank_specs 声明的
   feature_col 按 trade_date 分别计算多组 rank/pct_rank/count 列，用 market_aggregate_specs
   声明的 source_col 按 trade_date 计算市场宽度/聚合列，并把源特征列、排名列、聚合列和
   market_feature_passthrough_cols 按 trade_date/stock_code 注入后续信号流程。
3. 框架对每只股票调用 trade_function(df)，AI 可自由计算任意指标、因子、模型分数或中间列；
   模板不限制计算方法，只要求最终生成 sort_spec 引用列、buy_cond、sell_cond，并交给 apply_guardrails()。
4. trade_function 末尾必须调用 apply_guardrails()，由它写入标准信号列。
5. 若 STRATEGY_META["use_index_timing"] = True，框架会调用 build_time_ok(stock_code)，
   并在信号处理阶段按 time_ok 过滤买入；AI 默认不需要在 trade_function() 手动使用 time_ok。
6. 若 STRATEGY_META["use_board_timing"] 或 require_board_member 为 True，框架会在信号处理阶段
   应用板块成分/板块择时；build_board_time_ok(board_code) 只负责返回板块日期开关。
7. 引擎随后处理 t+1 开盘成交、A 股交易规则、TopN 分配、风控、交易成本和净值。

AI_RUNTIME_BOUNDARIES:
- trade_function 只处理单只股票的日线序列，不知道当前组合持仓。
- buy_cond=True 只表示进入买入候选，不保证成交。
- sell_cond=True 只表示生成卖出意图，真实卖出仍受引擎规则处理。
- sort_spec 只影响同一天多个候选之间的优先级，不代表仓位权重。
- use_index_timing/use_board_timing 默认在框架信号处理阶段过滤买入，不应在 trade_function 重复过滤。
- build_market_features 输入通常仍是单只股票，不是完整市场截面。
- 横截面 rank 只能通过 market_rank_specs 让框架生成，不要在单票 df 内 groupby trade_date 排名。
- 市场宽度只能通过 market_aggregate_specs 让框架生成，不要在单票 df 内 groupby trade_date 聚合。
- use_market_features=False 时，trade_function 输入 df 不包含 market_rank_specs 或 market_aggregate_specs 注入列。
- 市场特征层输出建议使用 mf_ 前缀；最终 TopN 排序 score 只在 trade_function 中生成。

AI_AGENT_BACKTEST_BOUNDARY:
- AI 生成的候选策略默认只写入 strategy_library/generated/<name>.py。
- validated/ 与 builtin/ 是晋级和基线目录，不能为了追求指标由 AI 直接写入。
- 策略模块不读取 config.ini、config.local.ini、环境变量密码或 MySQL 密码；它只负责输出信号和排序列。
- AI 不要创建 config.ini.ini，也不要修改 config/config.ini 或 config/config.local.ini 来完成一次搜索回测。
- 目标窗口回测默认使用 tools/agent_strategy_backtest.py；该 runner 先做静态检查，再用主项目 V1 session 回测，并写出 output/agent_strategy_runs/ 下的结构化产物。
- agent runner 默认 panel.source=parquet，避免策略搜索依赖 MySQL 密码；不要通过 override 传 password/token/secret/api_key。
- main.py 是人工直接运行完整项目的入口；tools/multi_strategy_backtest.py 是批量工具，不是 AI 单候选迭代的默认入口。

AI_SIGNAL_FLOW（信号之后的旅程 - AI 不用实现，但应理解）:
本节说明 trade_function 返回信号后，框架如何处理成交、持仓和风控。

1. 信号生成（t 日收盘）:
   - trade_function(df) 返回 df，其中 buy_signal_raw=1 的行是买入候选
   - sell_signal_raw=1 的行是卖出意图

2. 择时过滤:
   - use_index_timing=True 时：time_ok=False 的日期不允许新买入（已有持仓不受影响）
   - use_board_timing=True 时：board_time_ok=False 的日期/板块组合不允许新买入

3. 板块成分过滤:
   - require_board_member=True 时：非 board_index_codes 成分股的买入候选被移除
   - require_board_member=False 时：不做成分校验，只做板块日级择时开关

4. TopN 选股:
   - 对每个交易日，按 sort_spec 排序所有买入候选（"-score" 表示 score 越大越优先）
   - 取前 STRATEGY_META["top_n"]（默认10）只进入待成交队列
   - 平局处理：sort_spec 末尾自动追加 stock_code 作为稳定排序键

5. 滚动仓位分配（portfolio_num_j/portfolio_num_i）:
   - 总资金分为 j 个滚动仓位（默认5），每 j 天轮动一次
   - 每个仓位再平均分为 i 个子仓位（默认2）
   - 示例：j=5, i=2 → 共 10 个子仓位，每天轮动其中 2 个，持有周期约 5 天
   - 目的：平滑买入时点，降低单日集中买入风险

6. T+1 成交（t+1 日开盘）:
   - 用 t+1 开盘价尝试成交 TopN 候选
   - 涨停、停牌、无量（volume=0）的股票自动跳过
   - 资金不足时按 sort_spec 优先级部分成交

7. 持仓管理:
   - 卖出信号在 t+1 开盘执行（同样受涨停/停牌限制）
   - A 股 T+1 规则：当日买入不能当日卖出
   - 交易成本：默认双边各 0.1%（可配置）

8. 风控触发（净值 nv / 回撤 dd）:
   - enable_nv=True 时：
     净值 < nv_warn(0.9) → 后续仓位 × nv_ratio_warning(0.8)
     净值 < nv_danger(0.8) → 后续仓位 × nv_ratio_danger(0.5)
     净值 < nv_clear(0.5) → 后续仓位 × nv_ratio_clear(0.3)
   - enable_dd=True 时：
     回撤 < warn_dd(-0.05) → 后续仓位 × dd_ratio_warning(0.8)
     回撤 < danger_dd(-0.08) → 后续仓位 × dd_ratio_danger(0.5)
     回撤 < lock_dd(-0.12) → 后续仓位 × dd_ratio_lock(0.3)
   - 净值风控和回撤风控可同时启用，取两者中更严格的仓位比例
   - 风控不会主动平仓已有持仓，只限制新开仓位规模

9. 净值计算:
   - 每日结算：持仓市值（收盘价）+ 剩余现金 - 交易成本
   - 净值曲线、回撤、夏普比率由框架自动计算

模块职责:
- 输入单只股票的日线 DataFrame，自由计算指标、因子、模型分数和中间列。
- 输出 sort_spec 引用的排序列、买入条件 buy_cond、卖出条件 sell_cond。
- 可选的 build_market_features() 是市场特征预计算层，只提供可注入 trade_function 的特征列；
  最终排序分数和买卖条件仍在 trade_function() 内统一表达。
- 输出标准化信号列；实际成交、持仓状态机、A 股 T+1、涨跌停/停牌/无量过滤、交易成本、
  TopN 分配、风控和净值计算均由回测引擎处理。
- 策略信号语义为 t 日收盘产生，回测引擎在 t+1 开盘尝试成交。
- 各函数只约束返回格式和生效语义，不限制 AI 选择的指标、因子、模型或组合方法。

AI 允许修改:
- STRATEGY_META。
- STRATEGY_SEMANTICS。
- STRATEGY_DESCRIPTION。
- STRATEGY_LIMITS。
- `<editable>` 标记之间的代码块。

AI 禁止修改:
- 导入区、预处理区、SIGNAL BLOCK、Strategy 导出、公共读取/校验/guardrails 调用。
- 不要直接调用 get_config()，不要手写 direction/buy_signal_raw/sell_signal_raw/sell_signal 列。
- 不要实现自己的交易状态机、持仓循环、资金曲线、手续费、涨跌停成交过滤。

AI_QUICK_DECISION_GUIDE:
- 改策略语义：修改 STRATEGY_SEMANTICS，说明策略类型、持有周期、市场和时间级别；它只帮助 AI/策略库理解，不驱动回测。
- 改策略解释：修改 STRATEGY_DESCRIPTION，说明入场、出场、排序、市场特征和风控口径；它只服务解释/比较，不驱动回测。
- 改复杂度预算：修改 STRATEGY_LIMITS，给静态检查器提供 warning 阈值；它默认不限制 AI 研究能力。
- 改入场/出场逻辑：自由修改 conditions，只要最终生成 bool 型 buy_cond/sell_cond。
- 改 TopN 排序：修改 topn_features 生成排序列，并同步 STRATEGY_META["sort_spec"]。
- 使用横截面/市场特征：设置 STRATEGY_META["use_market_features"]=True，配置 market_rank_specs 或 market_aggregate_specs，
  修改 build_market_features 返回所有 feature_col/source_col，再在 trade_function 中自由使用注入的 rank/市场宽度列。
- 改指数择时：修改 build_time_ok 与 STRATEGY_META["use_index_timing"]。
- 改板块择时或板块成分过滤：修改 build_board_time_ok、board_index_codes、use_board_timing、
  require_board_member。

AI_FEATURE_DECISION_RULES:
- 普通技术指标策略：use_market_features=False。
- 需要横截面排名、行业内排名、全市场分位数：use_market_features=True。
- 需要市场宽度、上涨家数占比、强势股占比、全市场收益中位数：use_market_features=True 并配置 market_aggregate_specs。
- 只需要单票均线/动量/波动：不要启用 market_rank_specs 或 market_aggregate_specs。
- 只想大盘环境不好时不买入：use_index_timing=True。
- 只想限制在指定板块成分股：require_board_member=True 且必须显式填写 board_index_codes。
- use_board_timing=True 且 require_board_member=False 时，board_index_codes 不能留空。
- use_market_features=True 时，market_rank_specs[].feature_col 建议使用 mf_*，避免与最终 score 混名。

AI_SWITCH_DECISION_TREE（开关配置决策树）:

Q1: 需要横截面排名（如动量排名前20%、波动率最低10%）？
├─ 是 → STRATEGY_META["use_market_features"] = True
│       + 配置 market_rank_specs:
│         [{"feature_col": "mf_mom", "rank_col": "mom_rank",
│           "pct_col": "mom_pct_rank", "count_col": "mom_rank_count", "ascending": False}]
│       + build_market_features() 生成 mf_mom（单票时序因子）
│       + 框架拼接全市场后，按日期对 mf_mom 计算 rank/pct_rank/count 并注入 trade_function
│       + trade_function() 使用注入的 mom_pct_rank 生成 score 或 buy_cond
│       + 注意：feature_col 使用 mf_* 前缀，最终 score 仍在 trade_function 中生成
└─ 否 → use_market_features = False（默认）
        + trade_function 内自由计算单票指标
        + 不会收到任何 *_rank/*_pct_rank/*_rank_count 注入列

Q1.5: 需要市场宽度（如上涨占比、强势股占比、全市场收益中位数）？
├─ 是 → STRATEGY_META["use_market_features"] = True
│       + 配置 market_aggregate_specs:
│         [{"source_col": "mf_is_up", "output_col": "market_pos_ratio", "agg": "mean"}]
│       + build_market_features() 生成 mf_is_up（单票 0/1 源列）
│       + 框架拼接全市场后，按日期计算 market_pos_ratio 并注入 trade_function
│       + trade_function() 使用 market_pos_ratio 过滤买入或调整 score
└─ 否 → 不配置 market_aggregate_specs

Q2: 需要大盘择时（指数趋势不好时不买入）？
├─ 是 → STRATEGY_META["use_index_timing"] = True
│       + 修改 build_time_ok() 的 <editable id="index_code"> 和 <editable id="timing_filter">
│       + 保持 apply_now=False（默认），让框架在信号处理阶段统一过滤
│       + 效果：time_ok=False 的日期不允许新买入（已有持仓不受影响）
└─ 否 → use_index_timing = False（默认）

Q3: 需要限制股票池到特定板块？
├─ 是 → 进一步选择：
│   ├─ 只要是板块成分股就行（不管板块指数涨跌）
│   │   → STRATEGY_META["require_board_member"] = True
│   │   → STRATEGY_META["board_index_codes"] = ["885720"]  # 必填，如人工智能板块
│   │   → STRATEGY_META["use_board_timing"] = False
│   │   → 效果：只有板块成分股的买入候选能通过，不看板块指数趋势
│   │
│   └─ 要同时满足"是成分股" + "板块指数趋势向上"
│       → STRATEGY_META["require_board_member"] = True
│       → STRATEGY_META["use_board_timing"] = True
│       → STRATEGY_META["board_index_codes"] = ["885720"]  # 必填
│       → 修改 build_board_time_ok() 的 <editable id="board_timing_filter">
│       → 效果：非成分股被过滤 + board_time_ok=False 的日期该板块成分股不能买入
│
└─ 否 → 只想做板块指数择时（不限制成分）？
    ├─ 是 → STRATEGY_META["use_board_timing"] = True
    │       → STRATEGY_META["require_board_member"] = False
    │       → STRATEGY_META["board_index_codes"] = ["885720"]  # 必填，不能留空
    │       → 修改 build_board_time_ok() 的 <editable id="board_timing_filter">
    │       → 效果：板块指数不好时，全市场都不允许买入（相当于板块级大盘择时）
    │
    └─ 否 → require_board_member = False, use_board_timing = False（默认）

Q4: 需要风控（净值回撤时自动减仓）？
├─ 净值风控（净值 < 阈值触发）
│   → STRATEGY_META["risk_control"]["enable_nv"] = True
│   → 调整 nv_warn/nv_danger/nv_clear 和对应 ratio
│   → 示例：净值 < 0.9 时，后续仓位 × 0.8
│
├─ 回撤风控（回撤 < 阈值触发，负值）
│   → STRATEGY_META["risk_control"]["enable_dd"] = True
│   → 调整 warn_dd/danger_dd/lock_dd 和对应 ratio
│   → 示例：回撤 < -0.05 时，后续仓位 × 0.8
│
└─ 两者可同时启用，取更严格的仓位比例
    → 风控不会主动平仓，只限制新开仓规模

输入字段:
- 必备: trade_date, stock_code, open, high, low, close, volume。
- 常用可选字段: stock_name, amount, net_mf_amount, net_amount, net_amount_rate, pre_close, pct_chg。
- amount 遵循项目 TuShare 千元口径；net_mf_amount/net_amount 为万元口径。

输入数据详细说明:
  trade_function(df) 接收的 df 是单只股票的日线数据，至少包含以下字段：

  必备字段（保证存在）:
  - trade_date: 交易日期（str/datetime），框架会统一转为 datetime64[ns] 并排序
  - stock_code: 股票代码（str），格式如 "000001.SZ", "600000.SH"
  - open: 开盘价（float）
  - high: 最高价（float）
  - low: 最低价（float）
  - close: 收盘价（float）
  - volume: 成交量（float），单位：股

  常见可选字段（可能存在，使用前建议检查）:
  - stock_name: 股票名称（str）
  - amount: 成交额（float），单位：千元（TuShare 口径，注意不是元）
  - pre_close: 前收盘价（float）
  - pct_chg: 涨跌幅（float），单位：%（如 5.02 表示涨 5.02%）
  - net_mf_amount: 主力净流入（float），单位：万元（不是千元）
  - net_amount: 大单净流入（float），单位：万元
  - net_amount_rate: 大单净流入占比（float），如 0.15 表示 15%

  市场特征注入字段（仅 use_market_features=True 时存在）:
  - market_rank_specs 声明的所有 feature_col（由 build_market_features 返回）
  - 框架生成的 rank_col, pct_col, count_col（每个 spec 一组）
  - market_aggregate_specs 声明的所有 source_col 和框架生成的 output_col（例如 market_pos_ratio）
  - market_feature_passthrough_cols 声明的额外特征列

  数据特征:
  - df 按 trade_date 升序排列（框架已在预处理区完成，AI 不要反向排序）
  - 通常包含该股票从回测开始日期到结束日期的所有交易日
  - 停牌日、未上市日可能缺失（某些股票的 df 可能很短）
  - 历史数据前复权（框架负责处理，AI 不用关心复权逻辑）

  使用建议:
  - 计算指标前检查字段是否存在: if 'amount' in df.columns
  - 可选字段可能存在 NaN，使用前建议 fillna 或 dropna
  - volume=0 的日期通常是停牌或异常，建议过滤
  - pct_chg 可能与 close/pre_close 计算结果有微小差异（数据源精度问题）

生成规则:
- rolling()/shift()/pct_change() 之前必须保证数据已按 trade_date 升序排列；本模板已在
  trade_function() 和 build_market_features() 预处理区完成排序，AI 不要反向排序。
- AI 可自由选择任何指标、因子、统计方法、横截面特征、时序特征、阈值、模型或组合逻辑。
- 示例代码仅为示例，不是推荐上限或强制范式；signal_strength/entry_gate 都可删除、替换或不用。
- score 可以直接由规则、因子、模型输出或横截面特征生成，不需要先生成 signal_strength。
- score 是最终 TopN 排序列，只要求数值可排序，尺度自由；buy_threshold/sell_threshold 默认只作用于 0~1 的 signal_strength。
- 函数只约束返回格式：sort_spec 引用的列必须在 trade_function 返回 df 中存在，且应为数值列；NaN 建议填 -1e9。
  这些列可以是最终 score，也可以是 trade_function 里组合出的其它排序列，或注入的 mom_rank/low_vol_rank 等排名列。
- buy_cond/sell_cond 必须是与 df.index 对齐的 bool Series，并在条件区末尾 fillna(False)。
- 严禁使用未来数据，例如 shift(-1)、未来窗口、把 t+1 价格用于 t 日信号。
- use_market_features=False 时，禁止引用 market_rank、market_pct_rank、market_rank_count 或其它未自行生成的 *_rank/*_pct_rank/*_rank_count 注入列。

SORT_SPEC 排序规则详细说明:
  sort_spec 决定同一天多个买入候选之间的优先级，用于 TopN 选股。

  支持三种写法:
  1) 逗号分隔字符串: "-score, volume"
     → score 降序（"-"前缀），volume 升序
  2) 列表: ["-score", "volume"]
     → 同上
  3) 二元组列表: [("score", False), ("volume", True)]
     → ("列名", ascending)，False=降序，True=升序

  排序逻辑:
  - 按 sort_spec 顺序依次排序（pandas sort_values 的 by 参数）
  - "-" 前缀表示降序（越大越优先），无前缀表示升序（越小越优先）
  - 框架自动在末尾追加 stock_code 作为稳定排序键（避免平局时顺序不稳定）
  - NaN 值会排到末尾（降序时）或开头（升序时），建议填充为极值：
      df['score'] = df['score'].fillna(-1e9)  # 降序时填极小值
      df['risk'] = df['risk'].fillna(1e9)     # 升序时填极大值

  TopN 选股流程:
  1) 对每个交易日，收集所有 buy_signal_raw=1 的买入候选
  2) 按 sort_spec 排序（同时考虑多个字段）
  3) 取前 STRATEGY_META.get("top_n", 10) 只进入待成交队列
  4) 若候选不足 TopN，全部入选

  常见用法示例:
  # 示例 1: 单一 score 降序
  STRATEGY_META["sort_spec"] = ["-score"]
  df['score'] = df['mom_20'] * 1.5 + df['vol_ratio'] * 0.5
  df['score'] = df['score'].fillna(-1e9)

  # 示例 2: 动量优先，动量相同时选流动性高的
  STRATEGY_META["sort_spec"] = ["-mom_20", "-volume"]
  df['mom_20'] = df['close'].pct_change(20).fillna(-1e9)

  # 示例 3: 使用市场排名（低 pct_rank 优先，即排名靠前优先）
  STRATEGY_META["sort_spec"] = ["mom_pct_rank"]  # 升序，0.0 最优先
  # 注意：pct_rank 已经是 0~1，0=最优，不需要 "-" 前缀

  # 示例 4: 组合排序
  STRATEGY_META["sort_spec"] = ["-signal_strength", "-volume", "volatility"]
  # 先按 signal_strength 降序，相同则按 volume 降序，再相同则按 volatility 升序

  注意事项:
  - sort_spec 引用的列必须在 trade_function 返回的 df 中存在
  - 列必须是数值型（int/float），不能是 str/bool
  - 不要把 buy_cond/sell_cond 放入 sort_spec（它们是 bool，不是排序依据）
  - 横截面排名列（*_pct_rank）通常不加 "-"（0=最优，升序）
  - 自定义 score 通常加 "-"（越大越好，降序）

常见指标计算最佳实践:
  # 均线（移动平均）
  df['ma20'] = df['close'].rolling(20, min_periods=20).mean()
  # min_periods=20 确保前 19 天是 NaN，避免样本不足时的误导信号

  # 动量（收益率）
  df['mom_20'] = df['close'].pct_change(20)  # 20 日收益率
  df['mom_60'] = df['close'].pct_change(60)  # 60 日收益率
  # 注意：pct_change(1) 是 (close[t] - close[t-1]) / close[t-1]，不是未来数据

  # 波动率（标准差）
  df['ret_1'] = df['close'].pct_change(1)
  df['vol_20'] = df['ret_1'].rolling(20, min_periods=20).std()
  # 先算收益率，再算滚动标准差

  # 量能比（成交量相对均值）
  df['vol_ma_20'] = df['volume'].rolling(20, min_periods=20).mean()
  df['vol_ratio'] = df['volume'] / df['vol_ma_20']
  df['vol_ratio'] = df['vol_ratio'].replace([np.inf, -np.inf], np.nan)
  # 替换无穷值为 NaN，避免除零错误

  # 资金流指标（需要 amount 字段）
  if 'amount' in df.columns:
      df['amount_ma_20'] = df['amount'].rolling(20, min_periods=20).mean()
      df['amount_ratio'] = df['amount'] / df['amount_ma_20']
      df['amount_ratio'] = df['amount_ratio'].replace([np.inf, -np.inf], np.nan)

  # 布林带
  df['ma20'] = df['close'].rolling(20, min_periods=20).mean()
  df['std20'] = df['close'].rolling(20, min_periods=20).std()
  df['upper'] = df['ma20'] + 2 * df['std20']
  df['lower'] = df['ma20'] - 2 * df['std20']
  df['bb_position'] = (df['close'] - df['lower']) / (df['upper'] - df['lower'])
  # bb_position: 0=下轨, 0.5=中轨, 1.0=上轨

  # RSI（相对强弱指标）
  delta = df['close'].diff(1)
  gain = delta.where(delta > 0, 0.0)
  loss = -delta.where(delta < 0, 0.0)
  avg_gain = gain.rolling(14, min_periods=14).mean()
  avg_loss = loss.rolling(14, min_periods=14).mean()
  rs = avg_gain / avg_loss.replace(0, np.nan)
  df['rsi_14'] = 100.0 - (100.0 / (1.0 + rs))

  # MACD
  ema_12 = df['close'].ewm(span=12, adjust=False).mean()
  ema_26 = df['close'].ewm(span=26, adjust=False).mean()
  df['macd'] = ema_12 - ema_26
  df['macd_signal'] = df['macd'].ewm(span=9, adjust=False).mean()
  df['macd_hist'] = df['macd'] - df['macd_signal']

  # 归一化技巧（把任意尺度映射到 0~1）
  raw_score = df['mom_20'] * 1.5 + df['vol_ratio'] * 0.5
  df['signal_strength'] = 0.5 + 0.5 * np.tanh(raw_score * 3.0)
  # tanh(x*3) 把 x ∈ [-∞, +∞] 压缩到 (-1, 1)，再平移缩放到 (0, 1)

  # 处理 NaN 和无穷值
  df['score'] = df['score'].replace([np.inf, -np.inf], np.nan).fillna(-1e9)
  # 先替换无穷值，再填充 NaN

验证命令:
- python tools/strategy_static_check.py strategy_library/generated/my_strategy.py
- python tools/strategy_backtest_smoke.py strategy_library.generated.my_strategy --no-web
- python tools/agent_strategy_backtest.py --module strategy_library.generated.my_strategy --start-time 20240101 --end-time 20260626 --panel-source parquet --n-jobs auto --min-return 4.0 --max-drawdown 0.35 --min-win-rate 0.55 --min-slots 2x2
- python tools/perf_smoke.py

策略开发完整流程（AI 参考）:
  1. 确定策略类型和目标
     - 动量策略？均值回归？低波动？多因子？
     - 需要横截面排名吗？需要大盘/板块择时吗？

  2. 配置 STRATEGY_META
     - 根据 AI_SWITCH_DECISION_TREE 选择开关
     - use_market_features / use_index_timing / require_board_member
     - 配置 market_rank_specs（如果需要横截面排名）
     - 配置 market_aggregate_specs（如果需要市场宽度/日级聚合）
     - 配置 portfolio_num_j / portfolio_num_i（默认 5/2 即可）
     - 配置 risk_control（可选）

  3. 修改 STRATEGY_SEMANTICS / STRATEGY_DESCRIPTION
     - 用自然语言描述策略逻辑（帮助后续理解和比较）

  4. 编写 build_market_features()（如果 use_market_features=True）
     - 只生成单票时序因子（mf_* 前缀）
     - 返回所有 market_rank_specs[].feature_col 和 market_aggregate_specs[].source_col
     - 不要做横截面 rank/agg，不要生成最终 score

  5. 编写 trade_function()
     - 在 <editable id="indicators"> 区生成交易层指标
     - 在 <editable id="topn_features"> 区生成 sort_spec 引用的排序列
     - 在 <editable id="conditions"> 区生成 buy_cond/sell_cond
     - 不要修改 apply_guardrails 调用

  6. 验证策略（必须）
     python tools/strategy_static_check.py <your_strategy.py>
     - 检查 sort_spec 列是否存在
     - 检查是否有未来数据
     - 检查复杂度是否超预算

  7. 运行目标窗口回测（AI 默认）
     python tools/agent_strategy_backtest.py --module strategy_library.generated.my_strategy --start-time 20240101 --end-time 20260626 --panel-source parquet --n-jobs auto --min-return 4.0 --max-drawdown 0.35 --min-win-rate 0.55 --min-slots 2x2
     - 查看 output/agent_strategy_runs/<run>/summary.json、metrics.json、objective.json
     - 检查 runtime/logs、runtime/run_meta、成交记录和持仓变化
     - 不要为了本轮回测创建 config.ini.ini 或修改 config/config.ini/config.local.ini
     - main.py 仅作为人工直接运行完整项目的入口

  8. 调优（可选）
     - 调整阈值（buy_threshold / sell_threshold）
     - 调整指标参数（均线周期、动量窗口）
     - 调整 TopN 数量
     - 启用风控

AI_SELF_CHECKLIST:
- STRATEGY_META["sort_spec"] 引用的列是否在 trade_function 返回 df 中存在？
- sort_spec 引用列是否为数值型，NaN 是否处理？
- buy_cond/sell_cond 是否与 df.index 对齐，并 fillna(False)？
- 是否出现 shift(-1)、负周期 pct_change、rolling(center=True) 或其它未来数据？
- rolling/shift/pct_change 前是否按 trade_date 升序？
- 是否手写 direction/buy_signal_raw/sell_signal_raw/sell_signal？
- use_market_features=True 时，build_market_features 是否返回所有 feature_col？
- build_market_features 是否避免生成最终 score，并改用 mf_* 作为 rank 源或透传特征？
- buy_threshold/sell_threshold 是否只作用于 0~1 归一化信号列，而不是任意尺度 score？
- use_board_timing 或 require_board_member=True 时，board_index_codes 是否符合预期？
- STRATEGY_DESCRIPTION 是否和实际条件、排序字段一致？

AI_COMMON_MISTAKES（常见错误与正确写法）:

错误 1: 在单票 df 内做横截面排名
❌ 错误写法:
    df['mom_rank'] = df.groupby('trade_date')['mom_20'].rank()  # 单票 df 只有一只股票，groupby 无意义

✓ 正确写法:
    # 1) STRATEGY_META["use_market_features"] = True
    # 2) STRATEGY_META["market_rank_specs"] = [
    #      {"feature_col": "mf_mom", "rank_col": "mom_rank",
    #       "pct_col": "mom_pct_rank", "count_col": "mom_rank_count", "ascending": False}]
    # 3) build_market_features() 生成 mf_mom
    # 4) 框架拼接全市场后按日期计算 rank 并注入 trade_function
    # 5) trade_function() 直接使用 df['mom_pct_rank']

错误 2: apply_now=False 时手动过滤 time_ok
❌ 错误写法:
    timing_ok = apply_timing_filter(..., apply_filter=False)
    buy_cond = entry_gate & (df['signal_strength'] >= 0.7) & timing_ok  # 多余，框架会再过滤一次

✓ 正确写法:
    # apply_now=False（默认）时，不要在 buy_cond 中使用 timing_ok
    buy_cond = entry_gate & (df['signal_strength'] >= 0.7)
    # 框架在信号处理阶段自动按 time_ok 过滤

说明: apply_now=True 仅用于特殊场景（需要在 trade_function 内立即看到过滤结果）

错误 3: 循环计算指标（性能差）
❌ 错误写法:
    df['score'] = 0.0
    for i in range(len(df)):
        df.loc[i, 'score'] = (
            df.loc[i, 'mom_20'] * 1.5 +
            df.loc[i, 'vol_ratio'] * 0.5
        )  # 1000 行数据可能耗时数秒

✓ 正确写法:
    df['score'] = df['mom_20'] * 1.5 + df['vol_ratio'] * 0.5  # 向量化，毫秒级完成

错误 4: 使用未来数据
❌ 错误写法:
    df['next_ret'] = df['close'].pct_change(-1)  # 负周期 = 未来收益
    buy_cond = df['next_ret'] > 0.02  # 用未来涨跌决定今天买入

✓ 正确写法:
    df['past_ret'] = df['close'].pct_change(1)  # 正周期 = 历史收益
    buy_cond = df['past_ret'] > 0.02  # 用历史数据生成信号

错误 5: sort_spec 列包含 NaN 未处理
❌ 错误写法:
    df['score'] = df['mom_20'] + df['vol_ratio']  # 某些行可能是 NaN
    # TopN 排序时 NaN 可能排到前面或被跳过

✓ 正确写法:
    df['score'] = (df['mom_20'] + df['vol_ratio']).fillna(-1e9)  # NaN 填极小值，排到末尾

错误 6: 手写标准信号列
❌ 错误写法:
    df['buy_signal_raw'] = 1 if buy_cond else 0  # 绕过 apply_guardrails
    df['direction'] = 'buy'

✓ 正确写法:
    buy_cond = entry_gate & (df['signal_strength'] >= 0.7)
    sell_cond = df['signal_strength'] <= 0.35
    df = apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])  # 统一写入

错误 7: rolling/shift 前未排序
❌ 错误写法:
    df['ma20'] = df['close'].rolling(20).mean()  # df 可能乱序
    df['ret'] = df['close'].pct_change(1)

✓ 正确写法:
    df = df.sort_values('trade_date', kind='mergesort')  # 模板已在预处理区排序
    df['ma20'] = df['close'].rolling(20).mean()
    df['ret'] = df['close'].pct_change(1)

说明: 本模板已在 trade_function 预处理区排序，AI 不要反向排序

错误 8: board_index_codes 配置错误
❌ 错误写法:
    STRATEGY_META = {
        "use_board_timing": True,
        "require_board_member": False,
        "board_index_codes": [],  # 空列表，会触发 ValueError
    }

✓ 正确写法:
    STRATEGY_META = {
        "use_board_timing": True,
        "require_board_member": False,
        "board_index_codes": ["885720"],  # 必须显式指定板块代码
    }

错误 9: 混淆 signal_strength 和 score 的尺度
❌ 错误写法:
    df['score'] = df['mom_20'] * 100  # score 范围 -50 ~ +80
    buy_threshold = 0.70  # 阈值用于 0~1 的 signal_strength，不适用于任意尺度的 score
    buy_cond = df['score'] >= buy_threshold  # 逻辑错误

✓ 正确写法（方案 1 - 归一化 signal_strength + 阈值）:
    df['signal_strength'] = 0.5 + 0.5 * np.tanh(df['mom_20'] * 3.0)  # 归一化到 0~1
    df['score'] = df['signal_strength']  # TopN 排序也用归一化值
    buy_threshold = 0.70
    buy_cond = df['signal_strength'] >= buy_threshold

✓ 正确写法（方案 2 - 任意尺度 score + 直接阈值）:
    df['score'] = df['mom_20'] * 100  # 任意尺度
    buy_cond = df['score'] >= 5.0  # 阈值匹配 score 的实际尺度
    sell_cond = df['score'] <= -3.0

说明: 默认示例使用方案 1；AI 可改用方案 2，但阈值要匹配 score 的实际范围
"""

from __future__ import annotations

from data.timing_readers import (
    create_board_member_cache,
    get_all_board_codes,
    get_board_members,
    read_board_index_for_timing,
    read_index_for_timing,
)

from strategies.factory import create_strategy_class

from functools import lru_cache
import numpy as np
import pandas as pd
from core.dataframe_utils import (
    normalize_columns,
    parse_trade_date,
    validate_no_duplicate_dates,
    validate_required_columns,
)
from core.market_timing import (
    apply_timing_filter,
    align_timing_signal,
    create_index_timing_cache,
)
from core.timing_flags import coerce_timing_flag_series
from strategies.templates.guardrails import apply_guardrails
from strategies.templates.timing_runtime import resolve_backtest_window

# ==========================================================
# 策略语义声明（允许 AI 策略作者修改）
# AI_HOOK: STRATEGY_SEMANTICS
# Called by: 策略库、AI 生成器和解释器读取；回测引擎不使用它决定交易。
# AI edits: 可描述策略类型、持有周期、市场、时间级别、主要因子、风险偏好。
# Effect: 只用于 AI 理解、策略分类、策略库展示和后续生成提示；真实交易语义以 trade_function 输出为准。
# 约束：
# - 本字典不驱动买卖、排序、择时、成交或风控。
# - strategy_type 建议使用 trend_following / mean_reversion / low_volatility / factor / breakout / moneyflow / hybrid 等。
# - holding_period 建议使用 intraday / short / medium / long。
# - market 建议使用 A_share；timeframe 建议使用 daily。
# ==========================================================
STRATEGY_SEMANTICS = {
    "strategy_type": "trend_following",
    "holding_period": "medium",
    "market": "A_share",
    "timeframe": "daily",
    "primary_signals": ["trend", "momentum", "volume", "volatility"],
    "risk_profile": "balanced",
}

# ==========================================================
# 策略解释声明（允许 AI 策略作者修改）
# AI_HOOK: STRATEGY_DESCRIPTION
# Called by: 策略库、解释器、策略比较器和 AI 进化器静态读取；回测引擎不使用它决定交易。
# AI edits: 用自然语言描述 entry/exit/ranking/market_features/risk/data_assumptions。
# Effect: 只用于解释、比较、审计和后续生成提示；真实交易语义以 trade_function 输出为准。
# 约束：
# - 本字典不驱动买卖、排序、择时、成交或风控。
# - 描述必须和当前策略代码保持一致；改条件/排序后应同步更新。
# - entry/exit/ranking 建议用一句话说明，不写营销文案。
# ==========================================================
STRATEGY_DESCRIPTION = {
    "entry": "当趋势、动量、量能和基础入场门控同时支持时生成买入候选。",
    "exit": "当示例信号强度跌破退出阈值时生成卖出候选。",
    "ranking": "默认按 score 降序参与 TopN 轮动；score 可直接由任意无未来数据的规则、因子或模型输出生成。",
    "market_features": "可选 Market Feature Layer 只提供可注入 trade_function 的特征和排名工具列，最终买卖仍由 trade_function 决定。",
    "risk": "A 股 T+1、涨跌停/停牌/无量过滤、交易成本、TopN 分配和风控由回测引擎处理。",
    "data_assumptions": "信号在 t 日收盘后形成，禁止使用未来数据或 t+1 价格参与 t 日信号。",
}

# ==========================================================
# 策略复杂度预算（允许 AI 策略作者修改）
# AI_HOOK: STRATEGY_LIMITS
# Called by: 静态检查器读取；回测引擎不使用它决定交易。
# AI edits: 可按策略需要调整 warning 阈值。
# Effect: 超预算只产生静态检查 warning，用于控制批量 AI 策略复杂度和维护成本。
# 约束：
# - 不用于限制策略研究能力；确有需要时可以提高阈值并在 STRATEGY_DESCRIPTION 中说明原因。
# - max_indicators 近似统计 df["列名"] 赋值数量；max_conditions 近似统计 buy_cond/sell_cond 条件复杂度。
# ==========================================================
STRATEGY_LIMITS = {
    "max_indicators": 30,
    "max_conditions": 10,
    "max_rolling_window": 250,
    "max_rolling_calls": 40,
}

# ==========================================================
# 策略元信息（允许 AI 策略作者修改）
# AI_HOOK: STRATEGY_META
# Called by: 框架导入策略模块后立即读取。
# AI edits: 可修改组合仓位、排序字段、择时/板块/风控开关。
# Effect: 决定 TopN 数量、排序字段、是否调用择时 hook、是否启用风控。
# 作用：
# - 滚动组合维度：paper_trading_data.py 会生成 df_1_1, df_1_2, df_2_1... 共 num_j * num_i 个仓位
# 约束：
# - sort_spec 必填；必须在 trade_function 返回的 df 中存在，且尽量为数值型（越大越优先用 '-' 降序）
# - 系统会自动使用 stock_code 作为稳定排序的最后一层（无需配置）
# - 若需要市场特征预计算层，设置 use_market_features=True，配置 market_rank_specs 或 market_aggregate_specs，并修改 build_market_features()
# - use_market_features=True 表示启用 Market Feature Layer，不代表最终必须直接按某个 rank 排序
# - build_market_features 必须返回每个 market_rank_specs[].feature_col 和 market_aggregate_specs[].source_col；可额外返回 market_feature_passthrough_cols 声明的列
# - market_rank_specs[].feature_col 建议使用 mf_* 前缀，不要使用最终排序列 score 作为 rank 源
# - 框架会基于每个 feature_col 分别生成 rank_col/pct_col/count_col 并注入 trade_function
# - 框架会基于每个 market_aggregate_specs[].source_col 按 trade_date 生成日级聚合列，可用于市场宽度/情绪过滤
# - sort_spec 可引用默认 score，也可引用注入的 mf_rank/mom_rank/low_vol_rank 等排名列；最终排序语义放在 trade_function
# - use_market_features=False 时，trade_function 不会收到任何 rank_col/pct_col/count_col 或市场宽度聚合注入列
# - sort_spec 支持三种写法：
#     1) "-a, b"（逗号分隔字符串）
#     2) ["-a", "b"]（列表）
#     3) [("a", False), ("b", True)]（二元组列表，False=降序）
# MARKET_RANK_SPECS_CHAIN:
#   1) build_market_features(df) 的 df 通常是单只股票日线，只能生成单票时序因子；
#      不要在这里做横截面 rank，因为此处没有完整市场截面。
#   2) market_rank_specs 声明每个横截面 rank 的源因子、输出列名和排序方向。
#      ascending=False 表示因子越大排名越靠前；ascending=True 表示因子越小排名越靠前。
#   3) 框架拼接所有股票后，按 trade_date 对每个 feature_col 分别生成 rank_col/pct_col/count_col。
#      每个 rank 独立过滤自身 NaN，因此不同因子的 count_col 可以不同。
#   4) trade_function(df) 会收到这些注入列；若策略需要横截面排名，
#      必须在 trade_function 中使用这些 rank/pct_rank/count 列生成 score/buy_cond/sell_cond。
#
# MARKET_AGGREGATE_SPECS_CHAIN:
#   1) build_market_features(df) 先在单票时序上生成 0/1、收益率、动量等源列，例如 mf_is_up。
#   2) market_aggregate_specs 声明 source_col、output_col 和 agg，框架拼接全市场后按 trade_date 聚合。
#   3) 每只股票在同一日期都会收到相同 output_col，可在 trade_function 中作为市场宽度/风险环境过滤。
#   4) source_col 建议使用 mf_*；output_col 建议使用 market_*，避免和单票特征或最终 score 混名。
#
# MARKET_RANK_SPECS 详细说明:
#   每个 spec 是一个字典，包含以下字段：
#   - feature_col: 源特征列名，由 build_market_features() 返回（建议 mf_* 前缀）
#   - rank_col: 框架生成的排名列名，1 = 最优，越大越差（整数）
#   - pct_col: 框架生成的百分位列名，0.0 = 最优，1.0 = 最差（浮点数 0~1）
#   - count_col: 框架生成的有效样本数列名（该日期非 NaN 的股票数量）
#   - ascending: 排序方向，False = 因子越大越好（降序排名），True = 因子越小越好（升序排名）
#
#   示例 1: 动量因子（越大越好）
#     {"feature_col": "mf_mom", "rank_col": "mom_rank",
#      "pct_col": "mom_pct_rank", "count_col": "mom_rank_count", "ascending": False}
#     → mf_mom 最大的股票 mom_rank=1, mom_pct_rank≈0.0
#     → mf_mom 最小的股票 mom_rank=count, mom_pct_rank≈1.0
#
#   示例 2: 波动率因子（越小越好）
#     {"feature_col": "mf_vol", "rank_col": "vol_rank",
#      "pct_col": "vol_pct_rank", "count_col": "vol_rank_count", "ascending": True}
#     → mf_vol 最小的股票 vol_rank=1, vol_pct_rank≈0.0
#     → mf_vol 最大的股票 vol_rank=count, vol_pct_rank≈1.0
#
#   trade_function 使用示例:
#     # 选动量前 20% 且波动率后 50%（低波）的股票
#     buy_cond = (df['mom_pct_rank'] <= 0.2) & (df['vol_pct_rank'] >= 0.5)
#     # 或者组合成 score
#     df['score'] = (1.0 - df['mom_pct_rank']) * 0.6 + df['vol_pct_rank'] * 0.4
#
#   注入时机: build_market_features 返回后、trade_function 调用前
#   注入列: feature_col + rank_col + pct_col + count_col + market_feature_passthrough_cols
#
# MARKET_AGGREGATE_SPECS 详细说明:
#   每个 spec 是一个字典，包含 source_col、output_col、agg。
#   支持 agg: mean, sum, median, count, min, max, std。
#   示例：计算全市场上涨占比和强势股占比
#     {"source_col": "mf_is_up", "output_col": "market_pos_ratio", "agg": "mean"}
#     {"source_col": "mf_is_strong", "output_col": "market_strong_ratio", "agg": "mean"}
#   build_market_features() 只负责返回 mf_is_up/mf_is_strong；框架负责跨股票聚合。
#
# MARKET_FEATURE_PASSTHROUGH_COLS 说明:
#   除了 rank 源 feature_col，还可以声明其它需要原样注入 trade_function 的列
#   示例: ["mf_trend_strength", "mf_liquidity_score"]
#   用途: 中间特征列，不需要 rank，但 trade_function 需要用它们组合 score 或条件
# ==========================================================
STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_market_features": False,  # True=启用 Market Feature Layer，先生成并注入市场特征/排名列
    "market_rank_specs": [],  # 可选横截面排名；示例: [{"feature_col": "mf_rank_score", "rank_col": "mf_rank", "pct_col": "mf_pct_rank", "count_col": "mf_rank_count", "ascending": False}]
    "market_aggregate_specs": [],  # 可选市场宽度/日级聚合；示例: [{"source_col": "mf_is_up", "output_col": "market_pos_ratio", "agg": "mean"}]
    "market_feature_passthrough_cols": [],  # build_market_features 中需要原样注入 trade_function 的额外特征列
    "use_index_timing": False,  # 高级功能默认关闭；需要大盘过滤时再显式启用
    "use_board_timing": False,  # 高级功能默认关闭；需要板块指数择时时再显式启用
    "board_index_codes": [],    # 支持多个板块代码，逗号分隔或列表；仅 require_board_member=True 时空值可回退全部板块
    "require_board_member": False,  # True=仅放行目标板块成分股；False=仅做显式板块集合的日级开关
    "portfolio_num_j": 5,  # 滚动仓位，资金分为j个仓位，每j天轮动一次，除用户明确要求，否则应>=2
    "portfolio_num_i": 2,  # 每个仓位平均分i个子仓位，总共 j*i 个子仓位，除用户明确要求，否则应>=2
    # 示例：j=5, i=2 → 10个子仓位，每天轮动2个（即1个主仓位），持有周期约5天
    # 目的：平滑买入时点，避免单日集中买入/卖出

    "risk_control": {
        # === 净值风控（enable_nv=True 启用）===
        # 净值 = 当前总资产 / 初始资金，< 1.0 表示亏损
        "enable_nv": False,   # 净值风控开关
        # 净值触发阈值（净值 < 阈值时触发对应档位）
        "nv_warn": 0.9,       # 亏损 10% 触发 warning
        "nv_danger": 0.8,     # 亏损 20% 触发 danger
        "nv_clear": 0.5,      # 亏损 50% 触发 clear
        # 净值风控仓位比例（触发后，新开仓位 × 对应比例）
        "nv_ratio_normal": 1.0,    # 正常：100% 仓位
        "nv_ratio_warning": 0.8,   # 警告：80% 仓位（净值 < 0.9）
        "nv_ratio_danger": 0.5,    # 危险：50% 仓位（净值 < 0.8）
        "nv_ratio_clear": 0.3,     # 清仓：30% 仓位（净值 < 0.5）

        # === 回撤风控（enable_dd=True 启用）===
        # 回撤 = (当前净值 - 历史最高净值) / 历史最高净值，负值表示从高点回撤
        "enable_dd": False,   # 回撤风控开关
        # 回撤触发阈值（回撤 < 阈值时触发，负值）
        "warn_dd": -0.05,     # 回撤 5% 触发 warning
        "danger_dd": -0.08,   # 回撤 8% 触发 danger
        "lock_dd": -0.12,     # 回撤 12% 触发 lock
        # 回撤风控仓位比例（触发后，新开仓位 × 对应比例）
        "dd_ratio_normal": 1.0,    # 正常：100% 仓位
        "dd_ratio_warning": 0.8,   # 警告：80% 仓位（回撤 < -5%）
        "dd_ratio_danger": 0.5,    # 危险：50% 仓位（回撤 < -8%）
        "dd_ratio_lock": 0.3,      # 锁定：30% 仓位（回撤 < -12%）

        # === 风控机制说明 ===
        # 1. 净值风控和回撤风控可同时启用，取两者中更严格的仓位比例
        # 2. 风控只影响新开仓位，不会主动平仓已有持仓
        # 3. 示例：净值 0.85（warning档）+ 回撤 -6%（warning档）→ 新仓位 × min(0.8, 0.8) = 0.8
        # 4. 示例：净值 0.75（danger档）+ 回撤 -10%（danger档）→ 新仓位 × min(0.5, 0.5) = 0.5
    },
}

# ==========================================================
# 模板修改提示（务必遵守）
# - 择时逻辑通过公共函数 apply_timing_filter 调用 build_time_ok
# - 是否启用择时通过 STRATEGY_META["use_index_timing"] 控制
# - 风控通过 STRATEGY_META["risk_control"] 控制（enable_nv/enable_dd）
# - 市场特征预计算层通过 STRATEGY_META["use_market_features"] 控制；启用后配置 market_rank_specs 或 market_aggregate_specs 并修改 build_market_features 的 market_features 区
# - use_market_features 不限制策略只能使用排名；它启用的是特征预计算/注入链路
# - build_market_features 只产出可注入特征、rank 源因子和 aggregate 源因子，建议使用 mf_* 前缀；最终 score/buy_cond/sell_cond 仍在 trade_function 中生成
# - use_market_features=False 时不要引用 market_rank/mf_rank/mom_rank/market_pos_ratio 等注入列，除非你在 trade_function 内自行生成
# - 指标、因子、模型和条件写法自由；模板只约束函数输出格式和回测语义
# - signal_strength/entry_gate 只是默认示例中的可选中间列，AI 可删除、替换或不用
# - score 可以跳过 signal_strength 直接生成；只要 sort_spec 引用列存在且为可排序数值即可
# - score 尺度自由，只用于 TopN 排序；buy_threshold/sell_threshold 默认只作用于 0~1 的 signal_strength
# - time_ok: bool，True=允许买入；仅影响 buy_cond
# - sort_spec 引用列: 必须提供对应字段，必须数值型，NaN 建议填极小值
# - direction: 只能在信号生成区写入 buy/sell/""
# ==========================================================

# ==========================================================
# 指数择时函数（固定名称，AI 策略作者决策择时逻辑）
# AI_HOOK: build_time_ok
# Called by: use_index_timing=True 时，框架在信号处理阶段调用。
# Input: stock_code 仅用于缓存/日期窗口；函数内部读取指数行情。
# Must return: 包含 trade_date 和 time_ok 的 DataFrame。
# Effect: time_ok=False 的日期不允许新买入；AI 默认不要在 trade_function 内手动过滤。
# - 仅修改 build_time_ok中的<editable> 区域
# - 约定：返回带 time_ok 列的指数 df；指标、指数和逻辑自由，禁止使用未来数据。
# - 板块代码通过 STRATEGY_META["board_index_codes"] 配置，支持多个板块，逗号分隔或列表
# - require_board_member=False 仅表示“显式板块集合的日级择时开关”，不会校验个股是否属于该板块
# - 若 use_board_timing=True 且 require_board_member=False，则必须显式配置 board_index_codes，不能留空后回退到全部板块
# - 以下是指数择时的示例
# ==========================================================
def build_time_ok(stock_code: str) -> pd.DataFrame:
    """计算择时信号并返回指数 df（需包含 trade_date/time_ok）。"""
    cfg, start_date, end_date = resolve_backtest_window(stock_code)
    # 约定：time_ok 按 trade_date 对齐，避免未来函数。
    stock_code = str(stock_code or "").strip().upper()
    if not stock_code:
        stock_code = "UNKNOWN"
    # AI_EDIT_TASK: index_code
    # 选择一个用于指数择时的指数代码；不要读取配置，不要改 read_index_for_timing 调用。
    #<editable id="index_code">
    index_code = "399006.SZ" #可选指数：000300.SH(沪深300) 000001.SH(上证指数) 399001.SZ(深证成指) 000016.SH(上证50) 000905.SH(中证500) 399006.SZ(创业板指)
    #</editable>
    index_df = read_index_for_timing(
        index_code,
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "amount", "high", "low", "open"],
        cfg=cfg,
    )
    if index_df is None or index_df.empty:
        raise ValueError(f"index data empty for timing filter: stock_code={stock_code}")
    if "trade_date" not in index_df.columns or "close" not in index_df.columns:
        raise ValueError(f"index data missing columns: {index_df.columns.tolist()}")

    index_df = index_df.copy()
    index_df["trade_date"] = pd.to_datetime(index_df["trade_date"], errors="raise").dt.normalize()
    index_df = index_df.sort_values("trade_date", kind="mergesort")
    # AI_EDIT_TASK: timing_filter
    # 只根据指数历史/当日字段生成 bool 型 time_ok；不要使用未来数据。
    #<editable id="timing_filter">
    # =======================示例：指数 5D 均线在60D 均线上升时允许买入============================
    index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
    index_df["ma5"] = index_df["close"].rolling(5, min_periods=5).mean()
    index_df["ma60"] = index_df["close"].rolling(60, min_periods=60).mean()
    idx_signal = index_df["ma5"] > index_df["ma60"]
    index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
    #</editable>
    return index_df


# ==========================================================
# 板块择时函数（可选）
# AI_HOOK: build_board_time_ok
# Called by: use_board_timing=True 时，框架在信号处理阶段按板块调用。
# Input: board_code 为同花顺板块指数代码；函数内部读取板块指数行情。
# Must return: trade_date, time_ok, board_time_ok。
# Effect: 框架按日期/板块过滤买入；AI 默认不要在 trade_function 内手动使用 board_time_ok。
# - 返回带 board_time_ok 的板块指数 df；指标和逻辑自由，禁止使用未来数据。
# - 约定：板块择时按 trade_date 对齐，禁止使用未来数据。
# ==========================================================
def build_board_time_ok(board_code: str) -> pd.DataFrame:
    """
    计算板块择时信号并返回指数 df（包含 trade_date/board_time_ok）。
    回测框架会在信号处理阶段应用 board_time_ok；AI 默认不要在 trade_function 中手动消费该列。
    默认示例：5 日均线在 60 日均线上方视为 time_ok；AI 可替换为任何无未来数据的逻辑。
    """
    board_code = str(board_code or "").strip()
    if not board_code:
        raise ValueError("board_code 不能为空，请在 STRATEGY_META['board_index_codes'] 配置。")

    cfg, start_date, end_date = resolve_backtest_window(board_code)

    idx_df = read_board_index_for_timing(
        board_code,
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "open", "high", "low"],
        cfg=cfg,
    )
    if idx_df is None or idx_df.empty:
        raise ValueError(f"板块指数数据为空: {board_code}")
    if "trade_date" not in idx_df.columns or "close" not in idx_df.columns:
        raise ValueError(f"板块指数缺少必要列: {idx_df.columns.tolist()}")

    idx_df = idx_df.copy()
    idx_df["trade_date"] = pd.to_datetime(idx_df["trade_date"], errors="raise").dt.normalize()
    idx_df = idx_df.sort_values("trade_date", kind="mergesort")

    # AI_EDIT_TASK: board_timing_filter
    # 只根据板块指数历史/当日字段生成 bool 型 board_time_ok；不要使用未来数据。
    #<editable id="board_timing_filter">
    idx_df["close"] = pd.to_numeric(idx_df["close"], errors="raise")
    idx_df["ma5"] = idx_df["close"].rolling(5, min_periods=5).mean()
    idx_df["ma60"] = idx_df["close"].rolling(60, min_periods=60).mean()
    idx_df["board_time_ok"] = (idx_df["ma5"] > idx_df["ma60"]).fillna(False).astype(bool)
    #</editable>
    # apply_timing_filter 期望列名 time_ok
    idx_df["time_ok"] = idx_df["board_time_ok"]
    return idx_df[["trade_date", "time_ok", "board_time_ok"]]


@lru_cache(maxsize=16)
def _board_timing_builder(board_code: str):
    """
    返回可用于 apply_timing_filter 的板块择时函数，带缓存以避免重复读取日线。
    """

    def _fn(_ignored_stock_code: str) -> pd.DataFrame:
        return build_board_time_ok(board_code)

    # 告诉 _build_timing_cache_key 按板块级别缓存（不含个股）
    _fn._timing_cache_by_stock = False  # type: ignore[attr-defined]
    return _fn


# ==========================================================
# 共享单票指标工作区（可选复用）
# AI_HOOK: _add_shared_indicators
# Called by: build_market_features() 与 trade_function() 的默认示例都会调用。
# AI edits: 可自由新增、删除、替换任意无未来数据的单票时序指标；不限制指标、因子或模型方法。
# Effect: 只生成可被市场层和交易层复用的中间列，不写标准信号列，不生成最终 score/buy_cond/sell_cond。
# 约束:
# - 输入 df 已按 trade_date 升序排序。
# - 这里适合放均线、动量、波动、量价、资金流等两层都可能用到的通用指标。
# - 交易专用指标仍可在 trade_function 的 indicators 工作区自由生成。
# - 市场 rank 源仍应在 build_market_features 的 market_features 工作区命名为 mf_*。
# ==========================================================
def _add_shared_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """生成市场层和交易层可复用的单票时序指标。"""
    # AI_EDIT_TASK: shared_indicators
    # 自由生成通用单票时序指标；不要生成 buy_cond/sell_cond，不要写标准信号列，不要生成最终 score。
    # <editable id="shared_indicators">
    # ======示例：趋势 + 动量 + 波动 + 量能（无未来函数）======
    df["ma_fast"] = df["close"].rolling(10, min_periods=10).mean()
    df["ma_mid"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma_slow"] = df["close"].rolling(60, min_periods=60).mean()
    df["ret_1"] = df["close"].pct_change(1)
    df["mom_20"] = df["close"].pct_change(20)
    df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()
    df["vol_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma_20"]).replace([np.inf, -np.inf], np.nan)
    # </editable>
    return df


# ==========================================================
# 市场特征预计算层（可选）/ Market Feature Layer
# AI_HOOK: build_market_features
# Called by: 仅 use_market_features=True 时由框架调用。
# Input: 常规路径下是单只股票的日线 df；框架会对多只股票分别调用后拼接全市场结果。
#        若未来使用 panel fast path，语义仍相同：本层只声明可注入 trade_function 的特征列。
# Must return: trade_date, stock_code, 每个 market_rank_specs[].feature_col 和 market_aggregate_specs[].source_col；可额外返回 market_feature_passthrough_cols。
# Effect:
# - 框架用 market_rank_specs 中每个 feature_col 按日分别计算 rank_col/pct_col/count_col。
# - 框架用 market_aggregate_specs 中每个 source_col 按日生成市场宽度/聚合 output_col。
# - 框架把源特征列、所有排名列、聚合列和 passthrough 列注入 trade_function(df)。
# - 本层只生成可复用特征，不决定买卖，不写标准信号列；特征算法和指标方法自由。
# - 本层不要生成最终 score；rank 源、聚合源和透传列建议使用 mf_* 前缀，聚合输出建议使用 market_*。
# - 默认不启用；启用方式：
#   STRATEGY_META["use_market_features"] = True
#   STRATEGY_META["market_rank_specs"] = [{"feature_col": "mf_rank_score", "rank_col": "mf_rank", "pct_col": "mf_pct_rank", "count_col": "mf_rank_count", "ascending": False}]
#   STRATEGY_META["market_aggregate_specs"] = [{"source_col": "mf_is_up", "output_col": "market_pos_ratio", "agg": "mean"}]
#   STRATEGY_META["market_feature_passthrough_cols"] = ["可选透传列1", "可选透传列2"]
# - sort_spec 最终由 trade_function 产生的列决定，可继续使用 ["-score"]，也可使用 ["+mom_rank"] 等注入列
# - 不要在本函数里对单票 df 做 groupby("trade_date").rank()；横截面排名由框架拼接全市场后统一生成
# - 禁止使用未来数据；shift/rolling 前必须按 trade_date 排序
# ==========================================================
def build_market_features(df: pd.DataFrame) -> pd.DataFrame:
    """计算市场特征预计算层，供框架注入 trade_function 使用。

    常规路径下，输入 df 是单只股票日线。AI 在这里自由计算单票时序特征、排名源特征和透传特征；
    框架负责把所有股票结果拼成市场面板，并按日期生成横截面排名列和市场宽度聚合列。
    market_rank_specs 声明框架计算多组 rank/pct_rank/count 的源特征列和输出列。
    market_aggregate_specs 声明框架按 trade_date 聚合的源特征列、输出列和聚合方法。
    market_feature_passthrough_cols 是需要原样注入 trade_function 的额外特征列。
    本函数不直接产生最终 score/buy_cond/sell_cond；最终 score 和交易条件仍在 trade_function 中组合。
    """
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)
    validate_required_columns(df)

    rank_specs = STRATEGY_META.get("market_rank_specs", []) or []
    feature_cols = [
        str(item.get("feature_col", "")).strip()
        for item in rank_specs
        if isinstance(item, dict) and str(item.get("feature_col", "")).strip()
    ]
    feature_cols = list(dict.fromkeys(feature_cols))
    aggregate_specs = STRATEGY_META.get("market_aggregate_specs", []) or []
    aggregate_source_cols = [
        str(item.get("source_col", "")).strip()
        for item in aggregate_specs
        if isinstance(item, dict) and str(item.get("source_col", "")).strip()
    ]
    aggregate_source_cols = list(dict.fromkeys(aggregate_source_cols))

    df = _add_shared_indicators(df)

    # AI_EDIT_TASK: market_features
    # 自由生成单票时序特征、所有 market_rank_specs[].feature_col、market_aggregate_specs[].source_col 和可选 passthrough 特征。
    # 建议使用 mf_* 前缀；不要生成最终 score，不写标准信号列，不在这里决定买卖，不在这里做横截面 groupby rank/agg。
    # <editable id="market_features">
    trend = (df["ma_fast"] / df["ma_mid"] - 1.0) + (df["ma_mid"] / df["ma_slow"] - 1.0)
    mom = df["mom_20"].clip(lower=-0.5, upper=0.8)
    vol_boost = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=2.0)
    vol_penalty = df["vol_20"].clip(lower=0.0, upper=0.15)
    raw_mf_score = 1.0 * trend + 1.5 * mom + 0.5 * vol_boost - 1.0 * vol_penalty
    df["mf_rank_score"] = raw_mf_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    ret_1_for_breadth = pd.to_numeric(df["ret_1"], errors="coerce")
    df["mf_is_up"] = (ret_1_for_breadth > 0).where(ret_1_for_breadth.notna(), np.nan).astype(float)
    df["mf_is_strong"] = (ret_1_for_breadth >= 0.03).where(ret_1_for_breadth.notna(), np.nan).astype(float)
    # </editable>

    raw_passthrough = STRATEGY_META.get("market_feature_passthrough_cols", [])
    if isinstance(raw_passthrough, str):
        passthrough_cols = [col.strip() for col in raw_passthrough.split(",") if col.strip()]
    elif isinstance(raw_passthrough, (list, tuple)):
        passthrough_cols = [str(col).strip() for col in raw_passthrough if col is not None and str(col).strip()]
    else:
        passthrough_cols = []
    return_cols = ["trade_date", "stock_code"]
    return_cols.extend(col for col in feature_cols if col not in return_cols)
    return_cols.extend(col for col in aggregate_source_cols if col not in return_cols)
    return_cols.extend(col for col in passthrough_cols if col not in return_cols)

    missing_cols = [col for col in return_cols if col not in df.columns]
    if missing_cols:
        raise ValueError(
            "build_market_features missing declared columns: "
            f"{missing_cols}; check market_rank_specs/market_aggregate_specs/market_feature_passthrough_cols"
        )

    return df.loc[:, return_cols].copy()

# ==========================================================
# 主策略函数
# ==========================================================


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    """
    【策略模板：trade_function(df)】
    AI_HOOK: trade_function
    Called by: 框架对每只股票单独调用。
    Input: 单只股票日线 df，至少包含 trade_date/stock_code/open/high/low/close/volume；
           若启用市场特征层，还会包含所有 rank 源 feature_col、rank_col/pct_col/count_col 和 passthrough 列。
    Must produce: STRATEGY_META["sort_spec"] 引用列、buy_cond、sell_cond，并在末尾交给 apply_guardrails()。
    Effect: apply_guardrails() 写标准信号列；后续成交、TopN、净值由框架处理。

    <generated_trade_function>
    - 严格禁止使用未来数据。
    - AI 策略作者只允许修改：
      1) 指标/特征工作区（可新增/修改任意无未来数据的指标、因子、模型中间列）
      1.2) 排序特征工作区（生成 STRATEGY_META["sort_spec"] 引用列；示例使用 signal_strength/score）
      1.3) 市场特征预计算层（build_market_features；仅 use_market_features=True 时使用）
      1.5) 择时计算区（可选：读取指数行情做择时过滤）
      2) 条件工作区（自由定义辅助指标、门控、buy_cond、sell_cond）
    - 3) 信号生成区（状态机/字段名）禁止修改，确保回测口径一致：
      信号在 t 日收盘产生，订单在 t+1 日开盘成交（next bar open）。
      4) 严格禁止在指标/条件计算区修改 df 的 direction/buy_signal_raw/sell_signal_raw 列，必须在信号生成区统一处理。
      5)尽量使用向量化计算保证效率。
    """

    # ==========================================================
    # 0) 数据预处理（不要在此写策略逻辑）
    # ==========================================================
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)

    # 确保 trade_date 排序稳定，避免 shift/rolling 对齐错误
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)

    validate_no_duplicate_dates(df)
    validate_required_columns(df)

    df = _add_shared_indicators(df)

    # ==========================================================
    # 1) 指标/特征工作区：按策略自主决策，禁止使用未来数据
    # ==========================================================
    # AI_EDIT_TASK: indicators
    # 新增/修改交易层专用指标列；共享指标已由 _add_shared_indicators() 生成。
    # 不要生成 buy_cond/sell_cond，不要写标准信号列，不要覆盖 market_rank_specs[].feature_col 注入列。
    # <editable id="indicators">
    # ======示例：交易层专用衍生列，可按策略自由替换 ======
    df["trend_component"] = (df["ma_fast"] / df["ma_mid"] - 1.0) + (df["ma_mid"] / df["ma_slow"] - 1.0)
    df["momentum_component"] = df["mom_20"].clip(lower=-0.5, upper=0.8)
    df["volume_component"] = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=2.0)
    df["volatility_component"] = df["vol_20"].clip(lower=0.0, upper=0.15)
    # </editable>
    
    # ==========================================================
    # 1.2) 排序特征工作区（Sort Feature Layer）：按策略自主决策，禁止使用未来数据
    # ==========================================================
    # AI_EDIT_TASK: topn_features
    # 必须生成 STRATEGY_META["sort_spec"] 引用的数值列；计算方法、指标、模型和中间列自由。
    # signal_strength 是默认 0~1 阈值信号；buy_threshold/sell_threshold 默认只作用于它。
    # score 是最终 TopN 排序列，只要求数值可排序，尺度自由；不要默认把阈值直接绑到 score。
    # market_rank/mf_rank/mom_rank/low_vol_rank 等只是 use_market_features=True 后的可选输入列。
    # <editable id="topn_features">
    # ======示例： 生成 signal_strength 和 score；可替换为任意无未来数据的排序特征 ======

    rank_specs = STRATEGY_META.get("market_rank_specs", []) or []
    rank_pct_cols = [
        str(item.get("pct_col", "")).strip()
        for item in rank_specs
        if isinstance(item, dict) and str(item.get("pct_col", "")).strip()
    ]
    primary_market_pct_col = rank_pct_cols[0] if rank_pct_cols else ""

    local_raw_strength = (
        1.0 * df["trend_component"]
        + 1.5 * df["momentum_component"]
        + 0.5 * df["volume_component"]
        - 1.0 * df["volatility_component"]
    )
    local_strength = 0.5 + 0.5 * np.tanh(pd.to_numeric(local_raw_strength, errors="coerce").astype(float) * 3.0)
    local_strength = local_strength.replace([np.inf, -np.inf], np.nan).fillna(0.0).clip(0.0, 1.0)

    if bool(STRATEGY_META.get("use_market_features", False)) and primary_market_pct_col in df.columns:
        # 示例：消费框架注入的横截面百分位排名；pct_rank 越小越靠前。
        market_component = 1.0 - pd.to_numeric(df[primary_market_pct_col], errors="coerce").fillna(1.0)
        market_component = market_component.clip(0.0, 1.0)
        combined_strength = 0.75 * local_strength + 0.25 * market_component
    else:
        combined_strength = local_strength

    # 默认 signal_strength 归一化到 0~1，供 buy_threshold/sell_threshold 使用。
    df["signal_strength"] = combined_strength.replace([np.inf, -np.inf], np.nan).fillna(0.0).clip(0.0, 1.0).astype(float)

    # 默认 TopN 排序分数等于 signal_strength；AI 可改为任意可排序数值，但阈值应继续使用明确尺度的信号列。
    df["score"] = df["signal_strength"].fillna(0.0).astype(float)
    # </editable>

    # ==========================================================
    # 1.5) 择时配置工作区：按策略自主决策是否启用及如何计算，禁止使用未来数据
    # ==========================================================
    # AI_EDIT_TASK: timing
    # 默认保持 apply_now=False，让框架在信号处理阶段统一应用择时；通常只调整开关和板块代码。
    # timing_ok 变量默认仅用于保持公共调用兼容，不要把它并入 buy_cond，除非你明确把 apply_now 改为 True。
    # <editable id="timing">
    # ======示例： 指数择时：指数在60日均线之上才允许买入 ======
    use_index_timing = bool(STRATEGY_META.get("use_index_timing", False))
    use_board_timing = bool(STRATEGY_META.get("use_board_timing", False))
    require_board_member = bool(STRATEGY_META.get("require_board_member", False))
    apply_now = False

    raw_board = STRATEGY_META.get("board_index_codes", STRATEGY_META.get("board_index_code", ""))
    if isinstance(raw_board, str):
        board_codes = [s.strip() for s in raw_board.split(",") if s.strip()]
    elif isinstance(raw_board, (list, tuple)):
        board_codes = [str(s).strip() for s in raw_board if str(s).strip()]
    else:
        board_codes = []
    board_codes = list(dict.fromkeys(board_codes))  # 去重保持顺序

    if not board_codes and use_board_timing and not require_board_member:
        raise ValueError(
            "use_board_timing=True 且 require_board_member=False 时，"
            "必须显式配置 STRATEGY_META['board_index_codes']。"
        )

    if not board_codes and require_board_member:

        board_codes = list(get_all_board_codes(cache=create_board_member_cache()))
    # 若未显式指定 require_board_member，则随板块配置自动开启成分约束
    if "require_board_member" not in STRATEGY_META:
        require_board_member = bool(board_codes)
    # </editable>

    timing_ok = apply_timing_filter(
        df,
        build_time_ok=build_time_ok,
        use_index_timing=use_index_timing,
        apply_filter=apply_now,  # 仅在需要时于 trade_function 内计算
        timing_cache=create_index_timing_cache(),
        cache_key_scope=("trade_function", "trade_function", 0),
    )

    # 板块择时与成分标记（多板块，按日 OR：通过的板块成分标为 True）
    # 板块择时与成分标记：仅在需要在 trade_function 内过滤时才计算，默认交给汇总阶段
    if apply_now and board_codes:
        board_member_ok = pd.Series(False, index=df.index)
        board_time_ok = pd.Series(False, index=df.index)
        for code in board_codes:
            try:

                members = get_board_members(code, cache=create_board_member_cache())
            except Exception as e:
                raise RuntimeError(f"读取板块成分失败: {code}: {e}") from e
            if require_board_member:
                member_mask = df["stock_code"].astype(str).str.upper().isin(members)
            else:
                member_mask = pd.Series(True, index=df.index)

            if use_board_timing:
                board_df = build_board_time_ok(code)
                idx_series = pd.Series(
                    coerce_timing_flag_series(
                        board_df["board_time_ok"],
                        column_name="board_time_ok",
                    ).to_numpy(dtype=bool),
                    index=board_df["trade_date"],
                )
                time_mask = align_timing_signal(idx_series, df)
            else:
                time_mask = pd.Series(True, index=df.index)

            board_member_ok |= member_mask
            board_time_ok |= time_mask

        df["board_member_ok"] = board_member_ok
        df["board_time_ok"] = board_time_ok

    # ==========================================================
    # 2) 条件工作区：按策略自主决策，禁止使用未来数据
    # ==========================================================
    # AI_EDIT_TASK: conditions
    # 可自由生成辅助指标、门控和与 df.index 对齐的 buy_cond/sell_cond，并在末尾 fillna(False)。
    # 示例复用 signal_strength 阈值；AI 可替换为其它条件组合，但不要写标准信号列。
    # <editable id="conditions">
    # ======示例： 统一强度阈值 + 基础入场门控 ======
    buy_threshold = 0.70
    sell_threshold = 0.35

    enough_history = df["ma_slow"].notna()
    liquidity_ok = pd.to_numeric(df["volume"], errors="coerce").fillna(0.0) > 0
    volatility_ok = pd.to_numeric(df["vol_20"], errors="coerce").fillna(np.inf) < 0.12

    entry_gate = (enough_history & liquidity_ok & volatility_ok).fillna(False)
    df["entry_gate"] = entry_gate.astype(bool)

    buy_cond = df["entry_gate"] & (df["signal_strength"] >= buy_threshold)
    sell_cond = df["signal_strength"] <= sell_threshold

    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    # </editable>

    # 默认 apply_now=False：timing_ok / board_* 在框架信号处理阶段再过滤，这里不拦截买入。

    # ==========================================================
    # === SIGNAL BLOCK BEGIN (DO NOT EDIT) ===
    # 3) 信号生成区（固定函数，不可修改）
    # AI_LOCKED_BLOCK: 不要修改。本块把 buy_cond/sell_cond 转成框架标准信号列。
    # 作用:
    #   - 涨停过滤 + 标准信号列写入
    #   - 校验 sort_spec 需要的列
    # ==========================================================
    df = apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    # === SIGNAL BLOCK END ===

    return df

Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    strategy_semantics=STRATEGY_SEMANTICS,
    strategy_description=STRATEGY_DESCRIPTION,
    strategy_limits=STRATEGY_LIMITS,
    build_market_features=build_market_features,
    build_time_ok=build_time_ok,
    build_board_time_ok=build_board_time_ok,
)

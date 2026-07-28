"""Codex 单策略迭代高上下文模板（保留 legacy 文件名用于人工 A/B）。

本文件面向 V1 日线 TopN 股票策略。它把策略接口、框架工具、开关和常见错误放在同一个文件中，
用于和简洁的 iterative_template.py 比较。下面的示例公式只是可运行起点，不是推荐策略、指标白名单
或结构上限。

当前比较是端到端模板包 A/B，不是上下文长度的因果实验：本文件以主动公式和 Top10 开始，
iterative_template.py 以中性逻辑和 Top1 开始，结果不能归因于上下文量。

CODEX_PRIMARY_OBJECTIVE（最高优先级）:
- 只维护一个活动策略模块，通常是 strategy_library/generated/<name>.py。
- 固定用户的测量合同：日期、数据版本、股票池、engine、成交/费用口径、组合参数、指标定义、
  目标阈值和回测命令。首次有效回测后不得为了达标偷偷改变这些条件。
- 反复执行“修改同一个策略 -> 高速回测 -> 读取结果 -> 再修改”，直到一次有效回测同时满足全部
  用户阈值；达标后立即停止并保留当前源码和最终产物。
- 用户若明确接受目标窗口幸存者偏差，就不要自行增加经济合理性、样本外、稳健性、换手率或
  可解释性门槛。它们只有被用户写入测量合同时才是停止条件。
- 默认流程不创建候选池、campaign、源码 hash、每轮变更日志、自动回滚、promotion 或 sealed
  validation。只有用户明确要求时才进入这些独立流程。

CODEX_ITERATION_LOOP（每轮固定）:
1. 修改同一个 generated 策略文件。优先改变最可能缩小目标差距的特征、条件、排序或开关。
2. 直接运行同一条 codex_strategy.py backtest 命令；独立 check 不是前置门禁。
3. 首先读取命令输出目录中的 summary.json，不要默认加载所有日志和大体积中间产物。
4. 若 compile/import/loader/runtime/因果性/schema/信号归属/行情不变量失败，本轮无效，只定位失败
   stage 并修复同一文件；无效轮的收益数字不能算达标。
5. 若回测有效但任一目标未达标，继续自由修改同一文件并重跑原命令。
6. 若回测有效且全部目标达标，立即停止。不要因为“可能还能更好”继续搜索。

CODEX_TOOL_GUIDE（从仓库根目录运行）:

默认目标回测工具：
  python tools/codex_strategy.py backtest \
    --module strategy_library.generated.<name> \
    --start-time <YYYYMMDD> --end-time <YYYYMMDD> \
    --panel-source parquet --n-jobs auto \
    --min-return <累计收益率小数> --max-drawdown <最大回撤绝对值小数> [固定参数]

示例：累计收益率至少 +400% 使用 --min-return 4.0；最大回撤不超过 30% 使用
--max-drawdown 0.30。目标参数只负责判定本轮是否达标，不应写进策略条件。A/B 时应先把选中的模板
复制为 generated 模块；直接回测 templates 路径需要 --allow-outside-generated，不是默认生产路径。

backtest 产物读取顺序：
- 先读 summary.json：确认 status、是否有效、目标通过情况、核心指标和 output_dir。
- 有效但未达标时，按修改需要再读 metrics.json、objective.json、净值、TopN、交易或持仓产物。
- 无效时，只读 execution_stages.json、static_check.json 和失败阶段对应的最小日志/源码。

可选诊断工具（只在需要时运行）:
  python tools/codex_strategy.py check \
    --module strategy_library.generated.<name> --profile draft --json

draft check 用于解释 AST/合同问题；它不是每轮 backtest 之前的强制步骤。未来数据、源码安全、
schema、标准信号归属或行情不变量错误仍会让回测无效，即使 draft 报告中的部分作者建议不阻断。

按需能力查询（不要每轮加载完整能力目录）:
  python tools/codex_strategy.py capabilities --id <capability> --json

常用 capability id：time_series_rules、extra_price_columns、market_rank、market_breadth、
market_passthrough、index_timing、board_timing、board_membership、panel_features、panel_signals、
cross_section_transforms、typed_parameters、point_in_time_data、reference_series、position_policy、
portfolio_construction、target_weight_decision、nav_risk、drawdown_risk。capability registry 是发现
接口和 recipe 的索引，不是指标、函数、模型、导入或算法白名单。scaffold 只在没有选用本模板时
创建中性骨架；validate/promotion 属于用户明确要求的正式验证，不属于默认迭代循环。

AI_EXECUTION_MAP（理解调用顺序）:
1. 框架导入本模块，实例化 Strategy，并读取 STRATEGY_META；SEMANTICS、DESCRIPTION 和 LIMITS
   主要供解释、审计及静态诊断使用。
2. 普通逐股路径下，若 use_market_features=True，框架对每只股票调用
   build_market_features(single_stock_df)，拼接全市场后按 trade_date 计算声明的 rank、pct_rank、
   count 和 aggregate 列，再按 trade_date+stock_code 注入逐股 trade_function。
3. panel 路径的统一阶段是：读取完整 panel -> PIT/参考序列注入 -> build_panel_features（若提供）
   -> 市场排名/宽度注入 -> 声明式横截面变换 -> build_panel_signals。声明 panel signal hook 后若
   数据源或运行开关缺失，运行会显式失败。
4. trade_function 可自由计算因果指标、规则、模型分数和中间列，最后提供 sort_spec 引用列以及
   buy_cond/sell_cond，并调用 apply_guardrails() 生成框架标准 raw intent。
5. use_index_timing/use_board_timing/require_board_member 在框架信号阶段过滤新买入。默认不要在
   trade_function 重复消费 time_ok 或 board_time_ok。
6. 引擎负责候选 TopN、具体成交时点、A 股可交易性、组合槽位、现金、持仓、费用、组合风控和 NAV。

ADVANCED_CONTRACT_GUIDE（高级工具的声明和运行边界）:
- strategy_parameter_specs 声明参数类型、默认值、边界和说明；runtime_parameters 只放本次运行覆盖。
  模块导入时调用 resolve_declared_parameters(STRATEGY_META)，后续公式只读取 PARAMETERS。未知参数、
  类型错误和越界值都会直接失败；不要用 get_config()、环境变量或静默默认值绕开参数合同。
- auxiliary_data_specs 声明带 available_at 的 PIT 辅助数据；reference_series_specs 声明基准/宏观等
  参考序列；cross_section_transform_specs 声明 winsorize、zscore、rank、neutralize 等完整截面变换。
  PIT/参考序列必须先注入完整 panel，再执行 panel features 和横截面阶段；缺数据时不会回退到旧路径。
- 标准 main.py session 当前没有通用 PIT/reference provider。非空声明会在 preflight 显式失败；只有
  能提供 StrategyDataInputs 的程序化调用路径才能执行，不能在策略内部自行读取并伪装成框架注入。
- position_policy、非默认 portfolio_construction 和 build_target_weights 当前提供 schema、合同解析和
  独立校验工具，但标准 V1 bootstrap 尚无对应执行引擎，声明后会 fail-closed。默认日线 TopN 策略应
  保持 position_policy={}、portfolio_construction={"mode": "top_n"}，不要实现兼容或 fallback 分支。
- 策略作者只从 strategies.api 导入项目能力。内部 core/data/backtest/trading 模块不是作者接口；需要
  新能力时先查询 capability 详情及运行前提，再决定声明 metadata、实现 hook 或保持默认关闭。

STRATEGY_FRAMEWORK_BOUNDARY（职责边界）:
- 策略负责：因果特征、买入候选意图、卖出意图、同日候选优先级，以及显式启用的特征/择时 hook。
- 框架负责：标准信号列、下一根 K 线/固定 execution policy、涨跌停、停牌、无量、T+1、撮合、
  仓位、现金、费用、风险状态、净值和回撤。
- trade_function 通常只看到一只股票的日线，不知道当前持仓和现金。
- buy_cond=True 只表示“可进入买入候选”；sell_cond=True 只表示“请求退出”，都不保证实际成交。
- sort_spec 只决定同一日候选顺序，不是仓位权重、买卖强度或执行指令。
- TopN 由 portfolio_num_j * portfolio_num_i 推导，不要单独配置 top_n。
- build_market_features 的普通输入是单票时序，不是完整截面。横截面排名和市场宽度交给框架；
  需要任意跨股票计算时使用完整 panel hook。

HARD_CONSTRAINTS（违反即无效，不因收益高而放行）:
- 因果性：禁止 shift(-1)、pct_change(-n)、未来窗口、center=True 的双侧 rolling、用 bfill 把未来值
  填回历史、或用 t+1 价格生成 t 日信号。rolling/shift/pct_change 前必须稳定按日期升序。
- schema：buy_cond/sell_cond 必须是与工作 df.index 完全一致的 bool/0/1/null Series；sort_spec
  引用列必须存在并可排序。不要通过重建 RangeIndex 掩盖错位。
- 行情不变量：单票和 panel hook 不得删除、重复或重排键行，不得改写输入 OHLCV；panel 分组计算
  可在工作副本中排序，但返回前必须恢复原 trade_date+stock_code 行和顺序。
- 信号归属：不要手写 direction、buy_signal_raw、sell_signal_raw、buy_signal、sell_signal 或
  next_up_limit_ok；单票统一调用 apply_guardrails，panel 信号统一调用公共 finalize_signals。
- 安全与副作用：策略导入和信号计算不得启动回测/subprocess、读写凭据、修改全局配置或执行交易；
  不要把 password/token/secret/api_key 放入源码、override 或产物。
- 性能：优先使用 pandas/numpy 向量化和可缓存的纯计算。允许循环、模型和自定义算法，但不能让
  策略破坏项目性能门禁或在每只股票上重复读取同一份全市场数据。

NOT_LIMITED（Codex 的实现自由）:
- 不限制指标数量、条件数量、函数/类数量、文件长度、圈复杂度、模型结构或策略是否“常规”。
- 可以添加导入、helper、指标函数、类、模型，并调用仓库公开工具；也可以删除全部示例公式。
- `<editable>`、AI_EDIT_TASK 和分区注释只是导航标记，不是只能编辑这些行的权限边界。
- 可以重构整个模块，但必须继续导出零参数 Strategy，保留 STRATEGY_META 和等价的 guardrail
  信号边界；不要把框架交易语义搬进策略。
- STRATEGY_LIMITS 为空表示没有作者预算；即使显式填写，超出也只产生 warning，不限制 Codex。

PANEL_RUNTIME_SWITCH_GUIDE（运行配置，不属于 STRATEGY_META）:
- --panel-source off|summary_table|parquet|auto：决定是否提供完整市场 panel；A/B 中必须固定。
- --override panel.use_signal_hook=true：定义 build_panel_signals(panel) 时必须启用全市场信号路径；
  关闭时合同检查直接失败。INI 键是 [panel] use_panel_signal_hook=1，环境变量
  是 PRICE_PANEL_USE_PANEL_SIGNAL_HOOK=1。
- --override panel.inject_market_rank=true：控制逐股 panel price_cache 是否提前物化排名列，只改变
  性能路径，不改变策略语义。环境变量是 PRICE_PANEL_INJECT_MARKET_RANK。
- panel signal 路径无论 inject_market_rank 如何，都会在 build_panel_signals 之前准备策略声明的
  market rank/aggregate 列。策略模块不要自行修改这些环境变量。
- 本文件默认没有 panel hook。需要时新增 build_panel_features/build_panel_signals，并在末尾
  create_strategy_class(...) 传入同名参数；panel signals 与逐股 signals 是互斥执行阶段。
- build_panel_features(panel) 接收完整市场行情，适合任意跨股票的因果特征；必须返回完整增量
  panel，并保持所有键行、原顺序和 OHLCV 不变。分组 shift/rolling 前按 stock_code+trade_date 排序，
  返回前恢复输入顺序。
- build_panel_signals(panel) 接收已完成 panel features 和声明式 market rank/aggregate 的完整 panel；
  可返回完整 frame 或键保持投影，但必须保留全部 trade_date+stock_code 行和顺序。使用
  from strategies.api import finalize_signals 生成 raw intent，再保留 sort_spec 引用列；
  不要直接写标准信号列。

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
   - TopN = portfolio_num_j * portfolio_num_i；本示例 5 * 2 = 10，不要单独配置 top_n
   - 取排序后的前 TopN 个候选进入待成交队列；候选不足时全部进入
   - 平局处理：sort_spec 末尾自动追加 stock_code 作为稳定排序键

5. 滚动仓位分配（portfolio_num_j/portfolio_num_i）:
   - 总资金分为 j 个滚动仓位（默认5），每 j 天轮动一次
   - 每个仓位再平均分为 i 个子仓位（默认2）
   - 示例：j=5, i=2 → 共 10 个子仓位，每天轮动其中 2 个，持有周期约 5 天
   - 目的：平滑买入时点，降低单日集中买入风险

6. 成交:
   - 本策略只在 t 日产生 intent；具体成交时点由固定 execution policy 决定，常用口径是 t+1 开盘
   - 涨跌停、停牌、无量（volume=0）等可交易性由框架判定
   - 资金不足时按 sort_spec 优先级部分成交

7. 持仓管理:
   - 卖出信号按同一固定 execution policy 尝试执行，并受可交易性规则约束
   - A 股 T+1 规则：当日买入不能当日卖出
   - 交易费用和滑点来自固定回测配置，策略不读取也不复制该计算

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
- 把条件交给 apply_guardrails()；标准信号列、实际成交、持仓状态机、A 股 T+1、可交易性、
  交易成本、TopN 分配、风控和净值计算均由回测框架处理。
- 策略默认在 t 日收盘产生意图；成交口径以 A/B 固定的 execution policy 为准。
- 各函数只约束返回格式和生效语义，不限制 AI 选择的指标、因子、模型或组合方法。

AI 修改自由与必须保留的合同:
- 可以修改 STRATEGY_META/SEMANTICS/DESCRIPTION，增加或删除导入、helper、指标、类、模型和 hook，
  也可以重写示例工作区；editable 标记只帮助定位。
- 必须保留可导入的 Strategy、有效 STRATEGY_META、因果返回值和公共 guardrail 边界。若重构
  SIGNAL BLOCK 或 Strategy 导出，结果仍必须调用公共 guardrail/factory，不能手写等价私有实现。
- 不要直接调用 get_config()，不要手写 direction/buy_signal_raw/sell_signal_raw/buy_signal/
  sell_signal/next_up_limit_ok，不要实现交易状态机、持仓循环、资金曲线、手续费或成交过滤。

AI_QUICK_DECISION_GUIDE:
- 改策略语义：修改 STRATEGY_SEMANTICS，说明策略类型、持有周期、市场和时间级别；它只帮助 AI/策略库理解，不驱动回测。
- 改策略解释：修改 STRATEGY_DESCRIPTION，说明入场、出场、排序、市场特征和风控口径；它只服务解释/比较，不驱动回测。
- 复杂度：STRATEGY_LIMITS 默认留空；需要审计备注时可填写 warning 阈值，但它不限制策略生产。
- 改入场/出场逻辑：自由修改 conditions，只要最终生成 bool 型 buy_cond/sell_cond。
- 改 TopN 排序：修改 topn_features 生成排序列，并同步 STRATEGY_META["sort_spec"]。
- 使用横截面/市场特征：设置 STRATEGY_META["use_market_features"]=True，配置 market_rank_specs 或 market_aggregate_specs，
  修改 build_market_features 返回所有 feature_col/source_col，再在 trade_function 中自由使用注入的 rank/市场宽度列。
- 改指数择时：修改 build_index_timing_signal、index_code 和 STRATEGY_META["use_index_timing"]；
  build_time_ok 保持公共 adapter 接线。
- 改板块择时或板块成分过滤：修改 build_board_timing_signal、board_index_codes、use_board_timing、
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
│       + 修改 STRATEGY_META["index_code"] 和 build_index_timing_signal() 的 <editable id="timing_filter">
│       + build_time_ok() 保持调用公共 adapter；框架在信号处理阶段统一过滤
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
│       → 修改 build_board_timing_signal() 的 <editable id="board_timing_filter">
│       → 效果：非成分股被过滤 + board_time_ok=False 的日期该板块成分股不能买入
│
└─ 否 → 只想做板块指数择时（不限制成分）？
    ├─ 是 → STRATEGY_META["use_board_timing"] = True
    │       → STRATEGY_META["require_board_member"] = False
    │       → STRATEGY_META["board_index_codes"] = ["885720"]  # 必填，不能留空
    │       → 修改 build_board_timing_signal() 的 <editable id="board_timing_filter">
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
- required_fields 只记录真实依赖，供检查和审计；它不会让数据读取器加载字段。
- 使用基础 OHLCV 之外的源字段时，必须同时把字段加入 STRATEGY_META["price_columns"] 和
  required_fields，并确认 A/B 固定数据源实际提供该列。策略派生列不要写入 price_columns。
- amount 遵循项目 TuShare 千元口径；net_mf_amount/net_amount 为万元口径；net_amount_rate 和
  pct_chg 是百分点口径，例如 3.5 表示 3.5%，不是 0.035。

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

  常见可选字段（只有数据源提供且 price_columns 请求后才可依赖）:
  - stock_name: 股票名称（str）
  - amount: 成交额（float），单位：千元（TuShare 口径，注意不是元）
  - pre_close: 前收盘价（float）
  - pct_chg: 涨跌幅（float），单位：%（如 5.02 表示涨 5.02%）
  - net_mf_amount: 主力净流入（float），单位：万元（不是千元）
  - net_amount: 大单净流入（float），单位：万元
  - net_amount_rate: 主力净额占比（float），百分点；如 3.5 表示 3.5%

  市场特征注入字段（仅 use_market_features=True 时存在）:
  - market_rank_specs 声明的所有 feature_col（由 build_market_features 返回）
  - 框架生成的 rank_col, pct_col, count_col（每个 spec 一组）
  - market_aggregate_specs 声明的所有 source_col 和框架生成的 output_col（例如 market_pos_ratio）
  - market_feature_passthrough_cols 声明的额外特征列

  数据特征:
  - df 按 trade_date 升序排列（框架已在预处理区完成，AI 不要反向排序）
  - 通常包含回测窗口和框架准备的因果预热区；不要假定首行就是用户起始日
  - 停牌日、未上市日可能缺失（某些股票的 df 可能很短）
  - 价格复权与数据版本属于固定测量合同，策略不要自行重复复权

  使用建议:
  - 必需可选字段应通过 price_columns 请求；若仍缺列，应让本轮明确失败，不要静默换成不同因子
  - 可选字段可能存在 NaN，必须先定义 NaN 的业务语义，再选择保留、填充或屏蔽信号
  - volume=0 的可交易性由框架处理；策略可把它作为因果流动性条件，但不要实现成交过滤
  - pct_chg 可能与 close/pre_close 计算结果有微小差异（数据源精度问题）

生成规则:
- rolling()/shift()/pct_change() 之前必须保证数据已按 trade_date 升序排列；本模板已在
  trade_function() 和 build_market_features() 预处理区完成排序，AI 不要反向排序。
- AI 可自由选择任何指标、因子、统计方法、横截面特征、时序特征、阈值、模型或组合逻辑。
- 示例代码仅为示例，不是推荐上限或强制范式；signal_strength/entry_gate 都可删除、替换或不用。
- score 可以直接由规则、因子、模型输出或横截面特征生成，不需要先生成 signal_strength。
- score 是最终 TopN 排序列，只要求数值可排序，尺度自由；buy_threshold/sell_threshold 默认只作用于 0~1 的 signal_strength。
- 函数只约束返回格式：sort_spec 引用的列必须在 trade_function 返回 df 中存在且应为数值列；
  TopN 候选的排序列不允许 NaN，降序分数通常把无效值填为 -1e9，升序风险值填为 1e9。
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
  - 框架会拒绝排序列含 NaN 的买入候选，不要依赖 pandas 的 NaN 排序位置：
      df['score'] = df['score'].fillna(-1e9)  # 降序时填极小值
      df['risk'] = df['risk'].fillna(1e9)     # 升序时填极大值

  TopN 选股流程:
  1) 对每个交易日，收集所有 buy_signal_raw=1 的买入候选
  2) 按 sort_spec 排序（同时考虑多个字段）
  3) 取前 portfolio_num_j * portfolio_num_i 个进入待成交队列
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
  STRATEGY_META["sort_spec"] = ["mom_pct_rank"]  # 升序；最优值为 1 / 当日有效样本数
  # pct_rank = rank / count，取值 (0, 1]；rank=1 最优，不需要 "-" 前缀

  # 示例 4: 组合排序
  STRATEGY_META["sort_spec"] = ["-signal_strength", "-volume", "volatility"]
  # 先按 signal_strength 降序，相同则按 volume 降序，再相同则按 volatility 升序

  注意事项:
  - sort_spec 引用的列必须在 trade_function 返回的 df 中存在
  - 列必须是数值型（int/float），不能是 str/bool
  - 不要把 buy_cond/sell_cond 放入 sort_spec（它们是 bool，不是排序依据）
  - 横截面排名列（*_pct_rank）通常不加 "-"（1/count 最优，1.0 最差，升序）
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

工具快速参考:
- 默认迭代：python tools/codex_strategy.py backtest --module <generated.module> --start-time <date>
  --end-time <date> --n-jobs auto [同一组固定参数]
- 可选诊断：python tools/codex_strategy.py check --module <generated.module> --profile draft --json
- 按需能力：python tools/codex_strategy.py capabilities --id <capability> --json
- 模板/框架工程改动完成后：python tools/perf_smoke.py；若触及热路径或 panel，再运行 hotpath_smoke.py。

策略实现与迭代顺序（AI 参考）:
  1. 在第一次有效回测前固定目标和测量合同；选择是否需要市场特征、择时、板块和 panel 能力。
  2. 配置 STRATEGY_META。portfolio_num_j/portfolio_num_i 是测量合同的一部分，确定后不要在迭代中
     和策略逻辑一起漂移；TopN 由二者乘积推导。
  3. 自由编写 helper、指标、模型和 trade_function；editable 分区可用但不是强制结构。
  4. use_market_features=True 时，让 build_market_features 返回所有声明的 source 特征；框架负责
     横截面 rank/aggregate，trade_function 负责最终 score 和买卖条件。
  5. 确保 sort_spec 列、buy_cond/sell_cond 和 apply_guardrails 合同成立，直接运行目标 backtest。
  6. 先读 summary.json：无效则修复失败，未达标则继续修改，全部达标则立即停止。
  7. 不要为单轮创建 config.ini.ini、修改全局 config 或调用 main.py/multi_strategy_backtest.py；
     这些不是单策略默认迭代入口。

AI_SELF_CHECKLIST:
- STRATEGY_META["sort_spec"] 引用的列是否在 trade_function 返回 df 中存在？
- sort_spec 引用列是否为数值型，NaN 是否处理？
- buy_cond/sell_cond 是否与 df.index 对齐，并 fillna(False)？
- 是否出现 shift(-1)、负周期 pct_change、rolling(center=True) 或其它未来数据？
- 是否通过 bfill、全样本归一化/拟合或未按时间切分的模型间接使用未来信息？
- rolling/shift/pct_change 前是否按 trade_date 升序？
- 是否手写 direction/buy_signal_raw/sell_signal_raw/buy_signal/sell_signal/next_up_limit_ok？
- use_market_features=True 时，build_market_features 是否返回所有 feature_col？
- build_market_features 是否避免生成最终 score，并改用 mf_* 作为 rank 源或透传特征？
- buy_threshold/sell_threshold 是否只作用于 0~1 归一化信号列，而不是任意尺度 score？
- use_board_timing 或 require_board_member=True 时，board_index_codes 是否符合预期？
- required_fields 是否记录真实依赖，所有额外源字段是否同时写入 price_columns？
- panel hook 是否保持键、行数、顺序和 OHLCV，并在 Strategy 导出中正确接线？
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

错误 2: 在 trade_function 内重复读取和应用择时
❌ 错误写法:
    timing_ok = custom_read_and_align_index_data(df)
    buy_cond = entry_gate & (df['signal_strength'] >= 0.7) & timing_ok

✓ 正确写法:
    buy_cond = entry_gate & (df['signal_strength'] >= 0.7)
    # build_index_timing_signal 只生成指数 bool 信号，公共 adapter 和框架负责读取、对齐及过滤

说明: 择时只有框架信号阶段这一条执行路径；不要在策略内增加兼容、fallback 或第二次过滤。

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
    # 买入候选的 TopN 排序列含 NaN 时框架会拒绝本轮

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

import numpy as np
import pandas as pd

from strategies.api import (
    apply_guardrails,
    build_board_time_ok as build_board_time_ok_from_signal,
    build_index_time_ok,
    create_strategy_class,
    preprocess_ohlcv,
    resolve_declared_parameters,
)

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
# 可选复杂度备注（不限制 Codex 策略生产）
# AI_HOOK: STRATEGY_LIMITS
# Called by: 静态检查器读取；回测引擎不使用它决定交易。
# 默认留空。若人工实验需要，可填 max_indicators/max_conditions/max_rolling_window 等诊断阈值；
# 超过阈值只产生 warning，不影响回测，也不构成指标、函数、模型、文件长度或复杂度上限。
# ==========================================================
STRATEGY_LIMITS: dict[str, int] = {}

# ==========================================================
# 策略元信息（允许 AI 策略作者修改）
# AI_HOOK: STRATEGY_META
# Called by: 框架导入策略模块后立即读取。
# AI edits: 可修改组合仓位、排序字段、择时/板块/风控开关。
# Effect: 决定数据请求、TopN/排序、市场特征、择时/板块和组合风控。
# 作用：
# - 滚动组合维度：paper_trading_data.py 会生成 df_1_1, df_1_2, df_2_1... 共 num_j * num_i 个仓位
# 约束：
# - name 只用于日志和产物识别，不参与信号。
# - required_fields 是审计声明，不加载数据；额外源列必须同时加入 price_columns。
# - TopN 只由 portfolio_num_j * portfolio_num_i 推导，不要配置 top_n。
# - sort_spec 必填；必须在 trade_function 返回的 df 中存在且为可排序数值（越大越优先用 '-' 降序）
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
#   - pct_col: 框架生成的百分位列名，值为 rank/count；1/count = 最优，1.0 = 最差
#   - count_col: 框架生成的有效样本数列名（该日期非 NaN 的股票数量）
#   - ascending: 排序方向，False = 因子越大越好（降序排名），True = 因子越小越好（升序排名）
#
#   示例 1: 动量因子（越大越好）
#     {"feature_col": "mf_mom", "rank_col": "mom_rank",
#      "pct_col": "mom_pct_rank", "count_col": "mom_rank_count", "ascending": False}
#     → mf_mom 最大的股票 mom_rank=1, mom_pct_rank=1/mom_rank_count
#     → mf_mom 最小的股票 mom_rank=count, mom_pct_rank=1.0
#
#   示例 2: 波动率因子（越小越好）
#     {"feature_col": "mf_vol", "rank_col": "vol_rank",
#      "pct_col": "vol_pct_rank", "count_col": "vol_rank_count", "ascending": True}
#     → mf_vol 最小的股票 vol_rank=1, vol_pct_rank=1/vol_rank_count
#     → mf_vol 最大的股票 vol_rank=count, vol_pct_rank=1.0
#
#   trade_function 使用示例:
#     # 选动量前 20% 且波动率最低 50% 的股票；两项都是较小值更优
#     buy_cond = (df['mom_pct_rank'] <= 0.2) & (df['vol_pct_rank'] <= 0.5)
#     # 或者组合成 score
#     df['score'] = (1.0 - df['mom_pct_rank']) * 0.6 + (1.0 - df['vol_pct_rank']) * 0.4
#
#   注入时机: build_market_features 返回后、trade_function 调用前；panel signal 路径也会在
#   build_panel_signals 调用前完成同样的排名/聚合注入
#   注入列: feature_col + rank_col + pct_col + count_col + market_feature_passthrough_cols
#
# MARKET_AGGREGATE_SPECS 详细说明:
#   每个 spec 是一个字典，包含 source_col、output_col、agg。
#   支持 agg: mean, sum, median, count, min, max, std。
#   聚合先把 source_col 转为数值并忽略 NaN；count 统计非 NaN 行。宽度比例必须显式输出 0/1，
#   不能用 NaN 代表 False，否则 mean 的分母会缩小。
#   示例：计算全市场上涨占比和强势股占比
#     {"source_col": "mf_is_up", "output_col": "market_pos_ratio", "agg": "mean"}
#     {"source_col": "mf_is_strong", "output_col": "market_strong_ratio", "agg": "mean"}
#   build_market_features() 只负责返回 mf_is_up/mf_is_strong；框架负责跨股票聚合。
#
# MARKET_FEATURE_PASSTHROUGH_COLS 说明:
#   除了 rank 源 feature_col，还可以声明其它需要原样注入 trade_function 的列
#   示例: ["mf_trend_strength", "mf_liquidity_score"]
#   用途: 中间特征列，不需要 rank，但 trade_function 需要用它们组合 score 或条件
#   所有 source/output/passthrough 名称都应是策略派生列；trade_date、stock_code、OHLCV、标准
#   信号列、next_up_limit_ok 和 __...__ 内部列是保留字段，不得拿来做声明输出。
# ==========================================================
STRATEGY_META = {
    # 识别与数据合同。required_fields 只审计；price_columns 才请求额外源列。
    "name": "legacy_high_context_strategy",
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
    ],
    "price_columns": [],  # 例如 ["amount", "net_mf_amount"]；派生指标列不要写在这里

    # 高级合同版本和类型化参数。runtime_parameters 是本次运行唯一覆盖入口。
    "strategy_contract_version": "1.0",
    "strategy_parameter_specs": {
        "buy_threshold": {
            "type": "float",
            "default": 0.70,
            "min": 0.0,
            "max": 1.0,
            "description": "默认 0~1 signal_strength 的买入阈值",
        },
        "sell_threshold": {
            "type": "float",
            "default": 0.35,
            "min": 0.0,
            "max": 1.0,
            "description": "默认 0~1 signal_strength 的卖出阈值",
        },
    },
    "runtime_parameters": {},

    # 高级数据/横截面能力默认不声明；非空声明要求完整 panel 和相应 runtime provider。
    "auxiliary_data_specs": [],
    "reference_series_specs": [],
    "cross_section_transform_specs": [],

    # 当前标准 V1 执行路径只支持默认 TopN；非默认声明会在 preflight fail-closed。
    "position_policy": {},
    "portfolio_construction": {"mode": "top_n"},

    # 候选优先级和组合槽位。TopN = portfolio_num_j * portfolio_num_i = 10。
    "sort_spec": ["-score"],
    "portfolio_num_j": 5,  # 滚动主仓位数；正整数，第一次有效回测后应作为测量合同固定
    "portfolio_num_i": 2,  # 每个主仓位的子仓位数；正整数，与 j 的乘积同时决定 TopN

    # 单票源特征 -> 同日全市场 rank/aggregate -> 注入信号阶段。
    "use_market_features": False,  # True=启用 Market Feature Layer，先生成并注入市场特征/排名列
    "market_rank_specs": [],  # 可选横截面排名；示例: [{"feature_col": "mf_rank_score", "rank_col": "mf_rank", "pct_col": "mf_pct_rank", "count_col": "mf_rank_count", "ascending": False}]
    "market_aggregate_specs": [],  # 可选市场宽度/日级聚合；示例: [{"source_col": "mf_is_up", "output_col": "market_pos_ratio", "agg": "mean"}]
    "market_feature_passthrough_cols": [],  # build_market_features 中需要原样注入 trade_function 的额外特征列

    # 指数择时：False 完全跳过 hook；True 时 time_ok=False 只阻止新买入。
    "use_index_timing": False,  # 高级功能默认关闭；需要大盘过滤时再显式启用
    "index_code": "399006.SZ",  # 本长模板的 build_time_ok 直接读取；可替换为其它可用指数
    "index_timing_columns": ["trade_date", "close", "volume", "amount", "high", "low", "open"],

    # 板块择时和成分过滤互相独立；启用任一功能都应显式填写 board_index_codes。
    "use_board_timing": False,  # 高级功能默认关闭；需要板块指数择时时再显式启用
    "board_index_codes": [],  # 支持多个板块代码，逗号分隔字符串或列表；启用板块能力时不要留空
    "require_board_member": False,  # True=仅放行目标板块成分股；False=仅做显式板块集合的日级开关
    "board_timing_columns": ["trade_date", "close", "volume", "open", "high", "low"],

    "risk_control": {
        # 净值风控只缩放新敞口。阈值必须满足 0 <= nv_clear <= nv_danger <= nv_warn。
        "enable_nv": False,   # 净值风控开关
        "nv_warn": 0.9,       # 亏损 10% 触发 warning
        "nv_danger": 0.8,     # 亏损 20% 触发 danger
        "nv_clear": 0.5,      # 亏损 50% 触发 clear
        # [normal, warning, danger, clear]，四项都必须是有限非负敞口乘数；clear 不会主动清仓。
        "nv_ratios": [1.0, 0.8, 0.5, 0.3],

        # 回撤风控只缩放新敞口。阈值必须满足 lock_dd <= danger_dd <= warn_dd <= 0。
        "enable_dd": False,   # 回撤风控开关
        "warn_dd": -0.05,     # 回撤 5% 触发 warning
        "danger_dd": -0.08,   # 回撤 8% 触发 danger
        "lock_dd": -0.12,     # 回撤 12% 触发 lock
        # [normal, warning, danger, lock]；与净值风控同时启用时取更小的活动乘数。
        "dd_ratios": [1.0, 0.8, 0.5, 0.3],
    },
}

# 参数在模块加载时完成类型/范围校验；公式只读取解析结果，不保留第二套默认值。
PARAMETERS = resolve_declared_parameters(STRATEGY_META)

# ==========================================================
# 模板开关与修改提示
# - 指数/板块 hook 只生成纯 bool 信号，公共 timing adapter 负责读取、标准化和返回合同
# - 是否启用择时通过 STRATEGY_META["use_index_timing"] 控制
# - 风控通过 STRATEGY_META["risk_control"] 控制（enable_nv/enable_dd）
# - buy_threshold/sell_threshold 由 strategy_parameter_specs 声明，runtime_parameters 覆盖，PARAMETERS 消费
# - auxiliary/reference/cross-section/position/portfolio 字段是显式高级合同；没有运行前提时直接失败，不回退
# - 市场特征预计算层通过 STRATEGY_META["use_market_features"] 控制；启用后配置 market_rank_specs 或 market_aggregate_specs 并修改 build_market_features 的 market_features 区
# - use_market_features 不限制策略只能使用排名；它启用的是特征预计算/注入链路
# - build_market_features 只产出可注入特征、rank 源因子和 aggregate 源因子，建议使用 mf_* 前缀；最终 score/buy_cond/sell_cond 仍在 trade_function 中生成
# - use_market_features=False 时不要引用 market_rank/mf_rank/mom_rank/market_pos_ratio 等注入列，除非你在 trade_function 内自行生成
# - 指标、因子、模型和条件写法自由；模板只约束函数输出格式和回测语义
# - signal_strength/entry_gate 只是默认示例中的可选中间列，AI 可删除、替换或不用
# - score 可以跳过 signal_strength 直接生成；只要 sort_spec 引用列存在且为可排序数值即可
# - score 尺度自由，只用于 TopN 排序；buy_threshold/sell_threshold 默认只作用于 0~1 的 signal_strength
# - time_ok: bool，True=允许买入；仅影响 buy_cond
# - sort_spec 引用列: 必须提供对应字段、使用可排序数值，并消除买入候选行上的 NaN/inf
# - direction 和所有标准信号列都由 apply_guardrails 写入，策略逻辑不得直接赋值
# ==========================================================

# ==========================================================
# 指数择时函数（纯信号 hook + 公共读取/标准化 adapter）
# AI_HOOK: build_index_timing_signal / build_time_ok
# Called by: use_index_timing=True 时，框架在信号处理阶段调用 build_time_ok。
# Input: build_index_timing_signal 接收已标准化、按 trade_date 升序的指数日线。
# Must return: 纯信号 hook 返回与输入同索引的 bool-like Series；公共 adapter 返回 trade_date/time_ok。
# Effect: time_ok=False 的日期不允许新买入；不要在 trade_function 内重复应用。
# - index_code/index_timing_columns 在 STRATEGY_META 中集中声明，公共 adapter 负责读取和合同校验。
# - editable 区只负责因果择时公式；不要在 hook 内读配置、读文件、缓存或对齐个股日期。
# ==========================================================
def build_index_timing_signal(index_df: pd.DataFrame) -> pd.Series:
    """根据已经标准化的指数日线生成逐日买入许可。"""
    # AI_EDIT_TASK: timing_filter
    # 只根据指数历史/当日字段生成 bool 型 time_ok；不要使用未来数据。
    # <editable id="timing_filter">
    close = pd.to_numeric(index_df["close"], errors="raise")
    ma5 = close.rolling(5, min_periods=5).mean()
    ma60 = close.rolling(60, min_periods=60).mean()
    index_signal = ma5 > ma60
    # </editable>
    return index_signal.fillna(False).astype(bool)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    """通过公共 adapter 读取指数行情并返回 trade_date/time_ok。"""
    return build_index_time_ok(
        strategy_meta=STRATEGY_META,
        build_index_timing_signal=build_index_timing_signal,
        stock_code=stock_code,
    )


# ==========================================================
# 板块择时函数（纯信号 hook + 公共读取/标准化 adapter）
# AI_HOOK: build_board_timing_signal / build_board_time_ok
# Called by: use_board_timing=True 时，框架在信号处理阶段按 board_index_codes 调用。
# Input: build_board_timing_signal 接收已标准化、按 trade_date 升序的板块指数日线。
# Must return: 纯信号 hook 返回 bool-like Series；公共 adapter 返回 trade_date/time_ok/board_time_ok。
# Effect: 框架按日期/板块过滤买入；require_board_member 仍由框架独立执行。
# - board_index_codes 为空且启用板块择时/成分过滤时直接失败，不回退到全板块。
# ==========================================================
def build_board_timing_signal(board_df: pd.DataFrame) -> pd.Series:
    """根据已经标准化的板块指数日线生成逐日买入许可。"""
    # AI_EDIT_TASK: board_timing_filter
    # 只根据板块指数历史/当日字段生成 bool 型 board_time_ok；不要使用未来数据。
    # <editable id="board_timing_filter">
    close = pd.to_numeric(board_df["close"], errors="raise")
    ma5 = close.rolling(5, min_periods=5).mean()
    ma60 = close.rolling(60, min_periods=60).mean()
    board_signal = ma5 > ma60
    # </editable>
    return board_signal.fillna(False).astype(bool)


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    """通过公共 adapter 读取板块行情并返回标准择时列。"""
    return build_board_time_ok_from_signal(
        strategy_meta=STRATEGY_META,
        build_board_timing_signal=build_board_timing_signal,
        board_code=board_code,
    )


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
#        panel 路径也遵守同一声明，并在 build_panel_signals 前完成市场排名/聚合注入。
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
    df = preprocess_ohlcv(df.copy())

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
    - indicators/topn_features/timing/conditions 是推荐导航区，不是编辑权限边界。Codex 可以添加
      helper、函数、类、模型和导入，也可以整体重写示例逻辑。
    - 返回前必须生成 sort_spec 引用列和对齐的 buy_cond/sell_cond，并调用公共 apply_guardrails()。
    - 不得写 direction/buy_signal_raw/sell_signal_raw/buy_signal/sell_signal/next_up_limit_ok；具体
      execution policy 和组合状态由框架处理。
    - 优先向量化；必要的循环或模型允许使用，但要避免逐行 DataFrame 赋值和重复外部读取。
    """

    # ==========================================================
    # 0) 数据预处理（不要在此写策略逻辑）
    # ==========================================================
    df = preprocess_ohlcv(df.copy())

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

    # 指数择时、板块择时和板块成分过滤由框架在 raw intent 之后统一执行。
    # trade_function 不读取这些外部数据，也不保留第二套手工过滤路径。

    # ==========================================================
    # 2) 条件工作区：按策略自主决策，禁止使用未来数据
    # ==========================================================
    # AI_EDIT_TASK: conditions
    # 可自由生成辅助指标、门控和与 df.index 对齐的 buy_cond/sell_cond，并在末尾 fillna(False)。
    # 示例复用 signal_strength 阈值；AI 可替换为其它条件组合，但不要写标准信号列。
    # <editable id="conditions">
    # ======示例： 统一强度阈值 + 基础入场门控 ======
    buy_threshold = float(PARAMETERS["buy_threshold"])
    sell_threshold = float(PARAMETERS["sell_threshold"])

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

    # ==========================================================
    # === SIGNAL GUARDRAIL BOUNDARY ===
    # 3) 公共信号边界：可重构周边结构，但不能绕过或私自复制该 guardrail。
    # 本调用把 buy_cond/sell_cond 转成框架标准 raw intent，并校验 sort_spec 列。
    # 作用:
    #   - 严格校验条件类型/索引并写入标准 raw 信号列
    #   - 校验 sort_spec 需要的列
    #   - 涨跌停、停牌、无量和 next-bar 可交易性仍由回测引擎处理
    # ==========================================================
    df = apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    # === SIGNAL GUARDRAIL END ===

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

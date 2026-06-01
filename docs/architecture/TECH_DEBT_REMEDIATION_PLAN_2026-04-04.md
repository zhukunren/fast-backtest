# 技术债清理细化方案（2026-04-04）

本文件是 `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` 的配套细化文档，不替代当前生效主计划。

用途只有两个：

1. 把 2026-04-04 这轮“技术债清单”先做一遍审计，区分“真实存在 / 部分成立 / 已过时”。
2. 在“**不增加系统复杂度**、**默认性能余量紧张**”前提下，给出可以逐步落地的低风险执行顺序。

当前状态（2026-04-07）：

- 本轮低风险清债主线已完成尾扫并归档。
- 本文现同时承担两类角色：审计结论记录，以及这条低风险执行线的归档/延期清单。
- 后续若继续处理剩余大债，应另开新执行线，不再沿用本文继续做边际收益很低的微型提炼。
- `strategies/strategy_loader.py` 这条高风险小批次清债线已在静态 contract 边界处停线归档。
- 当前高风险主线已切换到 `ai/iteration_engine.py`，继续只做单文件内的候选校验/落盘/诊断编排收口，不新增 AI orchestration 层，不改变生成、回测、质量门槛或成功策略落盘语义。
- 剩余结构性技术债的正式处置方式，现统一收口到 `docs/architecture/STRUCTURAL_TECH_DEBT_HANDLING_GUIDELINES_2026-04-07.md`。
- 对于其中“必须等待替换窗口”的大债，具体实施方式见 `docs/architecture/REPLACEMENT_WINDOW_IMPLEMENTATION_GUIDELINES_2026-04-07.md`。
- 后续剩余更大债继续保留在计划里，但不再沿着 loader 继续扩职责，避免把静态校验、运行期行为与模板/验证流程重新耦合。

2026-05-04 补充执行记录：

- 固定回归入口新增 `gate` 组合，串起 debt-boundary tests、Pydantic audit smoke、perf smoke 与 hotpath smoke；`tools/ci_smoke.py` 默认接入该 gate。
- `tools/perf_smoke.py` 支持重复采样并用中位数比较，默认一次采样保持兼容；`tools/hotpath_smoke.py` 已补 `tools/hotpath_baseline.json`、`--update-baseline` 与 tolerance 比较。
- 新增 `tools/data_quality_audit.py`，用于显式数据质量审计，当前覆盖 offline smoke、local-source、trade-calendar、stock-basic、mysql-boundary-dry-run 与 price-cache-normalization。
- `data.mysql_support.clear_mysql_engine_cache` 已接入 runtime reset，MySQL engine cache 不再只能靠测试直接清字典；`mysql_engine_cache_snapshot()` / `mysql_config_diagnostics()` 提供不连接 DB 的脱敏诊断。
- `core/price_cache.py` 与 `core/shared_price_cache.py` 已共用 `core/price_frame_cache.py` 的代码规范化、日期切片和 normalized 标记 helper；两类缓存都暴露可诊断的 slice/available-codes 表面。

2026-06-01 补充执行记录：

- 结构边界清理已把 `core -> data/config` 反向依赖移除；数据访问职责落在 `data.timing_readers`、`data.shared_price_cache`、`data.market_data` 与 `data.market_panel`，`core` 不再静态或动态导入 `data/config`。
- 配置依赖型数据入口已收口为显式 `cfg` 关键字参数，且不再提供 `cfg=None` 默认值；`read_ohlcv_from_mysql()`、`read_daily_from_mysql()`、panel reader、benchmark enrichment、MySQL diagnostics、trade-calendar offset/cache、`get_all_stocks()` 等入口均由 `tests/test_import_boundaries.py::test_config_dependent_data_entrypoints_require_explicit_cfg` 冻结。
- `data` 层继续禁止 `config` 静态导入和 `get_config()` 调用；需要延迟加载配置的测试/工具必须显式传 `cfg=None, config_loader=...`，不能由数据层自行回退全局配置。
- 纯环境变量/default helper 仍可保留 `cfg=None`，例如 panel source/path/read-workers 解析函数；这些函数不触发配置加载，也不是数据源读取入口。
- timing/board 运行态缓存已由 `BacktestContext` 显式持有；仍保留的进程级 cache（如 MySQL engine cache、trade-calendar 默认 cache）必须接入 reset registry 或暴露独立 cache/state 参数。

---

## 1. 本轮硬约束

### 1.1 绝对前提

- 不新增框架层、manager 层、pipeline 层、container 层。
- 不为了“统一抽象”而把热路径重新包一层。
- 不把当前单文件主编排链拆成多级跳转。
- 不以牺牲启动时间、单次回测延迟、内存占用为代价换“结构更漂亮”。

### 1.2 默认性能假设

- 默认假设系统性能余量紧张。
- 任何清债动作都优先选择：
  - 删除重复代码；
  - 收口测试辅助；
  - 增加守卫测试；
  - 补文档与边界说明；
  - 在单文件内提炼私有 helper。
- 默认不做：
  - 全量接口抽象；
  - 跨模块重新分层；
  - 运行期额外代理对象；
  - 带额外序列化/拷贝成本的统一中间层。

### 1.3 判定规则

原始清单里的每一项按以下三类处理：

- `confirmed`：问题真实存在，且当前代码仍能看到。
- `partial`：问题方向基本对，但表述过时、文件路径不准，或风险比原描述小。
- `stale`：当前仓库里已经修过，或原描述已不再成立。

只有 `confirmed` / `partial` 才进入后续清理池；`stale` 只保留审计记录，不再立项。

---

## 2. 审计结论总览

### 2.1 真实需要继续管理的主线

以下主线确认存在，但其中测试侧主线已经完成首轮收口；后续只做增量约束，不再按“大批量清债”推进：

1. **测试环境变量管理仍需守住使用边界**
   - `tests_support.temporary_env()` 已落地，且会在默认情况下配套刷新配置缓存。
   - 后续只有“修改环境变量且依赖 `get_config()` 观测结果”的测试需要优先迁到该 helper；普通 `monkeypatch.setenv()` 不再视为债务。

2. **测试本地样本生成仍需区分 canonical 与异常路径**
   - `tests_support.build_price_frame()` / `write_local_market_dataset()` 已覆盖主要 OHLCV 与本地行情样本入口。
   - 完整 `prices/stock_basic/trade_calendar.csv` 正常样本应优先复用 helper；测试列别名、缺列和异常路径时保留手写最小 CSV 更清楚。

3. **部分运行时缓存仍是进程级全局状态**
   - `core/reset_registry.py`
   - `backtest/signal/board_cache.py`
   - `core/market_timing.py`
   - 这类全局状态并非马上要“架构重做”，但必须继续靠 reset 入口和守卫测试冻结边界。

4. **批量回测多进程/多线程分支依然复杂**
   - `backtest/engine_batch.py`
   - `backtest/engine_batch_worker.py`
   - 这是实债，但属于高风险区，不适合第一批直接动主执行链。

5. **AI 迭代引擎仍然过重**
   - `ai/iteration_engine.py` 仍是 700+ 行单文件编排。
   - 这是结构债，但当前不应为了拆文件而引入新的 AI orchestration 层。

6. **allocator / netvalue / signal 等核心模块仍然偏大**
   - `backtest/allocation/allocator.py`
   - `backtest/netvalue/positions.py`
   - `backtest/signal/processor.py`
   - 这类模块更适合继续采用“单文件 + 私有 helper + targeted regression”策略，而不是大拆包。

7. **文档与注释质量仍不均衡**
   - 中英文混杂、部分历史文档冗长、API docstring 密度不足，仍是真问题。

### 2.2 审计后需要降级或改写的问题

以下问题方向基本对，但原始描述需要改写：

- `config/app_config.py` 的 `_CONFIG_CACHE` 风险是“reload 语义与全局状态”，**不是**“无锁导致线程不安全”；当前已有 `_CONFIG_LOCK`。
- MySQL engine 不是“缺少连接池管理”，而是**显式固定为保守单连接池**（`pool_size=1`, `max_overflow=0`）；问题是策略保守、扩展性弱，不是完全没管。
- `pydantic_validate=0` 默认关闭仍是真实取舍，但 README / `docs/validation/pydantic.md` 与配置测试已经冻结“默认关闭、审计/CI/排障时显式开启”的当前口径。
- “价格缓存共享”路径写成了 `data/shared_price_cache.py`，当前真实实现位于 `core/shared_price_cache.py`。
- “trade_calendar 告警阈值硬编码”已不成立；当前阈值已走 `cfg.run.trade_calendar_missing_warn_ratio`。
- “config/sections.py 类型转换分散”已明显过时；当前真实 loader 已拆成 `sections_runtime/integrations/trading`。
- “core/logging.py 日志路径硬编码”已过时；当前路径优先走 `core.runtime_flags.get_tag_log_path()`。

### 2.3 已明显过时或不再单独立项的问题

以下项不再作为独立技术债立项：

- `data/shared_price_cache.py`：文件路径本身已不存在。
- `config/sections.py` 大量重复类型转换：已被前序批次拆散。
- `run.check_trade_calendar` 位于 `data/trade_calendar.py`：真实实现不在这里。
- `tests/test_basic.py` 每次运行都重新生成样本：当前文件内已有 `@lru_cache(maxsize=1)`，至少同一进程内不会重复生成。
- “测试环境变量管理”作为独立清债主线已过时：`temporary_env()` 已存在，后续只在配置缓存相关测试中增量采用。
- “测试本地样本生成重复”作为独立清债主线已过时：主要正常路径 helper 已存在，剩余手写 CSV 多数用于别名/异常路径，不应强行统一。

---

## 3. 原清单逐类审计

## 3.1 全局状态与缓存管理

- `config/app_config.py`：`resolved-2026-05-04`
  - 原 `_CONFIG_CACHE` / `_CONFIG_LOCK` 裸全局已收口为 `ConfigCache`，并提供 `create_config_cache()` / `config_cache_scope()` / `clear_config_cache()`。
  - 兼容入口 `get_config()` 保持不变，测试与嵌入场景可使用独立 cache 或临时 scope。

- `core/reset_registry.py`：`resolved-2026-05-04`
  - 原 `_RESET_CALLBACKS` / `_DEFAULTS_LOADED` / `_RESET_LOCK` 裸全局已收口为 `ResetRegistry`。
  - built-in reset callback 继续通过 `default=True` 注册；测试临时 callback 可清理，默认 callback 被覆盖后可恢复。

- `backtest/signal/board_cache.py`：`resolved-2026-05-04`
  - 原 `_BOARD_TIME_CACHE` 裸 dict 已收口为 `BoardTimeCache`，并提供 `create_board_time_cache()` / `get_board_time_cache_size()` / `clear_board_time_cache()`。
  - 默认 cache 仍接入 reset registry，且调用方可显式传入独立 cache。

- `core/market_timing.py`：`resolved-2026-05-04`
  - 原 `_INDEX_TIMING_CACHE` 裸 dict 已收口为 `IndexTimingCache`，并提供 `create_index_timing_cache()` / `get_timing_cache_size()` / `clear_timing_cache()`。
  - `apply_timing_filter()` 支持传入独立 timing cache，默认 cache 仍接入 reset registry。

- `web/library.py` / `web/backtest_runner.py`：`resolved-2026-05-04`
  - 原 `_progress` + `_lock` 裸全局已收口为 `web.progress_state.ProgressState`。
  - 后台线程启动、进度快照、完成态和异常回滚都通过 state object 方法完成；测试不再直接写模块级 progress dict。

## 3.2 并发与多进程问题

- `backtest/engine_batch.py` Joblib backend 动态切换：`confirmed`
  - `loky/threading/serial` 间存在多层 fallback。
  - 行为合理，但可读性和错误分支复杂度仍高。

- `backtest/engine_batch_worker.py` worker 初始化共享状态：`resolved-2026-05-04`
  - 原 `_BATCH_WORKER_PARAMS`、`_BATCH_WORKER_SHARED_PROXY`、`_BATCH_WORKER_STRATEGY_KEY` 多变量全局态已收口为单个 `_WORKER_RUNTIME: BatchWorkerRuntime | None`。
  - 仍保留进程 initializer 所需的 worker 进程内状态，但状态源已单点化，不再维护旧 `_BATCH_WORKER_*` 兼容镜像。

- “跨进程价格缓存与进程内缓存职责重叠”：`partial`
  - 真实文件是 `core/shared_price_cache.py` + `core/price_cache.py`。
  - 两者确有功能交叠，但定位并不相同：一个是共享帧缓存，一个是运行期读/规范化缓存。
  - 后续动作：先补文档说明，不急于合并实现。

## 3.3 AI 模块架构债务

- `ai/iteration_engine.py` 单文件过重：`confirmed`
  - 718 行单文件，仍同时承担候选生成、并行生成、回测、诊断、收尾写盘。

- `ai/strategy_generator.py::_fallback_direct_code`：`partial`
  - fallback 的确允许绕开 `<editable>` 模板结构。
  - 但生成链后面仍有安全/结构校验，因此“完全无安全约束”表述过重。
  - 后续动作：先补行为说明与测试，不急着删 fallback。

- `_candidate_temperature` 硬编码：`confirmed`
  - 当前策略温度分布仍写死在 `IterationEngine` 内。

- `ai/llm_client.py` 抽象泄漏：`partial`
  - 确有很薄的 `Protocol`，实现也高度相似。
  - 但当前耦合度还没高到必须再造 client framework；优先保持轻量。

## 3.4 数据加载与验证

- `data/mysql_support.py`：`partial`
  - 真实情况是“有 engine cache 和保守连接池配置”，不是“没有连接池管理”。
  - 这是运行策略保守，不是失控。

- `data/local_source.py` 与 MySQL 回退逻辑分散：`confirmed`
  - 本地 CSV / MySQL / trade calendar 的入口确有分散感。
  - 但这条线如果贸然抽公共层，容易带来循环依赖或额外转发层。

- `pydantic_validate=0` 默认关闭：`confirmed`
  - 这是性能优先下的显式取舍，不是 bug。
  - 需要在文档中明确风险与启用建议，而不是简单“改默认值”。

- `trade calendar` 完整性检查阈值硬编码：`stale`
  - 当前阈值已配置化。

## 3.5 分配器性能瓶颈

- `backtest/allocation/allocator.py` 体量大：`confirmed`
  - 940 行级别，仍属高复杂热路径。
  - 但前序批次已做过多轮 helper 收口，不能回退成新模块树。

- `_build_price_meta` 重复计算：`partial`
  - 当前已有 `price_meta_cache`，不是“每次都完全重算”。
  - 但 price meta 仍在热路径中，是继续优化候选点。

- `tqdm` 开销：`partial`
  - 存在，但目前只在特定可视路径打开，不是无条件热路径主耗时。

- `HardRuleConstraint` / `DiversifyConstraint` 重复调用：`confirmed`
  - 约束检查仍在热路径中，且是性能敏感区。
  - 但这条线只能做局部 fast path 收口，不能引入更通用规则引擎。

## 3.6 策略加载与验证

- `ALLOW_UNSAFE_STRATEGY_PATH=1`：`confirmed`
  - 外部路径豁免确实存在。
  - 这是明确保留的逃生口，不是短期删除项；需要继续清晰标注风险。

- `validate_strategy` 只做元信息校验：`confirmed`
  - 当前仍主要校验 `STRATEGY_META` 契约。
  - 行为级验证已放到 `strategy_validation` 协议，不应把加载器变重。

- `<editable>` 模板脆弱：`confirmed`
  - 现状依赖模板注释块约定，没有版本协商机制。
  - 但短期不宜引入模板版本框架。

## 3.7 测试基础设施

- 测试样本生成重复：`partial / downgraded`
  - `tests_support.build_price_frame()` 与 `write_local_market_dataset()` 已覆盖主要正常样本路径。
  - 剩余手写 `stock_basic.csv` / `trade_calendar.csv` 多数用于测试列别名、缺列和错误信息，不宜为了统一 helper 降低测试可读性。

- 环境变量污染：`partial / downgraded`
  - `tests_support.temporary_env()` 已提供 set/restore + config reload 边界。
  - 普通 `monkeypatch.setenv()` 自带 pytest 还原语义；只有依赖 `get_config()` cache 刷新的场景需要优先使用 `temporary_env()`。

- DB 依赖测试缺少 mock：`partial`
  - 部分链路已有离线 smoke 与本地样本，但数据库相关测试仍偏重。
  - 适合继续补离线样本，不做全局 fake DB 框架。

## 3.8 配置管理混乱

- `config.ini + config.local.ini + env` 三层覆盖复杂：`confirmed`
  - 这是真实复杂度，但短期不能靠换配置框架解决。

- `config/sections.py` 重复类型转换：`stale`
  - 旧问题基本已通过 loader split 缓解。

- 默认值硬编码分散：`confirmed`
  - 这类 `getattr(..., default)` 仍然存在。
  - 但短期只收口新增重复点，不搞“一次性默认值中心化重构”。

## 3.9 日志与诊断

- `core/logging.py` 路径硬编码：`stale`
  - 当前已走 `runtime_flags` + env 入口。

- diagnostics JSON 膨胀且缺少清理：`confirmed`
  - AI 迭代和诊断目录确实容易持续堆积。
  - 但短期应先加文档与清理约定，不加后台回收机制。

- repo-local 临时产物边界：`partial`
  - `output/`、`_pytest_tmp*/`、`web/strategy_library/` 已在 `.gitignore` 中排除。
  - `_codex_run/` 属于本地运行/审查 scratch 目录，现也明确加入 `.gitignore`；后续不引入常驻清理进程，只保留手动/命令式清理。

- 错误信息缺少上下文：`confirmed`
  - 仓库里仍能看到若干短字符串异常。
  - 适合在触达点顺手补上下文，不做统一异常中间层。

## 3.10 代码重复与抽象不足

- `backtest/signal/processor.py` 与 `backtest/portfolio_signals.py`：`partial`
  - 确有相近预处理逻辑，但两者职责并不完全重叠。
  - 不能为了去重强行抽一个更通用的大信号层。

- `backtest/netvalue/positions.py` 与 `backtest/netvalue/merge.py`：`confirmed`
  - 两边都较重，读起来仍有职责边界理解成本。

- 涨跌停/停牌检查重复：`confirmed`
  - allocator / broker / constraints 间仍存在同类规则分散。
  - 但这条线只能在不伤热路径的前提下局部收口。

## 3.11 文档与注释

- 架构文档过时：`partial`
  - 现在已经有 `docs/README.md` 与 `docs/architecture/README.md`，所以“完全缺索引”不成立。
  - 真实问题是历史长文仍多，且主/辅文档关系需要继续明确。

- 中英文混杂：`confirmed`
  - 现实存在，但这更像持续治理项，不是一次性重构项。

- API docstring 缺失：`confirmed`
  - 尤其在核心 helper 层仍不均衡。

## 3.12 性能优化遗留

- JIT 开关收益未系统量化：`partial`
  - JIT 已做懒加载，问题不在“完全没管”，而在“缺少专门 A/B 结论”。

- `.copy()` 内存开销：`confirmed`
  - 目前仍有大量显式 `.copy()`。
  - 但很多 copy 是语义防御，必须逐点审查，不能机械删除。

- `FAST_PIPELINE=0` 下 CSV I/O 偏重：`confirmed`
  - 这是运行模式差异下的真实成本点。
  - 但优先顺序低于主链正确性与热路径稳定性。

---

## 4. 执行策略：只走三条主线

## 4.1 主线 A：先清测试与文档债

当前状态：这条主线已经完成首轮系统性收口并归档。后续只接受具体测试污染、helper 漏用或文档漂移的点状修正，不再继续做全量测试迁移。

理由：

- 对运行时零风险。
- 能直接减少未来继续清债时的维护摩擦。
- 能立刻降低环境污染、样本生成重复和文档漂移。

纳入项：

- `tests_support/` 共享环境变量 helper
- `tests_support/` 本地样本写盘 helper
- 代表性测试改造
- 守卫测试补齐
- 详细清债文档与索引更新

## 4.2 主线 B：继续守住“全局状态但可控”的边界

理由：

- `reset_registry`、timing cache、board cache 短期不会消失。
- 真正合理的做法不是“把全局状态全改没”，而是：
  - 明确它们只是运行时/测试 fallback；
  - 保证 reset 可达；
  - 冻结不要继续向外扩散。

纳入项：

- 补 reset / cache 边界文档
- 补 targeted test
- 减少新调用方继续直连这些全局态

## 4.3 主线 C：高复杂运行时只做局部瘦身，不做大拆

理由：

- `engine_batch`、`iteration_engine`、`allocator`、`netvalue` 都是高风险区。
- 当前只能接受：
  - 单文件内私有 helper 收口；
  - 参数/错误路径整理；
  - 更清晰的测试与文档。

明确不做：

- 新 orchestration 层
- 通用缓存框架
- 统一规则引擎
- Repository / DI container

---

## 5. 分批执行计划

## Batch 1（立即执行）

目标：先把“后续清债自己的脚手架”收干净。

动作：

1. 新增详细清债文档并更新索引。
2. 完成 `tests_support/temporary_env` 与 `tests_support/write_local_market_dataset` 收口。
3. 改造代表性测试，替换手写 env restore / CSV 样板。
4. 补 `tests_support` helper 的最小单元测试。

完成标准：

- 不触碰生产热路径。
- 仅减少测试重复与环境污染面。
- targeted pytest 通过。

## Batch 2（低风险，可继续）

目标：继续清测试/文档侧的低风险债，不动主执行链语义。

候选：

- 把更多重复 `os.environ` 管理改用 `temporary_env`
- 把更多重复本地行情样本写盘改用 `write_local_market_dataset`
- 补 `tests_support/offline_smoke_support.py` 周边守卫

门槛：

- 只在测试侧动刀；
- 不引入测试基类/fixture 框架大迁移。

## Batch 3（中风险，需逐点判断）

目标：补运行时全局状态的边界守卫，但不做抽象升级。

候选：

- `reset_registry` 使用边界说明与测试补强
- `board_cache` / `market_timing` cache reset 行为继续冻结
- `web/library.py` 全局进度态补边界测试

门槛：

- 只补 guard / helper / 文档；
- 不引入新的状态容器或后台清理线程。

## Batch 4（高风险，默认 defer）

目标：只在有明确收益和 perf 证据时碰高复杂运行时模块。

候选：

- `engine_batch.py` fallback 分支继续瘦身
- `iteration_engine.py` 单文件内职责收口
- `allocator.py` / `positions.py` 局部可读性整理

门槛：

- 必须先有 targeted regression 清单；
- 触碰交易/净值语义时必须跑固定切片校验；
- 任何性能回归直接停止推进。

---

## 6. 当前明确 defer 的事项

以下事项本轮默认不做：

- 把所有全局 cache 改成统一缓存框架
- 把 MySQL / local source / trade calendar 统一到新 repository 层
- 把 AI client 抽成更完整 provider SDK 层
- 给策略模板系统引入版本协商框架
- 给 diagnostics / AI run 目录做后台自动清理
- 把 allocator / netvalue / signal 拆成更多子模块

原因都一样：

- 复杂度上升明显；
- 运行时收益不确定；
- 性能余量不足以支撑大范围重构试错。

---

## 7. 验证要求

默认验证：

```powershell
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

本轮如果只触碰测试辅助与文档，可缩小为 targeted pytest + 文档守卫测试。

如果后续触碰交易、净值、信号语义，必须追加：

```powershell
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

---

## 8. 本文档对应的首批落地范围

2026-04-04 首批默认只做：

- 文档索引补齐；
- `tests_support` helper 收口；
- 代表性测试改造；
- helper 守卫测试；
- 在主计划文档追加本批进度记录。

不做：

- 新运行时抽象；
- 新缓存层；
- 高风险数据源统一；
- 高风险多进程主链调整。

---

## 9. 当前进度

- `Batch 1` 已完成：
  - 新文档、索引与主计划进度日志已同步。
  - `tests_support` 的环境变量 helper / 本地样本 helper 已落地并接入代表性测试。
  - `tests_support.offline_smoke_support` 已补 Windows ACL 场景下的可写 tmp root 回退。
- `Batch 2` 已完成：
  - allocator / broker / signal / runtime guard 相关测试里的手写 `os.environ` restore 样板已继续收口到 `temporary_env()`。
  - `tests/` 中剩余直接 `os.environ` 改写已缩到极小范围，仅保留在 import-boundary 子进程脚本与 helper 自测断言中。
- `Batch 3` 已完成：
  - `core.runtime_reset.reset_runtime_state()` 的边界说明已补充：`clear_strategy_cache=False` 只会保留策略模块缓存，不会保留 timing / board / state-machine 等其余运行时全局缓存。
  - `tests/test_runtime_reset.py` 已新增运行时守卫，冻结两类口径：默认 reset 必须清空 `core.market_timing` / `backtest.signal.board_cache` 缓存；关闭 `clear_strategy_cache` 时仍必须清空这些缓存，但允许保留已加载策略模块对象。
- `Batch 4` 已完成：
  - `strategies/strategy_loader.py` 已补充路径安全边界说明：默认只接受项目内模块/文件路径；项目外文件路径必须显式设置 `ALLOW_UNSAFE_STRATEGY_PATH=1` 才能放行。
  - `tests/test_strategy_loader_contract.py` 已补充两类守卫：默认情况下外部路径必须拒绝；显式 opt-in 后才允许加载，并保留 warning 以提示正在绕过默认边界。
- `Batch 5` 已完成：
  - `web/progress_state.py` 的快照逻辑已补充“脱离 live state”的边界：轮询方拿到的 `results` 列表及其中的结果字典不再直接共享后台线程中的可变对象。
  - `web/tests/test_library_regressions.py` 已补充两类守卫：`web.library.get_progress()` 返回值不得反向污染内部 `_progress`；后台线程启动失败时必须恢复 idle 进度态，避免卡死在 `running=True`。
- `Batch 6` 已完成：
  - `strategies/strategy_loader.validate_strategy()` 已补边界说明：加载器只校验静态 `STRATEGY_META` 契约，不会执行 `trade_function()` 做行为级验证。
  - `tests/test_strategy_loader_contract.py` 已新增守卫：`load_strategy()` 对合法策略模块做加载时，不得因为 contract 校验而提前执行 `trade_function()`；行为级验证继续留在专门的 strategy validation 流程。
- `Batch 7` 已完成：
  - `tests/test_config_sections.py` 已补 `pydantic_validate` / `pydantic_validate_sample` 的默认值与环境覆盖守卫，冻结“默认关闭、按需开启”的配置口径。
  - `README.md` 与 `docs/validation/pydantic.md` 已补充使用说明：默认关闭是显式性能取舍，推荐仅在数据接入排查、离线审计、CI 守卫与疑难脏数据复现时临时开启。
- `Batch 8` 已完成：
  - `data/mysql_support.py` 已补边界说明：当前不是“没有连接池管理”，而是显式采用保守单连接池（`pool_size=1`, `max_overflow=0`）与 URL 级 engine cache。
  - `tests/test_mysql_support.py` 已补守卫，冻结两类行为：同 URL 复用同一 engine 且保留保守 pool 参数；发生 `access denied` 时允许回退到本地配置，并把成功的 fallback engine 缓存到 fallback URL。
- `Batch 9` 已完成：
  - `tests/test_app_config.py` 已补配置覆盖优先级守卫，冻结 `config.ini < config.local.ini < env` 这条既有配置口径。
  - `README.md` 已补一行速查说明，明确建议的配置放置方式：团队默认值放 `config.ini`，本机覆盖放 `config.local.ini`，命令级强制覆盖再用环境变量。
- `Batch 10` 已完成：
  - `data/local_source.py` 与 `data/trade_calendar.py` 已补边界说明：`LOCAL_DATA_DIR/SAMPLE_DATA_DIR` 解析 helper 保留轻量重复实现，不跨模块抽共享层，以避免额外耦合。
  - `tests/test_local_data_roots.py` 已补守卫，冻结两处 helper 的共同口径：`LOCAL_DATA_DIR` 优先于 `SAMPLE_DATA_DIR`，且都会返回 `Path.resolve()` 后的绝对路径。
- `Batch 11` 已完成：
  - `data/trade_calendar.py` 已补本地 CSV 回退说明：当启用本地数据目录时，会优先读取 `trade_calendar.csv`，并接受 `cal_date` / `trade_date` / `date` 三种日期列名。
  - `tests/test_trade_calendar_local.py` 已补守卫，冻结两类边界：本地 `trade_calendar.csv` 会稳定排序；缺少受支持日期列时必须带路径抛出 `DataValidationError`。
- `Batch 12` 已完成：
  - `tests/test_web_session_exports.py` 已补 `web.backtest_runner` 的运行态守卫，补齐与 `web.library` 同类的全局进度边界覆盖。
  - 新增覆盖三类行为：并发启动时只能有一个请求成功；`get_progress()` 返回值不得反向污染内部 `_progress`；后台线程启动失败时必须恢复 idle 状态。
- `Batch 13` 已完成：
  - `config/app_config.py` 已补边界说明：`get_config()` 返回的是进程级配置快照，环境变量或文件变更只有在 `reload=True` 时才会重新观察到。
  - `tests/test_app_config.py` 已新增守卫：首次缓存后直接变更环境变量，不会影响已缓存配置；只有 `get_config(reload=True)` 才会刷新为新值。
- `Batch 14` 已完成：
  - `data/mysql_support.py` 已补 fallback 触发边界说明：只有明确的认证失败才会走本地配置回退，其余 SQLAlchemy 错误应直接带上下文失败。
  - `tests/test_mysql_support.py` 已新增守卫：非认证类 SQLAlchemy 错误不得误触发 fallback，并且异常消息必须保留 `db/url` 与原始错误上下文。
- `Batch 15` 已完成：
  - `backtest/engine_batch_worker.py` 已补 worker 初始化边界说明：共享价格缓存代理按 shared-cache signature 复用，而策略/运行时状态仍由 `_ensure_batch_worker_runtime()` 重新解析。
  - `tests/test_batch_session_cache.py` 已新增守卫：shared-cache signature 不变时复用同一 `_WorkerSharedPriceCacheProxy`；signature 改变时必须重建 proxy，避免跨批次错误共享 worker 侧缓存壳。
- `Batch 16` 已完成：
  - `core/market_timing.py` 已补 timing cache key 边界说明：默认 cache 只按 timing builder + 回测窗口划分；只有显式设置 `_timing_cache_by_stock=True` 的 builder 才会按股票分 cache。
  - `tests/test_market_timing.py` 已补双向守卫：默认情况下不同股票会复用同一 timing cache；显式 opt-in 后才允许按股票拆分 cache。
- `Batch 17` 已完成：
  - `data/local_source.py` 已补本地价格文件解析顺序说明：优先 `prices/<symbol>.csv`，其次根目录，再回退到下划线别名。
  - `tests/test_local_source.py` 已补守卫，冻结两类边界：候选路径选择顺序稳定；缺少点号文件名时允许回退到历史下划线别名。
- `Batch 18` 已完成：
  - `backtest/signal/board_cache.py` 已补缓存键边界说明：board timing cache 默认按“builder callable identity + board code”隔离，避免不同策略静默共享板块 timing 结果。
  - `tests/test_market_timing.py` 已补守卫：同一 builder + board code 会复用 cache；不同 builder 即使 board code 相同也不得共享 cache。
- `Batch 19` 已完成：
  - `backtest/engine_batch_worker.py` 已补 runtime 切换边界说明：当策略模块或回测窗口变化时，worker 必须先 reset 旧 runtime，再解析下一轮策略状态。
  - `tests/test_batch_session_cache.py` 已补守卫：strategy 模块变化与 window 变化都会触发 `reset_all(strategy=<old_strategy>, clear_strategy_cache=True)`，确保 worker 级全局状态不会跨逻辑批次泄漏。
- `Batch 20` 已完成：
  - `data/market_data.py` 已补 THS 指数本地 CSV 回退说明：本地回退支持 `ts_code` / `stock_code -> ths_index_code` 归一化，以及 `vol -> volume` 的显式请求映射。
  - `tests/test_thsindex_local_source.py` 已补守卫：本地 THS 指数 CSV 会稳定排序，并能把 `stock_code` / `ts_code` 统一归一到 `ths_index_code`，同时支持 `vol` 别名回填 `volume`。
- `Batch 21` 已完成：
  - `data/market_data.py` 已补 OHLCV 列候选回退说明：优先 `stock_name + volume`，必要时再回退到 `vol` 或去掉 `stock_name`，以兼容旧表结构。
  - `tests/test_read_ohlcv_fallback.py` 已补守卫：缺少 `stock_name` 时会按既定顺序回退；只有 `vol` 可用时会把它回填为 `volume`，且保留兼容输出列。
- `Batch 22` 已完成：
  - `data/market_data.py` 已把 OHLCV 收尾列整理收口到同一个私有 helper，避免本地 CSV 与 MySQL 回退路径各自维护一份 `stock_name` / `volume` / `vol` 兼容逻辑。
  - `tests/test_read_ohlcv_fallback.py` 已补本地数据守卫：本地 CSV 只有 `vol` 时仍会稳定补出 `volume`，且保留 `stock_name -> volume -> vol` 的输出列顺序。
- `Batch 23` 已完成：
  - `data/market_data.py` 已补批量 OHLCV 预加载说明：空白代码和重复代码会在归一化后直接跳过，避免批量预读重复命中同一只股票。
  - 已新增 `tests/test_preload_ohlcv_frames.py`，冻结两类边界：空白/重复代码不会重复触发读取；`allow_missing=False` 时遇到缺行情会立即抛错而不是悄悄跳过。
- `Batch 24` 已完成：
  - `data/local_source.py` 已把本地 CSV 列请求规范化收口到同一个私有 helper，避免 `usecols` 预筛选和最终输出选择各自维护一份 `ts_code/stock_code`、`vol/volume` 别名逻辑。
  - `tests/test_local_source.py` 已补守卫：重复别名请求会稳定收口成 `trade_date + close + volume + stock_code` 的规范输出列，不再依赖两段重复循环碰巧保持一致。
- `Batch 25` 已完成：
  - `data/market_data.py` 已把 THS 指数列请求规范化收口到单点 helper，统一 `ths_index_code/ts_code/stock_code` 与 `volume/vol` 的别名映射，避免本地选择与 MySQL 候选链各自维护一套规则。
  - `tests/test_read_thsindex_fallback.py` 已补 MySQL 回退守卫：`vol` 成功时会回填为规范 `volume` 输出；只有 `volume` 和 `vol` 都缺失时，才按既定顺序降级为不返回成交量列。
- `Batch 26` 已完成：
  - `backtest/engine_batch_support.py` 已把 `JOBLIB_BACKEND` 环境变量归一化收口到单点 helper，避免 `engine_batch.py` 在主执行链里继续内联维护空值/非法值回退规则。
  - `tests/test_batch_session_cache.py` 已补守卫：空值/非法值会稳定回退到 `loky`；共享 price cache 场景下，非法 backend 环境变量不会把批量回测带偏到非预期后端。
- `Batch 27` 已完成：
  - `backtest/engine_one_stock_data.py` 已把交易日历缺口告警阈值解析收口到单点 helper，避免主检查函数继续内联维护“空值回默认阈值”的兼容规则。
  - 已新增 `tests/test_trade_calendar_gap_logging.py`，冻结两类边界：空阈值仍回退默认常量；显式覆盖阈值时，只有缺口比例达到阈值才输出 `[CALENDAR_GAP]` 告警。
- `Batch 28` 已完成：
  - `data/trade_calendar.py` 已把本地 `trade_calendar.csv` 规范化收口到单点 helper，避免日期列别名解析、日期转换和稳定排序继续内联堆在 `get_trade_calendar()` 里。
  - `tests/test_trade_calendar_local.py` 已补 `date` 别名守卫：本地交易日历支持 `date -> cal_date` 归一化，并保持稳定排序输出。
- `Batch 29` 已完成：
  - `data/universe_utils.py` 已把本地 `stock_basic.csv` 规范化收口到单点 helper，统一 `ts_code -> stock_code`、`name -> stock_name` 的别名归一化与缺列报错。
  - 已新增 `tests/test_stock_basic_local.py`，冻结两类边界：本地股票列表支持 `ts_code/name` 历史列名；缺少归一化后的关键列时会稳定抛出校验错误。
- `Batch 30` 已完成：
  - `data/universe_utils.py` 已把 `select_time()` 的边界日期解析收口到单点 helper，避免时间切片函数继续内联维护边界解析规则。
  - 已新增 `tests/test_select_time_contract.py`，冻结三类边界：`YYYYMMDD`/`Timestamp` 边界解析、`yy/mm/dd` 交易日字符串切片兼容、非法边界或缺少 `trade_date` 时的稳定报错。
- `Batch 31` 已完成：
  - `backtest/engine_batch_support.py` 已把 ST 股票名判定收口到单点 helper，避免注册 ST 代码与 `exclude_st` 过滤继续各自维护一份相同正则逻辑。
  - 已新增 `tests/test_engine_batch_support.py`，冻结两类边界：行业映射会规范化代码、过滤空白并保留首个重复值；批量股票池构建会先注册 ST 代码，再按 `exclude_bj` / `exclude_st` / `universe_prefixes` 组合过滤。
- `Batch 32` 已完成：
  - `backtest/engine_batch_support.py` 已把 price cache 覆盖检查统一改为大小写无关的股票代码规范化，避免 `price_cache` 键大小写与股票池代码大小写不一致时被误判为“未覆盖”。
  - `tests/test_engine_batch_support.py` 已补守卫：映射缓存与 signature 缓存都会统一归一到大写股票代码；threading backend 的覆盖检查对大小写不敏感。
- `Batch 33` 已完成：
  - `data/market_data.py` 已把 `read_daily_from_mysql()` 的请求列规范化收口到单点 helper，统一 `stock_code -> ts_code` 的别名映射、`trade_date` 自动补入和大小写无关去重。
  - 已新增 `tests/test_read_daily_aliases.py`，冻结两类边界：缺少 `trade_date` 时会自动补入查询列；重复 `stock_code` 别名请求只会查询一次 `ts_code`，且结果会稳定回填为 `stock_code` 输出列。
- `Batch 34` 已完成：
  - `backtest/engine_one_stock_data.py` 已把单票读取的 symbol type 候选判定收口到单点 helper，避免 `_read_price_df()` 继续内联维护“何时尝试 index 回退”的分支规则。
  - 已新增 `tests/test_engine_one_stock_data_contract.py`，冻结三类边界：指数代码启发式判定、单票读取的 symbol type 候选顺序，以及缺行情错误 hint 的稳定识别语义。
- `Batch 35` 已完成：
  - `data/trade_calendar.py` 已把 offset clamp 告警文本收口到单点 helper，避免 `compute_trade_date_offset()` 继续内联拼接告警字符串。
  - 已新增 `tests/test_trade_calendar_offsets.py`，冻结五类边界：日期解析兼容输入、`offset_days<=0` 的原样返回、超出交易日历且未允许 clamp 的报错、允许 clamp 且开启日志时只告警一次、关闭日志时不输出告警。
- `Batch 36` 已完成：
  - `data/market_data.py` 已把 THS 指数成分股表名映射收口到单点 helper，避免 `read_thsindex_member_from_mysql()` 继续内联维护 `lower() + replace('.', '_')` 的表名规则。
  - 已新增 `tests/test_thsindex_member_contract.py`，冻结三类边界：表名映射规则、成功路径下的信息模式探测与查询表名、缺表时的 `TableNotFoundError` 文案。
- `Batch 37` 已完成：
  - `data/mysql_support.py` 已把“主凭据与回退凭据是否相同”的判断收口到单点 helper，避免 `_get_mysql_engine()` 继续内联维护用户名/密码逐项比较逻辑。
  - `tests/test_mysql_support.py` 已补两类守卫：凭据比较 helper 的真假边界；本地文件凭据与主凭据相同的场景下，不会再次尝试 fallback engine。
- `Batch 38` 已完成：
  - `data/market_data.py` 已把 THS 指数日线 MySQL 列候选链收口到单点 helper，避免 `read_thsindex_daily_from_mysql()` 继续内联维护“规范列 -> `vol` 回退 -> 去掉成交量”的候选顺序。
  - `data/market_data.py` 同步提取大小写无关列去重 helper，复用到 daily/THS 两条列规范化路径，减少重复循环但不增加额外抽象层。
  - `tests/test_read_thsindex_fallback.py` 已补守卫：候选链顺序会稳定保持为 `trade_date + ts_code + close + volume -> vol -> 无成交量`；全列读取请求只返回单个 `None` 候选，不会凭空扩展 MySQL 回退链。
- `Batch 39` 已完成：
  - `data/mysql_support.py` 已修正 `_format_sa_error()` 的空 `orig` / 缺失 `orig` 兜底逻辑，避免错误格式化在边界场景下返回字符串 `"None"`，从而丢失真实异常信息。
  - `tests/test_mysql_support.py` 已补守卫：`_format_sa_error()` 会优先使用 `orig`，但在 `orig` 为空或缺失时稳定回退到 `str(exc)`；`_is_access_denied()` 继续保持大小写无关的认证失败识别。
- `Batch 40` 已完成：
  - `data/market_data.py` 已复用 `data/mysql_support.py` 的 `_format_sa_error()`，把 daily/THS 两条 MySQL 读取路径上的 SQLAlchemy 错误格式化收口到同一个 helper，去掉重复且不一致的内联 `orig` 提取逻辑。
  - `tests/test_read_daily_aliases.py` 已补守卫：当 `SQLAlchemyError` 不携带 `orig` 时，`read_daily_from_mysql()` 仍会保留真实异常文案，不再把 `err=None` 写进上层 `DataSourceError`。
- `Batch 41` 已完成：
  - `backtest/engine_batch_support.py` 已把 `_resolve_parallel_backend()` 对非法 backend 名称的归一化收口到 helper 内部，避免 helper 语义依赖调用方先做环境变量归一化。
  - `tests/test_engine_batch_support.py` 已补守卫：只有不支持 `slice_df()` 的缓存对象才强制 thread backend；非法 backend 名称稳定回退到 `loky`；不安全的 `threading` 配置会继续显式降级为 `serial`。
- `Batch 42` 已完成：
  - `data/market_data.py` 已把 THS 指数日线 MySQL 的表名候选链收口到 `_ths_index_daily_table_candidates()`，避免原始表名与下划线回退表名规则继续内联散落在读取函数里。
  - `tests/test_read_thsindex_fallback.py` 已补守卫：带点号代码稳定生成 `[原始名, 下划线名]` 候选顺序；本身已是下划线格式时不会产生重复候选。
- `Batch 43` 已完成：
  - `backtest/engine_batch_support.py` 已让 `_load_stock_industry_map()` 在 `stock_code_list` 为空时直接短路返回，避免行业分组开启但股票池为空时仍去加载整张股票列表。
  - `tests/test_engine_batch_support.py` 已补守卫：空股票池 + `universe_df=None` 时不会访问 `get_all_stocks()`，直接返回空映射。
- `Batch 44` 已完成：
  - `data/market_data.py` 已把 MySQL 日线结果的 `trade_date` 解析、NaT 校验、稳定排序与索引重置收口到 `_normalize_mysql_trade_date_frame()`，避免 daily/THS 两条读取路径继续维护同一段重复逻辑。
  - `tests/test_read_daily_aliases.py` 已补守卫：当 MySQL 返回乱序日期且索引不是 `RangeIndex` 时，`read_daily_from_mysql()` 会稳定按 `trade_date` 升序重排并重置索引。
- `Batch 45` 已完成：
  - `backtest/engine_batch_support.py` 已把“股票代码规范化并过滤空值”的重复循环收口到 `_normalized_nonempty_stock_codes()`，复用到行业映射过滤、ST 注册和 threading 覆盖检查三条路径。
  - `tests/test_engine_batch_support.py` 已补守卫：helper 会保持顺序、过滤空白并统一大写，避免三处分支再各自维护一份字符串归一化细节。
- `Batch 46` 已完成：
  - `data/market_data.py` 已把 daily/THS 两条 MySQL 读取路径共用的时间窗 SQL 条件拼装收口到 `_build_trade_date_where_clause()`，避免继续分别内联维护 `start_date>=` / `end_date<next_day` 规则。
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会稳定生成“起始日含当日、结束日按次日排他”的 SQL 条件与参数，固定 `20240131 -> end_excl=20240201` 的边界。
- `Batch 47` 已完成：
  - `data/market_data.py` 已把 `vol -> volume` 的列别名提升收口到 `_promote_volume_alias_column()`，复用到 daily 读取、THS 指数读取和 OHLCV 收尾三条路径。
  - `tests/test_read_daily_aliases.py` 已补守卫：当 daily MySQL 只返回 `vol` 时，读取结果会稳定补出 `volume`，同时保留原始 `vol` 列。
- `Batch 48` 已完成：
  - `backtest/engine_batch_support.py` 已把 price cache 覆盖检查里“映射缓存键收集”和“signature 条目收集”分别收口到 `_mapping_price_cache_codes()` 与 `_signature_price_cache_codes()`，避免 `_available_price_cache_codes()` 继续内联维护两段不同的遍历容错逻辑。
  - `tests/test_engine_batch_support.py` 已补守卫：映射缓存会跳过 `None` value 并在 `items()` 异常时返回 `None`；signature 缓存会接受 tuple 条目并在遇到畸形条目时稳定返回 `None`。
- `Batch 49` 已完成：
  - `data/market_data.py` 已把 OHLCV MySQL 读取时的探测列序列收口到 `_build_ohlcv_mysql_probe_columns()`，避免 `read_ohlcv_from_mysql()` 继续内联维护 `stock_name` 与 `volume/vol` 的探测顺序。
  - `tests/test_read_ohlcv_fallback.py` 已补守卫：helper 会稳定生成四步探测序列，固定 `stock_name` 与 `volume/vol` 的优先级。
- `Batch 50` 已完成：
  - `data/market_data.py` 已把批量预加载中“去空白 + 去重 + 保持首次出现顺序”的股票代码遍历收口到 `_iter_unique_nonempty_symbol_codes()`，避免 `preload_ohlcv_frames()` 继续内联维护这段标准化逻辑。
  - `tests/test_preload_ohlcv_frames.py` 已补守卫：helper 会稳定保留首个出现顺序，并过滤空白与重复代码。
- `Batch 51` 已完成：
  - `data/market_data.py` 已把 daily/THS 两条 MySQL 读取路径共用的列 SQL 拼装收口到 `_quoted_column_list_sql()`，避免继续在两处重复维护列顺序与 SQL identifier quoting 的 join 逻辑。
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会稳定保留请求列顺序并生成 `` `trade_date`, `close`, `ts_code` `` 这种规范 SQL 片段。
- `Batch 52` 已完成：
  - `backtest/engine_batch_support.py` 已把 threading backend 的覆盖提示正文收口到 `_thread_backend_coverage_message()`，避免 guard 函数继续同时维护“缺缓存 / 覆盖不足 / 无法证明覆盖”三类分支文案。
  - `tests/test_engine_batch_support.py` 已补守卫：部分覆盖时会稳定输出去重排序后的 sample；缺少 `price_cache` 或缓存类型不可证明时会返回固定提示文案。
- `Batch 53` 已完成：
  - `data/market_data.py` 已把 MySQL 缺表/缺列匹配和“是否属于列缺失校验错误”的判断收口到 `_is_mysql_table_missing_error()`、`_is_mysql_unknown_column_error()`、`_is_missing_column_validation_error()`，避免 daily/THS/OHLCV 三条路径继续重复维护同一组字符串匹配规则。
  - `tests/test_read_daily_aliases.py` 已补守卫：缺表/缺列错误会稳定命中大小写兼容的匹配规则；列缺失校验 helper 会接受“查询列不存在”和“行情缺少列”两类文案，但不会误吞其他校验错误。
- `Batch 54` 已完成：
  - `data/market_data.py` 已把 THS 指数日线读取完成前的收尾逻辑收口到 `_finalize_ths_index_daily_frame()`，统一 code 归一化、`vol -> volume` 提升与最终列选择。
  - `tests/test_read_thsindex_fallback.py` 已补守卫：helper 会稳定把 `ts_code + vol` 输入收口成 `ths_index_code + volume` 输出。
- `Batch 55` 已完成：
  - `backtest/engine_batch_support.py` 已在 `build_backtest_universe_df()` 中复用同一份 `st_mask`，避免股票池同时需要 ST 注册与 `exclude_st` 过滤时重复执行一次相同的 ST 正则匹配。
  - `tests/test_engine_batch_support.py` 已补守卫：当 `stock_name` 存在且开启 `exclude_st` 时，`_st_stock_mask()` 只调用一次，同时过滤结果保持不变。
- `Batch 56` 已完成：
  - `backtest/engine_batch_support.py` 已在 `build_backtest_universe_df()` 中复用同一份 `stock_code` 字符串序列，避免 `exclude_bj` 与 `universe_prefixes` 两个过滤分支在热路径里重复执行 `astype(str)`。
  - `tests/test_engine_batch_support.py` 已补守卫：当同时启用北交所过滤与前缀过滤时，`stock_code` 列只做一次字符串转换，同时过滤结果保持不变。
- `Batch 57` 已完成：
  - `data/market_data.py` 已把 MySQL 读取路径共用的“engine 缺失”与“查询结果为空”报文收口到 `_missing_mysql_engine_message()` 与 `_empty_mysql_result_message()`，避免 daily / THS daily / THS member 三条路径继续散落维护相同上下文字段。
  - `tests/test_read_daily_aliases.py` 已补守卫：缺少 engine 时会稳定保留 `symbol_code` 标签；空结果报文 helper 会稳定保留 `db/table/code_label/start_date/end_date` 上下文。
- `Batch 58` 已完成：
  - `data/market_data.py` 已把 daily / THS daily 两条 MySQL 读取路径共用的 `SELECT ... FROM ... WHERE ...` 拼装收口到 `_build_mysql_select_query()`，避免继续在主流程和内部闭包中重复维护相同的 SQL 片段拼接。
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会在无筛选条件时只生成基础 `SELECT`，有时间窗条件时稳定按原顺序追加 `WHERE ... AND ...`。
- `Batch 59` 已完成：
  - `data/market_data.py` 已把 daily / THS daily / OHLCV 三条本地数据读取路径共用的 `LOCAL_DATA_DIR` 解析与 `_read_local_daily()` 调用收口到 `_try_read_local_market_daily()`，避免继续在三个主流程里重复维护相同的本地读取入口。
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 在未配置本地目录时会稳定返回 `None`；配置本地目录后会原样转发 `symbol_code/start_date/end_date/columns`。
- `Batch 60` 已完成：
  - `backtest/engine_batch_support.py` 已让 `build_backtest_universe_df()` 在注册 ST 股票代码时直接把 `stock_code` 列切片传给 `_normalized_nonempty_stock_codes()`，避免热路径先 `.tolist()` 再二次遍历的中间列表分配。
  - `tests/test_engine_batch_support.py` 已补守卫：ST 注册路径会直接接收 `pd.Series` 输入，注册结果保持不变。
- `Batch 61` 已完成：
  - `data/market_data.py` 已把 daily / THS daily 两条 MySQL 读取路径共用的“请求列 -> `wanted_cols + cols_sql`”解析收口到 `_resolve_mysql_select_columns()`，避免继续在主流程和 THS 内部回退循环里重复维护同一段列解析逻辑。
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 对 `None` 会稳定回退到 `*`，对显式列列表会保持去重后的列顺序并生成一致的 SQL 片段。
- `Batch 62` 已完成：
  - `data/market_data.py` 已把 daily / THS daily / THS member 三条 MySQL 读取路径共用的 engine 获取与空 engine 失败逻辑收口到 `_require_mysql_engine()`，避免继续在三处重复维护同一段 `_get_mysql_engine() + DataSourceError` 分支。
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 在 engine 存在时会原样返回，在缺失时会稳定保留 `db/code_label/code_value` 上下文。
- `Batch 63` 已完成：
  - `data/market_data.py` 已把 daily / THS daily 两条 MySQL 读取路径共用的 SQLAlchemy 错误分类与上抛逻辑收口到 `_raise_mysql_query_error()`，避免继续在两处分别维护“缺表 / 缺列 / 通用查询失败”的分支。
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会稳定把缺表映射成 `FileNotFoundError`、把缺列映射成 `DataValidationError`，并在通用失败时保留 `db/table/code_label/err` 上下文。
- `Batch 64` 已完成：
  - `data/market_data.py` 已把 daily / THS 请求列规范化共用的 `trade_date` 自动补入逻辑收口到 `_ensure_trade_date_requested()`，避免两条列规范化路径继续分别维护同一段“缺少 trade_date 时插到首列”的规则。
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 仅在缺少 `trade_date` 时补到首位，已有 `trade_date` 时保持原顺序不变。
- `Batch 65` 已完成：
  - `data/market_data.py` 已把 daily / THS daily 两条 MySQL 读取路径共用的 `pd.read_sql(text(query), ...) + SQLAlchemyError` 捕获入口收口到 `_read_mysql_query_frame()`，避免继续在主流程和 THS 内部闭包里分别维护同一段查询执行逻辑。
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会稳定转发 `query/engine/params`，同时保留现有错误映射链不变。
- `Batch 66` 已完成：
  - `data/market_data.py` 已把 daily / THS daily 两条 MySQL 读取路径共用的“空结果 -> `PriceDataError`”上抛逻辑收口到 `_raise_empty_mysql_result()`，避免继续在两处重复维护同一段报错构造分支。
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会稳定保留 `db/table/code_label/start_date/end_date` 上下文。
- `Batch 67` 已完成：
  - `data/market_data.py` 已把 daily / THS 请求列规范化共用的“去空白 + 去 None + strip”预清洗逻辑收口到 `_clean_requested_columns()`，避免两条列规范化路径继续分别维护同一段基础清洗循环。
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会稳定去掉空字符串与 `None`，并保留去空白后的原始列顺序。
- `Batch 68` 已完成：
  - `data/local_source.py` 已把本地行情列请求规范化共用的“去空白 + 去 None + strip”预清洗逻辑收口到 `_clean_local_requested_columns()`，避免 `_normalize_local_requested_columns()` 继续内联维护同一段基础清洗循环。
  - `tests/test_local_source.py` 已补守卫：helper 会稳定去掉空字符串与 `None`，并保留去空白后的原始列顺序。
- `Batch 69` 已完成：
  - `data/local_source.py` 已把本地 CSV 读取路径中 `usecols` 的 alias 扩展收口到 `_build_local_read_usecols_folded()`，避免 `_read_local_daily()` 继续内联维护 `stock_code -> ts_code` 与 `volume -> vol` 的列补充规则。
  - `tests/test_local_source.py` 已补守卫：helper 会稳定补入 `ts_code/vol` 读取列，且保持大小写无关匹配集合不变。
- `Batch 70` 已完成：
  - `data/local_source.py` 已把本地行情结果里的 `ts_code -> stock_code` 与 `vol -> volume` 回填逻辑收口到 `_promote_local_alias_columns()`，避免 `_read_local_daily()` 继续内联维护同一段别名回填规则。
  - `tests/test_local_source.py` 已补守卫：helper 在存在 `ts_code/vol` 时会稳定回填 `stock_code/volume`，在缺少 `ts_code` 时则回退到 `symbol_code`。
- `Batch 71` 已完成：
  - `data/universe_utils.py` 已把 `select_time()` 中 `trade_date` 序列解析收口到 `_coerce_select_time_trade_dates()`，避免主函数继续内联维护多种日期字符串格式分支。
  - `tests/test_select_time_contract.py` 已补守卫：helper 会稳定兼容 `YYYYMMDD` 与 `yy/mm/dd` 两类字符串输入，保持原有解析结果不变。
- `Batch 72` 已完成：
  - `data/market_data.py` 已把日线 MySQL 结果里的 `ts_code -> stock_code` 归一化与 `vol -> volume` 提升收口到 `_finalize_daily_frame()`，避免 `read_daily_from_mysql()` 继续内联维护同一段收尾规则。
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会稳定把 `ts_code` 输出收口为 `stock_code`，并在存在 `vol` 时补出 `volume`。
- `Batch 73` 已完成：
  - `data/market_data.py` 已把 OHLCV 收尾中的列保留顺序收口到 `_build_ohlcv_keep_columns()`，避免 `_finalize_ohlcv_frame()` 继续内联维护“基础列 + 可选 `stock_name/volume/vol`”的拼接规则。
  - `tests/test_read_ohlcv_fallback.py` 已补守卫：helper 会稳定保留基础 OHLCV 列顺序，并在存在时按固定顺序追加 `stock_name`、`volume`、`vol`。
- `Batch 74` 已完成：
  - `data/local_source.py` 已把本地 CSV 读取末尾的 `trade_date` 排序与索引重置收口到 `_normalize_local_trade_date_order()`，避免 `_read_local_daily()` 继续内联维护同一段顺序归一化逻辑。
  - `tests/test_local_source.py` 已补守卫：helper 会在本地行情日期乱序且索引非 `RangeIndex` 时稳定按 `trade_date` 升序重排并重置索引。
- `Batch 75` 已完成：
  - `data/universe_utils.py` 已把本地 `stock_basic.csv` 的 `ts_code/name -> stock_code/stock_name` 别名提升收口到 `_promote_local_stock_basic_aliases()`，避免 `_normalize_local_stock_basic_frame()` 继续内联维护同一段历史列名兼容逻辑。
  - `tests/test_stock_basic_local.py` 已补守卫：helper 会稳定把历史列名收口到 `stock_code/stock_name`，并保持其他列顺序不变。
- `Batch 76` 已完成：
  - `backtest/engine_batch_support.py` 已把股票行业映射构建前的 `stock_code/industry` 预清洗收口到 `_normalize_stock_industry_frame()`，避免 `_build_stock_industry_map_from_df()` 继续内联维护必需列检查、代码归一化与空白过滤逻辑。
  - `tests/test_engine_batch_support.py` 已补守卫：helper 会稳定只保留 `stock_code/industry` 两列，统一大写股票代码，并过滤空白代码。
- `Batch 77` 已完成：
  - `backtest/engine_batch_support.py` 已把 threading 覆盖检查中的缺失股票代码整理收口到 `_missing_price_cache_codes()`，避免 `_thread_backend_coverage_message()` 继续内联维护“标准化、去重、排序缺失代码”的规则。
  - `tests/test_engine_batch_support.py` 已补守卫：helper 会稳定过滤空白、统一大小写、去重并按字母序返回缺失股票代码。
- `Batch 78` 已完成：
  - `backtest/engine_batch_support.py` 已把股票池 ST 注册所需的代码集合整理收口到 `_registered_st_stock_codes()`，避免 `build_backtest_universe_df()` 继续内联维护“按 `st_mask` 切片 + 代码标准化 + set 去重”的组合逻辑。
  - `tests/test_engine_batch_support.py` 已补守卫：helper 会稳定只从命中的 ST 行提取股票代码、过滤空白值并统一成大写集合。
- `Batch 79` 已完成：
  - `backtest/engine_batch_support.py` 已把股票池 DataFrame 转代码列表的边界收口到 `_backtest_stock_code_list()`，避免 `resolve_backtest_stock_codes()` 继续内联维护 `stock_code.astype(str).tolist()` 这段转换逻辑。
  - `tests/test_engine_batch_support.py` 已补守卫：helper 会稳定保持股票池顺序，并把非字符串 `stock_code` 值转成字符串输出。
- `Batch 80` 已完成：
  - `data/market_data.py` 已把 THS 指数列候选链中的 volume 回退生成逻辑收口到 `_build_ths_index_volume_fallback_candidates()`，避免 `_build_ths_index_mysql_column_candidates()` 继续内联维护“`volume -> vol -> 去掉成交量`”的候选拼装规则。
  - `tests/test_read_thsindex_fallback.py` 已补守卫：helper 会稳定保持“先替换为 `vol`，再删除成交量列”的回退顺序。
- `Batch 81` 已完成：
  - `data/local_source.py` 已把本地行情文件候选路径构造收口到 `_local_price_path_candidates()`，避免 `_resolve_local_price_path()` 继续内联维护“`prices/<symbol>.csv` -> 根目录 -> 下划线别名”的固定优先级。
  - `tests/test_local_source.py` 已补守卫：helper 会稳定返回四段候选路径顺序，保持 `prices` 目录优先于根目录、原始文件名优先于下划线别名。
- `Batch 82` 已完成：
  - `backtest/engine_batch.py` 已在 `run_backtest_all_stocks()` 中复用 `_backtest_stock_code_list()`，避免主调度路径继续内联维护 `universe_df["stock_code"].astype(str).tolist()` 这一段 DataFrame -> 股票列表转换。
  - `tests/test_batch_session_cache.py` 已补守卫：当上下文未预置 `stock_code_list` 时，主流程会稳定调用共享 helper，并按 helper 输出顺序驱动批量回测。
- `Batch 83` 已完成：
  - `data/local_source.py` 已把本地行情请求列的大小写无关去重收口到 `_dedupe_local_requested_columns()`，避免 `_normalize_local_requested_columns()` 继续内联维护“保留首个出现列名”的稳定去重规则。
  - `tests/test_local_source.py` 已补守卫：helper 会稳定按首个出现顺序保留 `trade_date/close/Volume`，同时折叠后续大小写重复列。
- `Batch 84` 已完成：
  - `backtest/engine_batch.py` 已把批量回测中的预热不足诊断收口到 `_unique_warmup_shortfalls()`，避免主流程继续分两段扫描 `all_results/skip_items` 并内联维护“按 `stock_code` 去重、空代码保持独立项”的规则。
  - `tests/test_batch_session_cache.py` 已补守卫：helper 会稳定让同一 `stock_code` 使用最后一次预热信息，同时保留空 `stock_code` 项的独立记录。
- `Batch 85` 已完成：
  - `backtest/engine_one_stock_data.py` 已把映射型 `price_cache` 的窗口裁剪收口到 `_slice_mapping_price_cache_frame()`，避免 `_read_price_df()` 继续内联维护“校验 `trade_date`、按 `YYYYMMDD` 边界做闭区间过滤并重置索引”的规则。
  - `tests/test_batch_session_cache.py` 已补守卫：helper 会稳定按起止日期闭区间过滤字符串 `trade_date`，并在返回结果上重置为 `RangeIndex`。
- `Batch 86` 已完成：
  - `backtest/engine_one_stock_data.py` 已把 `price_cache` 读取分支收口到 `_read_cached_price_frame()`，避免 `_read_price_df()` 继续内联维护“标准化 cache key、区分 `slice_df`/mapping、校验 `trade_date` 并保持 reset_index`”这一组缓存读取边界。
  - `tests/test_batch_session_cache.py` 已补守卫：helper 会稳定把带空白的 `stock_code` 规整后传给 `slice_df()`，并在返回结果上保持 `RangeIndex`。
- `Batch 87` 已完成：
  - `backtest/engine_one_stock_data.py` 已把 `YYYYMMDD -> normalize()` 的交易日解析收口到 `_parse_trade_day_yyyymmdd()`，避免 `_resolve_trade_window()` 与 `_slice_mapping_price_cache_frame()` 继续分别内联维护相同的日期解析规则。
  - `tests/test_engine_one_stock_data_contract.py` 已补守卫：helper 会稳定把 `20240102` 解析成 `2024-01-02 00:00:00`。
- `Batch 88` 已完成：
  - `backtest/engine_one_stock_data.py` 已把运行期 `trade_date` 序列规整收口到 `_coerce_runtime_trade_dates()`，避免 `_check_trade_calendar()`、`_collect_warmup_shortfall()` 与 `_slice_mapping_price_cache_frame()` 继续分别内联维护“datetime 直接保留，字符串按 `to_datetime(...).normalize()` 解析”的同一规则。
  - `tests/test_engine_one_stock_data_contract.py` 已补守卫：helper 会稳定保留已有 datetime 序列，同时把字符串日期规整到归一化日频时间戳。
- `Batch 89` 已完成：
  - `backtest/engine_batch_support.py` 已把行业表按股票池过滤的边界收口到 `_filter_stock_industry_frame_by_codes()`，避免 `_build_stock_industry_map_from_df()` 继续内联维护“标准化 `stock_code_list` 后再按 `isin` 过滤”的规则。
  - `tests/test_engine_batch_support.py` 已补守卫：helper 会稳定规整带空白和空值的股票代码，同时保持原始行业表顺序不变。
- `Batch 90` 已完成：
  - `data/local_source.py` 已把本地行情日期窗口过滤收口到 `_filter_local_trade_date_window()`，避免 `_read_local_daily()` 在字符串日期与通用日期两条分支里继续分别内联维护相同的起止日期闭区间过滤逻辑。
  - `tests/test_local_source.py` 已补守卫：helper 会稳定按闭区间保留命中行，并保持 `DataFrame` 与 `trade_dates` 的索引对齐。
- `Batch 91` 已完成：
  - `data/universe_utils.py` 已在 `get_all_stocks()` 的 Tushare 路径复用 `_promote_local_stock_basic_aliases()`，避免远端 `stock_basic` 输出继续单独内联维护 `ts_code/name -> stock_code/stock_name` 的列名收口规则。
  - `tests/test_stock_basic_local.py` 已补守卫：在不走本地 CSV 时，fake Tushare `stock_basic` 返回的 `ts_code/name` 会稳定收口为 `stock_code/stock_name`，且 token 仍按原样传递给 `pro_api()`。
- `Batch 92` 已完成：
  - `data/universe_utils.py` 已把 `trade_date` 列驱动的时间窗口筛选收口到 `_select_time_from_trade_date_column()`，避免 `select_time()` 继续内联维护“复制 DataFrame、解析 `trade_date`、构造闭区间 mask、保留原列结构”的整段逻辑。
  - `tests/test_select_time_contract.py` 已补守卫：helper 会稳定对 `yy/mm/dd` 字符串日期做解析，并按闭区间 `[start, end]` 过滤结果。
- `Batch 93` 已完成：
  - `data/universe_utils.py` 已把 DatetimeIndex 驱动的时间窗口筛选收口到 `_select_time_from_datetime_index()`，避免 `select_time()` 继续内联维护“检查 `NaT` 并按闭区间过滤索引”的剩余分支。
  - `tests/test_select_time_contract.py` 已补守卫：helper 会稳定按闭区间 `[start, end]` 过滤 DatetimeIndex 数据。
- `Batch 94` 已完成：
  - `data/market_data.py` 已把字符串起止日期解析与 SQL `WHERE` 片段构造收口到 `_build_trade_date_query_window()`，避免 `read_daily_from_mysql()` 与 `read_thsindex_daily_from_mysql()` 继续分别内联维护“解析 `start_date/end_date` 后再构造 `trade_date` 查询条件”的同一边界。
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会稳定兼容 `YYYY-MM-DD` 与 `YYYYMMDD` 两种输入，并产出一致的 `start_date/end_excl` 查询参数。
- `Batch 95` 已完成：
  - `data/universe_utils.py` 已把 `stock_basic` 别名收口前的列名字符串化与 alias 提升收口到 `_finalize_stock_basic_aliases()`，避免本地 CSV 与 Tushare 两条路径继续分别维护“`columns.astype(str)` + alias promotion”的同一小段逻辑。
  - `tests/test_stock_basic_local.py` 已补守卫：helper 会先把非字符串列名规范成字符串，再稳定把 `ts_code/name` 收口成 `stock_code/stock_name`。
- `Batch 96` 已完成：
  - `data/market_data.py` 已把 MySQL 空结果守卫收口到 `_ensure_nonempty_mysql_result()`，避免 `read_daily_from_mysql()` 与 `read_thsindex_daily_from_mysql()` 继续分别内联维护“空 DataFrame -> 组装上下文齐全的 `PriceDataError`”这一段逻辑。
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 在非空 DataFrame 时会原样返回，在空结果时会稳定保留 `db/table/code_label/start_date/end_date` 上下文。
- `Batch 97` 已完成：
  - `data/market_data.py` 已把 THS 指数 MySQL 候选探测收口到 `_probe_ths_index_mysql_candidates()`，避免 `read_thsindex_daily_from_mysql()` 继续内联维护“主表/下划线别名表切换、列候选回退、缺表/缺列错误优先级”的整段逻辑。
  - `tests/test_read_thsindex_fallback.py` 已补守卫：当主表不存在时，读取会稳定回退到下划线别名表，并继续保持 `vol -> volume` 的既有收口结果。
- `Batch 98` 已完成：
  - `data/market_data.py` 已把 OHLCV MySQL 列候选探测收口到 `_probe_ohlcv_mysql_candidates()`，避免 `read_ohlcv_from_mysql()` 继续内联维护“依次探测 `stock_name/volume/vol` 候选、保留最后一个缺列错误、最终回退报错”的整段逻辑。
  - `tests/test_read_ohlcv_fallback.py` 已补守卫：当四组 OHLCV 列候选全部缺失时，读取会稳定重抛最后一条缺列 `DataValidationError`，并保持原有候选探测顺序不变。
- `Batch 99` 已完成：
  - `data/universe_utils.py` 已把 Tushare `stock_basic` 远端读取收口到 `_read_tushare_stock_basic()`，避免 `get_all_stocks()` 继续内联维护“导入 tushare、按 token 选择 `pro_api()`、请求 `stock_basic`、debug 打印、别名收口”的整段远端路径。
  - `tests/test_stock_basic_local.py` 已补守卫：当 `cfg.tushare.token` 为空时，远端读取会稳定调用无参 `ts.pro_api()`，同时继续把 `ts_code/name` 收口为 `stock_code/stock_name`。
- `Batch 100` 已完成：
  - `data/universe_utils.py` 已把本地 `stock_basic.csv` 读取收口到 `_read_local_stock_basic()`，避免 `get_all_stocks()` 继续内联维护“拼接本地路径、检查文件存在、读取 CSV、做列名校验”的整段本地路径。
  - `tests/test_stock_basic_local.py` 已补守卫：当本地目录存在但缺少 `stock_basic.csv` 时，读取会稳定抛出带具体文件路径的 `DataSourceError`。
- `Batch 101` 已完成：
  - `data/market_data.py` 已把 THS 成分表存在性检查收口到 `_ensure_thsindex_member_mysql_table_exists()`，避免 `read_thsindex_member_from_mysql()` 继续内联维护“连库、查询 `information_schema.tables`、按映射表名抛出 `TableNotFoundError`”的整段守卫逻辑。
  - `tests/test_thsindex_member_contract.py` 已补守卫：当映射后的成分表不存在时，流程会在存在性检查阶段直接失败，不再继续调用 `pd.read_sql()` 读取数据表。
- `Batch 102` 已完成：
  - `data/universe_utils.py` 已把 `select_time()` 的时间窗解析与顺序校验收口到 `_resolve_select_time_window()`，避免主函数继续内联维护“解析 `start_time/end_time` 并校验 `start <= end`”的边界。
  - `tests/test_select_time_contract.py` 已补守卫：helper 会稳定兼容 `YYYYMMDD` 与 ISO 日期混用输入，并在起止倒置时直接抛出 `DataValidationError`。
- `Batch 103` 已完成：
  - `backtest/engine_batch_support.py` 已把 price cache 缺口文案收口到 `_format_missing_price_cache_coverage_message()`，避免 `_thread_backend_coverage_message()` 继续内联维护“空缺失列表直接返回、sample 截断前 5 个代码、拼装固定告警文案”的边界。
  - `tests/test_engine_batch_support.py` 已补守卫：helper 会在无缺失代码时返回 `None`，并在缺失超过 5 支时稳定只截取前 5 个样本代码。
- `Batch 104` 已完成：
  - `data/market_data.py` 已把批量预加载中的单票读取/缺失跳过边界收口到 `_read_preload_ohlcv_frame()`，避免 `preload_ohlcv_frames()` 继续内联维护“调用 `read_ohlcv_from_mysql()`、按 `allow_missing` 决定跳过还是重抛”的逻辑。
  - `tests/test_preload_ohlcv_frames.py` 已补守卫：helper 会在 `allow_missing=True` 且读到 `PriceDataError` 时返回 `None`，并在 `allow_missing=False` 且缺文件时继续重抛 `FileNotFoundError`。
- `Batch 105` 已完成：
  - `data/market_data.py` 已把 MySQL 行情结果的“非空守卫 + trade_date 归一化”收口到 `_finalize_nonempty_mysql_trade_date_frame()`，避免 `read_daily_from_mysql()` 与 `read_thsindex_daily_from_mysql()` 继续分别内联维护同一段收尾边界。
  - `tests/test_read_daily_aliases.py` 已补守卫：helper 会在非空结果上稳定按 `trade_date` 升序重排并重置索引，也会在空结果时继续保留完整上下文抛出 `PriceDataError`。
- `Batch 106` 已完成：
  - `data/universe_utils.py` 已把 `select_time()` 的结构分派收口到 `_select_time_by_frame_structure()`，避免主函数继续内联维护“优先走 `trade_date` 列，其次走 DatetimeIndex，否则报错”的选择边界。
  - `tests/test_select_time_contract.py` 已补守卫：当 `trade_date` 列与 DatetimeIndex 同时存在时，helper 会稳定优先使用 `trade_date` 列路径进行筛选。
- `Batch 107` 已完成：
  - `backtest/engine_batch_support.py` 已把 threading + MySQL 串行回退告警文案收口到 `_format_thread_backend_mysql_guard_message()`，避免 `_thread_backend_mysql_guard_message()` 继续内联维护整段固定说明文本。
  - `tests/test_engine_batch_support.py` 已补守卫：helper 会稳定保留 `backend=threading`、覆盖缺口上下文以及 `pool_size=1, max_overflow=0` 的诊断信息，并保持建议尾句不变。
- `Batch 108` 已完成：
  - `data/market_data.py` 已把批量预加载中的进度迭代器选择收口到 `_build_preload_ohlcv_iterator()`，避免 `preload_ohlcv_frames()` 继续内联维护“是否包裹 `tqdm`、默认文案、`unit/dynamic_ncols` 参数”的边界。
  - `tests/test_preload_ohlcv_frames.py` 已补守卫：helper 在 `show_progress=False` 时会原样返回输入迭代器，在 `show_progress=True` 时会稳定按既有参数包裹 `tqdm`。
- `Batch 109` 已完成：
  - `tests_support/local_data.py` 已新增 `build_price_frame()`，把测试侧反复出现的 OHLCV DataFrame 装配收口到单点 helper，避免 `tests/test_basic.py`、`tests/test_e2e_smoke_single_mode.py`、`tests/test_factor_runner_offline.py` 和 `tests/test_tests_support_helpers.py` 继续分别内联维护同一组列构造。
  - `tests/test_tests_support_helpers.py` 已补守卫：helper 会稳定输出 `YYYYMMDD` 格式的 `trade_date`，并在传入 `stock_name` 时保持既有列顺序。
- `Batch 110` 已完成：
  - `tests/test_factor_bridge.py` 已复用 `tests_support.local_data.build_price_frame()`，把这条测试里最后一处重复的 OHLCV DataFrame 装配收口到共享 helper，避免继续单独维护一份相同的字段构造逻辑。
  - `tests/test_factor_bridge.py` 与 `tests/test_tests_support_helpers.py` 已补回归守卫：前者继续验证因子桥接输出不打乱 `trade_date` 顺序，后者继续约束共享 helper 的列顺序和日期格式。
- `Batch 111` 已完成：
  - `tests/test_preload_ohlcv_frames.py` 与 `tests/test_read_ohlcv_fallback.py` 已复用 `tests_support.local_data.build_price_frame()`，把预加载与 OHLCV fallback 测试里残余的重复价格夹具统一到既有 helper。
  - `tests/test_preload_ohlcv_frames.py`、`tests/test_read_ohlcv_fallback.py` 与 `tests/test_tests_support_helpers.py` 已继续补守卫：既验证共享 helper 的日期/列顺序契约，也覆盖预加载缺失跳过与 OHLCV 列候选回退行为不变。
- `Batch 112` 已完成：
  - 已对这条低风险清债主线做归档盘点：把已完成范围、明确延期范围和停线原因收口为文档结论，避免后续继续把零散 tail-sweep helper 提炼误当成“仍有一整条低风险主线待做”。
  - 本批次只改文档，不再触碰运行时代码；验证缩小为 `python -m pytest tests/test_documentation_contracts.py -q`。
- `Batch 113` 已完成：
  - `backtest/engine_batch.py` 已把 Joblib 并发启动中的 `loky -> threading -> serial` `PermissionError` 回退链收口到 `_run_parallel_results_with_fallback()`，避免 `run_backtest_all_stocks()` 继续把并发降级逻辑混在主 orchestration 里。
  - `tests/test_batch_session_cache.py` 已补 focused guard：helper 会稳定保留三类既有行为——`loky` 失败后优先重试 `threading`、线程后端被 guard 禁止时直接串行、非 `loky` backend 初始化失败时告警后串行。
  - 本批次作为新中风险主线的第一批，只收口并发启动/降级分支，不改变 backend 决策规则，不触碰交易/净值/结果聚合语义。
- `Batch 114` 已完成：
  - `backtest/engine_batch.py` 当时把批量回测启动前的 backend 选择与 threading guard 收口到 `_resolve_joblib_backend()`；该二元组接口已在 2026-05-04 的 batch runner 大改造中被 `BatchPlan` / `BatchBackendPolicy` 主链取代。
  - `tests/test_batch_session_cache.py` 已补 focused guard：当前由 `BatchPlan` 继续稳定保留三类既有行为——`n_jobs<=1` 直接串行、mapping `price_cache` 触发默认 `loky -> threading`、显式 `threading` 且缺少可证明覆盖的 `price_cache` 时继续交由 guard 串行回退。
  - 本批次继续只收口 batch 并发前置判定链，不触碰 worker initargs、不修改 backend/guard 的既有语义，也不改变交易/净值/结果聚合行为。
- `Batch 115` 已完成：
  - `backtest/engine_batch_worker.py` 已把 `_init_batch_worker()` 里的共享 cache proxy 复用/清空逻辑收口到 `_resolve_worker_price_cache_state()`，并把静态 worker 参数字典装配收口到 `_build_batch_worker_params()`。
  - `tests/test_batch_session_cache.py` 已补 focused guard：helper 会稳定保留三类既有行为——signature 不变时复用 shared proxy、非共享 cache 时清空 proxy 状态、worker 参数装配会复制 `stock_industry_map` 且继续把 runtime 相关字段初始化为 `None`。
  - 本批次继续只瘦身 worker 初始化的静态状态装配边界，不修改 worker runtime reset、shared proxy signature 判定或单票回测调用语义。
- `Batch 116` 已完成：
  - `backtest/engine_batch_worker.py` 已把 worker runtime key 计算收口到 `_build_batch_worker_runtime_key()`，避免 `_ensure_batch_worker_runtime()` 继续内联维护模块名归一化、回测窗口与 `offset_days` 拼装逻辑。
  - `tests/test_batch_session_cache.py` 已补 focused guard：helper 会把空白模块名归一成 `None`，并继续把 `offset_days` 纳入 runtime key，保持“同模块但预热窗口变化也要 reset runtime”的既有语义。
  - 本批次继续只瘦身 worker runtime 判定边界，不修改 reset 时机、strategy load 规则或运行期缓存行为。
- `Batch 117` 已完成：
  - `backtest/engine_batch.py` 已把 loky 并发启动所需的 `initializer/initargs` 装配收口到 `_build_loky_parallel_kwargs()`，避免 `_run_parallel_results()` 继续直接维护长 tuple 形态的 worker 初始化参数。
  - `tests/test_batch_session_cache.py` 已补 focused guard：helper 会继续固定 `_init_batch_worker` initializer 和既有 initargs 顺序，同时保持“不同策略但 loky initargs 稳定一致”的回归契约不变。
  - 本批次继续只瘦身 loky 启动参数装配边界，不修改 worker init 语义、backend 选择逻辑或运行结果行为。
- `Batch 118` 已完成：
  - `backtest/engine_batch.py` 已把 serial/threading 直调 `_run_batch_single_stock()` 共享的 keyword 参数装配收口到 `_build_single_stock_run_kwargs()`，避免 `run_backtest_all_stocks()` 继续在两个分支重复维护同一组单票回测调用参数。
  - `tests/test_batch_session_cache.py` 已补 focused guard：helper 会继续固定 `return_payload/return_status/aggregate_t1_stats` 等既有开关，并稳定保留 `strategy_module_name`、`spec`、`price_cache`、`stock_industry_map` 的直传契约。
  - 本批次继续只瘦身单票回测公共参数转发边界，不修改 serial/threading 路径语义、策略对象注入方式或结果聚合行为。
- `Batch 119` 已完成：
  - `backtest/allocation/allocator.py` 已把候选股票在热路径中的 `price_df -> price_meta -> trade_date/window` 可分配判定收口到 `_resolve_assignable_price_meta()`，避免 `_try_assign_slot_from_signals()` 继续直接维护缺行情、窗口越界与 `next_open` 无 next_bar 的整段前置检查。
  - `tests/test_allocator_progress.py` 已补 focused guard：helper 会在合法 `next_open` 候选上稳定返回 `meta/idx/window_last_idx`，在末根 bar 的 `next_open` 场景继续返回 `no_next_bar`，并保持“缺行情禁放行时 fail-fast、允许缺行情时降级为 missing_price skip”的既有契约。
  - 本批次继续只瘦身 allocator 热路径里的候选可分配判定边界，不修改 group-cap 语义、`check_meta()` / `check_group()` fast path、slot assignment 顺序或 segment 写回行为。
- `Batch 120` 已完成：
  - `backtest/allocation/allocator.py` 已把 trade-day 派生运行时结构装配收口到 `_build_trade_day_runtime()`，统一生成 `next_date_map`、`trade_days_np`、`trade_day_index`、`full_window_end_np` 与 `avail_by_day_idx`，避免 `build_trade_segments()` 继续直接维护这段日历运行时初始化样板。
  - `tests/test_allocator_progress.py` 已补 focused guard：helper 会继续保留稳定的 next-date 映射与 numpy day-index，并把 `full_window_end_ts` 归一到日期粒度的 `ns` 时间戳。
  - 本批次继续只瘦身 allocator 前置 runtime 装配边界，不修改日循环调度、slot revisit 规则、group-cap 语义或热路径分配结果。
- `Batch 121` 已完成：
  - `backtest/allocation/allocator.py` 已把 `prepare_portfolio_signals()` 调用结果的解包与窗口末日过滤告警收口到 `_prepare_allocator_signal_runtime()`，避免 `build_trade_segments()` 继续直接维护 `signal_df/trade_days/full_window_end_ts` 解包和两段 end-day warning 文案。
  - `tests/test_allocator_progress.py` 已补 focused guard：helper 会继续透传 `prepare_portfolio_signals()` 返回的 `signal_df` 与 `trade_days_idx`，并稳定输出窗口末日 `trade_date=YYYY-MM-DD` 的 topn/candidate 告警。
  - 本批次继续只瘦身 allocator 前置信号运行时装配边界，不修改窗口末日过滤语义、signal queue 构造、group-cap 行为或主日循环分配结果。
- `Batch 122` 已完成：
  - `core/market_timing.py` 已把 `_INDEX_TIMING_CACHE` 的读取 / miss 构建 / copy 返回边界收口到 `_resolve_cached_timing_index_frame()`，避免 `apply_timing_filter()` 继续直接维护全局 timing cache 的 key 解析、规范化与副本隔离逻辑。
  - `tests/test_market_timing.py` 已补 focused guard：helper 会继续在默认模式下跨股票复用同一 cache entry、返回与缓存隔离的 DataFrame 副本，并支持 `_timing_cache_by_stock=True` 的逐股票隔离契约。
  - 本批次继续只瘦身 timing 全局缓存访问边界，不修改 timing 对齐语义、reset 路径、board cache 行为或 `apply_timing_filter()` 的最终输出。
- `Batch 123` 已完成：
  - `core/reset_registry.py` 已把全局 reset 回调表的排序与按名解析边界收口到 `_list_sorted_reset_callback_names()`、`_list_sorted_reset_callback_items()` 与 `_resolve_registered_reset_callback_items()`，避免 `list_reset_callbacks()`、`reset_all()` 与 `run_reset_callbacks()` 继续分别内联维护同类 registry 访问逻辑。
  - `tests/test_reset_registry.py` 已补 focused guard：helper 会继续按 `casefold` 顺序列出已注册回调，并保持按调用方给定顺序解析/执行具名 callback 列表。
  - 本批次继续只瘦身 reset registry 访问边界，不修改默认 callback 装载策略、reset 执行顺序契约、runtime reset 行为或 market/board cache 的清理结果。
- `Batch 124` 已完成：
  - `backtest/signal/board_cache.py` 已把板块 timing cache 的 key 构造与 Series 规范化边界收口到 `_build_board_time_cache_key()` 与 `_build_board_time_series()`，避免 `get_board_time_series_cached()` 继续同时维护缓存作用域与 board timing DataFrame 归一化逻辑。
  - `tests/test_market_timing.py` 已补 focused guard：helper 会继续接受 `time_ok` 作为 `board_time_ok` 别名，并在重复 `trade_date` 场景下保留最后一条记录。
  - 本批次继续只瘦身 board cache 访问边界，不修改 cache 复用范围、reset 清理路径或 timing 对齐输出行为。
- `Batch 125` 已完成：
  - `data/market_data.py` 已把 MySQL 读取路径里的 engine + trade window 装配收口到 `_build_mysql_read_runtime()`，避免 `read_daily_from_mysql()` 与 `read_thsindex_daily_from_mysql()` 继续分别内联维护 `_require_mysql_engine()` + `_build_trade_date_query_window()` 的同类读路径样板。
  - `tests/test_read_daily_aliases.py` 已补 focused guard：helper 会继续透传 `db_name/code_label/code_value` 到 engine guard，并稳定保留 `start_date/end_date` 解析后的 where/params 结果。
  - 本批次继续只瘦身 local/MySQL 读路径里的 MySQL runtime 装配边界，不修改本地 CSV 优先级、query 生成、fallback 顺序或最终 DataFrame 规范化结果。
- `Batch 126` 已完成：
  - `data/market_data.py` 已把 `read_daily_from_mysql()` 里的表名映射、请求列规范化与 `SELECT ... WHERE ...` 拼装收口到 `_build_daily_mysql_query_context()`，避免主流程继续把 query context 装配与查询执行/结果收尾混在一起维护。
  - `tests/test_read_daily_aliases.py` 已补 focused guard：helper 会稳定把 `AAA.SZ` 映射到 `AAA_SZ`，继续保留 `stock_code -> ts_code` 的列别名收口，并生成带 `trade_date` 过滤条件的既有 SQL 形状。
  - 本批次继续只瘦身日线 MySQL 读路径里的 query context 装配边界，不修改本地 CSV 优先级、不改变 query 执行入口、不触碰 THS index fallback 顺序、OHLCV fallback 链或最终 DataFrame 规范化结果。
- `Batch 127` 已完成：
  - `data/market_data.py` 已把两条本地 fallback 入口边界同时收口到 `_try_read_local_thsindex_daily()` 与 `_try_read_local_ohlcv_frame()`，避免 `read_thsindex_daily_from_mysql()` 与 `read_ohlcv_from_mysql()` 继续在主流程里散落维护“先全量读取本地 CSV，再做别名归一化/列投影”的同类契约。
  - `tests/test_read_thsindex_fallback.py` 与 `tests/test_read_ohlcv_fallback.py` 已补 focused guard：两个 helper 都会继续以 `columns=None` 调用底层本地读取入口，并在拿到本地结果后分别复用 `_finalize_ths_index_daily_frame()`、`_finalize_ohlcv_frame()` 做既有输出收口。
  - 本批次继续只瘦身 THS index / OHLCV 的本地 fallback 入口边界，不修改本地 CSV 优先级、不改变 MySQL probe/探测顺序、不触碰 volume 回退链或最终 DataFrame 规范化结果。
- `Batch 128` 已完成：
  - `ai/iteration_engine.py` 已把候选生成运行时解析收口到 `_resolve_candidate_generation_runtime()`，并把“串行/线程池生成候选代码并收集错误”的编排边界收口到 `_generate_iteration_candidates()`，避免 `run()` 继续同时内联维护候选数封顶、worker 归一化和线程池生成分支。
  - `tests/test_ai_client_factory.py` 已补 focused guard：helper 会继续把请求值裁剪到 `MAX_ALLOWED_CANDIDATES`，稳定约束生成 worker 上界，并在候选生成阶段按 candidate 索引保留成功结果与异常文本。
  - 本批次继续只瘦身 `IterationEngine.run()` 里的候选生成 orchestration 边界，不新增 AI 框架层、不改变温度分布、回测执行、质量门槛、约束判断或成功策略落盘语义。
- `Batch 129` 已完成：
  - `ai/iteration_engine.py` 已把“本轮候选全部失败时的失败反馈归并 + 首个可复用代码回填”收口到 `_resolve_failed_iteration_state()`，并把“成功候选里挑选下一轮基准与已满足约束 winner”的边界收口到 `_select_iteration_records()`，避免 `run()` 继续内联维护两段结果选择逻辑。
  - `tests/test_ai_client_factory.py` 已补 focused guard：helper 会继续优先收集有文本的失败原因、回填首个可用生成代码，并在成功候选中稳定按 `cum_return` 选出下一轮基准与约束 winner。
  - 本批次继续只瘦身 `IterationEngine.run()` 里的失败回填/候选选择 orchestration 边界，不新增 AI 框架层、不改变失败反馈顺序、winner 语义、best-metrics 更新或成功策略落盘行为。
- `Batch 130` 已完成：
  - `ai/iteration_engine.py` 已把成功候选的结果落盘与 metadata 更新收口到 `_persist_success_candidate()`，避免 `run()` 继续直接维护 success 目录创建、策略/metrics/diagnostics 写盘和 `run_meta.json` 更新的整段成功收尾逻辑。
  - `tests/test_ai_client_factory.py` 已补 focused guard：helper 会继续写出最终策略文件、复用候选 diagnostics 文件内容，并稳定更新 `meta.extra.status/best_iteration/best_metrics/best_candidate` 后调用 `write_run_metadata()`。
  - 本批次继续只瘦身 `IterationEngine.run()` 里的成功收尾 orchestration 边界，不新增 AI 框架层、不改变成功候选选择语义、diagnostics 优先级或最终 `IterationResult` 返回结构。
- `Batch 131` 已完成：
  - `ai/iteration_engine.py` 已把 iteration history 条目组装与候选记录序列化收口到 `_build_iteration_history_entry()` 与 `_serialize_iteration_candidates()`，避免 `run()` 继续在“成功/失败两条分支”里重复内联维护同一份 history payload 结构。
  - `tests/test_ai_client_factory.py` 已补 focused guard：helper 会继续只去掉候选记录里的 `code` 字段，并稳定保留 iteration、selected candidate、failures 与 metrics 的既有 history 形状。
  - 本批次继续只瘦身 `IterationEngine.run()` 里的 history 组装边界，不新增 AI 框架层、不改变 iteration 记录结构、失败分支 payload 或成功分支 history 选择语义。
- `Batch 132` 已完成：
  - `ai/iteration_engine.py` 已把最终失败收尾里的 metadata 更新、`run_meta.json` 写盘与 `IterationResult` 构造收口到 `_build_failed_run_result()`，避免 `run()` 继续直接维护这段失败终态收尾逻辑。
  - `tests/test_ai_client_factory.py` 已补 focused guard：helper 会继续把 `meta.extra.status/best_iteration/best_metrics` 更新为失败终态，并稳定返回 `success=False`、`final_strategy_path=None` 的 `IterationResult`。
  - 本批次继续只瘦身 `IterationEngine.run()` 里的最终失败收尾边界，不新增 AI 框架层、不改变失败打印顺序、best-metrics 口径或最终失败返回结构。
- `Batch 133` 已完成：
  - `ai/iteration_engine.py` 已把候选执行阶段各类 record 字典装配收口到 `_build_candidate_record()`，避免 `run()` 继续分别内联维护 generation/validation/backtest/quality-gate/ok 五类候选记录的 payload 形状。
  - `tests/test_ai_client_factory.py` 已补 focused guard：helper 会继续在最小错误场景下只保留必要字段，并在完整成功场景下稳定保留 `temperature/metrics/diagnostics/constraints_met/failures/strategy_path/code` 等既有字段。
  - 本批次继续只瘦身 `IterationEngine.run()` 里的候选 record 构造边界，不新增 AI 框架层、不改变各类候选状态名、payload 字段语义或 history 序列化结果。
- `Batch 134` 已完成：
  - `backtest/engine_batch_worker.py` 已把全局 `_BATCH_WORKER_PARAMS` 的读取守卫收口到 `_require_batch_worker_params()`，并把 `_run_batch_single_stock_worker()` 的参数转发边界收口到 `_build_batch_worker_run_kwargs()`，避免 worker runtime 判定与单票执行继续直接散落读取同一份全局 params 映射。
  - `tests/test_batch_session_cache.py` 已补 focused guard：helper 会在 worker params 缺失时稳定抛出初始化错误，并继续完整转发 `strategy_module_name/spec/price_cache/stock_industry_map` 等既有 worker 调用参数。
  - 本批次继续只瘦身 `engine_batch_worker` 里的全局状态访问与参数转发边界，不新增并发框架层、不改变 shared proxy 复用、strategy reset 规则或单票回测执行语义。
- `Batch 135` 已完成：
  - `backtest/engine_batch_worker.py` 已把 worker runtime 切换中的 strategy reset/load/writeback 收口到 `_resolve_batch_worker_strategy_state()` 与 `_apply_batch_worker_runtime_state()`，避免 `_ensure_batch_worker_runtime()` 继续同时内联维护旧 runtime 清理、策略加载与 `_BATCH_WORKER_STRATEGY_KEY` 写回。
  - `tests/test_batch_session_cache.py` 已补 focused guard：helper 会在无模块场景下继续复用既有 `trade_func`，并在 runtime 切换时稳定先 reset 旧 strategy、再加载新 strategy 且写回新的 runtime key。
  - 本批次继续只瘦身 `engine_batch_worker` 里的 runtime 状态切换边界，不新增并发框架层、不改变 shared proxy 复用、strategy reset 契约或单票回测执行语义。
- `Batch 136` 已完成：
  - `backtest/allocation/allocator.py` 已把候选股票的 `price_meta + hard-rule + segment_end` 预检链收口到 `_resolve_assignable_segment()`，避免 `_try_assign_slot_from_signals()` 继续直接串写缺行情、`no_next_bar`、`check_meta()` 与 `seg_end < idx` 这整段候选预检分支。
  - `tests/test_allocator_progress.py` 已补 focused guard：helper 会在成功场景下稳定返回 `seg_end/warn_reason`，在 hard-rule 拒绝时透传 `limit_locked`，并继续把非法 segment end 降级为 `missing_price` skip。
  - 本批次继续只瘦身 `allocator` 热路径里的候选预检边界，不新增约束层、不改变 `check_meta()` / `check_group()` fast path、group-cap 语义、slot assignment 顺序或 segment 写回行为。
- `Batch 137` 已完成：
  - `backtest/allocation/allocator.py` 已把候选成功写回后的 group-cap 状态更新收口到 `_apply_assigned_candidate()`，避免 `_try_assign_slot_from_signals()` 继续同时维护 segment 写回、`group_assign_count` 递增与 relax 回补计数这组成功路径副作用。
  - `tests/test_allocator_progress.py` 已补 focused guard：helper 会在 group-cap 开启时稳定更新 `group_assign_count` 并返回 relax 计数增量，在 group-cap 关闭时继续只写 segment、不污染分组计数。
  - 本批次继续只瘦身 `allocator` 热路径里的成功写回边界，不新增约束层、不改变 `check_meta()` / `check_group()` fast path、strict/relax 语义、slot assignment 顺序或 segment 写回结果。
- `Batch 138` 已完成：
  - `backtest/engine_batch_worker.py` 已把 direct worker 模式下的基础 `trade_func` 固定到 `base_trade_func`，并让 `_resolve_batch_worker_strategy_state()` 在策略模块清空时恢复这条基线函数，避免 runtime 先加载策略后再回退 direct mode 时误复用上一次策略的 `trade_function`。
  - `tests/test_batch_session_cache.py` 已补 focused guard：helper 会优先恢复 `base_trade_func` 而不是当前 `trade_func`，并在 runtime key 从模块态切回 direct mode 时继续 reset 旧 strategy 且写回 `strategy=None/trade_func=base_trade_func`。
  - 本批次继续只瘦身 `engine_batch_worker` 里的 runtime fallback 状态边界，不新增并发框架层、不改变 shared proxy 复用、strategy reset 契约或单票回测执行语义。
- `Batch 139` 已完成：
  - `backtest/signal/processor.py` 已把指数择时的“预计算 `time_ok` 复用 / strategy fallback 解析 / `apply_timing_filter` 调用”收口到 `_resolve_index_timing_mask()`，避免 `_prepare_buy_signal_pool()` 继续直接串写这段时序过滤兼容分支。
  - `tests/test_signal_processor_topn.py` 已补 focused guard：helper 会在已有 `time_ok` 列时继续跳过 `resolve_strategy()`，并在缺少 `time_ok` 时稳定解析策略、调用 `apply_timing_filter()` 且把解析出的 strategy 对象回传给后续板块过滤链复用。
  - 本批次继续只瘦身 `signal/processor` 里的 index timing 兼容边界，不新增 facade/pipeline 层、不改变 `time_ok` 复用语义、TopN 排序口径或后续 `board_time_ok` 过滤行为。
- `Batch 140` 已完成：
  - `backtest/netvalue/positions.py` 已把 next-open / signal-close 两条收益链共用的“成本率写回 + trade_return 成本近似修正”收口到 `_apply_position_costs()`，避免 `add_position_and_returns()`、`add_position_and_returns_close()` 与 `add_position_and_returns_close_auto()` 继续分别维护同一段成本收尾逻辑。
  - `tests/test_trade_return_consistency.py` 已补 focused guard：helper 在成本关闭时会稳定 short-circuit 且不生成 `cost_rate`，在成本开启时会继续一致地重算 `daily_return/net_value/trade_return`。
  - 本批次继续只瘦身 `netvalue/positions` 里的成本收尾边界，不新增 facade/pipeline 层、不改变净值曲线、trade_return 口径、JIT/非 JIT 路径或成本汇总语义。
- `Batch 141` 已完成：
  - `backtest/netvalue/positions.py` 已把 `cost_summary` attrs 写回边界收口到 `_attach_cost_summary()`，避免 `add_position_and_returns_cash()` 与 `add_position_and_returns_close_auto()` 继续重复维护“取末值净值 + 组装 summary dict + 写回 attrs”这段成本汇总收尾逻辑。
  - `tests/test_trade_return_consistency.py` 已补 focused guard：helper 会稳定记录 `buy_cnt/sell_cnt`、pre/post net value、cost_drag 与 `cost_rate_sum`，保持既有成本汇总口径不变。
  - 本批次继续只瘦身 `netvalue/positions` 里的成本汇总收尾边界，不新增 facade/pipeline 层、不改变净值曲线、trade_return 口径、JIT/非 JIT 路径或成本汇总语义。
- `Batch 142` 已完成：
  - `backtest/netvalue/positions.py` 已把从 `buy_price/sell_price` 反推执行标记的共享边界收口到 `_infer_exec_flags_from_trade_prices()`，避免 `_infer_exec_flags_close()` 与 `_infer_exec_flags_next_open()` 继续分别维护同一段价格列存在性与 `notna()` 推断逻辑。
  - `tests/test_trade_return_consistency.py` 已补 focused guard：helper 会稳定从价格列返回布尔执行标记，并在缺少价格列时返回 `None`，保持后续方向/持仓回退分支契约不变。
  - 本批次继续只瘦身 `netvalue/positions` 里的执行标记共享边界，不新增 facade/pipeline 层、不改变净值曲线、trade_return 口径、JIT/非 JIT 路径或成本汇总语义。
- `Batch 143` 已完成：
  - `backtest/signal/processor.py` 已把 `board_time_ok` 的“单板块预计算复用 / 多板块 strategy fallback / 缺少 `build_board_time_ok` 时回退并告警”边界收口到 `_resolve_board_timing_runtime()`，避免 `_apply_board_filters()` 继续直接维护这段板块时序兼容分支。
  - `tests/test_signal_processor_topn.py` 已补 focused guard：helper 会在单板块预计算场景下继续跳过 `resolve_strategy()`，并在多板块但策略缺少 builder 时稳定解析 strategy、输出告警并回退到预计算 `board_time_ok`。
  - 本批次继续只瘦身 `signal/processor` 里的 board timing 兼容边界，不新增 facade/pipeline 层、不改变 `board_time_ok` 复用语义、TopN 排序口径或板块过滤结果。
- `Batch 144` 已完成：
  - `strategies/strategy_loader.py` 已把 `ALLOW_UNSAFE_STRATEGY_PATH` 解析收口到 `_allow_unsafe_strategy_path_enabled()`，并把仓库内路径判定收口到 `_is_repo_scoped_strategy_path()` / `_is_path_within_root()`；路径安全检查不再依赖脆弱的字符串前缀匹配，避免 sibling 目录仅因共享前缀而被误判为仓库内路径。
  - `validate_strategy()` 现已补显式 `STRATEGY_META` 类型守卫：静态契约校验会先要求 `STRATEGY_META` 为 `dict`，避免损坏策略模块把 `None`/其他类型带进后续字段校验时报出不稳定异常。
  - `tests/test_strategy_loader_contract.py` 已补 focused guard：共享前缀但仓库外的 sibling 路径在未 opt-in 时会继续被拒绝；`STRATEGY_META=None` 会稳定报出静态契约错误而不是落入后续类型异常。
  - 本批次继续只瘦身 `strategy_loader` 的安全与静态校验边界，不新增 facade/plugin 层、不改变动态加载入口、行为级验证分工或外部路径 opt-in 语义。

- `Batch 145` 已完成：
  - `strategies/strategy_loader.py` 已把 `use_index_timing` / `use_board_timing` 的静态导出契约前移到加载期：当 `STRATEGY_META` 显式启用这两类 timing 开关时，loader 现在会立刻要求策略提供可调用的 `build_time_ok` / `build_board_time_ok`，避免缺失 builder 的策略拖到信号处理阶段才以运行时错误暴露。
  - `tests/test_strategy_loader_contract.py` 已补 focused guard：缺少 `build_time_ok` 的 index timing 策略、以及缺少 `build_board_time_ok` 的 board timing 策略，都会在 `load_strategy()` 阶段稳定失败，并给出直接指向缺失导出的错误信息。
  - 本批次继续只收紧 `strategy_loader` 的静态 contract 边界，不执行 builder、不回流行为级验证，也不改变动态加载入口、路径 opt-in 语义或既有 timing 运行逻辑。

- `strategy_loader` 线停线结论（2026-04-07）：
  - 到 `Batch 145` 为止，这条线已经把最值得前移的静态坏模块失败点收干净；继续往下做，大概率会开始把 loader 变成更重的策略验证入口，收益低于复杂度与性能风险。
  - 因此后续不再继续沿着 `strategy_loader` 提炼 helper 或扩充静态规则；剩余更大的策略模板、行为级验证与生成链耦合问题继续保留在计划里，等待新的主线单独处理。

- `Batch 146` 已完成：
  - 已切换到新的高风险主线：`ai/iteration_engine.py` 单文件编排债；本批先把“候选代码静态校验”“候选回测产物落盘”“诊断 feedback 提取”三段边界收口到 `_validate_generated_strategy_code()`、`_persist_candidate_backtest_artifacts()` 与 `_collect_diagnostic_feedback()`，避免 `run()` 继续同时内联维护安全校验、结构校验、metrics/diagnostics 写盘和 feedback_lines 过滤。
  - `tests/test_ai_client_factory.py` 已补 focused guard：helper 会继续透传 strategy security 的 `source`、在 `static_validate=0` 时跳过结构校验、稳定写出 `metrics.json/diagnostics.json`，并过滤空白诊断反馈条目。
  - 本批次继续只瘦身 `IterationEngine.run()` 里的候选静态校验与产物收尾边界，不新增 AI 框架层、不改变候选生成、回测执行、质量门槛、约束判断、history 结构或最终成功策略落盘语义。
  - 验证结果：`python -m pytest tests/test_ai_client_factory.py tests/test_iteration_engine_quality_gates.py tests/test_ai_web_jobs.py -q` -> `27 passed`；`python -m pytest tests/test_documentation_contracts.py -q` -> `3 passed`；`python tests/test_offline_smoke.py` -> `[OK] offline smoke passed`；`python tools/perf_smoke.py` 首次受冷启动噪声影响超线，复跑后 `compare=0.114s`，相对 baseline `0.108s` 在 `20%` 容差内通过。

## 10. 低风险清债主线归档（2026-04-06）

### 10.1 已完成范围

- 测试与文档债已经完成首轮系统性收口：`tests_support` 环境变量 helper、本地样本写盘 helper、离线 smoke 支撑、文档索引/契约守卫都已补齐。
- 运行时边界守卫已经补到“可控但不重构”的程度：`runtime_reset`、strategy loader 安全边界、Web progress state、若干缓存/reset 行为都已有明确说明和 targeted tests。
- 低风险单文件 helper 收口已经覆盖本轮最值得做的重复点：`config`、`data`、`engine_batch_support`、`engine_one_stock_data`、测试夹具和若干错误/提示拼装逻辑都已完成小步整理并逐批验证。
- 测试侧残余的 OHLCV 样板代码已经完成尾扫：`build_price_frame()` 现已覆盖本轮仍值得统一的主要价格夹具入口。
- 2026-05-03 非 V2 / 非 AI 复审后，测试环境变量与本地样本生成两项从“独立待清主线”降级为“已有 helper + 增量使用约束”；不再批量改写全部测试。
- 临时产物边界已补洞：`_codex_run/` 明确作为 repo-local scratch 目录加入 `.gitignore`。

### 10.2 明确延期范围

- 不在本线继续处理运行时全局状态与缓存框架替换；`config/app_config.py`、`core/reset_registry.py`、`core/market_timing.py`、`backtest/signal/board_cache.py`、`web/library.py` 相关问题继续保留在计划中，但不做统一框架化改造。
- 不在本线继续处理 `backtest/engine_batch.py`、`backtest/engine_batch_worker.py` 的并发主链重整，也不在本线合并 `core/shared_price_cache.py` 与 `core/price_cache.py`。
- 不在本线继续深拆 `backtest/allocation/allocator.py`、`backtest/netvalue/positions.py`、`backtest/signal/processor.py` 这类热路径大文件；后续若推进，必须以新主线单独立项。
- 不在本线继续重编排 `ai/iteration_engine.py`、LLM client/provider 边界、`_fallback_direct_code` 或 `<editable>` 模板版本化；这些都属于中高风险结构债。
- 不在本线继续做 diagnostics 自动清理、配置默认值中心化、JIT 收益量化、`.copy()`/CSV I/O 的系统性性能专项；这些仍保留在 backlog，但超出本轮“低风险 + 不增复杂度”的边界。

### 10.3 停线原因

- 到 `Batch 111` 为止，剩余还能继续做的提炼多数已经变成非常局部、非常细碎的重复点；继续抽 helper 的收益开始明显低于新增跳转和认知成本。
- 本轮约束始终是“默认性能余量紧张、不能增加系统复杂度”；在这个前提下，继续推进大文件拆分或统一抽象的风险已经超过收益。
- 因此本轮最合理的结束方式不是“把所有债都做完”，而是把低风险可验证部分收干净，然后把剩余大债明确留在计划里等待新主线处理。

## 11. 批量回测 runner 彻底治理状态（2026-05-03 / 2026-05-04）

### 11.1 决策

`backtest/engine_batch.py` / `backtest/engine_batch_worker.py` 的复杂度不再通过继续抽零散 helper 解决；若后续重开，采用“小替换窗口”方式重做调度与 worker 生命周期边界。

必须保留四种用户可感知运行形态：

- `auto`：默认策略，继续由配置、`n_jobs`、price cache 能力和 guard 共同决策。
- `serial`：确定性串行路径，作为最终兜底和排障基线。
- `loky`：进程并行路径，仍是大批量默认优先方向。
- `threading`：线程路径，继续保留给已证明不会触发 MySQL 实时读取或适合共享内存/映射缓存的场景。

组合引擎 `legacy` / `slot` / `slot_broker` / `broker` 不属于本改造对象，必须保持入口与语义不变。

### 11.2 采纳的改造方向

- 2026-05-04 已把 `BatchPlan` / `BatchBackendPolicy` 接入 `run_backtest_all_stocks()` 主链：backend 选择、guard 拦截、fallback 顺序与原因由 policy 显式记录，不再以 `_resolve_joblib_backend() -> (backend, guard_msg)` 二元组作为主接口。
- 2026-05-04 已统一 batch runner 侧 price cache 读取契约到 `slice_df(stock_code, start, end)`：mapping cache 进入 runner 前会被 `MappingPriceFrameCacheAdapter` 包装，并继续标记为需要 threading；`SharedPriceFrameCache` / 其他 slice cache 会被 `SlicePriceFrameCacheAdapter` 包装，并保留 shared worker proxy 能力。
- 2026-05-04 已新增 `BatchWorkerRuntime`，worker 内部以 `_WORKER_RUNTIME` 承载 params、shared proxy、shared proxy key 与 strategy key；旧 `_BATCH_WORKER_*` 私有变量与测试引用已移除。
- fallback 保留但规则已结构化：`fallback_backends` 描述实际尝试顺序，`guard_message` / `fallback_guard_message` 分开记录主 backend guard 与 loky 失败后的 threading guard；交易/净值/信号结果聚合保持原路径。
- 本轮选择直接替换主链而不是增加 `_run_backtest_all_stocks_vnext()` env gate；原因是改动范围限定在调度决策与 worker 状态承载，focused tests 已覆盖四种运行形态和既有 fallback 分支。

### 11.3 明确不做

- 不删除 `auto` / `serial` / `loky` / `threading` 任一形态。
- 不把 `threading` 改成“实验隐藏模式”；只把它的使用条件和 guard 结果显式化。
- 不修改单票回测、TopN、交易分段、净值合并、T+1 汇总或 skip diagnostics 的结果语义。
- 不借机统一四种组合引擎。
- 不引入通用 DI container、repository 层、统一缓存框架或常驻后台清理机制。

### 11.4 建议执行批次

1. 已完成：新增 `BatchPlan` / `BatchBackendPolicy` 的私有 dataclass、focused tests，并接入主链。
2. 已完成：新增 price cache adapter，冻结 `slice_df()` 契约；mapping/shared/runtime cache 都先通过 adapter 进入 worker。
3. 已完成：新增 `BatchWorkerRuntime`，在 worker 内部替代多变量全局状态；旧 initializer 入参外观保持不变。
4. 已取消：不再新增 `_run_backtest_all_stocks_vnext()` 私有入口，本轮已直接替换主链。
5. 进行中：已完成 focused batch tests；后续仍需补 offline smoke、perf smoke 与必要的小股票池实跑对照。
6. 已完成：旧 `_BATCH_WORKER_*` 兼容镜像已删除，测试迁移到 `_WORKER_RUNTIME` / `BatchWorkerRuntime`。

### 11.5 验证要求

```powershell
python -m pytest tests/test_engine_batch_support.py tests/test_batch_session_cache.py -q
python tests/test_offline_smoke.py
python tools/perf_smoke.py
```

触碰交易/净值/信号聚合边界时追加：

```powershell
python tools/check_topn_slice.py --date 2025-05-16 --top 10
```

- 具体命令与结果以 `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md` 的 `Batch BM` / `Batch BN` / `Batch BO` / `Batch BP` / `Batch BQ` / `Batch BR` / `Batch BS` / `Batch BT` / `Batch BU` / `Batch BV` / `Batch BW` / `Batch BX` / `Batch BY` / `Batch BZ` / `Batch CA` / `Batch CB` / `Batch CC` / `Batch CD` / `Batch CE` / `Batch CF` / `Batch CG` / `Batch CH` / `Batch CI` / `Batch CJ` / `Batch CK` / `Batch CL` / `Batch CM` / `Batch CN` / `Batch CO` / `Batch CP` / `Batch CQ` / `Batch CR` / `Batch CS` / `Batch CT` / `Batch CU` / `Batch CV` / `Batch CW` / `Batch CX` / `Batch CY` / `Batch CZ` / `Batch DA` / `Batch DB` / `Batch DC` / `Batch DD` / `Batch DE` / `Batch DF` / `Batch DG` / `Batch DH` / `Batch DI` / `Batch DJ` / `Batch DK` / `Batch DL` / `Batch DM` / `Batch DN` / `Batch DO` / `Batch DP` / `Batch DQ` / `Batch DR` / `Batch DS` / `Batch DT` / `Batch DU` / `Batch DV` / `Batch DW` / `Batch DX` / `Batch DY` / `Batch DZ` / `Batch EA` / `Batch EB` / `Batch EC` / `Batch ED` / `Batch EE` / `Batch EF` / `Batch EG` / `Batch EH` / `Batch EI` / `Batch EJ` / `Batch EK` / `Batch EL` / `Batch EM` / `Batch EN` / `Batch EO` / `Batch EP` / `Batch EQ` / `Batch ER` / `Batch ES` / `Batch ET` / `Batch EU` / `Batch EV` / `Batch EW` / `Batch EX` / `Batch EY` / `Batch EZ` / `Batch FA` / `Batch FB` / `Batch FC` / `Batch FD` / `Batch FE` / `Batch FG` / `Batch FH` / `Batch FI` / `Batch FJ` / `Batch FK` / `Batch FL` / `Batch FM` / `Batch FN` / `Batch FO` / `Batch FP` / `Batch FQ` / `Batch FR` / `Batch FS` / `Batch FT` / `Batch FU` 记录为准。

## 12. 全局状态显式化治理状态（2026-05-04）

### 12.1 决策

本轮接受较大改造，但仍不新增 manager / container / 后台清理机制。处理口径从“给裸全局补 reset/clear”升级为“把必要的可变状态放进显式 state object，保留兼容函数入口，并允许测试/嵌入场景创建独立 state”。

### 12.2 已完成

- `config/app_config.py`：`ConfigCache` 承载配置快照与锁；`get_config()` 兼容默认入口，同时支持传入独立 cache；`config_cache_scope()` 替代工具脚本直接改 `_CONFIG_CACHE`。
- `core/reset_registry.py`：`ResetRegistry` 承载 callback/default-callback/default-loaded 状态；原函数入口继续委托默认 registry。
- `backtest/signal/board_cache.py` / `core/market_timing.py`：`BoardTimeCache` / `IndexTimingCache` 替代裸 dict，并支持显式传入独立 cache。
- `core/strategy_runtime.py`：`LoadedStrategyCache` 替代裸策略实例 dict。
- `core/trade_state_machine.py`：`TradeStateRuntime` 承载 T+1 统计、JIT 解析与 JIT 开关缓存。
- `backtest/netvalue/positions.py`：`NetValueRuntime` 承载净值 JIT warning 与 close-return JIT 解析状态。
- `web/progress_state.py`：`ProgressState` 承载 Web 后台进度状态；`web/library.py` / `web/backtest_runner.py` 不再维护 `_progress + _lock`。
- 已补/迁移守卫：`tests/test_app_config.py`、`tests/test_reset_registry.py`、`tests/test_runtime_reset.py`、`tests/test_market_timing.py`、`tests/test_state_machine.py`、`tests/test_returns_calculator.py`、`web/tests/test_library_regressions.py`、`tests/test_web_session_exports.py`、`tests/test_web_progress_state.py`、`tests/test_batch_session_cache.py`。

### 12.3 明确不做

- 不把 config cache、timing cache、board cache、Web progress state 合并进一个全局状态管理器。
- 不在热路径自动调用 reset / clear。
- 不引入常驻后台清理线程。
- 不把测试 helper 改造成跨模块 fixture 框架；继续按触达点使用显式 API。

### 12.4 验证要求

```powershell
python -m pytest tests/test_app_config.py tests/test_reset_registry.py tests/test_runtime_reset.py web/tests/test_library_regressions.py tests/test_web_session_exports.py tests/test_web_progress_state.py -q
python -m pytest tests/test_engine_batch_support.py tests/test_batch_session_cache.py -q
python -m pytest tests/test_documentation_contracts.py -q
python tests/test_offline_smoke.py
```

# Strategy Lab

仓库内可复用的 Codex 批量策略工具。每个研究任务维护一份批次源码和结构/参数空间，
通用工具负责生成、分组、常驻 worker、原始行情复用、同源码特征复用、断点续跑和摘要导出。
金融执行继续使用主项目 V1 引擎。

## 先选择作者入口

- 固定公式的参数扫描：BATCH schema 1，`scaffold --template neutral`，count 为参数实例。
- 类型化结构搜索：BATCH schema 2，`--template composition`，count 为逻辑结构，实例用 variants-per-logic。
- 自由 Python 原生装配：MODULE_SPEC，`--template native`，count 为装配，实例用 variants-per-assembly。

三类来源都可使用 `check --source ... --profile ...` 和 `contract --source ... --profile ...`。
BATCH 使用 generate；native 使用 generate-module，再 audit-module。完成冻结后共用
run/resume、report、可选 screen 和独立 replay。原生当前作者入口见 [native_authoring.md](docs/native_authoring.md)。
已有独立策略目录仍使用 tools/multi_strategy_backtest.py；两条运行器只共享稳定资源测量机制，
各自保留装载、准入政策、账本和恢复语义。

Codex 自由编写函数、再由组合器装配为原生策略的新路线，配套材料见
[自包含可组合模块方案](proposals/native_module/README.md)：中性模板、原生装配参考、
作者指南与任务提示。MODULE_SPEC 已支持 `generate-module` 与 `audit-module` 的冻结生成和逐条原生编译，
原生中性起点使用 `scaffold --template native`；千组接线参考使用 `scaffold --template native-reference`。
百万接线参考为 `--template native-million`；generate-module/audit-module 支持 `--workers` 和 `--memory-budget-mb`，
以资源准入后的有界进程池编译、确定性单写者存储及完整内容摘要恢复执行，最终仍全量逐条审计。
原始选择容量只是上界，须按目标设计、去重并实际审计；小型 12 接线示例不能直接承担千组任务。
native 冻结库现已通过同一 run/resume/replay 执行账户；新库 v3 支持 `--variants-per-assembly K`，
count 保持装配数。公共候选接入、版本兼容和独立筛选见 [候选执行合同](docs/candidate_execution.md)。

需要百万级不同逻辑时，使用 [结构策略生成](docs/composition.md)：Codex 编写可扩展的算子/公式，
统一生成器组合类型正确的指标表达式、买卖条件和评分结构；结构去重后计数，参数实例另计。
schema 2 批次可显式 `scaffold --template composition`；默认 neutral 与 schema 1 参数流程继续适用。
结构候选复用既有候选账本和执行器，`replay --candidate-id` 可独立复跑一条冻结候选。

作者入口是 [AUTHORING.md](AUTHORING.md)，文档索引是 [docs/README.md](docs/README.md)。
初版支持普通 panel 信号策略的 curve，引擎为 legacy/slot/slot_broker/broker。
时序、横截面和合法的择时/风控声明遵循主框架；动态目标权重需要另行适配。

## Codex 生成不同逻辑

先让 Codex 查询完整能力和接线，再自由编写因果公式；参数枚举发生在公式结构确定之后。
不预设指标族、排名方向、变换或择时方法的优先级，也不要求每个策略使用所有能力。
schema 1 的不同公式使用不同的自包含批次源码；同一公式的参数变体共用源码和可复用特征。
schema 2 在同一冻结算子库内组合不同指标、条件与评分结构，结构选择由 search/rules 定义。

~~~powershell
python -m strategy_lab brief --output output/strategy_lab/authoring_brief.json
python -m strategy_lab scaffold --output research/strategy_lab/workloads/new_research/batch.py
~~~

`brief` 直接读取主框架的完整能力注册表、字段目录、配置 schema 和组合说明。
有固定条件时增加 `--profile <profile.json>`，按需重复 `--capability <id>`。
完整目录也保留当前批量适配器之外的框架能力；profile 指向其他执行形状时，简报明确报告适配状态和规范作者入口，
实际 run 仍拒绝未接通形状，不会改换用户引擎。
没有 profile 时明确返回 `requires_profile`，不会替用户选择日期、股票池或引擎；字段目录不表示实际输入已经提供。
可重复传入 `--run <运行目录>`，让下一轮作者看到已完成任务的能力覆盖和缺口。
标识符排序仅用于查找，不代表搜索优先级；覆盖缺口是参考信息，不是算法白名单。

默认 scaffold 为 `neutral`，不包含投资公式；作者填好特征、买卖和评分之前，check/generate 会拒绝占位 hooks。
`panel` 和 `cross_section` 保留为显式选择的参考/回归样例，不是生成逻辑的范围限制。
无需可调参数的固定公式允许 `parameter_grid={}`，其容量为 1，不要求人为添加窗口或阈值。

## 安装与入口

在主仓库、已有 JSHS 开发环境中执行：

~~~powershell
python -m pip install --no-deps --no-build-isolation -e projects/strategy_lab
python -m strategy_lab --help
~~~

所有命令均返回 JSON；执行进度写 stderr。strategy-lab 与 python -m strategy_lab 等价。
主仓库和子项目共用 Git 版本，默认复用主仓库 Python 环境。源码、参数和产物保持目录隔离。
未激活环境时，将命令中的 python 替换为主仓库 .venv/Scripts/python.exe，
避免误用另一个 Python 及不同的 NumPy/Numba 环境。

## 最小闭环

以下使用合成离线数据，仅验证执行与恢复，不是实际市场绩效证据：

~~~powershell
python -m strategy_lab scaffold --template cross_section --output research/strategy_lab/workloads/demo/batch.py
python -m strategy_lab fixture --output output/strategy_lab/demo_data
python -m strategy_lab check --source research/strategy_lab/workloads/demo/batch.py --profile output/strategy_lab/demo_data/profile.json
python -m strategy_lab generate --source research/strategy_lab/workloads/demo/batch.py --count 20 --seed 42 --output output/strategy_lab/demo_candidates
python -m strategy_lab run --batch output/strategy_lab/demo_candidates --profile output/strategy_lab/demo_data/profile.json --output output/strategy_lab/demo_run
python -m strategy_lab report --run output/strategy_lab/demo_run --csv output/strategy_lab/demo_run/summary.csv
~~~

默认 worker 私有预算 6 GiB，启动还需 1 GiB 主进程预留；不足会返回
blocked_memory 并保留待办。worker-memory-mb 应按实际完整任务峰值配置；
不能用缩小预算掩盖真实策略的内存需要。合成测试的资源规模不代表全市场回测。

目标设备总预算为 8 GiB、最多请求 9 个 worker 时，可显式增加：

~~~powershell
python -m strategy_lab run --batch output/strategy_lab/demo_candidates --profile output/strategy_lab/demo_data/profile.json --output output/strategy_lab/budgeted_run --workers 9 --memory-budget-mb 8192
~~~

`--memory-budget-mb` 是整批任务预算，不是每个 worker 的预算。准入同时核对宿主可用内存和父进程/worker 树 RSS，
保留 1 GiB 主进程准入余量；共享映射的 RSS 可能被重复计入，因此这是保守上界，不是唯一物理内存测量。
默认每 worker 6 GiB 时，8 GiB 总预算的 worker 上限为 1；其他 worker 预算须按真实峰值配置。
进度中的 resource_policy 报告请求数、预算允许上限和计量口径；上限不等于实际已启用并发。
预算不足保留 pending；单 worker 私有内存、整批预算与宿主保护都继续生效。
预算通过准入和 0.5 秒周期监测执行；操作系统的硬内存隔离由部署层提供。

恢复使用相同配置、源码和运行目录：

~~~powershell
python -m strategy_lab resume --batch output/strategy_lab/demo_candidates --profile output/strategy_lab/demo_data/profile.json --output output/strategy_lab/demo_run
~~~

生成中断使用 generate --resume；执行失败可用 resume --retry-failed。
max-proposals 和 max-tasks 可限制一次调用的工作量，剩余任务留待恢复。
schema 1 目标计数超过参数空间会直接报错；panel/cross_section 两个参考模板默认空间为 80 条。
schema 2 的结构空间由 search/rules 决定，规范化后接纳不足会明确 exhausted；参数不能补数。
默认中性模板需先完成公式。

## 每次研究由 Codex 修改什么

- `research/strategy_lab/workloads/<研究名>/batch.py` 保存公式、参数空间、必要的参数约束和能力声明。
- 对应 profile：显式日期、数据位置、引擎和固定执行条件。
- 研究结果说明：基于 run.sqlite 和导出的实际结果，记录失败与证据范围。

通用 src/strategy_lab/ 不是每次研究的生成产物。新需求超出工具合同才修改它，
并补测试与主仓库要求的门禁。

## 产物

生成目录包含一份冻结的 batch_source.py、manifest.json、candidates.sqlite
及固定大小的进度文件。每个参数组合是数据库记录。
结构批次的 candidates.sqlite 还含 logics 表；`--count` 按去重结构计数，
`--variants-per-logic` 指定每结构参数实例数。生成完成不等于已经执行百万次回测。
执行目录包含 run.sqlite、绑定源码/数据/配置/运行时的 run_manifest.json、
progress.json、有界 worker 数量的日志，以及原始行情映射目录。
报告从账本流式重建，不依赖解析控制台，也不重复提交已完成任务。

schema 1 在同源码 owner 下规范化参数去重；schema 2 另外规范化并去重逻辑结构。
两种模式都不宣称一般公式语义等价或经济独立，观测行为另行统计。
完成状态表示运行结束；不自动进行 promotion 或 sealed validation。

~~~powershell
python -m strategy_lab coverage --run output/strategy_lab/demo_run
~~~

coverage 流式读取已提交结果，分别列出源码 owner、公式语法分组、配置能力和有实际计时的执行阶段。
归一化语法分组只帮助识别参数/常量微调，不证明交易行为或经济逻辑独立。
声明能力不会自动计为实际执行；旧结果缺少证据时保持未知。输入核实、运行有效性和目标判断仍按主合同处理。

## 复用与限制

候选产物现在使用 schema 2：manifest 和数据库同时绑定生成 fingerprint、
候选内容及顺序摘要。旧 schema 1 不会被静默接纳；请保留旧目录，使用其中的冻结源码、
原 count 和 seed 在新目录重新生成，再创建新的运行目录。

批量择时只消费已冻结的本地参考输入。指数/板块 CSV 应先放入 profile 的 data_directory
或其 prices 子目录；板块成员 JSON 也参与身份检查。批量执行不会在缺少本地数据时在线兜底；
普通主入口未进入这个冻结作用域时仍保持原行为。当前适配器未绑定的 PIT snapshot 配置会明确拒绝。

`data_directory` 相对 profile 文件解析，省略时沿用配置的行情包目录。加载 profile 后，本地输入根属于该配置，
可在同一进程交替执行 A、B 两个研究会话。配置、股票清单、日历和择时行情使用同一绑定，独立 worker 在启动时接收其目录。
使用共同的 `PRICE_L2_CACHE_DIR` 时，各输入根的本地行情缓存分别保存。

实际 descriptor 会经过主框架运行时 preflight，不依赖作者手填能力列表来放行交易政策。
worker 启动时核对父进程冻结的代码和依赖身份，任务前后检查源码、安装元数据和数值环境。
变更触发 runtime_changed 并保留待办；每个结果同时记录 runtime_identity 和 runtime_guard_sec。
后者包含在 worker_duration_sec 中，不能重复相加。

- 同一 worker 只读复用原始行情。原生纯图优先调度与热 worker 的装配及已绑定特征参数匹配的待办。
- 使用 `--market-cache-dir` 保留跨批次只读映射。批次阶段、在途任务与提交次数见
  [批次计时和行情复用](docs/native_cache.md#批次计时和行情复用)。
- build_features 的结果按实际输入内容、冻结上下文、源码和特征参数复用，
  有字节数和条目数上限；不同信号阈值可以复用相同特征。
- 缓存进程内生效，worker 回收后重建；尚未实现跨 worker 的派生特征磁盘库。
- 指纹备忘只持有弱引用，不延长原始行情生命周期；只读视图仍必须具有完整封存的底层存储。
- 连续数值列直接通过缓冲区参与输入哈希，避免整列 bytes 临时复制；只有底层存储完整封存时复用指纹。
  `identity_hits`、`identity_hashed_bytes` 和 `identity_sec` 用于分开观察身份校验成本，不能当作回测加速证明。
- 框架的 cross_section_specs 仍由框架执行；原生显式纯图按完整依赖复用特征及截面节点，
  普通 Python hook 继续逐候选计算，见[原生缓存与测量](docs/native_cache.md)。
- 一份源码一个 batch owner；本工具不是任意外部 Python 的安全沙箱。
- 源码直查与样本编译不是完整因果性证明；实际回测继续保留框架不变量校验。

验证命令与具体证据边界见 [docs/validation.md](docs/validation.md)。

## 原生多实例、筛选与代表复跑

下面完整使用离线合成 fixture，生成 4 个装配、每装配 3 个活跃参数实例，真实执行 12 个独立账户。
示例预算按小型 fixture 指定，不能直接作为完整市场工作负载的预算。宿主内存不足保留 blocked_memory。

~~~powershell
python -m strategy_lab fixture --output output/strategy_lab/native_demo/data
python -m strategy_lab generate-module --source research/strategy_lab/workloads/native_account_demo/module.py --count 4 --variants-per-assembly 3 --seed 42 --output output/strategy_lab/native_demo/candidates
python -m strategy_lab audit-module --batch output/strategy_lab/native_demo/candidates
python -m strategy_lab run --batch output/strategy_lab/native_demo/candidates --profile output/strategy_lab/native_demo/data/profile.json --output output/strategy_lab/native_demo/run --worker-memory-mb 512 --feature-cache-mb 0 --export-observations --max-tasks 2
python -m strategy_lab resume --batch output/strategy_lab/native_demo/candidates --profile output/strategy_lab/native_demo/data/profile.json --output output/strategy_lab/native_demo/run --worker-memory-mb 512 --feature-cache-mb 0 --export-observations
python -m strategy_lab screen --run output/strategy_lab/native_demo/run --output output/strategy_lab/native_demo/selection --enable --method exact --threshold 0.95 --min-trades 0
python -m strategy_lab replay --batch output/strategy_lab/native_demo/candidates --selection output/strategy_lab/native_demo/selection --profile output/strategy_lab/native_demo/data/profile.json --output output/strategy_lab/native_demo/representatives --worker-memory-mb 512 --feature-cache-mb 0 --export-observations
python -m strategy_lab report --run output/strategy_lab/native_demo/representatives
~~~

screen 不带 --enable 时全保留；只有显式传 --selection 才改变新运行的候选集合。
收益相关性来自真实日净收益，事件重叠包含日期/股票/方向，缺失和失败保持未知。
大规模使用 --method lsh 的磁盘召回及精算，检查 index_audit 和未完成对数；没有全库无漏检保证。
选择是开发期证据，不能作为样本外验证。原候选库不改写，完整枚举和 exact 验收直接运行原库。
可重复的一键示例与固定同候选金融对照为 [native_account_workflow.py](examples/native_account_workflow.py)。

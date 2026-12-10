# Strategy Lab：批量策略工作规则

本项目位于主仓库内，沿用根 AGENTS.md。批量作者先读 AUTHORING.md，
再按需读 docs/README.md 和 src/strategy_lab/templates/。

- 用户要求自包含原生可组合模块时，在仓库根目录的 `research/strategy_lab/workloads/<研究名>/module.py` 创建源码。
  明确使用既有 BATCH_SPEC 时，在同一研究目录的 `batch.py` 创建批次定义。
  不为每个参数组合创建 Python 模块，不重写执行器、账户、费用或净值代码。
- 固定用户的日期、股票池、引擎、交易时点、费用和组合约束；运行配置放在独立 profile 中。
- 原生模块先读 docs/native_authoring.md，使用 scaffold --template native、MODULE_SPEC
  和自有 build_strategy；generate-module → audit-module 生成并逐条重建编译。
  native-reference 是已验证千组容量的可改写参考；小型 reference_module.py 只有 12 种接线。
  百万接线参考为 native-million。并行编译按确定性顺序单写者提交，保留内存准入、内容摘要恢复和最终逐条审计。
  先按目标设计有效容量，参数/改名/未使用选择不能补装配数。native v3 用 variants-per-assembly
  分开指定活跃参数实例数；冻结候选通过公共 run/resume/replay 执行 signal panel + curve。
  版本兼容与独立筛选见 docs/candidate_execution.md；近似筛选默认关闭，不能用选择清单替代全量 exact 验收。
- 既有批次使用 BATCH_SPEC、类型化参数和 BatchSignalStrategy。
  特征函数只能读取传入的特征参数；信号函数读取完整的只读参数。
  多逻辑结构搜索使用 BATCH_SPEC schema 2 与 CompositionSignalStrategy；由同一冻结来源的
  OPERATORS/search 组合逻辑，count 按规范化结构计数，参数实例和观测行为另计。
- 时序、横截面、排名、择时等以主框架能力合同为准；未知输入或未接通能力明确失败。
  普通信号适配器不能伪装动态目标权重、single 或 fixed_rebalance。
- 不修改调用方行情，不重排行键，不使用未来数据；输出与输入等长且按原位置对齐。
  不返回与输入或已有特征共享存储的输出；评分引用特征时显式复制。
- 不写全局可变策略状态，不在公式内访问网络、文件或启动进程。
- 生成完成只证明该阶段实际执行的检查；completed 不代表绩效合格或正式验证通过。
- 批次源码、数据或有效配置变化后创建新批次/运行；不绕过恢复身份检查。
- 既有 BATCH_SPEC 按 AUTHORING.md 的 check → generate → run/resume → report 流程执行。
  明确区分合成 fixture、真实数据、缓存命中与实测性能；不能把 quick 当性能证明。
- 公式、指标和条件数量不设人为棘轮限制；资源上限由实际内存预算和运行时准入控制。
- 修改通用工具时运行 python -m pytest projects/strategy_lab/tests -q，
  并从主仓库运行变更规划器及其要求的作者/离线/性能检查。

# Engine V3 Incubation Status (2026-04-12)

## 1. 文档定位

本文件用于关闭当前这一轮 V3 初始孵化，并把“已经完成什么、明确没有完成什么、下一阶段应从哪里继续”冻结下来。

它不是新的总规划，也不是新的大范围需求清单，而是当前 V3 孵化状态的正式收口文档。

相关文档：
- 总规划：`projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md`
- 工作流规则：`projects/engine_v3/docs/ENGINE_V3_CHANGE_WORKFLOW_RULE_2026-04-11.md`
- 最近一轮实施记录：`projects/engine_v3/docs/archive/ENGINE_V3_PHASE2_BRIDGE_AND_CLI_PLAN_2026-04-12.md`

## 2. 当前结论

截至 2026-04-12，V3 已完成“独立孵化原型”的第一阶段闭环，但还没有进入可替换 V1 或可直接承担真实主战场的阶段。

当前可以正式确认：

- V3 已经不是纯文档空壳，而是有最小可运行链路的独立子项目
- V3 已经具备 `template -> StrategyIR -> fixture research -> ResearchResult -> V2 placeholder payload` 的闭环
- V3 已经具备本地 CLI，方便后续独立孵化，不需要依赖主项目入口
- V3 仍然只是 benchmark-first prototype，不是生产研究引擎，也不是 V1 替代品

## 3. 已完成的孵化里程碑

### 3.1 Phase 0 - benchmark freeze

已完成：

- 主战场 workload manifest 骨架
- 首批 baseline 采样记录
- benchmark 规范与目录结构

对应文档：

- `projects/engine_v3/docs/ENGINE_V3_BENCHMARK_FREEZE_SPEC_2026-04-11.md`
- `projects/engine_v3/docs/archive/ENGINE_V3_PHASE0_MANIFEST_FREEZE_PLAN_2026-04-11.md`
- `projects/engine_v3/docs/archive/ENGINE_V3_PHASE0_BASELINE_SAMPLING_PLAN_2026-04-11.md`

### 3.2 Phase 1 - contracts and scaffold

已完成：

- `StrategyIR`
- `ResearchRequest`
- `ResearchResult`
- dataset catalog skeleton
- benchmark runner skeleton
- template compiler placeholder

对应代码：

- `projects/engine_v3/src/engine_v3/api/`
- `projects/engine_v3/src/engine_v3/data/`
- `projects/engine_v3/src/engine_v3/benchmarks/`
- `projects/engine_v3/src/engine_v3/compiler/`

### 3.3 Phase 2a - local executable prototype

已完成：

- fixture CSV research execution
- 受限表达式求值器
- V2 placeholder bridge payload
- 本地 CLI：
  - `dry-run-workload`
  - `compile-template`
  - `run-fixture`

对应代码：

- `projects/engine_v3/src/engine_v3/research/`
- `projects/engine_v3/src/engine_v3/bridges/`
- `projects/engine_v3/src/engine_v3/cli.py`

## 4. 当前可实际使用的能力

当前 V3 可以做的事：

- 读取 V3 frozen benchmark manifest，并做 workload dry-run
- 把模板 JSON 编译成结构化 `StrategyIR`
- 用 fixture CSV 跑通最小 research execution
- 输出结构化 `ResearchResult`
- 生成发往 V2 的 placeholder validation payload
- 通过独立 CLI 在本地反复验证这条最小链路

当前 V3 不能做的事：

- 不能直接读取真实主战场列式快照并做高吞吐批量研究
- 不能调用真实 V2 execution engine
- 不能替换 V1 主链
- 不能作为 AI 自由 Python 回测主逻辑的承载层

## 5. 测试与验证状态

当前冻结的最小验证命令：

```bash
python -m pytest projects/engine_v3/tests -q
```

本次收口前的结果：

- `23 passed`

当前测试已覆盖：

- contract skeleton
- dataset catalog
- benchmark runner dry-run
- template compiler placeholder
- fixture research execution
- V2 bridge payload
- local CLI

## 6. 明确延后的事项

以下事项保留在下一阶段，不纳入当前这轮初始孵化完成条件：

- 真实列式数据面：Parquet / Arrow / DuckDB / Polars
- 面板数组内核与批量 ranking kernel
- 真实 benchmark 执行而不只是 dry-run
- 真实 `StrategyIR -> V2 adapter`
- AI operator / prompt / template version workflow
- 与主项目 `main.py` 的任何接入
- 任何“先替换 V1 再补能力”的倒序推进

## 7. 停线原则

当前这一轮在这里停住是合理的，因为继续往下做很快会跨入更重的结构性改造：

- 一旦进入真实数据面与数组内核，就不再是低成本脚手架补齐，而是正式进入下一阶段工程
- 一旦接真实 V2 adapter，就必须同步处理更严格的契约、诊断、对照报告与误差口径
- 一旦尝试接主项目入口，就会把孵化线和主链耦合，破坏当前独立孵化边界

因此，本轮收口后，V3 的状态应定义为：

- 初始孵化完成
- 独立原型成立
- 下一阶段需重新开文档、重新冻结范围，再进入真实 data plane / kernel / adapter 实施

## 8. 下一阶段建议顺序

如果继续推进，建议顺序固定为：

1. 真实 benchmark 数据适配
2. 列式 loader / panel projection
3. research ranking kernel
4. 真实 benchmark 执行与对照报告
5. 真实 V2 validation adapter
6. AI template operator 路径

## 9. 本文关闭条件

本文写入后，表示当前 V3 初始孵化阶段正式关闭。

后续任何新一轮 V3 开发，都必须：

- 先新增新的轮次文档
- 明确本轮只推进哪一小段
- 回写进度并更新 `projects/engine_v3/docs/README.md`
- 仅提交 `projects/engine_v3/` 下的改动

# Engine V3 Continue Decision (2026-04-13)

## 1. 文档定位

本文件用于正式整理截至 2026-04-13 的判断：

- V3 现在是否需要继续推进
- 如果不继续，为什么应暂停
- 如果继续，必须由哪些明确触发条件驱动

它不是新的总规划，也不是新的实施文档，而是当前阶段的决策收口文档。

相关文档：

- 总规划：`projects/engine_v3/docs/ENGINE_V3_MASTER_PLAN_2026-04-11.md`
- 初始孵化收口：`projects/engine_v3/docs/ENGINE_V3_INCUBATION_STATUS_2026-04-12.md`
- 最近代码轮次：`projects/engine_v3/docs/ENGINE_V3_PHASE4_COLUMNAR_LOADER_SKELETON_PLAN_2026-04-13.md`

## 2. 当前事实状态

截至 2026-04-13，V3 已经从“独立原型”继续推进到了“data-plane skeleton 已建立”的阶段。

当前已具备：

- 独立子项目边界：`projects/engine_v3/`
- benchmark manifests 与首批 baseline 骨架
- `Template -> StrategyIR -> ResearchRequest -> fixture research -> ResearchResult`
- local benchmark batch / compare / leaderboard / gate / promotion / validation payload
- validation payload `schema_version`
- gate / promotion JSON rules-file
- logical snapshot materialization plan
- materialized snapshot manifest summary
- materialized slice plan
- thin columnar loader skeleton target
- 独立 CLI

当前最新代码提交：

- `00d8dfa feat(engine_v3): add columnar loader skeleton`

当前最近一次全量验证结果：

```bash
python -m pytest projects/engine_v3/tests -q
```

结果：

- `85 passed`

## 3. 正式判断

### 3.1 结论

当前 **不需要无条件继续推进 V3**。

更准确的结论是：

- V3 值得保留并冻结当前成果
- V3 不适合继续沿“低风险外围 skeleton”无限前推
- V3 只有在明确触发条件出现时，才值得进入下一主线

### 3.2 解释

原因不是 V3 做得不好，而是：

- 它已经跨过“概念验证不足”的阶段
- 再往下推进，就不再是低风险外围补齐
- 下一步会进入真实数据面与正式执行验证的高成本区

因此，当前最合理的策略不是“继续做一点总没坏处”，而是“在正确的触发条件到来前先停住”。

## 4. 为什么现在适合暂停

### 4.1 已完成部分已经足够支撑下一阶段入口

当前 V3 已经不缺外围契约与入口骨架。

继续补更多 planning / handle / placeholder 层，边际收益会快速下降。

### 4.2 再往下就是高成本真问题

下一阶段真正要面对的是：

- 真实 parquet / arrow 数据读取
- 真正的列式切片与字段投影
- 真 benchmark workload 在真实 data plane 上执行
- research kernel 与真实数据面的对接
- 真实 V2 validation adapter

这些不是“再补一个轻量 helper”能解决的，而是正式工程主线。

### 4.3 若没有明确触发条件，继续推进容易形成新的结构债

如果现在继续做，最容易出现的问题是：

- 为未来假想需求提前造系统
- 形成新的外围抽象堆积
- 把 V3 从“健康孵化”推向“提前工程化”

## 5. 什么时候值得继续

只有出现以下任一条件，才建议重新开启 V3 主线：

### 触发条件 A：真实 materialized snapshot 已准备好

即：

- 本地已经有稳定的 snapshot 导出产物
- manifest 与 artifact layout 已固定
- 可以用真实文件做一次正式 data-plane 验证

这是最强、最自然的继续触发条件。

### 触发条件 B：V1/V2 在研究吞吐上已成为真实瓶颈

即：

- 当前研究/搜索工作已被吞吐拖慢
- 继续在 V1/V2 上优化的收益明显下降
- V3 的独立 data-plane / kernel 能带来实际收益

### 触发条件 C：已经决定投入连续多轮，把 V3 推进到真实 data plane

即：

- 不是“顺手再补一点”
- 而是明确接受接下来几轮将进入：
  - 真实 loader
  - 真实切片
  - 真实 benchmark execution

如果没有这个投入决心，就不应继续扩 V3。

## 6. 如果重启，建议顺序

一旦触发继续条件，建议下一主线按以下顺序推进：

1. 真实列式文件级元信息读取
2. 极薄真实列式读取入口
3. 真实字段投影 / 时间窗切片
4. 把真实 data plane 接到受控 benchmark execution
5. 再进入 research kernel 与 V2 validation adapter

这里有一个关键约束：

- 不要继续新增更多外围 placeholder
- 一旦重启，就应开始解决真实数据面问题本身

## 7. 当前建议动作

当前建议采取的正式动作是：

1. 冻结 V3 当前状态
2. 保留现有文档、测试与提交基线
3. 暂停无条件继续推进
4. 等真实触发条件出现后，再重新开新轮文档进入下一主线

## 8. 最终结论

一句话结论：

- V3 现在已经“够健康，可以停”
- 但还没到“必须继续做”的程度

更完整地说：

- V3 的原型孵化是成功的
- V3 的 data-plane skeleton 也已经搭起来了
- 现在最合理的不是继续补外围，而是等待真实 snapshot / 真实瓶颈 / 明确投入，再进入真正昂贵但必要的下一阶段

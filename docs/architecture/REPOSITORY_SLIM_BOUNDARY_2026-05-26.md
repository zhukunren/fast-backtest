# 仓库瘦身边界（2026-05-26）

本文档回答“当前项目是否过于臃肿”之后的执行边界。目标不是删除历史，而是把日常入口、活跃事实和实验/审计材料分开，降低误读和误改成本。

## 1. 当前判断

仓库整体偏重，核心回测链路仍可控。

- 全仓库文件约 1276 个。
- 主要体量来自外围轨道：`projects/`、`research/`、`tests/`、`web/`、`docs/`。
- 主执行链核心目录相对可控：`core/`、`backtest/`、`app/`。
- `web/user_workspaces/` 属于运行时快照，不属于源码审计资产；当前快照已外移到 `D:\tmp\repo_slim_archive\web_user_workspaces_20260527_131315`。

因此当前瘦身优先级不是先砍核心代码，而是收窄入口、标清子系统状态、抑制新文档和实验轨道继续膨胀。

## 2. 七项执行边界

1. 日常入口只认短链路：
   - `docs/ACTIVE_ENTRYPOINTS.md`
   - `docs/handbook.md`
   - `docs/architecture/CURRENT_ARCHITECTURE.md`
   - `docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md`
   - `tools/README.md`

2. 根 `README.md` 只保留快速入口和当前事实，不再继续扩写长篇 V2/V3/AI/Web 历史。

3. `projects/engine_v2/docs/README.md` 继续作为 V2 唯一索引。V2 历史计划文档可保留审计价值，但不得再被根文档平铺成当前事实入口。

4. `projects/engine_v3/` 当前视为冻结孵化快照。根文档只保留 V3 总览、冻结状态、流程规则和 benchmark 规范；历史 Phase 0-4 实施记录只从 `projects/engine_v3/docs/archive/README.md` 进入。

5. `research/` 是独立研究子系统，不属于主回测运行时。新增实验必须有明确入口或输出目录，默认写入 `research/_runs/`，不把临时搜索脚本继续散落到主路径；现有源码不做无审计批量搬迁。

6. `web/`、`ai/`、`docs/agent/` 和 `integrations/agent_runtime/` 必须显式标注当前状态：生产入口、维护期、过渡骨架或历史实现参考。新增能力只能挂到对应子系统索引，不得把根 README 变成子系统全量说明。

7. 防回潮规则：新增或扩写文档时，必须先回答三件事：
   - 是否是当前事实入口？若不是，放入子系统索引或 archive。
   - 是否改变使用方式、验证协议或主执行边界？若是，同步更新对应索引和测试守卫。
   - 是否有可复现验证命令？若没有，不得写成“已完成”。

## 3. 允许动作

- 更新短入口、索引和状态标签。
- 将明显 superseded 的计划移入 archive，并同步交叉引用。
- 给子系统 README 增加“当前状态 / 非主线边界 / 验证入口”。
- 增加轻量测试守卫，防止入口文档再次漂移。
- 将运行时快照、用户 workspace、临时导出等非源码资产移出仓库，外部位置必须记录在索引或本边界文档中。
- 大体量历史文档如需进一步减重，可在明确审批后导出到外部 artifact、独立历史分支或压缩包；在此之前，仓内 archive 保留审计入口。

## 4. 禁止动作

- 为了瘦身删除测试或验证资产。
- 在没有交叉引用审计的情况下批量移动历史文档。
- 以“整理”为名新增 facade / manager / pipeline / plugin 层。
- 把 `research/`、`web/`、`ai/` 的实验状态写成主执行链事实。
- 为了降低文件数而批量删除 `research/` 源码、V3 benchmark fixture、V2 审计记录或 Web/agent 当前索引。

## 5. 验证

文档入口和防回潮规则改动后，至少运行：

```powershell
python -m pytest tests/test_documentation_contracts.py -q
```

若触碰交易、合并、执行或缓存逻辑，按 `docs/ACTIVE_ENTRYPOINTS.md` 的验证命令追加回归。

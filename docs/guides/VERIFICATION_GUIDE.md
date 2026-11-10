# 验证指南

Status: active
Last verified: 2026-11-10
Authority: reference

验证路由的机器来源是 `config/change-impact.json`，工具特殊归属来自 `config/module_inventory.json`。
本页说明如何读取和执行计划；完整命令与长任务进度由 [项目手册](../handbook.md#11-验证)维护，
改动矩阵见 [CHANGE_RECIPES](../CHANGE_RECIPES.md)。

## 默认流程

在项目根目录先生成计划：

```powershell
python tools/verify_changed.py
```

默认只输出变更路径、匹配规则、权威文档、本地 gate 与 CI 要求，不启动测试，也不证明安装或代码通过。
需要执行可自动化的本地 gate 时使用：

```powershell
python tools/verify_changed.py --execute
```

显式检查一组文档可使用 `--paths docs/README.md docs/handbook.md`；该参数只限定此次规划输入，
不代表工作树中的其他改动已通过验证。规划器未分类的路径必须按 fail-closed 提示完成广泛验证。

## 如何选择验证范围

- 活动文档、索引和一般使用说明：文档合同；同时核对路径、锚点、命令参数和当前实现。
- generated 策略普通迭代：本轮真实目标回测，保留失败反馈和无效原因。
- 模板、scaffold、公共作者 API、Codex 工具或作者资料：完整 `llm_authoring_gate` 与相关定向回归。
  门禁持续覆盖 rule/factor/panel scaffold、六个 canonical 命令、结构化产物和 offline 执行链。
- 框架、panel、缓存、状态、净值与批量调度：按规划器选择离线及 quick 诊断；金融行为变化追加可复现对照。
- Web 后端、前端、配置与依赖：执行各自路由的真实消费者检查，不能仅凭文档测试通过。
- 论文、冻结输入、正式金融或性能证据：按所属协议检查，pilot 和局部诊断不能替代正式证据。

当前执行计划若有用户授权的分阶段验收时机，按该计划和 `AGENTS.md` 执行；延期项目保留待验状态。

## 结果判读

`verify_changed --execute` 会运行可自动化项，仍需人工的目标回测等会单独列出。
默认只规划的退出成功表示路由成功；quick 成功只证明命令和测量链完成，不证明性能非回退。

每条结论应对应实际命令、退出状态和报告。失败、skip、缺资源与未运行分别记录，不能写成全部通过。
报告中的阶段编号和心跳用于定位运行位置，不能换算成总耗时百分比。

## CI 与发布

普通 push/PR 的产品 required CI 保留全量产品、覆盖率、类型、前端等既有要求。
canonical 性能和外部证据由 additional 协议维护；本地规划器不能替代 required CI。
完整门禁可在本地显式运行，参数以 `python tools/full_quality_gate.py --help` 为准；
发行候选的源码身份、结构化证据和额外检查见 [发布候选](../full/release_candidate.md)。

## 定位失败

- 先从首个失败步骤与原始输出定位原因，再运行对应测试文件或完整 node id。
- Windows 编码和 `WinError 1314` 的判读见 [排障说明](../TROUBLESHOOTING.md#windows-测试环境)。
- 测试组织、合成数据与金融不变量见 [测试指南](../TESTING.md)。
- 数据、账户、发布与研究证据要求见 [验证合同](../validation/pydantic.md)。

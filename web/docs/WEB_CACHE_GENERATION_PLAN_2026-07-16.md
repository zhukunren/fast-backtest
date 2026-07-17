# Web Cache Generation 收口计划

状态：实施完成（D4 Web cache 子项）  
日期：2026-07-16

## 背景

V1 装配式回测已经切换到 schema-v2 `RunResult` 和后端 immutable artifact
generation，但 Web 策略库仍从 `web/strategy_library/<name>/cache/` 逐文件读写
平面 JSON。当前布局没有 generation 身份、完整清单、哈希校验或原子 current
切换，读者可能在多文件更新期间观察到混合代际数据；旧 schema-v1 缓存也会被
健康检查误判为有效。

## 目标

- 为每个策略建立独立的 Web cache release、immutable generation、`READY` 和
  原子 `current` 指针。
- 为 `meta`、`net_value`、`trades`、`daily_holdings`、`market_state`、
  `positions` 和 `position_changes` 建立显式 schema-v2 合同。
- 读侧只接受 current generation，并校验版本、清单、大小和 SHA-256；不回退读取
  旧平面缓存。
- 成功、无信号和失败回测都通过同一发布协议，发布失败时保持旧 current 不变。
- 保持 run metadata 的现有凭据脱敏，并让 config.ini 响应对未来误放的
  password/token/secret/key 等字段 fail closed。
- 提供检查、清理、重建、激活和资源测量入口，并让目录健康状态暴露 generation
  身份与校验结果。
- 修复目录轮询抖动、回测启动网络错误和非法对比 URL 三项高优先级前端问题。

## 范围

- `web/` 策略库 cache writer、reader、catalog/health、API 及工具。
- Web cache manifest/current/READY 协议和回滚激活能力。
- config.ini 响应的防御性凭据脱敏。
- 从显式 `RunResult` 生成 positions/position changes，不读取 DataFrame attrs。
- Vue 目录回测状态与对比页输入校验。
- Web 使用文档、索引和 D4 状态说明。

## 非范围

- 不修改策略信号、交易语义、净值口径或 engine preset。
- 不迁移旧 schema-v1 JSON 为新结果；新 generation 必须由当前 writer 生成。
- 不在本轮宣称整个 D4/D5 完成。真实数据 A/B、配对 RSS 和完整旧 release
  rollback drill 仍按主架构计划单独验收。
- 不继续扩展隐藏的实验详情页或新增策略生成工作台。

## 实施步骤

1. 冻结 Web cache 文件目录、schema、manifest 和 current 指针合同。
2. 实现 staging、校验、READY、原子发布、current 解析、tamper 拒绝和激活回滚。
3. 将策略成功/失败 cache writer 与全部 reader 切换到 generation。
4. 补齐 positions/position_changes 的显式版本化 payload。
5. 保留 run metadata 脱敏合同，并在 config.ini 响应边界增加防御性脱敏。
6. 适配 catalog health、clear/clean/rebuild 工具并输出结构化重建报告。
7. 修复前端高优先级状态与对比校验问题。
8. 更新文档并执行单元、集成、前端构建和性能门禁。

## 风险与回滚

- **旧缓存不可见**：这是 breaking cutover 的预期行为。切换前归档旧 `cache/`，
  然后用当前版本全量重跑；运行时不提供旧格式 fallback。
- **发布中断**：所有文件先进入 staging，完整校验后才写 READY 并原子替换
  current；异常只清理 staging，不改变旧 current。
- **新 generation 损坏**：reader fail closed；可通过管理工具激活上一份已验证
  READY generation。
- **磁盘增长**：重建报告记录 generation 大小；清理工具只删除明确选中的策略
  generation 根，且先校验路径 containment。

## 验证方案

- generation 单元测试：不可见 staging、原子发布、缺文件、非法 schema、hash
  篡改、current 损坏、失败恢复、回滚激活和排序确定性。
- Web 集成测试：目录、详情、曲线、交易、持仓、市场状态、复盘、失败 cache、
  clear cache 和 health 全部通过 current generation。
- 前端：`npm run typecheck`、`npm run build`，并验证轮询失败保留运行态、启动
  异常提示、对比只接受 2-4 个存在且有曲线的策略。
- 项目门禁：离线 smoke、`tools/perf_smoke.py`；由于 cache/集成路径受影响，追加
  `tools/hotpath_smoke.py`。

## 进度记录

### 2026-07-16

- 已完成 schema-v2 Web cache catalog、payload 合同、staging/manifest/READY/current、
  hash 校验、原子发布、失败 generation、显式回切和旧平面缓存归档。
- 所有目录、详情、曲线、交易、持仓、市场状态、复盘和健康检查 reader 只读取
  manifest 登记文件，并在一次逻辑读取内固定同一个 generation；不提供 schema-v1
  fallback。
- `positions` 和 `position_changes` 从显式 `RunResult` execution payload 投影；
  config API 对 password/token/secret/key 等字段防御性脱敏。
- 前端已修复轮询网络抖动、启动错误处理、非法对比 URL，并补齐目录搜索、筛选和排序；
  详情页回测完成后自动刷新，删除或禁用无后端能力的假操作。
- 旧 `cache/` 已在 Windows 权限中断前后的两个批次归档到各策略的
  `cache_archive/schema-v1/20260716_135017/` 与 `20260716_141945/`；两批合计覆盖
  14 个策略。全量重建报告：`output/tools/web_cache_rebuild/final.json`。
- 真实重建结果：14/14 成功，耗时 `1085.474837s`，generation 总大小
  `25,261,630 bytes`，进程树峰值 RSS `8,317,964,288 bytes`。
- 收紧合同后的 generation list 为 14 valid、0 invalid、0 missing；严格策略库健康检查
  为 14 ok、0 issues。

## 最终验证

- Web/backend 当前聚焦回归：`154 passed`。
- generation 单元测试：`16 passed`，覆盖错误 schema/shape、缺失净值、hash 篡改、
  manifest 外文件不可见、失败切换、回切和单请求 generation 固定。
- `python tests/test_offline_smoke.py`：通过。
- Ruff：通过；前端 `npm run typecheck`、`npm run build`：通过。
- `python tools/audit_frontend_bundle.py`：通过，最大 manifest JavaScript chunk
  `307,105 bytes`，门槛 `500,000 bytes`。
- `python tools/perf_smoke.py`：最终标准命令通过，核心耗时中位数 `0.050s`，低于约
  `0.0648s` 上限；进程树 RSS `92.2 MiB`，低于约 `94.6 MiB` 上限。未修改 baseline。
  此前 `0.099s` 样本与 8.32 GB 全量重建及并行任务重叠，所有阶段同步放大，已判定为
  调度竞争污染。
- `python tools/hotpath_smoke.py`：schema-v2 测量合同已改为 3 轮 x 5 个至少 100ms
  的墙钟批量样本，固定 3 次预热、每批回收并暂停循环 GC、取最小单位调用耗时，并保留
  进程 CPU 诊断；未放宽 50% tolerance。协议单测 `25 passed`，canonical baseline 在
  空闲窗口重捕获后，7 次独立标准命令及最终标准门禁全部通过。稳定性报告位于
  `output/tools/hotpath_wall_min_direct_1.json` 至 `_7.json`，最终报告为
  `output/tools/hotpath_wall_min_final.json`。
- Python Playwright + 本机 Chrome 验证 1440x1000 与 390x844 两种视口下的目录、
  详情、持仓锚点和对比页；8 个页面状态、console/page error、失败请求、HTTP 4xx/5xx、
  横向溢出、交互重叠、控件裁切和空白 canvas 检查全部通过。报告与截图位于
  `output/tools/web_visual_smoke/`。

## 剩余 D4 风险

- 本计划完成的是 Web cache/integration 子项，不表示整个 D4/D5 完成。
- 固定真实数据旧/新候选 A/B、配对 RSS 和完整旧 release rollback drill 仍需在最终
  clean candidate/self-hosted 环境执行。
- 约 40-50ms 的离线性能 fixture 对 Windows 调度竞争较敏感；完整重建、测试、服务和
  `perf_smoke` 必须串行执行，不能用污染样本刷新 baseline。
- hotpath case 低至亚毫秒级；schema-v2 已用长批次、GC 隔离和最小样本消除单向调度噪声，
  但 release 证据仍应与全量重建、coverage 和服务验收串行执行，避免系统竞争掩盖诊断信息。

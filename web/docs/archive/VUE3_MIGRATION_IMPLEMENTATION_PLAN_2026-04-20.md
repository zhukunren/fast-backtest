# Web 子系统 Vue 3 渐进迁移实施方案

## 1. 背景

当前 `web/` 子系统前端主要由以下部分组成：

- `web/templates/index.html`
- `web/static/library.js`
- `web/server.py` 提供 Flask 页面与 API

现状特点：

- 前端脚本体量已较大，`library.js` 已承载列表页、详情页、对比页、图表、每日持仓、交易记录等多类职责
- 状态管理以全局变量、DOM 查询和字符串模板拼接为主
- 页面交互功能仍在持续增加，维护复杂度持续上升

因此，适合引入 Vue 3 做渐进式迁移，而不是一次性整站重写。

## 2. 目标

- 在不破坏现有 Flask + API 结构的前提下，为 `web/` 子系统搭建 Vue 3 前端骨架
- 建立可渐进替换的前端工程目录与开发方式
- 先迁移高频变更区域，再迁移复杂详情区与图表区
- 在迁移过程中保持现有功能可用、接口口径稳定

## 3. 非目标

- 本轮不进行整站 SPA 重写
- 本轮不移除现有 `web/templates/index.html` 与 `web/static/library.js`
- 本轮不改动回测内核、导出链路和 Flask API 契约
- 本轮不要求 Vue 前端立即替代当前生产页面

## 4. 迁移原则

1. 后端先稳定，前端渐进替换
2. 先列表页，后详情页，再到图表区
3. 每一阶段都必须可独立验证、可回滚
4. API 契约优先复用，避免前后端同时大改
5. 文档先行，进度回写

## 5. 推荐目录规划

计划新增目录：

```text
web/
  frontend/
    package.json
    vite.config.ts
    tsconfig.json
    index.html
    src/
      main.ts
      App.vue
      api/
      components/
      features/
      styles/
```

说明：

- `web/frontend/` 用于承载 Vue 3 + Vite 工程
- 现有 Flask 页面继续保留
- Vue 工程初期仅作为迁移骨架与新页面实验场，不直接替换现有模板

## 6. 分阶段实施

### Phase 0：准备期

- 建立文档索引与文档先行规则
- 建立 Vue 3 前端工程骨架
- 确定 API 适配层与目录结构

### Phase 1：列表页迁移

目标：

- 迁移策略卡片列表
- 迁移批量回测状态栏
- 迁移卡片级回测区间与对比选择

交付：

- `StrategyLibraryPage`
- `StrategyCard`
- `CompareToolbar`
- API：`/api/library`、`/api/backtest/*`

### Phase 2：详情页非图表区域迁移

目标：

- 迁移详情页非图表区域
- 包括账户摘要、每日持仓、当日交易记录、历史表、筛选与导出控件

### Phase 3：图表迁移

目标：

- 将 ECharts 封装到 Vue 组件中
- 保留现有十字光标、区间框选、点击联动、每日持仓同步能力

### Phase 4：收口

目标：

- 评估是否切换默认入口到 Vue 页面
- 保留旧页面作为回滚路径，直到新页面稳定

## 7. 风险与缓解

### 风险 1：交互回归

缓解：

- 不直接删旧页面
- 每一阶段只替换一类视图
- 保持 ECharts 逻辑最后迁移

### 风险 2：API 契约漂移

缓解：

- 先抽离前端 API 层
- 不在同一轮同时大改前端与 Flask 输出结构

### 风险 3：迁移期双栈维护成本上升

缓解：

- 明确阶段边界
- 仅在新功能或高频变更区优先迁移
- 保证每阶段都有“完成定义”

## 8. 验证方案

每阶段至少验证：

- 页面能启动
- API 能联通
- 当前阶段组件能独立渲染
- 现有 Python 回归测试不回退
- 文档与代码结构一致

## 9. 当前轮实施范围

### Round 1（已完成）

执行内容：

1. 建立 `web/docs/` 文档索引
2. 建立 `web/` 子系统文档先行规则
3. 搭建 Vue 3 前端骨架
4. 为后续列表页迁移预留 API 层与组件目录

不做：

- 切换现有 Flask 页面入口
- 用 Vue 接管详情页
- 用 Vue 替换现有图表逻辑

### Round 2（本轮开始）

目标：

- 开始 Phase 1：把 Vue 列表页从“只读骨架”推进到“可交互的迁移页”

计划范围：

1. 接入 `/api/backtest/status`
2. 接入 `/api/backtest/run`
3. 迁移多策略对比选择与工具栏
4. 迁移卡片级回测区间输入与提交
5. 迁移列表页批量回测、单策略回测、跳转到现有详情/对比页

本轮不做：

- Vue 接管详情页
- Vue 接管 `/compare` 页面内容
- Vue 接管 ECharts 交互
- 新增后端 API 结构改造

### Round 3（本轮开始）

目标：

- 开始 Phase 2：把详情页从“完全依赖旧版原生 JS”推进到“Vue 可承载首批非图表区域”

计划范围：

1. 在 Vue 前端识别 `/strategy/<name>` 路径
2. 新增详情页 API 适配层，复用现有 Flask API：
   - `/api/library/<name>/detail`
   - `/api/library/<name>/trades`
   - `/api/library/<name>/holdings`
   - `/api/library/<name>/metrics`
3. 建立 Vue 详情页首版壳子，优先迁移非图表区域：
   - 策略标题 / 状态 / 基础绩效摘要
   - 衍生指标摘要
   - 每日持仓日期切换
   - 当日账户摘要
   - 当日持仓表
   - 当日交易记录
   - 历史持仓表首版只读展示
   - 完整账单记录首版只读展示
4. 明确图表区仍属于下一阶段迁移，当前只保留占位说明

本轮不做：

- Vue 迁移 ECharts 净值图
- Vue 迁移十字光标 / 框选 / 图上联动
- Vue 接管 `/compare` 图表页
- 新增或修改后端 API 契约
- 替换 Flask 默认入口

### Round 4（本轮开始）

目标：

- 同步推进 Phase 3 与 Phase 4，完成图表迁移、对比页迁移和默认入口切换

计划范围：

1. 迁移详情页净值图：
   - 接入 `/api/library/<name>/net_value`
   - Vue 封装净值图、基准线、超额线
   - 迁移快捷区间（近 10 日 / 近 60 日 / 全区间）
   - 迁移十字光标、黑底提示、矩形框选、取消框选、持仓焦点同步
2. 迁移 `/compare` 页面：
   - 在 Vue 前端识别 `/compare?names=...`
   - 迁移多策略概览、净值对比图、超额对比图
   - 保持快捷区间联动
3. 切换 Flask 默认入口：
   - 新增 Vue 入口模板
   - 保留旧版原生页面作为显式回滚路径
   - 让 Flask 默认优先加载 Vue 构建产物；若缺少构建产物，则自动回落旧版页面

本轮不做：

- 删除旧版 `static/library.js`
- 删除旧版页面模板与旧版交互代码
- 改动现有后端 API 契约
- 重做每日持仓搜索 / 导出等未迁移细节

### Round 5（本轮开始）

目标：

- 只做前端体积优化与 chunk 拆分，降低 Vue 默认入口切换后的首屏负担

计划范围：

1. 将 ECharts 从整包引入改为按需注册
2. 对详情页、对比页以及图表面板做异步加载
3. 在 Vite 中增加更明确的 chunk 拆分策略
4. 对比优化前后的构建产物体积，并记录结果

本轮不做：

- 新增业务功能
- 改动后端 API 或 Flask 路由
- 迁移历史表搜索 / 筛选 / 导出
- 下线旧版 `static/library.js`

### Round 6（本轮开始）

目标：

- 在不改业务逻辑和 API 契约的前提下，让 Vue 页面视觉尽量对齐旧版 `templates/legacy.html`

计划范围：

1. 以旧版模板中的以下视觉模块为主要对照：
   - `.shell`
   - `.page-head`
   - `.compare-toolbar`
   - `.card-grid`
   - `.panel`
   - `.panel-head`
   - `.detail-page-head`
   - `.detail-metrics`
   - `.compare-summary-grid`
   - `.compare-chart-grid`
   - `.chart-wrap`
   - `.holdings-*`
   - `.trade-tag*`
2. 调整 Vue 入口头部、列表页、详情页、对比页的布局、间距、边框、圆角、阴影、按钮与表格视觉
3. 弱化“迁移提示”文案与样式，让默认入口更接近旧版策略库页面观感
4. 保持现有 Vue 页面结构与交互能力，必要时仅做小范围 DOM/class 微调以复用旧版视觉语义

本轮不做：

- 改动 Flask 路由、后端 API 或回测逻辑
- 改动图表交互语义（十字光标、框选、焦点联动）
- 新增功能性组件或新的页面信息架构
- 删除旧版页面模板与旧版回滚入口

### Round 7（本轮开始）

目标：

- 修复 Vue 目录页策略卡片缺失净值走势图（sparkline）的问题，并恢复到旧版卡片的核心信息层级

计划范围：

1. 审查 `/api/library` 当前是否仍返回 `sparkline`
2. 审查 Vue `StrategyCard`、类型定义与样式，定位走势图缺失的直接原因
3. 在不改动后端接口契约的前提下，恢复策略卡片中的 sparkline 展示
4. 让 sparkline 的位置、颜色与空状态尽量贴近旧版卡片

本轮不做：

- 改动 `/api/library` 返回结构
- 改动详情页或对比页图表能力
- 新增新的目录页交互逻辑
- 对目录页做与 sparkline 无关的大范围视觉重构

### Round 8（本轮开始）

目标：

- 去掉 Vue 目录页顶部的概览统计卡片，仅保留页面头部、对比工具栏和策略卡片列表

计划范围：

1. 删除“策略总数 / 已回测 / 待处理 / 正收益”四张概览卡片
2. 清理目录页中对应的无用计算属性与组件引用
3. 保持其余目录页布局、卡片 sparkline、回测入口和对比入口不变

本轮不做：

- 改动目录页卡片内容
- 改动后端 `/api/library` 输出
- 调整详情页、对比页或图表逻辑
- 做与本次移除无关的样式重构

### Round 9（本轮开始）

目标：

- 继续精简目录页头部说明，并恢复新版详情页遗漏的“最近买入信号 / 最近卖出信号”展示

计划范围：

1. 去掉目录页头部右侧的“已回测 X 个，正收益 X 个”文字说明
2. 参考旧版详情页，在 Vue 详情页中恢复最近买入信号与最近卖出信号卡片
3. 复用现有 `/api/library/<name>/trades` 数据，不改后端接口
4. 补齐对应样式，使信号卡片尽量贴近旧版视觉

本轮不做：

- 改动目录页卡片内容
- 改动后端 trades 接口结构
- 改动详情页净值图和每日持仓逻辑
- 新增复杂的信号交互筛选能力

## 10. 进度记录

### 2026-04-20 / Round 1 / implementation

已完成：

- 明确采用“Vue 3 渐进迁移”路线
- 明确 `web/docs/` 为 web 子系统文档根目录
- 明确“每轮修改必须先写文档，再实施，并随进度回写”的规则
- 创建 `web/frontend/` Vue 3 + TypeScript + Vite 前端骨架
- 接入 `/api/library` 只读加载链路
- 建立初始前端目录结构：
  - `src/api/`
  - `src/components/`
  - `src/features/catalog/`
  - `src/types/`
- 完成前端本地构建验证
- 完成现有 Python 回归测试复核

进行中：

- 准备进入 Phase 1 的列表页正式迁移拆分

未开始：

- 列表页 Vue 化
- 详情页非图表区迁移
- 图表区迁移

本轮产物：

- `web/docs/README.md`
- `web/docs/WORKFLOW_RULES.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`
- `web/frontend/`

本轮验证：

- `npm install`
- `npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

### 2026-04-20 / Round 2 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读 Vue 迁移方案文档
- 重新阅读 `web/server.py` 与现有 Vue 骨架代码
- 明确 Round 2 只做 Phase 1 列表页交互迁移，不碰详情页与图表区

进行中：

- 迁移 Vue 列表页的回测状态、回测操作、对比选择与区间设置

未开始：

- Vue 列表页与现有 Flask 默认入口切换
- 详情页非图表区迁移
- 图表区迁移

### 2026-04-20 / Round 2 / implementation

已完成：

- 将 Vue 目录页从“只读骨架”升级为“可交互列表页”
- 接入 `/api/backtest/status`
- 接入 `/api/backtest/run`
- 迁移对比选择工具栏
- 迁移单策略 / 批量回测入口
- 迁移卡片级回测区间输入与 `date_overrides` 提交
- 迁移回测状态轮询与完成后目录刷新
- 保留跳转到现有 Flask 详情页 / 对比页，确保迁移期功能连续
- 同步更新 `web/README.md` 与 `web/frontend/README.md`

进行中：

- 准备下一轮 Phase 2：详情页非图表区域迁移

未开始：

- Vue 接管详情页主体
- Vue 接管图表区
- 评估默认入口切换

本轮产物：

- `web/frontend/src/api/backtest.ts`
- `web/frontend/src/api/http.ts`
- `web/frontend/src/features/catalog/StrategyLibraryPage.vue`
- `web/frontend/src/features/catalog/components/CompareToolbar.vue`
- `web/frontend/src/features/catalog/components/StrategyCard.vue`
- `web/frontend/src/types/library.ts`
- `web/frontend/src/style.css`
- `web/frontend/src/App.vue`
- `web/frontend/README.md`
- `web/README.md`

本轮验证：

- `npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

### 2026-04-20 / Round 3 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读 Vue 迁移方案文档与当前 `web/README.md`
- 重新阅读 `web/server.py` 中现有详情 API 路由
- 重新阅读 `web/static/library.js` 中旧版详情页加载顺序与非图表区域结构
- 重新阅读当前 Vue Phase 1 列表页、API 层与样式骨架

进行中：

- 先把 Round 3 的范围、非目标、验证方案写入迁移文档
- 准备实施 Vue 详情页首批非图表区域迁移

未开始：

- Vue 详情页代码实现
- 本轮构建与 Python 回归验证
- 本轮 README 与文档回写收口

本轮验证计划：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

### 2026-04-20 / Round 3 / implementation

已完成：

- 在 Vue 前端增加 `/strategy/<name>` 路径识别
- 新增详情页 API 适配层，复用现有 Flask API：
  - `/api/library/<name>/detail`
  - `/api/library/<name>/trades`
  - `/api/library/<name>/holdings`
  - `/api/library/<name>/metrics`
- 建立 `StrategyDetailPage`，迁移详情页首批非图表区域：
  - 策略标题 / 状态 / 最近更新时间
  - 基础绩效摘要（累计收益 / 最大回撤 / 胜率 / 交易笔数）
  - 衍生指标摘要（年化 / 夏普 / Calmar / 最大回撤天数）
  - 每日持仓日期切换
  - 当日账户摘要
  - 当日持仓表
  - 当日交易记录
  - 持仓历史表首版只读展示
  - 完整账单记录首版只读展示
- 新增通用 `DataTable` 组件，承载详情页的多张只读表
- 新增 `legacy` URL 辅助工具，开发态继续跳转到 Flask `/compare` 页面，避免 Phase 1 对比入口失效
- 同步调整 `App.vue`、列表页文案与样式，明确当前已进入 Phase 2

进行中：

- 准备下一轮继续补齐图表区与更复杂详情交互

未开始：

- Vue 迁移净值图 / ECharts
- Vue 迁移十字光标 / 框选 / 图上联动
- Vue 迁移 `/compare` 图表页
- 切换 Flask 默认入口到 Vue 页面

本轮产物：

- `web/frontend/src/App.vue`
- `web/frontend/src/api/library.ts`
- `web/frontend/src/components/DataTable.vue`
- `web/frontend/src/features/detail/StrategyDetailPage.vue`
- `web/frontend/src/features/catalog/StrategyLibraryPage.vue`
- `web/frontend/src/features/catalog/components/CompareToolbar.vue`
- `web/frontend/src/features/catalog/components/StrategyCard.vue`
- `web/frontend/src/types/library.ts`
- `web/frontend/src/utils/legacy.ts`
- `web/frontend/src/style.css`

本轮验证：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

本轮遗留事项：

- Vue 详情页当前仍未迁移净值图、区间按钮、十字光标与框选逻辑
- 持仓历史表当前为只读首版，尚未补齐旧页面中的搜索、筛选与导出
- `/compare` 当前仍复用 Flask 页面，尚未进入 Vue 图表迁移阶段

### 2026-04-20 / Round 4 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读迁移方案文档，确认当前已完成 Round 1 ~ Round 3
- 重新阅读 `web/server.py`、`templates/index.html` 与旧版 `static/library.js`
- 重新阅读当前 Vue Phase 1 / Phase 2 代码结构
- 确认本轮将同时推进：
  - 详情页净值图迁移
  - `/compare` 页面迁移
  - Flask 默认入口切换

进行中：

- 先把 Round 4 的目标、范围、非目标和回滚方式写入迁移文档
- 准备开始 Phase 3 / Phase 4 实施

未开始：

- Vue 图表组件实现
- Vue `/compare` 页面实现
- Flask 默认入口切换
- 本轮构建、回归测试与文档回写

本轮验证计划：

- `cd web/frontend && npm install`
- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

### 2026-04-20 / Round 4 / implementation

已完成：

- 迁移详情页净值图到 Vue：
  - 新增 `NetValueChartPanel`
  - 接入 `/api/library/<name>/net_value`
  - 迁移策略净值 / 基准 / 超额三条曲线
  - 迁移快捷区间（近 10 日 / 近 60 日 / 全区间）
  - 迁移黑底提示卡、十字光标提示、矩形框选与取消框选
  - 净值图焦点日期与每日持仓焦点同步
- 迁移 `/compare` 页面到 Vue：
  - 新增 `StrategyComparePage`
  - 新增 `CompareChartsPanel`
  - 迁移多策略概览卡
  - 迁移净值对比图与超额对比图
  - 保留快捷区间联动
- 完成 Flask 默认入口切换：
  - 新增新的 Vue 入口模板 `templates/index.html`
  - 原旧版页面保留为 `templates/legacy.html`
  - Flask 默认优先加载 Vue 构建产物
  - 当 Vue 构建产物缺失时自动回落旧版页面
  - 支持通过 `?legacy=1` 强制打开旧版回滚页面
  - 新增 `/__frontend/<path>` 路由承载 Vue 构建产物
- 更新 Vite 构建配置：
  - 构建产物生成 manifest
  - 生产资源基路径切到 Flask 托管的 `/__frontend/`
- 补充服务端测试：
  - 验证 manifest 存在时首页优先渲染 Vue 模板
  - 验证 `?legacy=1` 时仍可回滚到旧版模板

进行中：

- 准备下一轮补齐尚未迁移的细节交互与性能收口

未开始：

- 详情页历史表的搜索 / 筛选 / 导出迁移
- 更细粒度的前端代码拆分与按需加载
- 评估是否下线旧版 `static/library.js`

本轮产物：

- `web/frontend/src/components/NetValueChartPanel.vue`
- `web/frontend/src/components/CompareChartsPanel.vue`
- `web/frontend/src/features/compare/StrategyComparePage.vue`
- `web/frontend/src/utils/chart.ts`
- `web/frontend/src/api/library.ts`
- `web/frontend/src/App.vue`
- `web/frontend/src/features/detail/StrategyDetailPage.vue`
- `web/frontend/src/features/catalog/StrategyLibraryPage.vue`
- `web/frontend/src/style.css`
- `web/frontend/vite.config.ts`
- `web/server.py`
- `web/templates/index.html`
- `web/templates/legacy.html`
- `web/tests/test_strategy_library_catalog.py`

本轮验证：

- `cd web/frontend && npm install`
- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

本轮遗留事项：

- Vue 对比页当前仍未做更细的空数据提示与图例交互增强
- 详情页历史持仓表当前仍是只读首版，尚未补齐旧版搜索与导出
- 当前前端产物体积偏大，后续可继续做代码拆分与 ECharts 按需注册

### 2026-04-20 / Round 5 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读迁移方案文档，确认当前默认入口已切到 Vue
- 重新阅读 `frontend/vite.config.ts`
- 重新阅读 `frontend/src/App.vue`
- 重新阅读 `NetValueChartPanel` 与 `CompareChartsPanel` 当前整包 ECharts 引入方式
- 确认上一轮构建基线中主 JS chunk 约为 `1137.78 kB`

进行中：

- 先把 Round 5 的目标、范围与验证方案写入迁移文档
- 准备实施 ECharts 按需注册、页面懒加载与 manualChunks 拆分

未开始：

- 前端构建优化代码修改
- 构建体积复核
- README 与索引回写

本轮验证计划：

- `cd web/frontend && npm run build`
- 比较 `dist/assets/*.js` 主 chunk 体积变化
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

### 2026-04-20 / Round 5 / implementation

已完成：

- 将 ECharts 从整包引入改为按需注册：
  - 新增 `web/frontend/src/lib/echarts.ts`
  - 只注册 `LineChart`、`GridComponent`、`LegendComponent`、`TooltipComponent`、`DataZoomComponent`、`MarkAreaComponent`、`MarkLineComponent`、`CanvasRenderer`
- 对页面和图表面板做异步加载：
  - `App.vue` 中将 `StrategyDetailPage` / `StrategyComparePage` 改为异步组件
  - `StrategyDetailPage.vue` 中将 `NetValueChartPanel` 改为异步组件
  - `StrategyComparePage.vue` 中将 `CompareChartsPanel` 改为异步组件
- 在 Vite 中补充 chunk 拆分策略：
  - `vendor-vue`
  - `vendor-echarts`
  - 其余页面和图表面板保持动态拆分
- 保持 Flask manifest 注入链路兼容，不改动后端 API 与页面入口口径

体积结果：

- 优化前主 JS chunk：约 `1137.78 kB`
- 优化后入口主 JS chunk：`17.27 kB`
- 优化后 Vue 运行时 vendor chunk：`61.69 kB`
- 优化后 ECharts vendor chunk：`534.73 kB`
- 当前 ECharts chunk 仅在详情页图表或对比页图表真正加载时才按需下载，不再阻塞列表页首屏

进行中：

- 准备下一轮继续做细节交互迁移或进一步图表体积压缩

未开始：

- 更激进的 ECharts 子模块裁剪
- 历史表搜索 / 筛选 / 导出迁移
- 旧版 `static/library.js` 下线评估

本轮产物：

- `web/frontend/src/lib/echarts.ts`
- `web/frontend/src/App.vue`
- `web/frontend/src/features/detail/StrategyDetailPage.vue`
- `web/frontend/src/features/compare/StrategyComparePage.vue`
- `web/frontend/src/components/NetValueChartPanel.vue`
- `web/frontend/src/components/CompareChartsPanel.vue`
- `web/frontend/vite.config.ts`

本轮验证：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

本轮遗留事项：

- `vendor-echarts` 仍约 `534.73 kB`，但已被推迟到图表真正使用时再加载
- 若后续仍需继续压缩，可进一步评估：
  - 替换部分图表实现
  - 更细粒度拆分图表能力
  - 仅在对比页单独加载 compare 专用图表逻辑

### 2026-04-20 / Round 6 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读迁移方案文档，确认当前默认入口已切到 Vue，旧版模板仍保留在 `templates/legacy.html`
- 重新阅读 `templates/legacy.html` 的旧版视觉样式，整理需要优先对齐的模块：
  - 页面头部
  - 对比工具栏
  - 策略卡片
  - 详情页头部与指标卡
  - 对比摘要区
  - 图表容器
  - 表格与空状态
- 重新阅读当前 Vue 页面与全局样式：
  - `frontend/src/style.css`
  - `frontend/src/App.vue`
  - `frontend/src/features/catalog/StrategyLibraryPage.vue`
  - `frontend/src/features/detail/StrategyDetailPage.vue`
  - `frontend/src/features/compare/StrategyComparePage.vue`

进行中：

- 先把 Round 6 的目标、范围、非目标与验收方式写入迁移文档
- 准备实施“Vue 页面视觉尽量对齐旧版”的样式调整

未开始：

- Vue 页面样式与少量结构调整
- 前端构建与 Python 回归验证
- 文档与索引回写收口

本轮验证计划：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

### 2026-04-20 / Round 6 / implementation

已完成：

- 将 Vue 默认入口页面的视觉语言向旧版 `templates/legacy.html` 对齐：
  - 页面背景、网格蒙版、颜色变量、圆角、阴影、边框统一采用旧版风格
  - `App.vue` 去掉全局“迁移提示头部”，避免与详情页 / 对比页头部重复
- 调整目录页布局与文案：
  - `StrategyLibraryPage` 新增旧版风格的 `page-head`
  - 增加策略数量、刷新入口与简洁状态说明
  - 去掉“Phase / 迁移区”提示文案
  - 策略列表区域不再套额外说明面板，整体更接近旧版卡片流布局
- 调整对比工具栏与策略卡片：
  - `CompareToolbar` 改回旧版“策略对比”语义
  - `StrategyCard` 的卡片、指标块、按钮、回测区间面板、状态胶囊视觉对齐旧版
  - 最大回撤显示口径改为旧版常见的负号展示
- 调整详情页与对比页头部：
  - `StrategyDetailPage` 采用旧版风格的详情头部与指标区
  - `StrategyComparePage` 采用旧版风格的对比头部、已选策略 chip 和摘要卡
  - 页面文案改为业务说明，不再突出迁移阶段
- 调整表格与账单样式：
  - `DataTable` 增加旧版 `trade-tag` 风格徽标显示
  - 盈亏 / 收益率类字段按旧版约定显示红涨绿跌
  - 表头、斑马纹、hover、边框与滚动容器样式向旧版表格靠齐
- 调整摘要卡的数值色彩：
  - `PanelSummaryCard` 支持按值传入颜色 class
  - 详情页收益 / 盈亏相关摘要卡显示旧版红涨绿跌颜色

进行中：

- 无

未开始：

- 与旧版逐像素对齐的进一步微调
- 图表 tooltip、黑底卡片与表格密度的更细节比对

本轮产物：

- `web/frontend/src/style.css`
- `web/frontend/src/App.vue`
- `web/frontend/src/components/PanelSummaryCard.vue`
- `web/frontend/src/components/DataTable.vue`
- `web/frontend/src/features/catalog/StrategyLibraryPage.vue`
- `web/frontend/src/features/catalog/components/CompareToolbar.vue`
- `web/frontend/src/features/catalog/components/StrategyCard.vue`
- `web/frontend/src/features/detail/StrategyDetailPage.vue`
- `web/frontend/src/features/compare/StrategyComparePage.vue`

本轮验证：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

本轮验证结果：

- 前端构建通过，新的 CSS 产物生成成功
- Python 回归测试 `40` 项全部通过

本轮遗留事项：

- 当前已尽量贴近旧版视觉，但 Vue 页面仍保留了少量新结构组件，尚未做逐像素复刻
- `vendor-echarts` chunk 体积告警仍存在，但与本轮样式对齐目标无直接冲突

### 2026-04-20 / Round 7 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读迁移方案文档，确认上一轮主要做的是“Vue 页面视觉尽量对齐旧版”
- 重新阅读 `frontend/src/features/catalog/components/StrategyCard.vue`
- 重新阅读 `frontend/src/api/library.ts` 与 `frontend/src/types/library.ts`
- 检索旧版实现与后端代码，确认：
  - 旧版卡片仍使用 `item.sparkline`
  - `/api/library` 仍保留 `sparkline` 数据来源
  - 当前 Vue 卡片缺失走势图的直接原因是：类型未声明、组件未渲染、样式未保留

进行中：

- 先把 Round 7 的目标、范围与非目标写入迁移文档
- 准备恢复 Vue 策略卡片的 sparkline 展示

未开始：

- sparkline 组件/渲染代码补齐
- 前端构建与回归验证
- 文档与索引回写

本轮验证计划：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

### 2026-04-20 / Round 7 / implementation

已完成：

- 审查并确认 `/api/library` 仍保留 `sparkline` 数据，问题不在后端接口缺字段
- 在 `frontend/src/types/library.ts` 中补回 `StrategyLibraryItem.sparkline` 类型声明，避免目录页忽略该字段
- 在 `frontend/src/features/catalog/components/StrategyCard.vue` 中恢复策略卡片走势图：
  - 按旧版口径基于 `sparkline` 绘制内联 SVG
  - 保留基准虚线、面积填充与红涨绿跌配色
  - 无数据时显示“暂无净值曲线”空状态
- 在 `frontend/src/style.css` 中补回 `spark-wrap`、`spark-svg`、`spark-empty` 样式，使其重新嵌入旧版卡片信息层级
- 在 `tests/test_strategy_library_catalog.py` 中补充断言，确保目录数据与 `/api/library` 响应继续包含 `sparkline`

进行中：

- 无

未开始：

- sparkline 的进一步交互增强（本轮不需要）

本轮产物：

- `web/frontend/src/types/library.ts`
- `web/frontend/src/features/catalog/components/StrategyCard.vue`
- `web/frontend/src/style.css`
- `web/tests/test_strategy_library_catalog.py`

本轮验证：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

本轮验证结果：

- 前端构建通过，卡片 sparkline 修复后的产物已生成
- Python 回归测试 `40` 项全部通过

本轮遗留事项：

- 当前 sparkline 已恢复展示，但仍是轻量内联 SVG，不包含详情页级别的图表交互
- `vendor-echarts` 体积告警依旧存在，与本轮修复无直接关联

### 2026-04-20 / Round 8 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读迁移方案文档，确认上一轮刚恢复目录页卡片 sparkline
- 重新阅读 `frontend/src/features/catalog/StrategyLibraryPage.vue`
- 确认需要移除的是目录页头部下方的概览统计卡片区块，而不是页面右侧的总数信息

进行中：

- 先把 Round 8 的目标、范围和非目标写入迁移文档
- 准备移除目录页概览卡片及相关无用代码

未开始：

- 代码修改
- 前端构建与回归验证
- 文档与索引回写

本轮验证计划：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

### 2026-04-20 / Round 8 / implementation

已完成：

- 从 `frontend/src/features/catalog/StrategyLibraryPage.vue` 中移除目录页顶部概览统计卡片区块
- 删除对应的 `summaryCards` 计算属性与 `PanelSummaryCard` 组件引用，避免保留无用代码
- 保持页面头部右侧的“共 N 个策略”信息、对比工具栏、策略卡片列表和卡片内 sparkline 不变

进行中：

- 无

未开始：

- 与本次移除无关的目录页其他布局调整

本轮产物：

- `web/frontend/src/features/catalog/StrategyLibraryPage.vue`

本轮验证：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

本轮验证结果：

- 前端构建通过
- Python 回归测试 `40` 项全部通过

本轮遗留事项：

- 目录页顶部仍保留页面头部右侧的总数与状态说明；若还需进一步精简，可下一轮继续收口
- `vendor-echarts` 体积告警仍存在，与本轮移除卡片无直接关联

### 2026-04-20 / Round 9 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读迁移方案文档，确认目录页概览卡片刚被移除，但头部右侧状态说明仍保留
- 检索旧版 `static/library.js` 与 `templates/legacy.html`，确认旧版详情页存在“最近买入信号 / 最近卖出信号”卡片
- 重新阅读 `frontend/src/features/detail/StrategyDetailPage.vue`，确认当前 Vue 详情页确实遗漏该区域
- 确认旧版信号卡片数据来自 `trades.records` + `trades.columns`，无需新增后端接口

进行中：

- 先把 Round 9 的目标、范围与非目标写入迁移文档
- 准备同步处理：
  - 目录页头部状态说明移除
  - 详情页最近买入/卖出信号恢复

未开始：

- 代码修改
- 前端构建与回归验证
- 文档与索引回写

本轮验证计划：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

### 2026-04-20 / Round 9 / implementation

已完成：

- 从 `frontend/src/features/catalog/StrategyLibraryPage.vue` 中移除目录页头部右侧的“已回测 X 个，正收益 X 个”文字说明
- 在 `frontend/src/features/detail/StrategyDetailPage.vue` 中恢复“最近信号”区域：
  - 基于 `trades.records` 与 `trades.columns` 解析股票代码、股票名称、买入日期、卖出日期列
  - 聚合最近一次买入信号对应股票列表
  - 聚合最近一次卖出信号对应股票列表
  - 缺少股票代码列时显示明确提示
  - 无信号数据时显示空状态
- 在 `frontend/src/style.css` 中补齐 `signal-grid`、`signal-card`、`signal-pill` 等样式，使其尽量贴近旧版详情页视觉

进行中：

- 无

未开始：

- 最近信号区域的更复杂交互增强（本轮不需要）

本轮产物：

- `web/frontend/src/features/catalog/StrategyLibraryPage.vue`
- `web/frontend/src/features/detail/StrategyDetailPage.vue`
- `web/frontend/src/style.css`

本轮验证：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

本轮验证结果：

- 前端构建通过
- Python 回归测试 `40` 项全部通过

本轮遗留事项：

- 最近信号当前仍为静态汇总展示，不含点击跳转、筛选或与图表联动
- `vendor-echarts` 体积告警仍存在，与本轮展示修复无直接关联

### 2026-04-20 / Round 10 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读迁移方案文档，确认上一轮已完成目录页头部精简与详情页最近信号恢复
- 重新阅读 `frontend/src/style.css`、`frontend/src/features/catalog/StrategyLibraryPage.vue`、`frontend/src/features/detail/StrategyDetailPage.vue`
- 审查当前 Vue 页面布局，确认横向溢出风险主要集中在长策略名、对比 chip、回测状态文本和详情页头部 flex 子项的最小宽度约束

进行中：

- 先把 Round 10 的目标、范围、非目标、风险和验证方式写入迁移文档
- 准备对目录页、详情页和对比工具栏做一轮响应式收口，避免页面整体宽度超出屏幕

未开始：

- 前端样式修复
- 前端构建与回归验证
- 文档与索引回写

本轮目标：

- 修复 Vue 页面在长文本和窄屏场景下的横向溢出问题，确保页面主体宽度不超过屏幕

本轮范围：

- `frontend/src/style.css`
- 目录页、详情页、对比工具栏涉及的现有布局样式

本轮非目标：

- 不调整页面信息层级和组件结构
- 不改动后端接口与数据口径
- 不处理与本轮无关的打包体积告警

本轮风险：

- 过度限制文本可能导致标题和 chip 可读性下降
- 需要避免把表格内部的合法横向滚动误判为页面整体溢出

本轮验证计划：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

### 2026-04-20 / Round 10 / implementation

已完成：

- 在 `frontend/src/style.css` 中补充目录页、详情页和对比工具栏的横向溢出保护：
  - 为详情页头部、目录页头部等 flex 主列补充 `min-width: 0` 与可收缩配置
  - 为右侧状态区、回测状态行、对比 chip 区域补充 `max-width` 与换行能力
  - 允许长策略名、长文件名、长状态文本、最近信号 pill 在窄屏下断行
  - 取消 `page-count` 的强制单行显示，避免小屏被长文本撑宽
- 保持表格自身的内部横向滚动能力不变，避免把合法的表格滚动误伤为整页裁切
- 同步更新 `web/docs/README.md`，记录本轮“页面横向溢出修复”

进行中：

- 无

未开始：

- 与本轮无关的进一步布局重构

本轮产物：

- `web/frontend/src/style.css`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`
- `web/docs/README.md`

本轮验证：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

本轮验证结果：

- 前端构建通过
- Python 回归测试 `40` 项全部通过

本轮遗留事项：

- 本轮主要修复由长文本与 flex 子项最小宽度引发的页面整体横向溢出；若后续发现特定图表或组件仍有局部溢出，需要按具体组件继续收口
- `vendor-echarts` 体积告警仍存在，与本轮响应式修复无直接关联

### 2026-04-20 / Round 11 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读迁移方案文档与索引，确认上一轮已处理长文本引发的横向溢出
- 重新检查 `frontend/index.html`、`templates/index.html`、`frontend/src/App.vue` 与 `frontend/src/style.css`
- 确认当前入口已带 viewport meta，剩余问题更可能来自根容器宽度约束仍不够严格，导致页面在部分浏览器视口下仍可向右滑动

进行中：

- 先把 Round 11 的目标、范围、非目标、风险和验证方式写入迁移文档
- 准备从根容器和主壳层补齐视口宽度约束，消除文档级横向滚动

未开始：

- CSS 修复
- 前端构建与回归验证
- 文档与索引回写

本轮目标：

- 修复页面虽已不被长文本撑爆，但文档整体宽度仍超过浏览器视口、需要右滑才能看全的问题

本轮范围：

- `frontend/src/style.css`
- 如有必要，补充索引文档说明

本轮非目标：

- 不改动页面内容结构
- 不调整表格内部横向滚动能力
- 不处理与本轮无关的图表、接口或打包问题

本轮风险：

- 直接隐藏文档级横向滚动必须避免误伤表格容器内部滚动
- 根容器宽度调整需要兼顾桌面端最大宽度与移动端贴边表现

本轮验证计划：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

### 2026-04-20 / Round 11 / implementation

已完成：

- 在 `frontend/src/style.css` 中为 `html`、`body`、`#app` 和 `.app-shell` 补齐视口宽度约束：
  - 根节点统一限制为 `width: 100%` / `max-width: 100%`
  - 文档级横向滚动改为在根层收口，避免整页仍可向右滑动
  - 移除 `body` 的固定最小宽度，避免在窄视口下页面整体被硬撑宽
- 为 `.app-main`、`.catalog-layout`、`.detail-layout` 补充 `width: 100%`、`min-width: 0`、`max-width: 100%`，确保主内容跟随浏览器视口收缩
- 保留 `DataTable` 等局部容器的内部横向滚动能力，不改变表格查看方式
- 同步更新 `web/docs/README.md`，记录本轮“页面整体宽度贴合浏览器视口、消除右滑”的调整记录

进行中：

- 无

未开始：

- 与本轮无关的进一步组件级适配优化

本轮产物：

- `web/frontend/src/style.css`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`
- `web/docs/README.md`

本轮验证：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

本轮验证结果：

- 前端构建通过
- Python 回归测试 `40` 项全部通过

本轮遗留事项：

- 本轮修复的是文档级宽度仍超出视口、导致整页可右滑的问题；若后续仍发现某个具体子组件存在局部裁切，需要继续对该组件单独收口
- `vendor-echarts` 体积告警仍存在，与本轮宽度修复无直接关联

### 2026-04-20 / Round 12 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读迁移方案文档，确认上一轮已处理根容器级宽度约束
- 使用本地 Flask 服务与 Playwright 对目录页、详情页和对比页做视口宽度诊断
- 定位到真实根因：详情页内的 `DataTable` 相关内容把 `.panel` 等 grid item 的固有宽度撑大，虽然根节点隐藏了横向滚动，但页面内容本身仍按超宽布局计算

进行中：

- 先把 Round 12 的目标、范围、非目标、风险和验证方式写入迁移文档
- 准备对 grid item、panel 容器和表格包裹层补齐 `min-width: 0` / `width: 100%` / `max-width: 100%` 约束，阻断宽表把整块面板撑宽

未开始：

- CSS 修复
- Playwright 复验
- 前端构建与回归验证
- 文档与索引回写

本轮目标：

- 修复详情页等包含宽表内容时，面板和布局项仍按超宽内容尺寸计算、导致页面需要横向平移的问题

本轮范围：

- `frontend/src/style.css`
- 需要时同步更新 `web/docs/README.md`

本轮非目标：

- 不修改表格字段与数据内容
- 不移除表格容器内部的横向滚动
- 不处理与本轮无关的图表或打包体积问题

本轮风险：

- 若约束过强，可能误伤图表或表格容器的正常滚动
- 需确保目录页、详情页、对比页的头部和面板在桌面端仍保持现有宽度表现

本轮验证计划：

- Playwright 本地宽度诊断复验
- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

### 2026-04-20 / Round 12 / implementation

已完成：

- 使用本地 Flask 服务 + Playwright 对真实页面做宽度诊断，确认问题并非根容器，而是详情页中的宽表把 `.panel` / `.detail-layout` 的固有宽度间接撑大
- 在 `frontend/src/style.css` 中继续补充布局收口：
  - 为 `.app-main > *`、`.catalog-layout > *`、`.detail-layout > *`、`.panel`、`.panel-head`、`.detail-subsection`、`.detail-page-nav` 等容器补齐 `min-width: 0` / `width: 100%` / `max-width: 100%`
  - 保证宽内容不会再把整个面板和详情页主布局撑成超宽
- 在 `frontend/src/components/DataTable.vue` 中为单元格补充 `data-label`
- 在 `frontend/src/style.css` 的窄屏媒体查询中，将 `DataTable` 改为卡片式展示：
  - 隐藏表头
  - 每条记录改为卡片
  - 每个字段按“字段名 + 值”纵向阅读
  - 从而消除窄屏下必须左右滑动才能看完表格的问题
- 继续保留桌面端表格样式与桌面端内部横向滚动能力
- 同步更新 `web/docs/README.md`，记录本轮“定位宽表撑宽根因并将窄屏表格改为卡片式展示”

进行中：

- 无

未开始：

- 与本轮无关的更细粒度表格信息精简

本轮产物：

- `web/frontend/src/components/DataTable.vue`
- `web/frontend/src/style.css`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`
- `web/docs/README.md`

本轮验证：

- Playwright 本地宽度诊断复验
- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

本轮验证结果：

- Playwright 复验结果：
  - 目录页、详情页、对比页在窄屏视口下已不再出现页面级超宽布局
  - 详情页剩余宽表仅在桌面宽度下保留表格自身宽度，不再把页面主布局撑宽
- 前端构建通过
- Python 回归测试 `40` 项全部通过

本轮遗留事项：

- 桌面端超宽表格仍保持原始表格形态，必要时可后续再做列裁剪或分组折叠
- `vendor-echarts` 体积告警仍存在，与本轮宽度修复无直接关联

### 2026-04-20 / Round 13 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读迁移方案文档与 `web/docs/README.md`
- 重新审查 `web/exporter.py` 中每日持仓回看摘要构建链路
- 确认当前 slot-like 每日持仓摘要存在真实口径 BUG：
  - `summary_by_date.net_value` 取自风控后的 `sum_net_value`
  - `summary_by_date.asset/cash/position_value` 仍混入槽位原始 `equity/cash/position_value_abs`
  - 导致“当日净值”与“总资产”不再满足同一账户口径

进行中：

- 先把 Round 13 的目标、范围、非目标、风险和验证方式写入迁移文档
- 准备修复 slot-like 每日持仓摘要，让 `net_value / asset / cash / position_value` 回到统一口径

未开始：

- `web/exporter.py` 修复
- 回归测试补充
- 构建与测试验证
- 文档结果回写

本轮目标：

- 修复每日持仓回看中“当日净值”与“总资产”不一致的问题，确保 slot-like 模式下摘要卡片展示同一套风控后账户口径

本轮范围：

- `web/exporter.py`
- `web/tests/test_library_regressions.py`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮非目标：

- 不改动前端展示样式
- 不改动 Flask API 路由与字段名
- 不调整 broker 模式每日持仓摘要逻辑
- 不改动回测内核、风控算法与净值生成逻辑

本轮风险：

- 若摘要修复只改 `asset`，但未同步处理 `cash / position_value / pnl`，会继续出现派生字段不自洽
- 需要兼顾缺少 `equity`、缺少 `net_value_raw`、仅有最小字段的旧测试样例，避免把“容错为空”回归成异常

本轮验证计划：

- `python -m pytest tests/test_library_regressions.py tests/test_strategy_library_catalog.py`
- 必要时用 `strategy_library/codex_focus_medium_frontier_ge2/cache/daily_holdings.json` 对照修复前后的关键日期摘要

### 2026-04-20 / Round 13 / implementation

已完成：

- 在 `web/exporter.py` 中新增 slot-like 初始总资产解析逻辑：
  - 优先使用“净值为 1.0 的起始日 + 槽位原始资产”确定组合初始资金
  - 后续摘要资产统一按 `initial_asset * sum_net_value` 重建
- 调整 slot-like 每日持仓摘要生成逻辑：
  - `asset` 改为与风控后 `net_value` 同口径
  - `cash` 优先按 `asset - position_value` 重建，保证 `cash + position_value = asset`
  - `cum_pnl / daily_pnl / realized_pnl` 随统一后的资产口径同步修正
- 在 `web/tests/test_library_regressions.py` 增加回归测试，覆盖“槽位原始 equity 与风控后 net_value 不一致”场景
- 使用真实策略原始产物复算 `codex_focus_medium_frontier_ge2` 的每日持仓摘要，并刷新本地缓存 `strategy_library/codex_focus_medium_frontier_ge2/cache/daily_holdings.json`

进行中：

- 无

未开始：

- 若需要，可再批量刷新其他策略已有的 `daily_holdings.json` 缓存

本轮产物：

- `web/exporter.py`
- `web/tests/test_library_regressions.py`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮验证：

- `python -m pytest tests/test_library_regressions.py tests/test_strategy_library_catalog.py`
- 基于 `codex_focus_medium_frontier_ge2` 真实产物复算 `2024-11-05` 摘要

本轮验证结果：

- Python 回归测试 `41` 项全部通过
- 真实样例 `2024-11-05` 修复后摘要为：
  - `net_value = 1.1565`
  - `asset = 1156475.77`
  - `cash = 883559.77`
  - `position_value = 272916.0`
  - 满足 `asset = 1000000 * net_value`，且 `cash + position_value = asset`

本轮遗留事项：

- 本轮只刷新了用户当前关注策略的本地 `daily_holdings.json` 缓存；其他已生成缓存若要立即看到新口径，仍需重跑回测或批量重建缓存

### 2026-04-20 / Round 14 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读迁移方案文档与 `web/docs/README.md`
- 重新审查 `web/exporter.py` 中每日持仓成本价、已实现盈亏、浮动盈亏的计算链路
- 明确本轮重点不再是页面样式或 API，而是专门检查每日持仓会计口径在边界场景下是否仍有偏差

进行中：

- 把 Round 14 的审查目标、范围、风险和验证方式写入迁移文档
- 准备对真实样例与导出口径做一致性复核

未开始：

- 真实样例一致性检查
- 边界场景核对
- 文档结果回写

本轮目标：

- 专门审查每日持仓中的 `cost_price / cost_value / realized_pnl / unrealized_pnl` 是否仍存在边界口径偏差，并给出可复核结论

本轮范围：

- `web/exporter.py`
- `web/README.md`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮非目标：

- 不新增页面功能
- 不调整前端样式
- 不改动回测内核与风险控制算法
- 不批量刷新所有策略缓存

本轮风险：

- `legacy / slot-like` 在缺少逐笔 fills 的情况下，只能基于持仓快照做已实现/未实现拆分，需区分“设计口径”与“真实缺陷”
- 若仅看单个字段，不联动检查 `asset / cash / position_value / cum_pnl`，容易误判为新 bug

本轮验证计划：

- 基于 `strategy_library/codex_focus_medium_frontier_ge2/cache/daily_holdings.json` 做口径一致性检查
- 必要时基于 `build_daily_holdings_payload()` 对真实产物重新复算并验证：
  - `asset = cash + position_value`
  - `cum_pnl = realized_pnl + unrealized_pnl`（在 `unrealized_pnl` 非空时）
  - `holding_value - cost_value = unrealized_pnl`

### 2026-04-20 / Round 14 / implementation

已完成：

- 对 `web/exporter.py` 的每日持仓链路做了专项复核：
  - fills 驱动的 `cost_basis / avg_cost / realized_cum_by_date`
  - slot-like fallback 的 `avg_cost` 快照
  - `cost_value / unrealized_pnl / unrealized_pnl_pct` 的逐行生成
  - `summary_by_date.realized_pnl / unrealized_pnl / cum_pnl` 的汇总关系
- 对真实策略 `codex_focus_medium_frontier_ge2` 的 `daily_holdings.json` 做全量一致性检查，重点核对：
  - `asset = cash + position_value`
  - `cum_pnl = realized_pnl + unrealized_pnl`（当 `unrealized_pnl` 非空时）
  - `holding_value - cost_value = unrealized_pnl`
  - 持仓行存在 `holding_value` 时不再出现 `cost_price / cost_value` 空值
- 核对风控缩放样本行，确认当前口径为：
  - `cost_price` 保持原始持仓平均成本
  - `cost_value` 与 `unrealized_pnl` 按有效暴露同比例缩放
  - 该口径内部自洽，但因为股数存在四舍五入，`cost_price * shares` 可能与 `cost_value` 存在分角级差异，属于展示层可接受误差，不判定为 bug

进行中：

- 无

未开始：

- 无

本轮产物：

- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮验证：

- 读取并校验 `strategy_library/codex_focus_medium_frontier_ge2/cache/daily_holdings.json`
- 基于真实产物重新执行 `build_daily_holdings_payload()` 做一致性核对

本轮验证结果：

- 本轮未发现新的确认 BUG
- 真实样例中未发现以下不一致：
  - `asset` 与 `cash + position_value` 不相等
  - `cum_pnl` 与 `realized_pnl + unrealized_pnl` 不相等（在 `unrealized_pnl` 非空时）
  - `holding_value - cost_value` 与 `unrealized_pnl` 不相等
  - 持仓行 `holding_value` 存在但 `cost_price / cost_value` 仍为空

本轮遗留事项：

- `legacy / slot-like` 无逐笔 fills 时，`realized_pnl` 仍属于“基于总盈亏与当前浮盈拆分出的累计已实现收益”，不是严格意义上的逐笔成交 realized ledger；这是一项已知口径限制，不属于本轮确认 bug

### 2026-04-20 / Round 15 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读迁移方案文档与 `web/docs/README.md`
- 重新审查旧版 `web/static/library.js` 中“按股票汇总 / 按槽位汇总”的前端聚合逻辑
- 确认本轮重点是复核前端聚合口径，而不是每日持仓后端导出字段本身

进行中：

- 把 Round 15 的目标、范围、风险和验证方式写入迁移文档
- 准备对前端聚合的边界场景做最小复现实验

未开始：

- 聚合口径实验与代码审查结论整理
- 必要时的静态 JS 修复
- 验证与文档结果回写

本轮目标：

- 审查旧版详情页“按股票汇总 / 按槽位汇总”的聚合口径在边界场景下是否存在真实偏差，并在确认后修复

本轮范围：

- `web/static/library.js`
- `web/tests/test_strategy_library_catalog.py`
- `web/README.md`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮非目标：

- 不改动 Vue 详情页结构
- 不改动每日持仓后端 JSON 结构
- 不调整回测内核、风控或导出链路
- 不恢复 Vue 版本中尚未迁移的“按股票汇总 / 按槽位汇总”交互

本轮风险：

- 旧版详情页的聚合逻辑同时承担表格展示与导出，若修复不完整，可能出现“页面看起来正确但导出仍错误”的偏差
- 需要区分“目前样例未触发”与“逻辑上确实存在边界错误”，避免只因当前缓存未覆盖就漏掉 bug

本轮验证计划：

- 用最小复现实验核对同一股票跨多个槽位时的聚合成本价是否正确
- 用最小复现实验核对同一槽位多持仓且共享组合仓位时的合计仓位是否被重复累加
- 运行 `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

### 2026-04-20 / Round 15 / implementation

已完成：

- 审查旧版 `web/static/library.js` 的“按股票汇总 / 按槽位汇总”逻辑后，确认存在两个真实边界问题：
  1. 同一股票跨多个槽位聚合时，`cost_price` 之前按 `cost_value` 加权，导致聚合成本价偏高或偏低；正确口径应回到“总成本 / 总股数”
  2. 同一槽位若承载多只股票且每行都继承同一个共享仓位比，之前会把该仓位在聚合时重复累加，导致“合计仓位”被放大
- 在 `web/static/library.js` 中补充前端聚合辅助函数：
  - `estimateHoldingQuantity(row)`
  - `normalizeHoldingRowsForAggregation(rows)`
  - `aggregationPositionRatio(row)`
- 调整“按股票汇总”：
  - 聚合成本价改为 `总成本市值 / 聚合股数`
  - 聚合仓位改为使用归一化后的 `_agg_position_ratio`
- 调整“按槽位汇总”：
  - 同一槽位多持仓且共享同一仓位比时，按持仓市值占比拆分后再汇总，避免重复累加
- 更新 `web/README.md` 的用户说明，补充旧版详情页聚合口径修正说明
- 更新 `web/tests/test_strategy_library_catalog.py`，把新的静态 JS 聚合辅助函数与关键公式纳入回归断言

进行中：

- 无

未开始：

- 无

本轮产物：

- `web/static/library.js`
- `web/tests/test_strategy_library_catalog.py`
- `web/README.md`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮验证：

- 通过 Node 执行旧版 `static/library.js` 的真实函数，做最小复现实验：
  - 同一股票跨两个槽位时，聚合 `cost_price` 现回到 `15.0`
  - 同一槽位两只股票共享 `0.8` 仓位时，股票汇总分别得到 `0.3 / 0.5`，槽位汇总得到 `0.8`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

本轮验证结果：

- 已确认并修复旧版详情页聚合口径 bug
- 最小复现实验结果符合预期：
  - 聚合成本价不再按 `cost_value` 错误加权
  - 共享仓位不再在股票汇总 / 槽位汇总中重复累加
- Python 回归测试 `41` 项全部通过

本轮遗留事项：

- Vue 默认详情页当前仍未迁移“原始明细 / 按股票汇总 / 按槽位汇总”切换，因此本轮修复的是旧版详情页与其导出链路；若后续在 Vue 版恢复该能力，需要沿用同一聚合口径

### 2026-04-20 / Round 16 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读迁移方案文档与 `web/docs/README.md`
- 重新审查 `web/exporter.py`、旧版 `web/static/library.js` 与 Vue 详情页中的每日持仓原始明细展示
- 明确本轮重点是核对 broker / slot_broker 场景下“原始明细”单行仓位是否误用了组合总仓位

进行中：

- 把 Round 16 的目标、范围、风险和验证方式写入迁移文档
- 准备对 broker / slot_broker 的单行仓位来源做最小复现实验

未开始：

- broker / slot_broker 单行仓位口径实验
- 必要时的导出链路修复
- 测试与文档回写

本轮目标：

- 审查并修复 broker / slot_broker 每日持仓“原始明细”里单行仓位口径，避免每只股票错误复用组合总仓位

本轮范围：

- `web/exporter.py`
- `web/tests/test_library_regressions.py`
- `web/README.md`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮非目标：

- 不改动旧版或 Vue 页面样式
- 不改动每日持仓摘要卡片口径
- 不批量重建所有策略缓存
- 不改动回测内核、broker 撮合或风控算法

本轮风险：

- broker / slot_broker 的仓位缩放来自后处理风控，若只修前端不修导出，会导致历史表、导出与页面展示继续分裂
- 需要同时兼顾“无风控缩放”和“有风控缩放”两类场景，避免只修复一种

本轮验证计划：

- 构造 broker 最小复现实验，验证两只持仓股票不会再各自显示同一个组合总仓位
- 验证风控缩放场景下，单行 `effective_position_ratio` 能按 `holding_value / asset` 正确拆分
- 运行 `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`

### 2026-04-20 / Round 16 / implementation

已完成：

- 审查 `web/exporter.py` 后确认存在真实问题：
  - `broker / slot_broker` 的每日持仓原始明细在缺少行级仓位字段时，会把组合级 `effective_position_ratio` / `utilization_rate` 直接回填到每一只股票
  - 导致旧版详情页“原始明细”和“按日持仓历史表”中，多只持仓股票各自都显示同一个组合总仓位
- 在 `web/exporter.py` 的 broker 每日持仓导出链路中改为：
  - 优先保留行级 `utilization_rate / effective_position_ratio`
  - 若缺失，则基于 `raw_holding_value / raw_asset` 推导单行原始仓位
  - 再基于 `holding_value / asset` 推导单行有效仓位
  - 组合级仓位仅用于推导缩放比例，不再直接灌入单行字段
- 在 `web/tests/test_library_regressions.py` 新增 broker 回归用例，覆盖“组合总仓位 0.5，但两只持仓股票应拆分为 0.1875 / 0.3125”的场景
- 更新 `web/README.md` 用户说明，标明 `broker / slot_broker` 原始明细与历史表中的仓位已按单只持仓拆分展示

进行中：

- 无

未开始：

- 如有需要，可按用户指定策略重建缓存，刷新已有 `daily_holdings.json`

本轮产物：

- `web/exporter.py`
- `web/tests/test_library_regressions.py`
- `web/README.md`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮验证：

- `python -m pytest tests/test_library_regressions.py tests/test_strategy_library_catalog.py`
- 构造 broker 最小复现实验并打印 `build_daily_holdings_payload()` 输出，确认两只持仓不会再重复显示组合总仓位

本轮验证结果：

- Python 回归测试 `42` 项全部通过
- 最小复现实验结果符合预期：
  - `AAA.SZ` 单行 `utilization_rate = 0.3`、`effective_position_ratio = 0.1875`
  - `BBB.SZ` 单行 `utilization_rate = 0.5`、`effective_position_ratio = 0.3125`
  - 两行有效仓位合计 `0.5`，不再重复显示组合总仓位

本轮遗留事项：

- 本轮修复的是导出链路，旧缓存若仍保留旧版 `daily_holdings.json`，页面要看到新口径仍需重跑回测或重建对应缓存

### 2026-04-20 / Round 17 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读 `web/docs/README.md` 与本迁移文档最近两轮记录
- 重新审查 `web/exporter.py` 的 `build_daily_holdings_payload()` / `_build_slot_like_daily_holdings_payload()` / `_build_broker_daily_holdings_payload()`
- 确认本轮用户选择的是两项并行后续动作：
  - 重建当前策略库中已有策略的 `daily_holdings.json`
  - 把当前每日持仓聚合与仓位口径同步到 Vue 后续恢复方案

进行中：

- 回写 Round 17 的目标、范围、风险与验证方式

未开始：

- 新增可复用的 `daily_holdings.json` 缓存重建脚本
- 执行当前策略库缓存重建并抽查产物
- 把“原始明细 / 按股票汇总 / 按槽位汇总”口径写回 Vue 后续恢复约束

本轮目标：

- 为 `web/strategy_library/*/cache/daily_holdings.json` 提供可复用的重建入口，并立即重建当前两个策略缓存
- 明确 Vue 后续恢复每日持仓三视图时必须沿用的成本价、仓位与共享仓位聚合口径，避免旧版与新版再次分叉

本轮范围：

- `web/tools/rebuild_daily_holdings_cache.py`
- `web/README.md`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮非目标：

- 不修改回测内核、broker / slot_broker 撮合或风控逻辑
- 不直接恢复 Vue 详情页中的三视图切换 UI
- 不修改非 `daily_holdings.json` 的其他缓存文件

本轮风险：

- `slot_broker` 的每日持仓摘要依赖 `return_date_with_returns/*.csv` 与 `portfolio_fills.csv` 的组合输入，重建脚本若遗漏 fills，会让已实现盈亏口径回退
- 后续 Vue 若只迁移表格外观、不同步旧版聚合规则，仍会再次出现成本价或仓位重复累计问题
- 当前仓库存在用户未提交改动，本轮只能追加脚本与文档，不能回退现有文件状态

本轮验证计划：

- 使用新脚本重建 `bulk_0215_rsi_reclaim` 与 `codex_focus_medium_frontier_ge2` 的 `daily_holdings.json`
- 抽查重建结果，确认摘要继续满足 `asset = cash + position_value`
- 抽查持仓明细，确认单行仓位来自单行 `holding_value / asset`，而不是组合总仓位重复回填
- 运行 `python -m pytest tests/test_library_regressions.py tests/test_strategy_library_catalog.py`

### 2026-04-20 / Round 17 / implementation

已完成：

- 新增 `web/tools/rebuild_daily_holdings_cache.py`，提供可复用的每日持仓缓存重建入口：
  - 默认扫描 `web/strategy_library/*`
  - 读取 `net_value_unique_date/merged_net_value_with_sum.csv`
  - 读取 `return_date_with_returns/*.csv`
  - 如存在则一并读取 `net_value_unique_date/portfolio_fills.csv`
  - 复用 `build_daily_holdings_payload()` 重建并原子覆盖 `cache/daily_holdings.json`
- 新增 `web/tools/__init__.py`，使维护脚本可被测试直接导入
- 在 `web/tests/test_library_regressions.py` 新增回归用例，覆盖“从策略目录现有 CSV 产物重建 `daily_holdings.json`”链路
- 已执行：
  - `python tools/rebuild_daily_holdings_cache.py --name codex_focus_medium_frontier_ge2 --name bulk_0215_rsi_reclaim`
  - 两个策略缓存均已成功重建
- 已把 Vue 后续恢复每日持仓三视图必须沿用的口径同步到文档与 README：
  - 股票汇总成本价 = `总成本 / 总股数`
  - 共享槽位仓位先按单行仓位拆分，再做股票汇总 / 槽位汇总
  - `broker / slot_broker` 单行仓位只能来自单行 `holding_value / asset`，不能回退为组合总仓位

进行中：

- 无

未开始：

- Vue 详情页“原始明细 / 按股票汇总 / 按槽位汇总”切换本体迁移
- 将上述聚合规则真正下沉为前端可复用的 TypeScript 聚合工具

本轮产物：

- `web/tools/rebuild_daily_holdings_cache.py`
- `web/tools/__init__.py`
- `web/tests/test_library_regressions.py`
- `web/README.md`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮验证：

- `python tools/rebuild_daily_holdings_cache.py --name codex_focus_medium_frontier_ge2 --name bulk_0215_rsi_reclaim`
- `python -m pytest tests/test_library_regressions.py tests/test_strategy_library_catalog.py`
- 抽查重建后的两个缓存，确认：
  - `summary_by_date[*]` 满足 `asset = cash + position_value`
  - `bulk_0215_rsi_reclaim` 已重建为 `535` 个交易日、`791` 行持仓
  - `codex_focus_medium_frontier_ge2` 已重建为 `534` 个交易日、`140` 行持仓

本轮验证结果：

- 回归测试 `43` 项全部通过
- 两个现有策略的 `daily_holdings.json` 已按最新导出口径重建
- 抽查结果显示两个策略的账户摘要均未出现 `asset != cash + position_value` 的失衡情况
- Vue 后续恢复每日持仓三视图时，已具备明确的聚合口径文档约束，不再需要重新猜测旧版行为

本轮遗留事项：

- 当前 Vue 详情页仍只展示“当日持仓”原始表；若下一轮恢复三视图切换，需优先把本轮文档中的聚合口径固化为前端共享工具，避免再次在组件内分散实现

### 2026-04-20 / Round 18 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读 `web/docs/README.md` 与本迁移文档最近两轮记录
- 重新审查当前 Vue 详情页 `frontend/src/features/detail/StrategyDetailPage.vue`
- 重新对照旧版 `web/static/library.js` 中每日持仓区域的已完成功能
- 确认当前阻碍“迁移真正收尾”的主要缺口仍在 Vue 详情页每日持仓区域：
  - 缺少 `普通模式 / 专业模式`
  - 缺少 `原始明细 / 按股票汇总 / 按槽位汇总`
  - 缺少按日持仓历史表搜索 / 筛选
  - 缺少焦点日持仓导出

进行中：

- 回写 Round 18 的目标、范围、风险与验证方式

未开始：

- 抽离 Vue 端每日持仓聚合工具
- 补齐 Vue 详情页每日持仓模式切换与三视图
- 补齐历史表筛选与焦点日导出
- 运行前端构建 / 类型校验并回写结果

本轮目标：

- 让 Vue 详情页每日持仓区域覆盖旧版已承诺的核心能力，推动迁移从“主路径可用”进入“可正式替代旧版”的收尾阶段

本轮范围：

- `web/frontend/src/features/detail/StrategyDetailPage.vue`
- `web/frontend/src/features/detail/holdingsAggregation.ts`
- `web/frontend/src/types/library.ts`
- `web/frontend/src/style.css`
- `web/README.md`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮非目标：

- 不改动后端 API 结构
- 不改动净值图、对比页与回测接口
- 不重做旧版 `templates/legacy.html`

本轮风险：

- 若直接在组件内临时拼接聚合逻辑，后续维护会再次与旧版规则分叉，因此需优先抽成前端共享工具
- `simple / pro` 模式与 `detail / stock / slot` 三视图存在联动关系，若处理不当会出现按钮状态与表格内容不一致
- CSV / Excel 导出若不跟随当前视图，会再次出现 README 与实际行为不一致

本轮验证计划：

- 运行 `npm run build`，确保 Vue 代码与类型校验通过
- 运行 `python -m pytest tests/test_library_regressions.py tests/test_strategy_library_catalog.py`，确认本轮未破坏既有导出链路
- 手工核对 Vue 详情页代码，确认：
  - 普通模式默认按股票汇总展示
  - 专业模式可切换明细 / 股票 / 槽位三视图
  - 历史表支持搜索 / 槽位 / 方向筛选
  - 导出文件跟随当前焦点日与当前视图

### 2026-04-20 / Round 18 / implementation

已完成：

- 新增 `web/frontend/src/features/detail/holdingsAggregation.ts`，把旧版每日持仓聚合规则正式抽成 Vue 侧共享工具：
  - `simple / pro` 模式解析
  - `detail / stock / slot` 视图解析
  - 股票汇总与槽位汇总
  - 共享槽位仓位拆分
  - 历史表扁平化、槽位选项生成与筛选判断
- 扩展 `web/frontend/src/types/library.ts`，为每日持仓模式、视图、股票汇总行、槽位汇总行与历史表行补充显式类型
- 改造 `web/frontend/src/features/detail/StrategyDetailPage.vue`：
  - 恢复 `普通模式 / 专业模式`
  - 普通模式默认按股票汇总展示
  - 专业模式支持 `原始明细 / 按股票汇总 / 按槽位汇总`
  - 焦点日持仓导出恢复为 `CSV / Excel`
  - 历史表恢复搜索 / 槽位筛选 / 方向筛选 / 清空筛选
  - 焦点日说明文案、账户摘要卡片与交易记录摘要同步对齐旧版语义
  - 股票 / 槽位列表中继续显示盈利、亏损或持平提示
- 更新 `web/frontend/src/style.css`，为新增的模式切换、导出区与历史筛选控件补样式
- 更新 `web/README.md`，将 Vue 详情页每日持仓能力说明同步到最新状态

进行中：

- 无

未开始：

- 若未来决定彻底下线旧版，只剩清理 `legacy` 回滚入口与移除 `templates/legacy.html` / `static/library.js` 两项收尾工作

本轮产物：

- `web/frontend/src/features/detail/holdingsAggregation.ts`
- `web/frontend/src/features/detail/StrategyDetailPage.vue`
- `web/frontend/src/types/library.ts`
- `web/frontend/src/style.css`
- `web/README.md`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮验证：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_library_regressions.py tests/test_strategy_library_catalog.py`
- 代码核对：
  - 普通模式默认使用股票汇总表
  - 专业模式下三视图切换、历史筛选与导出逻辑均已接到 Vue 页面
  - 导出文件名会带焦点日和当前视图后缀

本轮验证结果：

- Vue 前端构建与类型校验通过
- Python 回归测试 `43` 项全部通过
- Vue 详情页每日持仓区域现已补齐旧版承诺的主要交互能力，迁移状态从“主路径可用”推进到“功能基本齐平，可作为默认实现长期使用”

本轮遗留事项：

- 旧版 `legacy` 页面与 `?legacy=1` 仍保留，当前更适合作为回滚兜底而非日常入口
- `vendor-echarts` chunk 仍超过 `500 kB`，构建会继续提示体积告警，但不影响本轮功能验收

### 2026-04-20 / Round 19 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读 `web/docs/README.md` 与迁移文档最新进度
- 重新审查当前 Vue 页面结构与公共样式：
  - `frontend/src/App.vue`
  - `frontend/src/style.css`
  - `frontend/src/components/PanelSummaryCard.vue`
  - `frontend/src/components/DataTable.vue`
  - `frontend/src/features/catalog/*`
  - `frontend/src/features/detail/StrategyDetailPage.vue`
  - `frontend/src/features/compare/StrategyComparePage.vue`
- 明确本轮不是补功能，而是做“正式化视觉收敛”：
  - 降低当前页面偏轻快 / 漂亮化的观感
  - 提高企业研究后台感、稳定感和信息层级清晰度

进行中：

- 回写 Round 19 的目标、范围、风险与验证方式

未开始：

- 调整全局设计 token、背景、卡片、按钮与表格视觉
- 补一个顶层产品抬头 / 导航信息，增强正式感
- 运行前端构建并回写结果

本轮目标：

- 在不改动业务信息结构的前提下，让 Vue 版本整体观感更正式、更像长期使用的研究与回测平台，而不是迁移中的演示页面

本轮范围：

- `web/frontend/src/App.vue`
- `web/frontend/src/style.css`
- `web/frontend/src/components/PanelSummaryCard.vue`
- `web/frontend/src/components/DataTable.vue`
- `web/frontend/src/features/catalog/components/CompareToolbar.vue`
- `web/frontend/src/features/catalog/components/StrategyCard.vue`
- `web/README.md`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮非目标：

- 不新增新的业务功能
- 不改动 API、回测逻辑和导出口径
- 不做新的路由或页面拆分

本轮风险：

- 如果视觉优化过度，会偏离你之前要求的“尽量对齐旧版样式”
- 若只改单个页面，不统一全局 token 与公共组件，最终仍会显得零碎
- 表格、按钮和头部样式若变化过大，可能影响当前页面的紧凑度与可读性

本轮验证计划：

- 运行 `cd web/frontend && npm run build`
- 手工核对代码，确认列表页、详情页、对比页共用同一套更克制的视觉语言
- 确认本轮仅涉及视觉与结构样式，不影响现有交互逻辑

### 2026-04-21 / Round 20 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读 `web/docs/README.md` 与迁移文档当前进度
- 重新审查以下新增可视化相关代码与说明：
  - `frontend/src/components/HoldingsHeatmapPanel.vue`
  - `frontend/src/components/TradeDistributionPanel.vue`
  - `frontend/src/features/detail/StrategyDetailPage.vue`
  - `frontend/src/lib/echarts.ts`
  - `frontend/docs/visualization-features.md`
- 已确认本轮重点不是新增功能，而是修复新增“持仓热力图 / 交易分布图”中的真实问题：
  - ECharts 新图表类型和组件未注册
  - 交易分布图读取交易字段口径与后端 `trades.records` 不一致
  - 持仓热力图遗漏空仓日期，导致时间轴被压缩
  - 持仓热力图使用了原始仓位而非页面已统一的有效仓位口径

进行中：

- 回写 Round 20 的目标、范围、风险和验证方案

未开始：

- 修复图表注册与数据转换逻辑
- 补针对新增可视化链路的最小回归测试
- 运行本轮构建与 Python 测试并回写结果

本轮目标：

- 让新增的“持仓热力图 / 交易分布图”在 Vue 详情页中能稳定渲染，并与现有每日持仓、交易记录口径保持一致

本轮范围：

- `web/frontend/src/lib/echarts.ts`
- `web/frontend/src/components/HoldingsHeatmapPanel.vue`
- `web/frontend/src/components/TradeDistributionPanel.vue`
- `web/frontend/src/features/detail/StrategyDetailPage.vue`
- `web/tests/test_strategy_library_catalog.py`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮非目标：

- 不改动回测内核、broker / slot_broker 撮合与风控逻辑
- 不重做详情页视觉风格
- 不扩展这两个图表的新交互能力
- 不处理与本轮无关的旧版页面或服务端路由问题

本轮风险：

- 如果只修前端图表、不补最小回归验证，后续再次调整 `trades.records` 或 `daily_holdings` 结构时容易回归
- 交易分布图如果直接使用自然日差值代替真实持仓条数，可能仍与回测统计中的“持仓天数”存在轻微差异，需要优先读取显式字段并仅在缺失时回退推导
- 热力图若继续按逐持仓行聚合，而不是按日期摘要口径构造，后续在共享槽位或风控缩放场景中仍可能重复累计

本轮验证计划：

- 运行 `cd web/frontend && npm run build`
- 运行 `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`
- 手工核对代码，确认：
  - `heatmap/calendar/bar` 所需 ECharts 模块已注册
  - 热力图改为覆盖全部交易日，并优先使用有效仓位口径
  - 交易分布图可兼容现有 `买入日 / 卖出日 / 盈亏` 交易段字段

### 2026-04-21 / Round 20 / implementation

已完成：

- 在 `web/frontend/src/lib/echarts.ts` 补齐新增图表所需的 ECharts 注册项：
  - `BarChart`
  - `HeatmapChart`
  - `CalendarComponent`
  - `VisualMapComponent`
- 修复 `web/frontend/src/components/HoldingsHeatmapPanel.vue`：
  - 不再依赖逐股票行再前端二次累计
  - 改为接收按日期整理后的仓位点位
  - `calendar` 与 `timeline` 两种视图都支持动态最大值
  - tooltip 统一按数值百分比输出
- 修复 `web/frontend/src/features/detail/StrategyDetailPage.vue` 中热力图数据转换：
  - 改为基于 `summary_by_date` 的 `position_value / asset` 构造每日总仓位
  - 空仓交易日也会保留为 `0` 仓位，不再从热力图和时间线中消失
  - 与详情页其它持仓展示口径对齐为“有效仓位”
- 修复 `web/frontend/src/components/TradeDistributionPanel.vue` 与详情页交易数据转换：
  - 月度分布不再直接截取字符串，而是兼容 `YYYYMMDD / YYYY-MM-DD`
  - 星期分布改为稳健日期解析，不再依赖脆弱的字符串替换
  - 交易分布现在兼容 `持仓天数 / 持仓日 / holding_days / hold_days`
  - 收益率现在兼容 `收益率 / 盈亏比例 / return_rate / 盈亏 / return`
  - 当缺少显式持仓天数字段时，回退按买卖日期差值推导
- 在 `web/tests/test_strategy_library_catalog.py` 增加最小前端回归断言，覆盖：
  - 新图表所需 ECharts 模块注册
  - 热力图切换到按日摘要口径
  - 交易分布图对旧字段别名与回退逻辑的兼容
- 同步更新 `web/frontend/docs/visualization-features.md`，让功能文档与当前实现口径一致

进行中：

- 无

未开始：

- 若后续需要进一步降低 `vendor-echarts` 体积，可单独再开一轮做更细的按组件拆分

本轮产物：

- `web/frontend/src/lib/echarts.ts`
- `web/frontend/src/components/HoldingsHeatmapPanel.vue`
- `web/frontend/src/components/TradeDistributionPanel.vue`
- `web/frontend/src/features/detail/StrategyDetailPage.vue`
- `web/frontend/docs/visualization-features.md`
- `web/tests/test_strategy_library_catalog.py`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮验证：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`
- 代码复核：
  - 热力图现已覆盖空仓交易日
  - 热力图口径与每日持仓摘要统一
  - 交易分布图现已兼容后端现有 `trades.records` 字段

本轮验证结果：

- Vue 前端构建通过
- Python 回归测试 `44` 项全部通过
- 两个新增图表在运行时所需的 ECharts 模块已补齐，不再停留在“能编译、但页面不出图”的状态
- 交易分布图不再把大量收益率和持仓天数误判为 `0`

本轮遗留事项：

- 交易分布图在缺少显式持仓天数字段时，仍只能按买卖日期自然日差值回退推导；若未来需要与回测内核的“持仓 bar 数”完全一致，可考虑后端直接补充显式字段
- `vendor-echarts` chunk 因新增图表模块已增长到约 `608 kB`，虽不阻塞本轮功能验收，但后续若继续做性能收口，建议优先处理

### 2026-04-21 / Round 21 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读 `web/docs/README.md` 与迁移文档最新进度
- 重新审查与本轮功能直接相关的代码：
  - `frontend/src/features/detail/StrategyDetailPage.vue`
  - `frontend/src/components/NetValueChartPanel.vue`
  - `frontend/src/components/HoldingsHeatmapPanel.vue`
  - `frontend/src/lib/echarts.ts`
  - `frontend/src/types/library.ts`
- 明确本轮是新增一个详情页可视化面板，而不是修改回测内核：
  - 新增“收益热力图”
  - 支持按周 / 月 / 季查看
  - 支持“收益分布 / 超额分布”切换

进行中：

- 回写 Round 21 的目标、范围、风险和验证方案

未开始：

- 实现收益热力图组件
- 接入详情页并与现有净值数据联动
- 补充最小回归断言与文档说明
- 运行构建与测试并回写结果

本轮目标：

- 在 Vue 详情页中新增收益热力图，用同一份净值数据展示周 / 月 / 季维度下的收益分布与超额分布，帮助快速识别策略在不同周期下的收益结构

本轮范围：

- `web/frontend/src/components/ReturnHeatmapPanel.vue`
- `web/frontend/src/features/detail/StrategyDetailPage.vue`
- `web/frontend/docs/visualization-features.md`
- `web/tests/test_strategy_library_catalog.py`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮非目标：

- 不改动后端 API 结构
- 不改动净值、超额曲线的原始导出逻辑
- 不新增新的服务端缓存文件
- 不扩展到对比页的多策略收益热力图

本轮风险：

- 周 / 月 / 季收益必须基于同一条累计净值链路切分，若按日收益简单求和，可能在波动较大时产生统计偏差，因此应按“分段起终点净值比值”计算
- 超额热力图必须明确沿用 `excess_net_value` 曲线，而不是临时用策略收益减基准收益近似代替
- 周度分组需统一采用稳定口径（如 ISO week），否则跨年周编号会出现排序和展示歧义

本轮验证计划：

- 运行 `cd web/frontend && npm run build`
- 运行 `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`
- 手工核对代码，确认：
  - 收益热力图支持 `week / month / quarter`
  - 支持 `return / excess` 两种模式
  - 分组收益按分段累计净值比值计算，而不是简单相加

### 2026-04-21 / Round 21 / implementation

已完成：

- 新增 `web/frontend/src/components/ReturnHeatmapPanel.vue`：
  - 支持 `week / month / quarter` 三种粒度切换
  - 支持 `return / excess` 两种口径切换
  - 使用热力图矩阵展示“年份 x 周期”的分布
  - tooltip 展示周期、起止日期与区间收益
  - 周度分组采用 ISO week 口径，避免跨年周编号混乱
- 在 `web/frontend/src/features/detail/StrategyDetailPage.vue` 中接入收益热力图：
  - 放在净值走势图下方
  - 复用同一份 `netValue` 数据，不新增后端接口
- 收益热力图计算口径已明确：
  - 收益分布使用 `net_value`
  - 超额分布使用 `excess_net_value`
  - 周 / 月 / 季区间收益按分段起止累计净值比值计算，不做简单求和
- 更新 `web/frontend/docs/visualization-features.md`：
  - 新增收益热力图说明
  - 补充数据口径、使用方式与超额按钮不可用的说明
- 更新 `web/README.md`：
  - 把收益热力图及其周 / 月 / 季、收益 / 超额能力写入当前 Vue 详情页图表能力说明
- 在 `web/tests/test_strategy_library_catalog.py` 中补充最小前端回归断言：
  - 检查 `ReturnHeatmapPanel` 已接入详情页
  - 检查收益热力图包含周 / 月 / 季分组逻辑
  - 检查收益热力图使用 `excess_net_value`
  - 检查分段收益采用 `(end / base) - 1` 口径

进行中：

- 无

未开始：

- 若后续需要，可再单独扩展到对比页多策略收益热力图；本轮先只覆盖单策略详情页

本轮产物：

- `web/frontend/src/components/ReturnHeatmapPanel.vue`
- `web/frontend/src/features/detail/StrategyDetailPage.vue`
- `web/frontend/docs/visualization-features.md`
- `web/tests/test_strategy_library_catalog.py`
- `web/README.md`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮验证：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`
- 代码复核：
  - 收益热力图已支持周 / 月 / 季切换
  - 已支持收益 / 超额切换
  - 已明确使用累计净值分段比值，而非简单日收益累加

本轮验证结果：

- Vue 前端构建通过
- Python 回归测试 `44` 项全部通过
- 收益热力图已接入详情页，且不依赖新增后端接口

本轮遗留事项：

- 当前收益热力图仅覆盖单策略详情页；若后续要做多策略同屏收益热力图，需要再单独设计对比页布局与颜色语义
- `vendor-echarts` chunk 仍维持在较大体积，本轮继续不阻塞功能验收，但后续如继续增加图表，建议优先处理体积拆分

### 2026-04-21 / Round 22 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读 `web/docs/README.md` 与迁移文档最新进度
- 重新审查与本轮功能直接相关的代码：
  - `frontend/src/features/compare/StrategyComparePage.vue`
  - `frontend/src/components/CompareChartsPanel.vue`
  - `frontend/src/components/ReturnHeatmapPanel.vue`
  - `frontend/src/types/library.ts`
  - `frontend/src/style.css`
- 明确本轮是在上一轮单策略收益热力图基础上，向对比页扩展多策略可视化：
  - 对比页新增多策略收益热力图
  - 支持按周 / 月 / 季查看
  - 支持收益 / 超额两种口径切换

进行中：

- 回写 Round 22 的目标、范围、风险和验证方案

未开始：

- 抽离收益热力图的公共计算逻辑
- 在对比页接入多策略收益热力图
- 补充文档与最小回归断言
- 运行构建与测试并回写结果

本轮目标：

- 在 Vue 对比页中新增多策略收益热力图区块，让多个策略可以在同一组周 / 月 / 季、收益 / 超额口径下并排查看收益结构差异

本轮范围：

- `web/frontend/src/components/CompareReturnHeatmapPanel.vue`
- `web/frontend/src/components/ReturnHeatmapPanel.vue`
- `web/frontend/src/features/compare/StrategyComparePage.vue`
- `web/frontend/src/utils/returnHeatmap.ts`
- `web/frontend/src/style.css`
- `web/frontend/docs/visualization-features.md`
- `web/tests/test_strategy_library_catalog.py`
- `web/README.md`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮非目标：

- 不改动后端 API 结构
- 不新增对比页专属缓存文件
- 不修改现有净值对比图与相关性分析的交互
- 不做跨策略汇总后的单张总热力图

本轮风险：

- 多策略热力图若各自使用独立颜色范围，横向比较会失真，因此同屏卡片应共享颜色范围
- 对比页策略数量可能较多，需避免新增图表再次触发横向溢出
- 某些策略可能没有 `excess_net_value`，需要保证“超额分布”模式下页面仍稳定展示

本轮验证计划：

- 运行 `cd web/frontend && npm run build`
- 运行 `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`
- 手工核对代码，确认：
  - 对比页已接入收益热力图
  - 多策略卡片共享周 / 月 / 季与收益 / 超额切换
  - 多策略卡片共享同一颜色范围，便于横向比较

### 2026-04-21 / Round 22 / implementation

已完成：

- 新增 `web/frontend/src/utils/returnHeatmap.ts`：
  - 抽离单策略 / 多策略共用的收益热力图分组与计算逻辑
  - 统一输出周 / 月 / 季分组标签
  - 统一沿用累计净值分段比值 `(end / base) - 1` 口径
  - 保留 ISO week 分组函数，避免周度跨年歧义
- 新增 `web/frontend/src/components/ReturnHeatmapChart.vue`：
  - 抽离通用热力图渲染内核
  - 支持外部传入共享颜色范围，供对比页横向统一视觉标尺
- 重构 `web/frontend/src/components/ReturnHeatmapPanel.vue`：
  - 继续服务单策略详情页
  - 改为复用公共计算逻辑与通用图表内核
- 新增 `web/frontend/src/components/CompareReturnHeatmapPanel.vue`：
  - 在对比页中并排展示多个策略的收益热力图
  - 支持统一的 `week / month / quarter` 切换
  - 支持统一的 `return / excess` 切换
  - 各策略卡片共享 `sharedMaxAbs` 颜色范围，便于横向比较
  - 当个别策略缺少 `excess_net_value` 时，会在卡片上明确提示
- 更新 `web/frontend/src/features/compare/StrategyComparePage.vue`：
  - 新增对比页收益热力图数据组装逻辑
  - 在“曲线对比”下方接入 `CompareReturnHeatmapPanel`
  - 对比页说明文案中加入收益热力图能力
- 更新文档：
  - `web/frontend/docs/visualization-features.md`
  - `web/README.md`
  - `web/docs/README.md`
- 更新测试 `web/tests/test_strategy_library_catalog.py`：
  - 检查对比页已接入 `CompareReturnHeatmapPanel`
  - 检查收益热力图公共逻辑已抽离到 `returnHeatmap.ts`
  - 检查对比页使用共享颜色范围 `sharedMaxAbs`

进行中：

- 无

未开始：

- 若后续需要，可继续扩展为“多策略汇总总览热力图”或“可排序的收益热力图区”

本轮产物：

- `web/frontend/src/utils/returnHeatmap.ts`
- `web/frontend/src/components/ReturnHeatmapChart.vue`
- `web/frontend/src/components/ReturnHeatmapPanel.vue`
- `web/frontend/src/components/CompareReturnHeatmapPanel.vue`
- `web/frontend/src/features/compare/StrategyComparePage.vue`
- `web/frontend/src/style.css`
- `web/frontend/docs/visualization-features.md`
- `web/tests/test_strategy_library_catalog.py`
- `web/README.md`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮验证：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`
- 代码复核：
  - 对比页已接入收益热力图面板
  - 同一组周 / 月 / 季与收益 / 超额按钮会联动所有策略卡片
  - 多策略热力图共享同一颜色范围，便于横向比较

本轮验证结果：

- Vue 前端构建通过
- Python 回归测试 `44` 项全部通过
- 对比页收益热力图已接入，且不依赖新增后端接口或缓存文件

本轮遗留事项：

- 当前对比页收益热力图采用并排卡片展示；若后续策略数量进一步增多，可再考虑增加折叠、排序或分页能力
- `vendor-echarts` chunk 仍维持在较大体积，本轮继续不阻塞功能验收，但后续如继续增加图表，建议优先处理体积拆分

### 2026-04-21 / Round 23 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读 `web/docs/README.md` 与迁移文档最新进度
- 重新审查收益热力图相关代码：
  - `frontend/src/components/ReturnHeatmapPanel.vue`
  - `frontend/src/components/CompareReturnHeatmapPanel.vue`
  - `frontend/src/components/ReturnHeatmapChart.vue`
  - `frontend/src/utils/returnHeatmap.ts`
- 确认当前详情页与对比页虽然功能一致，但默认值、说明文案与按钮渲染仍分散在两个组件中，后续容易继续漂移

进行中：

- 回写 Round 23 的目标、范围、风险和验证方案

未开始：

- 抽离收益热力图默认配置与按钮选项
- 统一详情页 / 对比页的说明文案生成逻辑
- 补充测试与文档说明
- 运行构建与测试并回写结果

本轮目标：

- 统一详情页与对比页收益热力图的默认粒度、默认口径、按钮配置与标题说明风格，降低后续维护时的口径漂移风险

本轮范围：

- `web/frontend/src/components/ReturnHeatmapPanel.vue`
- `web/frontend/src/components/CompareReturnHeatmapPanel.vue`
- `web/frontend/src/utils/returnHeatmap.ts`
- `web/frontend/docs/visualization-features.md`
- `web/tests/test_strategy_library_catalog.py`
- `web/README.md`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮非目标：

- 不改动收益热力图的收益计算口径
- 不改动对比页卡片布局
- 不新增后端接口或缓存
- 不把热力图状态同步到 URL

本轮风险：

- 若只统一文案而不统一默认常量与按钮配置，后续两处组件仍可能再次分叉
- 若文案统一过度，可能丢失对比页“共享颜色范围”的关键信息，需要保留场景差异但保持表达风格一致

本轮验证计划：

- 运行 `cd web/frontend && npm run build`
- 运行 `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`
- 手工核对代码，确认：
  - 详情页与对比页都引用同一组默认常量
  - 周 / 月 / 季与收益 / 超额按钮来自同一组选项定义
  - 详情页与对比页说明文案的语气和结构保持一致

### 2026-04-21 / Round 23 / implementation

已完成：

- 更新 `web/frontend/src/utils/returnHeatmap.ts`：
  - 新增统一默认常量：
    - `DEFAULT_RETURN_HEATMAP_GRANULARITY`
    - `DEFAULT_RETURN_HEATMAP_METRIC_MODE`
  - 新增统一按钮配置：
    - `RETURN_HEATMAP_GRANULARITY_OPTIONS`
    - `RETURN_HEATMAP_METRIC_OPTIONS`
  - 新增统一说明文案生成函数：
    - `buildReturnHeatmapPanelNote`
  - 让详情页与对比页都从同一处继承默认粒度、默认口径和说明文案结构
- 更新 `web/frontend/src/components/ReturnHeatmapPanel.vue`：
  - 改为使用统一默认常量初始化
  - 周 / 月 / 季与收益 / 超额按钮改为基于统一配置渲染
  - 说明文案改为调用 `buildReturnHeatmapPanelNote`
- 更新 `web/frontend/src/components/CompareReturnHeatmapPanel.vue`：
  - 改为使用统一默认常量初始化
  - 周 / 月 / 季与收益 / 超额按钮改为基于统一配置渲染
  - 说明文案改为调用 `buildReturnHeatmapPanelNote`
  - 保留对比页“共享颜色范围”的场景说明，但整体表达风格与详情页保持一致
- 更新文档：
  - `web/frontend/docs/visualization-features.md`
  - `web/README.md`
  - `web/docs/README.md`
- 更新测试 `web/tests/test_strategy_library_catalog.py`：
  - 检查详情页与对比页都引用统一默认常量
  - 检查两处按钮都来自统一选项定义
  - 检查统一说明文案生成函数存在

进行中：

- 无

未开始：

- 若后续需要，可继续把热力图当前状态同步到 URL 或全局页面偏好中

本轮产物：

- `web/frontend/src/utils/returnHeatmap.ts`
- `web/frontend/src/components/ReturnHeatmapPanel.vue`
- `web/frontend/src/components/CompareReturnHeatmapPanel.vue`
- `web/frontend/docs/visualization-features.md`
- `web/tests/test_strategy_library_catalog.py`
- `web/README.md`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮验证：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`
- 代码复核：
  - 详情页与对比页都引用同一组默认常量
  - 周 / 月 / 季与收益 / 超额按钮来自同一组选项定义
  - 详情页与对比页说明文案的语气和结构保持一致

本轮验证结果：

- Vue 前端构建通过
- Python 回归测试 `44` 项全部通过
- 收益热力图默认交互与说明口径已在详情页 / 对比页统一

本轮遗留事项：

- 当前统一的是组件级默认值和说明文案；若后续要做到“用户上次选择的粒度 / 口径跨页面记忆”，需要再单独设计持久化方案
- `vendor-echarts` chunk 仍维持在较大体积，本轮继续不阻塞功能验收，但后续如继续增加图表，建议优先处理体积拆分

### 2026-04-21 / Round 24 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读 `web/docs/README.md` 与迁移文档最新进度
- 重新审查当前问题相关代码：
  - `frontend/src/components/ReturnHeatmapChart.vue`
  - `frontend/src/components/HoldingsHeatmapPanel.vue`
  - `frontend/src/utils/returnHeatmap.ts`
  - `frontend/src/features/detail/StrategyDetailPage.vue`
- 识别到两类展示缺陷：
  - 收益热力图已渲染单元格与 tooltip，但颜色映射没有稳定生效
  - 持仓热力图当前“日历视图”仍保留周六 / 周日空列，且跨年后横向时间区分不够清晰

进行中：

- 回写 Round 24 的目标、范围、风险和验证方案

未开始：

- 修复收益热力图颜色映射
- 将持仓热力图日历视图改为仅展示交易周（周一到周五）
- 增强持仓热力图横轴的跨年标识
- 补充测试与文档说明
- 运行构建与测试并回写结果

本轮目标：

- 修复收益热力图颜色缺失问题，并将持仓热力图的日历视图调整为更符合交易日认知的“交易周热力图”，去掉周六 / 周日并明确区分年份

本轮范围：

- `web/frontend/src/components/ReturnHeatmapChart.vue`
- `web/frontend/src/components/HoldingsHeatmapPanel.vue`
- `web/frontend/src/utils/returnHeatmap.ts`
- `web/frontend/docs/visualization-features.md`
- `web/tests/test_strategy_library_catalog.py`
- `web/README.md`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮非目标：

- 不改动收益热力图收益计算公式
- 不改动持仓热力图时间线视图的核心统计口径
- 不改动后端持仓数据结构
- 不新增后端接口或缓存

本轮风险：

- 若仅调整调色盘而不修正热力图值维度映射，颜色问题可能在不同数据集下仍然复现
- 持仓热力图从自然周日历改为交易周后，需确保用户仍能看懂横轴时间推进与跨年边界
- 交易周热力图若缺少横向缩放能力，多年份数据可能仍显拥挤

本轮验证计划：

- 运行 `cd web/frontend && npm run build`
- 运行 `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`
- 手工核对代码，确认：
  - 收益热力图显式按数值维度映射颜色
  - 持仓热力图只显示周一至周五
  - 持仓热力图横轴已增加年份区分

### 2026-04-21 / Round 24 / implementation

已完成：

- 更新 `web/frontend/src/utils/returnHeatmap.ts`：
  - 将收益热力图 `seriesData` 改为显式使用 `xIndex / yIndex / value` 结构
  - 保留周期标签与日期信息作为额外维度，供 tooltip 使用
- 更新 `web/frontend/src/components/ReturnHeatmapChart.vue`：
  - 为 `visualMap` 显式指定 `dimension: 2`
  - tooltip 改为从附加维度中读取周期标签，避免颜色映射与显示文案耦合
  - 修复收益热力图“单元格存在但颜色不显示”的问题
- 更新 `web/frontend/src/components/HoldingsHeatmapPanel.vue`：
  - 将原“日历视图”调整为更贴近交易场景的“交易周”热力图
  - 过滤周六 / 周日，不再显示自然周末空列
  - 横轴拆分为月份与顶部年份标识，跨年时更容易识别
  - 增加横向 `dataZoom`，便于查看多年份数据
  - 时间线视图的横轴标签也补充了跨年年份显示
- 更新文档：
  - `web/frontend/docs/visualization-features.md`
  - `web/README.md`
  - `web/docs/README.md`
- 更新测试 `web/tests/test_strategy_library_catalog.py`：
  - 检查收益热力图显式绑定 `dimension: 2`
  - 检查持仓热力图包含周末过滤逻辑
  - 检查持仓热力图使用 `周一` 到 `周五` 五个工作日维度
  - 检查持仓热力图加入顶部年份轴与横向缩放配置

进行中：

- 无

未开始：

- 若后续需要，可继续把交易周热力图改为支持“按月折叠 / 展开”或更强的区间定位

本轮产物：

- `web/frontend/src/utils/returnHeatmap.ts`
- `web/frontend/src/components/ReturnHeatmapChart.vue`
- `web/frontend/src/components/HoldingsHeatmapPanel.vue`
- `web/frontend/docs/visualization-features.md`
- `web/tests/test_strategy_library_catalog.py`
- `web/README.md`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮验证：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`
- 代码复核：
  - 收益热力图已显式按数值维度映射颜色
  - 持仓热力图只显示周一至周五
  - 持仓热力图横轴已增加年份区分

本轮验证结果：

- Vue 前端构建通过
- Python 回归测试 `44` 项全部通过
- 收益热力图颜色映射已恢复
- 持仓热力图已切换为更清晰的交易周展示

本轮遗留事项：

- 交易周热力图当前通过顶部年份轴和底部月份轴区分时间；若后续需要更强的跨年定位，可再增加固定年份分隔线
- `vendor-echarts` chunk 仍维持在较大体积，本轮继续不阻塞功能验收，但后续如继续增加图表，建议优先处理体积拆分

### 2026-04-21 / Round 25 / planning

已完成：

- 重新阅读 `web/docs/WORKFLOW_RULES.md`
- 重新阅读 `web/docs/README.md` 与迁移文档最新进度
- 重新审查本轮直接相关代码：
  - `frontend/src/components/HoldingsHeatmapPanel.vue`
  - `frontend/src/components/ReturnHeatmapChart.vue`
  - `frontend/src/utils/returnHeatmap.ts`
  - `frontend/docs/visualization-features.md`
- 确认当前状态：
  - 收益热力图颜色已恢复，但 0 附近的涨跌层次仍偏粗
  - 交易周热力图已有年份顶轴，但跨年边界仍缺少更直观的分隔线

进行中：

- 回写 Round 25 的目标、范围、风险和验证方案

未开始：

- 为交易周热力图增加年份分隔线
- 为收益热力图增加更细分的颜色带
- 更新文档与最小回归断言
- 运行构建与测试并回写结果

本轮目标：

- 让交易周热力图的跨年边界更醒目，同时让收益热力图在 0 附近的盈亏变化拥有更细分的色带，提升肉眼判读效率

本轮范围：

- `web/frontend/src/components/HoldingsHeatmapPanel.vue`
- `web/frontend/src/components/ReturnHeatmapChart.vue`
- `web/frontend/docs/visualization-features.md`
- `web/tests/test_strategy_library_catalog.py`
- `web/README.md`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮非目标：

- 不改动收益热力图的收益计算公式与分组规则
- 不改动持仓热力图时间线视图的统计逻辑
- 不新增后端接口、缓存或 URL 状态同步

本轮风险：

- 年份分隔线若过重，可能压过热力图本身颜色，需要控制线条透明度与宽度
- 收益热力图色带若过多且对比过强，可能削弱中性区域可读性，需要围绕 0 维持足够浅的过渡层

本轮验证计划：

- 运行 `cd web/frontend && npm run build`
- 运行 `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`
- 手工核对代码，确认：
  - 交易周热力图含明确年份分隔线
  - 收益热力图颜色带数量已多于当前三段渐变
  - 0 附近颜色仍保持浅色过渡，便于识别小幅盈亏

### 2026-04-21 / Round 25 / implementation

已完成：

- 更新 `web/frontend/src/components/HoldingsHeatmapPanel.vue`：
  - 为交易周热力图增加年份分隔线
  - 分隔线以 `markLine` 方式绘制，和顶部年份轴配合使用，强化跨年边界感
  - 保持周一到周五五个工作日维度不变
- 更新 `web/frontend/src/components/ReturnHeatmapChart.vue`：
  - 将收益热力图颜色带从三段渐变扩展为更细分的多段渐变
  - 在 0 附近保留更细的浅色过渡，便于识别小幅盈利 / 小幅亏损
  - 维持显式 `dimension: 2` 的颜色映射绑定，避免颜色再次丢失
- 更新文档：
  - `web/frontend/docs/visualization-features.md`
  - `web/README.md`
  - `web/docs/README.md`
- 更新测试 `web/tests/test_strategy_library_catalog.py`：
  - 检查交易周热力图包含 `markLine`
  - 检查交易周热力图包含年份分隔逻辑
  - 检查收益热力图颜色带包含更细的浅绿 / 浅红过渡色

进行中：

- 无

未开始：

- 若后续需要，可再进一步细化收益热力图 0 附近的分段规则，或把年份分隔线做成可配置开关

本轮产物：

- `web/frontend/src/components/HoldingsHeatmapPanel.vue`
- `web/frontend/src/components/ReturnHeatmapChart.vue`
- `web/frontend/docs/visualization-features.md`
- `web/tests/test_strategy_library_catalog.py`
- `web/README.md`
- `web/docs/README.md`
- `web/docs/VUE3_MIGRATION_IMPLEMENTATION_PLAN_2026-04-20.md`

本轮验证：

- `cd web/frontend && npm run build`
- `python -m pytest tests/test_strategy_library_catalog.py tests/test_library_regressions.py`
- 代码复核：
  - 交易周热力图含明确年份分隔线
  - 收益热力图颜色带已扩展为多段渐变
  - 0 附近仍保持浅色过渡

本轮验证结果：

- Vue 前端构建通过
- Python 回归测试 `44` 项全部通过
- 交易周热力图跨年边界更醒目
- 收益热力图 0 附近色带更细，便于识别小幅盈亏

本轮遗留事项：

- 年份分隔线与多段色带目前均为静态配置；若后续需要更高定制度，可再抽成可配置主题项
- `vendor-echarts` chunk 仍维持在较大体积，本轮继续不阻塞功能验收，但后续如继续增加图表，建议优先处理体积拆分


## 11. 回滚方案

若 Vue 骨架或后续迁移阶段出现问题：

- 保留当前 Flask + 原生 JS 页面作为主入口
- 新增 Vue 工程仅作为并行目录，不影响现有运行
- 任一阶段都可仅回退 `web/frontend/` 及对应文档，不影响现有线上逻辑

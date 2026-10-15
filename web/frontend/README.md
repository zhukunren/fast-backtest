# Web Vue 3 Frontend

该目录用于承载 `web/` 子系统的 Vue 3 + TypeScript + Vite 前端工程。

当前定位：

- 作为 `web` 策略库的默认 Vue 3 前端
- 主信息架构为策略与因子目录、详情、对比、策略生产和受限管理台
- 生产入口通过 Vite manifest 加载构建产物

## 启动

先启动现有 Flask 服务：

```powershell
python -m web
```

再启动 Vue 开发服务器：

```powershell
cd web/frontend
npm install
npm run dev
```

默认访问：

```text
http://127.0.0.1:5173
```

开发模式下，Vite 会把 `/api/*` 代理到：

```text
http://127.0.0.1:5000
```

如需修改代理目标，可设置环境变量：

```powershell
$env:VITE_DEV_PROXY_TARGET='http://127.0.0.1:5000'
```

如果要让 Flask 页面在开发期直接加载 Vite 开发服务器，可设置：

```powershell
$env:WEB_VUE_DEV_SERVER='http://127.0.0.1:5173'
```

此时访问 Flask 的 `/`、`/strategies/<name>` 时，会直接注入 Vite 开发入口。

## 验证与构建

当前 Vite 8 与 Vitest 4 工具链支持 Node.js
`^20.19.0 || ^22.12.0 || >=24.0.0`，本仓库已使用 Node.js `24.6.0`
验证。安装锁定依赖并依次运行单元测试、类型检查和生产构建：

```powershell
cd web/frontend
npm ci
npm run audit:dependencies
npm run format:check
npm run test:unit
npm run test:coverage:all
npx vue-tsc -b
npm run build
```

代码格式由 `.prettierrc.json` 和根目录 `.editorconfig` 统一：UTF-8、LF、2 空格、
单引号、无分号和 120 字符目标行宽。`npm run format` 修复前端源码、配置和原型的排版，
`npm run format:check` 只检查，required Web 门禁在单测前执行。构建产物、运行输出、
`node_modules` 和 npm lockfile 不交给 formatter 改写；依赖版本仍由 lockfile 固定。

`npm run test:unit` 使用 Vitest、Vue Test Utils、happy-dom 和 V8 coverage，
不会启动 watch 模式。当前稳定白名单包括：

- `src/api/**/*.ts`
- `src/utils/chart.ts`
- `src/utils/returnHeatmap.ts`
- `src/features/detail/holdingsAggregation.ts`
- `src/components/EmptyState.vue`

白名单对每个文件分别要求 statements `>=90%`、branches `>=80%`；聚合报告保存到
`output/tools/frontend_coverage/coverage-summary.json`。独立的
`npm run test:coverage:all` 会纳入全部可执行 TypeScript/Vue 源码，只排除
测试夹具和纯类型声明，并硬性要求 statements `>=70%`、branches `>=60%`、
functions `>=65%`、lines `>=70%`。全源报告保存到
`output/tools/frontend_coverage_all/coverage-summary.json`；白名单成绩不会被表述成整体覆盖率。

仓库级 full quality gate 使用 `--include-web-build` 时，会先执行 required
的 `npm run test:unit` 和 `npm run test:coverage:all`，通过后再执行
`npm run build`，最后审计前端 bundle。

生产构建通过 `scripts/build.mjs` 在独立 `.vite/build-*` 目录运行类型检查和 Vite，
验证 manifest 的入口、静态/动态依赖、JS、CSS 和图片文件全部存在后，先发布资源，
最后原子替换 `dist/.vite/manifest.json`。构建失败保持当前入口可用；旧版哈希资源保留，
已打开的页面仍可加载旧版组件。不要删除在线 `dist`，也不要直接用 `vite build`
覆盖在线目录。`npm run test:build` 验证失败构建、缺失 CSS、不可变资源冲突、路径越界、
旧组件保留和并发构建锁，并纳入 `test:unit`。异常退出遗留 `.vite/build.lock` 时，先根据
其 `owner.json` 核实构建进程已退出，再删除该锁。

Nginx 反代使用 `deploy/nginx-frontend.conf`：静态目录缺资源时转交 Flask 的
`/__frontend/assets/*`，让入口和资源始终以同一 `dist` 为准。静态副本只作为缓存，
同步遗漏不会再导致入口 404。将 `deploy/nginx-cache-policy.conf` 安装到 Nginx 的 `http`
上下文，将前端 location 片段安装到 TLS `server` 上下文，并保留页面代理的
`add_header Cache-Control $fast_backtest_html_cache_control always;`。替换原有的同路径
location，不要重复定义。`nginx -t` 通过后再 reload；路径和端口按部署调整。
成功的哈希资源可以长期缓存，缺失资源返回 `no-store`，HTML 返回 `no-cache`。

`npm run audit:dependencies` 会分别审计完整依赖树和仅生产依赖树，并按
`dependency-audit-policy.json` 的零漏洞预算 fail-closed。当前 lockfile 的两个
scope 都是 `0` 项。Vite、PostCSS、Vue 和 ECharts 已升级到公告修复版；
策略生产面板发布时将 Vue 的最低版本更新为 `3.5.44`，lockfile 锁定 `3.5.44`，
并将 `source-map-js` 更新到 `1.2.2`，通过完整与生产依赖审计。
`@vue/test-utils` 的旧 `js-beautify` 依赖由精确 override 升级，并固定其仅供
CLI 使用的 `nopt` 到兼容当前 Node 范围的版本。不得使用
`npm audit fix --force` 绕过这些兼容约束。

## 页面阅读与视觉验证

策略索引和指标表均可切换舒适／紧凑密度。右侧“研究聚焦”在未选择策略时显示当前筛选概况，
点击策略名称后展示对应摘要并按需读取净值；筛选使已选策略离开当前列表时，预览返回概况。
窄屏将选中策略的净值图放在该行摘要下，保留日期滑块和框选操作；同一时间只显示一张选中曲线。
策略详情收紧标题、指标和图表工具栏，优先呈现主净值图；“重新回测”为主要操作，报告和对比为次要操作，
结果信息与刷新放在“更多”中。日期定位、框选缩放、历史结果比较与个股穿透继续可用。
策略对比在简短结论后先展示净值和超额曲线，再展示指标与评分；桌面摘要列数随实际选择的 2–4 个策略调整。

因子目录将结果状态和过期原因显示为中文，次要条件集中在高级筛选。因子详情先说明结果是否可用、
下一步建议和静态股票池限制，再展示指标；缺失数值显示“未生成”，实际零值继续显示为零。
概览、IC、衰减、分层与暴露为主要页签，合同、有效性与历史版本收在“研究记录”，
原 `tab=contract`、`tab=validity`、`tab=generations` 深链接仍可直接打开。
因子对比未选择时提供原位“选择因子”入口、2–4 个约束和真实目录数量；目录不足两个时明确说明。
研究合同可比时才展示共享日期轴、数值刻度和因子色标的 RankIC 图，以及使用统一颜色幅度的周期衰减热图。

全局面包屑随当前目录、详情与对比路由更新，详情加载后显示实际名称；返回目录保留有效的筛选地址。
收益使用涨红跌绿的市场颜色，操作状态和生产目标达标状态使用独立的状态标识。

逐页浏览器验收覆盖策略与因子的目录、详情、对比，以及策略生产和管理后台，共八个页面，
核对桌面与窄屏、亮暗主题、标题与返回导航、内容溢出和关键操作入口。
详情首屏图表位置和列表密度需要浏览器截图或元素尺寸证据，不能仅凭单元测试判定。
当前真实因子目录仅有 M5，多因子 RankIC 与衰减布局需使用明确标识的模拟数据验证，不能宣称真实多因子评价通过。
本轮证据保存到 `output/tools/site_visual_refresh_20261014/`，验收结果以该目录实际报告为准。
模拟 API 的界面验证不证明真实回测、维护执行或生产部署成功。

## 策略生产面板

`/strategy-production` 使用记录导航与主工作区：左侧搜索与切换生产记录，主工作区创建策略或查看结果。
新建时，策略要求和生产设置集中在同一表单内；生产设置统一包含运行模式、组合方式、日期、持仓与绩效目标，
有效回测次数和生成模型位于该区域内的高级设置中。已有任务的固定条件和原始策略要求合并在结果上方，默认折叠；
“复用条件新建”复制原始策略要求和条件到新草稿，编辑不会修改原记录，也不会自动提交。
旧 `/codex` 链接继续兼容，页面加载后自动转为新地址并保留原有查询参数。
组合方式只提供“独立槽位”“固定权重再平衡”“动态目标权重”，分别对应内部配置值
`slot_broker`、`fixed_rebalance`、`target_weight`；页面选择、历史条件与教学演示统一显示中文名称。
生成模型按服务返回的真实名称展示，默认选中 GPT-5.6-Sol，并在提交请求中明确发送 `gpt-5.6-sol`。Astra 型号保留展示但灰色禁选；新建任务重置为该默认模型，复用历史 Astra 任务也改用该默认，原记录保持不变。其他可用模型的手动选择在轮询期间保留；若账号不提供所选模型，须重新选择可用型号。服务诊断和生产日志保留真实模型名称。
页面使用策略服务状态与登录说明，生产任务仍需完成服务授权；前端文案不改变实际认证流程。
所有生产控件均位于同一原生表单内。提交时若参数不合法，会先展开生产设置及相关高级设置，再显示浏览器原生校验提示。
结果区分为“回测与迭代”“生产日志”“源码与配置”三个页签，支持方向键和 Home/End 切换。
默认展示最近有效回测，点击轮次查看历史指标与目标差距；收益和胜率显示距下限的差距，回撤按绝对值
对照上限，差距单位为百分点。无效轮次只展示修复反馈，绩效不参与判定，也不计入有效回测次数。
评估模式只显示胜率，单股模式显示信号验证，固定权重组合不显示胜率目标。
安装入口仅针对末轮有效且达标的组合回测；查看历史轮次时须先返回达标轮次。已安装任务仍可查看策略详情和导出缓存。
新建任务可从左侧新建按钮或详情顶部的“复用条件新建”进入；手机端记录默认收起，设置保持在主表单内，字段按屏宽换列。
历史记录显示服务端提供的最近活动、完成或开始时间；缺少时间时显示“时间未记录”，不补造提交时间。
筛选后的记录达到八条时按今天、昨天、更早与时间未记录分组。结果指标在窄屏自动换列，
累计收益的涨跌颜色与“达标／未达标”标签分别表达收益方向和目标完成状态。

策略生产面板定向回归可在仓库根目录运行：

```bash
npm --prefix web/frontend run test -- run src/features/codex/CodexPage.test.ts src/features/codex/CodexRunCard.test.ts src/features/codex/codexPresentation.test.ts src/features/codex/PortfolioRulesDemo.test.ts
```

集中设置版的浏览器脚本、报告与亮暗主题截图保存到 `output/tools/strategy_settings_release_20261015/`，覆盖 1440、1024、
960、736、390 和 320 像素宽度、页签、历史轮次、条件复用、全部控件归属同一表单及嵌套折叠区域的原生校验。
浏览器 API 使用模拟响应，只验证界面行为，不证明真实策略回测或策略入库成功。
模型选择版的测试、依赖审计、构建、入口备份及公网验证保存在 `output/tools/strategy_models_release_20261015/`；浏览器还需确认真实名称、默认模型的提交值、Astra 原生禁选及灰色显示，以及新建和条件复用的模型处理。

页面标题右侧的“持仓规则演示”打开 SVG 教学弹窗，可切换“独立槽位”“固定权重再平衡”
和“动态目标权重”，播放或逐步查看每日候选、买卖执行、持仓与现金变化。资产面积与金额成正比，
演示跟随页面亮暗主题；切换演示规则不会改变任务的回测配置。股票代码为真实代码，信号、价格和交易
为教学示意，省略费用和手数。日期使用 `T`、`T+1`、`T+2` 等相对交易日，`T+1` 表示下一交易日；
固定权重再平衡的月度间隔仍在步骤说明中标明。候选旁的 96、90、84 等数字明确标为“评分”，
仅示意当日排序。突出显示的事件说明跟随步骤更新，解释买入、卖出、跌停无法卖出及跨交易日变化。
独立槽位示例有两组、每组两个槽位，按交易日逐组建仓：从 `T` 收盘的 Top4 候选取前两只，在 `T+1` 开盘买入第一组，
第二组仍为现金；从 `T+1` 收盘的新 Top4 候选取前两只，在 `T+2` 开盘才买入第二组。每笔买入均执行前一交易日的计划，
信号出现时只分配计划，不直接买入股票。
可用 `/strategy-production?portfolio_demo=fixed_rebalance` 直接打开指定规则，
参数也支持 `slot_broker` 和 `target_weight`。

历史列表每条记录和详情页顶部均提供删除入口，确认后移除已结束的生产记录；刷新后仍保持删除。
正在运行或停止中的记录需先取消并等待结束。删除失败时保留记录并显示原因；删除当前记录后切换到
下一条可用记录，无剩余记录时进入新建页。已安装策略、导出缓存和源码文件保留，活跃的缓存导出
仍由全局任务中心跟踪。

“回测并导出缓存”提交后展示排队、执行或结束阶段、耗时和实际策略完成计数。单策略运行中没有
内部完成百分比，进度条显示不定进度；“任务详情”可展开任务 ID、提交与更新时间、逐策略结果、耗时和错误。
全局任务中心展示同一任务，离开策略生产页后继续查询；同一标签页刷新后恢复原任务的状态查询。
多个导出同时存在时，任务中心继续展示仍在运行的任务；重新导出后，历史任务仍可按原编号刷新详情。
完成、失败或取消后可重新导出。查询失败显示“状态同步失败”，可刷新重试；任务记录不存在时显示
“记录不可用”，不会视为成功。合法的无交易信号结果可完成，缺少完整结果的任务不能显示导出成功。

缓存导出进度与生产记录删除的前端定向回归在仓库根目录运行：

```sh
npm --prefix web/frontend run test -- run src/stores/cacheExportStore.test.ts src/features/codex/CodexPage.test.ts src/components/CacheExportTaskPanel.test.ts src/utils/cacheExportTask.test.ts src/components/TaskCenterDrawer.test.ts
```

定向回归不替代 required 的全量 `npm run test:unit`。浏览器验收需检查提交、任务详情、任务中心、
路由切换和同标签页刷新，覆盖运行、完成、失败、取消、查询失败重试与 `404`，并核对窄屏和亮暗主题。
定向测试还覆盖多任务完成顺序、超过 20 条记录时保留活跃任务，以及历史任务刷新与过期响应隔离。
本轮浏览器脚本、报告和截图保存到 `output/tools/cache_export_progress_20261014/`，结果以实际报告为准；
模拟响应只验证进度展示和交互，不证明真实回测或缓存发布成功。
记录删除另需检查确认与取消、失败后保留、删除后的选择切换、刷新后持续隐藏和过期轮询响应隔离，
以及窄屏、亮暗主题和弹窗键盘操作；浏览器证据保存到 `output/tools/production_record_delete_20261014/`。
模拟界面验证不替代后端鉴权、运行状态限制与删除持久性的回归。

## 管理后台

`/admin` 先读取管理状态，连接成功后才启用维护和策略操作。顶部展示维护任务、最新行情日期、
当前版本和版本状态；“更新数据”与“更新版本”分成两张维护卡，服务器策略独立列表管理。
“上传策略”默认收起，展开后仍通过 ZIP 策略包安装。更新控制台在任务运行或失败时默认展开，
完成后可展开查看历史输出；长日志在控制台内部滚动。界面支持亮暗主题，窄屏按纵向顺序阅读。
手机端服务器策略以逐条记录显示，重命名和删除按钮直接可见；尚无维护记录时只显示一行提示，
有任务后再展开更新控制台。

版本更新、策略重命名和删除确认弹窗支持 Tab / Shift+Tab 圈定焦点、Esc 关闭和关闭后恢复触发按钮焦点；
提交中按操作状态限制关闭。生产管理接口返回 `401` 时，需在管理令牌表单中完成正常认证，
不能通过关闭认证或修改后端安全配置完成视觉验收。

定向交互回归可在仓库根目录运行：

```sh
npm --prefix web/frontend run test -- run src/features/admin/AdminPage.test.ts src/features/admin/StrategyManagementPanel.test.ts
```

浏览器视觉验收需覆盖桌面与移动端、亮暗主题、初次加载、认证、空态、上传展开、运行、失败和取消状态，
核对页面无横向溢出、日志滚动及三类弹窗的键盘操作。本轮脚本与报告、截图保存在
`output/tools/admin_redesign_20261014/`。启动当前前端后，按脚本所需的 Playwright 与 Chromium 路径配置环境，
使用 `ADMIN_VISUAL_BASE` 指向前端地址，在仓库根目录运行：

```sh
ADMIN_VISUAL_BASE=http://127.0.0.1:5173 node output/tools/admin_redesign_20261014/browser-check.cjs final
```

报告结果以实际生成文件为准。
脚本中的浏览器 API 使用模拟响应，只验证界面交互；对真实 `/api/admin/status` 的只读请求用于核对认证边界。
这类验收不证明真实数据更新、版本更新或策略上传成功，也不替代生产部署后的资源与认证检查。

## 当前能力

- 策略首页：搜索、来源/状态筛选、排序、策略结果卡片、单策略/全部策略回测
- 首页回测：轻量区间弹窗、全局运行状态、完成后自动刷新
- 回测详情：关键指标、研究评分、净值、收益分析、持仓与交易、成交明细
- 详情操作：区间切换、单策略重跑、CSV/Excel/报告导出
- 数据接口：策略目录、详情、指标、净值、持仓、交易、复盘和回测状态
- Flask 默认入口加载 Vue 构建产物：
  - 生产构建通过 manifest 注入
  - 缺少构建产物时返回 `503 frontend build not found`
- 前端体积控制：
  - 详情页按路由异步加载
  - 图表面板按组件异步加载
  - ECharts 改为按需注册
  - Vite 构建会拆分 `vendor-vue` 与 `vendor-echarts`
- `api/`、`components/`、`features/`、`utils/` 按职责组织

对比页和管理台由主前端直接使用；日志接口仍作为运行诊断能力由后端提供。

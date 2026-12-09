# 前端架构

Status: active
Last verified: 2026-12-01

本文描述当前 Vue 前端的入口、职责和数据流。运行与构建命令见
[`README.md`](./README.md)，产品行为和权限边界以
[`web/README.md`](../README.md) 为准。

## 入口与调用链

```text
index.html -> src/main.ts -> app/ResearchWorkspaceShell.vue
  -> app/researchRoutes.ts                    URL 到类型化页面状态
  -> features/<业务>/<页面>.vue               页面状态、交互和请求编排
     -> api/<业务>.ts -> api/http.ts -> /api/*  HTTP 与响应类型
     -> 页面内组件 / components/               结果呈现与用户事件
     -> stores/                                跨页面任务和主题状态
```

依赖由 `package.json` 和 lockfile 定义：Vue 3、TypeScript、Vite、ECharts 和
`@lucide/vue`。路由使用浏览器 History API，状态使用 Vue 响应式 API，HTTP 使用原生
`fetch`；当前工程未引入 Vue Router、Pinia/Vuex 或 Axios。

## 目录与职责

```text
src/
  main.ts                  挂载研究工作区并加载全局样式
  app/                     工作区 shell、路由解析和工作区样式
  features/
    overview/              研究首页、目录统计与回测快照
    catalog/               策略卡片和指标表、筛选、选择和回测提交
    detail/                策略详情、持仓交易与图表
    compare/               策略对比
    factors/               因子目录、详情与对比
    codex/                 策略生产、固定条件和研究任务交互
    admin/                 受限管理操作
  api/                     分业务请求函数、HTTP 错误和鉴权头构造
  components/              多页面共用的展示与交互组件
  stores/                  任务跟踪、任务抽屉和主题状态
  types/                   业务响应与前端数据类型
  lib/                     共享库接入
  utils/                   格式化、图表和纯数据转换
  assets/                  静态资源
  test/                    测试环境初始化和夹具
```

页面直接使用实际 feature 组件。只被某一业务消费的组件、composable 和转换留在该
feature 内；多个业务确实共享的语义再放入公共目录。

## 导航与状态

`ResearchWorkspaceShell.vue` 持有当前 `ResearchRoute`，调用 `researchRoutes.ts`
解析研究总览 `/`、策略和因子的目录、档案与对比，以及 `/admin`、`/strategy-production` 和兼容入口 `/codex`。shell 处理同源研究链接、
`pushState` 和 `popstate`；修饰键、新窗口、下载和外部链接保留浏览器行为。
较重的详情、对比、管理和 Codex 页面通过 `defineAsyncComponent` 加载。

页面状态、结果加载和 URL 筛选归对应 feature。`stores/workspaceTasks.ts` 统一跟踪策略回测的任务 ID，
按工作区节奏查询状态并合并同一任务的在途请求。目录页在整个任务结束后刷新，详情页在当前策略结果到达时刷新。
同标签页恢复使用任务摘要与任务 ID，回测响应保存在内存中。`stores/cacheExportStore.ts` 跟踪和恢复缓存导出，
保留进行中的导出与近期历史。`TaskCenterDrawer.vue` 展示工作区任务和导出记录，并在组件内管理抽屉开闭。
`stores/themeStore.ts` 管理主题，主题偏好写入 `localStorage`。

净值图手势由 `components/useNetValueChartSelection.ts` 管理。指针预览和待选端点在确认前独立于已选区间。日期编辑、鼠标拖选和触屏确认共用一次提交，Esc 和右键清空选区。面板负责 ECharts 坐标转换、绘制和焦点同步。

## 请求与权限

`api/http.ts` 统一网络错误、`HttpError` 和 JSON 响应处理。`getJson` 将 HTTP 失败
转为异常；写操作的 `JsonResult` 保留 `ok/status/data`，由业务调用者决定反馈。
GET `/api/*` 请求使用 `cache: 'no-store'`。敏感操作通过对应 API 模块显式附带鉴权。

管理员和 Codex token 分别由 `api/admin-auth.ts`、`api/codex-auth.ts` 管理，存放在
`sessionStorage`；主题偏好的存储不承担鉴权职责。后端负责授权、任务归属、固定回测条件和
金融结果校验，前端按钮及类型声明不能替代这些检查。

## 样式与构建

`main.ts` 加载 `design-tokens.css`、基础样式及策略阅读主题；工作区和 feature 样式位于
对应目录，组件局部样式按现有 scoped 约定组织。共用视觉值优先引用设计 token。

Vite 开发服务器将 `/api` 代理到 Flask；目标由 `VITE_DEV_PROXY_TARGET` 配置。
生产构建生成 manifest，Flask 从同一入口加载 `/__frontend/` 下的资源；分块规则由
`vite.config.ts` 拥有。开发配置和完整命令见前端 README。

## 修改落点与验证

- 页面行为进入对应 feature；路由解析进入 `researchRoutes.ts`，导航生命周期归 shell。
- API 路径、参数和响应进入对应 `api` 模块；共享网络语义进入 `http.ts`。
- 跨页面任务或主题状态进入现有 store；页面临时状态由页面持有。
- 金融规则、策略执行和正式指标由后端拥有，前端消费其结果。

测试使用 Vitest、Vue Test Utils 和 happy-dom，业务测试与源码相邻。
先运行根目录 `python tools/verify_changed.py` 选择验证，再执行改动面的定向检查。
完整单测、两套覆盖率、类型检查和构建命令及门槛见前端 README，不以定向测试替代发布验收。

## 相关文档

- [`README.md`](./README.md)：开发、格式、测试和构建。
- [`web/README.md`](../README.md)：产品能力、API、部署和权限。
- [`docs/architecture/CURRENT_ARCHITECTURE.md`](../../docs/architecture/CURRENT_ARCHITECTURE.md)：后端分层与运行合同。
- [`docs/CHANGE_RECIPES.md`](../../docs/CHANGE_RECIPES.md)：改动面与验证路由。

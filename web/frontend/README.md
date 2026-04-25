# Web Vue 3 Frontend

该目录用于承载 `web/` 子系统的 Vue 3 + TypeScript + Vite 前端工程。

当前定位：

- 作为 `web` 子系统渐进迁移的前端骨架
- 当前已进入 Phase 4，默认入口可优先加载 Vue 构建产物
- 保留旧版页面作为显式回滚路径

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

此时访问 Flask 的 `/`、`/strategy/<name>`、`/compare` 时，会直接注入 Vite 开发入口。

## 当前范围

- 已接入 `/api/library`
- 已接入 `/api/backtest/status`
- 已接入 `/api/backtest/run`
- 已接入详情页相关 API：
  - `/api/library/<name>/detail`
  - `/api/library/<name>/trades`
  - `/api/library/<name>/holdings`
  - `/api/library/<name>/metrics`
- 已提供 Phase 1 列表页迁移版本：
  - 对比选择
  - 回测状态轮询
  - 单策略 / 批量回测
  - 卡片级回测区间提交
  - 对比页继续跳转到现有 Flask 页面
- 已提供 Phase 2 详情页首版：
  - 策略摘要
  - 衍生指标卡片
  - 每日持仓日期切换
  - 当日账户摘要
  - 当日持仓表
  - 当日交易记录
  - 持仓历史表与完整账单只读展示
- 已提供 Phase 3 图表迁移版本：
  - 详情页净值图
  - 基准 / 超额曲线
  - 近 10 日 / 近 60 日 / 全区间
  - 黑底提示卡
  - 矩形框选与取消框选
  - 与每日持仓焦点同步
- 已提供 Vue `/compare` 页面：
  - 多策略概览卡
  - 净值对比图
  - 超额对比图
  - 区间联动
- Flask 默认入口现可优先加载 Vue 构建产物：
  - 生产构建通过 manifest 注入
  - 缺少构建产物时自动回落旧版页面
  - 支持通过 `?legacy=1` 强制打开旧版页面
- 当前已完成一轮前端体积优化：
  - 详情页 / 对比页按路由异步加载
  - 图表面板按组件异步加载
  - ECharts 改为按需注册
  - Vite 构建会拆分 `vendor-vue` 与 `vendor-echarts`
- 已预留 `api/`、`components/`、`features/`、`utils/` 目录

## 后续规划

- 继续补齐历史表搜索 / 筛选 / 导出迁移
- 继续做图表组件拆分与 ECharts 按需加载
- 评估旧版 `static/library.js` 的下线时机

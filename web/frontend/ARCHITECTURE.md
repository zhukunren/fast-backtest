# 前端架构

## 技术栈

- **框架：** Vue 3 (Composition API)
- **构建工具：** Vite
- **路由：** Vue Router
- **状态管理：** Pinia（或 Vuex，见 package.json）
- **HTTP 客户端：** Axios
- **UI 组件：** 自定义组件（检查 package.json 确认是否使用组件库）

---

## 目录结构

```
web/frontend/
├── src/
│   ├── components/        # 可复用 UI 组件
│   │   ├── layout/       # Header, Footer, Sidebar
│   │   ├── features/     # 功能组件（回测运行器、策略查看器）
│   │   └── ui/           # 基础 UI（Button, Card, Table, Chart）
│   ├── views/            # 页面级组件（路由）
│   │   ├── Home.vue
│   │   ├── Strategies.vue
│   │   ├── Backtest.vue
│   │   └── Reports.vue
│   ├── stores/           # Pinia stores（状态管理）
│   │   ├── backtest.js
│   │   ├── strategies.js
│   │   └── reports.js
│   ├── router/           # Vue Router 配置
│   │   └── index.js
│   ├── api/              # API 客户端模块
│   │   ├── backtest.js
│   │   ├── strategies.js
│   │   └── reports.js
│   ├── utils/            # 工具函数
│   │   ├── format.js     # 格式化函数
│   │   └── validators.js # 表单验证
│   ├── assets/           # 静态资源（图片、样式）
│   │   └── styles/
│   ├── App.vue           # 根组件
│   └── main.js           # 应用入口
├── public/               # 静态文件（原样提供）
├── package.json
└── vite.config.js
```

---

## 组件架构

### 组件类型

#### 1. 页面组件 (views/)

- 顶层路由组件
- 协调子组件
- 通过 API 获取数据
- 管理页面级状态

**示例：**

```vue
<script setup>
import { ref, onMounted } from 'vue'
import { useBacktestStore } from '@/stores/backtest'
import BacktestForm from '@/components/features/BacktestForm.vue'
import ResultsPanel from '@/components/features/ResultsPanel.vue'

const backtestStore = useBacktestStore()
const loading = ref(false)

onMounted(() => {
  backtestStore.loadStrategies()
})
</script>

<template>
  <div class="backtest-page">
    <h1>回测运行</h1>
    <BacktestForm @submit="backtestStore.runBacktest" />
    <ResultsPanel v-if="backtestStore.currentResult" :result="backtestStore.currentResult" />
  </div>
</template>
```

#### 2. 布局组件 (components/layout/)

- Header, Footer, Sidebar
- 结构性页面元素
- 导航和全局 UI

#### 3. 功能组件 (components/features/)

- 回测运行器、策略查看器、报告渲染器
- 自包含功能模块
- 业务逻辑封装

#### 4. UI 组件 (components/ui/)

- Button, Card, Table, Chart
- 可复用展示组件
- 无业务逻辑

### 组件指南

- **优先使用 Composition API：** 新组件使用 `<script setup>`
- **Props 向下，事件向上：** 单向数据流
- **作用域样式：** 使用 `<style scoped>` 避免 CSS 泄漏
- **TypeScript：**（如果启用）使用类型化 props 和 emits

---

## 状态管理

### Pinia Stores

位于 `src/stores/`：

- `backtest.js` - 回测执行状态
- `strategies.js` - 策略目录
- `reports.js` - 生成的报告
- `auth.js` - 认证状态（如适用）

**示例 store：**

```javascript
import { defineStore } from 'pinia'
import * as backtestApi from '@/api/backtest'

export const useBacktestStore = defineStore('backtest', {
  state: () => ({
    running: false,
    currentResult: null,
    strategies: [],
  }),

  getters: {
    isRunning: (state) => state.running,
    hasResult: (state) => state.currentResult !== null,
  },

  actions: {
    async loadStrategies() {
      this.strategies = await backtestApi.getStrategies()
    },

    async runBacktest(strategyName, period) {
      this.running = true
      try {
        const result = await backtestApi.runBacktest(strategyName, period)
        this.currentResult = result
      } finally {
        this.running = false
      }
    },
  },
})
```

### 在组件中使用

```vue
<script setup>
import { useBacktestStore } from '@/stores/backtest'

const backtestStore = useBacktestStore()

// 访问状态
console.log(backtestStore.running)

// 调用 actions
backtestStore.runBacktest('my_strategy', '2024-01-01:2024-12-31')
</script>
```

---

## 路由

路由定义在 `src/router/index.js`。

**主要路由：**

- `/` - 首页/仪表板
- `/strategies` - 策略目录
- `/backtest` - 回测运行器
- `/reports/:id` - 报告查看器
- `/admin` - 管理面板（如适用）

**路由配置示例：**

```javascript
import { createRouter, createWebHistory } from 'vue-router'
import Home from '@/views/Home.vue'
import Strategies from '@/views/Strategies.vue'
import Backtest from '@/views/Backtest.vue'

const routes = [
  { path: '/', name: 'Home', component: Home },
  { path: '/strategies', name: 'Strategies', component: Strategies },
  { path: '/backtest', name: 'Backtest', component: Backtest },
  {
    path: '/reports/:id',
    name: 'Report',
    component: () => import('@/views/Report.vue'), // 懒加载
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

export default router
```

---

## API 集成

API 客户端在 `src/api/`：

- `backtest.js` - 回测端点
- `strategies.js` - 策略端点
- `reports.js` - 报告端点

**基础配置：**

```javascript
import axios from 'axios'

const client = axios.create({
  baseURL: '/api', // Vite dev server 代理
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
})

// 请求拦截器（如需要添加 token）
client.interceptors.request.use((config) => {
  const token = localStorage.getItem('auth_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// 响应拦截器（错误处理）
client.interceptors.response.use(
  (response) => response.data,
  (error) => {
    console.error('API Error:', error)
    return Promise.reject(error)
  },
)

export default client
```

**API 模块示例：**

```javascript
import client from './client'

export async function getStrategies() {
  return client.get('/strategies')
}

export async function runBacktest(strategyName, period) {
  return client.post('/backtest/run', {
    strategy: strategyName,
    period: period,
  })
}

export async function getBacktestResult(backtestId) {
  return client.get(`/backtest/results/${backtestId}`)
}
```

---

## 构建与开发

### 开发服务器

```powershell
cd web/frontend
npm install
npm run dev
```

访问 `http://localhost:5173`（Vite 默认端口）

### 开发代理

Vite 自动代理 `/api` 到后端：

**vite.config.js:**

```javascript
export default {
  server: {
    proxy: {
      '/api': {
        target: 'http://localhost:8080', // Flask 后端
        changeOrigin: true,
      },
    },
  },
}
```

### 生产构建

```powershell
npm run build
```

**输出：** `web/frontend/dist/`（由 Flask 在生产环境提供）

---

## 测试

### 单元测试（Vitest）

```powershell
npm test
```

**测试位置：** `src/**/*.spec.js` 或 `tests/unit/`

**示例测试：**

```javascript
import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import MyComponent from '@/components/MyComponent.vue'

describe('MyComponent', () => {
  it('renders properly', () => {
    const wrapper = mount(MyComponent, {
      props: { title: 'Test' },
    })
    expect(wrapper.text()).toContain('Test')
  })
})
```

### E2E 测试（如配置）

```powershell
npm run test:e2e
```

---

## 性能优化

### 代码分割

路由通过 `defineAsyncComponent` 懒加载：

```javascript
{
  path: '/reports/:id',
  component: () => import('@/views/Report.vue')  // 懒加载
}
```

### 图表懒加载

重型图表库按需加载：

```javascript
const ChartComponent = defineAsyncComponent(() => import('@/components/features/Chart.vue'))
```

### API 缓存

遵循 Cache-Control 头：

```javascript
client.interceptors.response.use((response) => {
  // 缓存策略列表等不频繁变化的数据
  if (response.config.url === '/strategies') {
    localStorage.setItem('strategies_cache', JSON.stringify(response.data))
  }
  return response.data
})
```

---

## 样式管理

### 全局样式

位于 `src/assets/styles/`：

- `main.css` - 全局样式
- `variables.css` - CSS 变量
- `reset.css` - 样式重置

### 组件样式

使用 `<style scoped>`：

```vue
<style scoped>
.my-component {
  /* 只影响此组件 */
}
</style>
```

### CSS 变量

定义在 `variables.css`：

```css
:root {
  --color-primary: #3b82f6;
  --color-secondary: #6366f1;
  --spacing-unit: 8px;
  --border-radius: 4px;
}
```

使用：

```css
.button {
  background: var(--color-primary);
  padding: calc(var(--spacing-unit) * 2);
}
```

---

## 安全

见 `web/SECURITY.md` 了解安全模型、token 管理和 CORS 配置。

**关键点：**

- Token 存储在 `localStorage`（仅内部网络模式）
- CORS 配置限制允许的 origins
- 输入验证在前端和后端都进行
- HTTPS 在生产环境强制使用（通过反向代理）

---

## 相关文档

- **Web 后端：** `web/README.md`
- **安全模型：** `web/SECURITY.md`（即将创建）
- **API 参考：** `web/API_REFERENCE.md`（即将创建）
- **部署指南：** `docs/full/public_release.md`

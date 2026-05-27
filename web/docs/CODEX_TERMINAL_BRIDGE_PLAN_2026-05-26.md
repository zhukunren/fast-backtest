# Codex Terminal Bridge Plan (2026-05-26)

## 1. 决策

Web 终端用户需要尽量完整的 Codex CLI 能力，因此本轮不在 Web 侧重写 Codex，也不把策略生成逻辑塞进 Flask。

目标架构固定为：

```text
Vue terminal page
  -> WebSocket / PTY transport
  -> thin Codex terminal bridge
  -> real codex CLI process
  -> isolated workspace
  -> repo-local agent_runtime tools
```

桥接层只负责：

- 会话生命周期：创建、查看、关闭、审计
- PTY 字节流转发：stdin / stdout / resize / exit
- Codex CLI 启动参数：cwd、sandbox、approval、model、profile、prompt
- 工作区分配：优先 git worktree，后续可切到容器/WSL
- 运行记录：session id、argv、workspace、状态、错误码

桥接层不负责：

- 不解析或重写 Codex TUI 输出
- 不自己实现 approval UI
- 不生成策略代码
- 不直接执行回测逻辑
- 不绕过 `integrations.agent_runtime`
- 不自动把策略发布到 `validated` / `builtin`

## 2. 当前实施边界

本轮实施第一片可验证能力：

- 新增后端控制面：
  - `GET /api/codex-terminal/status`
  - `GET /api/codex-terminal/sessions`
  - `POST /api/codex-terminal/launch-plan`
  - `POST /api/codex-terminal/sessions`
- 新增 Vue 页面入口：
  - `/codex`
  - `/terminal`
- 后端只生成真实 Codex CLI 启动契约，不启动假交互进程。
- `POST /api/codex-terminal/sessions` 在 PTY/WebSocket adapter 未启用前返回明确的 `terminal_transport_unavailable`。
- 页面展示当前 bridge / codex / workspace / transport 状态，以及真实 argv 预览。

本轮暂不引入：

- `xterm.js`
- `node-pty` / `pywinpty`
- Flask WebSocket 依赖
- 自动 git worktree 创建
- 多用户权限系统

原因：完整 Codex CLI 体验必须走真实 PTY。没有 PTY 时用普通 subprocess 伪装，会破坏交互、颜色、光标控制和 approval 体验。

## 3. 推荐下一步

### M1: 实时终端传输

优先方案已确定为本地 Node sidecar：

```text
Vue + xterm.js
  -> WebSocket
  -> Node sidecar (node-pty + ws)
  -> codex CLI
```

选择 Node sidecar 的原因：

- Windows 下 `node-pty` 可用 ConPTY，终端行为比普通 subprocess 更接近真实 CLI。
- sidecar 可以保持很薄，只做 PTY 和 WebSocket。
- Flask 继续负责策略库、控制面和业务 API，不承担长连接终端细节。

M1 的最小协议：

```json
{ "type": "start", "launch_plan": {...}, "cols": 120, "rows": 36 }
{ "type": "input", "data": "..." }
{ "type": "resize", "cols": 120, "rows": 36 }
{ "type": "kill" }
```

sidecar 输出：

```json
{ "type": "ready", "sidecar": {...} }
{ "type": "started", "pid": 1234 }
{ "type": "output", "data": "\u001b[..." }
{ "type": "exit", "exitCode": 0, "signal": null }
{ "type": "error", "message": "..." }
```

M1 边界：

- sidecar 不解析 Codex 输出。
- sidecar 不做策略业务逻辑。
- sidecar 只接受由 Flask 控制面生成的 launch plan 形状。
- 前端只把 PTY 字节流交给 xterm.js 渲染。
- Flask 通过 sidecar `/health` 判断 transport 是否可用。

备选方案：

- Python sidecar + `pywinpty`
- Linux/WSL/container 内用 Python `pty` + WebSocket

### M2: 工作区隔离

按优先级：

1. `git worktree`：每个用户/session 一个工作区
2. 容器/WSL：隔离依赖、密钥和网络
3. 只读 repo + writable overlay：给公开试用用户使用

### M3: 治理链

策略生产仍走：

```text
generated -> validation/backtest/result_pack -> reviewed -> strategy_library
```

`validated` / `builtin` 晋级继续由 `integrations.agent_runtime.promote` 和人工审批控制。

## 4. 安全默认值

- 默认 sandbox：`workspace-write`
- 默认 approval：`on-request`
- 默认不允许 `danger-full-access`
- 默认不允许 `approval=never`
- 默认不把宿主机完整环境透传给 Codex
- 默认 workspace mode：`worktree`
- 默认 sidecar 绑定 `127.0.0.1`
- 默认 WebSocket start 必须携带 Flask 签发的 HMAC terminal token

如后续要允许更高权限，必须通过显式环境变量或管理员配置打开，并在 UI 上显示当前运行策略。

## 5. 本轮验收

- 文档和索引已更新。
- 控制面 API 可返回稳定 JSON。
- 页面可打开并显示 bridge 状态。
- 尝试启动交互 session 时不会启动假进程，而是返回明确阻断原因。
- 单测覆盖 status、launch-plan、transport unavailable 三类行为。

## 6. 实施记录

### 2026-05-26 第一片

已完成：

- 新增 `web/codex_bridge.py`
  - 提供 Codex bridge status
  - 生成真实 Codex CLI argv
  - 默认阻断 `danger-full-access`
  - 默认阻断 `approval=never`
  - PTY/WebSocket adapter 未启用时拒绝启动 session
- 新增 Flask API
  - `GET /api/codex-terminal/status`
  - `GET /api/codex-terminal/sessions`
  - `POST /api/codex-terminal/launch-plan`
  - `POST /api/codex-terminal/sessions`
- 新增 Vue 入口
  - `/codex`
  - `/terminal`
- 新增前端状态页
  - 展示 Codex CLI、transport、policy、workspace、session 状态
  - 支持预览真实 launch argv
  - 启动按钮在当前阶段会收到明确的 transport unavailable 响应
- 新增单测
  - `web/tests/test_codex_terminal_bridge.py`

偏差说明：

- 没有引入 `xterm.js`、WebSocket 或 PTY adapter。
- 没有用普通 subprocess 模拟交互终端。
- 没有自动创建 worktree。

验证结果：

```powershell
python -m pytest web/tests/test_codex_terminal_bridge.py -q
```

结果：`5 passed`

```powershell
npm run build
```

结果：Vue typecheck 与 Vite build 成功；保留既有 `vendor-echarts` chunk 体积警告。

```powershell
python -c "import web.server as s; c=s.app.test_client(); print(c.get('/api/codex-terminal/status').status_code); print(c.post('/api/codex-terminal/sessions', json={'prompt':'hello'}).status_code); print(c.get('/codex').status_code)"
```

结果：

```text
200
501
200
```

解释：

- status API 正常
- session 创建在未接 PTY/WebSocket 时按设计返回 `501 terminal_transport_unavailable`
- `/codex` 页面入口正常

### 2026-05-26 M1 实时 PTY 计划

已完成：

- `web/frontend/scripts/codex-terminal-sidecar.mjs`
  - `node-pty` 启动真实 Codex CLI
  - `ws` 转发输入、输出、resize 和 exit
  - `GET /health` 给 Flask 探测
- `web/frontend/package.json`
  - 增加 `codex:sidecar` 启动脚本
  - 增加 `@xterm/xterm`、`@xterm/addon-fit`、`ws`、`node-pty`
- `web/codex_bridge.py`
  - 通过 sidecar health 自动识别 transport 可用性
  - transport 可用后 `POST /api/codex-terminal/sessions` 只创建逻辑 session，不直接 spawn
- `CodexTerminalPage.vue`
  - 接入 xterm.js
  - 连接 sidecar WebSocket
  - 发送 Flask 返回的 launch plan

M1 启动方式：

```powershell
cd web/frontend
npm run codex:sidecar
```

当前默认 sidecar：

```text
http://127.0.0.1:8765/health
ws://127.0.0.1:8765/terminal
```

验证结果：

```powershell
npm run build
```

结果：成功。

```powershell
python -m pytest web/tests/test_codex_terminal_bridge.py -q
```

结果：`6 passed`。

```powershell
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8765/health
```

结果：`200`，payload 显示 `transport=node-pty`。

```powershell
python -c "import web.server as s; c=s.app.test_client(); p=c.get('/api/codex-terminal/status').get_json(); print(p['transport'])"
```

结果：Flask status 已识别 `kind=sidecar` 且 `available=True`。

```powershell
node -e "...connect ws://127.0.0.1:8765/terminal and run node --version..."
```

结果：收到 PTY output 与 exit 事件。

注意：

- M1 已具备真实 PTY/WebSocket transport。
- 公开试用前还必须补 workspace 隔离、认证/授权、审计日志持久化和 sidecar token。
- 当前 sidecar 仅应绑定 `127.0.0.1`，不能直接公网暴露。

### 2026-05-26 第一阶段产品化内测版 P1

目标：补齐公开试用前最基础的会话边界，但继续保持桥接层薄。

已完成：

- Flask 控制面增加 SQLite session store
  - 默认路径：`web/data/codex_terminal/sessions.sqlite3`
  - 记录 session、workspace、status、launch plan 与事件
- 增加开发期用户占位
  - `X-Web-User` header
  - 未传时使用 `local`
- 增加 terminal token
  - Flask 签发 HMAC token
  - token 绑定 `session_id / user_id / exp / argv_hash`
  - sidecar 验证 token、过期时间、session id 和 launch plan hash
- 增加 workspace manager
  - 默认 `WEB_CODEX_WORKSPACE_MODE=worktree`
  - 测试可用 `directory`
  - `repo` 模式仅保留给本地调试
- 增加 session 状态回写 API
  - `POST /api/codex-terminal/sessions/<session_id>/running`
  - `POST /api/codex-terminal/sessions/<session_id>/exit`
  - `POST /api/codex-terminal/sessions/<session_id>/kill`
- 前端在 `started / exit / kill` 时回写状态

仍未完成，公开试用前必须补：

- sidecar token 不能只依赖本机 secret file，生产部署需 secret provisioning
- WebSocket URL 不能裸暴露，需反代鉴权或同源 gateway
- worktree 清理 / 归档
- reconnect 到已存在 PTY
- transcript / audit 持久化与脱敏
- 真正登录、用户权限和配额

### 2026-05-26 第一阶段产品化内测版 P2

目标：补最小 reconnect 与 transcript/audit。

已完成：

- Flask
  - 对已有 session 签发 attach token
  - 提供 transcript tail API
- sidecar
  - 以 `session_id` 持有 PTY session registry
  - 支持 `start` 创建 PTY
  - 支持 `attach` 重新订阅已有 PTY 输出
  - 输出、input、resize、exit 事件写入 JSONL transcript
- Vue
  - 会话列表增加“接回”
  - 页面刷新后可 attach 到 sidecar 仍存活的 session
  - 提供 transcript tail 查看入口

边界：

- 本轮不做跨 sidecar 进程恢复。
- sidecar 重启后 PTY 进程会丢失，Flask session 仍可查，但 attach 会失败。
- transcript 先做本地 JSONL，不进数据库 blob。

验证结果：

```powershell
python -m pytest web/tests/test_codex_terminal_bridge.py -q
```

结果：`8 passed`。

```powershell
npm run build
```

结果：成功，保留既有 chunk size warning。

Live smoke：

- 篡改 Flask 签发后的 launch plan，sidecar 返回 `terminal_launch_plan_mismatch`
- 使用未篡改 launch plan 启动真实 Codex PTY 并立即 kill
- transcript API 可读到 `started` 和 `kill` 事件

### 2026-05-26 第一阶段产品化内测版 P3

目标：补 worktree cleanup 与 session retention。

已完成：

- sidecar
  - `/sessions` 返回当前内存中仍存活的 PTY session
- Flask
  - reconcile：对比 SQLite session 与 sidecar active sessions，把 sidecar 已丢失的 `running/pending` session 标记为 `detached`
  - cleanup dry-run：扫描可清理 session/workspace/transcript
  - cleanup apply：显式 `apply=true` 才删除 workspace 和 transcript，并把 session 标记为 `cleaned`
- Vue
  - 增加清理预览入口

安全边界：

- 默认只 dry-run。
- 只清理当前用户 session。
- 只允许删除 `WEB_CODEX_WORKSPACE_ROOT/<user>/<session_id>` 下的工作区。
- 不自动删除 `validated`、`builtin` 或策略库目录。

验证结果：

```powershell
python -m pytest web/tests/test_codex_terminal_bridge.py -q
```

结果：`10 passed`。

```powershell
npm run build
```

结果：成功，保留既有 chunk size warning。

Live smoke：

- `GET http://127.0.0.1:8765/sessions` 返回 `200`
- `POST /api/codex-terminal/reconcile` 返回 `200`
- `POST /api/codex-terminal/cleanup` 默认 dry-run，返回 `apply=false`

### 2026-05-26 Codex 工作台策略库结果面板

目标：暂停后端产品化扩展，先完善 `/codex` 前端工作台。

已完成：

- 在 Codex 终端页接入策略库只读数据
  - `GET /api/library`
  - `GET /api/library/<name>/net_value`
- 在终端右侧显示：
  - 策略选择
  - 累计收益、最大回撤、胜率、交易数
  - 净值走势图
  - 打开完整详情页入口
- 不新增后端接口。
- 不允许从 Codex workspace 直接发布策略库。

边界：

- 本轮只展示已有 `web/strategy_library` 中的策略结果。
- “候选策略导入策略库”后续单独做受控 API。

验证结果：

```powershell
npm run build
```

结果：成功，保留既有 chunk size warning。

```powershell
python -m pytest web/tests/test_codex_terminal_bridge.py -q
```

结果：`10 passed`。

Live smoke：

- `GET /codex` 返回 `200`
- `GET /api/library` 返回 `200`

### 2026-05-26 Codex 工作台非技术用户重设计

目标：把 `/codex` 从开发者终端控制台改成非技术用户可理解的“AI 策略助手工作台”。

计划：

- 取消初始提示输入框。
- 取消模型、Inline TUI、cwd、workspace root 等技术配置项。
- 启动 Codex 时使用默认配置：
  - 默认 prompt 留空，让 Codex CLI 进入正常交互
  - `no_alt_screen=true`
  - model/profile 由 Codex 本地配置决定
- 页面信息结构调整为：
  - 顶部：助手状态与主操作
  - 主区：AI 助手会话
  - 结果区：策略库结果与净值走势
  - 辅助区：最近会话、日志、清理预览
- 保留真实终端能力，但对非技术用户使用“AI 助手会话”命名。

边界：

- 不改变 sidecar/Flask 协议。
- 不移除高级能力，只从默认 UI 中隐藏技术项。
- 后续可另做管理员/开发者模式。

实施结果：

- `/codex` 顶部改为“策略助手工作台”。
- 主按钮改为“开始策略助手”。
- 删除默认 UI 中的：
  - 初始提示输入框
  - 模型输入框
  - Inline TUI 开关
  - cwd / workspace root 技术信息
  - 启动 argv 预览按钮
- 启动请求固定使用默认配置：
  - `prompt=""`
  - `no_alt_screen=true`
  - 模型和 profile 由本地 Codex 配置决定
- 侧栏改成非技术说明：
  - 当前流程
  - 发布边界
  - 工作区隔离

验证结果：

```powershell
npm run build
```

结果：成功，保留既有 chunk size warning。

```powershell
python -m pytest web/tests/test_codex_terminal_bridge.py -q
```

结果：`10 passed`。

Live smoke：

- `GET /codex` 返回 `200`

### 2026-05-26 策略库内嵌 Codex 开发者终端

目标：保留 Codex CLI 的完整开发者能力，同时让 Web 用户可以围绕策略库完成自由创建策略、自由回测、显式入库和策略分析。

产品边界：

- Codex 仍是真实 CLI，不降级成表单式策略生成器。
- Web 只提供策略上下文、回测快捷入口、分析结果面板和显式入库动作。
- Codex 会话继续运行在独立 workspace 中，用户可以自由编辑、运行命令、创建新策略目录。
- 正式策略库写入必须是用户显式动作，不由 Codex 会话自动发布。

新增入口：

```text
/strategy/<name>/codex
```

新增 API：

```text
POST /api/library/<name>/codex-session
POST /api/codex-terminal/sessions/<session_id>/library-import
```

会话创建后，后端在 session workspace 根目录写入：

```text
.codex_context.md
```

该文件只提供上下文，不作为强制 prompt 注入，内容包括：

- 当前策略源码与配置路径
- 策略库目录结构
- Web 回测、分析、报告 API
- 推荐命令与验证边界
- 入库说明：只复制 `config.ini` 与 `strategy.py`，缓存通过回测重新生成

入库 API 首版边界：

- 只允许导入当前用户 Codex session workspace 内的相对路径。
- 只接受安全策略名。
- 只复制 `config.ini`、`strategy.py` 和可选说明文件。
- 默认不覆盖同名策略；覆盖必须由前端显式传入。
- 导入后清理目标策略缓存，要求重新回测生成正式结果。

仍不做：

- 不替 Codex 执行策略生成。
- 不解析 Codex 输出。
- 不把 PTY sidecar 扩成策略业务服务。
- 不自动合并 git worktree 或绕过策略库治理。

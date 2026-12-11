# Web 安全模型

[Web 使用与维护](README.md)是部署参数、令牌接入和日常维护的入口。开发服务绑定 loopback，生产服务由 Waitress 运行在可信 TLS 反向代理之后。

## 认证和公开数据

- `WEB_ACCESS_TOKEN` 授权普通回测、共享任务查询和取消及操作日志。管理员使用 `WEB_ADMIN_TOKEN` 执行维护、Codex 操作员及带命令能力的策略分析。
- Codex 个人令牌通过 `WEB_CODEX_USERS_FILE` 验证，任务与策略产物使用个人身份校验所有权。只在本机无令牌的开发模式使用隐式操作者。
- 敏感接口校验浏览器来源并设置 `Cache-Control: no-store`。生产 CORS 使用明确的 HTTPS 来源，loopback 可用于本机工具。
- 策略库公开详情只提供展示所需的字段、指标和评估身份。服务配置、主机路径和原始运行错误属于内部产物。运行错误细节通过授权日志查看。

## 执行与任务所有权

- 已登记来源按路径和 SHA-256 核对。上传后的合规候选经容器隔离执行，部署清单由部署方维护。
- Web 任务用 SQLite 租约协调启动、取消、心跳和完成。待清理沙箱的任务记录参与准入互斥，回收时核对原任务所有权。
- SDK 与回测子进程显式传递运行所需环境。策略分析会话绑定浏览器 Cookie，生产 Cookie 使用 Secure 并限制同站发送。

## 对应实现

请求鉴权、来源检查和响应头见 [web/http/security.py](http/security.py)，Codex 身份见 [identity.py](domains/codex/requests/identity.py)，可信策略来源见 [execution_trust.py](strategies/execution_trust.py)。

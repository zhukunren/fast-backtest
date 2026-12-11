# Web 安全模型

## 部署模式

### 本地模式（默认）

**场景：** 单用户本地开发

**安全特性：**
- 仅绑定到 `localhost:8080`
- 无需认证
- CORS 禁用
- 适用于：开发、个人回测

**配置：**
```ini
[web]
host = localhost
port = 8080
enable_auth = false
enable_cors = false
```

**启动：**
```powershell
python -m web
# 访问 http://localhost:8080
```

---

### 内部网络模式

**场景：** 团队部署在受信任的内部网络

**安全特性：**
- 绑定到内部 IP（如 `192.168.1.100`）
- 基于 token 的认证
- CORS 配置为内部域名
- 推荐 HTTPS

**配置：**
```ini
[web]
host = 0.0.0.0
port = 8080
enable_auth = true
auth_token_secret = <generated-secret>
enable_cors = true
allowed_origins = http://internal-dashboard.company.local
```

**生成认证密钥：**
```powershell
python tools/generate_auth_token.py
```

---

### 公共部署模式（不推荐）

**场景：** 公网暴露

**⚠️ 警告：** 本回测系统设计用于内部使用。公共部署需要额外加固，本文档未涵盖。

**最低要求：**
- HTTPS 强制（通过 nginx 等反向代理）
- 强认证（OAuth2 或类似）
- 速率限制
- 输入清洗
- 安全头（CSP、HSTS 等）

---

## 认证

### Token 认证（内部模式）

#### 生成 Token

```powershell
python tools/generate_auth_token.py
```

**输出：**
```
Generated token: eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...
Token saved to config/auth_tokens.json
```

#### 客户端使用

**JavaScript (Axios):**
```javascript
axios.get('/api/backtest', {
  headers: { 
    'Authorization': 'Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...' 
  }
})
```

**PowerShell:**
```powershell
$headers = @{
    'Authorization' = 'Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...'
}
Invoke-RestMethod -Uri 'http://localhost:8080/api/backtest' -Headers $headers
```

#### Token 存储

- **位置：** `config/auth_tokens.json`
- **格式：** bcrypt 哈希
- **过期：** 每个 token 可配置

**auth_tokens.json 结构：**
```json
{
  "tokens": [
    {
      "id": "token-001",
      "hash": "$2b$12$...",
      "created_at": "2024-01-01T00:00:00Z",
      "expires_at": "2025-01-01T00:00:00Z",
      "description": "Admin token"
    }
  ]
}
```

#### Token 轮换

```powershell
python tools/rotate_auth_tokens.py
```

---

## CORS 配置

### 开发模式（本地）

```python
# src/app/run_web.py
CORS(app, origins=['http://localhost:5173'])  # Vite dev server
```

### 生产模式（内部网络）

```python
CORS(app, origins=['http://internal-dashboard.company.local'])
```

### 配置文件

```ini
[web]
enable_cors = true
allowed_origins = http://localhost:5173,http://internal-dashboard.company.local
```

**注意：** 不要使用 `*` 允许所有 origins，明确列出可信域名。

---

## 安全头

生产模式应用以下安全头：

```python
@app.after_request
def security_headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['X-XSS-Protection'] = '1; mode=block'
    response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
    return response
```

**头部说明：**
- `X-Content-Type-Options: nosniff` - 防止 MIME 类型嗅探
- `X-Frame-Options: DENY` - 防止点击劫持
- `X-XSS-Protection` - 启用浏览器 XSS 保护
- `Strict-Transport-Security` - 强制 HTTPS（仅在 HTTPS 下启用）

---

## 输入验证

所有 API 端点验证：
- 策略名称（字母数字 + 下划线）
- 日期范围（ISO 格式，合理边界）
- 参数值（类型检查、范围限制）

**示例验证：**
```python
from werkzeug.exceptions import BadRequest
import re

def validate_strategy_name(name):
    if not re.match(r'^[a-zA-Z0-9_]+$', name):
        raise BadRequest('Invalid strategy name')
    if len(name) > 100:
        raise BadRequest('Strategy name too long')

def validate_date_range(start, end):
    try:
        start_date = datetime.strptime(start, '%Y-%m-%d')
        end_date = datetime.strptime(end, '%Y-%m-%d')
    except ValueError:
        raise BadRequest('Invalid date format, use YYYY-MM-DD')
    
    if end_date < start_date:
        raise BadRequest('End date must be after start date')
    
    if (end_date - start_date).days > 3650:  # 10 年
        raise BadRequest('Date range too large (max 10 years)')
```

---

## 速率限制

**推荐用于内部网络模式：**

```python
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

limiter = Limiter(
    app,
    key_func=get_remote_address,
    default_limits=["100 per hour"]
)

@app.route('/api/backtest/run')
@limiter.limit('10 per minute')
def run_backtest():
    ...
```

**配置：**
- 默认：100 次/小时（所有端点）
- 回测运行：10 次/分钟（计算密集）
- 策略列表：无限制（只读）

---

## 文件上传安全

**策略上传（如启用）：**

### 白名单扩展名

```python
ALLOWED_EXTENSIONS = {'.py'}

def allowed_file(filename):
    return Path(filename).suffix in ALLOWED_EXTENSIONS
```

### 扫描危险导入

```python
DANGEROUS_IMPORTS = ['subprocess', 'os.system', 'eval', 'exec', '__import__']

def scan_strategy_code(code):
    for dangerous in DANGEROUS_IMPORTS:
        if dangerous in code:
            raise SecurityError(f'Dangerous import detected: {dangerous}')
```

### Sandbox 执行

**当前状态：** 未实现 - 使用时需谨慎

**推荐：** 在生产环境禁用策略上传，使用基于 git 的部署。

```ini
[web]
enable_strategy_upload = false
```

---

## 密钥管理

### 不要提交

以下文件永远不要提交到 git：
- `config/auth_tokens.json`
- `.env` 文件包含密钥
- 数据库凭证

**检查 .gitignore：**
```gitignore
config/auth_tokens.json
.env
*.key
*.pem
```

### 使用环境变量

```powershell
# 生成强密钥
$env:AUTH_TOKEN_SECRET = (python -c "import secrets; print(secrets.token_urlsafe(32))")

# 或在 .env 文件中（不提交）
# AUTH_TOKEN_SECRET=<generated-secret>
```

**在代码中使用：**
```python
import os

AUTH_TOKEN_SECRET = os.environ.get('AUTH_TOKEN_SECRET')
if not AUTH_TOKEN_SECRET:
    raise ValueError('AUTH_TOKEN_SECRET not set')
```

---

## 部署检查清单

### 内部网络部署

- [ ] 启用认证（`enable_auth = true`）
- [ ] 配置 CORS 仅限内部域名
- [ ] 使用 HTTPS（反向代理）
- [ ] 设置强 `AUTH_TOKEN_SECRET`
- [ ] 应用安全头
- [ ] 启用速率限制
- [ ] 审计 `allowed_origins`
- [ ] 禁用调试模式（`debug = false`）
- [ ] 禁用策略上传（或实施 sandbox）

### 本地开发

- [ ] 仅绑定到 localhost
- [ ] 认证可选
- [ ] CORS 允许 Vite dev server（`http://localhost:5173`）

---

## HTTPS 配置（反向代理）

**推荐使用 nginx 作为反向代理：**

### nginx 配置示例

```nginx
server {
    listen 443 ssl http2;
    server_name internal-backtest.company.local;

    ssl_certificate /etc/ssl/certs/backtest.crt;
    ssl_certificate_key /etc/ssl/private/backtest.key;

    # 强安全头
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;

    location / {
        proxy_pass http://localhost:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}

# HTTP → HTTPS 重定向
server {
    listen 80;
    server_name internal-backtest.company.local;
    return 301 https://$server_name$request_uri;
}
```

---

## 威胁模型

### 范围内

- **可信管理员威胁：** Web 管理员可以修改策略、查看所有结果
- **内部网络攻击：** 同网络用户尝试未授权访问
- **误配置：** CORS、认证、HTTPS 配置错误

### 范围外

- **外部互联网攻击：** 系统不应公网暴露
- **持久化攻击者：** 已获得系统访问权限的攻击者
- **物理访问：** 物理接触服务器

见 `docs/PRODUCT_BOUNDARY.md` 了解完整威胁模型和防回潮规则。

---

## 漏洞报告

见根目录 `SECURITY.md` 了解漏洞报告流程。

**快速联系：**
- 邮件：[安全团队邮箱]
- 不要在公开 issue 中报告安全漏洞

---

## 审计日志

**推荐启用审计日志（内部网络模式）：**

```python
import logging

audit_logger = logging.getLogger('audit')
audit_logger.setLevel(logging.INFO)

@app.route('/api/backtest/run', methods=['POST'])
@require_auth
def run_backtest():
    user = get_current_user()
    strategy = request.json['strategy']
    
    audit_logger.info(f'User {user} started backtest for strategy {strategy}')
    
    # ... 执行回测
```

**日志位置：** `web/logs/audit.log`

---

## 定期维护

- **每季度轮换 tokens**
- **每月审查访问日志**
- **每半年审计安全配置**
- **保持依赖更新**（`pip list --outdated`）

---

## 相关文档

- **根安全策略：** `SECURITY.md`
- **产品边界：** `docs/PRODUCT_BOUNDARY.md`
- **Web 架构：** `web/README.md`
- **前端架构：** `web/frontend/ARCHITECTURE.md`
- **部署指南：** `docs/full/public_release.md`

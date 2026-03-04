"""Web template constants for AI web server."""

from __future__ import annotations


LOGIN_TEMPLATE = """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>登录 - AI Strategy Agent</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }

        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
        }

        .login-container {
            background: white;
            border-radius: 10px;
            box-shadow: 0 10px 40px rgba(0, 0, 0, 0.2);
            width: 100%;
            max-width: 400px;
            padding: 40px;
        }

        .login-header {
            text-align: center;
            margin-bottom: 30px;
        }

        .login-title {
            font-size: 28px;
            color: #333;
            margin-bottom: 10px;
        }

        .login-subtitle {
            font-size: 14px;
            color: #999;
        }

        .form-group {
            margin-bottom: 20px;
        }

        label {
            display: block;
            margin-bottom: 8px;
            color: #555;
            font-weight: 600;
            font-size: 14px;
        }

        input[type="text"],
        input[type="password"] {
            width: 100%;
            padding: 12px;
            border: 1px solid #ddd;
            border-radius: 5px;
            font-size: 14px;
            font-family: inherit;
            transition: border-color 0.3s;
        }

        input[type="text"]:focus,
        input[type="password"]:focus {
            outline: none;
            border-color: #667eea;
            box-shadow: 0 0 0 3px rgba(102, 126, 234, 0.1);
        }

        .button-group {
            margin-top: 30px;
        }

        button {
            width: 100%;
            padding: 12px;
            border: none;
            border-radius: 5px;
            font-size: 14px;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.3s;
        }

        .btn-primary {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
        }

        .btn-primary:hover:not(:disabled) {
            transform: translateY(-2px);
            box-shadow: 0 5px 20px rgba(102, 126, 234, 0.4);
        }

        .error {
            color: #cc0000;
            background: #fff0f0;
            padding: 12px;
            border-radius: 5px;
            margin-bottom: 20px;
            border: 1px solid #cc0000;
        }

        .demo-accounts {
            margin-top: 25px;
            padding: 15px;
            background: #f0f8ff;
            border-radius: 5px;
            border: 1px solid #4da6ff;
            font-size: 13px;
            color: #003d66;
        }

        .demo-accounts strong {
            display: block;
            margin-bottom: 8px;
        }

        .demo-account-item {
            margin: 5px 0;
            line-height: 1.6;
        }

        .account-role {
            display: inline-block;
            padding: 2px 8px;
            border-radius: 3px;
            font-size: 11px;
            font-weight: 600;
            margin-left: 5px;
        }

        .account-role.user {
            background: #667eea;
            color: white;
        }

        .account-role.vip {
            background: #ffd700;
            color: #333;
        }

        .account-role.admin {
            background: #ff6b6b;
            color: white;
        }
    </style>
</head>
<body>
    <div class="login-container">
        <div class="login-header">
            <h1 class="login-title">AI Strategy Agent</h1>
            <p class="login-subtitle">智能策略生成系统</p>
        </div>

        <form method="POST">
            {% if error %}
            <div class="error">{{ error }}</div>
            {% endif %}

            <div class="form-group">
                <label for="user_id">用户名</label>
                <input type="text" id="user_id" name="user_id" required autofocus>
            </div>

            <div class="form-group">
                <label for="password">密码</label>
                <input type="password" id="password" name="password" required>
            </div>

            <div class="button-group">
                <button type="submit" class="btn-primary">登录</button>
            </div>
        </form>

        <div class="demo-accounts">
            <strong>演示账户:</strong>
            <div class="demo-account-item">
                demo_user / demo123
                <span class="account-role user">用户</span>
            </div>
            <div class="demo-account-item">
                demo_vip / vip123
                <span class="account-role vip">VIP</span>
            </div>
            <div class="demo-account-item">
                admin / admin123
                <span class="account-role admin">管理员</span>
            </div>
        </div>
    </div>
</body>
</html>
"""

# 仪表板页面模板
DASHBOARD_TEMPLATE = """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>仪表板 - AI Strategy Agent</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }

        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            background: #f5f7fa;
        }

        .navbar {
            background: white;
            box-shadow: 0 2px 10px rgba(0, 0, 0, 0.1);
            padding: 0 40px;
            height: 70px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }

        .navbar-brand {
            font-size: 20px;
            font-weight: 600;
            color: #333;
        }

        .navbar-menu {
            display: flex;
            gap: 20px;
            align-items: center;
        }

        .user-info {
            display: flex;
            gap: 15px;
            align-items: center;
        }

        .badge {
            display: inline-block;
            padding: 5px 12px;
            border-radius: 20px;
            font-size: 12px;
            font-weight: 600;
        }

        .badge-user {
            background: #667eea;
            color: white;
        }

        .badge-vip {
            background: #ffd700;
            color: #333;
        }

        .badge-admin {
            background: #ff6b6b;
            color: white;
        }

        .logout-btn {
            padding: 8px 16px;
            background: #f0f0f0;
            border: none;
            border-radius: 5px;
            cursor: pointer;
            font-size: 14px;
            transition: background 0.3s;
        }

        .logout-btn:hover {
            background: #e0e0e0;
        }

        .container {
            max-width: 1200px;
            margin: 40px auto;
            padding: 0 20px;
        }

        .dashboard-title {
            font-size: 28px;
            color: #333;
            margin-bottom: 30px;
        }

        .info-box {
            background: #e7f3ff;
            border-left: 4px solid #4da6ff;
            padding: 15px;
            border-radius: 5px;
            margin-bottom: 30px;
            font-size: 14px;
            color: #003d66;
        }

        .features-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }

        .feature-card {
            background: white;
            border-radius: 10px;
            padding: 25px;
            box-shadow: 0 5px 20px rgba(0, 0, 0, 0.1);
            transition: all 0.3s;
            position: relative;
        }

        .feature-card:hover:not(.feature-locked) {
            transform: translateY(-5px);
            box-shadow: 0 10px 30px rgba(0, 0, 0, 0.15);
        }

        .feature-card.feature-locked {
            opacity: 0.6;
            cursor: not-allowed;
        }

        .feature-locked-badge {
            position: absolute;
            top: 15px;
            right: 15px;
            background: #ff6b6b;
            color: white;
            padding: 4px 12px;
            border-radius: 20px;
            font-size: 12px;
            font-weight: 600;
        }

        .feature-title {
            font-size: 18px;
            font-weight: 600;
            color: #333;
            margin-bottom: 10px;
        }

        .feature-desc {
            font-size: 14px;
            color: #666;
            margin-bottom: 15px;
        }

        .feature-remaining {
            font-size: 13px;
            color: #999;
            margin-bottom: 15px;
            padding: 10px;
            background: #f8f9fa;
            border-radius: 5px;
        }

        .feature-remaining strong {
            color: #667eea;
        }

        .feature-button {
            display: inline-block;
            width: 100%;
            padding: 12px;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            border: none;
            border-radius: 5px;
            cursor: pointer;
            font-weight: 600;
            transition: all 0.3s;
            text-decoration: none;
            text-align: center;
        }

        .feature-button:hover:not(:disabled) {
            transform: translateY(-2px);
            box-shadow: 0 5px 20px rgba(102, 126, 234, 0.4);
        }

        .feature-button:disabled {
            opacity: 0.6;
            cursor: not-allowed;
        }

        .stats-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
            gap: 20px;
        }

        .stat-card {
            background: white;
            border-radius: 10px;
            padding: 20px;
            box-shadow: 0 5px 20px rgba(0, 0, 0, 0.1);
        }

        .stat-label {
            font-size: 12px;
            color: #999;
            text-transform: uppercase;
            margin-bottom: 8px;
        }

        .stat-value {
            font-size: 24px;
            font-weight: 600;
            color: #667eea;
        }
    </style>
</head>
<body>
    <div class="navbar">
        <div class="navbar-brand">AI Strategy Agent</div>
        <div class="navbar-menu">
            <div class="user-info">
                <span>{{ username }}</span>
                {% if role == 'vip' %}
                <span class="badge badge-vip">VIP</span>
                {% elif role == 'admin' %}
                <span class="badge badge-admin">管理员</span>
                {% else %}
                <span class="badge badge-user">用户</span>
                {% endif %}
                <form method="POST" action="/logout" style="display: inline;">
                    <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
                    <button type="submit" class="logout-btn">退出登录</button>
                </form>
            </div>
        </div>
    </div>

    <div class="container">
        <h1 class="dashboard-title">功能中心</h1>

        <div class="info-box">
            欢迎使用AI策略生成系统。根据您的账户等级，可以使用不同的功能。
        </div>

        <div class="features-grid">
            <!-- 基础生成 -->
            <div class="feature-card">
                <div class="feature-title">AI策略生成</div>
                <div class="feature-desc">一键生成策略并自动回测</div>
                <div class="feature-remaining">
                    剩余次数: <strong>{{ remaining_basic }}/5</strong>
                </div>
                <a href="/generate" class="feature-button">开始生成</a>
            </div>

            <!-- VIP优化 -->
            <div class="feature-card {% if role not in ['vip', 'admin'] %}feature-locked{% endif %}">
                {% if role not in ['vip', 'admin'] %}
                <div class="feature-locked-badge">需要升级</div>
                {% endif %}
                <div class="feature-title">VIP策略优化</div>
                <div class="feature-desc">设定目标，自动迭代优化策略</div>
                {% if role in ['vip', 'admin'] %}
                <div class="feature-remaining">
                    剩余次数: <strong>{{ remaining_optimize }}/10</strong>
                </div>
                <a href="/optimize" class="feature-button">开始优化</a>
                {% else %}
                <div class="feature-remaining" style="background: #fff0f0; color: #cc0000;">
                    此功能仅限VIP用户使用
                </div>
                <button class="feature-button" disabled>升级VIP</button>
                {% endif %}
            </div>

            <!-- 约束优化 -->
            <div class="feature-card {% if role not in ['vip', 'admin'] %}feature-locked{% endif %}">
                {% if role not in ['vip', 'admin'] %}
                <div class="feature-locked-badge">需要升级</div>
                {% endif %}
                <div class="feature-title">约束优化</div>
                <div class="feature-desc">根据收益、回撤等目标自动优化</div>
                {% if role in ['vip', 'admin'] %}
                <div class="feature-remaining">
                    剩余次数: <strong>{{ remaining_constraint }}/20</strong>
                </div>
                <a href="/optimize?mode=constraint" class="feature-button">优化策略</a>
                {% else %}
                <div class="feature-remaining" style="background: #fff0f0; color: #cc0000;">
                    此功能仅限VIP用户使用
                </div>
                <button class="feature-button" disabled>升级VIP</button>
                {% endif %}
            </div>
        </div>

        {% if role in ['vip', 'admin'] %}
        <h2 style="font-size: 20px; color: #333; margin-top: 40px; margin-bottom: 20px;">VIP特性概览</h2>
        <div class="stats-grid">
            <div class="stat-card">
                <div class="stat-label">迭代优化</div>
                <div class="stat-value">10/天</div>
            </div>
            <div class="stat-card">
                <div class="stat-label">约束优化</div>
                <div class="stat-value">20/天</div>
            </div>
            <div class="stat-card">
                <div class="stat-label">高级指标</div>
                <div class="stat-value">13+个</div>
            </div>
        </div>
        {% endif %}
    </div>
</body>
</html>
"""

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>AI Strategy Agent - 策略生成系统</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }

        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
        }

        .container {
            background: white;
            border-radius: 10px;
            box-shadow: 0 10px 40px rgba(0, 0, 0, 0.2);
            max-width: 900px;
            width: 100%;
            padding: 40px;
        }

        .navbar {
            background: white;
            box-shadow: 0 2px 10px rgba(0, 0, 0, 0.1);
            padding: 0 40px;
            height: 70px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 20px;
        }

        .navbar-brand {
            font-size: 18px;
            font-weight: 600;
            color: #333;
            text-decoration: none;
        }

        .navbar-menu {
            display: flex;
            gap: 15px;
            align-items: center;
        }

        .badge {
            display: inline-block;
            padding: 4px 10px;
            border-radius: 15px;
            font-size: 11px;
            font-weight: 600;
        }

        .badge-vip {
            background: #ffd700;
            color: #333;
        }

        .badge-user {
            background: #667eea;
            color: white;
        }

        .logout-link {
            padding: 6px 12px;
            background: #f0f0f0;
            text-decoration: none;
            border-radius: 5px;
            font-size: 13px;
            color: #333;
            cursor: pointer;
            transition: background 0.3s;
        }

        .logout-link:hover {
            background: #e0e0e0;
        }

        h1 {
            color: #333;
            margin-bottom: 30px;
            text-align: center;
            font-size: 28px;
        }

        .form-section {
            margin-bottom: 30px;
        }

        .form-group {
            margin-bottom: 20px;
        }

        label {
            display: block;
            margin-bottom: 8px;
            color: #555;
            font-weight: 600;
            font-size: 14px;
        }

        input[type="text"],
        input[type="number"],
        textarea {
            width: 100%;
            padding: 12px;
            border: 1px solid #ddd;
            border-radius: 5px;
            font-size: 14px;
            font-family: inherit;
            transition: border-color 0.3s;
        }

        input[type="text"]:focus,
        input[type="number"]:focus,
        textarea:focus {
            outline: none;
            border-color: #667eea;
            box-shadow: 0 0 0 3px rgba(102, 126, 234, 0.1);
        }

        textarea {
            resize: vertical;
            min-height: 100px;
        }

        .form-row {
            display: grid;
            grid-template-columns: 1fr 1fr 1fr;
            gap: 15px;
        }

        @media (max-width: 768px) {
            .form-row {
                grid-template-columns: 1fr;
            }
        }

        .checkbox-group {
            display: flex;
            gap: 20px;
            margin-top: 10px;
        }

        .checkbox-group label {
            display: flex;
            align-items: center;
            margin-bottom: 0;
            gap: 8px;
            font-weight: normal;
        }

        input[type="checkbox"] {
            width: 18px;
            height: 18px;
            cursor: pointer;
        }

        .button-group {
            display: flex;
            gap: 10px;
            justify-content: center;
            margin-top: 30px;
        }

        button {
            padding: 12px 30px;
            border: none;
            border-radius: 5px;
            font-size: 14px;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.3s;
        }

        .btn-primary {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            flex: 1;
        }

        .btn-primary:hover:not(:disabled) {
            transform: translateY(-2px);
            box-shadow: 0 5px 20px rgba(102, 126, 234, 0.4);
        }

        .btn-primary:disabled {
            opacity: 0.6;
            cursor: not-allowed;
        }

        .btn-secondary {
            background: #f0f0f0;
            color: #333;
            flex: 1;
        }

        .btn-secondary:hover:not(:disabled) {
            background: #e0e0e0;
        }

        .status-section {
            margin-top: 30px;
            padding: 20px;
            background: #f8f9fa;
            border-radius: 5px;
            display: none;
        }

        .status-section.active {
            display: block;
        }

        .status-title {
            font-weight: 600;
            color: #333;
            margin-bottom: 15px;
        }

        .progress-bar {
            height: 8px;
            background: #e0e0e0;
            border-radius: 4px;
            overflow: hidden;
            margin-bottom: 15px;
        }

        .progress-fill {
            height: 100%;
            background: linear-gradient(90deg, #667eea 0%, #764ba2 100%);
            width: 0%;
            transition: width 0.3s;
        }

        .status-log {
            background: white;
            border: 1px solid #ddd;
            border-radius: 5px;
            padding: 15px;
            height: 300px;
            overflow-y: auto;
            font-family: "Courier New", monospace;
            font-size: 12px;
            color: #333;
            line-height: 1.6;
        }

        .log-line {
            margin-bottom: 5px;
        }

        .log-line.info {
            color: #0066cc;
        }

        .log-line.success {
            color: #00aa00;
        }

        .log-line.error {
            color: #cc0000;
        }

        .log-line.warning {
            color: #ff8800;
        }

        .results-section {
            margin-top: 30px;
            padding: 20px;
            background: #f0f8ff;
            border-radius: 5px;
            border: 1px solid #4da6ff;
            display: none;
        }

        .results-section.active {
            display: block;
        }

        .results-section.success {
            background: #f0fff0;
            border-color: #00aa00;
        }

        .results-section.error {
            background: #fff0f0;
            border-color: #cc0000;
        }

        .results-title {
            font-weight: 600;
            color: #333;
            margin-bottom: 15px;
            font-size: 16px;
        }

        .metrics-grid {
            display: grid;
            grid-template-columns: repeat(2, 1fr);
            gap: 15px;
            margin-bottom: 15px;
        }

        @media (max-width: 768px) {
            .metrics-grid {
                grid-template-columns: 1fr;
            }
        }

        .metric-item {
            background: white;
            padding: 15px;
            border-radius: 5px;
            border-left: 4px solid #667eea;
        }

        .metric-label {
            font-size: 12px;
            color: #999;
            text-transform: uppercase;
            margin-bottom: 5px;
        }

        .metric-value {
            font-size: 20px;
            font-weight: 600;
            color: #333;
        }

        .code-section {
            margin-top: 20px;
        }

        .code-section-title {
            font-weight: 600;
            color: #333;
            margin-bottom: 10px;
        }

        pre {
            background: white;
            border: 1px solid #ddd;
            border-radius: 5px;
            padding: 15px;
            overflow-x: auto;
            font-size: 12px;
            line-height: 1.4;
            max-height: 400px;
            overflow-y: auto;
        }

        .copy-button {
            padding: 8px 15px;
            background: #667eea;
            color: white;
            border: none;
            border-radius: 3px;
            cursor: pointer;
            font-size: 12px;
            margin-top: 10px;
        }

        .copy-button:hover {
            background: #764ba2;
        }

        .info-box {
            background: #e7f3ff;
            border-left: 4px solid #4da6ff;
            padding: 15px;
            border-radius: 3px;
            margin-bottom: 20px;
            font-size: 14px;
            color: #003d66;
        }

        .help-text {
            font-size: 12px;
            color: #999;
            margin-top: 5px;
        }

        .spinner {
            display: inline-block;
            width: 20px;
            height: 20px;
            border: 3px solid #f3f3f3;
            border-top: 3px solid #667eea;
            border-radius: 50%;
            animation: spin 1s linear infinite;
            margin-right: 10px;
            vertical-align: middle;
        }

        @keyframes spin {
            0% { transform: rotate(0deg); }
            100% { transform: rotate(360deg); }
        }

        .badge {
            display: inline-block;
            padding: 4px 12px;
            border-radius: 20px;
            font-size: 12px;
            font-weight: 600;
            margin-right: 10px;
        }

        .badge.success {
            background: #00aa00;
            color: white;
        }

        .badge.error {
            background: #cc0000;
            color: white;
        }

        .badge.info {
            background: #0066cc;
            color: white;
        }
    </style>
</head>
<body>
    <!-- 导航栏 -->
    <div class="navbar">
        <a href="/dashboard" class="navbar-brand">AI Strategy Agent</a>
        <div class="navbar-menu">
            <span id="user-display"></span>
            <form method="POST" action="/logout" style="display: inline;">
                <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
                <button type="submit" class="logout-link">退出</button>
            </form>
        </div>
    </div>

    <div class="container">
        <h1>AI策略生成</h1>

        <div class="info-box">
            <strong>提示:</strong> 输入自然语言约束条件，AI将自动迭代生成最优策略。
        </div>

        <form id="strategyForm">
            <!-- 请求部分 -->
            <div class="form-section">
                <h3>📝 策略需求</h3>

                <div class="form-group">
                    <label for="request">请求描述 (自然语言)</label>
                    <textarea id="request" placeholder="例如：创建双均线策略，收益率>50%，回撤<15%">收益率>50%,回撤<15%</textarea>
                    <p class="help-text">支持中文，可以输入多个约束条件，用逗号分隔</p>
                </div>

                <div class="form-group">
                    <label for="strategyName">策略名称</label>
                    <input type="text" id="strategyName" placeholder="例如：my_strategy" value="ai_strategy">
                    <p class="help-text">用于区分不同的生成任务</p>
                </div>
            </div>

            <!-- 参数部分 -->
            <div class="form-section">
                <h3>⚙️ 参数配置</h3>

                <div class="form-row">
                    <div class="form-group">
                        <label for="maxIters">最大迭代次数</label>
                        <input type="number" id="maxIters" min="1" max="20" value="5">
                        <p class="help-text">越多越能满足约束，但耗时越长</p>
                    </div>

                    <div class="form-group">
                        <label for="startTime">回测开始日期</label>
                        <input type="text" id="startTime" placeholder="YYYYMMDD" value="20240101">
                    </div>

                    <div class="form-group">
                        <label for="endTime">回测结束日期</label>
                        <input type="text" id="endTime" placeholder="YYYYMMDD" value="20251231">
                    </div>
                </div>

                <div class="form-group">
                    <label>选项</label>
                    <div class="checkbox-group">
                        <label>
                            <input type="checkbox" id="promote">
                            成功后提升到builtin
                        </label>
                        <label>
                            <input type="checkbox" id="updateConfig">
                            更新config.ini
                        </label>
                    </div>
                </div>
            </div>

            <!-- 按钮 -->
            <div class="button-group">
                <button type="submit" class="btn-primary" id="submitBtn">
                    <span class="spinner" id="spinner" style="display: none;"></span>
                    开始生成策略
                </button>
                <button type="reset" class="btn-secondary">重置表单</button>
            </div>
        </form>

        <!-- 状态部分 -->
        <div class="status-section" id="statusSection">
            <div class="status-title">
                <span class="spinner"></span>
                生成中...
            </div>
            <div class="progress-bar">
                <div class="progress-fill" id="progressFill"></div>
            </div>
            <div class="status-log" id="statusLog"></div>
        </div>

        <!-- 结果部分 -->
        <div class="results-section" id="resultsSection">
            <div class="results-title">
                <span id="resultsBadge"></span>
                生成完成
            </div>

            <div id="metricsContainer"></div>

            <div id="codeContainer"></div>
        </div>
    </div>

    <script>
        // 页面初始化 - 加载用户信息
        document.addEventListener('DOMContentLoaded', function() {
            loadUserInfo();
        });

        function loadUserInfo() {
            fetch('/api/user/info')
                .then(response => response.json())
                .then(data => {
                    const userDisplay = document.getElementById('user-display');
                    if (data.username) {
                        const badge = data.role === 'vip'
                            ? '<span class="badge badge-vip">VIP</span>'
                            : '<span class="badge badge-user">用户</span>';
                        userDisplay.innerHTML = `<span>${data.username}</span> ${badge}`;
                    }
                })
                .catch(error => console.error('Error loading user info:', error));
        }

        const form = document.getElementById('strategyForm');
        const statusSection = document.getElementById('statusSection');
        const resultsSection = document.getElementById('resultsSection');
        const statusLog = document.getElementById('statusLog');
        const submitBtn = document.getElementById('submitBtn');
        const spinner = document.getElementById('spinner');

        let pollInterval = null;
        let lastSeq = 0;

        form.addEventListener('submit', async (e) => {
            e.preventDefault();

            const request = document.getElementById('request').value;
            const strategyName = document.getElementById('strategyName').value;
            const maxIters = parseInt(document.getElementById('maxIters').value);
            const startTime = document.getElementById('startTime').value;
            const endTime = document.getElementById('endTime').value;
            const promote = document.getElementById('promote').checked;
            const updateConfig = document.getElementById('updateConfig').checked;
            const params = new URLSearchParams(window.location.search);
            const modeParam = params.get('mode');
            const isOptimize = window.location.pathname === '/optimize';
            let requestMode = 'basic';
            if (isOptimize) {
                requestMode = modeParam === 'constraint' ? 'constraint' : 'optimize';
            }

            if (!request.trim()) {
                alert('请输入策略需求');
                return;
            }

            // 重置UI
            if (pollInterval) {
                clearInterval(pollInterval);
                pollInterval = null;
            }
            statusLog.innerHTML = '';
            resultsSection.classList.remove('active', 'success', 'error');
            statusSection.classList.add('active');
            submitBtn.disabled = true;
            spinner.style.display = 'inline-block';
            lastSeq = 0;

            try {
                // 提交任务
                const response = await fetch('/api/generate', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                    },
                    body: JSON.stringify({
                        request,
                        strategyName,
                        maxIters,
                        startTime,
                        endTime,
                        promote,
                        updateConfig,
                        mode: requestMode,
                    }),
                });

                const data = await response.json();
                if (!data.success) {
                    addLog(data.error, 'error');
                    showError(data.error);
                    return;
                }

                // 轮询任务状态
                startPolling();
            } catch (error) {
                addLog('请求失败: ' + error.message, 'error');
                showError('请求失败: ' + error.message);
            }
        });

        function addLog(message, type = 'info') {
            const line = document.createElement('div');
            line.className = 'log-line ' + type;
            const time = new Date().toLocaleTimeString();
            line.textContent = `[${time}] ${message}`;
            statusLog.appendChild(line);
            statusLog.scrollTop = statusLog.scrollHeight;
        }

        function startPolling() {
            if (pollInterval) {
                clearInterval(pollInterval);
            }
            pollInterval = setInterval(async () => {
                try {
                    const response = await fetch('/api/status');
                    const data = await response.json();

                    if (data.job_status) {
                        const { status, current_iter, max_iters, log_lines } = data.job_status;

                        // 更新日志
                        (log_lines || []).forEach(line => {
                            const seq = Number(line && line.seq ? line.seq : 0);
                            if (seq && seq <= lastSeq) {
                                return;
                            }
                            if (line && line.message) {
                                addLog(line.message, line.type);
                            }
                            if (seq) {
                                lastSeq = Math.max(lastSeq, seq);
                            }
                        });

                        // 更新进度条
                        const progress = (current_iter / max_iters) * 100;
                        document.getElementById('progressFill').style.width = progress + '%';

                        // 检查是否完成
                        if (status === 'completed' || status === 'error') {
                            clearInterval(pollInterval);
                            submitBtn.disabled = false;
                            spinner.style.display = 'none';
                            statusSection.classList.remove('active');

                            if (status === 'completed') {
                                showResults(data.job_results);
                            } else {
                                showError(data.job_error || '生成失败');
                            }
                        }
                    }
                } catch (error) {
                    console.error('轮询错误:', error);
                }
            }, 1000);
        }

        function showResults(results) {
            resultsSection.classList.add('active');

            const isSuccess = results.success;
            resultsSection.classList.toggle('success', isSuccess);
            resultsSection.classList.toggle('error', !isSuccess);

            const badge = document.getElementById('resultsBadge');
            if (isSuccess) {
                badge.innerHTML = '<span class="badge success">✓ 成功</span>';
            } else {
                badge.innerHTML = '<span class="badge error">✗ 失败</span>';
            }

            // 显示指标
            const metricsContainer = document.getElementById('metricsContainer');
            if (results.best_metrics) {
                const metricsHtml = Object.entries(results.best_metrics)
                    .slice(0, 8)
                    .map(([key, value]) => {
                        let displayValue = value;
                        if (key.includes('return') || key.includes('drawdown') || key.includes('rate')) {
                            displayValue = (value * 100).toFixed(2) + '%';
                        } else if (typeof value === 'number') {
                            displayValue = value.toFixed(4);
                        }
                        return `
                            <div class="metric-item">
                                <div class="metric-label">${key}</div>
                                <div class="metric-value">${displayValue}</div>
                            </div>
                        `;
                    })
                    .join('');

                metricsContainer.innerHTML = `<div class="metrics-grid">${metricsHtml}</div>`;
            }

            // 显示代码
            const codeContainer = document.getElementById('codeContainer');
            if (results.final_strategy_code) {
                codeContainer.innerHTML = `
                    <div class="code-section">
                        <div class="code-section-title">📄 生成的策略代码</div>
                        <pre>${escapeHtml(results.final_strategy_code)}</pre>
                        <button class="copy-button" onclick="copyCode()">复制代码</button>
                    </div>
                `;
            }
        }

        function showError(error) {
            resultsSection.classList.add('active', 'error');
            document.getElementById('resultsBadge').innerHTML = '<span class="badge error">✗ 错误</span>';
            document.getElementById('metricsContainer').innerHTML = `<p>${escapeHtml(error)}</p>`;
        }

        function escapeHtml(text) {
            const map = {
                '&': '&amp;',
                '<': '&lt;',
                '>': '&gt;',
                '"': '&quot;',
                "'": '&#039;'
            };
            return text.replace(/[&<>"']/g, m => map[m]);
        }

        function copyCode() {
            const codeElement = document.querySelector('pre');
            if (codeElement) {
                navigator.clipboard.writeText(codeElement.textContent);
                alert('代码已复制到剪贴板');
            }
        }
    </script>
</body>
</html>
"""



# 快速开始指南

## 5 分钟安装与运行

### 1. 安装依赖

```powershell
pip install -r requirements.txt
```

### 2. 验证安装

```powershell
python tools/verify_changed.py
```

### 3. 运行首次回测

```powershell
python -m backtest.cli --strategy codex_2024_now_ret400_win55_2x2 --period 2024-01-01:2024-12-31
```

## 常用命令

### 变更后验证

```powershell
# 影响感知验证（默认）
python tools/verify_changed.py

# 执行可自动化门禁
python tools/verify_changed.py --execute
```

### 策略开发

```powershell
# 策略模板验证（修改策略代码前必须运行）
python tools/llm_authoring_gate.py

# 回测指定策略
python tools/codex_strategy.py backtest --name <策略名> --start 2020-01-01 --end 2024-12-31
```

### 性能检查

```powershell
# 快速性能诊断
python tools/perf_smoke.py --quick

# 热路径专项检查
python tools/hotpath_smoke.py --quick
```

### Web 界面

```powershell
# 启动 Web 服务
python -m web

# 访问 http://localhost:8080
```

## 下一步

- **架构概览：** `docs/architecture/CURRENT_ARCHITECTURE.md`
- **变更工作流：** `docs/CHANGE_RECIPES.md`
- **策略开发：** `docs/strategy_development/README.md`
- **故障排查：** `docs/TROUBLESHOOTING.md`
- **完整手册：** `docs/handbook.md`

## 常见问题

### Q: 找不到数据文件？
A: 首次使用需要生成 panel 数据：
```powershell
python tools/build_panel_parquet.py --start 2020-01-01 --end 2024-12-31
```

### Q: 导入错误 ModuleNotFoundError？
A: 确保在项目根目录运行，使用 `python -m` 形式：
```powershell
cd D:\项目\急速回测_重构版
python -m backtest.cli ...
```

### Q: 配置文件在哪里？
A: `config/config.ini` - 完整配置参考见 `docs/configuration/README.md`

更多问题见 `docs/TROUBLESHOOTING.md`

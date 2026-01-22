"""
完整的日志系统文档

这个文档说明如何使用AI策略Agent的日志系统。
"""

# 日志系统 - 完整指南

## 概览

AI Strategy Agent 配备了**企业级日志系统**，用于记录所有操作和诊断问题。

### 日志文件类型

| 文件 | 内容 | 级别 | 用途 |
|-----|------|------|------|
| `ai_strategy.log` | 所有日志 | DEBUG+ | 完整记录 |
| `ai_strategy_error.log` | 错误日志 | ERROR+ | 错误诊断 |
| `ai_strategy_structured.jsonl` | 结构化日志 | INFO+ | 数据分析 |

补充日志：
- Web 服务：`ai_web.log`（包含访问请求）
- 迭代引擎：`ai_iteration.log`
- 回测执行：`ai_backtest.log`

### 特点

✓ **多层次日志** - DEBUG、INFO、WARNING、ERROR、CRITICAL
✓ **彩色控制台输出** - 易于识别
✓ **自动日志轮转** - 防止文件过大
✓ **结构化JSON日志** - 便于分析
✓ **日志查看工具** - 命令行查询
✓ **会话隔离** - 每个生成任务独立日志

---

## 日志位置

```
ai/output/logs/
├── ai_strategy.log              # 主日志（所有消息）
├── ai_strategy.log.1            # 备份1（自动轮转）
├── ai_strategy.log.2            # 备份2
├── ai_strategy_error.log        # 错误日志
└── ai_strategy_structured.jsonl # JSON结构化日志
```

可通过环境变量 `AI_LOG_DIR` 覆盖默认目录。

---

## 1️⃣ 基本使用

### 查看实时日志

**Web前端**：
- 日志自动显示在"生成中"窗口
- 实时滚动更新
- 彩色级别显示

**命令行**：
```bash
# 查看最后100行主日志
python -m ai.log_viewer --read ai_strategy.log

# 查看最后50行
python -m ai.log_viewer --read ai_strategy.log --lines 50

# 查看错误日志
python -m ai.log_viewer --read ai_strategy_error.log
```

---

## 2️⃣ 日志查看命令

### 列出所有日志文件

```bash
python -m ai.log_viewer --list
```

输出：
```
日志文件列表 (3 个):

  ai_strategy.log (45.23 MB)
  ai_strategy_error.log (2.15 MB)
  ai_strategy_structured.jsonl (12.34 MB)
```

### 按日志级别筛选

```bash
# 查看所有 INFO 级别日志
python -m ai.log_viewer --level INFO

# 查看所有 WARNING 级别日志
python -m ai.log_viewer --level WARNING

# 查看所有 ERROR 级别日志
python -m ai.log_viewer --level ERROR
```

### 按时间范围查询

```bash
# 查看2025-01-20 10:00:00 到 11:00:00 之间的日志
python -m ai.log_viewer \
  --start "2025-01-20 10:00:00" \
  --end "2025-01-20 11:00:00"
```

### 查看日志统计

```bash
python -m ai.log_viewer --stats
```

输出：
```
======================================================================
日志系统统计
======================================================================
日志目录: ai/output/logs
总行数: 10,234
文件大小: 45.23 MB

日志级别分布:
  DEBUG: 5,234
  INFO: 3,456
  WARNING: 1,234
  ERROR: 245
  CRITICAL: 12
======================================================================
```

### 导出日志

```bash
# 导出为纯文本
python -m ai.log_viewer --export my_logs.txt --format txt

# 导出为JSON格式
python -m ai.log_viewer --export my_logs.json --format json
```

---

## 3️⃣ 在代码中使用日志

### 基本使用

```python
from ai.logger import get_logger

# 获取日志实例
logger = get_logger("my_app")

# 不同级别的日志
logger.debug("调试信息")
logger.info("一般信息")
logger.warning("警告信息")
logger.error("错误信息")
logger.critical("严重错误")
logger.exception("异常信息（自动包含堆栈）")
```

### 在函数中使用

```python
def generate_strategy(request):
    logger = get_logger()

    logger.info(f"开始生成策略: {request}")

    try:
        # ... 生成逻辑 ...
        logger.info("策略生成成功")
    except Exception as e:
        logger.exception("策略生成失败")
        raise
```

### 使用上下文管理器

```python
from ai.logger import get_logger

logger = get_logger()

with logger:
    # 自动记录开始和结束
    # ... 执行任务 ...
    pass

# 输出：
# [2025-01-20 10:30:00] [INFO] ============================================================ 开始执行 ============================================================
# ... 任务日志 ...
# [2025-01-20 10:35:00] [INFO] ============================================================ 执行完成 ============================================================
```

### 迭代日志

```python
from ai.logger import AIStrategyLogger, IterationLogger

main_logger = AIStrategyLogger("strategy_gen")
iter_logger = IterationLogger(main_logger)

for i in range(1, 6):
    iter_logger.log_iteration_start(i, 5)

    # ... 代码生成 ...
    iter_logger.log_code_generated(i, 500)

    # ... 回测 ...
    iter_logger.log_backtest_complete(i, metrics)

    # ... 约束检查 ...
    if met_constraints:
        iter_logger.log_constraints_check(i, True, [])
    else:
        iter_logger.log_constraints_check(i, False, failures)
```

---

## 4️⃣ 会话日志

每次策略生成会创建独立的会话日志：

```
ai/output/ai_runs/
├── 20250120_120530_strategy1/
│   ├── session.log              # 会话日志
│   ├── config.json              # 配置信息
│   ├── metrics_iter_001.json    # 迭代1指标
│   ├── metrics_iter_002.json    # 迭代2指标
│   └── ...
└── 20250120_121500_strategy2/
    └── ...
```

### 访问会话日志

```python
from ai.logger import SessionLogger
from pathlib import Path

session_dir = Path("ai/output/ai_runs/20250120_120530_strategy1")
logger = SessionLogger(session_dir)

# 保存配置
logger.save_config({
    'request': '收益率>50%',
    'max_iters': 5,
})

# 保存指标
logger.save_metrics(1, {'cum_return': 0.35})

# 获取摘要
summary = logger.get_summary()
print(summary)
```

---

## 5️⃣ 日志级别说明

### DEBUG
用于开发调试，包含详细的运行信息。

**示例**：
```
[2025-01-20 10:30:45] [DEBUG   ] - 迭代1: 代码生成完成 (520 行)
[2025-01-20 10:30:46] [DEBUG   ] - 迭代1: 语法验证通过
```

### INFO
一般信息，记录重要事件和里程碑。

**示例**：
```
[2025-01-20 10:30:47] [INFO    ] - 开始迭代 1/5
[2025-01-20 10:31:15] [INFO    ] - 迭代1: 回测完成: 收益=35.20%, 回撤=12.50%, 夏普=1.85
```

### WARNING
警告信息，表示可能有问题但程序继续运行。

**示例**：
```
[2025-01-20 10:31:15] [WARNING ] - 迭代1: 约束未满足:
[2025-01-20 10:31:15] [WARNING ] -   - cum_return=0.3520 不满足 > 0.5000
```

### ERROR
错误信息，表示出现了问题，可能导致功能失效。

**示例**：
```
[2025-01-20 10:35:00] [ERROR   ] - 回测执行失败: MySQL连接错误
```

### CRITICAL
严重错误，表示系统可能无法继续运行。

**示例**：
```
[2025-01-20 10:40:00] [CRITICAL] - API密钥无效，无法继续
```

---

## 6️⃣ 日志分析

### 分析JSON结构化日志

```python
from ai.logger import LogViewer
from pathlib import Path

viewer = LogViewer(Path("ai/output/logs"))

# 读取JSON日志
json_logs = viewer.read_json_logs()

# 分析
for log in json_logs:
    if log['level'] == 'ERROR':
        print(f"错误发生在: {log['timestamp']}")
        print(f"消息: {log['message']}")
        print(f"位置: {log['function']} ({log['module']}.py:{log['line']})")
```

### 统计不同级别的日志

```python
from ai.logger import LogViewer

viewer = LogViewer()
stats = viewer.get_log_statistics()

for level in ['DEBUG', 'INFO', 'WARNING', 'ERROR']:
    print(f"{level}: {stats[level]} 条")
```

---

## 7️⃣ 常见日志查询

### 查找所有错误

```bash
python -m ai.log_viewer --level ERROR
```

### 查看最近的100条日志

```bash
python -m ai.log_viewer --read ai_strategy.log --lines 100
```

### 查看昨天的日志

```bash
python -m ai.log_viewer \
  --start "2025-01-19 00:00:00" \
  --end "2025-01-19 23:59:59"
```

### 导出全部日志用于分析

```bash
python -m ai.log_viewer \
  --export analysis.json \
  --format json
```

---

## 8️⃣ 日志配置

修改 `ai/logger.py` 中的参数：

```python
# 文件大小限制 (单位: 字节)
maxBytes=100 * 1024 * 1024,  # 100MB

# 备份文件数量
backupCount=5,  # 保留5个备份

# 日志级别
handler.setLevel(logging.DEBUG)  # 可改为INFO等
```

### 修改日志目录

```python
log_dir = Path("custom/log/path")
```

---

## 9️⃣ 性能考虑

### 日志轮转

- **主日志**: 100MB自动轮转，保留5个备份（最多500MB）
- **错误日志**: 50MB自动轮转，保留3个备份（最多150MB）
- **JSON日志**: 50MB自动轮转，保留3个备份

### 磁盘占用

典型的策略生成会产生：
```
单次生成日志：~1-5MB
5次迭代总日志：~5-25MB
100次生成：~500MB-2.5GB
```

**建议**：定期清理 `ai/output/logs` 目录

---

## 🔟 故障排查

### 日志文件很大

```bash
# 查看文件大小
python -m ai.log_viewer --stats

# 导出重要日志后删除
python -m ai.log_viewer --export backup.json --format json
rm ai/output/logs/*.log*
```

### 找不到特定的日志

```bash
# 查看所有日志文件
python -m ai.log_viewer --list

# 按时间查询
python -m ai.log_viewer \
  --start "2025-01-20 10:00:00" \
  --end "2025-01-20 12:00:00"
```

### 日志无法写入

检查权限：
```bash
ls -la ai/output/logs
chmod 755 ai/output/logs
```

---

## 总结

AI Strategy Agent的日志系统提供：

✓ **多层次日志** - DEBUG到CRITICAL
✓ **自动轮转** - 防止磁盘爆满
✓ **彩色输出** - 易于识别
✓ **结构化存储** - 便于分析
✓ **查询工具** - 命令行访问
✓ **会话隔离** - 独立追踪
✓ **导出功能** - 数据共享

**使用建议**：
1. 定期检查错误日志（`ai_strategy_error.log`）
2. 遇到问题时使用日志查看工具诊断
3. 定期导出和备份重要日志
4. 使用JSON日志进行数据分析

---

## 快速参考

```bash
# 查看最新日志
python -m ai.log_viewer --read ai_strategy.log --lines 50

# 查看所有错误
python -m ai.log_viewer --level ERROR

# 查看统计信息
python -m ai.log_viewer --stats

# 导出数据分析
python -m ai.log_viewer --export analysis.json --format json

# 按时间查询
python -m ai.log_viewer --start "2025-01-20 10:00:00" --end "2025-01-20 12:00:00"
```
